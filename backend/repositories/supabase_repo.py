from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.logging import get_logger
from models.enums import ConsentType, FamilyRole, ProfileStatus

logger = get_logger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SupabaseRepository:
    """Supabase PostgREST-backed implementation of DataRepository using service_role."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def ping(self) -> bool:
        try:
            self.client.table("profiles").select("profile_id").limit(1).execute()
            return True
        except Exception as exc:
            logger.warning(
                "Supabase ping failed",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            return False

    # ---- Profiles & family membership ----
    def create_profile(self, profile: dict[str, Any], owner_user_id: str) -> dict[str, Any]:
        dob = str(profile["date_of_birth"]) if profile.get("date_of_birth") else None
        try:
            rpc_res = self.client.rpc(
                "create_profile_with_owner",
                {
                    "p_display_name": profile["display_name"],
                    "p_full_name": profile.get("full_name"),
                    "p_preferred_language": profile.get("preferred_language", "hi-IN"),
                    "p_date_of_birth": dob,
                    "p_description": profile.get("description"),
                    "p_owner_user_id": owner_user_id,
                },
            ).execute()
            if rpc_res.data:
                return rpc_res.data[0] if isinstance(rpc_res.data, list) else rpc_res.data
        except Exception as rpc_exc:
            logger.warning(
                "Transactional create_profile_with_owner RPC unavailable, using compensating insert",
                extra={"structured": {"exception_type": type(rpc_exc).__name__}},
            )

        payload = {
            "display_name": profile["display_name"],
            "full_name": profile.get("full_name"),
            "preferred_language": profile.get("preferred_language", "hi-IN"),
            "date_of_birth": dob,
            "description": profile.get("description"),
            "created_by": owner_user_id,
            "status": ProfileStatus.ACTIVE.value,
        }
        res = self.client.table("profiles").insert(payload).execute()
        created = res.data[0]
        try:
            self.client.table("family_members").insert(
                {
                    "profile_id": created["profile_id"],
                    "user_id": owner_user_id,
                    "role": FamilyRole.OWNER.value,
                }
            ).execute()
        except Exception:
            # Compensating rollback so no inaccessible orphan profile remains
            try:
                self.client.table("profiles").delete().eq(
                    "profile_id", created["profile_id"]
                ).execute()
            except Exception as cleanup_exc:
                logger.error(
                    "Failed to roll back orphan profile after membership insert error",
                    extra={
                        "structured": {
                            "profile_id": created["profile_id"],
                            "exception_type": type(cleanup_exc).__name__,
                        }
                    },
                )
            raise
        return created

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("profiles")
            .select("*")
            .eq("profile_id", profile_id)
            .neq("status", ProfileStatus.DELETED.value)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_profiles_for_user(
        self, user_id: str, page: int, limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        members = (
            self.client.table("family_members")
            .select("profile_id")
            .eq("user_id", user_id)
            .execute()
        )
        profile_ids = [m["profile_id"] for m in (members.data or [])]
        if not profile_ids:
            return [], 0
        start = (page - 1) * limit
        end = start + limit - 1
        res = (
            self.client.table("profiles")
            .select("*", count="exact")
            .in_("profile_id", profile_ids)
            .neq("status", ProfileStatus.DELETED.value)
            .order("created_at", desc=True)
            .range(start, end)
            .execute()
        )
        return res.data or [], int(res.count or 0)

    def update_profile(self, profile_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        clean = {
            k: (str(v) if k == "date_of_birth" and v is not None else v)
            for k, v in updates.items()
            if k != "profile_id"
        }
        res = (
            self.client.table("profiles")
            .update(clean)
            .eq("profile_id", profile_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def delete_profile(self, profile_id: str) -> bool:
        res = (
            self.client.table("profiles")
            .delete()
            .eq("profile_id", profile_id)
            .execute()
        )
        return bool(res.data)

    def get_member_role(self, profile_id: str, user_id: str) -> str | None:
        res = (
            self.client.table("family_members")
            .select("role")
            .eq("profile_id", profile_id)
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        return res.data[0]["role"] if res.data else None

    def list_family_members(self, profile_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("family_members")
            .select("*")
            .eq("profile_id", profile_id)
            .execute()
        )
        return res.data or []

    def add_family_member(self, profile_id: str, user_id: str, role: str, email: str | None = None) -> dict[str, Any]:
        row = {"profile_id": profile_id, "user_id": user_id, "role": role, "email": email}
        return self.client.table("family_members").upsert(row, on_conflict="profile_id,user_id").execute().data[0]

    def update_member_role(self, profile_id: str, user_id: str, role: str) -> None:
        self.client.table("family_members").update({"role": role}).eq("profile_id", profile_id).eq("user_id", user_id).execute()

    def remove_family_member(self, profile_id: str, user_id: str) -> None:
        self.client.table("family_members").delete().eq("profile_id", profile_id).eq("user_id", user_id).execute()

    def upsert_invite(self, invite: dict[str, Any]) -> dict[str, Any]:
        return self.client.table("family_invites").upsert(invite, on_conflict="profile_id,email").execute().data[0]

    def list_invites(self, profile_id: str) -> list[dict[str, Any]]:
        return self.client.table("family_invites").select("*").eq("profile_id", profile_id).order("created_at").execute().data or []

    def list_invites_for_email(self, email: str) -> list[dict[str, Any]]:
        return self.client.table("family_invites").select("*").eq("email", email).execute().data or []

    def delete_invite(self, invite_id: str) -> None:
        self.client.table("family_invites").delete().eq("invite_id", invite_id).execute()

    def count_profile_memories(self, profile_id: str) -> int:
        res = (
            self.client.table("memories")
            .select("memory_id", count="exact")
            .eq("profile_id", profile_id)
            .execute()
        )
        return int(res.count or 0)

    def count_profile_recordings(self, profile_id: str) -> int:
        res = (
            self.client.table("recordings")
            .select("recording_id", count="exact")
            .eq("profile_id", profile_id)
            .neq("recording_type", "document")
            .execute()
        )
        return int(res.count or 0)

    def latest_recording_at(self, profile_id: str) -> str | None:
        """When a story was last recorded. Voice samples are not stories."""
        res = (
            self.client.table("recordings")
            .select("created_at")
            .eq("profile_id", profile_id)
            .neq("recording_type", "voice_sample")
            .neq("recording_type", "document")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return res.data[0]["created_at"] if res.data else None

    # ---- Consents ----
    def record_consent(self, consent: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now()
        payload = {
            "profile_id": consent["profile_id"],
            "consent_type": consent["consent_type"],
            "granted": bool(consent["granted"]),
            "consent_version": consent.get("consent_version", "1.0"),
            "consent_method": consent.get("consent_method", "explicit_ui_confirmation"),
            "granted_by": consent["granted_by"],
            "granted_at": now if consent["granted"] else None,
            "revoked_at": None if consent["granted"] else now,
            "recorded_at": now,
            "metadata": consent.get("metadata") or {},
        }
        res = self.client.table("consents").insert(payload).execute()
        return res.data[0]

    def get_latest_consents(self, profile_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("consents")
            .select("*")
            .eq("profile_id", profile_id)
            .order("recorded_at", desc=True)
            .execute()
        )
        latest: dict[str, dict[str, Any]] = {}
        for row in res.data or []:
            ctype = row["consent_type"]
            if ctype not in latest:
                latest[ctype] = row
        output = []
        for ctype in (ConsentType.STORY_STORAGE.value, ConsentType.VOICE_CLONING.value):
            row = latest.get(ctype)
            if row:
                output.append(
                    {
                        "consent_type": ctype,
                        "granted": row["granted"],
                        "version": row["consent_version"],
                        "granted_at": row["granted_at"],
                        "revoked_at": row["revoked_at"],
                    }
                )
            else:
                output.append(
                    {
                        "consent_type": ctype,
                        "granted": False,
                        "version": "1.0",
                        "granted_at": None,
                        "revoked_at": None,
                    }
                )
        return output

    def has_active_consent(self, profile_id: str, consent_type: str) -> bool:
        for item in self.get_latest_consents(profile_id):
            if item["consent_type"] == consent_type:
                return bool(item["granted"])
        return False

    # ---- Recordings ----
    def create_recording(self, recording: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("recordings").insert(recording).execute()
        return res.data[0]

    def get_recording(self, recording_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("recordings")
            .select("*")
            .eq("recording_id", recording_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_recordings_for_profile(
        self, profile_id: str, *, columns: str = "*"
    ) -> list[dict[str, Any]]:
        res = (
            self.client.table("recordings")
            .select(columns)
            .eq("profile_id", profile_id)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def update_recording(self, recording_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        res = (
            self.client.table("recordings")
            .update(updates)
            .eq("recording_id", recording_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def delete_recording(self, recording_id: str) -> bool:
        res = (
            self.client.table("recordings")
            .delete()
            .eq("recording_id", recording_id)
            .execute()
        )
        return bool(res.data)

    # ---- Transcripts ----
    def create_transcript(self, transcript: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("transcripts").insert(transcript).execute()
        return res.data[0]

    def get_transcript(self, transcript_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("transcripts")
            .select("*")
            .eq("transcript_id", transcript_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_latest_transcript_for_recording(self, recording_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("transcripts")
            .select("*")
            .eq("recording_id", recording_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    # ---- Interviews ----
    def create_interview(self, interview: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("interviews").insert(interview).execute()
        return res.data[0]

    def get_interview(self, interview_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("interviews")
            .select("*")
            .eq("interview_id", interview_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def update_interview(self, interview_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        res = (
            self.client.table("interviews")
            .update(updates)
            .eq("interview_id", interview_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def add_interview_message(self, message: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("interview_messages").insert(message).execute()
        return res.data[0]

    def list_interview_messages(self, interview_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("interview_messages")
            .select("*")
            .eq("interview_id", interview_id)
            .order("sequence_number", desc=False)
            .execute()
        )
        return res.data or []

    # ---- Memories ----
    def create_memory(self, memory: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("memories").insert(memory).execute()
        return res.data[0]

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("memories")
            .select("*")
            .eq("memory_id", memory_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_memories(
        self,
        profile_id: str,
        *,
        category: str | None = None,
        search: str | None = None,
        verification_status: str | None = None,
        page: int = 1,
        limit: int = 20,
        columns: str = "*",
    ) -> tuple[list[dict[str, Any]], int]:
        query = (
            self.client.table("memories")
            .select(columns, count="exact")
            .eq("profile_id", profile_id)
        )
        if category:
            query = query.eq("category", category)
        if verification_status:
            query = query.eq("verification_status", verification_status)
        if search:
            safe_q = search.replace(",", " ")
            query = query.or_(f"title.ilike.%{safe_q}%,summary.ilike.%{safe_q}%")
        start = (page - 1) * limit
        end = start + limit - 1
        res = query.order("created_at", desc=True).range(start, end).execute()
        return res.data or [], int(res.count or 0)

    def update_memory(self, memory_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        res = (
            self.client.table("memories")
            .update(updates)
            .eq("memory_id", memory_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def delete_memory(self, memory_id: str) -> bool:
        res = self.client.table("memories").delete().eq("memory_id", memory_id).execute()
        return bool(res.data)

    def delete_memories_for_recording(self, recording_id: str) -> int:
        res = (
            self.client.table("memories")
            .delete()
            .eq("source_recording_id", recording_id)
            .execute()
        )
        return len(res.data or [])

    def list_memories_for_transcript(
        self, transcript_id: str, extraction_version: str | None = None
    ) -> list[dict[str, Any]]:
        res = (
            self.client.table("memories")
            .select("*")
            .eq("source_transcript_id", transcript_id)
            .execute()
        )
        rows = res.data or []
        if extraction_version is not None:
            rows = [
                r
                for r in rows
                if (r.get("extraction_metadata") or {}).get("extraction_version") == extraction_version
            ]
        return rows

    # ---- Memory Chunks ----
    def create_memory_chunks(self, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not chunks:
            return []
        res = self.client.table("memory_chunks").insert(chunks).execute()
        return res.data or []

    def search_memory_chunks(
        self, profile_id: str, query: str, limit: int = 20, verified_only: bool = True
    ) -> list[dict[str, Any]]:
        res = self.client.rpc(
            "search_memory_chunks",
            {
                "p_profile_id": profile_id,
                "p_query": query,
                "p_limit": limit,
                "p_verified_only": verified_only,
            },
        ).execute()
        return res.data or []

    def chunks_without_embedding(self, profile_id: str, limit: int = 64) -> list[dict[str, Any]]:
        res = (
            self.client.table("memory_chunks")
            .select("chunk_id, text")
            .eq("profile_id", profile_id)
            .is_("embedding", "null")
            .limit(limit)
            .execute()
        )
        return res.data or []

    def set_chunk_embedding(self, chunk_id: str, embedding: list[float]) -> None:
        self.client.table("memory_chunks").update({"embedding": str(embedding)}).eq("chunk_id", chunk_id).execute()

    def match_memory_chunks(
        self, profile_id: str, embedding: list[float], limit: int = 16, verified_only: bool = True
    ) -> list[dict[str, Any]]:
        res = self.client.rpc(
            "match_memory_chunks",
            {"p_profile_id": profile_id, "p_embedding": str(embedding), "p_limit": limit, "p_verified_only": verified_only},
        ).execute()
        return res.data or []

    def delete_chunks_for_memory(self, memory_id: str) -> None:
        self.client.table("memory_chunks").delete().eq("memory_id", memory_id).execute()

    # ---- Entities ----
    def upsert_entity(self, entity: dict[str, Any]) -> dict[str, Any]:
        res = (
            self.client.table("entities")
            .upsert(entity, on_conflict="profile_id,name,entity_type")
            .execute()
        )
        return res.data[0]

    def link_memory_entity(
        self, memory_id: str, entity_id: str, role_or_context: str | None, certainty: str
    ) -> dict[str, Any]:
        res = (
            self.client.table("memory_entities")
            .upsert(
                {
                    "memory_id": memory_id,
                    "entity_id": entity_id,
                    "role_or_context": role_or_context,
                    "certainty": certainty,
                },
                on_conflict="memory_id,entity_id",
            )
            .execute()
        )
        return res.data[0]

    def list_entities_for_profile(
        self, profile_id: str, entity_type: str | None = None
    ) -> list[dict[str, Any]]:
        query = self.client.table("entities").select("*").eq("profile_id", profile_id)
        if entity_type:
            query = query.eq("entity_type", entity_type)
        entities = query.execute().data or []
        if not entities:
            return []
        eids = [e["entity_id"] for e in entities]
        links = (
            self.client.table("memory_entities")
            .select("entity_id, memory_id")
            .in_("entity_id", eids)
            .execute()
            .data
            or []
        )
        by_entity: dict[str, list[str]] = {}
        for link in links:
            by_entity.setdefault(link["entity_id"], []).append(link["memory_id"])
        for ent in entities:
            ent["memory_ids"] = by_entity.get(ent["entity_id"], [])
        return entities

    def list_entities_for_memory(self, memory_id: str) -> list[dict[str, Any]]:
        return self.list_entities_for_memories([memory_id]).get(memory_id, [])

    def list_entities_for_memories(
        self, memory_ids: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """Batch-fetch entities for many memories in at most 2 round trips."""
        unique_mids = list(dict.fromkeys(mid for mid in memory_ids if mid))
        if not unique_mids:
            return {}
        links = (
            self.client.table("memory_entities")
            .select("memory_id, entity_id, role_or_context")
            .in_("memory_id", unique_mids)
            .execute()
            .data
            or []
        )
        if not links:
            return {mid: [] for mid in unique_mids}
        unique_eids = list(dict.fromkeys(link["entity_id"] for link in links))
        entities = (
            self.client.table("entities")
            .select("entity_id, profile_id, name, entity_type, relationship, description, certainty")
            .in_("entity_id", unique_eids)
            .execute()
            .data
            or []
        )
        entity_map = {e["entity_id"]: e for e in entities}
        grouped: dict[str, list[dict[str, Any]]] = {mid: [] for mid in unique_mids}
        for link in links:
            ent = entity_map.get(link["entity_id"])
            if ent is not None:
                item = dict(ent)
                item["role_or_context"] = link.get("role_or_context")
                grouped.setdefault(link["memory_id"], []).append(item)
        return grouped

    # ---- Events ----
    def create_event(self, event: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("events").insert(event).execute()
        return res.data[0]

    def list_events_for_profile(
        self,
        profile_id: str,
        *,
        category: str | None = None,
        period: str | None = None,
        verification_status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = self.client.table("events").select("*").eq("profile_id", profile_id)
        if category:
            query = query.eq("category", category)
        if period:
            query = query.ilike("time_period", f"%{period}%")
        if verification_status:
            query = query.eq("verification_status", verification_status)
        res = query.order("start_year", desc=False, nullsfirst=False).execute()
        return res.data or []

    def list_events_for_memory(self, memory_id: str) -> list[dict[str, Any]]:
        res = self.client.table("events").select("*").eq("memory_id", memory_id).execute()
        return res.data or []

    def update_events_verification_for_memory(
        self, memory_id: str, verification_status: str
    ) -> None:
        self.client.table("events").update(
            {"verification_status": verification_status}
        ).eq("memory_id", memory_id).execute()

    # ---- Conversations & Messages ----
    def create_conversation(self, conversation: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("conversations").insert(conversation).execute()
        return res.data[0]

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("conversations")
            .select("*")
            .eq("conversation_id", conversation_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_conversations_for_profile(
        self, profile_id: str, page: int, limit: int, created_by: str | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        start = (page - 1) * limit
        end = start + limit - 1
        query = self.client.table("conversations").select("*", count="exact").eq("profile_id", profile_id)
        if created_by:
            query = query.eq("created_by", created_by)
        res = query.order("updated_at", desc=True).range(start, end).execute()
        return res.data or [], int(res.count or 0)

    def delete_conversation(self, conversation_id: str) -> bool:
        res = (
            self.client.table("conversations")
            .delete()
            .eq("conversation_id", conversation_id)
            .execute()
        )
        return bool(res.data)

    def create_message(self, message: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("messages").insert(message).execute()
        self.client.table("conversations").update({"updated_at": _utc_now()}).eq(
            "conversation_id", message["conversation_id"]
        ).execute()
        return res.data[0]

    def list_messages_for_conversation(self, conversation_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("messages")
            .select("*")
            .eq("conversation_id", conversation_id)
            .order("created_at", desc=False)
            .execute()
        )
        return res.data or []

    def create_message_sources(self, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not sources:
            return []
        res = self.client.table("message_sources").insert(sources).execute()
        return res.data or []

    def list_sources_for_message(self, message_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("message_sources")
            .select("*")
            .eq("message_id", message_id)
            .execute()
        )
        return res.data or []

    # ---- Voice profiles ----
    def create_voice_profile(self, voice_profile: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("voice_profiles").insert(voice_profile).execute()
        return res.data[0]

    def get_voice_profile(self, voice_profile_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("voice_profiles")
            .select("*")
            .eq("voice_profile_id", voice_profile_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_voice_profiles_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("voice_profiles")
            .select("*")
            .eq("profile_id", profile_id)
            .execute()
        )
        return res.data or []

    def update_voice_profile(
        self, voice_profile_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        res = (
            self.client.table("voice_profiles")
            .update(updates)
            .eq("voice_profile_id", voice_profile_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def claim_voice_profile_operation(
        self, voice_profile_id: str, operation_id: str, lease_seconds: int = 300
    ) -> tuple[dict[str, Any], bool] | None:
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        exp_iso = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        stable_key = f"voice-create:{voice_profile_id}"

        # 1. Fresh claim when no operation currently owns this profile
        res = (
            self.client.table("voice_profiles")
            .update(
                {
                    "operation_id": operation_id,
                    "operation_started_at": now_iso,
                    "operation_expires_at": exp_iso,
                    "provider_idempotency_key": stable_key,
                }
            )
            .eq("voice_profile_id", voice_profile_id)
            .eq("status", "processing")
            .is_("sarvam_voice_id", "null")
            .is_("operation_id", "null")
            .execute()
        )
        if res.data:
            return res.data[0], False

        # 2. Safe takeover of an EXPIRED/abandoned claim with a brand-new operation_id
        res_reclaim = (
            self.client.table("voice_profiles")
            .update(
                {
                    "operation_id": operation_id,
                    "operation_started_at": now_iso,
                    "operation_expires_at": exp_iso,
                    "provider_idempotency_key": stable_key,
                }
            )
            .eq("voice_profile_id", voice_profile_id)
            .eq("status", "processing")
            .is_("sarvam_voice_id", "null")
            .not_.is_("operation_id", "null")
            .lt("operation_expires_at", now_iso)
            .execute()
        )
        if res_reclaim.data:
            return res_reclaim.data[0], True
        return None

    def update_voice_profile_if_operation(
        self, voice_profile_id: str, operation_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not operation_id:
            return None
        res = (
            self.client.table("voice_profiles")
            .update(updates)
            .eq("voice_profile_id", voice_profile_id)
            .eq("operation_id", operation_id)
            .execute()
        )
        return res.data[0] if res.data else None

    # ---- Narrations ----
    def create_narration(self, narration: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("narrations").insert(narration).execute()
        return res.data[0]

    def get_narration(self, narration_id: str) -> dict[str, Any] | None:
        res = (
            self.client.table("narrations")
            .select("*")
            .eq("narration_id", narration_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_narrations_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("narrations")
            .select("*")
            .eq("profile_id", profile_id)
            .execute()
        )
        return res.data or []

    def update_narration(
        self, narration_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        res = (
            self.client.table("narrations")
            .update(updates)
            .eq("narration_id", narration_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def claim_narration_operation(
        self, narration_id: str, operation_id: str, lease_seconds: int = 300
    ) -> tuple[dict[str, Any], bool] | None:
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        exp_iso = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        stable_key = f"narration:{narration_id}"

        # 1. Fresh claim when queued and unclaimed
        res = (
            self.client.table("narrations")
            .update(
                {
                    "status": "processing",
                    "operation_id": operation_id,
                    "operation_started_at": now_iso,
                    "operation_expires_at": exp_iso,
                    "provider_idempotency_key": stable_key,
                }
            )
            .eq("narration_id", narration_id)
            .eq("status", "queued")
            .is_("operation_id", "null")
            .execute()
        )
        if res.data:
            return res.data[0], False

        # 2. Safe takeover of an EXPIRED/abandoned claim with a brand-new operation_id
        res_reclaim = (
            self.client.table("narrations")
            .update(
                {
                    "status": "processing",
                    "operation_id": operation_id,
                    "operation_started_at": now_iso,
                    "operation_expires_at": exp_iso,
                    "provider_idempotency_key": stable_key,
                }
            )
            .eq("narration_id", narration_id)
            .eq("status", "processing")
            .not_.is_("operation_id", "null")
            .lt("operation_expires_at", now_iso)
            .execute()
        )
        if res_reclaim.data:
            return res_reclaim.data[0], True
        return None

    def update_narration_if_operation(
        self, narration_id: str, operation_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not operation_id:
            return None
        res = (
            self.client.table("narrations")
            .update(updates)
            .eq("narration_id", narration_id)
            .eq("operation_id", operation_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def delete_narration(self, narration_id: str) -> bool:
        res = self.client.table("narrations").delete().eq("narration_id", narration_id).execute()
        return bool(res.data)

    # ---- Jobs ----
    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("jobs").insert(job).execute()
        return res.data[0]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        res = self.client.table("jobs").select("*").eq("job_id", job_id).limit(1).execute()
        return res.data[0] if res.data else None

    def find_job_by_idempotency_key(
        self, profile_id: str, job_type: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        res = (
            self.client.table("jobs")
            .select("*")
            .eq("profile_id", profile_id)
            .eq("job_type", job_type)
            .eq("idempotency_key", idempotency_key)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def update_job(self, job_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        res = self.client.table("jobs").update(updates).eq("job_id", job_id).execute()
        return res.data[0] if res.data else None

    def claim_job(
        self, job_id: str, worker_id: str, lease_seconds: int = 300
    ) -> dict[str, Any] | None:
        import uuid
        from datetime import timedelta

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        lease_exp = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        # Generate a unique fencing token per claim/reclaim (safe even for same worker_id)
        lease_token = str(uuid.uuid4())
        # Atomic conditional claim for queued jobs
        res = (
            self.client.table("jobs")
            .update(
                {
                    "status": "processing",
                    "progress": 10,
                    "started_at": now_iso,
                    "lease_owner": worker_id,
                    "lease_token": lease_token,
                    "lease_expires_at": lease_exp,
                }
            )
            .eq("job_id", job_id)
            .eq("status", "queued")
            .eq("cancel_requested", False)
            .execute()
        )
        if res.data:
            return res.data[0]
        # Allow reclaiming abandoned processing jobs whose lease expired (with a fresh token)
        res_stale = (
            self.client.table("jobs")
            .update(
                {
                    "lease_owner": worker_id,
                    "lease_token": lease_token,
                    "lease_expires_at": lease_exp,
                }
            )
            .eq("job_id", job_id)
            .eq("status", "processing")
            .eq("cancel_requested", False)
            .lt("lease_expires_at", now_iso)
            .execute()
        )
        return res_stale.data[0] if res_stale.data else None

    def renew_job_lease(
        self, job_id: str, lease_token: str, lease_seconds: int = 300
    ) -> bool:
        from datetime import timedelta

        if not lease_token:
            return False
        now_dt = datetime.now(timezone.utc)
        lease_exp = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        res = (
            self.client.table("jobs")
            .update({"lease_expires_at": lease_exp})
            .eq("job_id", job_id)
            .eq("status", "processing")
            .eq("lease_token", lease_token)
            .execute()
        )
        return bool(res.data)

    def update_job_if_lease_owner(
        self, job_id: str, lease_token: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not lease_token:
            return None
        res = (
            self.client.table("jobs")
            .update(updates)
            .eq("job_id", job_id)
            .eq("lease_token", lease_token)
            .execute()
        )
        return res.data[0] if res.data else None

    def list_recoverable_jobs(self, now_iso: str | None = None) -> list[dict[str, Any]]:
        cutoff = now_iso or _utc_now()
        queued = (
            self.client.table("jobs")
            .select("*")
            .eq("status", "queued")
            .eq("cancel_requested", False)
            .execute()
            .data
            or []
        )
        stale = (
            self.client.table("jobs")
            .select("*")
            .eq("status", "processing")
            .eq("cancel_requested", False)
            .lt("lease_expires_at", cutoff)
            .execute()
            .data
            or []
        )
        return queued + stale

    # ---- Audit logs ----
    def create_audit_log(self, entry: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("audit_logs").insert(entry).execute()
        return res.data[0]

    def list_audit_logs_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        res = (
            self.client.table("audit_logs")
            .select("*")
            .eq("profile_id", profile_id)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []
