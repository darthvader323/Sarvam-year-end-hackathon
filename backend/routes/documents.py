"""Letters, diaries, certificates and notes that are part of someone's story."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Query, status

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
from services.audit import record_audit_event
from services.documents import AUTHORS, DOCUMENT, MAX_BYTES, author_of, file_kind, is_document

router = APIRouter(prefix="/documents", tags=["Documents"])


def _document(container: AppContainer, document_id: str, user: AuthenticatedUser, role: FamilyRole) -> dict:
    source = container.repo.get_recording(document_id)
    if not source or not is_document(source):
        raise NotFoundError("DOCUMENT_NOT_FOUND", "That document could not be found.")
    require_profile_access(container, source["profile_id"], user, role)
    return source


def _require_consent(container: AppContainer, profile_id: str) -> None:
    if not container.repo.has_active_consent(profile_id, ConsentType.STORY_STORAGE.value):
        raise ForbiddenError("Permission to store their stories is required.", code="STORY_CONSENT_REQUIRED")


def _read(container: AppContainer, source: dict, user_id: str, attempt: int) -> str:
    job, _ = container.job_runner.enqueue(
        profile_id=source["profile_id"],
        job_type=JobType.DOCUMENT_READING,
        payload={"recording_id": source["recording_id"], "attempt": attempt},
        created_by=user_id,
    )
    return job["job_id"]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def add_document(
    profile_id: str = Query(...),
    author: str = Query(...),
    language: str = Query(..., pattern=r"^[a-z]{2,3}-IN$"),
    writing: str = Query(default="mixed", pattern="^(printed|handwritten|mixed)$"),
    title: str = Query(default="", max_length=120),
    data: bytes = Body(..., media_type="application/octet-stream"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.EDITOR)
    _require_consent(container, profile_id)
    if author not in AUTHORS:
        raise BadRequestError("INVALID_AUTHOR", "Say who wrote the document.")
    if len(data) > MAX_BYTES:
        raise PayloadTooLargeError("Please choose a file under 15 MB.")
    kind = file_kind(data)
    if not kind:
        raise UnsupportedMediaTypeError("Choose a JPEG or PNG photograph, or a PDF.")
    digest = hashlib.sha256(data).hexdigest()
    for other in container.repo.list_recordings_for_profile(profile_id):
        if is_document(other) and (other.get("document_meta") or {}).get("sha256") == digest:
            raise ConflictError("DOCUMENT_ALREADY_EXISTS", "This exact file has already been added.")

    mime, extension = kind
    document_id = str(uuid.uuid4())
    path = f"profiles/{profile_id}/documents/{document_id}.{extension}"
    container.storage.upload_bytes(container.settings.supabase_storage_bucket_recordings, path, data, mime)
    try:
        source = container.repo.create_recording(
            {
                "recording_id": document_id,
                "profile_id": profile_id,
                "interview_id": None,
                "title": title.strip() or "A document",
                "recording_type": DOCUMENT,
                "category": None,
                "storage_path": path,
                "mime_type": mime,
                "file_size_bytes": len(data),
                "duration_seconds": None,
                "language_hint": language,
                "status": RecordingStatus.UPLOADED.value,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
                "created_by": user.user_id,
                "document_meta": {"author": author, "writing": writing, "sha256": digest},
            }
        )
    except Exception:
        container.storage.delete_object(container.settings.supabase_storage_bucket_recordings, path)
        raise
    record_audit_event(container.repo, actor_user_id=user.user_id, action="document.added", resource_type="recording", resource_id=document_id, profile_id=profile_id)
    return ok({"document_id": document_id, "job_id": _read(container, source, user.user_id, 1)})


@router.get("")
def list_documents(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.EDITOR)
    memories, _ = container.repo.list_memories(profile_id, page=1, limit=100)
    used = [m.get("source_recording_id") for m in memories]
    items = []
    for source in container.repo.list_recordings_for_profile(profile_id):
        if not is_document(source):
            continue
        meta = source.get("document_meta") or {}
        items.append(
            {
                "document_id": source["recording_id"],
                "title": source.get("title"),
                "author": author_of(source),
                "status": source["status"],
                "pages": meta.get("pages"),
                "partial": bool(meta.get("partial")),
                "hidden_numbers": meta.get("hidden_numbers") or 0,
                "memory_count": used.count(source["recording_id"]),
                "created_at": source["created_at"],
            }
        )
    return ok(items)


@router.get("/{document_id}/file")
def document_file(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    # The original can show numbers that are hidden in the text, so viewers do not get it.
    source = _document(container, document_id, user, FamilyRole.EDITOR)
    url = container.storage.create_signed_download_url(
        container.settings.supabase_storage_bucket_recordings, source["storage_path"], container.settings.signed_url_expires_seconds
    )
    return ok({"file_url": url})


@router.post("/{document_id}/read", status_code=status.HTTP_202_ACCEPTED)
def read_again(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    source = _document(container, document_id, user, FamilyRole.EDITOR)
    _require_consent(container, source["profile_id"])
    if source["status"] != RecordingStatus.FAILED.value or container.repo.get_latest_transcript_for_recording(document_id):
        raise ConflictError("DOCUMENT_ALREADY_READ", "This document does not need reading again.")
    return ok({"document_id": document_id, "job_id": _read(container, source, user.user_id, int(datetime.now(timezone.utc).timestamp()))})


@router.delete("/{document_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_document(
    document_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    source = _document(container, document_id, user, FamilyRole.EDITOR)
    if container.repo.get_member_role(source["profile_id"], user.user_id) != FamilyRole.OWNER.value:
        # An editor may take back their own upload before it becomes part of the story.
        memories, _ = container.repo.list_memories(source["profile_id"], page=1, limit=100)
        if source["created_by"] != user.user_id or any(m.get("source_recording_id") == document_id for m in memories):
            raise ForbiddenError("Only an owner can delete this document.")
    container.repo.update_recording(document_id, {"status": RecordingStatus.DELETING.value})
    job, _ = container.job_runner.enqueue(
        profile_id=source["profile_id"],
        job_type=JobType.RECORDING_DELETION,
        payload={"recording_id": document_id, "profile_id": source["profile_id"], "actor_user_id": user.user_id},
        created_by=user.user_id,
    )
    return ok({"document_id": document_id, "job_id": job["job_id"]})
