from pydantic import BaseModel, Field

from models.enums import SpeakerType


class NarrationCreateRequest(BaseModel):
    profile_id: str
    memory_id: str | None = None
    text: str = Field(min_length=1, max_length=5000)
    language: str = Field(default="en-IN", min_length=2, max_length=20)
    speaker: str | None = Field(default=None, max_length=120)
    speaker_type: SpeakerType = SpeakerType.PRESET
    voice_profile_id: str | None = None
    style: str | None = Field(default="warm", max_length=64)
