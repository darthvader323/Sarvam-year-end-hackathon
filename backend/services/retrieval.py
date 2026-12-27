from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.config import Settings
from core.logging import get_logger
from repositories.base import DataRepository
from services.embeddings import EmbeddingService
from services.mayura import MayuraService, detect_language_simple

logger = get_logger(__name__)


@dataclass
class RetrievalCandidate:
    memory_id: str
    recording_id: str | None
    transcript_id: str | None
    title: str
    summary: str
    excerpt: str
    language: str
    start_seconds: float | None
    end_seconds: float | None
    score: float
    # Everything recorded for this memory, not only the passage that matched the search.
    details: str = ""


def _spoken_words(chunk: str, memory: dict[str, Any]) -> str:
    """Chunks are indexed with the memory title in front; a quotation must not include it."""
    return chunk.removeprefix(f"{(memory.get('title') or '').strip()}. ")


def _memory_details(memory: dict[str, Any], events: list[dict[str, Any]]) -> str:
    lines = [
        f"recorded words: {ev['excerpt']}"
        for ev in memory.get("source_evidence") or []
        if ev.get("excerpt")
    ]
    lines += [f"event: {ev['description']}" for ev in events if ev.get("description")]
    period = memory.get("time_period") or {}
    stated = [str(period[k]) for k in ("label", "start_year", "end_year") if period.get(k)]
    if stated:
        lines.append(f"time period: {', '.join(stated)}")
    return "\n".join(lines)[:2500]


@dataclass
class RetrievalResult:
    query_language: str
    translated_query: str | None
    candidates: list[RetrievalCandidate] = field(default_factory=list)
    # Found by meaning: the nearest passages come back even when none is truly about the question.
    semantic: bool = False


class RetrievalService:
    """Memory retrieval by meaning (embeddings), with word and spelling matching alongside."""

    def __init__(
        self,
        repo: DataRepository,
        mayura: MayuraService,
        settings: Settings,
        embeddings: EmbeddingService | None = None,
    ) -> None:
        self.repo = repo
        self.mayura = mayura
        self.settings = settings
        self.embeddings = embeddings

    def _by_meaning(self, profile_id: str, query: str, verified_only: bool) -> list[dict[str, Any]] | None:
        """Nearest passages by embedding, or None if that search is not available."""
        if self.embeddings is None:
            return None
        try:
            # Passages are embedded the first time they are searched, so new and edited ones are covered.
            waiting = self.repo.chunks_without_embedding(profile_id)
            if waiting:
                for chunk, vector in zip(waiting, self.embeddings.embed([c["text"] for c in waiting])):
                    self.repo.set_chunk_embedding(chunk["chunk_id"], vector)
            return self.repo.match_memory_chunks(
                profile_id,
                self.embeddings.embed([query], query=True)[0],
                limit=self.settings.retrieval_top_k * 2,
                verified_only=verified_only,
            )
        except Exception as exc:
            logger.warning(
                "Search by meaning unavailable, matching words instead",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            return None

    def retrieve(
        self,
        *,
        profile_id: str,
        query: str,
        profile_language: str = "hi-IN",
        verified_only: bool = True,
    ) -> RetrievalResult:
        query_lang = detect_language_simple(query, default=profile_language)
        search_queries = [query]
        translated_query: str | None = None

        nearest = self._by_meaning(profile_id, query, verified_only)

        # Word matching needs the question in the archive's language; embeddings do not.
        if nearest is None and query_lang != profile_language and self.settings.sarvam_configured:
            try:
                tr = self.mayura.translate(
                    query,
                    source_language_code=query_lang,
                    target_language_code=profile_language,
                )
                if tr.translated_text and tr.translated_text.strip() != query.strip():
                    translated_query = tr.translated_text.strip()
                    search_queries.append(translated_query)
            except Exception as exc:
                logger.warning(
                    "Query translation fallback triggered",
                    extra={"structured": {"exception_type": type(exc).__name__}},
                )

        best_by_memory: dict[str, dict[str, Any]] = {}
        for hit in nearest or []:
            best_by_memory.setdefault(hit["memory_id"], hit)
        for sq in search_queries:
            hits = self.repo.search_memory_chunks(
                profile_id=profile_id,
                query=sq,
                limit=self.settings.retrieval_top_k * 2,
                verified_only=verified_only,
            )
            for hit in hits:
                score = float(hit.get("score") or 0.0)
                if score < self.settings.retrieval_min_score:
                    continue
                mid = hit["memory_id"]
                existing = best_by_memory.get(mid)
                if existing is None or score > float(existing.get("score") or 0.0):
                    best_by_memory[mid] = hit

        sorted_hits = sorted(
            best_by_memory.values(),
            key=lambda x: float(x.get("score") or 0.0),
            reverse=True,
        )[: self.settings.retrieval_top_k]

        candidates: list[RetrievalCandidate] = []
        for hit in sorted_hits:
            memory = self.repo.get_memory(hit["memory_id"])
            if not memory:
                continue
            # Defense-in-depth: never return unreviewed or rejected memories for AI answers
            if verified_only and memory.get("verification_status") != "verified":
                continue
            candidates.append(
                RetrievalCandidate(
                    memory_id=memory["memory_id"],
                    recording_id=memory.get("source_recording_id"),
                    transcript_id=hit.get("transcript_id") or memory.get("source_transcript_id"),
                    title=memory.get("title") or "",
                    summary=memory.get("summary") or "",
                    excerpt=_spoken_words(str(hit.get("text") or ""), memory)[:600],
                    details=_memory_details(memory, self.repo.list_events_for_memory(memory["memory_id"])),
                    language=memory.get("language") or profile_language,
                    start_seconds=hit.get("start_seconds"),
                    end_seconds=hit.get("end_seconds"),
                    score=round(float(hit.get("score") or 0.0), 4),
                )
            )

        return RetrievalResult(
            query_language=query_lang,
            translated_query=translated_query,
            candidates=candidates,
            semantic=nearest is not None,
        )
