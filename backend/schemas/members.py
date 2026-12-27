import re

from pydantic import BaseModel, field_validator

from models.enums import FamilyRole

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class MemberInviteRequest(BaseModel):
    email: str
    role: FamilyRole = FamilyRole.VIEWER

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip().lower()
        if len(value) > 254 or not _EMAIL.match(value):
            raise ValueError("Enter a valid email address.")
        return value


class MemberRoleRequest(BaseModel):
    role: FamilyRole
