from fastapi import APIRouter, Body, Depends, Query, status

from core.cache import (
    PROFILE_STATS_TTL_SECONDS,
    profile_stats_key,
    signed_url_prefix,
    timeline_prefix,
)
from core.deps import (
    AppContainer,
    get_container,
    require_profile_access,
    require_profile_access_with_role,
)
from core.errors import BadRequestError, ForbiddenError, PayloadTooLargeError
from core.responses import ok, paginated
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, JobType, ProfileStatus
from schemas.profiles import ProfileCreateRequest, ProfileUpdateRequest
from services.audit import record_audit_event

router = APIRouter(prefix="/profiles", tags=["Profiles"])

_MAX_PHOTO_BYTES = 2 * 1024 * 1024


def _get_profile_stats(container: AppContainer, profile_id: str, *, include_latest: bool = True) -> dict:
    key = profile_stats_key(profile_id)
    cached = container.cache.get(key)
    if cached is not None and (not include_latest or "last_recorded_at" in cached):
        return cached
    repo = container.repo
    mem_fut = container.db_pool.submit(repo.count_profile_memories, profile_id)
    rec_fut = container.db_pool.submit(repo.count_profile_recordings, profile_id)
    latest_fut = container.db_pool.submit(repo.latest_recording_at, profile_id) if include_latest else None
    stats = {
        "memory_count": mem_fut.result(),
        "recording_count": rec_fut.result(),
    }
    if latest_fut is not None:
        stats["last_recorded_at"] = latest_fut.result()
    container.cache.set(key, stats, PROFILE_STATS_TTL_SECONDS)
    return stats


def _photo_path(profile_id: str) -> str:
    return f"portraits/{profile_id}.jpg"


@router.post("", status_code=status.HTTP_201_CREATED)
def create_profile(
    body: ProfileCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    profile = container.repo.create_profile(
        body.model_dump(mode="json"),
        owner_user_id=user.user_id,
    )
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="profile.created",
        resource_type="profile",
        resource_id=profile["profile_id"],
        profile_id=profile["profile_id"],
    )
    return ok(
        {
            "profile_id": profile["profile_id"],
            "display_name": profile["display_name"],
            "full_name": profile.get("full_name"),
            "preferred_language": profile["preferred_language"],
            "date_of_birth": profile.get("date_of_birth"),
            "description": profile.get("description"),
            "created_at": profile["created_at"],
            "updated_at": profile["updated_at"],
        }
    )


@router.get("")
def list_profiles(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    items, total = container.repo.list_profiles_for_user(user.user_id, page=page, limit=limit)
    futures = [
        container.db_pool.submit(_get_profile_stats, container, p["profile_id"], include_latest=True)
        for p in items
    ]
    enriched = [
        {
            "profile_id": p["profile_id"],
            "display_name": p["display_name"],
            "full_name": p.get("full_name"),
            "preferred_language": p["preferred_language"],
            "description": p.get("description"),
            "memory_count": stat["memory_count"],
            "recording_count": stat["recording_count"],
            "last_recorded_at": stat.get("last_recorded_at"),
            "created_at": p["created_at"],
            "updated_at": p["updated_at"],
        }
        for p, fut in zip(items, futures)
        for stat in (fut.result(),)
    ]
    return paginated(enriched, page=page, limit=limit, total=total)


@router.get("/{profile_id}")
def get_profile(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    # Parallel auth fetch eliminates the duplicate get_member_role round trip.
    profile, role = require_profile_access_with_role(container, profile_id, user, FamilyRole.VIEWER)
    stats_fut = container.db_pool.submit(
        _get_profile_stats, container, profile_id, include_latest=False
    )
    consents_fut = container.db_pool.submit(container.repo.get_latest_consents, profile_id)
    members_fut = (
        container.db_pool.submit(container.repo.list_family_members, profile_id)
        if role == FamilyRole.OWNER.value
        else None
    )
    stats = stats_fut.result()
    consents = consents_fut.result()
    members = members_fut.result() if members_fut is not None else []
    return ok(
        {
            "profile_id": profile["profile_id"],
            "display_name": profile["display_name"],
            "full_name": profile.get("full_name"),
            "preferred_language": profile["preferred_language"],
            "date_of_birth": profile.get("date_of_birth"),
            "description": profile.get("description"),
            "memory_count": stats["memory_count"],
            "recording_count": stats["recording_count"],
            "consents": consents,
            "role": role,
            "family_members": members,
            "created_at": profile["created_at"],
            "updated_at": profile["updated_at"],
        }
    )


@router.patch("/{profile_id}")
def update_profile(
    profile_id: str,
    body: ProfileUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.EDITOR)
    updates = body.model_dump(exclude_unset=True, mode="json")
    updated = container.repo.update_profile(profile_id, updates) if updates else container.repo.get_profile(profile_id)
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="profile.updated",
        resource_type="profile",
        resource_id=profile_id,
        profile_id=profile_id,
        metadata={"updated_fields": sorted(updates.keys())},
    )
    return ok(updated)


@router.delete("/{profile_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_profile(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.OWNER)
    container.repo.update_profile(profile_id, {"status": ProfileStatus.DELETING.value})
    container.cache.delete(profile_stats_key(profile_id))
    container.cache.invalidate_prefix(timeline_prefix(profile_id))
    container.cache.invalidate_prefix(signed_url_prefix(profile_id))
    job, _ = container.job_runner.enqueue(
        profile_id=profile_id,
        job_type=JobType.PROFILE_DELETION,
        payload={"profile_id": profile_id, "actor_user_id": user.user_id},
        created_by=user.user_id,
    )
    return ok(
        {
            "job_id": job["job_id"],
            "profile_id": profile_id,
            "status": job["status"],
            "job_type": job["job_type"],
        }
    )


@router.get("/{profile_id}/photo")
def get_photo(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    bucket = container.settings.supabase_storage_bucket_recordings
    path = _photo_path(profile_id)
    url = None
    if container.storage.object_exists(bucket, path):
        url = container.storage.create_signed_download_url(bucket, path, 3600)
    return ok({"photo_url": url})


@router.post("/{profile_id}/photo")
def upload_photo(
    profile_id: str,
    photo: bytes = Body(..., media_type="image/jpeg"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Keep one portrait per person in private storage."""
    require_profile_access(container, profile_id, user, FamilyRole.EDITOR)
    if not container.repo.has_active_consent(profile_id, ConsentType.STORY_STORAGE.value):
        raise ForbiddenError("Permission to store their stories is required.", code="STORY_CONSENT_REQUIRED")
    if len(photo) > _MAX_PHOTO_BYTES:
        raise PayloadTooLargeError("PHOTO_TOO_LARGE", "Please choose a smaller photograph.")
    if photo[:3] != b"\xff\xd8\xff":
        raise BadRequestError("INVALID_PHOTO", "The photograph must be a JPEG image.")
    bucket = container.settings.supabase_storage_bucket_recordings
    container.storage.upload_bytes(bucket, _photo_path(profile_id), photo, "image/jpeg")
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="profile.photo_updated",
        resource_type="profile",
        resource_id=profile_id,
        profile_id=profile_id,
    )
    return ok({"photo_url": container.storage.create_signed_download_url(bucket, _photo_path(profile_id), 3600)})
