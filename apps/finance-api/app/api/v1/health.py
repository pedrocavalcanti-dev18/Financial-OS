from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import require_roles
from app.core.logging import get_logger
from app.core.security import utcnow
from app.schemas.common import HealthResponse
from app.services.auth import AuthContext

router = APIRouter(tags=["health"])
logger = get_logger(__name__)
_admin_only = require_roles("admin")


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
    summary="Saúde da API e do PostgreSQL",
)
def health(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    database_status = "down"
    schema_ready = False
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            schema_exists = connection.execute(
                text(
                    "SELECT EXISTS ("
                    "SELECT 1 FROM information_schema.schemata "
                    "WHERE schema_name = :schema_name"
                    ")"
                ),
                {"schema_name": settings.db_schema},
            ).scalar()
            schema_ready = bool(schema_exists)
            database_status = "ok"
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Falha na verificação de saúde do PostgreSQL",
            extra={"context": {"error_type": type(exc).__name__}},
        )

    healthy = database_status == "ok" and schema_ready
    payload = HealthResponse(
        status="ok" if healthy else "degraded",
        timestamp=utcnow(),
        service="finance-api",
        version=settings.app_version,
        services={
            "api": "ok",
            "database": "ok" if database_status == "ok" else "down",
        },
        database_schema=settings.db_schema,
        schema_ready=schema_ready,
    )
    return JSONResponse(
        status_code=200 if healthy else 503,
        content=payload.model_dump(mode="json"),
    )


@router.get(
    "/system/status",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
    summary="Status operacional do sistema (restrito a administradores)",
)
def admin_system_status(
    request: Request,
    _context: AuthContext = Depends(_admin_only),
) -> JSONResponse:
    return health(request)
