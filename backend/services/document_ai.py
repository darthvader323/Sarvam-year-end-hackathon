"""Sarvam Document AI: the writing in a photograph or PDF, as plain text."""
from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError

_DONE = {"completed", "partially_completed"}
_FAILED = {"failed", "rejected"}
_TAG = re.compile(r"<[^>]+>")


@dataclass
class DocumentText:
    text: str
    pages: int
    partial: bool


def text_from_results(results: dict) -> DocumentText:
    """The written words in reading order. Page numbers and descriptions of pictures are not writing."""
    pages: list[str] = []
    partial = False
    for document in results.get("documents") or []:
        partial = partial or bool(document.get("partial"))
        for page in sorted(document.get("pages") or [], key=lambda p: p.get("page_num") or 0):
            blocks = []
            for block in sorted(page.get("blocks") or [], key=lambda b: b.get("reading_order") or 0):
                tag = str(block.get("layout_tag") or "").lower()
                if any(skip in tag for skip in ("page-number", "page_number", "image", "figure", "picture", "logo")):
                    continue
                words = str(block.get("text") or "")
                if "<" in words:  # tables arrive as HTML
                    words = re.sub(r"</(tr|p|li|h\d)>|<br\s*/?>", "\n", words)
                    words = re.sub(r"</t[dh]>", "  ", words)
                    words = html.unescape(_TAG.sub("", words))
                if words.strip():
                    blocks.append(words.strip())
            if blocks:
                pages.append("\n".join(blocks))
    total = (results.get("usage") or {}).get("pages_total") or len(pages)
    return DocumentText(text="\n\n".join(pages), pages=int(total), partial=partial or results.get("status") == "partially_completed")


class DocumentAIService:
    def __init__(self, settings: Settings, *, poll_seconds: float = 2.0, timeout_seconds: float = 240.0) -> None:
        self.settings = settings
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds

    def read(self, data: bytes, *, filename: str, mime_type: str, language: str, content_type: str, request_key: str) -> DocumentText:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError("SARVAM_NOT_CONFIGURED", "The Sarvam key is not set on the server.")
        base = f"{self.settings.sarvam_api_base_url.rstrip('/')}/doc-ai/v1/job"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        try:
            with httpx.Client(timeout=60.0) as client:
                submitted = client.post(
                    f"{base}/parse",
                    # The same key for a retried job returns the first one, so a restart is not billed twice.
                    headers={**headers, "Idempotency-Key": request_key},
                    files={"file": (filename, data, mime_type)},
                    data={"language": language, "output_format": "json", "content_type": content_type},
                )
                self._check(submitted)
                job_id = submitted.json()["job_id"]
                deadline = time.monotonic() + self.timeout_seconds
                while True:
                    status = client.get(f"{base}/{job_id}/status", headers=headers)
                    self._check(status)
                    state = status.json().get("status")
                    if state in _DONE:
                        break
                    if state in _FAILED:
                        raise UpstreamProviderError(
                            code="DOCUMENT_UNREADABLE",
                            message="The writing could not be read. Try a sharper, well-lit photograph or a clearer scan.",
                        )
                    if time.monotonic() > deadline:
                        raise UpstreamProviderError(code="DOCUMENT_TIMEOUT", message="Reading took too long. Please try again.")
                    time.sleep(self.poll_seconds)
                results = client.get(f"{base}/{job_id}/results", headers=headers)
                self._check(results)
                return text_from_results(results.json())
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise UpstreamProviderError(code="DOCUMENT_SERVICE_ERROR", message="The reading service did not answer properly. Please try again.") from exc

    @staticmethod
    def _check(response: httpx.Response) -> None:
        if response.status_code < 300:
            return
        messages = {
            400: "This file could not be read. Use a clear JPEG or PNG photo, or a PDF of up to 20 pages.",
            402: "The Sarvam account has no credit left for reading documents.",
            413: "This file is too large to read.",
            429: "The reading service is busy. Please try again in a minute.",
        }
        raise UpstreamProviderError(
            code="DOCUMENT_REJECTED",
            message=messages.get(response.status_code, "The reading service is unavailable. Please try again."),
        )
