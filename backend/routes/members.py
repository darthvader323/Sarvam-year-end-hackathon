"""Who in the family may see or add to a person's archive."""

from fastapi import APIRouter, Depends, status

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import ConflictError, ForbiddenError, NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import FamilyRole
from schemas.members import MemberInviteRequest, MemberRoleRequest
from services.audit import record_audit_event
from services.mailer import invitation_text, send_mail

router = APIRouter(prefix="/profiles/{profile_id}/members", tags=["Family sharing"])

_OWNER = FamilyRole.OWNER.value


def _audit(container: AppContainer, user: AuthenticatedUser, profile_id: str, action: str, target: str, role: str | None = None) -> None:
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action=action,
        resource_type="family_member",
        resource_id=target,
        profile_id=profile_id,
        metadata={"role": role} if role else {},
    )


def _find(container: AppContainer, profile_id: str, member_id: str) -> tuple[str, dict]:
    """A member is addressed by their user id, an invitation by its own id."""
    for member in container.repo.list_family_members(profile_id):
        if member["user_id"] == member_id:
            return "member", member
    for invite in container.repo.list_invites(profile_id):
        if invite["invite_id"] == member_id:
            return "invite", invite
    raise NotFoundError("MEMBER_NOT_FOUND", "That person is no longer on the list.")


def _keep_an_owner(container: AppContainer, profile_id: str, leaving: str) -> None:
    others = [m for m in container.repo.list_family_members(profile_id) if m["role"] == _OWNER and m["user_id"] != leaving]
    if not others:
        raise ConflictError("LAST_OWNER", "This is the only owner. Make someone else an owner first.")


@router.get("")
def list_members(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    role = container.repo.get_member_role(profile_id, user.user_id)
    members = container.repo.list_family_members(profile_id)
    invites = []
    # Only an owner sees who else has access.
    if role != _OWNER:
        members = [m for m in members if m["user_id"] == user.user_id]
    else:
        invites = container.repo.list_invites(profile_id)
    people = [
        {
            "id": m["user_id"],
            "email": m.get("email") or (user.email if m["user_id"] == user.user_id else None),
            "role": m["role"],
            "status": "joined",
            "you": m["user_id"] == user.user_id,
        }
        for m in members
    ] + [{"id": i["invite_id"], "email": i["email"], "role": i["role"], "status": "invited", "you": False} for i in invites]
    return ok({"role": role, "members": people})


@router.post("", status_code=status.HTTP_201_CREATED)
def invite_member(
    profile_id: str,
    body: MemberInviteRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    profile = require_profile_access(container, profile_id, user, FamilyRole.OWNER)
    taken = {(m.get("email") or "").lower() for m in container.repo.list_family_members(profile_id)}
    if body.email in taken or body.email == (user.email or "").lower():
        raise ConflictError("ALREADY_A_MEMBER", "That person already has access. Change their role in the list instead.")
    # Inviting the same address again just updates the role.
    invite = container.repo.upsert_invite(
        {"profile_id": profile_id, "email": body.email, "role": body.role.value, "invited_by": user.user_id, "invited_by_email": user.email}
    )
    _audit(container, user, profile_id, "member.invited", invite["invite_id"], body.role.value)
    # The family page shows the invitation to whoever is signed in with that address.
    link = f"{container.settings.frontend_url.rstrip('/')}/family"
    subject, text = invitation_text(
        inviter=user.email or "Someone in your family", person=profile["display_name"],
        role=body.role.value, email=body.email, link=link,
    )
    sent = send_mail(container.settings, body.email, subject, text)
    return ok(
        {
            "id": invite["invite_id"], "email": body.email, "role": body.role.value, "status": "invited", "you": False,
            "email_sent": sent, "link": link, "subject": subject, "message": text,
        }
    )


@router.patch("/{member_id}")
def change_role(
    profile_id: str,
    member_id: str,
    body: MemberRoleRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.OWNER)
    kind, row = _find(container, profile_id, member_id)
    if kind == "invite":
        container.repo.upsert_invite({**row, "role": body.role.value})
    else:
        if row["role"] == _OWNER and body.role.value != _OWNER:
            _keep_an_owner(container, profile_id, member_id)
        container.repo.update_member_role(profile_id, member_id, body.role.value)
    _audit(container, user, profile_id, "member.role_changed", member_id, body.role.value)
    return ok({"id": member_id, "role": body.role.value})


@router.delete("/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    profile_id: str,
    member_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    # Anyone may leave; only an owner may remove someone else.
    if member_id != user.user_id and container.repo.get_member_role(profile_id, user.user_id) != _OWNER:
        raise ForbiddenError("Only an owner can remove other people.", code="INSUFFICIENT_PERMISSIONS")
    kind, row = _find(container, profile_id, member_id)
    if kind == "invite":
        container.repo.delete_invite(member_id)
    else:
        if row["role"] == _OWNER:
            _keep_an_owner(container, profile_id, member_id)
        container.repo.remove_family_member(profile_id, member_id)
    _audit(container, user, profile_id, "member.removed", member_id)
