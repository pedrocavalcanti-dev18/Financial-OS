"""Testes automatizados para o comando CLI `create-local-user`."""
from __future__ import annotations

from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import select

from app import cli
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import verify_password
from app.models import AppUser, AuditLog, Workspace, WorkspaceMember


class _NoOpEngine:
    def dispose(self) -> None:
        return None


def _patch_cli_db(monkeypatch, tx_app) -> None:
    """Redireciona a CLI para a sessão transacional isolada do tx_app (com rollback automático)."""

    @contextmanager
    def _session_ctx():
        with tx_app.session_factory() as db:
            yield db

    monkeypatch.setattr(cli, "get_settings", lambda: tx_app.settings)
    monkeypatch.setattr(cli, "build_engine", lambda settings: _NoOpEngine())
    monkeypatch.setattr(cli, "build_session_factory", lambda engine: _session_ctx)


def test_cli_create_local_user_sucesso_completo(tx_app, monkeypatch, capsys) -> None:
    _patch_cli_db(monkeypatch, tx_app)
    email = f"local_cli_{uuid4().hex[:8]}@financepix.com"
    secret_pw = "SenhaForte2026!"
    prompts = iter([secret_pw, secret_pw])
    monkeypatch.setattr(cli, "getpass", lambda prompt="": next(prompts))

    exit_code = cli.main(
        ["create-local-user", "--name", "Maria Local", "--email", email.upper()]
    )
    assert exit_code == 0

    captured = capsys.readouterr()
    assert email in captured.out
    assert "role=viewer" in captured.out
    # Garante que senha e hash nunca aparecem na saída
    assert secret_pw not in captured.out
    assert secret_pw not in captured.err
    assert "$argon2id$" not in captured.out
    assert "$argon2id$" not in captured.err

    with tx_app.session_factory() as db:
        user = db.scalar(select(AppUser).where(AppUser.email == email))
        assert user is not None
        assert user.name == "Maria Local"
        assert user.role == "viewer"
        assert user.is_active is True
        assert user.is_blocked is False
        assert user.email_verified_at is not None
        assert verify_password(user.password_hash, secret_pw) is True
        assert user.active_workspace_id is not None

        ws = db.get(Workspace, user.active_workspace_id)
        assert ws is not None
        assert ws.type == "personal"
        assert ws.owner_user_id == user.id

        membership = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user.id,
            )
        )
        assert membership is not None
        assert membership.role == "owner"
        assert membership.removed_at is None

        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "user.created.local_cli",
                AuditLog.entity_id == str(user.id),
            )
        )
        assert audit is not None
        assert audit.actor_user_id is None
        assert audit.actor_email is None
        assert audit.actor_name is None
        assert audit.workspace_id == ws.id
        assert audit.entity_type == "user"


def test_cli_create_local_user_confirmacao_divergente(
    tx_app, monkeypatch, capsys
) -> None:
    _patch_cli_db(monkeypatch, tx_app)
    email = f"mismatch_{uuid4().hex[:8]}@financepix.com"
    prompts = iter(["SenhaForte2026!", "OutraSenha2026!"])
    monkeypatch.setattr(cli, "getpass", lambda prompt="": next(prompts))

    exit_code = cli.main(
        ["create-local-user", "--name", "Teste Divergente", "--email", email]
    )
    assert exit_code == 1
    err = capsys.readouterr().err
    assert "PASSWORD_MISMATCH" in err
    assert "SenhaForte2026!" not in err

    with tx_app.session_factory() as db:
        assert db.scalar(select(AppUser).where(AppUser.email == email)) is None


def test_cli_create_local_user_senha_fraca(tx_app, monkeypatch, capsys) -> None:
    _patch_cli_db(monkeypatch, tx_app)
    email = f"fraca_{uuid4().hex[:8]}@financepix.com"
    prompts = iter(["curta", "curta"])
    monkeypatch.setattr(cli, "getpass", lambda prompt="": next(prompts))

    exit_code = cli.main(
        ["create-local-user", "--name", "Teste Senha Fraca", "--email", email]
    )
    assert exit_code == 1
    assert "WEAK_PASSWORD" in capsys.readouterr().err

    with tx_app.session_factory() as db:
        assert db.scalar(select(AppUser).where(AppUser.email == email)) is None


def test_cli_create_local_user_email_duplicado(tx_app, monkeypatch, capsys) -> None:
    _patch_cli_db(monkeypatch, tx_app)
    email = f"dup_{uuid4().hex[:8]}@financepix.com"

    with tx_app.session_factory() as db:
        cli.create_local_user_record(
            db,
            settings=tx_app.settings,
            name="Primeiro Usuario",
            email=email,
            password="SenhaForte2026!",
        )

    prompts = iter(["OutraForte2026!", "OutraForte2026!"])
    monkeypatch.setattr(cli, "getpass", lambda prompt="": next(prompts))

    exit_code = cli.main(
        ["create-local-user", "--name", "Segundo Usuario", "--email", email.upper()]
    )
    assert exit_code == 1
    assert "EMAIL_ALREADY_EXISTS" in capsys.readouterr().err


def test_cli_create_local_user_rollback_em_falha(tx_app, monkeypatch) -> None:
    email = f"rollback_{uuid4().hex[:8]}@financepix.com"

    def _boom(*args, **kwargs):
        raise RuntimeError("Falha simulada na auditoria")

    monkeypatch.setattr(cli, "record_audit", _boom)

    with tx_app.session_factory() as db:
        with pytest.raises(RuntimeError, match="Falha simulada"):
            cli.create_local_user_record(
                db,
                settings=tx_app.settings,
                name="Usuario Rollback",
                email=email,
                password="SenhaForte2026!",
            )

    with tx_app.session_factory() as db:
        assert db.scalar(select(AppUser).where(AppUser.email == email)) is None
        assert (
            db.scalar(
                select(AuditLog).where(
                    AuditLog.action == "user.created.local_cli",
                    AuditLog.metadata_["email"].astext == email,
                )
            )
            is None
        )


def test_cli_create_local_user_bloqueia_producao_e_banco_remoto(tx_app) -> None:
    prod_settings = Settings(
        environment="production",
        database_url="postgresql+psycopg://user:pass@localhost:5433/db",
        jwt_secret="x" * 40,
    )
    with tx_app.session_factory() as db:
        with pytest.raises(AppError) as exc_prod:
            cli.create_local_user_record(
                db,
                settings=prod_settings,
                name="Bloqueado Prod",
                email="prod@financepix.com",
                password="SenhaForte2026!",
            )
        assert exc_prod.value.code == "LOCAL_ONLY_COMMAND"

    remote_settings = Settings(
        environment="development",
        database_url="postgresql+psycopg://postgres:pass@db.exemplo.supabase.co:5432/postgres",
        jwt_secret="x" * 40,
    )
    with tx_app.session_factory() as db:
        with pytest.raises(AppError) as exc_remote:
            cli.create_local_user_record(
                db,
                settings=remote_settings,
                name="Bloqueado Remoto",
                email="remote@financepix.com",
                password="SenhaForte2026!",
            )
        assert exc_remote.value.code == "LOCAL_ONLY_DATABASE"


def test_cli_bootstrap_admin_continua_disponivel(monkeypatch) -> None:
    called = {"ok": False}

    def _fake_bootstrap() -> int:
        called["ok"] = True
        return 0

    monkeypatch.setattr(cli, "bootstrap_admin_from_env", _fake_bootstrap)
    assert cli.main(["bootstrap-admin"]) == 0
    assert called["ok"] is True
