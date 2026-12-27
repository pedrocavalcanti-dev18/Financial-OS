from __future__ import annotations

import io
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.api.deps import get_auth_context, get_auth_service, get_db
from app.core.config import Settings
from app.core.errors import AppError
from app.core.request_meta import get_client_ip, request_is_https
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    GenericEmailResponse,
    LoginRequest,
    LogoutResponse,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegistrationResponse,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    UpdateMyProfileRequest,
    UserOut,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from app.services.audit import record_audit
from app.services.auth import AuthContext, AuthService
from app.services.storage import build_avatar_storage

router = APIRouter(prefix="/auth", tags=["auth"])

ACCESS_COOKIE = "finance_access_token"
REFRESH_COOKIE = "finance_refresh_token"
CSRF_COOKIE = "finance_csrf_token"


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    ip_address = get_client_ip(request, settings)
    user_agent = request.headers.get("user-agent")
    return ip_address, user_agent


def _cookies_secure(request: Request, settings: Settings) -> bool:
    return request_is_https(request, settings)


def _auth_cookie_paths(settings: Settings) -> tuple[str, str, str]:
    api_prefix = settings.api_prefix.rstrip("/") or ""
    return "/", f"{api_prefix}/auth" or "/auth", "/"


def _set_auth_cookies(
    response: Response,
    settings: Settings,
    tokens: TokenResponse,
    *,
    secure: bool,
) -> None:
    access_path, refresh_path, csrf_path = _auth_cookie_paths(settings)
    samesite = settings.cookie_samesite if settings.cookie_samesite in {"lax", "strict", "none"} else "lax"
    response.set_cookie(
        ACCESS_COOKIE,
        tokens.access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,  # type: ignore[arg-type]
        max_age=settings.access_token_minutes * 60,
        path=access_path,
    )
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.refresh_token_days * 86400,
        path=refresh_path,
    )
    # Token CSRF é intencionalmente legível pela aplicação (double-submit).
    response.set_cookie(
        CSRF_COOKIE,
        tokens.csrf_token,
        httponly=False,
        secure=secure,
        samesite=samesite,  # type: ignore[arg-type]
        max_age=settings.refresh_token_days * 86400,
        path=csrf_path,
    )


def _clear_auth_cookies(
    response: Response, settings: Settings, *, secure: bool
) -> None:
    access_path, refresh_path, csrf_path = _auth_cookie_paths(settings)
    samesite = settings.cookie_samesite if settings.cookie_samesite in {"lax", "strict", "none"} else "lax"
    response.delete_cookie(
        ACCESS_COOKIE, path=access_path, secure=secure, httponly=True, samesite=samesite
    )
    response.delete_cookie(
        REFRESH_COOKIE, path=refresh_path, secure=secure, httponly=True, samesite="strict"
    )
    response.delete_cookie(
        CSRF_COOKIE, path=csrf_path, secure=secure, httponly=False, samesite=samesite
    )


