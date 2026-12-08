"""Public request and response contracts for authentication endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.permissions import UserRole


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: SecretStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if email.count("@") != 1 or any(char.isspace() for char in email):
            raise ValueError("A valid email address is required.")
        local, domain = email.split("@")
        if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise ValueError("A valid email address is required.")
        return email


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class CurrentUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    role: UserRole
    is_active: bool


class UserCreateRequest(BaseModel):
    email: str = Field(max_length=320)
    password: SecretStr
    display_name: str = Field(min_length=1, max_length=120)
    role: UserRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return LoginRequest.normalize_email(value)

    @field_validator("password")
    @classmethod
    def check_bcrypt_length(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value() or len(value.get_secret_value().encode("utf-8")) > 72:
            raise ValueError("Password must be between 1 and 72 UTF-8 bytes.")
        return value

    @field_validator("display_name")
    @classmethod
    def trim_display_name(cls, value: str) -> str:
        display_name = value.strip()
        if not display_name:
            raise ValueError("Display name is required.")
        return display_name


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
    is_active: bool | None = None

    @field_validator("display_name")
    @classmethod
    def trim_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        display_name = value.strip()
        if not display_name:
            raise ValueError("Display name is required.")
        return display_name


class UserListResponse(BaseModel):
    items: list[CurrentUserResponse]
    limit: int
    offset: int
    next_offset: int | None
