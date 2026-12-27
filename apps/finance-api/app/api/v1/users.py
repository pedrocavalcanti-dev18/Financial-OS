from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_auth_service, get_db, require_roles
from app.core.config import Settings
from app.core.request_meta import get_client_ip
from app.schemas.auth import (
    AccessHistoryResponse,
    BlockUserRequest,
    CreateUserRequest,
    RevokeSessionsResponse,
    RoleUpdateRequest,
    UserAdminOut,
    UserOut,
)
from app.services.auth import AuthContext, AuthService

router = APIRouter(prefix="/users", tags=["users"])
_admin_only = require_roles("admin")


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    ip_address = get_client_ip(request, settings)
    user_agent = request.headers.get("user-agent")
    return ip_address, user_agent


@router.get("", response_model=list[UserAdminOut], summary="Listar usuários (admin)")
def list_users(
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> list[UserAdminOut]:
    return auth_service.list_users(db, actor=context)


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Criar usuário (admin)",
)
def create_user(
    body: CreateUserRequest,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    return auth_service.create_user(
        db,
        actor=context,
        email=str(body.email),
        password=body.password,
        name=body.name,
        role=body.role,
    )


@router.get(
    "/{user_id}",
    response_model=UserAdminOut,
    summary="Consultar status/detalhe de usuário (admin)",
)
def get_user(
    user_id: UUID,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserAdminOut:
    return auth_service.get_user_detail(db, actor=context, user_id=user_id)


@router.patch(
    "/{user_id}/role",
    response_model=UserAdminOut,
    summary="Alterar permissões de usuário (admin)",
)
def update_user_role(
    user_id: UUID,
    body: RoleUpdateRequest,
    request: Request,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserAdminOut:
    ip_address, user_agent = _request_meta(request)
    return auth_service.set_user_role(
        db,
        actor=context,
        user_id=user_id,
        role=body.role,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/{user_id}/block",
    response_model=UserAdminOut,
    summary="Bloquear conta e revogar sessões (admin)",
)
def block_user(
    user_id: UUID,
    request: Request,
    body: BlockUserRequest | None = None,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserAdminOut:
    ip_address, user_agent = _request_meta(request)
    return auth_service.block_user(
        db,
        actor=context,
        user_id=user_id,
        reason=body.reason if body else None,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/{user_id}/unblock",
    response_model=UserAdminOut,
    summary="Desbloquear conta (admin)",
)
def unblock_user(
    user_id: UUID,
    request: Request,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserAdminOut:
    ip_address, user_agent = _request_meta(request)
    return auth_service.unblock_user(
        db,
        actor=context,
        user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/{user_id}/revoke-sessions",
    response_model=RevokeSessionsResponse,
    summary="Revogar todas as sessões de usuário (admin)",
)
def revoke_user_sessions(
    user_id: UUID,
    request: Request,
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> RevokeSessionsResponse:
    ip_address, user_agent = _request_meta(request)
    count = auth_service.revoke_user_sessions(
        db,
        actor=context,
        user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return RevokeSessionsResponse(
        message="Sessões revogadas", revoked_count=count
    )


@router.get(
    "/{user_id}/history",
    response_model=AccessHistoryResponse,
    summary="Histórico de acesso/auditoria de usuário (admin)",
)
def access_history(
    user_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    context: AuthContext = Depends(_admin_only),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> AccessHistoryResponse:
    return auth_service.access_history(
        db, actor=context, user_id=user_id, limit=limit
    )
