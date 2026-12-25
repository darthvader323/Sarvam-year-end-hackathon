from pydantic import BaseModel, Field


class VoiceCreateRequest(BaseModel):
    profile_id: str
    recording_id: str
    display_name: str = Field(min_length=1, max_length=120)
    language: str = Field(default="hi-IN", min_length=2, max_length=20)


class VoiceTestRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = Field(default="en-IN", min_length=2, max_length=20)


class VoiceApproveRequest(BaseModel):
    approved: bool = True
    review_note: str | None = Field(default=None, max_length=500)
