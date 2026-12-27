from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_auth_context,
    get_db,
    get_workspace_context,
    get_workspace_service,
    require_workspace_owner,
)
from app.core.config import Settings
from app.core.request_meta import get_client_ip
from app.schemas.workspaces import (
    AcceptInviteRequest,
    AcceptInviteResponse,
    AuditLogOut,
    CreateCodeInviteRequest,
    CreateEmailInviteRequest,
    CreateWorkspaceRequest,
    InvitationCreatedOut,
    InvitationOut,
    LeaveWorkspaceResponse,
    SwitchWorkspaceRequest,
    TransferOwnershipRequest,
    UpdateWorkspaceRequest,
    WorkspaceMemberOut,
    WorkspaceOut,
)
from app.services.auth import AuthContext
from app.services.workspaces import WorkspaceContext, WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    return get_client_ip(request, settings), request.headers.get("user-agent")


@router.get("", response_model=list[WorkspaceOut], summary="Listar workspaces do usuário")
def list_workspaces(
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> list[WorkspaceOut]:
    items = ws_service.list_user_workspaces(db, user=context.user)
    return [WorkspaceOut(**item) for item in items]


@router.post(
    "",
    response_model=WorkspaceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Criar workspace empresarial compartilhado",
)
def create_workspace(
    body: CreateWorkspaceRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceOut:
    ip, ua = _meta(request)
    item = ws_service.create_business_workspace(
        db,
        user=context.user,
        name=body.name,
        settings_payload=body.settings,
        ip_address=ip,
        user_agent=ua,
    )
    return WorkspaceOut(**item)


@router.post("/switch", response_model=WorkspaceOut, summary="Alternar workspace ativo")
def switch_workspace(
    body: SwitchWorkspaceRequest,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceOut:
    item = ws_service.switch_active_workspace(
        db, user=context.user, workspace_id=body.workspace_id
    )
    return WorkspaceOut(**item)


@router.post(
    "/invitations/accept",
    response_model=AcceptInviteResponse,
    summary="Aceitar convite por e-mail (token) ou código",
)
def accept_invitation(
    body: AcceptInviteRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> AcceptInviteResponse:
    ip, ua = _meta(request)
    ws_data = ws_service.accept_invitation(
        db,
        user=context.user,
        token_or_code=body.token_or_code,
        ip_address=ip,
        user_agent=ua,
    )
    return AcceptInviteResponse(
        workspace=WorkspaceOut(**ws_data),
        message="Você entrou no workspace com sucesso.",
    )


@router.get("/current", response_model=WorkspaceOut, summary="Consultar workspace ativo")
def get_current_workspace(
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceOut:
    item = ws_service._serialize_workspace(
        db, ws_ctx.workspace, ws_ctx.membership, ws_ctx.user.active_workspace_id
    )
    return WorkspaceOut(**item)


@router.patch(
    "/current",
    response_model=WorkspaceOut,
    summary="Atualizar nome e configurações do workspace (apenas Owner)",
)
def update_current_workspace(
    body: UpdateWorkspaceRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceOut:
    ip, ua = _meta(request)
    item = ws_service.update_workspace(
        db,
        ws_ctx=ws_ctx,
        name=body.name,
        settings_payload=body.settings,
        ip_address=ip,
        user_agent=ua,
    )
    return WorkspaceOut(**item)


@router.get(
    "/current/members",
    response_model=list[WorkspaceMemberOut],
    summary="Listar membros do workspace ativo",
)
def list_members(
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> list[WorkspaceMemberOut]:
    items = ws_service.list_members(db, ws_ctx=ws_ctx)
    return [WorkspaceMemberOut(**item) for item in items]


@router.delete(
    "/current/members/{target_user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover membro do workspace (apenas Owner)",
)
def remove_member(
    target_user_id: UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> None:
    ip, ua = _meta(request)
    ws_service.remove_member(
        db,
        ws_ctx=ws_ctx,
        target_user_id=target_user_id,
        ip_address=ip,
        user_agent=ua,
    )


@router.post(
    "/current/leave",
    response_model=LeaveWorkspaceResponse,
    summary="Sair voluntariamente do workspace empresarial (apenas Member)",
)
def leave_current_workspace(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> LeaveWorkspaceResponse:
    ip, ua = _meta(request)
    result = ws_service.leave_workspace(
        db,
        ws_ctx=ws_ctx,
        ip_address=ip,
        user_agent=ua,
    )
    return LeaveWorkspaceResponse(
        workspace=WorkspaceOut(**result["workspace"]),
        message=result["message"],
    )


@router.post(
    "/current/transfer-ownership",
    response_model=WorkspaceOut,
    summary="Transferir propriedade do workspace para outro membro (apenas Owner)",
)
def transfer_ownership(
    body: TransferOwnershipRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceOut:
    ip, ua = _meta(request)
    item = ws_service.transfer_ownership(
        db,
        ws_ctx=ws_ctx,
        new_owner_user_id=body.new_owner_user_id,
        ip_address=ip,
        user_agent=ua,
    )
    return WorkspaceOut(**item)


@router.post(
    "/current/invitations/email",
    response_model=InvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
    summary="Convidar membro por e-mail (apenas Owner)",
)
def invite_by_email(
    body: CreateEmailInviteRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> InvitationCreatedOut:
    ip, ua = _meta(request)
    item = ws_service.create_email_invite(
        db,
        ws_ctx=ws_ctx,
        email=str(body.email),
        expires_hours=body.expires_hours,
        ip_address=ip,
        user_agent=ua,
    )
    return InvitationCreatedOut(**item)


@router.post(
    "/current/invitations/code",
    response_model=InvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
    summary="Gerar código de convite (apenas Owner)",
)
def invite_by_code(
    body: CreateCodeInviteRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> InvitationCreatedOut:
    ip, ua = _meta(request)
    item = ws_service.create_code_invite(
        db,
        ws_ctx=ws_ctx,
        max_uses=body.max_uses,
        expires_minutes=body.expires_minutes,
        ip_address=ip,
        user_agent=ua,
    )
    return InvitationCreatedOut(**item)


@router.get(
    "/current/invitations",
    response_model=list[InvitationOut],
    summary="Listar convites do workspace (apenas Owner)",
)
def list_invitations(
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> list[InvitationOut]:
    items = ws_service.list_invitations(db, ws_ctx=ws_ctx)
    return [InvitationOut(**item) for item in items]


@router.post(
    "/current/invitations/{invitation_id}/revoke",
    response_model=InvitationOut,
    summary="Revogar convite (apenas Owner)",
)
def revoke_invitation(
    invitation_id: UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> InvitationOut:
    ip, ua = _meta(request)
    item = ws_service.revoke_invitation(
        db,
        ws_ctx=ws_ctx,
        invitation_id=invitation_id,
        ip_address=ip,
        user_agent=ua,
    )
    return InvitationOut(**item)


@router.get(
    "/current/audit",
    response_model=list[AuditLogOut],
    summary="Consultar histórico financeiro de auditoria do workspace (apenas Dono)",
)
def list_workspace_audit(
    actor_user_id: UUID | None = Query(default=None),
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    financial_only: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(require_workspace_owner),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> list[AuditLogOut]:
    items = ws_service.list_audit_logs(
        db,
        ws_ctx=ws_ctx,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        financial_only=financial_only,
        limit=limit,
        offset=offset,
    )
    return [AuditLogOut(**item) for item in items]
