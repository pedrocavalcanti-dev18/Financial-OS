from __future__ import annotations

import argparse
from getpass import getpass
import sys
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.security import hash_password, utcnow, validate_password_strength
from app.db.session import build_engine, build_session_factory
from app.models import AppUser, Workspace, WorkspaceMember
from app.services.audit import record_audit
from app.services.auth import AuthService
from app.services.workspaces import WorkspaceService

_LOCAL_ENVIRONMENTS = {"development", "test"}
_LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres", "ai_os_postgres"}


def _ensure_local_environment(settings: Settings) -> None:
    """Bloqueia execução de comandos locais fora de ambiente/banco local."""
    if settings.environment not in _LOCAL_ENVIRONMENTS:
        raise AppError(
            403,
            "LOCAL_ONLY_COMMAND",
            (
                "O comando create-local-user é permitido apenas em ambiente local "
                f"(environment atual: {settings.environment})."
            ),
        )
    parsed = make_url(settings.database_url)
    host = (parsed.host or "").strip().lower()
    if host not in _LOCAL_DB_HOSTS:
        raise AppError(
            403,
            "LOCAL_ONLY_DATABASE",
            (
                "O comando create-local-user só pode ser executado contra banco de dados local "
                "(localhost/127.0.0.1/postgres)."
            ),
        )


def create_local_user_record(
    db: Session,
    *,
    settings: Settings,
    name: str,
    email: str,
    password: str,
) -> tuple[AppUser, Workspace, WorkspaceMember]:
    """Cria usuário local (role=viewer), workspace pessoal e auditoria em transação única."""
    _ensure_local_environment(settings)

    cleaned_name = name.strip()
    if len(cleaned_name) < 2 or len(cleaned_name) > 160:
        raise AppError(
            400,
            "INVALID_NAME",
            "Nome deve ter entre 2 e 160 caracteres.",
        )

    try:
        normalized_email = AuthService.normalize_email(email)
    except ValidationError as exc:
        raise AppError(
            400,
            "INVALID_EMAIL",
            "E-mail inválido.",
        ) from exc

    try:
        validate_password_strength(password, min_length=settings.password_min_length)
    except ValueError as exc:
        raise AppError(400, "WEAK_PASSWORD", str(exc)) from exc

    existing = db.scalar(
        select(AppUser).where(func.lower(AppUser.email) == normalized_email)
    )
    if existing is not None:
        raise AppError(
            409,
            "EMAIL_ALREADY_EXISTS",
            f"Já existe uma conta cadastrada com o e-mail {normalized_email}.",
        )

    now = utcnow()
    user = AppUser(
        id=uuid4(),
        email=normalized_email,
        name=cleaned_name,
        password_hash=hash_password(password),
        role="viewer",
        is_active=True,
        is_blocked=False,
        email_verified_at=now,
    )

    try:
        db.add(user)
        db.flush()

        workspace, membership = WorkspaceService(settings).ensure_personal_workspace(
            db, user
        )
        user.active_workspace_id = workspace.id
        db.flush()

        record_audit(
            db,
            action="user.created.local_cli",
            actor_user_id=None,
            actor_email=None,
            actor_name=None,
            workspace_id=workspace.id,
            entity_type="user",
            entity_id=str(user.id),
            metadata={
                "email": normalized_email,
                "role": "viewer",
                "source": "local_cli",
            },
        )
        db.commit()
        db.refresh(user)
        db.refresh(workspace)
        db.refresh(membership)
        return user, workspace, membership
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409,
            "EMAIL_ALREADY_EXISTS",
            f"Já existe uma conta cadastrada com o e-mail {normalized_email}.",
        ) from exc
    except Exception:
        db.rollback()
        raise


def bootstrap_admin_from_env() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.admin_email or not settings.admin_password:
        print(
            "Defina FINANCE_ADMIN_EMAIL e FINANCE_ADMIN_PASSWORD no ambiente "
            "para criar o administrador inicial.",
            file=sys.stderr,
        )
        return 2
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    try:
        with factory() as db:
            user = AuthService(settings).bootstrap_admin(
                db,
                email=settings.admin_email,
                password=settings.admin_password,
                name=settings.admin_name,
            )
            print(f"Administrador verificado: {user.email} ({user.role})")
            return 0
    except AppError as exc:
        print(f"Erro: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


def create_local_user_cli(*, name: str, email: str) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        _ensure_local_environment(settings)
    except AppError as exc:
        print(f"Erro: {exc.code}: {exc.message}", file=sys.stderr)
        return 1

    try:
        password = getpass("Senha: ")
        password_confirm = getpass("Confirmar senha: ")
    except (EOFError, KeyboardInterrupt):
        print("\nOperação cancelada.", file=sys.stderr)
        return 1

    if password != password_confirm:
        print("Erro: PASSWORD_MISMATCH: As senhas informadas não coincidem.", file=sys.stderr)
        return 1

    engine = build_engine(settings)
    factory = build_session_factory(engine)
    try:
        with factory() as db:
            user, workspace, _ = create_local_user_record(
                db,
                settings=settings,
                name=name,
                email=email,
                password=password,
            )
            print(
                f"Usuário local criado com sucesso: {user.email} "
                f"(role={user.role}, workspace_id={workspace.id})"
            )
            return 0
    except AppError as exc:
        print(f"Erro: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="finance-api")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "bootstrap-admin",
        help="Cria/verifica o administrador inicial configurado por variáveis de ambiente",
    )
    create_local = subparsers.add_parser(
        "create-local-user",
        help="Cria um usuário local (role=viewer, ativo e verificado) com senha interativa",
    )
    create_local.add_argument(
        "--name",
        "-n",
        required=True,
        help="Nome completo do usuário local",
    )
    create_local.add_argument(
        "--email",
        "-e",
        required=True,
        help="E-mail do usuário local",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "bootstrap-admin":
        return bootstrap_admin_from_env()
    if args.command == "create-local-user":
        return create_local_user_cli(name=args.name, email=args.email)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
