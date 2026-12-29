from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from core.errors import UpstreamProviderError
from core.logging import get_logger
from models.enums import DateCertainty, EntityType, VerificationStatus
from prompts.memory_extraction import (
    MEMORY_EXTRACTION_PROMPT_VERSION,
    MEMORY_EXTRACTION_SYSTEM_PROMPT,
    build_extraction_user_prompt,
    document_rules,
)
from repositories.base import DataRepository
from schemas.memories import ExtractedMemoriesPayload
from services.documents import author_of, is_document
from services.sarvam_llm import SarvamLLMService

logger = get_logger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _find_matching_segments(
    excerpt: str, segments: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return real provider segments that contain the excerpt (never trusts LLM timestamps)."""
    norm_excerpt = _normalize_text(excerpt)
    if not norm_excerpt:
        return []
    matched: list[dict[str, Any]] = []
    for seg in segments:
        seg_text = _normalize_text(str(seg.get("text") or ""))
        if not seg_text:
            continue
        if norm_excerpt in seg_text or seg_text in norm_excerpt:
            matched.append(seg)
    return matched


_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


def stated_year(evidence: list[dict[str, Any]]) -> int | None:
    """The year, only if the person's own words for this memory mention exactly one."""
    years = {int(y) for ev in evidence for y in _YEAR_RE.findall(str(ev.get("excerpt") or ""))}
    return years.pop() if len(years) == 1 else None


def verify_quotes(
    quotes: list[str],
    verbatim_transcript: str,
) -> tuple[list[str], list[str]]:
    """Keep only quotes that appear verbatim in the transcript (whitespace-normalized).

    Returns (verified_quotes, dropped_quotes). Never persists fabricated quotes.
    """
    norm_transcript = _normalize_text(verbatim_transcript)
    verified: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()

    for raw_q in quotes:
        cleaned = str(raw_q or "").strip()
        norm_q = _normalize_text(cleaned)
        if not norm_q:
            continue
        if norm_transcript and norm_q in norm_transcript:
            if norm_q not in seen:
                seen.add(norm_q)
                verified.append(cleaned)
        else:
            dropped.append(cleaned)
    return verified, dropped


def verify_source_evidence(
    *,
    raw_evidence: list[dict[str, Any]],
    quotes: list[str],
    verbatim_transcript: str,
    segments: list[dict[str, Any]],
    transcript_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Verify evidence excerpts against the verbatim transcript and resolve real timestamps.

    Returns (verified_evidence_list, matched_unique_segments).
    Never trusts LLM-supplied timestamps and never attaches blind segment-0 fallback evidence.
    """
    norm_transcript = _normalize_text(verbatim_transcript)
    verified: list[dict[str, Any]] = []
    seen_excerpts: set[str] = set()
    matched_segments_by_key: dict[str, dict[str, Any]] = {}

    def _try_accept_excerpt(excerpt: str) -> bool:
        norm_ex = _normalize_text(excerpt)
        if not norm_ex or norm_ex in seen_excerpts:
            return False
        if not norm_transcript or norm_ex not in norm_transcript:
            return False
        segs = _find_matching_segments(norm_ex, segments)
        start_s: float | None = None
        end_s: float | None = None
        if segs:
            starts = [s["start_seconds"] for s in segs if s.get("start_seconds") is not None]
            ends = [s["end_seconds"] for s in segs if s.get("end_seconds") is not None]
            start_s = float(min(starts)) if starts else None
            end_s = float(max(ends)) if ends else None
            for s in segs:
                key = str(s.get("segment_id") or f"{s.get('start_seconds')}:{s.get('end_seconds')}:{s.get('text', '')[:30]}")
                matched_segments_by_key[key] = s
        seen_excerpts.add(norm_ex)
        verified.append(
            {
                "transcript_id": transcript_id,
                "start_seconds": start_s,
                "end_seconds": end_s,
                "excerpt": excerpt.strip(),
            }
        )
        return True

    for ev in raw_evidence:
        _try_accept_excerpt(str(ev.get("excerpt") or ""))

    # If LLM omitted or fabricated evidence, attempt to anchor ONLY on verified direct quotes
    if not verified and quotes:
        for quote in quotes:
            _try_accept_excerpt(str(quote))

    return verified, list(matched_segments_by_key.values())


def build_chunks_for_memory(memory: dict[str, Any]) -> list[dict[str, Any]]:
    """Build searchable chunks scoped strictly to this memory's title, summary, and verified evidence."""
    mid = memory["memory_id"]
    profile_id = memory["profile_id"]
    recording_id = memory["source_recording_id"]
    transcript_id = memory.get("source_transcript_id")
    language = memory.get("language") or "hi-IN"
    title = (memory.get("title") or "").strip()
    summary = (memory.get("summary") or "").strip()
    evidence_list = memory.get("source_evidence") or []

    chunks: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    for ev in evidence_list:
        excerpt = str(ev.get("excerpt") or "").strip()
        if not excerpt:
            continue
        chunk_text = f"{title}. {excerpt}" if title else excerpt
        norm = _normalize_text(chunk_text)
        if norm in seen_texts:
            continue
        seen_texts.add(norm)
        chunks.append(
            {
                "memory_id": mid,
                "profile_id": profile_id,
                "recording_id": recording_id,
                "transcript_id": ev.get("transcript_id") or transcript_id,
                "text": chunk_text,
                "language": language,
                "start_seconds": ev.get("start_seconds"),
                "end_seconds": ev.get("end_seconds"),
            }
        )

    summary_text = f"{title}. {summary}".strip(". ").strip()
    if summary_text:
        norm_sum = _normalize_text(summary_text)
        if norm_sum not in seen_texts:
            # A summary may synthesize multiple evidence spans, so never attach
            # the first evidence item's timestamps as a precise source location.
            chunks.append(
                {
                    "memory_id": mid,
                    "profile_id": profile_id,
                    "recording_id": recording_id,
                    "transcript_id": transcript_id,
                    "text": summary_text,
                    "language": language,
                    "start_seconds": None,
                    "end_seconds": None,
                }
            )
    return chunks


def split_text(text: str, size: int = 3500) -> list[str]:
    """Parts of at most ``size`` characters, broken between lines where possible."""
    parts: list[str] = []
    while len(text) > size:
        cut = max(text.rfind("\n", 0, size), text.rfind("। ", 0, size) + 1, text.rfind(". ", 0, size) + 1)
        cut = cut if cut > size // 2 else size
        parts.append(text[:cut].strip())
        text = text[cut:]
    return [*parts, text.strip()]


def unused_sentences(text: str, items: list[Any]) -> str:
    """Sentences that no memory gives as its evidence. Very short lines are greetings and sign-offs."""
    used = _normalize_text(" ".join(str(ev.excerpt or "") for item in items for ev in item.source_evidence))
    sentences = [_normalize_text(s) for s in re.split(r"(?<=[।.!?])\s+|\n+", text)]
    return "\n".join(s for s in sentences if len(s) > 15 and s.rstrip("।.!?") not in used)


def reindex_memory_chunks(repo: DataRepository, memory: dict[str, Any]) -> None:
    """Replace searchable chunks for a memory after edits (e.g., title/summary update)."""
    repo.delete_chunks_for_memory(memory["memory_id"])
    new_chunks = build_chunks_for_memory(memory)
    if new_chunks:
        repo.create_memory_chunks(new_chunks)


class MemoryExtractionService:
    """Extracts, verifies, and persists structured memories atomically with rollback on failure."""

    def __init__(self, repo: DataRepository, llm: SarvamLLMService) -> None:
        self.repo = repo
        self.llm = llm

    def extract_and_persist(
        self,
        *,
        recording: dict[str, Any],
        transcript: dict[str, Any],
        extraction_version: str = "v1",
    ) -> list[dict[str, Any]]:
        verbatim = transcript.get("verbatim_transcript") or ""
        language = transcript.get("language") or recording.get("language_hint") or "hi-IN"
        transcript_id = transcript["transcript_id"]
        recording_id = recording["recording_id"]
        profile_id = recording["profile_id"]

        # Avoid creating duplicate memories when retrying the same (transcript_id, extraction_version)
        existing = self.repo.list_memories_for_transcript(
            transcript_id, extraction_version=extraction_version
        )
        if existing:
            return existing

        person = (self.repo.get_profile(profile_id) or {}).get("display_name") or ""
        written = is_document(recording)
        system_prompt = MEMORY_EXTRACTION_SYSTEM_PROMPT + (document_rules(author_of(recording)) if written else "")
        items: list[Any] = []
        def ask(part: str) -> list[Any]:
            nonlocal llm_meta
            raw_json, llm_meta = self.llm.complete_json(
                system_prompt=system_prompt,
                user_prompt=build_extraction_user_prompt(
                    transcript_id=transcript_id,
                    transcript_text=part,
                    language=language,
                    category_hint=recording.get("category"),
                    person_name=person,
                ),
                temperature=0.1,
                max_tokens=2000,
            )
            try:
                return list(ExtractedMemoriesPayload.model_validate(raw_json).memories)
            except ValidationError as exc:
                logger.warning(
                    "Memory extraction JSON failed schema validation",
                    extra={"structured": {"error_count": len(exc.errors())}},
                )
                raise UpstreamProviderError(
                    code="EXTRACTION_VALIDATION_FAILED",
                    message="Extracted memory data failed schema validation.",
                ) from exc

        llm_meta: Any = None
        # A document can be many pages; one reply could not hold all of its memories.
        for part in (split_text(verbatim) if written else [verbatim]):
            found = ask(part)
            items.extend(found)
            # Written pages are dense and later lines get passed over, so ask once more about those alone.
            missed = unused_sentences(part, found) if written and found else ""
            if missed:
                items.extend(ask(missed))

        now_iso = datetime.now(timezone.utc).isoformat()
        run_id = str(uuid.uuid4())
        segments = transcript.get("segments") or []
        created_memories: list[dict[str, Any]] = []

        try:
            for item in items:
                verified_quotes, dropped_quotes = verify_quotes(
                    list(item.quotes),
                    verbatim,
                )
                raw_evidence = [ev.model_dump(mode="json") for ev in item.source_evidence]
                verified_evidence, _matched_segs = verify_source_evidence(
                    raw_evidence=raw_evidence,
                    quotes=verified_quotes,
                    verbatim_transcript=verbatim,
                    segments=segments,
                    transcript_id=transcript_id,
                )

                if item.time_period.start_year is None:
                    year = stated_year(verified_evidence)
                    if year:
                        item.time_period.start_year = year
                        item.time_period.certainty = DateCertainty.CONFIRMED.value

                uncertainties = list(item.uncertainties)
                if dropped_quotes:
                    note = f"{len(dropped_quotes)} unverified quote(s) discarded during transcript verification."
                    if note not in uncertainties:
                        uncertainties.append(note)
                if not verified_evidence:
                    note = "No exact transcript span could be automatically verified."
                    if note not in uncertainties:
                        uncertainties.append(note)

                memory_record = self.repo.create_memory(
                    {
                        "profile_id": profile_id,
                        "source_recording_id": recording_id,
                        "source_transcript_id": transcript_id,
                        "title": item.title,
                        "summary": item.summary,
                        "category": item.category or recording.get("category"),
                        "language": item.language or language,
                        "time_period": item.time_period.model_dump(mode="json"),
                        "quotes": verified_quotes,
                        "cultural_references": list(item.cultural_references),
                        "uncertainties": uncertainties,
                        "source_evidence": verified_evidence,
                        "fact_status": item.fact_status,
                        # Newly extracted memories ALWAYS require human review.
                        "verification_status": VerificationStatus.NEEDS_REVIEW.value,
                        "verified_by": None,
                        "verified_at": None,
                        "review_note": None,
                        "extraction_metadata": {
                            "provider": "sarvam",
                            "model": llm_meta.model,
                            "prompt_version": MEMORY_EXTRACTION_PROMPT_VERSION,
                            "extraction_version": extraction_version,
                            "extraction_run_id": run_id,
                            "request_id": llm_meta.request_id,
                            "language": item.language or language,
                            "created_at": now_iso,
                        },
                    }
                )
                created_memories.append(memory_record)
                mid = memory_record["memory_id"]

                # Index ONLY this memory's title, summary, and verified source_evidence
                chunks_to_create = build_chunks_for_memory(memory_record)
                if chunks_to_create:
                    self.repo.create_memory_chunks(chunks_to_create)

                # Persist extracted people and places (certainty already normalized by schema)
                for person in item.people:
                    ent = self.repo.upsert_entity(
                        {
                            "profile_id": profile_id,
                            "name": person.name.strip(),
                            "entity_type": EntityType.PERSON.value,
                            "relationship": person.relationship,
                            "description": None,
                            "certainty": person.certainty,
                        }
                    )
                    self.repo.link_memory_entity(
                        mid, ent["entity_id"], person.relationship, person.certainty
                    )

                for place in item.places:
                    ent = self.repo.upsert_entity(
                        {
                            "profile_id": profile_id,
                            "name": place.name.strip(),
                            "entity_type": EntityType.PLACE.value,
                            "relationship": None,
                            "description": None,
                            "certainty": place.certainty,
                        }
                    )
                    self.repo.link_memory_entity(mid, ent["entity_id"], None, place.certainty)

                # Persist timeline events — never invent dates!
                if item.events:
                    for ev in item.events:
                        date_val = str(ev.date) if ev.date else None
                        certainty = ev.date_certainty
                        if not date_val and certainty == DateCertainty.CONFIRMED.value:
                            certainty = DateCertainty.UNKNOWN.value
                        self.repo.create_event(
                            {
                                "profile_id": profile_id,
                                "memory_id": mid,
                                "title": item.title,
                                "description": ev.description,
                                "event_date": date_val,
                                "time_period": item.time_period.label,
                                "start_year": item.time_period.start_year,
                                "end_year": item.time_period.end_year,
                                "date_certainty": item.time_period.certainty
                                if certainty == DateCertainty.UNKNOWN.value and item.time_period.start_year
                                else certainty,
                                "category": memory_record.get("category"),
                                "verification_status": VerificationStatus.NEEDS_REVIEW.value,
                            }
                        )
                else:
                    self.repo.create_event(
                        {
                            "profile_id": profile_id,
                            "memory_id": mid,
                            "title": item.title,
                            "description": item.summary,
                            "event_date": None,
                            "time_period": item.time_period.label,
                            "start_year": item.time_period.start_year,
                            "end_year": item.time_period.end_year,
                            "date_certainty": item.time_period.certainty or DateCertainty.UNKNOWN.value,
                            "category": memory_record.get("category"),
                            "verification_status": VerificationStatus.NEEDS_REVIEW.value,
                        }
                    )
        except Exception:
            # Compensating rollback: delete any memories created during this failed extraction run
            for mem in created_memories:
                try:
                    self.repo.delete_memory(mem["memory_id"])
                except Exception as cleanup_exc:
                    logger.warning(
                        "Failed to roll back partially extracted memory",
                        extra={
                            "structured": {
                                "memory_id": mem.get("memory_id"),
                                "exception_type": type(cleanup_exc).__name__,
                            }
                        },
                    )
            raise

        return created_memories
