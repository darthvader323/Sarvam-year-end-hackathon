from fastapi import APIRouter, Depends, Query, status

from core.deps import AppContainer, get_container, require_profile_access
from core.responses import ok, paginated
from core.security import AuthenticatedUser, get_current_user
from models.enums import FamilyRole, JobType, ProfileStatus
from schemas.profiles import ProfileCreateRequest, ProfileUpdateRequest
from services.audit import record_audit_event

router = APIRouter(prefix="/profiles", tags=["Profiles"])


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
    enriched = [
        {
            "profile_id": p["profile_id"],
            "display_name": p["display_name"],
            "full_name": p.get("full_name"),
            "preferred_language": p["preferred_language"],
            "memory_count": container.repo.count_profile_memories(p["profile_id"]),
            "recording_count": container.repo.count_profile_recordings(p["profile_id"]),
            "created_at": p["created_at"],
            "updated_at": p["updated_at"],
        }
        for p in items
    ]
    return paginated(enriched, page=page, limit=limit, total=total)


@router.get("/{profile_id}")
def get_profile(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    profile = require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    role = container.repo.get_member_role(profile_id, user.user_id)
    members = (
        container.repo.list_family_members(profile_id)
        if role == FamilyRole.OWNER.value
        else []
    )
    return ok(
        {
            "profile_id": profile["profile_id"],
            "display_name": profile["display_name"],
            "full_name": profile.get("full_name"),
            "preferred_language": profile["preferred_language"],
            "date_of_birth": profile.get("date_of_birth"),
            "description": profile.get("description"),
            "memory_count": container.repo.count_profile_memories(profile_id),
            "recording_count": container.repo.count_profile_recordings(profile_id),
            "consents": container.repo.get_latest_consents(profile_id),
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
