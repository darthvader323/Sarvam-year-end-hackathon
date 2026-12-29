from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query, Response, status

from core.cache import profile_stats_key, timeline_prefix
from core.deps import AppContainer, get_container, require_profile_access
from core.errors import ForbiddenError, NotFoundError
from core.responses import ok, paginated
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, JobType, VerificationStatus
from schemas.memories import (
    ExtractMemoriesRequest,
    MemoryUpdateRequest,
    MemoryVerifyRequest,
)
from services.audit import record_audit_event
from services.documents import author_of, is_document
from services.memory_extraction import reindex_memory_chunks

router = APIRouter(tags=["Memories"])


def _get_authorized_memory(
    container: AppContainer,
    memory_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> dict:
    mem = container.repo.get_memory(memory_id)
    if not mem:
        raise NotFoundError("MEMORY_NOT_FOUND", "The requested memory could not be found.")
    require_profile_access(container, mem["profile_id"], user, minimum_role)
    return mem


@router.post(
    "/recordings/{recording_id}/extract-memories",
    status_code=status.HTTP_202_ACCEPTED,
)
def start_memory_extraction(
    recording_id: str,
    body: ExtractMemoriesRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    rec = container.repo.get_recording(recording_id)
    if not rec:
        raise NotFoundError("RECORDING_NOT_FOUND", "The requested recording could not be found.")
    require_profile_access(container, rec["profile_id"], user, FamilyRole.EDITOR)
    if not container.repo.has_active_consent(rec["profile_id"], ConsentType.STORY_STORAGE.value):
        raise ForbiddenError(
            "Story storage consent is required for memory extraction.",
            code="STORY_CONSENT_REQUIRED",
        )

    transcript = (
        container.repo.get_transcript(body.transcript_id)
        if body.transcript_id
        else container.repo.get_latest_transcript_for_recording(recording_id)
    )
    if not transcript or transcript["recording_id"] != recording_id:
        raise NotFoundError(
            "TRANSCRIPT_NOT_FOUND",
            "A stored transcript is required before extracting memories.",
        )

    job, _ = container.job_runner.enqueue(
        profile_id=rec["profile_id"],
        job_type=JobType.MEMORY_EXTRACTION,
        payload={
            "recording_id": recording_id,
            "transcript_id": transcript["transcript_id"],
            "extraction_version": body.extraction_version,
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


@router.get("/memories")
def list_memories(
    profile_id: str = Query(...),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    columns = "memory_id,profile_id,title,summary,category,language,verification_status,source_recording_id,created_at,updated_at"
    items, total = container.repo.list_memories(
        profile_id,
        category=category,
        search=search,
        verification_status=verification_status,
        page=page,
        limit=limit,
        columns=columns,
    )
    summarized = [
        {
            "memory_id": m["memory_id"],
            "profile_id": m["profile_id"],
            "title": m["title"],
            "summary": m["summary"],
            "category": m.get("category"),
            "language": m["language"],
            "verification_status": m["verification_status"],
            "source_recording_id": m["source_recording_id"],
            "created_at": m["created_at"],
            "updated_at": m["updated_at"],
        }
        for m in items
    ]
    return paginated(summarized, page=page, limit=limit, total=total)


# NOTE: /memories/search MUST remain declared before /memories/{memory_id}.
@router.get("/memories/search")
def search_memories(
    profile_id: str = Query(...),
    q: str = Query(min_length=1, max_length=500),
    include_unverified: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    profile = require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    retrieval_res = container.retrieval.retrieve(
        profile_id=profile_id,
        query=q,
        profile_language=profile.get("preferred_language") or "hi-IN",
        verified_only=not include_unverified,
    )
    total = len(retrieval_res.candidates)
    start = (page - 1) * limit
    page_items = [
        {
            "memory_id": c.memory_id,
            "profile_id": profile_id,
            "source_recording_id": c.recording_id,
            "title": c.title,
            "summary": c.summary,
            "excerpt": c.excerpt,
            "language": c.language,
            "start_seconds": c.start_seconds,
            "end_seconds": c.end_seconds,
            "relevance_score": c.score,
        }
        for c in retrieval_res.candidates[start : start + limit]
    ]
    return paginated(page_items, page=page, limit=limit, total=total)


@router.get("/memories/{memory_id}")
def get_memory_detail(
    memory_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = _get_authorized_memory(container, memory_id, user, FamilyRole.VIEWER)
    entities = container.repo.list_entities_for_memory(memory_id)
    events = container.repo.list_events_for_memory(memory_id)
    transcript = (
        container.repo.get_transcript(mem["source_transcript_id"])
        if mem.get("source_transcript_id")
        else container.repo.get_latest_transcript_for_recording(mem["source_recording_id"])
    )
    source = container.repo.get_recording(mem["source_recording_id"])
    return ok(
        {
            **mem,
            "source_document": {
                "recording_id": source["recording_id"], "title": source.get("title"), "author": author_of(source),
            } if is_document(source) else None,
            "people": [e for e in entities if e.get("entity_type") == "person"],
            "places": [e for e in entities if e.get("entity_type") == "place"],
            "events": events,
            "original_text": transcript["verbatim_transcript"] if transcript else None,
            "cleaned_text": transcript.get("cleaned_transcript") if transcript else None,
        }
    )


@router.patch("/memories/{memory_id}")
def update_memory(
    memory_id: str,
    body: MemoryUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = _get_authorized_memory(container, memory_id, user, FamilyRole.EDITOR)
    # Editable extracted fields ONLY — original recordings & verbatim transcripts are never touched.
    updates = body.model_dump(exclude_unset=True, mode="json")
    updated = container.repo.update_memory(memory_id, updates) if updates else mem
    if updated and any(field in updates for field in ("title", "summary")):
        reindex_memory_chunks(container.repo, updated)
    container.cache.invalidate_prefix(timeline_prefix(mem["profile_id"]))
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="memory.updated",
        resource_type="memory",
        resource_id=memory_id,
        profile_id=mem["profile_id"],
        metadata={"updated_fields": sorted(updates.keys())},
    )
    return ok(updated)


@router.post("/memories/{memory_id}/verify")
def verify_memory(
    memory_id: str,
    body: MemoryVerifyRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = _get_authorized_memory(container, memory_id, user, FamilyRole.EDITOR)
    if body.verification_status is not None:
        new_status = body.verification_status.value
    else:
        new_status = (
            VerificationStatus.VERIFIED.value
            if body.reviewed
            else VerificationStatus.NEEDS_REVIEW.value
        )
    now_iso = datetime.now(timezone.utc).isoformat()
    container.repo.update_memory(
        memory_id,
        {
            "verification_status": new_status,
            "verified_by": user.user_id,
            "verified_at": now_iso,
            "review_note": body.review_note,
        },
    )
    container.repo.update_events_verification_for_memory(memory_id, new_status)
    container.cache.invalidate_prefix(timeline_prefix(mem["profile_id"]))
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="memory.verified",
        resource_type="memory",
        resource_id=memory_id,
        profile_id=mem["profile_id"],
        metadata={"verification_status": new_status},
    )
    return ok(
        {
            "memory_id": memory_id,
            "verification_status": new_status,
            "verified_by": user.user_id,
            "verified_at": now_iso,
        }
    )


@router.get("/memories/{memory_id}/sources")
def get_memory_sources(
    memory_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = _get_authorized_memory(container, memory_id, user, FamilyRole.VIEWER)
    rec = container.repo.get_recording(mem["source_recording_id"])
    audio_url = None
    if rec and not is_document(rec) and rec.get("storage_path") and rec.get("status") not in ("created", "uploading"):
        audio_url = container.storage.create_signed_download_url(
            container.settings.supabase_storage_bucket_recordings,
            rec["storage_path"],
            container.settings.signed_url_expires_seconds,
        )
    return ok(
        {
            "memory_id": memory_id,
            "recording_id": mem["source_recording_id"],
            "transcript_id": mem.get("source_transcript_id"),
            "source_evidence": mem.get("source_evidence") or [],
            "audio_url": audio_url,
            "expires_in": container.settings.signed_url_expires_seconds if audio_url else None,
        }
    )


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = _get_authorized_memory(container, memory_id, user, FamilyRole.OWNER)
    container.repo.delete_memory(memory_id)
    container.cache.delete(profile_stats_key(mem["profile_id"]))
    container.cache.invalidate_prefix(timeline_prefix(mem["profile_id"]))
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="memory.deleted",
        resource_type="memory",
        resource_id=memory_id,
        profile_id=mem["profile_id"],
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
