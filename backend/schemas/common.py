from datetime import date as DateType
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class PaginationMeta(BaseModel):
    page: int
    limit: int
    total: int
    has_next: bool


class ResponseMeta(BaseModel):
    request_id: str
    pagination: PaginationMeta | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any = None
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class ProviderMetadata(BaseModel):
    provider: str = "sarvam"
    model: str
    prompt_version: str | None = None
    language: str | None = None
    request_id: str | None = None
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime | None = None


def _normalize_certainty(value: Any, allowed: set[str], fallback: str = "unknown") -> str:
    if not isinstance(value, str):
        return fallback
    norm = value.strip().lower()
    if norm in allowed:
        return norm
    synonyms = {
        "confirmed": "confirmed",
        "exact": "explicit" if "explicit" in allowed else "confirmed",
        "certain": "explicit" if "explicit" in allowed else "confirmed",
        "stated": "explicit" if "explicit" in allowed else "confirmed",
        "approx": "approximate",
        "estimated": "approximate",
        "roughly": "approximate",
        "unclear": "unknown",
        "uncertain": "unknown",
    }
    mapped = synonyms.get(norm)
    if mapped and mapped in allowed:
        return mapped
    return fallback


class TimePeriodSchema(BaseModel):
    label: str | None = None
    start_year: int | None = None
    end_year: int | None = None
    certainty: Literal["confirmed", "approximate", "unknown"] = "unknown"

    @field_validator("certainty", mode="before")
    @classmethod
    def _coerce_certainty(cls, value: Any) -> str:
        return _normalize_certainty(value, {"confirmed", "approximate", "unknown"})


class ExtractedPersonSchema(BaseModel):
    name: str
    relationship: str | None = None
    certainty: Literal["explicit", "approximate", "unknown"] = "explicit"

    @field_validator("certainty", mode="before")
    @classmethod
    def _coerce_certainty(cls, value: Any) -> str:
        return _normalize_certainty(value, {"explicit", "approximate", "unknown"})


class ExtractedPlaceSchema(BaseModel):
    name: str
    certainty: Literal["explicit", "approximate", "unknown"] = "explicit"

    @field_validator("certainty", mode="before")
    @classmethod
    def _coerce_certainty(cls, value: Any) -> str:
        return _normalize_certainty(value, {"explicit", "approximate", "unknown"})


class ExtractedEventSchema(BaseModel):
    description: str
    date: DateType | None = None
    date_certainty: Literal["confirmed", "approximate", "unknown"] = "unknown"

    @field_validator("date", mode="before")
    @classmethod
    def _full_dates_only(cls, value: Any) -> Any:
        """A bare year or vague phrase is not a date; never invent the day or month."""
        if isinstance(value, str):
            try:
                return DateType.fromisoformat(value.strip())
            except ValueError:
                return None
        return value if isinstance(value, DateType) else None

    @field_validator("date_certainty", mode="before")
    @classmethod
    def _coerce_certainty(cls, value: Any) -> str:
        return _normalize_certainty(value, {"confirmed", "approximate", "unknown"})


class SourceEvidenceSchema(BaseModel):
    transcript_id: str | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    excerpt: str
