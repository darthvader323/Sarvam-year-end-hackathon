from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, status

from core.cache import profile_stats_key, timeline_prefix
from core.deps import AppContainer, get_container, require_profile_access
from core.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, JobType, RecordingStatus
from schemas.recordings import (
    CompleteUploadRequest,
    RecordingCreateRequest,
    UploadUrlRequest,
)
from schemas.transcriptions import TranscribeRequest, TranscriptCorrectionRequest
from services.audit import record_audit_event
from services.storage import (
    canonical_mime,
    extension_for_mime,
    probe_audio_duration_seconds,
    verify_audio_magic_bytes,
)

from services.documents import MAX_TEXT, is_document
from services.redaction import hide_numbers

router = APIRouter(prefix="/recordings", tags=["Recordings & Transcription"])


def _get_authorized_recording(
    container: AppContainer,
    recording_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> dict:
    rec = container.repo.get_recording(recording_id)
    if not rec:
        raise NotFoundError("RECORDING_NOT_FOUND", "The requested recording could not be found.")
    require_profile_access(container, rec["profile_id"], user, minimum_role)
    return rec


@router.post("", status_code=status.HTTP_201_CREATED)
def create_recording(
    body: RecordingCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, body.profile_id, user, FamilyRole.EDITOR)
    if not container.repo.has_active_consent(body.profile_id, ConsentType.STORY_STORAGE.value):
        raise ForbiddenError(
            "Explicit story_storage consent is required before creating a recording.",
            code="STORY_CONSENT_REQUIRED",
        )
    if body.recording_type.value == "document":
        raise BadRequestError("USE_DOCUMENTS", "Add documents through the documents endpoint.")
    mime = body.mime_type.lower().strip()
    if mime not in container.settings.allowed_audio_mime_types:
        raise UnsupportedMediaTypeError(f"Audio media type '{mime}' is not supported.")

    if body.interview_id:
        interview = container.repo.get_interview(body.interview_id)
        if not interview or interview["profile_id"] != body.profile_id:
            raise BadRequestError("INVALID_INTERVIEW", "Interview does not belong to this profile.")

    ext = extension_for_mime(mime)
    # Create record first, then compute canonical profile-scoped storage path
    import uuid

    recording_id = str(uuid.uuid4())
    storage_path = f"profiles/{body.profile_id}/recordings/{recording_id}.{ext}"

    rec = container.repo.create_recording(
        {
            "recording_id": recording_id,
            "profile_id": body.profile_id,
            "interview_id": body.interview_id,
            "title": body.title,
            "recording_type": body.recording_type.value,
            "category": body.category,
            "storage_path": storage_path,
            "mime_type": mime,
            "file_size_bytes": None,
            "duration_seconds": body.duration_seconds,
            "language_hint": body.language_hint,
            "status": RecordingStatus.CREATED.value,
            "uploaded_at": None,
            "created_by": user.user_id,
        }
    )
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="recording.created",
        resource_type="recording",
        resource_id=rec["recording_id"],
        profile_id=body.profile_id,
    )
    container.cache.delete(profile_stats_key(body.profile_id))
    return ok(
        {
            "recording_id": rec["recording_id"],
            "profile_id": rec["profile_id"],
            "status": rec["status"],
            "created_at": rec["created_at"],
        }
    )


