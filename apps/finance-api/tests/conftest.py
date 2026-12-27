from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

APP_DIR = Path(__file__).resolve().parents[1]
_PARENTS = Path(__file__).resolve().parents
REPO_ROOT = _PARENTS[3] if len(_PARENTS) > 3 else APP_DIR


def _read_env_key(path: Path, key: str) -> str | None:
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(f"{key}="):
            value = stripped.split("=", 1)[1].strip()
            if (
                len(value) >= 2
                and value[0] in ("'", '"')
                and value[-1] == value[0]
            ):
                value = value[1:-1]
            return value
    return None


def _resolve_database_url() -> str:
    url = os.environ.get("FINANCE_DATABASE_URL")
    if not url:
        env_file = REPO_ROOT / ".env"
        url = _read_env_key(env_file, "FINANCE_DATABASE_URL") or _read_env_key(
            env_file, "DATABASE_URL"
        )
    if not url:
        raise RuntimeError(
            "Defina FINANCE_DATABASE_URL (ou DATABASE_URL no .env) para os testes"
        )
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    if "?" in url:
        base, query = url.split("?", 1)
        params = [
            part
            for part in query.split("&")
            if part and not part.startswith("schema=")
        ]
        url = base + ("?" + "&".join(params) if params else "")
    return url


DATABASE_URL = _resolve_database_url()
os.environ["FINANCE_DATABASE_URL"] = DATABASE_URL
os.environ.setdefault("FINANCE_ENVIRONMENT", "test")
os.environ.setdefault(
    "FINANCE_JWT_SECRET", "test-jwt-secret-order005-0123456789abcdef"
)
os.environ.setdefault("FINANCE_CORS_ORIGINS", "http://localhost:3000")
os.environ.setdefault("FINANCE_LOG_LEVEL", "WARNING")
# Testes não devem executar bootstrap automático fora da transação.
os.environ.pop("FINANCE_ADMIN_EMAIL", None)
os.environ.pop("FINANCE_ADMIN_PASSWORD", None)

from app.core.config import Settings  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def apply_migrations() -> None:
    env = os.environ.copy()
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(APP_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Falha ao aplicar migrations no teste: {result.stderr[-2000:]}"
        )


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=DATABASE_URL,
        jwt_secret="test-jwt-secret-order005-0123456789abcdef",
        environment="test",
        cors_origins="http://localhost:3000",
        access_token_minutes=30,
        refresh_token_days=7,
        log_level="WARNING",
        storage_dir=str(tmp_path / "uploads"),
        ocr_lang="por+eng",
        ocr_timeout_seconds=60,
        max_pdf_pages=5,
        smtp_host=None,
        smtp_from_email=None,
        dev_email_outbox_enabled=False,
    )


def _finance_counts(engine) -> dict[str, int]:
    tables = ("app_users", "user_sessions", "audit_logs")
    with engine.connect() as connection:
        return {
            table: int(
                connection.execute(
                    text(f"SELECT count(*) FROM finance.{table}")
                ).scalar_one()
            )
            for table in tables
        }


@pytest.fixture()
def tx_app(settings: Settings):
    app = create_app(settings)
    engine = app.state.engine

    baseline = _finance_counts(engine)
    connection = engine.connect()
    outer_transaction = connection.begin()
    SessionFactory = sessionmaker(
        bind=connection,
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    def override_get_db():
        session = SessionFactory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        yield SimpleNamespace(
            app=app,
            client=client,
            settings=settings,
            session_factory=SessionFactory,
            connection=connection,
            engine=engine,
        )
    finally:
        client.close()
        app.dependency_overrides.clear()
        outer_transaction.rollback()
        connection.close()
        after = _finance_counts(engine)
        assert after == baseline, (
            f"Testes deixaram resíduos no schema finance: antes={baseline}, depois={after}"
        )
        engine.dispose()
