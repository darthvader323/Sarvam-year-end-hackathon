from pydantic import BaseModel, Field


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    response_language: str = Field(default="en-IN", min_length=2, max_length=20)


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    response_language: str = Field(default="en-IN", min_length=2, max_length=20)
    generate_audio: bool = False
    # Answer at once and let the caller stream the speech afterwards.
    stream_audio: bool = False
    voice_mode: str | None = Field(default=None, pattern="^(cloned|preset)$")
    voice_profile_id: str | None = None
    speaker: str | None = None


class CompanionLine(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class CompanionRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[CompanionLine] = Field(default_factory=list, max_length=12)
    response_language: str = Field(default="en-IN", min_length=2, max_length=20)
    generate_audio: bool = True
    voice_profile_id: str | None = None


class EvidenceSourceSchema(BaseModel):
    memory_id: str
    recording_id: str | None = None
    excerpt: str
    start_seconds: float | None = None
    end_seconds: float | None = None
    relevance_score: float | None = None


class GroundedLLMOutput(BaseModel):
    answer: str
    language: str = "en-IN"
    evidence_ids: list[str] = Field(default_factory=list)
    answer_status: str = "answered"
    confidence: str = "medium"
    unknown_information: list[str] = Field(default_factory=list)
