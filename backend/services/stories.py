"""A person's approved transcripts: what they actually said, for details a summary leaves out."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from models.enums import VerificationStatus
from repositories.base import DataRepository
from services.documents import heading, is_document

_reads = ThreadPoolExecutor(max_workers=8, thread_name_prefix="stories")


def approved_stories(
    repo: DataRepository, profile_id: str, *, reviewed_only: bool = False, max_chars: int = 12000
) -> list[dict[str, Any]]:
    """Newest first. A transcript is approved once memories were made from it.

    A story with a rejected memory is left out whole, since the rejected words are in it.
    With ``reviewed_only``, at least one of its memories must also have been verified.
    """
    memories, _ = repo.list_memories(profile_id, page=1, limit=100)
    by_recording: dict[str, list[dict[str, Any]]] = {}
    for m in memories:
        if m.get("source_recording_id") and m.get("source_transcript_id"):
            by_recording.setdefault(m["source_recording_id"], []).append(m)

    chosen: list[list[dict[str, Any]]] = []
    for items in by_recording.values():
        statuses = {m.get("verification_status") for m in items}
        if VerificationStatus.REJECTED.value in statuses:
            continue
        if reviewed_only and VerificationStatus.VERIFIED.value not in statuses:
            continue
        chosen.append(sorted(items, key=lambda m: str(m.get("created_at") or ""), reverse=True))
    chosen.sort(key=lambda items: str(items[0].get("created_at") or ""), reverse=True)

    transcripts = _reads.map(repo.get_transcript, [items[0]["source_transcript_id"] for items in chosen])
    stories: list[dict[str, Any]] = []
    for items, transcript in zip(chosen, transcripts):
        source = repo.get_recording(items[0]["source_recording_id"])
        # One long document must not crowd out what they said aloud.
        limit = min(max_chars, 3000) if is_document(source) else max_chars
        text = str((transcript or {}).get("verbatim_transcript") or "").strip()[:limit]
        if not text:
            continue
        max_chars -= len(text)
        stories.append({"text": text, "memories": items, "heading": heading(source) if is_document(source) else ""})
        if max_chars <= 0:
            break
    return stories


def stories_block(stories: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        " ".join(f"[memory_id={m['memory_id']}]" for m in s["memories"])
        + (f"\n{s['heading']}" if s.get("heading") else "")
        + f"\n{s['text']}"
        for s in stories
    )
