from pydantic import BaseModel, Field

from models.enums import ConsentType


class ConsentRecordRequest(BaseModel):
    consent_type: ConsentType
    granted: bool
    consent_version: str = Field(default="1.0", min_length=1, max_length=32)
    consent_method: str = Field(default="explicit_ui_confirmation", min_length=1, max_length=64)