@router.get("")
def list_recordings(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    fields = ("recording_id", "title", "recording_type", "category", "status", "duration_seconds", "created_at")
    return ok(
        [
            {key: rec.get(key) for key in fields}
            for rec in container.repo.list_recordings_for_profile(
                profile_id, columns=",".join(fields)
            )
            if not is_document(rec)
        ]
    )


@router.post("/{recording_id}/upload-url")
def generate_upload_url(
    recording_id: str,
    body: UploadUrlRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.EDITOR)
    if rec["status"] not in (RecordingStatus.CREATED.value, RecordingStatus.UPLOADING.value):
        raise ConflictError(
            "UPLOAD_ALREADY_COMPLETED",
            "This recording has already been uploaded.",
        )
    mime = body.mime_type.lower().strip()
    if mime not in container.settings.allowed_audio_mime_types:
        raise UnsupportedMediaTypeError(f"Audio media type '{mime}' is not supported.")
    if body.file_size_bytes > container.settings.max_upload_size_bytes:
        raise PayloadTooLargeError(
            f"File exceeds maximum allowed size of {container.settings.max_upload_size_bytes} bytes."
        )

    signed = container.storage.create_signed_upload_url(
        container.settings.supabase_storage_bucket_recordings,
        rec["storage_path"],
        container.settings.signed_url_expires_seconds,
    )
    container.repo.update_recording(
        recording_id,
        {"status": RecordingStatus.UPLOADING.value, "mime_type": mime},
    )
    return ok(signed)


@router.post("/{recording_id}/complete-upload")
def complete_upload(
    recording_id: str,
    body: CompleteUploadRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.EDITOR)
    if rec["status"] not in (RecordingStatus.CREATED.value, RecordingStatus.UPLOADING.value):
        raise ConflictError(
            "UPLOAD_ALREADY_COMPLETED",
            "Upload completion has already been recorded for this item.",
        )

    # Never trust a frontend-supplied path without matching the canonical server-issued path.
    if body.storage_path != rec["storage_path"]:
        raise BadRequestError(
            "INVALID_STORAGE_PATH",
            "Supplied storage path does not match the expected recording path.",
        )
    if body.file_size_bytes > container.settings.max_upload_size_bytes:
        raise PayloadTooLargeError("Uploaded file exceeds maximum allowed size.")

    obj_info = container.storage.object_exists(
        container.settings.supabase_storage_bucket_recordings,
        rec["storage_path"],
    )
    if obj_info is None:
        raise BadRequestError(
            "UPLOAD_NOT_FOUND",
            "Uploaded audio object could not be verified in private storage.",
        )

    actual_size = obj_info.get("size")
    if actual_size is None or int(actual_size) <= 0:
        raise BadRequestError(
            "UPLOAD_SIZE_UNVERIFIABLE",
            "Could not verify the actual uploaded file size from private storage.",
        )
    actual_size = int(actual_size)
    if actual_size > container.settings.max_upload_size_bytes:
        raise PayloadTooLargeError("Stored audio exceeds maximum allowed size.")

    stored_mime = obj_info.get("content_type")
    if stored_mime and canonical_mime(stored_mime) != canonical_mime(rec["mime_type"]):
        raise UnsupportedMediaTypeError(
            f"Uploaded file content type '{stored_mime}' does not match declared type '{rec['mime_type']}'."
        )

    # Verify actual file signature (magic bytes) and independently measure duration
    audio_bytes = container.storage.download_bytes(
        container.settings.supabase_storage_bucket_recordings,
        rec["storage_path"],
    )
    if len(audio_bytes) > container.settings.max_upload_size_bytes:
        raise PayloadTooLargeError("Stored audio exceeds maximum allowed size.")
    if not verify_audio_magic_bytes(audio_bytes, rec["mime_type"]):
        raise UnsupportedMediaTypeError(
            "Uploaded file contents do not match the declared audio format."
        )
    actual_size = len(audio_bytes)
    measured_duration = probe_audio_duration_seconds(audio_bytes, rec["mime_type"])

    now_iso = datetime.now(timezone.utc).isoformat()
    updates = {
        "status": RecordingStatus.UPLOADED.value,
        "file_size_bytes": actual_size,
        "uploaded_at": now_iso,
    }
    if measured_duration is not None:
        # Prefer server-measured audio duration over client-supplied value
        updates["duration_seconds"] = measured_duration
    elif body.duration_seconds is not None:
        updates["duration_seconds"] = body.duration_seconds
    updated = container.repo.update_recording(recording_id, updates)
    return ok(
        {
            "recording_id": updated["recording_id"],
            "status": updated["status"],
            "uploaded_at": updated["uploaded_at"],
        }
    )


@router.get("/{recording_id}")
def get_recording(
    recording_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.VIEWER)
    transcript = container.repo.get_latest_transcript_for_recording(recording_id)
    memories, mem_total = container.repo.list_memories(rec["profile_id"], page=1, limit=100)
    extraction_count = sum(1 for m in memories if m.get("source_recording_id") == recording_id)
    return ok(
        {
            "recording_id": rec["recording_id"],
            "profile_id": rec["profile_id"],
            "title": rec.get("title"),
            "recording_type": rec.get("recording_type"),
            "category": rec.get("category"),
            "storage_path": rec["storage_path"],
            "duration_seconds": rec.get("duration_seconds"),
            "mime_type": rec["mime_type"],
            "file_size_bytes": rec.get("file_size_bytes"),
            "language_hint": rec.get("language_hint"),
            "status": rec["status"],
            "transcript_status": transcript["status"] if transcript else "none",
            "transcript_id": transcript["transcript_id"] if transcript else None,
            "extracted_memory_count": extraction_count,
            "uploaded_at": rec.get("uploaded_at"),
            "created_at": rec["created_at"],
        }
    )


@router.get("/{recording_id}/audio-url")
def get_audio_url(
    recording_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.VIEWER)
    if is_document(rec):
        raise BadRequestError("NOT_AUDIO", "This is a document, not a recording.")
    if rec["status"] in (RecordingStatus.CREATED.value, RecordingStatus.UPLOADING.value):
        raise ConflictError("RECORDING_NOT_UPLOADED", "Recording audio has not been uploaded yet.")
    signed_url = container.storage.create_signed_download_url(
        container.settings.supabase_storage_bucket_recordings,
        rec["storage_path"],
        container.settings.signed_url_expires_seconds,
    )
    return ok(
        {
            "recording_id": recording_id,
            "audio_url": signed_url,
            "expires_in": container.settings.signed_url_expires_seconds,
        }
    )


@router.delete("/{recording_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_recording(
    recording_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.OWNER)
    container.repo.update_recording(recording_id, {"status": RecordingStatus.DELETING.value})
    container.cache.delete(profile_stats_key(rec["profile_id"]))
    container.cache.invalidate_prefix(timeline_prefix(rec["profile_id"]))
    job, _ = container.job_runner.enqueue(
        profile_id=rec["profile_id"],
        job_type=JobType.RECORDING_DELETION,
        payload={
            "recording_id": recording_id,
            "profile_id": rec["profile_id"],
            "actor_user_id": user.user_id,
        },
        created_by=user.user_id,
    )
    return ok(
        {
            "job_id": job["job_id"],
            "recording_id": recording_id,
            "status": job["status"],
            "job_type": job["job_type"],
        }
    )


# ---- Module D: Saaras Transcription ----
@router.post("/{recording_id}/transcribe", status_code=status.HTTP_202_ACCEPTED)
def start_transcription(
    recording_id: str,
    body: TranscribeRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.EDITOR)
    if not container.repo.has_active_consent(rec["profile_id"], ConsentType.STORY_STORAGE.value):
        raise ForbiddenError(
            "Story storage consent is required for transcription.",
            code="STORY_CONSENT_REQUIRED",
        )
    if is_document(rec):
        raise BadRequestError("NOT_AUDIO", "This is a document, not a recording.")
    if rec["status"] in (RecordingStatus.CREATED.value, RecordingStatus.UPLOADING.value):
        raise ConflictError(
            "RECORDING_NOT_UPLOADED",
            "Upload must be completed before starting transcription.",
        )

    job, _ = container.job_runner.enqueue(
        profile_id=rec["profile_id"],
        job_type=JobType.TRANSCRIPTION,
        payload={
            "recording_id": recording_id,
            "mode": body.mode.value,
            "language_code": body.language_code,
            "clean_transcript": body.clean_transcript,
            "keyterms": body.keyterms,
        },
        created_by=user.user_id,
        idempotency_key=idempotency_key,
    )
    return ok(
        {
            "job_id": job["job_id"],
            "recording_id": recording_id,
            "status": job["status"],
            "job_type": job["job_type"],
        }
    )


@router.get("/{recording_id}/transcript")
def get_transcript(
    recording_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.VIEWER)
    # A document's full text is checked by someone who can edit before the family relies on it.
    if is_document(rec):
        _get_authorized_recording(container, recording_id, user, FamilyRole.EDITOR)
    transcript = container.repo.get_latest_transcript_for_recording(recording_id)
    if not transcript:
        raise NotFoundError(
            "TRANSCRIPT_NOT_FOUND",
            "No transcript is available for this recording yet.",
        )
    return ok(
        {
            "transcript_id": transcript["transcript_id"],
            "recording_id": transcript["recording_id"],
            "language": transcript["language"],
            "verbatim_transcript": transcript["verbatim_transcript"],
            "cleaned_transcript": transcript.get("cleaned_transcript"),
            "segments": transcript.get("segments") or [],
            "status": transcript["status"],
            "created_at": transcript["created_at"],
        }
    )


@router.post("/{recording_id}/transcript", status_code=status.HTTP_201_CREATED)
def correct_transcript(
    recording_id: str,
    body: TranscriptCorrectionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Save a human correction as a new version; the machine transcript is kept."""
    rec = _get_authorized_recording(container, recording_id, user, FamilyRole.EDITOR)
    original = container.repo.get_latest_transcript_for_recording(recording_id)
    if not original:
        raise NotFoundError("TRANSCRIPT_NOT_FOUND", "No transcript is available for this recording yet.")
    text = body.text.strip()
    if is_document(rec):
        memories, _ = container.repo.list_memories(rec["profile_id"], page=1, limit=100)
        if any(m.get("source_recording_id") == recording_id for m in memories):
            raise ConflictError("DOCUMENT_ALREADY_ADDED", "This document is already part of their story. Delete it and add it again to change its words.")
        if len(text) > MAX_TEXT:
            raise BadRequestError("DOCUMENT_TOO_LONG", "That is too much text for one document. Please add it in parts.")
        text, _ = hide_numbers(text)
    corrected = container.repo.create_transcript(
        {
            "recording_id": recording_id,
            "profile_id": rec["profile_id"],
            "language": original["language"],
            "mode": original.get("mode") or "transcribe",
            "verbatim_transcript": text,
            "cleaned_transcript": None,
            "segments": original.get("segments") or [],
            "provider_metadata": {"corrected_from": original["transcript_id"], "corrected_by": user.user_id},
            "status": "completed",
        }
    )
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="transcript.corrected",
        resource_type="recording",
        resource_id=recording_id,
        profile_id=rec["profile_id"],
    )
    return ok({"transcript_id": corrected["transcript_id"], "recording_id": recording_id})
