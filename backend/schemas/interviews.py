from pydantic import BaseModel, Field


class InterviewStartRequest(BaseModel):
    profile_id: str
    category: str = Field(min_length=1, max_length=64)
    language: str = Field(default="hi-IN", min_length=2, max_length=20)
    question: str | None = Field(default=None, max_length=500)


class InterviewNextQuestionRequest(BaseModel):
    latest_response: str = Field(min_length=1, max_length=5000)
    language: str = Field(default="en-IN", min_length=2, max_length=20)
    recording_id: str | None = None
