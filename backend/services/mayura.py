from __future__ import annotations

import re
import time
from dataclasses import dataclass

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger

logger = get_logger(__name__)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_BENGALI_RE = re.compile(r"[\u0980-\u09FF]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_KANNADA_RE = re.compile(r"[\u0C80-\u0CFF]")
_MALAYALAM_RE = re.compile(r"[\u0D00-\u0D7F]")
_GUJARATI_RE = re.compile(r"[\u0A80-\u0AFF]")
_GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")


def detect_language_simple(text: str, default: str = "en-IN") -> str:
    """Fast local script-based language identifier for routing cross-language queries."""
    if not text:
        return default
    if _DEVANAGARI_RE.search(text):
        return "hi-IN"
    if _BENGALI_RE.search(text):
        return "bn-IN"
    if _TAMIL_RE.search(text):
        return "ta-IN"
    if _TELUGU_RE.search(text):
        return "te-IN"
    if _KANNADA_RE.search(text):
        return "kn-IN"
    if _MALAYALAM_RE.search(text):
        return "ml-IN"
    if _GUJARATI_RE.search(text):
        return "gu-IN"
    if _GURMUKHI_RE.search(text):
        return "pa-IN"
    return "en-IN"


@dataclass
class TranslationResult:
    translated_text: str
    source_language_code: str
    target_language_code: str
    model: str
    request_id: str | None = None


class MayuraService:
    """Adapter for Sarvam Mayura cross-language translation."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def translate(
        self,
        text: str,
        *,
        source_language_code: str = "auto",
        target_language_code: str = "hi-IN",
    ) -> TranslationResult:
        if not text.strip():
            return TranslationResult(
                translated_text="",
                source_language_code=source_language_code,
                target_language_code=target_language_code,
                model=self.settings.sarvam_mayura_model,
            )

        if source_language_code != "auto" and source_language_code == target_language_code:
            return TranslationResult(
                translated_text=text,
                source_language_code=source_language_code,
                target_language_code=target_language_code,
                model=self.settings.sarvam_mayura_model,
            )

        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Translation service is not configured.",
            )

        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/translate"
        headers = {
            "api-subscription-key": self.settings.sarvam_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "input": text,
            "source_language_code": source_language_code,
            "target_language_code": target_language_code,
            "model": self.settings.sarvam_mayura_model,
            "enable_preprocessing": True,
        }

        last_exc: Exception | None = None
        for attempt in range(self.settings.sarvam_max_retries + 1):
            start = time.perf_counter()
            try:
                with httpx.Client(timeout=self.settings.sarvam_timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=payload)
                latency_ms = round((time.perf_counter() - start) * 1000, 2)
                if resp.status_code >= 500 or resp.status_code == 429:
                    last_exc = UpstreamProviderError(
                        code="MAYURA_UPSTREAM_ERROR",
                        message="Translation service is temporarily unavailable.",
                    )
                    if attempt < self.settings.sarvam_max_retries:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    raise last_exc
                if resp.status_code >= 400:
                    raise UpstreamProviderError(
                        code="MAYURA_REQUEST_REJECTED",
                        message="Translation request could not be processed.",
                    )
                body = resp.json()
                translated = str(body.get("translated_text") or text).strip()
                src_lang = str(body.get("source_language_code") or source_language_code)
                logger.info(
                    "Mayura translation completed",
                    extra={
                        "structured": {
                            "source_lang": src_lang,
                            "target_lang": target_language_code,
                            "latency_ms": latency_ms,
                        }
                    },
                )
                return TranslationResult(
                    translated_text=translated,
                    source_language_code=src_lang,
                    target_language_code=target_language_code,
                    model=self.settings.sarvam_mayura_model,
                    request_id=body.get("request_id") or resp.headers.get("x-request-id"),
                )
            except UpstreamProviderError:
                raise
            except httpx.TimeoutException as exc:
                last_exc = UpstreamProviderError(
                    code="MAYURA_TIMEOUT",
                    message="Translation service timed out.",
                )
                if attempt < self.settings.sarvam_max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise last_exc from exc
            except Exception as exc:
                logger.error(
                    "Mayura unexpected failure",
                    extra={"structured": {"exception_type": type(exc).__name__}},
                )
                raise UpstreamProviderError(
                    code="MAYURA_ERROR",
                    message="Translation failed unexpectedly.",
                ) from exc

        raise last_exc or UpstreamProviderError(
            code="MAYURA_ERROR",
            message="Translation failed.",
        )