@router.post("/login", response_model=TokenResponse, summary="Login de usuário")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    ip_address, user_agent = _request_meta(request)
    tokens = auth_service.login(
        db,
        email=str(body.email),
        password=body.password,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    _set_auth_cookies(
        response,
        auth_service.settings,
        tokens,
        secure=_cookies_secure(request, auth_service.settings),
    )
    return tokens


@router.post(
    "/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastro público com verificação de e-mail",
)
def register(
    body: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> RegistrationResponse:
    ip_address, user_agent = _request_meta(request)
    return auth_service.register(
        db,
        name=body.name,
        email=str(body.email),
        password=body.password,
        password_confirmation=body.password_confirmation,
        accept_terms=body.accept_terms,
        accept_privacy=body.accept_privacy,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/verify-email",
    response_model=VerifyEmailResponse,
    summary="Confirmar e-mail com código de 6 dígitos",
)
def verify_email(
    body: VerifyEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> VerifyEmailResponse:
    ip_address, user_agent = _request_meta(request)
    user, message = auth_service.verify_email(
        db,
        email=str(body.email),
        code=body.code,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return VerifyEmailResponse(message=message, user=user)


@router.post(
    "/resend-verification",
    response_model=RegistrationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reenviar código de verificação com limite de frequência",
)
def resend_verification(
    body: ResendVerificationRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> RegistrationResponse:
    ip_address, user_agent = _request_meta(request)
    return auth_service.resend_verification(
        db,
        email=str(body.email),
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/forgot-password",
    response_model=GenericEmailResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Solicitar recuperação de senha (resposta genérica)",
)
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> GenericEmailResponse:
    ip_address, user_agent = _request_meta(request)
    return auth_service.request_password_reset(
        db,
        email=str(body.email),
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Redefinir senha com token de uso único",
)
def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    ip_address, user_agent = _request_meta(request)
    auth_service.reset_password(
        db,
        token=body.token,
        password=body.password,
        password_confirmation=body.password_confirmation,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return MessageResponse(message="Senha redefinida com sucesso. Faça login novamente.")


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Alterar senha da conta autenticada",
)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    auth_service.change_password(
        db,
        context=context,
        current_password=body.current_password,
        new_password=body.new_password,
        new_password_confirmation=body.new_password_confirmation,
    )
    _clear_auth_cookies(
        response,
        auth_service.settings,
        secure=_cookies_secure(request, auth_service.settings),
    )
    return MessageResponse(message="Senha alterada com sucesso. Faça login novamente.")


@router.post(
    "/logout",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout e revogação da sessão",
)
def logout(
    request: Request,
    response: Response,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    ip_address, user_agent = _request_meta(request)
    auth_service.logout(
        db,
        context=context,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    _clear_auth_cookies(
        response,
        auth_service.settings,
        secure=_cookies_secure(request, auth_service.settings),
    )
    return LogoutResponse()


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Renovar sessão com refresh token (body ou cookie HttpOnly)",
)
def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    ip_address, user_agent = _request_meta(request)
    cookie_token = request.cookies.get(REFRESH_COOKIE)
    csrf_header = request.headers.get("x-csrf-token")
    if body is not None and body.refresh_token:
        tokens = auth_service.refresh(
            db,
            refresh_token=body.refresh_token,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    elif cookie_token:
        tokens = auth_service.refresh(
            db,
            refresh_token=cookie_token,
            ip_address=ip_address,
            user_agent=user_agent,
            require_csrf=True,
            csrf_token=csrf_header,
        )
    else:
        raise AppError(401, "INVALID_REFRESH_TOKEN", "Refresh token ausente")
    _set_auth_cookies(
        response,
        auth_service.settings,
        tokens,
        secure=_cookies_secure(request, auth_service.settings),
    )
    return tokens


@router.get("/me", response_model=UserOut, summary="Usuário autenticado atual")
def me(
    context: AuthContext = Depends(get_auth_context),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    return auth_service.to_user_out(context.user)


_AVATAR_MAX_BYTES = 2 * 1024 * 1024
_AVATAR_ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


def _avatar_root(settings: Settings) -> Path:
    root = Path(settings.storage_dir).resolve() / "avatars"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_avatar_path(settings: Settings, key: str) -> Path | None:
    root = _avatar_root(settings)
    candidate = (root / key).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


@router.patch(
    "/me",
    response_model=UserOut,
    summary="Atualizar nome de exibição e preferência de tema do usuário autenticado",
)
def update_my_profile(
    body: UpdateMyProfileRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    user = context.user
    changed: dict[str, object] = {}

    if body.name is not None:
        cleaned = " ".join(body.name.strip().split())
        if len(cleaned) < 2:
            raise AppError(
                422,
                "INVALID_DISPLAY_NAME",
                "Informe um nome de exibição com pelo menos 2 caracteres.",
            )
        if cleaned != user.name:
            user.name = cleaned
            changed["name"] = cleaned

    if body.theme_preference is not None and body.theme_preference != user.theme_preference:
        user.theme_preference = body.theme_preference
        changed["theme_preference"] = body.theme_preference

    if changed:
        ip_address, user_agent = _request_meta(request)
        record_audit(
            db,
            action="user.profile_updated",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="app_user",
            entity_id=str(user.id),
            metadata=changed,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(user)

    return auth_service.to_user_out(user)


@router.post(
    "/me/avatar",
    response_model=UserOut,
    summary="Enviar ou substituir foto de perfil do usuário autenticado",
)
async def upload_my_avatar(
    request: Request,
    file: UploadFile = File(...),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    raw = await file.read(_AVATAR_MAX_BYTES + 1)
    await file.close()
    if not raw:
        raise AppError(400, "EMPTY_AVATAR", "Arquivo de imagem vazio.")
    if len(raw) > _AVATAR_MAX_BYTES:
        raise AppError(
            413,
            "AVATAR_TOO_LARGE",
            "A foto de perfil deve ter no máximo 2 MB.",
        )

    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            if fmt not in _AVATAR_ALLOWED_FORMATS:
                raise AppError(
                    415,
                    "UNSUPPORTED_AVATAR_FORMAT",
                    "Formato não suportado. Envie uma imagem PNG, JPG ou WEBP.",
                )
            img = ImageOps.exif_transpose(img).convert("RGBA")
            # Recorte quadrado centralizado e redimensionamento seguro 256x256
            w, h = img.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            square = img.crop((left, top, left + side, top + side)).resize(
                (256, 256), Image.Resampling.LANCZOS
            )
            out_buf = io.BytesIO()
            square.save(out_buf, format="PNG", optimize=True)
            clean_bytes = out_buf.getvalue()
    except AppError:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        raise AppError(
            400,
            "INVALID_AVATAR_IMAGE",
            "O arquivo enviado não é uma imagem válida.",
        )

    user = context.user
    settings: Settings = request.app.state.settings
    avatar_storage = build_avatar_storage(settings)
    new_key = f"{user.id}/avatar_{uuid4().hex}.png"

    old_key = user.avatar_storage_key
    avatar_storage.put_bytes(new_key, clean_bytes)
    user.avatar_storage_key = new_key

    ip_address, user_agent = _request_meta(request)
    record_audit(
        db,
        action="user.avatar_updated",
        actor_user_id=user.id,
        actor_email=user.email,
        entity_type="app_user",
        entity_id=str(user.id),
        metadata={"has_avatar": True},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.commit()
    db.refresh(user)

    if old_key and old_key != new_key:
        avatar_storage.delete(old_key)

    return auth_service.to_user_out(user)


@router.delete(
    "/me/avatar",
    response_model=UserOut,
    summary="Remover foto de perfil do usuário autenticado",
)
def delete_my_avatar(
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    user = context.user
    settings: Settings = request.app.state.settings
    avatar_storage = build_avatar_storage(settings)
    old_key = user.avatar_storage_key
    user.avatar_storage_key = None

    ip_address, user_agent = _request_meta(request)
    record_audit(
        db,
        action="user.avatar_removed",
        actor_user_id=user.id,
        actor_email=user.email,
        entity_type="app_user",
        entity_id=str(user.id),
        metadata={"has_avatar": False},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.commit()
    db.refresh(user)

    if old_key:
        avatar_storage.delete(old_key)

    return auth_service.to_user_out(user)


@router.get(
    "/me/avatar",
    summary="Obter foto de perfil do usuário autenticado",
)
def get_my_avatar(
    request: Request,
    context: AuthContext = Depends(get_auth_context),
) -> Response:
    user = context.user
    if not user.avatar_storage_key:
        raise AppError(404, "AVATAR_NOT_FOUND", "Foto de perfil não cadastrada.")
    settings: Settings = request.app.state.settings
    avatar_storage = build_avatar_storage(settings)
    raw_bytes = avatar_storage.get_bytes(user.avatar_storage_key)
    if raw_bytes is None:
        raise AppError(404, "AVATAR_NOT_FOUND", "Foto de perfil não encontrada.")
    return Response(
        content=raw_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
