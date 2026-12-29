from fastapi import APIRouter, Depends, Response, status

from core.cache import signed_url_prefix, voices_key
from core.deps import AppContainer, get_container, require_profile_access
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, VoiceProfileStatus
from schemas.consent import ConsentRecordRequest
from services.audit import record_audit_event

router = APIRouter(prefix="/profiles/{profile_id}/consent", tags=["Consent"])


@router.get("")
def get_consent(
    profile_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    return ok(
        {
            "profile_id": profile_id,
            "consents": container.repo.get_latest_consents(profile_id),
        }
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def record_consent(
    profile_id: str,
    body: ConsentRecordRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.OWNER)
    rec = container.repo.record_consent(
        {
            "profile_id": profile_id,
            "consent_type": body.consent_type.value,
            "granted": body.granted,
            "consent_version": body.consent_version,
            "consent_method": body.consent_method,
            "granted_by": user.user_id,
        }
    )
    if body.consent_type == ConsentType.VOICE_CLONING and not body.granted:
        _disable_active_voice_profiles(container, profile_id, user.user_id)
    if body.consent_type == ConsentType.VOICE_CLONING:
        container.cache.delete(voices_key(profile_id))
        container.cache.invalidate_prefix(signed_url_prefix(profile_id))
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="consent.recorded",
        resource_type="consent",
        resource_id=rec["consent_id"],
        profile_id=profile_id,
        metadata={
            "consent_type": body.consent_type.value,
            "granted": body.granted,
            "version": body.consent_version,
        },
    )
    return ok(
        {
            "consent_id": rec["consent_id"],
            "profile_id": profile_id,
            "consent_type": rec["consent_type"],
            "granted": rec["granted"],
            "version": rec["consent_version"],
            "recorded_at": rec["recorded_at"],
        }
    )


@router.delete("/{consent_type}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_consent(
    profile_id: str,
    consent_type: ConsentType,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.OWNER)
    rec = container.repo.record_consent(
        {
            "profile_id": profile_id,
            "consent_type": consent_type.value,
            "granted": False,
            "consent_version": "1.0",
            "consent_method": "explicit_revocation",
            "granted_by": user.user_id,
        }
    )
    if consent_type == ConsentType.VOICE_CLONING:
        _disable_active_voice_profiles(container, profile_id, user.user_id)
        container.cache.delete(voices_key(profile_id))
        container.cache.invalidate_prefix(signed_url_prefix(profile_id))
    record_audit_event(
        container.repo,
        actor_user_id=user.user_id,
        action="consent.revoked",
        resource_type="consent",
        resource_id=rec["consent_id"],
        profile_id=profile_id,
        metadata={"consent_type": consent_type.value},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _disable_active_voice_profiles(container: AppContainer, profile_id: str, actor_user_id: str) -> None:
    """Revoke and delete every active/processing voice profile on consent withdrawal."""
    for vp in container.repo.list_voice_profiles_for_profile(profile_id):
        if vp.get("status") not in (VoiceProfileStatus.DELETED.value, VoiceProfileStatus.REVOKED.value):
            container.deletion.revoke_and_delete_voice(
                voice_profile=vp,
                actor_user_id=actor_user_id,
            )
