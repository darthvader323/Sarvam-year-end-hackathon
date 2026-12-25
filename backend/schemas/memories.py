from typing import Literal

from pydantic import BaseModel, Field

from models.enums import VerificationStatus
from schemas.common import (
    ExtractedEventSchema,
    ExtractedPersonSchema,
    ExtractedPlaceSchema,
    SourceEvidenceSchema,
    TimePeriodSchema,
)


class ExtractMemoriesRequest(BaseModel):
    transcript_id: str | None = None
    extraction_version: str = Field(default="v1", max_length=32)


class ExtractedMemoryItem(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    summary: str = Field(min_length=1, max_length=2000)
    category: str | None = None
    language: str = "hi-IN"
    time_period: TimePeriodSchema = Field(default_factory=TimePeriodSchema)
    people: list[ExtractedPersonSchema] = Field(default_factory=list)
    places: list[ExtractedPlaceSchema] = Field(default_factory=list)
    events: list[ExtractedEventSchema] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    cultural_references: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    source_evidence: list[SourceEvidenceSchema] = Field(default_factory=list)
    fact_status: Literal["explicit", "approximate", "inferred", "uncertain"] = "explicit"


class ExtractedMemoriesPayload(BaseModel):
    memories: list[ExtractedMemoryItem] = Field(default_factory=list)


class MemoryUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    summary: str | None = Field(default=None, min_length=1, max_length=2000)
    category: str | None = Field(default=None, max_length=64)
    time_period: TimePeriodSchema | None = None
    cultural_references: list[str] | None = None
    uncertainties: list[str] | None = None


class MemoryVerifyRequest(BaseModel):
    reviewed: bool
    review_note: str | None = Field(default=None, max_length=1000)
    verification_status: VerificationStatus | None = None
