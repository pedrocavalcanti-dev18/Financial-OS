from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import (
    configure_logging,
    get_logger,
    request_id_var,
)
from app.core.request_meta import verify_proxy_secret
from app.db.session import build_engine, build_session_factory
from app.services.auth import AuthService
from app.services.debts import DebtService, MonthlySpreadsheetManager
from app.services.documents import DocumentService
from app.services.entries import FinancialEntryService
from app.services.workspaces import WorkspaceService

logger = get_logger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    if settings.admin_email and settings.admin_password:
        try:
            with app.state.session_factory() as db:
                AuthService(settings).bootstrap_admin(
                    db,
                    email=settings.admin_email,
                    password=settings.admin_password,
                    name=settings.admin_name,
                )
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Falha ao verificar administrador inicial configurado",
                extra={
                    "context": {
                        "error_type": type(exc).__name__,
                        "error_code": getattr(exc, "code", None),
                    }
                },
            )
    yield
    app.state.engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    is_production = settings.environment == "production"

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Fundação do sistema financeiro de processamento e organização de "
            "comprovantes PIX. Sem LLMs ou agentes de IA em runtime."
        ),
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=_lifespan,
    )

    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    sheet_manager = MonthlySpreadsheetManager(settings)
    app.state.auth_service = AuthService(settings)
    app.state.workspace_service = WorkspaceService(settings)
    app.state.document_service = DocumentService(settings)
    app.state.sheet_manager = sheet_manager
    app.state.entry_service = FinancialEntryService(settings, sheets=sheet_manager)
    app.state.debt_service = DebtService(settings, sheets=sheet_manager)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-CSRF-Token",
            "X-Workspace-ID",
        ],
        expose_headers=[
            "X-Request-ID",
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
        ],
    )

    health_path = f"{settings.api_prefix.rstrip('/')}/health"

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            # SEC-006: quando FINANCE_PROXY_SHARED_SECRET está configurado,
            # exige que chamadas à API passem pelo proxy confiável (exceto health check e preflight).
            if (
                settings.proxy_shared_secret
                and request.method.upper() != "OPTIONS"
                and request.url.path != health_path
                and not verify_proxy_secret(request, settings)
            ):
                response = JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "PROXY_AUTH_REQUIRED",
                            "message": "Acesso direto não autorizado",
                        }
                    },
                )
            else:
                response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            # SEC-003: headers de segurança padrão para respostas da API
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault(
                "Permissions-Policy",
                "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
            )
            if is_production or request.url.path.startswith(settings.api_prefix):
                response.headers.setdefault(
                    "Content-Security-Policy",
                    "default-src 'none'; frame-ancestors 'none'",
                )
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "Requisição concluída",
                extra={
                    "context": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                        "request_id": request_id,
                    }
                },
            )
            request_id_var.reset(token)

    @app.exception_handler(AppError)
    async def app_error_handler(
        _request: Request, exc: AppError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "loc": list(error.get("loc", ())),
                "msg": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Dados de entrada inválidos",
                    "details": details,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code_by_status = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
        }
        code = code_by_status.get(exc.status_code, "HTTP_ERROR")
        message = str(exc.detail) if exc.detail else "Erro HTTP"
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": message}},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception(
            "Erro não tratado",
            extra={"context": {"error_type": type(exc).__name__}},
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Erro interno do servidor",
                }
            },
        )

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        payload = {
            "name": settings.app_name,
            "version": settings.app_version,
            "api_prefix": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
        }
        if not is_production:
            payload["docs"] = "/docs"
            payload["openapi"] = "/openapi.json"
        return payload

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
