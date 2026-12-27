from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.rate_limit import RateLimiter
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    generate_refresh_token,
    generate_verification_code,
    hash_csrf_token,
    hash_password,
    hash_refresh_token,
    hash_verification_code,
    refresh_expiry,
    utcnow,
    validate_password_strength,
    verify_csrf_token,
    verify_password,
    verify_verification_code,
)
from app.models import (
    AppUser,
    AuditLog,
    EmailVerificationCode,
    PasswordResetToken,
    UserSession,
)
from app.schemas.auth import (
    AccessHistoryEntry,
    AccessHistoryResponse,
    GenericEmailResponse,
    RegistrationResponse,
    TokenResponse,
    UserAdminOut,
    UserOut,
)
from app.services.audit import record_audit
from app.services.email import (
    EmailDeliveryError,
    EmailService,
    EmailUnavailableError,
)
from app.services.workspaces import WorkspaceService

logger = get_logger(__name__)
_email_adapter = TypeAdapter(EmailStr)
_VALID_ROLES = {"admin", "operator", "viewer"}
_ADMIN_BOOTSTRAP_LOCK_KEY = 7001001


@dataclass
class AuthContext:
    user: AppUser
    session: UserSession
    auth_method: str = "bearer"


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.email_service = EmailService(settings)
        self.rate_limiter = RateLimiter()

    @staticmethod
    def normalize_email(email: str) -> str:
        return str(_email_adapter.validate_python(email.strip().lower()))

    @staticmethod
    def account_status(user: AppUser) -> str:
        if user.is_blocked:
            return "blocked"
        if user.email_verified_at is None:
            return "pending_verification"
        if not user.is_active:
            return "inactive"
        return "active"

    def _to_user_out(self, user: AppUser) -> UserOut:
        return UserOut(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,  # type: ignore[arg-type]
            is_active=user.is_active,
            account_status=self.account_status(user),  # type: ignore[arg-type]
            email_verified_at=user.email_verified_at,
            is_blocked=user.is_blocked,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            theme_preference=user.theme_preference if user.theme_preference in ("light", "dark") else "light",  # type: ignore[arg-type]
            has_avatar=bool(user.avatar_storage_key),
        )

    def to_user_out(self, user: AppUser) -> UserOut:
        return self._to_user_out(user)

    def _to_admin_user_out(
        self, user: AppUser, active_sessions: int = 0
    ) -> UserAdminOut:
        base = self._to_user_out(user)
        return UserAdminOut(
            **base.model_dump(),
            failed_login_attempts=user.failed_login_attempts,
            locked_until=user.locked_until,
            active_sessions=active_sessions,
        )

    def _validate_password(self, password: str) -> None:
        try:
            validate_password_strength(password, self.settings.password_min_length)
        except ValueError as exc:
            raise AppError(400, "WEAK_PASSWORD", str(exc)) from exc

    @property
    def _verification_secret(self) -> str:
        return self.settings.jwt_secret

    def _active_session_counts(self, db: Session, user_ids: list[UUID] | None = None) -> dict[UUID, int]:
        query = (
            select(UserSession.user_id, func.count())
            .where(
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > utcnow(),
            )
            .group_by(UserSession.user_id)
        )
        if user_ids is not None:
            query = query.where(UserSession.user_id.in_(user_ids))
        return {user_id: int(count) for user_id, count in db.execute(query).all()}

    def _issue_session(
        self,
        db: Session,
        *,
        user: AppUser,
        ip_address: str | None,
        user_agent: str | None,
        audit_action: str,
    ) -> TokenResponse:
        now = utcnow()
        session_id = uuid4()
        refresh_token = generate_refresh_token()
        csrf_token = generate_csrf_token()
        session = UserSession(
            id=session_id,
            user_id=user.id,
            refresh_token_hash=hash_refresh_token(refresh_token),
            csrf_token_hash=hash_csrf_token(csrf_token),
            expires_at=refresh_expiry(self.settings),
            ip_address=ip_address,
            user_agent=user_agent[:512] if user_agent else None,
            last_used_at=now,
        )
        db.add(session)
        user.last_login_at = now
        user.failed_login_attempts = 0
        user.locked_until = None
        access_token = create_access_token(
            user_id=str(user.id),
            role=user.role,
            session_id=str(session_id),
            settings=self.settings,
        )
        record_audit(
            db,
            action=audit_action,
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user_session",
            entity_id=str(session_id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(user)
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            csrf_token=csrf_token,
            expires_in=self.settings.access_token_minutes * 60,
            user=self._to_user_out(user),
        )

    # ------------------------------------------------------------------ #
    # Bootstrap / admin-created users
    # ------------------------------------------------------------------ #
    def bootstrap_admin(
        self,
        db: Session,
        *,
        email: str,
        password: str,
        name: str,
    ) -> AppUser:
        normalized_email = self.normalize_email(email)
        if len(password) < 12:
            raise AppError(
                400,
                "WEAK_ADMIN_PASSWORD",
                "A senha do administrador inicial deve ter pelo menos 12 caracteres",
            )
        try:
            validate_password_strength(password, 12)
        except ValueError as exc:
            raise AppError(400, "WEAK_ADMIN_PASSWORD", str(exc)) from exc
        existing_admin = db.scalar(
            select(AppUser).where(AppUser.role == "admin").limit(1)
        )
        if existing_admin is not None:
            if existing_admin.email == normalized_email:
                if existing_admin.email_verified_at is None:
                    existing_admin.email_verified_at = utcnow()
                if not existing_admin.is_active:
                    existing_admin.is_active = True
                existing_admin.is_blocked = False
                db.commit()
                return existing_admin
            raise AppError(
                409,
                "ADMIN_ALREADY_EXISTS",
                "Já existe um administrador configurado",
            )
        existing_email = db.scalar(
            select(AppUser).where(AppUser.email == normalized_email)
        )
        if existing_email is not None:
            raise AppError(409, "USER_EMAIL_EXISTS", "E-mail já cadastrado")
        now = utcnow()
        user = AppUser(
            id=uuid4(),
            email=normalized_email,
            name=name.strip() or "Administrador",
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
            email_verified_at=now,
            is_blocked=False,
        )
        db.add(user)
        db.flush()
        ws, _ = WorkspaceService(self.settings).ensure_personal_workspace(db, user)
        record_audit(
            db,
            action="auth.bootstrap_admin",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws.id,
            entity_type="user",
            entity_id=str(user.id),
            metadata={"role": "admin", "source": "configured_bootstrap"},
        )
        db.commit()
        db.refresh(user)
        return user

    def create_user(
        self,
        db: Session,
        *,
        actor: AuthContext,
        email: str,
        password: str,
        name: str,
        role: str,
    ) -> UserOut:
        if actor.user.role != "admin":
            raise AppError(403, "FORBIDDEN", "Apenas administradores podem criar usuários")
        if role not in _VALID_ROLES:
            raise AppError(400, "INVALID_ROLE", "Papel inválido")
        normalized_email = self.normalize_email(email)
        self._validate_password(password)
        existing = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        if existing is not None:
            raise AppError(409, "USER_EMAIL_EXISTS", "E-mail já cadastrado")
        user = AppUser(
            id=uuid4(),
            email=normalized_email,
            name=name.strip(),
            password_hash=hash_password(password),
            role=role,
            is_active=True,
            email_verified_at=utcnow(),
            is_blocked=False,
        )
        db.add(user)
        db.flush()
        WorkspaceService(self.settings).ensure_personal_workspace(db, user)
        record_audit(
            db,
            action="user.created",
            actor_user_id=actor.user.id,
            actor_email=actor.user.email,
            actor_name=actor.user.name,
            entity_type="user",
            entity_id=str(user.id),
            metadata={"role": role},
        )
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(409, "USER_EMAIL_EXISTS", "E-mail já cadastrado") from exc
        db.refresh(user)
        return self._to_user_out(user)

    def list_users(self, db: Session, *, actor: AuthContext) -> list[UserAdminOut]:
        if actor.user.role != "admin":
            raise AppError(403, "FORBIDDEN", "Apenas administradores podem listar usuários")
        users = db.scalars(
            select(AppUser).order_by(AppUser.created_at.asc(), AppUser.email.asc())
        ).all()
        counts = self._active_session_counts(db, [user.id for user in users])
        return [
            self._to_admin_user_out(user, counts.get(user.id, 0))
            for user in users
        ]

    def _require_admin(self, actor: AuthContext) -> None:
        if actor.user.role != "admin":
            raise AppError(403, "FORBIDDEN", "Apenas administradores podem executar esta ação")

    def _get_user_or_404(self, db: Session, user_id: UUID) -> AppUser:
        user = db.scalar(select(AppUser).where(AppUser.id == user_id))
        if user is None:
            raise AppError(404, "USER_NOT_FOUND", "Usuário não encontrado")
        return user

    def get_user_detail(
        self, db: Session, *, actor: AuthContext, user_id: UUID
    ) -> UserAdminOut:
        self._require_admin(actor)
        user = self._get_user_or_404(db, user_id)
        counts = self._active_session_counts(db, [user.id])
        return self._to_admin_user_out(user, counts.get(user.id, 0))

    def set_user_role(
        self,
        db: Session,
        *,
        actor: AuthContext,
        user_id: UUID,
        role: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserAdminOut:
        self._require_admin(actor)
        if role not in _VALID_ROLES:
            raise AppError(400, "INVALID_ROLE", "Papel inválido")
        target = self._get_user_or_404(db, user_id)
        previous_role = target.role
        if previous_role == "admin" and role != "admin":
            admins_count = db.scalar(
                select(func.count()).select_from(AppUser).where(AppUser.role == "admin")
            )
            if (admins_count or 0) <= 1:
                raise AppError(
                    409,
                    "LAST_ADMIN_PROTECTED",
                    "Não é possível remover o último administrador",
                )
        target.role = role
        target.updated_at = utcnow()
        record_audit(
            db,
            action="user.role_changed",
            actor_user_id=actor.user.id,
            actor_email=actor.user.email,
            entity_type="user",
            entity_id=str(target.id),
            metadata={"from": previous_role, "to": role},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(target)
        counts = self._active_session_counts(db, [target.id])
        return self._to_admin_user_out(target, counts.get(target.id, 0))

    def block_user(
        self,
        db: Session,
        *,
        actor: AuthContext,
        user_id: UUID,
        reason: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserAdminOut:
        self._require_admin(actor)
        target = self._get_user_or_404(db, user_id)
        if target.id == actor.user.id:
            raise AppError(400, "CANNOT_BLOCK_SELF", "Não é possível bloquear a própria conta")
        target.is_blocked = True
        target.updated_at = utcnow()
        revoked = self._revoke_all_sessions(db, target.id)
        record_audit(
            db,
            action="user.blocked",
            actor_user_id=actor.user.id,
            actor_email=actor.user.email,
            entity_type="user",
            entity_id=str(target.id),
            metadata={"reason": (reason or "")[:300], "sessions_revoked": revoked},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(target)
        return self._to_admin_user_out(target, 0)

    def unblock_user(
        self,
        db: Session,
        *,
        actor: AuthContext,
        user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserAdminOut:
        self._require_admin(actor)
        target = self._get_user_or_404(db, user_id)
        target.is_blocked = False
        target.failed_login_attempts = 0
        target.locked_until = None
        target.updated_at = utcnow()
        record_audit(
            db,
            action="user.unblocked",
            actor_user_id=actor.user.id,
            actor_email=actor.user.email,
            entity_type="user",
            entity_id=str(target.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(target)
        counts = self._active_session_counts(db, [target.id])
        return self._to_admin_user_out(target, counts.get(target.id, 0))

    def _revoke_all_sessions(self, db: Session, user_id: UUID) -> int:
        result = db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        return int(result.rowcount or 0)

    def revoke_user_sessions(
        self,
        db: Session,
        *,
        actor: AuthContext,
        user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> int:
        self._require_admin(actor)
        target = self._get_user_or_404(db, user_id)
        count = self._revoke_all_sessions(db, target.id)
        record_audit(
            db,
            action="user.sessions_revoked",
            actor_user_id=actor.user.id,
            actor_email=actor.user.email,
            entity_type="user",
            entity_id=str(target.id),
            metadata={"revoked_count": count},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        return count

    def access_history(
        self,
        db: Session,
        *,
        actor: AuthContext,
        user_id: UUID,
        limit: int = 100,
    ) -> AccessHistoryResponse:
        self._require_admin(actor)
        target = self._get_user_or_404(db, user_id)
        rows = db.scalars(
            select(AuditLog)
            .where(
                or_(
                    AuditLog.actor_user_id == target.id,
                    AuditLog.actor_email == target.email,
                    (AuditLog.entity_type == "user")
                    & (AuditLog.entity_id == str(target.id)),
                )
            )
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        ).all()
        events = [
            AccessHistoryEntry(
                id=row.id,
                action=row.action,
                created_at=row.created_at,
                ip_address=row.ip_address,
                user_agent=row.user_agent,
                metadata=row.metadata_ or None,
            )
            for row in rows
        ]
        return AccessHistoryResponse(
            user_id=target.id,
            email=target.email,
            events=events,
        )

    # ------------------------------------------------------------------ #
    # Public registration + e-mail verification
    # ------------------------------------------------------------------ #
    def _issue_verification_code(
        self, db: Session, user: AppUser
    ) -> str:
        now = utcnow()
        # Invalida códigos anteriores não utilizados.
        db.execute(
            update(EmailVerificationCode)
            .where(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.used_at.is_(None),
            )
            .values(used_at=now)
        )
        code = generate_verification_code()
        code_hash = hash_verification_code(
            code, user_id=str(user.id), secret=self._verification_secret
        )
        db.add(
            EmailVerificationCode(
                id=uuid4(),
                user_id=user.id,
                code_hash=code_hash,
                expires_at=now + timedelta(minutes=self.settings.email_code_ttl_minutes),
                attempts=0,
                max_attempts=self.settings.email_code_max_attempts,
                created_at=now,
            )
        )
        return code

    def _require_email_available(self) -> str:
        mode = self.email_service.mode
        if mode is None:
            raise AppError(
                503,
                "EMAIL_VERIFICATION_UNAVAILABLE",
                "Verificação/redefinição por e-mail ainda não está disponível: "
                "SMTP não configurado. Configure FINANCE_SMTP_* (ou outbox local "
                "apenas em desenvolvimento).",
            )
        return mode

    def register(
        self,
        db: Session,
        *,
        name: str,
        email: str,
        password: str,
        password_confirmation: str,
        accept_terms: bool,
        accept_privacy: bool,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RegistrationResponse:
        if not (accept_terms and accept_privacy):
            raise AppError(
                400,
                "TERMS_NOT_ACCEPTED",
                "É necessário aceitar os Termos de Uso e a Política de Privacidade",
            )
        if password != password_confirmation:
            raise AppError(400, "PASSWORD_MISMATCH", "As senhas não coincidem")
        self._validate_password(password)
        normalized_email = self.normalize_email(email)
        self.rate_limiter.enforce(
            f"register:ip:{ip_address or 'unknown'}",
            limit=self.settings.register_rate_limit_per_ip,
            window_seconds=self.settings.auth_rate_window_seconds,
            message="Muitas tentativas de cadastro. Tente novamente mais tarde.",
        )
        delivery_mode = self._require_email_available()

        existing = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        generic_message = (
            "Cadastro recebido. Se este e-mail ainda não estiver cadastrado, "
            "um código de verificação será enviado."
        )
        if existing is not None:
            return RegistrationResponse(
                message=generic_message,
                email=normalized_email,
                verification_required=True,
                email_delivery=delivery_mode,
            )

        user = AppUser(
            id=uuid4(),
            email=normalized_email,
            name=name.strip(),
            password_hash=hash_password(password),
            role="viewer",
            is_active=False,
            email_verified_at=None,
            is_blocked=False,
            failed_login_attempts=0,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return RegistrationResponse(
                message=generic_message,
                email=normalized_email,
                verification_required=True,
                email_delivery=delivery_mode,
            )
        code = self._issue_verification_code(db, user)
        ws, _ = WorkspaceService(self.settings).ensure_personal_workspace(db, user)
        record_audit(
            db,
            action="auth.registered",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws.id,
            entity_type="user",
            entity_id=str(user.id),
            metadata={"role": "viewer", "status": "pending_verification"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        try:
            self.email_service.send_verification_code(
                to_email=user.email,
                name=user.name,
                code=code,
                ttl_minutes=self.settings.email_code_ttl_minutes,
            )
        except EmailUnavailableError as exc:
            db.rollback()
            raise AppError(
                503,
                "EMAIL_VERIFICATION_UNAVAILABLE",
                "Verificação por e-mail ainda não está disponível",
            ) from exc
        except EmailDeliveryError as exc:
            db.rollback()
            raise AppError(502, "EMAIL_DELIVERY_FAILED", str(exc)) from exc
        db.commit()
        return RegistrationResponse(
            message=generic_message,
            email=normalized_email,
            verification_required=True,
            email_delivery=delivery_mode,
        )

    def verify_email(
        self,
        db: Session,
        *,
        email: str,
        code: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[UserOut, str]:
        normalized_email = self.normalize_email(email)
        self.rate_limiter.enforce(
            f"verify:ip:{ip_address or 'unknown'}",
            limit=self.settings.verify_rate_limit_per_ip,
            window_seconds=self.settings.auth_rate_window_seconds,
            message="Muitas tentativas de verificação. Tente novamente mais tarde.",
        )
        invalid = AppError(
            400, "INVALID_VERIFICATION_CODE", "Código inválido ou expirado"
        )
        user = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        if user is None or user.email_verified_at is not None:
            raise invalid
        verification = db.scalar(
            select(EmailVerificationCode)
            .where(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.used_at.is_(None),
            )
            .order_by(EmailVerificationCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if verification is None:
            raise invalid
        if verification.used_at is not None:
            raise invalid
        if verification.attempts >= verification.max_attempts:
            raise invalid
        now = utcnow()
        if verification.expires_at <= now:
            raise invalid
        if not verify_verification_code(
            code,
            user_id=str(user.id),
            secret=self._verification_secret,
            expected_hash=verification.code_hash,
        ):
            verification.attempts += 1
            record_audit(
                db,
                action="auth.verification_failed",
                actor_user_id=user.id,
                actor_email=user.email,
                entity_type="user",
                entity_id=str(user.id),
                metadata={"attempts": verification.attempts},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise invalid

        # Serializa a verificação e a promoção do primeiro administrador de forma atômica.
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": _ADMIN_BOOTSTRAP_LOCK_KEY},
        )
        verification.used_at = now
        user.email_verified_at = now
        user.is_active = True
        user.is_blocked = False
        user.failed_login_attempts = 0
        user.locked_until = None
        user.updated_at = now
        existing_admin = db.scalar(
            select(AppUser.id).where(AppUser.role == "admin").limit(1)
        )
        promoted = False
        if existing_admin is None:
            user.role = "admin"
            promoted = True
        else:
            # Cadastros posteriores permanecem com perfil padrão.
            user.role = "viewer"
        record_audit(
            db,
            action="auth.email_verified",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user",
            entity_id=str(user.id),
            metadata={"role": user.role, "first_admin_promoted": promoted},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(user)
        message = (
            "E-mail verificado com sucesso. Conta administrativa inicial criada."
            if promoted
            else "E-mail verificado com sucesso. Faça login para continuar."
        )
        return self._to_user_out(user), message

    def resend_verification(
        self,
        db: Session,
        *,
        email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RegistrationResponse:
        delivery_mode = self._require_email_available()
        normalized_email = self.normalize_email(email)
        self.rate_limiter.enforce(
            f"resend:ip:{ip_address or 'unknown'}",
            limit=self.settings.resend_rate_limit_per_ip,
            window_seconds=self.settings.auth_rate_window_seconds,
            message="Muitas solicitações de código. Tente novamente mais tarde.",
        )
        self.rate_limiter.enforce(
            f"resend:email:{normalized_email}",
            limit=1,
            window_seconds=self.settings.email_code_resend_cooldown_seconds,
            message="Aguarde antes de solicitar um novo código.",
            code="RESEND_TOO_SOON",
        )
        self.rate_limiter.enforce(
            f"resend:hour:{normalized_email}",
            limit=self.settings.email_code_max_resends_per_hour,
            window_seconds=3600,
            message="Limite de reenvios atingido. Tente novamente mais tarde.",
            code="RESEND_RATE_LIMITED",
        )
        generic_message = (
            "Se este e-mail estiver cadastrado e pendente de verificação, "
            "um novo código será enviado."
        )
        user = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        if user is None or user.email_verified_at is not None or user.is_blocked:
            return RegistrationResponse(
                message=generic_message,
                email=normalized_email,
                verification_required=True,
                email_delivery=delivery_mode,
            )
        code = self._issue_verification_code(db, user)
        record_audit(
            db,
            action="auth.verification_resent",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        try:
            self.email_service.send_verification_code(
                to_email=user.email,
                name=user.name,
                code=code,
                ttl_minutes=self.settings.email_code_ttl_minutes,
            )
        except EmailUnavailableError as exc:
            db.rollback()
            raise AppError(
                503,
                "EMAIL_VERIFICATION_UNAVAILABLE",
                "Verificação por e-mail ainda não está disponível",
            ) from exc
        except EmailDeliveryError as exc:
            db.rollback()
            raise AppError(502, "EMAIL_DELIVERY_FAILED", str(exc)) from exc
        db.commit()
        return RegistrationResponse(
            message=generic_message,
            email=normalized_email,
            verification_required=True,
            email_delivery=delivery_mode,
        )

    # ------------------------------------------------------------------ #
    # Login / sessions / logout / refresh
    # ------------------------------------------------------------------ #
    def login(
        self,
        db: Session,
        *,
        email: str,
        password: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> TokenResponse:
        try:
            normalized_email = self.normalize_email(email)
        except Exception:
            normalized_email = email.strip().lower()
        self.rate_limiter.enforce(
            f"login:ip:{ip_address or 'unknown'}",
            limit=self.settings.login_rate_limit_per_ip,
            window_seconds=self.settings.auth_rate_window_seconds,
            message="Muitas tentativas de login. Tente novamente mais tarde.",
        )
        self.rate_limiter.enforce(
            f"login:email:{normalized_email}",
            limit=self.settings.login_max_attempts,
            window_seconds=self.settings.login_lock_minutes * 60,
            message="Muitas tentativas de login. Tente novamente mais tarde.",
        )
        user = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        now = utcnow()
        if user is not None and user.locked_until is not None and user.locked_until > now:
            record_audit(
                db,
                action="auth.login_failed",
                actor_user_id=user.id,
                actor_email=user.email,
                entity_type="user_session",
                metadata={"reason": "locked"},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(
                429,
                "TOO_MANY_ATTEMPTS",
                "Muitas tentativas de login. Tente novamente mais tarde.",
            )
        valid = bool(
            user
            and user.is_active
            and not user.is_blocked
            and user.email_verified_at is not None
            and verify_password(user.password_hash, password)
        )
        if not valid:
            if user is not None:
                user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
                if user.failed_login_attempts >= self.settings.login_max_attempts:
                    user.locked_until = now + timedelta(
                        minutes=self.settings.login_lock_minutes
                    )
                user.updated_at = now
            record_audit(
                db,
                action="auth.login_failed",
                actor_user_id=user.id if user else None,
                actor_email=normalized_email,
                entity_type="user_session",
                metadata={"reason": "invalid_credentials"},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(401, "INVALID_CREDENTIALS", "E-mail ou senha inválidos")
        return self._issue_session(
            db,
            user=user,
            ip_address=ip_address,
            user_agent=user_agent,
            audit_action="auth.login",
        )

    def authenticate(self, db: Session, *, token: str) -> AuthContext:
        try:
            payload = decode_access_token(token, self.settings)
            session_uuid = UUID(payload.sid)
            user_uuid = UUID(payload.sub)
        except (InvalidTokenError, ValueError) as exc:
            raise AppError(401, "INVALID_TOKEN", "Token inválido") from exc

        row = db.execute(
            select(UserSession, AppUser)
            .join(AppUser, AppUser.id == UserSession.user_id)
            .where(UserSession.id == session_uuid)
        ).first()
        if row is None:
            raise AppError(401, "INVALID_SESSION", "Sessão inválida ou revogada")
        session, user = row
        if session.user_id != user_uuid or user.id != user_uuid:
            raise AppError(401, "INVALID_SESSION", "Sessão inválida")
        now = utcnow()
        if session.revoked_at is not None:
            raise AppError(401, "SESSION_REVOKED", "Sessão revogada")
        if session.expires_at <= now:
            raise AppError(401, "SESSION_EXPIRED", "Sessão expirada")
        if not user.is_active or not user.email_verified_at:
            raise AppError(401, "ACCOUNT_NOT_ACTIVE", "Conta indisponível")
        if user.is_blocked:
            raise AppError(401, "ACCOUNT_BLOCKED", "Conta indisponível")
        return AuthContext(user=user, session=session)

    def verify_csrf(self, session: UserSession, csrf_token: str | None) -> bool:
        return verify_csrf_token(csrf_token, session.csrf_token_hash)

    def logout(
        self,
        db: Session,
        *,
        context: AuthContext,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        context.session.revoked_at = utcnow()
        record_audit(
            db,
            action="auth.logout",
            actor_user_id=context.user.id,
            actor_email=context.user.email,
            entity_type="user_session",
            entity_id=str(context.session.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()

    def refresh(
        self,
        db: Session,
        *,
        refresh_token: str,
        ip_address: str | None,
        user_agent: str | None,
        require_csrf: bool = False,
        csrf_token: str | None = None,
    ) -> TokenResponse:
        token_hash = hash_refresh_token(refresh_token)
        row = db.execute(
            select(UserSession, AppUser)
            .join(AppUser, AppUser.id == UserSession.user_id)
            .where(UserSession.refresh_token_hash == token_hash)
        ).first()
        if row is None:
            raise AppError(401, "INVALID_REFRESH_TOKEN", "Refresh token inválido")
        session, user = row
        now = utcnow()
        if session.revoked_at is not None:
            raise AppError(401, "SESSION_REVOKED", "Sessão revogada")
        if session.expires_at <= now:
            raise AppError(401, "SESSION_EXPIRED", "Sessão expirada")
        if not user.is_active or not user.email_verified_at or user.is_blocked:
            raise AppError(401, "ACCOUNT_NOT_ACTIVE", "Conta indisponível")
        if require_csrf and not self.verify_csrf(session, csrf_token):
            raise AppError(403, "CSRF_INVALID", "Token CSRF inválido ou ausente")
        session.revoked_at = now
        record_audit(
            db,
            action="auth.refresh",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user_session",
            entity_id=str(session.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return self._issue_session(
            db,
            user=user,
            ip_address=ip_address,
            user_agent=user_agent,
            audit_action="auth.refresh_issued",
        )

    def change_password(
        self,
        db: Session,
        *,
        context: AuthContext,
        current_password: str,
        new_password: str,
        new_password_confirmation: str,
    ) -> None:
        if not verify_password(context.user.password_hash, current_password):
            raise AppError(401, "INVALID_CURRENT_PASSWORD", "Senha atual inválida")
        if new_password != new_password_confirmation:
            raise AppError(400, "PASSWORD_MISMATCH", "As senhas não coincidem")
        self._validate_password(new_password)
        context.user.password_hash = hash_password(new_password)
        context.user.updated_at = utcnow()
        self._revoke_all_sessions(db, context.user.id)
        record_audit(
            db,
            action="auth.password_changed",
            actor_user_id=context.user.id,
            actor_email=context.user.email,
            entity_type="user",
            entity_id=str(context.user.id),
        )
        db.commit()

    # ------------------------------------------------------------------ #
    # Password reset
    # ------------------------------------------------------------------ #
    def request_password_reset(
        self,
        db: Session,
        *,
        email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> GenericEmailResponse:
        delivery_mode = self._require_email_available()
        normalized_email = self.normalize_email(email)
        self.rate_limiter.enforce(
            f"forgot:ip:{ip_address or 'unknown'}",
            limit=self.settings.forgot_rate_limit_per_ip,
            window_seconds=self.settings.auth_rate_window_seconds,
            message="Muitas solicitações. Tente novamente mais tarde.",
        )
        self.rate_limiter.enforce(
            f"forgot:cooldown:{normalized_email}",
            limit=1,
            window_seconds=self.settings.password_reset_cooldown_seconds,
            message="Aguarde antes de solicitar novamente.",
            code="RESET_TOO_SOON",
        )
        self.rate_limiter.enforce(
            f"forgot:hour:{normalized_email}",
            limit=self.settings.password_reset_max_per_hour,
            window_seconds=3600,
            message="Muitas solicitações. Tente novamente mais tarde.",
        )
        generic = GenericEmailResponse(
            message="Se o e-mail estiver cadastrado, enviaremos instruções para redefinir a senha.",
            email_delivery=delivery_mode,
        )
        user = db.scalar(select(AppUser).where(AppUser.email == normalized_email))
        if (
            user is None
            or user.is_blocked
            or not user.is_active
            or user.email_verified_at is None
        ):
            return generic
        now = utcnow()
        db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_token = generate_refresh_token()
        token = PasswordResetToken(
            id=uuid4(),
            user_id=user.id,
            token_hash=hash_refresh_token(raw_token),
            expires_at=now + timedelta(minutes=self.settings.password_reset_ttl_minutes),
            created_at=now,
        )
        db.add(token)
        record_audit(
            db,
            action="auth.password_reset_requested",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        reset_link = (
            f"{self.settings.public_base_url.rstrip('/')}/reset-password"
            f"?token={quote(raw_token)}&email={quote(user.email)}"
        )
        try:
            self.email_service.send_password_reset(
                to_email=user.email,
                name=user.name,
                reset_link=reset_link,
                ttl_minutes=self.settings.password_reset_ttl_minutes,
            )
        except EmailUnavailableError as exc:
            db.rollback()
            raise AppError(
                503,
                "EMAIL_DELIVERY_UNAVAILABLE",
                "Recuperação por e-mail ainda não está disponível",
            ) from exc
        except EmailDeliveryError as exc:
            db.rollback()
            raise AppError(502, "EMAIL_DELIVERY_FAILED", str(exc)) from exc
        db.commit()
        return generic

    def reset_password(
        self,
        db: Session,
        *,
        token: str,
        password: str,
        password_confirmation: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if password != password_confirmation:
            raise AppError(400, "PASSWORD_MISMATCH", "As senhas não coincidem")
        self._validate_password(password)
        token_hash = hash_refresh_token(token)
        row = db.execute(
            select(PasswordResetToken, AppUser)
            .join(AppUser, AppUser.id == PasswordResetToken.user_id)
            .where(PasswordResetToken.token_hash == token_hash)
            .with_for_update()
        ).first()
        if row is None:
            raise AppError(400, "INVALID_RESET_TOKEN", "Token inválido ou expirado")
        reset, user = row
        now = utcnow()
        if (
            reset.used_at is not None
            or reset.expires_at <= now
            or user.is_blocked
            or not user.is_active
        ):
            raise AppError(400, "INVALID_RESET_TOKEN", "Token inválido ou expirado")
        reset.used_at = now
        user.password_hash = hash_password(password)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.updated_at = now
        self._revoke_all_sessions(db, user.id)
        record_audit(
            db,
            action="auth.password_reset",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
