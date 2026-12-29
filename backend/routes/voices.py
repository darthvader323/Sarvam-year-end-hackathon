from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Response, status

from core.cache import (
    MAX_SIGNED_URL_CACHE_SECONDS,
    VOICE_METADATA_TTL_SECONDS,
    signed_url_key,
    signed_url_prefix,
    voices_key,
)
from core.deps import AppContainer, get_container, require_profile_access
from core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, JobType, RecordingStatus, RecordingType, VoiceProfileStatus
from schemas.voices import VoiceApproveRequest, VoiceCreateRequest, VoiceTestRequest
from services.audit import record_audit_event

router = APIRouter(prefix="/voices", tags=["Voice Cloning"])


def _get_authorized_voice(
    container: AppContainer,
    voice_profile_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> dict:
    vp = container.repo.get_voice_profile(voice_profile_id)
    if not vp:
        raise NotFoundError(
            "VOICE_PROFILE_NOT_FOUND",
            "The requested voice profile could not be found.",
        )
    require_profile_access(container, vp["profile_id"], user, minimum_role)
    return vp


def _get_signed_voice_url(container: AppContainer, profile_id: str, storage_path: str) -> str:
    bucket = container.settings.supabase_storage_bucket_audio
    ttl = max(1, min(container.settings.signed_url_expires_seconds - 30, MAX_SIGNED_URL_CACHE_SECONDS))
    key = signed_url_key(profile_id, bucket, storage_path)
    cached = container.cache.get(key)
    if cached is not None:
        return cached
    url = container.storage.create_signed_download_url(
        bucket, storage_path, container.settings.signed_url_expires_seconds
    )
    container.cache.set(key, url, ttl)
    return url


def _sanitize_voice_profile(
    vp: dict,
    container: AppContainer,
    *,
    has_consent: bool | None = None,
    test_audio_url: str | None = None,
) -> dict:
    """Never expose raw provider voice identifiers or stale audio for revoked/deleted profiles."""
    resolved_url = test_audio_url
    is_active = vp.get("status") not in (
        VoiceProfileStatus.REVOKED.value,
        VoiceProfileStatus.DELETED.value,
    )
    if resolved_url is None and is_active and vp.get("test_audio_storage_path"):
        allowed = (
            has_consent
            if has_consent is not None
            else container.repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value)
        )
        if allowed:
            resolved_url = _get_signed_voice_url(container, vp["profile_id"], vp["test_audio_storage_path"])
    return {
        "voice_profile_id": vp["voice_profile_id"],
        "profile_id": vp["profile_id"],
        "display_name": vp["display_name"],
        "language": vp.get("language", "hi-IN"),
        "status": vp["status"],
        "approved": bool(vp.get("approved")),
        "approved_at": vp.get("approved_at"),
        "revoked_at": vp.get("revoked_at"),
        "provider_deletion_status": vp.get("provider_deletion_status"),
        "test_audio_url": resolved_url,
        "error_message": vp.get("error_message"),
        "is_ai_generated_disclosure_required": True,
        "created_at": vp["created_at"],
        "updated_at": vp["updated_at"],
    }


def _invalidate_voice_cache(container: AppContainer, profile_id: str) -> None:
    container.cache.delete(voices_key(profile_id))
    container.cache.invalidate_prefix(signed_url_prefix(profile_id))


