from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class FinancialAccessStatusOut(BaseModel):
    allowed: bool = True
    enforced: bool = False
    reason: str | None = None
    next_allowed_at: datetime | None = None
    next_allowed_label: str | None = None


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    type: Literal["personal", "business"]
    owner_user_id: UUID
    role: Literal["owner", "member"]
    member_count: int = 1
    is_active_workspace: bool = False
    settings: dict[str, Any] = Field(default_factory=dict)
    financial_access: FinancialAccessStatusOut = Field(
        default_factory=FinancialAccessStatusOut
    )
    created_at: datetime


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    settings: dict[str, Any] = Field(default_factory=dict)


class UpdateWorkspaceRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    settings: dict[str, Any] | None = None


class SwitchWorkspaceRequest(BaseModel):
    workspace_id: UUID


class WorkspaceMemberOut(BaseModel):
    id: UUID
    workspace_id: UUID
    user_id: UUID
    name: str
    email: str
    role: Literal["owner", "member"]
    joined_at: datetime


class TransferOwnershipRequest(BaseModel):
    new_owner_user_id: UUID


class CreateEmailInviteRequest(BaseModel):
    email: EmailStr
    expires_hours: int = Field(default=72, ge=1, le=720)


class CreateCodeInviteRequest(BaseModel):
    max_uses: int = Field(default=10, ge=1, le=500)
    expires_minutes: int = Field(default=15, ge=1, le=15)


class InvitationOut(BaseModel):
    id: UUID
    workspace_id: UUID
    invite_type: Literal["email", "code"]
    invited_email: str | None = None
    code_hint: str | None = None
    status: Literal["pending", "accepted", "expired", "revoked", "exhausted"]
    max_uses: int
    use_count: int
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime
    created_by_name: str | None = None


class InvitationCreatedOut(InvitationOut):
    invite_code: str | None = None
    invite_link: str | None = None
    email_sent: bool = False


class AcceptInviteRequest(BaseModel):
    token_or_code: str = Field(..., min_length=6, max_length=256)


class AcceptInviteResponse(BaseModel):
    workspace: WorkspaceOut
    message: str


class LeaveWorkspaceResponse(BaseModel):
    workspace: WorkspaceOut
    message: str


class AuditLogOut(BaseModel):
    id: int
    workspace_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_name: str | None = None
    actor_email: str | None = None
    action: str
    entity_type: str | None = None
    entity_id: str | None = None
    entity_reference: str | None = None
    result: str
    metadata: dict[str, Any] | None = None
    ip_address: str | None = None
    created_at: datetime
