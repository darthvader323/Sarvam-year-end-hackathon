from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger

logger = get_logger(__name__)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Safely extract a JSON object from an LLM response."""
    text = raw_text.strip()
    if not text:
        raise ValueError("Empty LLM response.")
    fenced = _JSON_FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Response did not contain a valid JSON object.")


@dataclass
class LLMCompletionResult:
    content: str
    model: str
    request_id: str | None = None


class SarvamLLMService:
    """Adapter for Sarvam 105B chat completions API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1500,
    ) -> LLMCompletionResult:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(
                code="SARVAM_NOT_CONFIGURED",
                message="Reasoning AI service is not configured.",
            )

        base_url = self.settings.sarvam_api_base_url.rstrip("/")
        url = f"{base_url}/v1/chat/completions"
        headers = {
            "api-subscription-key": self.settings.sarvam_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.sarvam_llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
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
                        code="LLM_UPSTREAM_ERROR",
                        message="AI reasoning service is temporarily unavailable.",
                    )
                    if attempt < self.settings.sarvam_max_retries:
                        time.sleep(0.5 * (attempt + 1))
                        continue
                    raise last_exc
                if resp.status_code >= 400:
                    logger.warning(
                        "Sarvam LLM returned client error",
                        extra={
                            "structured": {
                                "status_code": resp.status_code,
                                "latency_ms": latency_ms,
                            }
                        },
                    )
                    raise UpstreamProviderError(
                        code="LLM_REQUEST_REJECTED",
                        message="AI reasoning request could not be processed.",
                    )

                body = resp.json()
                choices = body.get("choices") or []
                content = ""
                if choices and isinstance(choices[0], dict):
                    msg = choices[0].get("message") or {}
                    content = str(msg.get("content") or "").strip()

                logger.info(
                    "Sarvam LLM completion succeeded",
                    extra={
                        "structured": {
                            "model": self.settings.sarvam_llm_model,
                            "latency_ms": latency_ms,
                            "provider_request_id": body.get("id"),
                        }
                    },
                )
                return LLMCompletionResult(
                    content=content,
                    model=self.settings.sarvam_llm_model,
                    request_id=body.get("id") or resp.headers.get("x-request-id"),
                )
            except UpstreamProviderError:
                raise
            except httpx.TimeoutException as exc:
                last_exc = UpstreamProviderError(
                    code="LLM_TIMEOUT",
                    message="AI reasoning service timed out. Please retry.",
                )
                if attempt < self.settings.sarvam_max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise last_exc from exc
            except Exception as exc:
                logger.error(
                    "Sarvam LLM unexpected failure",
                    extra={"structured": {"exception_type": type(exc).__name__}},
                )
                raise UpstreamProviderError(
                    code="LLM_ERROR",
                    message="AI reasoning service failed unexpectedly.",
                ) from exc

        raise last_exc or UpstreamProviderError(
            code="LLM_ERROR",
            message="AI reasoning service failed.",
        )

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 2000,
    ) -> tuple[dict[str, Any], LLMCompletionResult]:
        res = self.complete(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        try:
            return parse_json_object(res.content), res
        except ValueError as exc:
            raise UpstreamProviderError(
                code="LLM_INVALID_JSON",
                message="AI service returned malformed structured output.",
            ) from exc
