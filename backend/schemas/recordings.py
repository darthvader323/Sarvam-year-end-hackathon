from pydantic import BaseModel, Field

from models.enums import RecordingType


class RecordingCreateRequest(BaseModel):
    profile_id: str
    title: str | None = Field(default=None, max_length=200)
    recording_type: RecordingType = RecordingType.INTERVIEW
    language_hint: str | None = Field(default="hi-IN", max_length=20)
    mime_type: str = Field(default="audio/webm", max_length=64)
    duration_seconds: float | None = Field(default=None, ge=0)
    category: str | None = Field(default=None, max_length=64)
    interview_id: str | None = None


class UploadUrlRequest(BaseModel):
    mime_type: str = Field(max_length=64)
    file_size_bytes: int = Field(gt=0)


class CompleteUploadRequest(BaseModel):
    storage_path: str = Field(min_length=1, max_length=500)
    file_size_bytes: int = Field(gt=0)
    duration_seconds: float | None = Field(default=None, ge=0)
