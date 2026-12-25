from pydantic import BaseModel, Field

from models.enums import ConsentType


class ConsentRecordRequest(BaseModel):
    consent_type: ConsentType
    granted: bool
    consent_version: str = Field(default="1.0", min_length=1, max_length=32)
    consent_method: str = Field(default="explicit_ui_confirmation", min_length=1, max_length=64)


class ConsentStateItem(BaseModel):
    consent_type: str
    granted: bool
    version: str
    granted_at: str | None = None
    revoked_at: str | None = None


class ConsentListResponse(BaseModel):
    profile_id: str
    consents: list[ConsentStateItem]
