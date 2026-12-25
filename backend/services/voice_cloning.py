from __future__ import annotations

import base64
import io
import time
from dataclasses import dataclass

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger
from services.audio import concat_wav, to_wav
from services.bulbul_pro import split_text_for_bulbul

logger = get_logger(__name__)

# Longest text the clone endpoint accepts in one REST request.
_MAX_CLONE_CHARS = 1000
# Formats the create-voice endpoint documents; anything else (e.g. browser webm) is converted.
_REFERENCE_MIME_TYPES = frozenset(
    {"audio/wav", "audio/x-wav", "audio/wave", "audio/mpeg", "audio/mp3", "audio/flac", "audio/aac"}
)


@dataclass
class VoiceCreateResult:
    voice_id: str
    request_id: str | None = None


@dataclass
class VoiceSynthesisResult:
    audio_bytes: bytes
    content_type: str = "audio/wav"
    request_id: str | None = None


class VoiceCloningService:
    """Adapter for Sarvam Instant Voice Cloning API (separate from Bulbul Pro)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def create_voice(
        self,
        audio_bytes: bytes,
        *,
        name: str,
        language: str = "hi-IN",
        filename: str = "voice_sample.wav",
        mime_type: str = "audio/wav",
        idempotency_key: str | None = None,
    ) -> VoiceCreateResult:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Voice cloning service is not configured.",
            )

        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/voices/create"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if mime_type.split(";", 1)[0].strip().lower() not in _REFERENCE_MIME_TYPES:
            converted = to_wav(audio_bytes, sample_rate=24000)
            if converted is None:
                raise UpstreamProviderError(
                    code="VOICE_SAMPLE_CONVERSION_FAILED",
                    message="Could not convert the voice sample to a supported audio format.",
                )
            audio_bytes, filename, mime_type = converted, "voice_sample.wav", "audio/wav"
        files = {"file": (filename, io.BytesIO(audio_bytes), mime_type)}
        data = {"name": name, "language": language}

        start = time.perf_counter()
        try:
            with httpx.Client(timeout=self.settings.sarvam_timeout_seconds) as client:
                resp = client.post(url, headers=headers, data=data, files=files)
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            if resp.status_code >= 400:
                logger.warning(
                    "Voice cloning create failed",
                    extra={"structured": {"status_code": resp.status_code, "latency_ms": latency_ms}},
                )
                raise UpstreamProviderError(
                    code="VOICE_CLONE_CREATE_FAILED",
                    message="Could not create voice profile with the speech provider.",
                )
            body = resp.json()
            voice_id = (
                (body.get("data") or {}).get("voice_id")
                or body.get("voice_id")
            )
            if not voice_id:
                raise UpstreamProviderError(
                    code="VOICE_CLONE_INVALID_RESPONSE",
                    message="Voice provider did not return a voice identifier.",
                )
            logger.info(
                "Voice clone created",
                extra={"structured": {"language": language, "latency_ms": latency_ms}},
            )
            return VoiceCreateResult(
                voice_id=str(voice_id),
                request_id=body.get("request_id") or resp.headers.get("x-request-id"),
            )
        except UpstreamProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Voice cloning unexpected failure",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="VOICE_CLONE_ERROR",
                message="Voice cloning failed unexpectedly.",
            ) from exc

    def synthesize(
        self,
        *,
        voice_id: str,
        text: str,
        language: str = "hi-IN",
        idempotency_key: str | None = None,
    ) -> VoiceSynthesisResult:
        """Speak the whole text, splitting it at sentence boundaries when it is long."""
        chunks = split_text_for_bulbul(text, max_chars=_MAX_CLONE_CHARS) or [text]
        parts = [
            self._synthesize_one(
                voice_id=voice_id,
                text=chunk,
                language=language,
                idempotency_key=f"{idempotency_key}-{idx}" if idempotency_key else None,
            )
            for idx, chunk in enumerate(chunks)
        ]
        return VoiceSynthesisResult(
            audio_bytes=concat_wav([p.audio_bytes for p in parts]),
            content_type="audio/wav",
            request_id=parts[0].request_id,
        )

    def _synthesize_one(
        self,
        *,
        voice_id: str,
        text: str,
        language: str = "hi-IN",
        idempotency_key: str | None = None,
    ) -> VoiceSynthesisResult:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Voice cloning service is not configured.",
            )

        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/voices/clone"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        payload = {
            "voice_id": voice_id,
            "text": text,
            "language_code": language,
        }

        start = time.perf_counter()
        try:
            with httpx.Client(timeout=self.settings.sarvam_timeout_seconds) as client:
                # The endpoint takes multipart/form-data; (None, value) sends a plain form field.
                resp = client.post(
                    url, headers=headers, files={k: (None, v) for k, v in payload.items()}
                )
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            if resp.status_code >= 400:
                logger.warning(
                    "Voice cloning synthesis failed",
                    extra={"structured": {"status_code": resp.status_code, "latency_ms": latency_ms}},
                )
                raise UpstreamProviderError(
                    code="VOICE_CLONE_SYNTH_FAILED",
                    message="Could not synthesize speech in the cloned voice.",
                )
            body = resp.json()
            audio_b64 = (
                body.get("audio_b64")
                or body.get("audio")
                or ((body.get("audios") or [None])[0])
            )
            if not audio_b64:
                raise UpstreamProviderError(
                    code="VOICE_CLONE_EMPTY_AUDIO",
                    message="Voice provider returned empty audio.",
                )
            return VoiceSynthesisResult(
                audio_bytes=base64.b64decode(audio_b64),
                content_type="audio/wav",
                request_id=body.get("request_id") or resp.headers.get("x-request-id"),
            )
        except UpstreamProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Voice cloning synthesis unexpected failure",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="VOICE_CLONE_ERROR",
                message="Voice synthesis failed unexpectedly.",
            ) from exc

    def find_voice_by_name(self, *, name: str, language: str | None = None) -> str | None:
        """Best-effort reconciliation lookup to detect if a crashed create_voice call succeeded."""
        if not self.settings.sarvam_configured:
            return None
        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/voices"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(url, headers=headers)
            if resp.status_code != 200:
                return None
            body = resp.json()
            items = body.get("data") or body.get("voices") or []
            if isinstance(items, dict):
                items = items.get("voices") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if str(item.get("name") or "").strip() != name.strip():
                    continue
                if language and item.get("language") and str(item.get("language")) != language:
                    continue
                vid = item.get("voice_id")
                if vid:
                    return str(vid)
            return None
        except Exception:
            return None

    def delete_voice(self, voice_id: str) -> str:
        """Attempt best-effort provider-side revocation/deletion; returns deletion status."""
        if not self.settings.sarvam_configured:
            return "provider_not_configured"
        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/voices/delete/{voice_id}"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.delete(url, headers=headers)
            if resp.status_code in (200, 202, 204):
                return "deleted"
            if resp.status_code == 404:
                return "not_found"
            return f"failed_http_{resp.status_code}"
        except Exception:
            return "provider_delete_error"
