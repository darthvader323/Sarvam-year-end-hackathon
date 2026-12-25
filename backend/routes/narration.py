from fastapi import APIRouter, Depends, Header, Response, status

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import (
    ConsentType,
    FamilyRole,
    JobType,
    NarrationStatus,
    SpeakerType,
    VoiceProfileStatus,
)
from schemas.narration import NarrationCreateRequest
from services.bulbul_pro import validate_emotion_tags

router = APIRouter(prefix="/narration", tags=["Expressive Narration"])


def _get_authorized_narration(
    container: AppContainer,
    narration_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> dict:
    nar = container.repo.get_narration(narration_id)
    if not nar:
        raise NotFoundError("NARRATION_NOT_FOUND", "The requested narration could not be found.")
    require_profile_access(container, nar["profile_id"], user, minimum_role)
    return nar


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def create_narration(
    body: NarrationCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, body.profile_id, user, FamilyRole.EDITOR)

    if body.memory_id:
        mem = container.repo.get_memory(body.memory_id)
        if not mem or mem["profile_id"] != body.profile_id:
            raise NotFoundError("MEMORY_NOT_FOUND", "Referenced memory was not found for this profile.")

    if body.speaker_type == SpeakerType.CLONED:
        if not container.repo.has_active_consent(body.profile_id, ConsentType.VOICE_CLONING.value):
            raise ForbiddenError(
                "Voice cloning consent is required for cloned voice narration.",
                code="VOICE_CONSENT_REQUIRED",
            )
        if not body.voice_profile_id:
            raise BadRequestError(
                "VOICE_PROFILE_REQUIRED",
                "voice_profile_id is required when speaker_type is 'cloned'.",
            )
        vp = container.repo.get_voice_profile(body.voice_profile_id)
        if not vp or vp["profile_id"] != body.profile_id:
            raise NotFoundError("VOICE_PROFILE_NOT_FOUND", "Voice profile not found for this person.")
        if vp["status"] != VoiceProfileStatus.APPROVED.value or not vp.get("approved"):
            raise ConflictError(
                "VOICE_PROFILE_NOT_APPROVED",
                "Voice profile must be reviewed and approved before generating narration.",
            )
        effective_speaker = vp["display_name"]
    else:
        # Validate Bulbul v4 Pro emotion tags upfront; 500-char chunking runs in adapter.
        validate_emotion_tags(body.text)
        effective_speaker = body.speaker or container.settings.sarvam_bulbul_default_speaker

    # Pre-check idempotency BEFORE creating a narration row to avoid orphan records
    if idempotency_key:
        existing_job = container.repo.find_job_by_idempotency_key(
            body.profile_id, JobType.NARRATION.value, idempotency_key
        )
        if existing_job:
            existing_nid = (existing_job.get("payload") or {}).get("narration_id")
            existing_nar = container.repo.get_narration(existing_nid) if existing_nid else None
            return ok(
                {
                    "narration_id": existing_nid,
                    "job_id": existing_job["job_id"],
                    "status": existing_nar["status"] if existing_nar else existing_job["status"],
                    "is_ai_generated": True,
                }
            )

    nar = container.repo.create_narration(
        {
            "profile_id": body.profile_id,
            "memory_id": body.memory_id,
            "voice_profile_id": body.voice_profile_id if body.speaker_type == SpeakerType.CLONED else None,
            "text": body.text,
            "segments_metadata": [],
            "language": body.language,
            "speaker": effective_speaker,
            "speaker_type": body.speaker_type.value,
            "style": body.style,
            "storage_path": None,
            "duration_seconds": None,
            "status": NarrationStatus.QUEUED.value,
            "is_ai_generated": True,
            "provider_metadata": {},
            "error_message": None,
            "created_by": user.user_id,
        }
    )

    job, was_existing = container.job_runner.enqueue(
        profile_id=body.profile_id,
        job_type=JobType.NARRATION,
        payload={"narration_id": nar["narration_id"]},
        created_by=user.user_id,
        idempotency_key=idempotency_key,
    )
    if was_existing:
        container.repo.delete_narration(nar["narration_id"])
        winning_nid = (job.get("payload") or {}).get("narration_id")
        return ok(
            {
                "narration_id": winning_nid,
                "job_id": job["job_id"],
                "status": job["status"],
                "is_ai_generated": True,
            }
        )
    return ok(
        {
            "narration_id": nar["narration_id"],
            "job_id": job["job_id"],
            "status": nar["status"],
            "is_ai_generated": True,
        }
    )


@router.get("/{narration_id}")
def get_narration(
    narration_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    nar = _get_authorized_narration(container, narration_id, user, FamilyRole.VIEWER)
    return ok(
        {
            "narration_id": nar["narration_id"],
            "profile_id": nar["profile_id"],
            "memory_id": nar.get("memory_id"),
            "language": nar["language"],
            "speaker": nar.get("speaker"),
            "speaker_type": nar["speaker_type"],
            "style": nar.get("style"),
            "status": nar["status"],
            "is_ai_generated": True,
            "audio_available": bool(nar.get("storage_path")) and nar["status"] == NarrationStatus.COMPLETED.value,
            "segments_metadata": nar.get("segments_metadata") or [],
            "provider_metadata": nar.get("provider_metadata") or {},
            "error_message": nar.get("error_message"),
            "created_at": nar["created_at"],
            "updated_at": nar["updated_at"],
        }
    )


@router.get("/{narration_id}/audio-url")
def get_narration_audio_url(
    narration_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    nar = _get_authorized_narration(container, narration_id, user, FamilyRole.VIEWER)
    if nar["status"] != NarrationStatus.COMPLETED.value or not nar.get("storage_path"):
        raise ConflictError(
            "NARRATION_NOT_READY",
            "Generated narration audio is not ready yet.",
        )
    signed_url = container.storage.create_signed_download_url(
        container.settings.supabase_storage_bucket_audio,
        nar["storage_path"],
        container.settings.signed_url_expires_seconds,
    )
    return ok(
        {
            "narration_id": narration_id,
            "audio_url": signed_url,
            "is_ai_generated": True,
            "expires_in": container.settings.signed_url_expires_seconds,
        }
    )


@router.delete("/{narration_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_narration(
    narration_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    nar = _get_authorized_narration(container, narration_id, user, FamilyRole.EDITOR)
    if nar.get("storage_path"):
        container.storage.delete_object(
            container.settings.supabase_storage_bucket_audio,
            nar["storage_path"],
        )
    container.repo.delete_narration(narration_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
