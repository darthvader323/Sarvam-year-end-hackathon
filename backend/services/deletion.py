from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.config import Settings
from core.errors import UpstreamProviderError
from models.enums import ConsentType, VoiceProfileStatus
from repositories.base import DataRepository
from services.audit import record_audit_event
from services.storage import StorageService
from services.voice_cloning import VoiceCloningService

_PROVIDER_DELETE_TERMINAL = frozenset(
    {"deleted", "not_found", "no_provider_voice_id", "provider_not_configured"}
)


class DeletionService:
    """Retryable cascading deletion workflows that never silently lose remote assets."""

    def __init__(
        self,
        repo: DataRepository,
        storage: StorageService,
        voice_cloning: VoiceCloningService,
        settings: Settings,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.voice_cloning = voice_cloning
        self.settings = settings

    def revoke_and_delete_voice(
        self,
        *,
        voice_profile: dict[str, Any],
        actor_user_id: str,
    ) -> str:
        vid = voice_profile["voice_profile_id"]
        pid = voice_profile["profile_id"]
        sarvam_voice_id = voice_profile.get("sarvam_voice_id")
        now_iso = datetime.now(timezone.utc).isoformat()

        # Immediately disable future use
        self.repo.update_voice_profile(
            vid,
            {
                "status": VoiceProfileStatus.DELETED.value,
                "approved": False,
                "revoked_at": now_iso,
            },
        )

        # Revoke provider-side voice where supported
        provider_status = "no_provider_voice_id"
        if sarvam_voice_id:
            provider_status = self.voice_cloning.delete_voice(sarvam_voice_id)

        # Delete generated test audio object — keep path on failure so retry can clean it up
        test_path = voice_profile.get("test_audio_storage_path")
        test_audio_deleted = True
        if test_path:
            test_audio_deleted = self.storage.delete_object(
                self.settings.supabase_storage_bucket_audio, test_path
            )

        # Only clear sarvam_voice_id once provider deletion succeeded (or wasn't needed).
        can_clear_provider_id = provider_status in _PROVIDER_DELETE_TERMINAL
        updates: dict[str, Any] = {
            "provider_deletion_status": provider_status,
        }
        if test_audio_deleted:
            updates["test_audio_storage_path"] = None
        if can_clear_provider_id:
            updates["sarvam_voice_id"] = None
            updates["provider_deleted_at"] = now_iso
        self.repo.update_voice_profile(vid, updates)
        record_audit_event(
            self.repo,
            actor_user_id=actor_user_id,
            action="voice_profile.deleted",
            resource_type="voice_profile",
            resource_id=vid,
            profile_id=pid,
            outcome="success" if (can_clear_provider_id and test_audio_deleted) else "failure",
            metadata={
                "provider_deletion_status": provider_status,
                "test_audio_deleted": test_audio_deleted,
            },
        )
        return provider_status

    def delete_recording_cascade(
        self,
        *,
        recording_id: str,
        profile_id: str,
        actor_user_id: str,
    ) -> dict[str, Any]:
        rec = self.repo.get_recording(recording_id)
        if not rec:
            return {"recording_id": recording_id, "deleted": False}

        # 1. Revoke and delete any cloned voice profiles derived from this recording
        pending_failures: list[str] = []
        for vp in self.repo.list_voice_profiles_for_profile(profile_id):
            if vp.get("source_recording_id") == recording_id:
                p_status = self.revoke_and_delete_voice(
                    voice_profile=vp, actor_user_id=actor_user_id
                )
                refreshed_vp = self.repo.get_voice_profile(vp["voice_profile_id"]) or {}
                if p_status not in _PROVIDER_DELETE_TERMINAL:
                    pending_failures.append(f"voice_provider:{vp['voice_profile_id']}")
                if refreshed_vp.get("test_audio_storage_path"):
                    pending_failures.append(f"voice_test_audio:{vp['voice_profile_id']}")

        # 2. Delete original recording object from private storage
        storage_path = rec.get("storage_path")
        if storage_path:
            ok_del = self.storage.delete_object(
                self.settings.supabase_storage_bucket_recordings, storage_path
            )
            if not ok_del:
                pending_failures.append(f"recording_storage:{recording_id}")

        # Abort DB deletion if any remote asset failed so the job remains retryable
        if pending_failures:
            record_audit_event(
                self.repo,
                actor_user_id=actor_user_id,
                action="recording.deletion_incomplete",
                resource_type="recording",
                resource_id=recording_id,
                profile_id=profile_id,
                outcome="failure",
                metadata={"pending": pending_failures},
            )
            raise UpstreamProviderError(
                code="DELETION_INCOMPLETE",
                message="Could not delete all associated storage or voice assets. Retry to complete deletion.",
                details={"pending": pending_failures},
            )

        removed_memories = self.repo.delete_memories_for_recording(recording_id)
        self.repo.delete_recording(recording_id)
        record_audit_event(
            self.repo,
            actor_user_id=actor_user_id,
            action="recording.deleted",
            resource_type="recording",
            resource_id=recording_id,
            profile_id=profile_id,
            metadata={"removed_memories": removed_memories},
        )
        return {"recording_id": recording_id, "deleted": True, "removed_memories": removed_memories}

    def delete_profile_cascade(
        self,
        *,
        profile_id: str,
        actor_user_id: str,
    ) -> dict[str, Any]:
        # 1. Revoke both consent types explicitly
        for ctype in (ConsentType.STORY_STORAGE.value, ConsentType.VOICE_CLONING.value):
            self.repo.record_consent(
                {
                    "profile_id": profile_id,
                    "consent_type": ctype,
                    "granted": False,
                    "consent_version": "1.0",
                    "consent_method": "profile_deletion",
                    "granted_by": actor_user_id,
                }
            )

        pending_failures: list[str] = []

        # 2. Revoke and delete voice profiles
        for vp in self.repo.list_voice_profiles_for_profile(profile_id):
            p_status = self.revoke_and_delete_voice(
                voice_profile=vp, actor_user_id=actor_user_id
            )
            refreshed_vp = self.repo.get_voice_profile(vp["voice_profile_id"]) or {}
            if p_status not in _PROVIDER_DELETE_TERMINAL:
                pending_failures.append(f"voice_provider:{vp['voice_profile_id']}")
            if refreshed_vp.get("test_audio_storage_path"):
                pending_failures.append(f"voice_test_audio:{vp['voice_profile_id']}")

        # 3. Delete narration audio objects
        for nar in self.repo.list_narrations_for_profile(profile_id):
            if nar.get("storage_path"):
                ok_del = self.storage.delete_object(
                    self.settings.supabase_storage_bucket_audio, nar["storage_path"]
                )
                if not ok_del:
                    pending_failures.append(f"narration_storage:{nar['narration_id']}")

        portrait = f"portraits/{profile_id}.jpg"
        if not self.storage.delete_object(self.settings.supabase_storage_bucket_recordings, portrait):
            pending_failures.append("portrait_storage")

        # 4. Delete original recording objects
        for rec in self.repo.list_recordings_for_profile(profile_id):
            if rec.get("storage_path"):
                ok_del = self.storage.delete_object(
                    self.settings.supabase_storage_bucket_recordings, rec["storage_path"]
                )
                if not ok_del:
                    pending_failures.append(f"recording_storage:{rec['recording_id']}")

        # Abort DB deletion if any remote asset could not be deleted so retries stay safe
        if pending_failures:
            record_audit_event(
                self.repo,
                actor_user_id=actor_user_id,
                action="profile.deletion_incomplete",
                resource_type="profile",
                resource_id=profile_id,
                profile_id=profile_id,
                outcome="failure",
                metadata={"pending": pending_failures},
            )
            raise UpstreamProviderError(
                code="DELETION_INCOMPLETE",
                message="Could not delete all associated storage or voice assets. Retry to complete deletion.",
                details={"pending": pending_failures},
            )

        # 5. Record audit before cascading DB rows
        record_audit_event(
            self.repo,
            actor_user_id=actor_user_id,
            action="profile.deleted",
            resource_type="profile",
            resource_id=profile_id,
            profile_id=profile_id,
        )

        deleted = self.repo.delete_profile(profile_id)
        return {"profile_id": profile_id, "deleted": deleted}
