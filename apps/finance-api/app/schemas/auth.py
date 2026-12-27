from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field

UserRole = Literal["admin", "operator", "viewer"]
AccountStatus = Literal["pending_verification", "active", "blocked", "inactive"]
ThemePreference = Literal["light", "dark"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    name: str
    role: UserRole
    is_active: bool
    account_status: AccountStatus = "active"
    email_verified_at: datetime | None = None
    is_blocked: bool = False
    last_login_at: datetime | None = None
    created_at: datetime
    theme_preference: ThemePreference = "light"
    has_avatar: bool = False


class UpdateMyProfileRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    theme_preference: ThemePreference | None = None


class UserAdminOut(UserOut):
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    active_sessions: int = 0


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=512)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    csrf_token: str = ""
    user: UserOut


class LogoutResponse(BaseModel):
    ok: bool = True
    message: str = "Sessão revogada"


class RegisterRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(
        min_length=1,
        max_length=160,
        validation_alias=AliasChoices("name", "full_name"),
    )
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    password_confirmation: str = Field(
        min_length=8,
        max_length=200,
        validation_alias=AliasChoices("password_confirmation", "confirm_password"),
    )
    accept_terms: bool
    accept_privacy: bool


class RegistrationResponse(BaseModel):
    message: str
    email: EmailStr
    verification_required: bool = True
    email_delivery: str


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class VerifyEmailResponse(BaseModel):
    message: str
    user: UserOut


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class GenericEmailResponse(BaseModel):
    message: str
    email_delivery: str


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    token: str = Field(min_length=20, max_length=512)
    password: str = Field(min_length=8, max_length=200)
    password_confirmation: str = Field(
        min_length=8,
        max_length=200,
        validation_alias=AliasChoices("password_confirmation", "confirm_password"),
    )


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)
    new_password_confirmation: str = Field(
        min_length=8,
        max_length=200,
        validation_alias=AliasChoices(
            "new_password_confirmation", "confirm_password"
        ),
    )


class MessageResponse(BaseModel):
    ok: bool = True
    message: str


class CreateUserRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(min_length=1, max_length=160)
    role: UserRole = "viewer"


class RoleUpdateRequest(BaseModel):
    role: UserRole


class BlockUserRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class RevokeSessionsResponse(BaseModel):
    ok: bool = True
    message: str
    revoked_count: int


class AccessHistoryEntry(BaseModel):
    id: int
    action: str
    created_at: datetime
    ip_address: str | None = None
    user_agent: str | None = None
    metadata: dict[str, Any] | None = None


class AccessHistoryResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    events: list[AccessHistoryEntry]
