"""Invitations waiting for the signed-in person. Nothing is shared until they accept."""

from fastapi import APIRouter, Depends, Response, status

from core.deps import AppContainer, get_container
from core.errors import NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import ProfileStatus
from services.audit import record_audit_event

router = APIRouter(prefix="/invites", tags=["Family sharing"])


def _mine(container: AppContainer, user: AuthenticatedUser) -> list[dict]:
    # Supabase only issues a session for a confirmed address, so the token's email can be trusted.
    email = (user.email or "").strip().lower()
    return container.repo.list_invites_for_email(email) if email else []


def _find(container: AppContainer, user: AuthenticatedUser, invite_id: str) -> dict:
    for invite in _mine(container, user):
        if invite["invite_id"] == invite_id:
            return invite
    raise NotFoundError("INVITE_NOT_FOUND", "That invitation is no longer open.")


@router.get("")
def list_my_invites(
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    waiting = []
    for invite in _mine(container, user):
        profile = container.repo.get_profile(invite["profile_id"])
        if profile and profile.get("status") == ProfileStatus.ACTIVE.value:
            waiting.append(
                {
                    "invite_id": invite["invite_id"],
                    "profile_id": invite["profile_id"],
                    "person": profile["display_name"],
                    "role": invite["role"],
                    "invited_by": invite.get("invited_by_email"),
                }
            )
    return ok(waiting)


@router.post("/{invite_id}/accept")
def accept_invite(
    invite_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    invite = _find(container, user, invite_id)
    profile_id = invite["profile_id"]
    if container.repo.get_member_role(profile_id, user.user_id) is None:
        container.repo.add_family_member(profile_id, user.user_id, invite["role"], email=invite["email"])
    container.repo.delete_invite(invite_id)
    record_audit_event(
        container.repo, actor_user_id=user.user_id, action="member.joined", resource_type="family_member",
        resource_id=user.user_id, profile_id=profile_id, metadata={"role": invite["role"]},
    )
    return ok({"profile_id": profile_id})


@router.post("/{invite_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
def decline_invite(
    invite_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    invite = _find(container, user, invite_id)
    container.repo.delete_invite(invite_id)
    record_audit_event(
        container.repo, actor_user_id=user.user_id, action="member.declined", resource_type="family_member",
        resource_id=invite_id, profile_id=invite["profile_id"],
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
