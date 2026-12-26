from __future__ import annotations

import base64
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from core.config import Settings
from core.errors import BadRequestError, ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger
from models.enums import SUPPORTED_BULBUL_EMOTION_TAGS
from services.audio import PCM_RATE, stream_audio, concat_wav

logger = get_logger(__name__)

_TAG_RE = re.compile(r"(<[a-zA-Z_]+>|\[[A-Z_]+\])")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[।.!?])\s+")


def extract_tags(text: str) -> list[str]:
    return _TAG_RE.findall(text)


def validate_emotion_tags(text: str) -> list[str]:
    unsupported = [t for t in extract_tags(text) if t not in SUPPORTED_BULBUL_EMOTION_TAGS]
    if unsupported:
        raise BadRequestError(
            code="UNSUPPORTED_EMOTION_TAG",
            message=f"Unsupported narration emotion tag(s): {', '.join(sorted(set(unsupported)))}",
            details={"supported_tags": sorted(SUPPORTED_BULBUL_EMOTION_TAGS)},
        )
    return extract_tags(text)


def split_text_for_bulbul(text: str, max_chars: int = 500) -> list[str]:
    """Split text at sentence boundaries ensuring every chunk (including tags) <= max_chars."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    sentences = _SENTENCE_SPLIT_RE.split(cleaned)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        s = sentence.strip()
        if not s:
            continue
        if len(s) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            # Hard-split oversized single sentence at whitespace
            words = s.split()
            part = ""
            for w in words:
                candidate = f"{part} {w}".strip() if part else w
                if len(candidate) <= max_chars:
                    part = candidate
                else:
                    if part:
                        chunks.append(part)
                    # A single word longer than the limit is split, never truncated.
                    while len(w) > max_chars:
                        chunks.append(w[:max_chars])
                        w = w[max_chars:]
                    part = w
            if part:
                chunks.append(part)
            continue

        candidate = f"{current} {s}".strip() if current else s
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = s

    if current:
        chunks.append(current)
    return chunks


@dataclass
class BulbulNarrationResult:
    audio_bytes: bytes
    content_type: str = "audio/wav"
    model: str = "bulbul:v4-pro"
    speaker: str = ""
    language: str = "hi-IN"
    segments_metadata: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    request_ids: list[str] = field(default_factory=list)


class BulbulProService:
    """Adapter for Sarvam Bulbul v4 Pro expressive narration (REST only, <=500 chars/request)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def stream(self, text: str, *, language_code: str = "hi-IN") -> Iterator[bytes]:
        """Conversational speech as it is made. The expressive Pro model takes too long to chat with."""
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Expressive narration service is not configured.",
            )
        for part in split_text_for_bulbul(text, max_chars=3000):
            yield from stream_audio(
                f"{self.settings.sarvam_api_base_url.rstrip('/')}/text-to-speech/stream",
                timeout=self.settings.sarvam_timeout_seconds,
                error_code="BULBUL_REQUEST_REJECTED",
                message="Speech could not be made.",
                headers={"api-subscription-key": self.settings.sarvam_api_key},
                json={
                    "text": part,
                    "language_code": language_code,
                    "model": "bulbul:v3",
                    "speaker": "shubh",
                    "output_audio_codec": "linear16",
                    "speech_sample_rate": PCM_RATE,
                },
            )

    def synthesize(
        self,
        text: str,
        *,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        style: str | None = None,
        idempotency_key: str | None = None,
    ) -> BulbulNarrationResult:
        validate_emotion_tags(text)
        chunks = split_text_for_bulbul(text, max_chars=self.settings.sarvam_bulbul_max_chars)
        if not chunks:
            raise BadRequestError("EMPTY_NARRATION_TEXT", "Narration text cannot be empty.")

        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Expressive narration service is not configured.",
            )

        effective_speaker = speaker or self.settings.sarvam_bulbul_default_speaker
        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/text-to-speech"
        headers = {
            "api-subscription-key": self.settings.sarvam_api_key,
            "Content-Type": "application/json",
        }

        audio_parts: list[bytes] = []
        segments_meta: list[dict[str, Any]] = []
        warnings: list[str] = []
        request_ids: list[str] = []
        timeout_sec = max(self.settings.sarvam_timeout_seconds, 65.0)

        for idx, chunk in enumerate(chunks):
            chunk_headers = dict(headers)
            if idempotency_key:
                chunk_headers["Idempotency-Key"] = f"{idempotency_key}-{idx}"
            payload = {
                "text": chunk,
                "language_code": language_code,
                "model": self.settings.sarvam_bulbul_model,
                "speaker": effective_speaker,
            }
            start = time.perf_counter()
            last_exc: Exception | None = None
            body: dict[str, Any] | None = None
            req_id: str | None = None

            for attempt in range(self.settings.sarvam_max_retries + 1):
                try:
                    with httpx.Client(timeout=timeout_sec) as client:
                        resp = client.post(url, headers=chunk_headers, json=payload)
                    latency_ms = round((time.perf_counter() - start) * 1000, 2)
                    if resp.status_code >= 500 or resp.status_code == 429:
                        last_exc = UpstreamProviderError(
                            code="BULBUL_UPSTREAM_ERROR",
                            message="Narration provider is temporarily unavailable.",
                        )
                        if attempt < self.settings.sarvam_max_retries:
                            time.sleep(0.5 * (attempt + 1))
                            continue
                        raise last_exc
                    if resp.status_code >= 400:
                        logger.warning(
                            "Bulbul Pro returned client error",
                            extra={
                                "structured": {
                                    "status_code": resp.status_code,
                                    "chunk_index": idx,
                                    "latency_ms": latency_ms,
                                }
                            },
                        )
                        raise UpstreamProviderError(
                            code="BULBUL_REQUEST_REJECTED",
                            message="Expressive narration request could not be processed.",
                        )
                    body = resp.json()
                    req_id = body.get("request_id") or resp.headers.get("x-request-id")
                    break
                except UpstreamProviderError:
                    raise
                except httpx.TimeoutException as exc:
                    last_exc = UpstreamProviderError(
                        code="BULBUL_TIMEOUT",
                        message="Narration generation timed out.",
                    )
                    if attempt < self.settings.sarvam_max_retries:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    raise last_exc from exc

            if body is None:
                raise last_exc or UpstreamProviderError(
                    code="BULBUL_ERROR",
                    message="Narration generation failed.",
                )

            audios = body.get("audios") or []
            audio_b64 = audios[0] if audios else body.get("audio_b64")
            if not audio_b64:
                raise UpstreamProviderError(
                    code="BULBUL_EMPTY_AUDIO",
                    message="Narration provider returned empty audio.",
                )
            audio_parts.append(base64.b64decode(audio_b64))
            chunk_warnings = list(body.get("warnings") or [])
            warnings.extend(chunk_warnings)
            if req_id:
                request_ids.append(req_id)
            segments_meta.append(
                {
                    "index": idx,
                    "char_count": len(chunk),
                    "tags": extract_tags(chunk),
                    "request_id": req_id,
                    "warnings": chunk_warnings,
                    "style": style,
                }
            )

        logger.info(
            "Bulbul narration completed",
            extra={
                "structured": {
                    "model": self.settings.sarvam_bulbul_model,
                    "speaker": effective_speaker,
                    "language": language_code,
                    "chunks": len(chunks),
                    "request_ids": request_ids,
                }
            },
        )
        return BulbulNarrationResult(
            audio_bytes=concat_wav(audio_parts),
            content_type="audio/wav",
            model=self.settings.sarvam_bulbul_model,
            speaker=effective_speaker,
            language=language_code,
            segments_metadata=segments_meta,
            warnings=warnings,
            request_ids=request_ids,
        )
