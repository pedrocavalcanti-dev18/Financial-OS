from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, AuthenticationError, ForbiddenError
from app.db.session import get_db
from app.services.auth import AuthContext, AuthService
from app.services.workspaces import WorkspaceContext, WorkspaceService

_bearer_scheme = HTTPBearer(auto_error=False)
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


def get_workspace_service(request: Request) -> WorkspaceService:
    return request.app.state.workspace_service


def get_auth_context(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthContext:
    bearer_token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        bearer_token = credentials.credentials or None
    cookie_token = request.cookies.get("finance_access_token")
    if bearer_token:
        token = bearer_token
        method = "bearer"
    elif cookie_token:
        token = cookie_token
        method = "cookie"
    else:
        raise AuthenticationError()
    try:
        context = auth_service.authenticate(db, token=token)
    except Exception as exc:
        if hasattr(exc, "status_code"):
            raise
        raise AuthenticationError("Token inválido") from exc
    context.auth_method = method
    if method == "cookie" and request.method.upper() not in _SAFE_METHODS:
        csrf_token = request.headers.get("x-csrf-token")
        if not auth_service.verify_csrf(context.session, csrf_token):
            raise AppError(
                403,
                "CSRF_INVALID",
                "Token CSRF inválido ou ausente",
            )
    return context


def require_roles(*roles: str) -> Callable[..., AuthContext]:
    async def dependency(
        context: AuthContext = Depends(get_auth_context),
    ) -> AuthContext:
        if context.user.role not in roles:
            raise ForbiddenError(
                f"Papel necessário: {', '.join(roles)}"
            )
        return context

    return dependency


def get_workspace_context(
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceContext:
    raw_ws = (request.headers.get("x-workspace-id") or "").strip()
    requested_ws_id: UUID | None = None
    if raw_ws:
        try:
            requested_ws_id = UUID(raw_ws)
        except ValueError as exc:
            raise AppError(
                400, "INVALID_WORKSPACE_ID", "Identificador de workspace inválido"
            ) from exc
    return ws_service.resolve_workspace_context(
        db,
        user=context.user,
        session=context.session,
        auth_method=context.auth_method,
        requested_workspace_id=requested_ws_id,
    )


def require_workspace_owner(
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
) -> WorkspaceContext:
    if ws_ctx.role != "owner":
        raise ForbiddenError(
            "Apenas o Dono do workspace pode executar esta operação"
        )
    return ws_ctx


def get_financial_workspace_context(
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    ws_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceContext:
    """Dependência de acesso financeiro: valida associação ao workspace e horário de acesso."""
    ws_service.enforce_financial_access_schedule(ws_ctx)
    return ws_ctx