@router.post("/create", status_code=status.HTTP_202_ACCEPTED)
def create_voice_profile(
    body: VoiceCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, body.profile_id, user, FamilyRole.OWNER)
    # Consent must exist in backend audit log — never trust a frontend boolean flag!
    if not container.repo.has_active_consent(body.profile_id, ConsentType.VOICE_CLONING.value):
        raise ForbiddenError(
            "Explicit voice_cloning consent is required before creating a voice profile.",
            code="VOICE_CONSENT_REQUIRED",
        )

    rec = container.repo.get_recording(body.recording_id)
    if not rec or rec["profile_id"] != body.profile_id:
        raise NotFoundError(
            "RECORDING_NOT_FOUND",
            "Voice sample recording was not found for this profile.",
        )
    if rec.get("recording_type") != RecordingType.VOICE_SAMPLE.value:
        raise BadRequestError(
            "INVALID_VOICE_SAMPLE_TYPE",
            "Only recordings with recording_type 'voice_sample' can be used for voice cloning.",
        )
    allowed_sample_statuses = (
        RecordingStatus.UPLOADED.value,
        RecordingStatus.TRANSCRIBED.value,
        RecordingStatus.PROCESSED.value,
    )
    if rec.get("status") not in allowed_sample_statuses:
        raise ConflictError(
            "RECORDING_NOT_READY_FOR_CLONING",
            "Voice sample recording must be uploaded and in a valid active state.",
        )
    duration = rec.get("duration_seconds")
    if duration is None or duration < 5 or duration > 60:
        raise BadRequestError(
            "INVALID_VOICE_SAMPLE_DURATION",
            "Verified voice sample duration between 5 and 60 seconds is required (10–15 seconds recommended).",
        )

    # Pre-check idempotency BEFORE creating a voice_profile row to avoid orphan records
    if idempotency_key:
        existing_job = container.repo.find_job_by_idempotency_key(
            body.profile_id, JobType.VOICE_CLONING.value, idempotency_key
        )
        if existing_job:
            existing_vid = (existing_job.get("payload") or {}).get("voice_profile_id")
            existing_vp = container.repo.get_voice_profile(existing_vid) if existing_vid else None
            return ok(
                {
                    "voice_profile_id": existing_vid,
                    "profile_id": body.profile_id,
                    "job_id": existing_job["job_id"],
                    "status": existing_vp["status"] if existing_vp else existing_job["status"],
                }
            )

    vp = container.repo.create_voice_profile(
        {
            "profile_id": body.profile_id,
            "source_recording_id": body.recording_id,
            "display_name": body.display_name,
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": body.language,
            "status": VoiceProfileStatus.PROCESSING.value,
            "approved": False,
            "approved_by": None,
            "approved_at": None,
            "revoked_at": None,
            "provider_deleted_at": None,
            "provider_deletion_status": None,
            "test_audio_storage_path": None,
            "error_message": None,
            "created_by": user.user_id,
        }
    )
    _invalidate_voice_cache(container, body.profile_id)

    job, was_existing = container.job_runner.enqueue(
        profile_id=body.profile_id,
        job_type=JobType.VOICE_CLONING,
        payload={
            "voice_profile_id": vp["voice_profile_id"],
            "recording_id": body.recording_id,
        },
        created_by=user.user_id,
        idempotency_key=idempotency_key,
    )
    if was_existing:
        # Clean up orphan created during a concurrent idempotency race
        container.repo.update_voice_profile(
            vp["voice_profile_id"],
            {"status": VoiceProfileStatus.DELETED.value, "approved": False},
        )
        winning_vid = (job.get("payload") or {}).get("voice_profile_id")
        return ok(
            {
                "voice_profile_id": winning_vid,
                "profile_id": body.profile_id,
                "job_id": job["job_id"],
                "status": job["status"],
            }
        )
    return ok(
        {
            "voice_profile_id": vp["voice_profile_id"],
            "profile_id": body.profile_id,
            "job_id": job["job_id"],
            "status": vp["status"],
        }
    )


