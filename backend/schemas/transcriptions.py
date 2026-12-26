from pydantic import BaseModel, Field

from models.enums import TranscriptionMode


class TranscribeRequest(BaseModel):
    mode: TranscriptionMode = TranscriptionMode.TRANSCRIBE
    language_code: str = Field(default="unknown", max_length=20)
    clean_transcript: bool = True
    keyterms: list[str] = Field(default_factory=list, max_length=50)


class TranscriptCorrectionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)


class TranscriptSegment(BaseModel):
    segment_id: str
    start_seconds: float | None = None
    end_seconds: float | None = None
    text: str
    speaker_id: str | None = None
