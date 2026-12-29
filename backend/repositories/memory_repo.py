from __future__ import annotations

import copy
import re
import threading
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from models.enums import ConsentType, FamilyRole, ProfileStatus


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[\w\u0900-\u097F]+", text.lower()) if len(tok) > 1}


def _hybrid_score(text: str, query: str) -> float:
    text_l = text.lower()
    query_l = query.lower().strip()
    if not query_l or not text_l:
        return 0.0
    if query_l in text_l:
        return 0.95
    q_tokens = _tokenize(query_l)
    t_tokens = _tokenize(text_l)
    if not q_tokens:
        return 0.0
    overlap = len(q_tokens & t_tokens) / len(q_tokens)
    seq_ratio = SequenceMatcher(None, query_l[:120], text_l[:240]).ratio()
    return round(min(1.0, overlap * 0.75 + seq_ratio * 0.25), 4)


class InMemoryRepository:
    """Thread-safe in-memory implementation of DataRepository for tests and offline dev."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.profiles: dict[str, dict[str, Any]] = {}
        self.family_members: list[dict[str, Any]] = []
        self.family_invites: list[dict[str, Any]] = []
        self.consents: list[dict[str, Any]] = []
        self.recordings: dict[str, dict[str, Any]] = {}
        self.transcripts: dict[str, dict[str, Any]] = {}
        self.interviews: dict[str, dict[str, Any]] = {}
        self.interview_messages: list[dict[str, Any]] = []
        self.memories: dict[str, dict[str, Any]] = {}
        self.memory_chunks: list[dict[str, Any]] = []
        self.entities: dict[str, dict[str, Any]] = {}
        self.memory_entities: list[dict[str, Any]] = []
        self.events: dict[str, dict[str, Any]] = {}
        self.conversations: dict[str, dict[str, Any]] = {}
        self.messages: list[dict[str, Any]] = []
        self.message_sources: list[dict[str, Any]] = []
        self.voice_profiles: dict[str, dict[str, Any]] = {}
        self.narrations: dict[str, dict[str, Any]] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.audit_logs: list[dict[str, Any]] = []

    def ping(self) -> bool:
        return True

    # ---- Profiles & family membership ----
    def create_profile(self, profile: dict[str, Any], owner_user_id: str) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            pid = profile.get("profile_id") or _new_id()
            record = {
                "profile_id": pid,
                "display_name": profile["display_name"],
                "full_name": profile.get("full_name"),
                "preferred_language": profile.get("preferred_language", "hi-IN"),
                "date_of_birth": profile.get("date_of_birth"),
                "description": profile.get("description"),
                "created_by": owner_user_id,
                "status": ProfileStatus.ACTIVE.value,
                "created_at": now,
                "updated_at": now,
            }
            self.profiles[pid] = record
            self.family_members.append(
                {
                    "id": _new_id(),
                    "profile_id": pid,
                    "user_id": owner_user_id,
                    "role": FamilyRole.OWNER.value,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            return copy.deepcopy(record)

    def add_family_member(self, profile_id: str, user_id: str, role: str, email: str | None = None) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            entry = {
                "id": _new_id(),
                "profile_id": profile_id,
                "user_id": user_id,
                "role": role,
                "email": email,
                "created_at": now,
                "updated_at": now,
            }
            self.family_members.append(entry)
            return copy.deepcopy(entry)

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.profiles.get(profile_id)
            if not rec or rec.get("status") == ProfileStatus.DELETED.value:
                return None
            return copy.deepcopy(rec)

    def list_profiles_for_user(
        self, user_id: str, page: int, limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            allowed_ids = {
                fm["profile_id"] for fm in self.family_members if fm["user_id"] == user_id
            }
            items = [
                copy.deepcopy(p)
                for pid, p in self.profiles.items()
                if pid in allowed_ids and p.get("status") != ProfileStatus.DELETED.value
            ]
            items.sort(key=lambda x: x["created_at"], reverse=True)
            total = len(items)
            start = (page - 1) * limit
            return items[start : start + limit], total

    def update_profile(self, profile_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self.profiles.get(profile_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "profile_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def delete_profile(self, profile_id: str) -> bool:
        with self._lock:
            if profile_id not in self.profiles:
                return False
            del self.profiles[profile_id]
            self.family_members = [m for m in self.family_members if m["profile_id"] != profile_id]
            self.consents = [c for c in self.consents if c["profile_id"] != profile_id]
            self.recordings = {
                k: v for k, v in self.recordings.items() if v["profile_id"] != profile_id
            }
            self.transcripts = {
                k: v for k, v in self.transcripts.items() if v["profile_id"] != profile_id
            }
            self.memories = {
                k: v for k, v in self.memories.items() if v["profile_id"] != profile_id
            }
            self.memory_chunks = [c for c in self.memory_chunks if c["profile_id"] != profile_id]
            self.entities = {
                k: v for k, v in self.entities.items() if v["profile_id"] != profile_id
            }
            self.events = {k: v for k, v in self.events.items() if v["profile_id"] != profile_id}
            self.conversations = {
                k: v for k, v in self.conversations.items() if v["profile_id"] != profile_id
            }
            self.messages = [m for m in self.messages if m["profile_id"] != profile_id]
            self.voice_profiles = {
                k: v for k, v in self.voice_profiles.items() if v["profile_id"] != profile_id
            }
            self.narrations = {
                k: v for k, v in self.narrations.items() if v["profile_id"] != profile_id
            }
            return True

    def get_member_role(self, profile_id: str, user_id: str) -> str | None:
        with self._lock:
            for fm in self.family_members:
                if fm["profile_id"] == profile_id and fm["user_id"] == user_id:
                    return fm["role"]
            return None

    def list_family_members(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(fm) for fm in self.family_members if fm["profile_id"] == profile_id
            ]

    def update_member_role(self, profile_id: str, user_id: str, role: str) -> None:
        with self._lock:
            for fm in self.family_members:
                if fm["profile_id"] == profile_id and fm["user_id"] == user_id:
                    fm["role"] = role

    def remove_family_member(self, profile_id: str, user_id: str) -> None:
        with self._lock:
            self.family_members = [m for m in self.family_members if (m["profile_id"], m["user_id"]) != (profile_id, user_id)]

    def upsert_invite(self, invite: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for row in self.family_invites:
                if (row["profile_id"], row["email"]) == (invite["profile_id"], invite["email"]):
                    row.update(invite)
                    return copy.deepcopy(row)
            row = {"invite_id": _new_id(), "created_at": _utc_now(), **invite}
            self.family_invites.append(row)
            return copy.deepcopy(row)

    def list_invites(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(i) for i in self.family_invites if i["profile_id"] == profile_id]

    def list_invites_for_email(self, email: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(i) for i in self.family_invites if i["email"] == email]

    def delete_invite(self, invite_id: str) -> None:
        with self._lock:
            self.family_invites = [i for i in self.family_invites if i["invite_id"] != invite_id]

    def count_profile_memories(self, profile_id: str) -> int:
        with self._lock:
            return sum(1 for m in self.memories.values() if m["profile_id"] == profile_id)

    def latest_recording_at(self, profile_id: str) -> str | None:
        dates = [
            r["created_at"] for r in self.list_recordings_for_profile(profile_id)
            if r.get("recording_type") not in ("voice_sample", "document")
        ]
        return max(dates, default=None)

    def count_profile_recordings(self, profile_id: str) -> int:
        with self._lock:
            return sum(1 for r in self.recordings.values() if r["profile_id"] == profile_id and r.get("recording_type") != "document")

    # ---- Consents ----
    def record_consent(self, consent: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            rec = {
                "consent_id": consent.get("consent_id") or _new_id(),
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
            self.consents.append(rec)
            return copy.deepcopy(rec)

    def get_latest_consents(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            latest_by_type: dict[str, dict[str, Any]] = {}
            for rec in self.consents:
                if rec["profile_id"] == profile_id:
                    latest_by_type[rec["consent_type"]] = rec
            result = []
            for ctype in (ConsentType.STORY_STORAGE.value, ConsentType.VOICE_CLONING.value):
                item = latest_by_type.get(ctype)
                if item:
                    result.append(
                        {
                            "consent_type": ctype,
                            "granted": item["granted"],
                            "version": item["consent_version"],
                            "granted_at": item["granted_at"],
                            "revoked_at": item["revoked_at"],
                        }
                    )
                else:
                    result.append(
                        {
                            "consent_type": ctype,
                            "granted": False,
                            "version": "1.0",
                            "granted_at": None,
                            "revoked_at": None,
                        }
                    )
            return result

    def has_active_consent(self, profile_id: str, consent_type: str) -> bool:
        for item in self.get_latest_consents(profile_id):
            if item["consent_type"] == consent_type:
                return bool(item["granted"])
        return False

    # ---- Recordings ----
    def create_recording(self, recording: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            rid = recording.get("recording_id") or _new_id()
            rec = {
                **recording,
                "recording_id": rid,
                "created_at": now,
                "updated_at": now,
            }
            self.recordings[rid] = rec
            return copy.deepcopy(rec)

    def get_recording(self, recording_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.recordings.get(recording_id)
            return copy.deepcopy(rec) if rec else None

    def list_recordings_for_profile(
        self, profile_id: str, *, columns: str = "*"
    ) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(r)
                for r in self.recordings.values()
                if r["profile_id"] == profile_id
            ]

    def update_recording(self, recording_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self.recordings.get(recording_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "recording_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def delete_recording(self, recording_id: str) -> bool:
        with self._lock:
            if recording_id not in self.recordings:
                return False
            del self.recordings[recording_id]
            self.transcripts = {
                k: v for k, v in self.transcripts.items() if v["recording_id"] != recording_id
            }
            self.delete_memories_for_recording(recording_id)
            return True

    # ---- Transcripts ----
    def create_transcript(self, transcript: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            tid = transcript.get("transcript_id") or _new_id()
            rec = {
                **transcript,
                "transcript_id": tid,
                "created_at": _utc_now(),
            }
            self.transcripts[tid] = rec
            return copy.deepcopy(rec)

    def get_transcript(self, transcript_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.transcripts.get(transcript_id)
            return copy.deepcopy(rec) if rec else None

    def get_latest_transcript_for_recording(self, recording_id: str) -> dict[str, Any] | None:
        with self._lock:
            matches = [
                t for t in self.transcripts.values() if t["recording_id"] == recording_id
            ]
            if not matches:
                return None
            matches.sort(key=lambda x: x["created_at"], reverse=True)
            return copy.deepcopy(matches[0])

    # ---- Interviews ----
    def create_interview(self, interview: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            iid = interview.get("interview_id") or _new_id()
            rec = {
                **interview,
                "interview_id": iid,
                "created_at": now,
                "updated_at": now,
            }
            self.interviews[iid] = rec
            return copy.deepcopy(rec)

    def get_interview(self, interview_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.interviews.get(interview_id)
            return copy.deepcopy(rec) if rec else None

    def update_interview(self, interview_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self.interviews.get(interview_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "interview_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def add_interview_message(self, message: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = {
                **message,
                "message_id": message.get("message_id") or _new_id(),
                "created_at": _utc_now(),
            }
            self.interview_messages.append(rec)
            return copy.deepcopy(rec)

    def list_interview_messages(self, interview_id: str) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                copy.deepcopy(m)
                for m in self.interview_messages
                if m["interview_id"] == interview_id
            ]
            items.sort(key=lambda x: x["sequence_number"])
            return items

    # ---- Memories ----
    def create_memory(self, memory: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            mid = memory.get("memory_id") or _new_id()
            rec = {
                **memory,
                "memory_id": mid,
                "created_at": now,
                "updated_at": now,
            }
            self.memories[mid] = rec
            return copy.deepcopy(rec)

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.memories.get(memory_id)
            return copy.deepcopy(rec) if rec else None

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
        with self._lock:
            items = [m for m in self.memories.values() if m["profile_id"] == profile_id]
            if category:
                items = [m for m in items if m.get("category") == category]
            if verification_status:
                items = [m for m in items if m.get("verification_status") == verification_status]
            if search:
                scored = []
                for m in items:
                    blob = f"{m.get('title', '')} {m.get('summary', '')}"
                    score = _hybrid_score(blob, search)
                    if score >= 0.15:
                        scored.append((score, m))
                scored.sort(key=lambda pair: pair[0], reverse=True)
                items = [m for _, m in scored]
            else:
                items.sort(key=lambda x: x["created_at"], reverse=True)
            total = len(items)
            start = (page - 1) * limit
            return [copy.deepcopy(m) for m in items[start : start + limit]], total

    def update_memory(self, memory_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self.memories.get(memory_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "memory_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def delete_memory(self, memory_id: str) -> bool:
        with self._lock:
            if memory_id not in self.memories:
                return False
            del self.memories[memory_id]
            self.memory_chunks = [c for c in self.memory_chunks if c["memory_id"] != memory_id]
            self.memory_entities = [
                me for me in self.memory_entities if me["memory_id"] != memory_id
            ]
            self.events = {k: v for k, v in self.events.items() if v["memory_id"] != memory_id}
            return True

    def delete_memories_for_recording(self, recording_id: str) -> int:
        with self._lock:
            mids = [
                mid
                for mid, m in self.memories.items()
                if m.get("source_recording_id") == recording_id
            ]
            for mid in mids:
                self.delete_memory(mid)
            return len(mids)

    def list_memories_for_transcript(
        self, transcript_id: str, extraction_version: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            results = []
            for m in self.memories.values():
                if m.get("source_transcript_id") != transcript_id:
                    continue
                if extraction_version is not None:
                    meta = m.get("extraction_metadata") or {}
                    if meta.get("extraction_version") != extraction_version:
                        continue
                results.append(copy.deepcopy(m))
            return results

    # ---- Memory Chunks ----
    def chunks_without_embedding(self, profile_id: str, limit: int = 64) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(c) for c in self.memory_chunks
                if c["profile_id"] == profile_id and not c.get("embedding")
            ][:limit]

    def set_chunk_embedding(self, chunk_id: str, embedding: list[float]) -> None:
        with self._lock:
            for c in self.memory_chunks:
                if c["chunk_id"] == chunk_id:
                    c["embedding"] = embedding

    def match_memory_chunks(
        self, profile_id: str, embedding: list[float], limit: int = 16, verified_only: bool = True
    ) -> list[dict[str, Any]]:
        with self._lock:
            hits = []
            for c in self.memory_chunks:
                memory = self.memories.get(c["memory_id"]) or {}
                if c["profile_id"] != profile_id or not c.get("embedding"):
                    continue
                if verified_only and memory.get("verification_status") != "verified":
                    continue
                score = sum(a * b for a, b in zip(embedding, c["embedding"]))
                hits.append({**copy.deepcopy(c), "score": score})
            return sorted(hits, key=lambda h: h["score"], reverse=True)[:limit]

    def create_memory_chunks(self, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            created = []
            now = _utc_now()
            for ch in chunks:
                rec = {**ch, "chunk_id": ch.get("chunk_id") or _new_id(), "created_at": now}
                self.memory_chunks.append(rec)
                created.append(copy.deepcopy(rec))
            return created

    def search_memory_chunks(
        self, profile_id: str, query: str, limit: int = 20, verified_only: bool = True
    ) -> list[dict[str, Any]]:
        with self._lock:
            scored: list[dict[str, Any]] = []
            for ch in self.memory_chunks:
                if ch["profile_id"] != profile_id:
                    continue
                if verified_only:
                    mem = self.memories.get(ch["memory_id"])
                    if not mem or mem.get("verification_status") != "verified":
                        continue
                score = _hybrid_score(ch.get("text", ""), query)
                if score > 0:
                    entry = copy.deepcopy(ch)
                    entry["score"] = score
                    scored.append(entry)
            scored.sort(key=lambda x: x["score"], reverse=True)
            return scored[:limit]

    def delete_chunks_for_memory(self, memory_id: str) -> None:
        with self._lock:
            self.memory_chunks = [c for c in self.memory_chunks if c["memory_id"] != memory_id]

    # ---- Entities ----
    def upsert_entity(self, entity: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for existing in self.entities.values():
                if (
                    existing["profile_id"] == entity["profile_id"]
                    and existing["name"].lower() == entity["name"].lower()
                    and existing["entity_type"] == entity["entity_type"]
                ):
                    if not existing.get("relationship") and entity.get("relationship"):
                        existing["relationship"] = entity["relationship"]
                    existing["updated_at"] = _utc_now()
                    return copy.deepcopy(existing)
            now = _utc_now()
            eid = entity.get("entity_id") or _new_id()
            rec = {
                **entity,
                "entity_id": eid,
                "created_at": now,
                "updated_at": now,
            }
            self.entities[eid] = rec
            return copy.deepcopy(rec)

    def link_memory_entity(
        self, memory_id: str, entity_id: str, role_or_context: str | None, certainty: str
    ) -> dict[str, Any]:
        with self._lock:
            for existing in self.memory_entities:
                if existing["memory_id"] == memory_id and existing["entity_id"] == entity_id:
                    return copy.deepcopy(existing)
            rec = {
                "id": _new_id(),
                "memory_id": memory_id,
                "entity_id": entity_id,
                "role_or_context": role_or_context,
                "certainty": certainty,
                "created_at": _utc_now(),
            }
            self.memory_entities.append(rec)
            return copy.deepcopy(rec)

    def list_entities_for_profile(
        self, profile_id: str, entity_type: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [e for e in self.entities.values() if e["profile_id"] == profile_id]
            if entity_type:
                items = [e for e in items if e["entity_type"] == entity_type]
            result = []
            for e in items:
                linked_memory_ids = [
                    me["memory_id"]
                    for me in self.memory_entities
                    if me["entity_id"] == e["entity_id"]
                ]
                copy_e = copy.deepcopy(e)
                copy_e["memory_ids"] = linked_memory_ids
                result.append(copy_e)
            return result

    def list_entities_for_memory(self, memory_id: str) -> list[dict[str, Any]]:
        return self.list_entities_for_memories([memory_id]).get(memory_id, [])

    def list_entities_for_memories(
        self, memory_ids: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        unique_mids = list(dict.fromkeys(mid for mid in memory_ids if mid))
        if not unique_mids:
            return {}
        target_set = set(unique_mids)
        with self._lock:
            grouped: dict[str, list[dict[str, Any]]] = {mid: [] for mid in unique_mids}
            for me in self.memory_entities:
                mid = me["memory_id"]
                if mid in target_set:
                    ent = self.entities.get(me["entity_id"])
                    if ent:
                        item = copy.deepcopy(ent)
                        item["role_or_context"] = me.get("role_or_context")
                        grouped[mid].append(item)
            return grouped

    # ---- Events ----
    def create_event(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            eid = event.get("event_id") or _new_id()
            rec = {**event, "event_id": eid, "created_at": now, "updated_at": now}
            self.events[eid] = rec
            return copy.deepcopy(rec)

    def list_events_for_profile(
        self,
        profile_id: str,
        *,
        category: str | None = None,
        period: str | None = None,
        verification_status: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [e for e in self.events.values() if e["profile_id"] == profile_id]
            if category:
                items = [e for e in items if e.get("category") == category]
            if period:
                p_low = period.lower()
                items = [e for e in items if p_low in str(e.get("time_period") or "").lower()]
            if verification_status:
                items = [e for e in items if e.get("verification_status") == verification_status]
            items.sort(
                key=lambda x: (
                    x.get("start_year") is None,
                    x.get("start_year") or 9999,
                    x.get("created_at", ""),
                )
            )
            return [copy.deepcopy(e) for e in items]

    def list_events_for_memory(self, memory_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(e) for e in self.events.values() if e["memory_id"] == memory_id
            ]

    def update_events_verification_for_memory(
        self, memory_id: str, verification_status: str
    ) -> None:
        with self._lock:
            for e in self.events.values():
                if e["memory_id"] == memory_id:
                    e["verification_status"] = verification_status
                    e["updated_at"] = _utc_now()

    # ---- Conversations & Messages ----
    def create_conversation(self, conversation: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            cid = conversation.get("conversation_id") or _new_id()
            rec = {**conversation, "conversation_id": cid, "created_at": now, "updated_at": now}
            self.conversations[cid] = rec
            return copy.deepcopy(rec)

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.conversations.get(conversation_id)
            return copy.deepcopy(rec) if rec else None

    def list_conversations_for_profile(
        self, profile_id: str, page: int, limit: int, created_by: str | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            items = [
                copy.deepcopy(c)
                for c in self.conversations.values()
                if c["profile_id"] == profile_id and created_by in (None, c.get("created_by"))
            ]
            items.sort(key=lambda x: x["updated_at"], reverse=True)
            total = len(items)
            start = (page - 1) * limit
            return items[start : start + limit], total

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._lock:
            if conversation_id not in self.conversations:
                return False
            del self.conversations[conversation_id]
            removed_msg_ids = {
                m["message_id"] for m in self.messages if m["conversation_id"] == conversation_id
            }
            self.messages = [m for m in self.messages if m["conversation_id"] != conversation_id]
            self.message_sources = [
                s for s in self.message_sources if s["message_id"] not in removed_msg_ids
            ]
            return True

    def create_message(self, message: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            rec = {**message, "message_id": message.get("message_id") or _new_id(), "created_at": now}
            self.messages.append(rec)
            conv = self.conversations.get(message["conversation_id"])
            if conv:
                conv["updated_at"] = now
            return copy.deepcopy(rec)

    def list_messages_for_conversation(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(m)
                for m in self.messages
                if m["conversation_id"] == conversation_id
            ]

    def create_message_sources(self, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            now = _utc_now()
            created = []
            for src in sources:
                rec = {**src, "id": src.get("id") or _new_id(), "created_at": now}
                self.message_sources.append(rec)
                created.append(copy.deepcopy(rec))
            return created

    def list_sources_for_message(self, message_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(s) for s in self.message_sources if s["message_id"] == message_id
            ]

    # ---- Voice profiles ----
    def create_voice_profile(self, voice_profile: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            vid = voice_profile.get("voice_profile_id") or _new_id()
            rec = {**voice_profile, "voice_profile_id": vid, "created_at": now, "updated_at": now}
            self.voice_profiles[vid] = rec
            return copy.deepcopy(rec)

    def get_voice_profile(self, voice_profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.voice_profiles.get(voice_profile_id)
            return copy.deepcopy(rec) if rec else None

    def list_voice_profiles_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(v)
                for v in self.voice_profiles.values()
                if v["profile_id"] == profile_id
            ]

    def update_voice_profile(
        self, voice_profile_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        with self._lock:
            rec = self.voice_profiles.get(voice_profile_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "voice_profile_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def claim_voice_profile_operation(
        self, voice_profile_id: str, operation_id: str, lease_seconds: int = 300
    ) -> tuple[dict[str, Any], bool] | None:
        from datetime import timedelta

        with self._lock:
            rec = self.voice_profiles.get(voice_profile_id)
            if not rec:
                return None
            if rec.get("status") != "processing" or rec.get("sarvam_voice_id") is not None:
                return None
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            existing_op = rec.get("operation_id")
            op_exp = rec.get("operation_expires_at")
            is_reclaim = False
            if existing_op is not None:
                if not op_exp or str(op_exp) >= now_iso:
                    return None
                is_reclaim = True
            if not rec.get("provider_idempotency_key"):
                rec["provider_idempotency_key"] = f"voice-create:{voice_profile_id}"
            rec["operation_id"] = operation_id
            rec["operation_started_at"] = now_iso
            rec["operation_expires_at"] = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
            rec["updated_at"] = now_iso
            return copy.deepcopy(rec), is_reclaim

    def update_voice_profile_if_operation(
        self, voice_profile_id: str, operation_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not operation_id:
            return None
        with self._lock:
            rec = self.voice_profiles.get(voice_profile_id)
            if not rec or rec.get("operation_id") != operation_id:
                return None
            rec.update({k: v for k, v in updates.items() if k != "voice_profile_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    # ---- Narrations ----
    def create_narration(self, narration: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            nid = narration.get("narration_id") or _new_id()
            rec = {**narration, "narration_id": nid, "created_at": now, "updated_at": now}
            self.narrations[nid] = rec
            return copy.deepcopy(rec)

    def get_narration(self, narration_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.narrations.get(narration_id)
            return copy.deepcopy(rec) if rec else None

    def list_narrations_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(n)
                for n in self.narrations.values()
                if n["profile_id"] == profile_id
            ]

    def update_narration(
        self, narration_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        with self._lock:
            rec = self.narrations.get(narration_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "narration_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def claim_narration_operation(
        self, narration_id: str, operation_id: str, lease_seconds: int = 300
    ) -> tuple[dict[str, Any], bool] | None:
        from datetime import timedelta

        with self._lock:
            rec = self.narrations.get(narration_id)
            if not rec:
                return None
            status = rec.get("status")
            if status not in ("queued", "processing"):
                return None
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            existing_op = rec.get("operation_id")
            op_exp = rec.get("operation_expires_at")
            is_reclaim = False
            if existing_op is not None:
                if not op_exp or str(op_exp) >= now_iso:
                    return None
                is_reclaim = True
            elif status == "processing":
                return None
            if not rec.get("provider_idempotency_key"):
                rec["provider_idempotency_key"] = f"narration:{narration_id}"
            rec["status"] = "processing"
            rec["operation_id"] = operation_id
            rec["operation_started_at"] = now_iso
            rec["operation_expires_at"] = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
            rec["updated_at"] = now_iso
            return copy.deepcopy(rec), is_reclaim

    def update_narration_if_operation(
        self, narration_id: str, operation_id: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not operation_id:
            return None
        with self._lock:
            rec = self.narrations.get(narration_id)
            if not rec or rec.get("operation_id") != operation_id:
                return None
            rec.update({k: v for k, v in updates.items() if k != "narration_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def delete_narration(self, narration_id: str) -> bool:
        with self._lock:
            if narration_id not in self.narrations:
                return False
            del self.narrations[narration_id]
            return True

    # ---- Jobs ----
    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            idem = job.get("idempotency_key")
            if idem:
                for existing in self.jobs.values():
                    if (
                        existing.get("profile_id") == job.get("profile_id")
                        and existing.get("job_type") == job.get("job_type")
                        and existing.get("idempotency_key") == idem
                    ):
                        raise ValueError("duplicate key value violates unique constraint idx_jobs_idempotency")
            now = _utc_now()
            jid = job.get("job_id") or _new_id()
            rec = {
                **job,
                "job_id": jid,
                "lease_owner": job.get("lease_owner"),
                "lease_token": job.get("lease_token"),
                "lease_expires_at": job.get("lease_expires_at"),
                "created_at": now,
                "updated_at": now,
                "started_at": job.get("started_at"),
                "completed_at": job.get("completed_at"),
            }
            self.jobs[jid] = rec
            return copy.deepcopy(rec)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.jobs.get(job_id)
            return copy.deepcopy(rec) if rec else None

    def find_job_by_idempotency_key(
        self, profile_id: str, job_type: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        with self._lock:
            for j in self.jobs.values():
                if (
                    j.get("profile_id") == profile_id
                    and j.get("job_type") == job_type
                    and j.get("idempotency_key") == idempotency_key
                ):
                    return copy.deepcopy(j)
            return None

    def update_job(self, job_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self.jobs.get(job_id)
            if not rec:
                return None
            rec.update({k: v for k, v in updates.items() if k != "job_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def claim_job(
        self, job_id: str, worker_id: str, lease_seconds: int = 300
    ) -> dict[str, Any] | None:
        from datetime import timedelta

        with self._lock:
            rec = self.jobs.get(job_id)
            if not rec:
                return None
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            status = rec.get("status")
            lease_exp = rec.get("lease_expires_at")
            lease_expired = bool(lease_exp and str(lease_exp) < now_iso)
            can_claim = status == "queued" or (status == "processing" and (not lease_exp or lease_expired))
            if not can_claim or rec.get("cancel_requested"):
                return None
            rec["status"] = "processing"
            rec["progress"] = max(int(rec.get("progress") or 0), 10)
            rec["started_at"] = rec.get("started_at") or now_iso
            rec["lease_owner"] = worker_id
            # Unique per-claim fencing token (protects even when same worker_id reclaims)
            rec["lease_token"] = _new_id()
            rec["lease_expires_at"] = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
            rec["updated_at"] = now_iso
            return copy.deepcopy(rec)

    def renew_job_lease(
        self, job_id: str, lease_token: str, lease_seconds: int = 300
    ) -> bool:
        from datetime import timedelta

        if not lease_token:
            return False
        with self._lock:
            rec = self.jobs.get(job_id)
            if (
                not rec
                or rec.get("status") != "processing"
                or rec.get("lease_token") != lease_token
            ):
                return False
            now_dt = datetime.now(timezone.utc)
            rec["lease_expires_at"] = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
            rec["updated_at"] = now_dt.isoformat()
            return True

    def update_job_if_lease_owner(
        self, job_id: str, lease_token: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not lease_token:
            return None
        with self._lock:
            rec = self.jobs.get(job_id)
            if not rec or rec.get("lease_token") != lease_token:
                return None
            rec.update({k: v for k, v in updates.items() if k != "job_id"})
            rec["updated_at"] = _utc_now()
            return copy.deepcopy(rec)

    def list_recoverable_jobs(self, now_iso: str | None = None) -> list[dict[str, Any]]:
        cutoff = now_iso or _utc_now()
        with self._lock:
            recoverable = []
            for rec in self.jobs.values():
                if rec.get("cancel_requested"):
                    continue
                if rec.get("status") == "queued":
                    recoverable.append(copy.deepcopy(rec))
                elif rec.get("status") == "processing":
                    lease_exp = rec.get("lease_expires_at")
                    if not lease_exp or str(lease_exp) < cutoff:
                        recoverable.append(copy.deepcopy(rec))
            return recoverable

    # ---- Audit logs ----
    def create_audit_log(self, entry: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = {
                **entry,
                "audit_id": entry.get("audit_id") or _new_id(),
                "created_at": _utc_now(),
            }
            self.audit_logs.append(rec)
            return copy.deepcopy(rec)

    def list_audit_logs_for_profile(self, profile_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(a) for a in self.audit_logs if a.get("profile_id") == profile_id]
