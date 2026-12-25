from __future__ import annotations

import io
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger
from services.audio import split_wav, to_wav, wav_duration_seconds

logger = get_logger(__name__)

_SUPPORTED_MODES = frozenset({"transcribe", "verbatim", "codemix", "translate", "translit"})
_TIMESTAMP_MODES = _SUPPORTED_MODES - {"translate"}
# The synchronous speech-to-text endpoint accepts at most 30 seconds per request.
_MAX_REQUEST_SECONDS = 29.0


@dataclass
class TranscriptionResult:
    language: str
    verbatim_transcript: str
    mode: str
    segments: list[dict[str, Any]] = field(default_factory=list)
    request_id: str | None = None
    model: str = "saaras:v4"
    warnings: list[str] = field(default_factory=list)


class SaarasService:
    """Adapter for Sarvam Saaras v4 speech-to-text API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _build_headers(self) -> dict[str, str]:
        return {"api-subscription-key": self.settings.sarvam_api_key}

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "recording.webm",
        mime_type: str = "audio/webm",
        mode: str = "transcribe",
        language_code: str = "unknown",
        keyterms: list[str] | None = None,
    ) -> TranscriptionResult:
        """Transcribe audio of any length, splitting long recordings into several requests."""
        options: dict[str, Any] = {"mode": mode, "language_code": language_code, "keyterms": keyterms}
        is_wav = audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE"
        wav = None
        if self.settings.sarvam_configured:
            wav = audio_bytes if is_wav else to_wav(audio_bytes)
        duration = wav_duration_seconds(wav) if wav else None
        if duration is None or duration <= _MAX_REQUEST_SECONDS:
            return self._transcribe_one(audio_bytes, filename=filename, mime_type=mime_type, **options)

        results: list[TranscriptionResult] = []
        segments: list[dict[str, Any]] = []
        for index, (offset, piece) in enumerate(split_wav(wav, max_seconds=_MAX_REQUEST_SECONDS)):
            part = self._transcribe_one(
                piece, filename=f"part-{index}.wav", mime_type="audio/wav", **options
            )
            results.append(part)
            for seg in part.segments:
                for key in ("start_seconds", "end_seconds"):
                    if seg[key] is not None:
                        seg[key] = round(seg[key] + offset, 2)
                segments.append(seg)
        first = results[0]
        return TranscriptionResult(
            language=first.language,
            verbatim_transcript=" ".join(r.verbatim_transcript for r in results if r.verbatim_transcript),
            mode=first.mode,
            segments=segments,
            request_id=first.request_id,
            model=first.model,
            warnings=[w for r in results for w in r.warnings],
        )

    def _transcribe_one(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "recording.webm",
        mime_type: str = "audio/webm",
        mode: str = "transcribe",
        language_code: str = "unknown",
        keyterms: list[str] | None = None,
    ) -> TranscriptionResult:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Speech transcription service is not configured.",
            )

        effective_mode = mode if mode in _SUPPORTED_MODES else "transcribe"
        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/speech-to-text"

        data: dict[str, Any] = {
            "model": self.settings.sarvam_saaras_model,
            "mode": effective_mode,
        }
        if language_code and language_code != "unknown":
            data["language_code"] = language_code
        if keyterms:
            data["keyterms"] = json.dumps(keyterms[:50], ensure_ascii=False)
        if effective_mode in _TIMESTAMP_MODES:
            data["timestamp_granularity"] = "word"

        last_exc: Exception | None = None
        for attempt in range(self.settings.sarvam_max_retries + 1):
            start = time.perf_counter()
            try:
                files = {"file": (filename, io.BytesIO(audio_bytes), mime_type)}
                with httpx.Client(timeout=self.settings.sarvam_timeout_seconds) as client:
                    resp = client.post(
                        url,
                        headers=self._build_headers(),
                        data=data,
                        files=files,
                    )
                latency_ms = round((time.perf_counter() - start) * 1000, 2)
                if resp.status_code >= 500 or resp.status_code == 429:
                    last_exc = UpstreamProviderError(
                        code="SAARAS_UPSTREAM_ERROR",
                        message="Speech transcription provider is temporarily unavailable.",
                    )
                    if attempt < self.settings.sarvam_max_retries:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    raise last_exc
                if resp.status_code >= 400:
                    logger.warning(
                        "Saaras returned client error",
                        extra={
                            "structured": {
                                "status_code": resp.status_code,
                                "latency_ms": latency_ms,
                            }
                        },
                    )
                    raise UpstreamProviderError(
                        code="SAARAS_REQUEST_REJECTED",
                        message="Speech transcription request could not be processed.",
                    )

                body = resp.json()
                transcript_text = str(body.get("transcript") or "").strip()
                detected_lang = str(body.get("language_code") or language_code or "unknown")
                if detected_lang == "unknown":
                    detected_lang = "hi-IN"

                # Map only real timestamps returned by provider — never fabricate them.
                segments: list[dict[str, Any]] = []
                raw_ts = body.get("timestamps") or {}
                if isinstance(body.get("words"), list) and body["words"]:
                    raw_ts = {
                        "words": [w.get("text", "") for w in body["words"]],
                        "start_time_seconds": [w.get("start") for w in body["words"]],
                        "end_time_seconds": [w.get("end") for w in body["words"]],
                    }
                if isinstance(raw_ts, dict) and raw_ts.get("words"):
                    words = raw_ts.get("words") or []
                    starts = raw_ts.get("start_time_seconds") or []
                    ends = raw_ts.get("end_time_seconds") or []
                    chunk_words: list[str] = []
                    chunk_start: float | None = None
                    chunk_end: float | None = None
                    for idx, word in enumerate(words):
                        w_start = starts[idx] if idx < len(starts) else None
                        w_end = ends[idx] if idx < len(ends) else None
                        if chunk_start is None:
                            chunk_start = float(w_start) if w_start is not None else None
                        chunk_end = float(w_end) if w_end is not None else chunk_end
                        chunk_words.append(str(word))
                        if len(chunk_words) >= 24 or str(word).endswith(("।", ".", "?", "!")):
                            segments.append(
                                {
                                    "segment_id": str(uuid.uuid4()),
                                    "start_seconds": chunk_start,
                                    "end_seconds": chunk_end,
                                    "text": " ".join(chunk_words),
                                    "speaker_id": None,
                                }
                            )
                            chunk_words = []
                            chunk_start = None
                            chunk_end = None
                    if chunk_words:
                        segments.append(
                            {
                                "segment_id": str(uuid.uuid4()),
                                "start_seconds": chunk_start,
                                "end_seconds": chunk_end,
                                "text": " ".join(chunk_words),
                                "speaker_id": None,
                            }
                        )
                elif isinstance(body.get("segments"), list):
                    for seg in body["segments"]:
                        segments.append(
                            {
                                "segment_id": str(uuid.uuid4()),
                                "start_seconds": seg.get("start_seconds"),
                                "end_seconds": seg.get("end_seconds"),
                                "text": str(seg.get("text") or ""),
                                "speaker_id": seg.get("speaker_id"),
                            }
                        )
                elif transcript_text:
                    segments.append(
                        {
                            "segment_id": str(uuid.uuid4()),
                            "start_seconds": None,
                            "end_seconds": None,
                            "text": transcript_text,
                            "speaker_id": None,
                        }
                    )

                logger.info(
                    "Saaras transcription completed",
                    extra={
                        "structured": {
                            "model": self.settings.sarvam_saaras_model,
                            "mode": effective_mode,
                            "language": detected_lang,
                            "latency_ms": latency_ms,
                            "provider_request_id": body.get("request_id"),
                        }
                    },
                )
                return TranscriptionResult(
                    language=detected_lang,
                    verbatim_transcript=transcript_text,
                    mode=effective_mode,
                    segments=segments,
                    request_id=body.get("request_id") or resp.headers.get("x-request-id"),
                    model=self.settings.sarvam_saaras_model,
                    warnings=list(body.get("warnings") or []),
                )
            except UpstreamProviderError:
                raise
            except httpx.TimeoutException as exc:
                last_exc = UpstreamProviderError(
                    code="SAARAS_TIMEOUT",
                    message="Speech transcription timed out. Please retry.",
                )
                if attempt < self.settings.sarvam_max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise last_exc from exc
            except Exception as exc:
                logger.error(
                    "Saaras unexpected failure",
                    extra={"structured": {"exception_type": type(exc).__name__}},
                )
                raise UpstreamProviderError(
                    code="SAARAS_ERROR",
                    message="Speech transcription failed unexpectedly.",
                ) from exc

        raise last_exc or UpstreamProviderError(
            code="SAARAS_ERROR",
            message="Speech transcription failed.",
        )
