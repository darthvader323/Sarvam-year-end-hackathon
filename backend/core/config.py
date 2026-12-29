from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "THE LAST HUMAN API"
    app_version: str = "1.0.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    api_v1_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:3000"
    cors_extra_origins: str = ""

    # Invitation emails (optional). Leave the host empty to send none.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    log_level: str = "INFO"

    # Persistence backend
    storage_backend: Literal["supabase", "memory"] = "supabase"

    # Supabase Auth, PostgreSQL & Private Storage
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    jwt_issuer: str = ""
    jwt_audience: str = "authenticated"
    supabase_storage_bucket_recordings: str = "original-recordings"
    supabase_storage_bucket_audio: str = "generated-audio"

    # Sarvam AI
    sarvam_api_key: str = ""
    sarvam_api_base_url: str = "https://api.sarvam.ai"
    sarvam_saaras_model: str = "saaras:v4"
    sarvam_llm_model: str = "sarvam-105b-conversations"
    sarvam_embedding_model: str = "embeddinggemma-2"
    sarvam_mayura_model: str = "mayura:v1"
    sarvam_bulbul_model: str = "bulbul:v4-pro"
    sarvam_bulbul_default_speaker: str = "shubh_hi_stories_mixed"
    sarvam_bulbul_max_chars: int = 500
    sarvam_timeout_seconds: float = 90.0
    sarvam_max_retries: int = 2

    # Uploads & Playback
    signed_url_expires_seconds: int = 300
    max_upload_size_bytes: int = 50 * 1024 * 1024  # 50 MB
    allowed_audio_mime_types: tuple[str, ...] = (
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/ogg",
        "audio/flac",
        "audio/aac",
    )

    # Retrieval & Grounding
    retrieval_min_score: float = Field(default=0.15, ge=0.0, le=1.0)
    retrieval_top_k: int = Field(default=8, ge=1, le=50)

    # Background Jobs
    job_max_retries: int = Field(default=3, ge=0, le=10)
    job_worker_concurrency: int = Field(default=4, ge=1, le=32)
    job_retry_base_delay_seconds: float = Field(default=0.5, ge=0.0, le=30.0)
    job_retry_max_delay_seconds: float = Field(default=30.0, ge=0.0, le=300.0)
    job_lease_seconds: int = Field(default=300, ge=10, le=3600)
    job_run_inline_in_memory_mode: bool = True

    # Rate Limiting
    rate_limit_requests_per_minute: int = Field(default=300, ge=1)
    expensive_rate_limit_per_minute: int = Field(default=40, ge=1)
    # Number of trusted reverse proxies appending to X-Forwarded-For (0 = ignore header).
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    @property
    def effective_jwt_issuer(self) -> str:
        if self.jwt_issuer:
            return self.jwt_issuer.rstrip("/")
        if self.supabase_url:
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return ""

    @property
    def cors_origins(self) -> list[str]:
        origins = [self.frontend_url.rstrip("/")]
        if self.cors_extra_origins:
            for item in self.cors_extra_origins.split(","):
                cleaned = item.strip().rstrip("/")
                if cleaned and cleaned not in origins:
                    origins.append(cleaned)
        return origins

    @property
    def effective_storage_backend(self) -> Literal["supabase", "memory"]:
        if self.storage_backend == "supabase" and (
            not self.supabase_url or not self.supabase_service_role_key
        ):
            if self.app_env in ("development", "test"):
                return "memory"
        return self.storage_backend

    @property
    def sarvam_configured(self) -> bool:
        return bool(self.sarvam_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
