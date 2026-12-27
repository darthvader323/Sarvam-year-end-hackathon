"""Sarvam text embeddings, used to find memories by meaning in any language."""
from __future__ import annotations

import httpx

from core.config import Settings
from core.errors import ServiceUnavailableError, UpstreamProviderError
from services.audio import pooled_client


class EmbeddingService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if not self.settings.sarvam_configured:
            raise ServiceUnavailableError(code="SARVAM_NOT_CONFIGURED", message="Search service is not configured.")
        # The model expects questions and stored passages to be labelled differently.
        prefix = "task: search result | query: " if query else "title: none | text: "
        try:
            resp = pooled_client(30).post(
                f"{self.settings.sarvam_api_base_url.rstrip('/')}/v2/embeddings",
                headers={"api-subscription-key": self.settings.sarvam_api_key},
                json={"model": self.settings.sarvam_embedding_model, "input": [prefix + t for t in texts]},
            )
            resp.raise_for_status()
            return [item["embedding"] for item in sorted(resp.json()["data"], key=lambda d: d.get("index", 0))]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise UpstreamProviderError(code="EMBEDDING_FAILED", message="Search by meaning is unavailable.") from exc