@router.get("")
def list_voice_profiles(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    vkey = voices_key(profile_id)
    cached_voices = container.cache.get(vkey)
    consent_fut = container.db_pool.submit(
        container.repo.has_active_consent, profile_id, ConsentType.VOICE_CLONING.value
    )
    if cached_voices is not None:
        raw_voices = cached_voices
    else:
        raw_voices = container.repo.list_voice_profiles_for_profile(profile_id)
        # Skip caching while any voice is still transitioning so polling sees updates immediately.
        settled = all(
            vp.get("status") != VoiceProfileStatus.PROCESSING.value
            and not (vp.get("status") == VoiceProfileStatus.READY.value and not vp.get("test_audio_storage_path"))
            for vp in raw_voices
        )
        if settled:
            container.cache.set(vkey, raw_voices, VOICE_METADATA_TTL_SECONDS)
    has_consent = consent_fut.result()

    active_voices = [
        vp for vp in raw_voices if vp.get("status") != VoiceProfileStatus.DELETED.value
    ]
    url_futures = {}
    if has_consent:
        for vp in active_voices:
            if (
                vp.get("status") != VoiceProfileStatus.REVOKED.value
                and vp.get("test_audio_storage_path")
            ):
                url_futures[vp["voice_profile_id"]] = container.db_pool.submit(
                    _get_signed_voice_url,
                    container,
                    profile_id,
                    vp["test_audio_storage_path"],
                )
    return ok(
        [
            _sanitize_voice_profile(
                vp,
                container,
                has_consent=has_consent,
                test_audio_url=(
                    url_futures[vp["voice_profile_id"]].result()
                    if vp["voice_profile_id"] in url_futures
                    else None
                ),
            )
            for vp in active_voices
        ]
    )


@router.get("/{voice_profile_id}")
def get_voice_profile(
    voice_profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    vp = _get_authorized_voice(container, voice_profile_id, user, FamilyRole.VIEWER)
    return ok(_sanitize_voice_profile(vp, container))


@router.post("/{voice_profile_id}/test", status_code=status.HTTP_202_ACCEPTED)
def generate_test_audio(
    voice_profile_id: str,
    body: VoiceTestRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    vp = _get_authorized_voice(container, voice_profile_id, user, FamilyRole.OWNER)
    if not container.repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value):
        raise ForbiddenError(
            "Voice cloning consent is required.",
            code="VOICE_CONSENT_REQUIRED",
        )
    if vp["status"] not in (VoiceProfileStatus.READY.value, VoiceProfileStatus.APPROVED.value):
        raise ConflictError(
            "VOICE_PROFILE_NOT_READY",
            "Voice profile is not ready to generate test audio.",
        )

    job, _ = container.job_runner.enqueue(
        profile_id=vp["profile_id"],
        job_type=JobType.VOICE_TEST,
        payload={
            "voice_profile_id": voice_profile_id,
            "text": body.text,
            "language": body.language,
        },
        created_by=user.user_id,
        idempotency_key=idempotency_key,
    )
    _invalidate_voice_cache(container, vp["profile_id"])
    return ok(
        {
            "job_id": job["job_id"],
            "voice_profile_id": voice_profile_id,
            "status": job["status"],
        }
    )


@router.post("/{voice_profile_id}/approve")
def approve_voice_profile(
    voice_profile_id: str,
    body: VoiceApproveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    vp = _get_authorized_voice(container, voice_profile_id, user, FamilyRole.OWNER)
    if vp["status"] in (VoiceProfileStatus.DELETED.value, VoiceProfileStatus.REVOKED.value):
        raise ConflictError("VOICE_PROFILE_REVOKED", "Revoked or deleted voice profiles cannot be approved.")
    if body.approved and vp["status"] != VoiceProfileStatus.READY.value:
        raise ConflictError(
            "VOICE_PROFILE_NOT_READY",
            "Only voice profiles in 'ready' status can be approved.",
        )
    if not body.approved and vp["status"] not in (
        VoiceProfileStatus.READY.value,
        VoiceProfileStatus.APPROVED.value,
    ):
        raise ConflictError(
            "VOICE_PROFILE_NOT_READY",
            "This voice profile cannot be unapproved in its current state.",
        )
    if not container.repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value):
        raise ForbiddenError("Voice cloning consent is required.", code="VOICE_CONSENT_REQUIRED")

    now_iso = datetime.now(timezone.utc).isoformat()
    new_status = VoiceProfileStatus.APPROVED.value if body.approved else VoiceProfileStatus.READY.value
    updated = container.repo.update_voice_profile(
        voice_profile_id,
        {
            "approved": body.approved,
            "approved_by": user.user_id if body.approved else None,
            "approved_at": now_iso if body.approved else None,
            "status": new_status,
        },
    )
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="voice_profile.approved" if body.approved else "voice_profile.unapproved",
        resource_type="voice_profile",
        resource_id=voice_profile_id,
        profile_id=vp["profile_id"],
    )
    _invalidate_voice_cache(container, vp["profile_id"])
    return ok(_sanitize_voice_profile(updated, container, has_consent=True))


@router.delete("/{voice_profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_voice_profile(
    voice_profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    vp = _get_authorized_voice(container, voice_profile_id, user, FamilyRole.OWNER)
    container.deletion.revoke_and_delete_voice(
        voice_profile=vp,
        actor_user_id=user.user_id,
    )
    _invalidate_voice_cache(container, vp["profile_id"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)
