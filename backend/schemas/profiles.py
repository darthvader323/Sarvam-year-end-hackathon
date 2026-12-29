from datetime import date as DateType

from pydantic import BaseModel, Field, field_validator


class ProfileCreateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    full_name: str | None = Field(default=None, max_length=200)
    preferred_language: str = Field(default="hi-IN", min_length=2, max_length=20)
    date_of_birth: DateType | None = None
    description: str | None = Field(default=None, max_length=1000)


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    full_name: str | None = Field(default=None, max_length=200)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=20)
    date_of_birth: DateType | None = None
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("display_name", "preferred_language")
    @classmethod
    def not_blank(cls, value: str | None) -> str:
        # Leaving a field out keeps it; sending it empty would erase something required.
        if value is None or not value.strip():
            raise ValueError("This cannot be empty.")
        return value.strip()
