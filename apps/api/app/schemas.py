import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

Locale = Literal["fa", "en"]


def _clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("required")
    return v


class RegisterIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    locale: Locale = "en"
    ref: str | None = Field(None, max_length=16)  # a member's referral code (Phase 8)

    _name = field_validator("display_name")(_clean_name)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class EmailIn(BaseModel):
    email: EmailStr
    locale: Locale | None = None


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ResetIn(TokenIn):
    password: str = Field(min_length=1, max_length=256)


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    locale: Locale | None = None

    @field_validator("display_name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class EmailChangeIn(BaseModel):
    new_email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RoleRef(BaseModel):
    id: uuid.UUID
    key: str
    name_en: str
    name_fa: str
    is_system: bool


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    locale: Locale
    status: str
    is_verified: bool
    created_at: datetime
    roles: list[RoleRef] = []
    permissions: list[str] = []
    # An administrator signed in on this session but hasn't entered the emailed code yet.
    mfa_pending: bool = False
    # The place the person chose (None when unset, or when it is no longer public).
    home_place: dict | None = None


class SessionOut(BaseModel):
    id: uuid.UUID
    ip: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    current: bool


class RoleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    name_en: str = Field(min_length=1, max_length=80)
    name_fa: str = Field(min_length=1, max_length=80)
    description_en: str = Field(default="", max_length=300)
    description_fa: str = Field(default="", max_length=300)
    permissions: list[str] = []


class RolePatch(BaseModel):
    name_en: str | None = Field(default=None, min_length=1, max_length=80)
    name_fa: str | None = Field(default=None, min_length=1, max_length=80)
    description_en: str | None = Field(default=None, max_length=300)
    description_fa: str | None = Field(default=None, max_length=300)
    permissions: list[str] | None = None


class UserRolesIn(BaseModel):
    role_ids: list[uuid.UUID] = Field(max_length=50)


class SuspendIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
