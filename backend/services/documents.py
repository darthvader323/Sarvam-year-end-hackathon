"""What a document is, so its words are never mistaken for the person's own speech."""
from __future__ import annotations

from typing import Any

DOCUMENT = "document"

# Who wrote it, relative to the person whose story this is.
AUTHORS = {
    "them": "written by them, such as a letter or diary",
    "about": "written by someone else about them",
    "record": "an official record, such as a certificate",
}

MAX_BYTES = 15 * 1024 * 1024
MAX_TEXT = 30_000


def file_kind(data: bytes) -> tuple[str, str] | None:
    """(mime type, extension) from the file's own first bytes, never from its name."""
    if data.startswith(b"%PDF-"):
        return "application/pdf", "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    return None


def is_document(source: dict[str, Any] | None) -> bool:
    return bool(source) and source.get("recording_type") == DOCUMENT


def author_of(source: dict[str, Any]) -> str:
    return (source.get("document_meta") or {}).get("author") or "about"


def heading(source: dict[str, Any]) -> str:
    """One line that tells a language model what it is reading."""
    author = author_of(source)
    who = AUTHORS.get(author, AUTHORS["about"])
    rule = "their writing, not their speech" if author == "them" else "NOT their words: never quote it as something they said"
    return f"[FROM A DOCUMENT {who}; {rule}]"
