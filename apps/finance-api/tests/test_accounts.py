from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import email
import email.policy
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from urllib.parse import unquote, urlparse
from uuid import uuid4

from aiosmtpd.controller import Controller
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, or_, select, text, update
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.security import hash_refresh_token, utcnow
from app.main import create_app
from app.models import (
    AppUser,
    AuditLog,
    EmailVerificationCode,
    PasswordResetToken,
    UserSession,
)
from app.services.auth import AuthService

APP_DIR = Path(__file__).resolve().parents[1]
STANDARD_PASSWORD = "AccountPass!12345"
NEW_PASSWORD = "NewAccountPass!67890"
BASE_URL = os.environ.get("FINANCE_DATABASE_URL")
if not BASE_URL:
    raise RuntimeError("FINANCE_DATABASE_URL não definido pelo conftest")


class _CaptureHandler:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self._lock = threading.Lock()

    async def handle_DATA(self, server, session, envelope):  # noqa: N802
        raw = envelope.content
        if isinstance(raw, str):
            raw = raw.encode("utf-8", errors="replace")
        with self._lock:
            self.messages.append(
                {
                    "mail_from": envelope.mail_from,
                    "rcpt_tos": list(envelope.rcpt_tos),
                    "raw": raw,
                }
            )
        return "250 Message accepted for delivery"

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.messages)

    def clear(self) -> None:
        with self._lock:
            self.messages.clear()


def _free_port() -> int:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


@pytest.fixture(scope="module")
def smtp_server():
    handler = _CaptureHandler()
    port = _free_port()
    controller = Controller(handler, hostname="127.0.0.1", port=port)
    controller.start()
    try:
        yield SimpleNamespace(port=port, handler=handler)
    finally:
        controller.stop()


@pytest.fixture(scope="module")
def account_db():
    url = make_url(BASE_URL)
    db_name = f"ai_company_os_acct_test_{int(time.time())}_{os.getpid()}"
    admin_engine = create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        admin_engine.dispose()
    test_url = url.set(database=db_name).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["FINANCE_DATABASE_URL"] = test_url
    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(APP_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if migration.returncode != 0:
        raise RuntimeError(
            f"Falha ao migrar banco isolado de contas: {migration.stderr[-2000:]}"
        )
    # Banco isolado criado exclusivamente para esta execução de testes; não é removido
    # para respeitar a regra de não executar ações destrutivas.
    yield SimpleNamespace(url=test_url, db_name=db_name)


@pytest.fixture(autouse=True)
def _clear_smtp(smtp_server):
    smtp_server.handler.clear()
    yield


def _base_settings(account_db, smtp_server, tmp_path, **overrides) -> Settings:
    values = dict(
        database_url=account_db.url,
        jwt_secret="test-jwt-secret-order0051-0123456789abcdef",
        environment="development",
        cors_origins="http://localhost:3000",
        access_token_minutes=30,
        refresh_token_days=7,
        log_level="WARNING",
        storage_dir=str(tmp_path / "uploads"),
        smtp_host="127.0.0.1",
        smtp_port=smtp_server.port,
        smtp_from_email="no-reply@financepix.test",
        smtp_from_name="Finance PIX Testes",
        smtp_security="none",
        smtp_timeout_seconds=5,
        smtp_username=None,
        smtp_password=None,
        dev_email_outbox_enabled=False,
        public_base_url="http://localhost:3000",
        email_code_resend_cooldown_seconds=0,
        password_reset_cooldown_seconds=0,
        register_rate_limit_per_ip=100,
        login_rate_limit_per_ip=100,
        verify_rate_limit_per_ip=100,
        resend_rate_limit_per_ip=100,
        forgot_rate_limit_per_ip=100,
        email_code_max_resends_per_hour=100,
        password_reset_max_per_hour=100,
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture()
def account_ctx(account_db, smtp_server, tmp_path):
    created: list[SimpleNamespace] = []

    def build(**overrides) -> SimpleNamespace:
        base_url = overrides.pop("base_url", "http://testserver")
        settings = _base_settings(account_db, smtp_server, tmp_path, **overrides)
        app = create_app(settings)
        client = TestClient(app, base_url=base_url)
        ctx = SimpleNamespace(
            app=app,
            client=client,
            settings=settings,
            smtp=smtp_server.handler,
            tmp_path=tmp_path,
        )
        created.append(ctx)
        return ctx

    yield build
    for ctx in created:
        ctx.client.close()
        ctx.app.state.engine.dispose()


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}@financepix.com"


def _register_payload(
    email: str,
    *,
    password: str = STANDARD_PASSWORD,
    confirmation: str | None = None,
    name: str = "Usuario Teste",
    terms: bool = True,
    privacy: bool = True,
) -> dict:
    return {
        "name": name,
        "email": email,
        "password": password,
        "password_confirmation": password if confirmation is None else confirmation,
        "accept_terms": terms,
        "accept_privacy": privacy,
    }


def _body_text(raw: bytes) -> str:
    parsed = email.message_from_bytes(raw, policy=email.policy.default)
    body = parsed.get_body(preferencelist=("plain",))
    return body.get_content() if body is not None else ""


def _message_for(handler: _CaptureHandler, to_email: str) -> dict:
    for item in reversed(handler.snapshot()):
        parsed = email.message_from_bytes(item["raw"], policy=email.policy.default)
        recipients = [str(parsed["To"]).lower()] + [
            r.lower() for r in item["rcpt_tos"]
        ]
        if to_email.lower() in recipients:
            return {"parsed": parsed, "body": _body_text(item["raw"])}
    raise AssertionError(f"Nenhum e-mail SMTP capturado para {to_email}")


def _code_for(handler: _CaptureHandler, to_email: str) -> str:
    message = _message_for(handler, to_email)
    match = re.search(r"\b(\d{6})\b", message["body"])
    assert match, f"Código de 6 dígitos ausente no e-mail: {message['body']!r}"
    return match.group(1)


def _reset_token_for(handler: _CaptureHandler, to_email: str) -> str:
    message = _message_for(handler, to_email)
    match = re.search(r"token=([A-Za-z0-9_%\-]+)", message["body"])
    assert match, f"Token de reset ausente no e-mail: {message['body']!r}"
    return unquote(match.group(1))


def _login(client, email: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _register_verify(ctx, email: str, password: str = STANDARD_PASSWORD) -> dict:
    response = ctx.client.post(
        "/api/v1/auth/register", json=_register_payload(email, password=password)
    )
    assert response.status_code == 201, response.text
    code = _code_for(ctx.smtp, email)
    verified = ctx.client.post(
        "/api/v1/auth/verify-email", json={"email": email, "code": code}
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["user"]["account_status"] == "active"
    return verified.json()["user"]


def _admin_login(ctx) -> tuple[dict, AppUser]:
    with ctx.app.state.session_factory() as db:
        admin = db.scalar(select(AppUser).where(AppUser.role == "admin").limit(1))
        assert admin is not None
        email_addr = admin.email
    tokens = _login(ctx.client, email_addr, STANDARD_PASSWORD)
    assert tokens["user"]["role"] == "admin"
    return {"Authorization": f"Bearer {tokens['access_token']}"}, admin


def test_01_cadastro_conciliado_primeiro_admin_e_smtp_real(account_ctx) -> None:
    ctx = account_ctx()
    client = ctx.client

    # Validações de cadastro no backend.
    bad_terms = client.post(
        "/api/v1/auth/register",
        json=_register_payload(_unique("no-terms"), privacy=False),
    )
    assert bad_terms.status_code == 400
    assert bad_terms.json()["error"]["code"] == "TERMS_NOT_ACCEPTED"

    mismatch = client.post(
        "/api/v1/auth/register",
        json=_register_payload(_unique("mismatch"), confirmation="OutraSenha!123"),
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "PASSWORD_MISMATCH"

    weak = client.post(
        "/api/v1/auth/register",
        json=_register_payload(_unique("weak"), password="abcdefghij"),
    )
    assert weak.status_code == 400
    assert weak.json()["error"]["code"] == "WEAK_PASSWORD"

    invalid_email = client.post(
        "/api/v1/auth/register",
        json=_register_payload("email-invalido"),
    )
    assert invalid_email.status_code == 422

    assert ctx.smtp.snapshot() == []
    with ctx.app.state.session_factory() as db:
        assert db.scalar(select(AppUser).limit(1)) is None

    # Cadastros simultâneos (threads, sessões PostgreSQL distintas).
    email_a = _unique("race-a")
    email_b = _unique("race-b")
    service = AuthService(ctx.settings)
    barrier = threading.Barrier(2)
    results: list = [None, None]
    errors: list[BaseException] = []

    def register_worker(index: int, email_addr: str) -> None:
        try:
            barrier.wait(timeout=10)
            with ctx.app.state.session_factory() as db:
                results[index] = service.register(
                    db,
                    name=f"Race {index}",
                    email=email_addr,
                    password=STANDARD_PASSWORD,
                    password_confirmation=STANDARD_PASSWORD,
                    accept_terms=True,
                    accept_privacy=True,
                    ip_address="127.0.0.1",
                    user_agent="pytest-race-register",
                )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(register_worker, 0, email_a),
            pool.submit(register_worker, 1, email_b),
        ]
        for future in futures:
            future.result(timeout=30)
    assert not errors, errors
    assert all(result is not None for result in results)
    assert len(ctx.smtp.snapshot()) == 2

    with ctx.app.state.session_factory() as db:
        users = db.scalars(
            select(AppUser).where(AppUser.email.in_([email_a, email_b]))
        ).all()
        assert len(users) == 2
        assert all(user.email_verified_at is None for user in users)
        assert all(not user.is_active for user in users)
        assert all(user.role == "viewer" for user in users)
        assert db.scalar(select(AppUser).where(AppUser.role == "admin")) is None
        codes = db.scalars(select(EmailVerificationCode)).all()
        assert len(codes) == 2
        for code_row in codes:
            assert len(code_row.code_hash) == 64
            assert code_row.used_at is None
            assert code_row.attempts == 0
        assert all(
            user.password_hash.startswith("$argon2id$") for user in users
        )

    raw_code_a = _code_for(ctx.smtp, email_a)
    raw_code_b = _code_for(ctx.smtp, email_b)
    for result, code in zip(results, (raw_code_a, raw_code_b), strict=True):
        serialized = result.model_dump_json()
        assert code not in serialized
        with ctx.app.state.session_factory() as db:
            assert all(
                row.code_hash != code
                and code not in row.code_hash
                for row in db.scalars(select(EmailVerificationCode)).all()
            )

    # Conta não pode autenticar antes da confirmação.
    before_verify = client.post(
        "/api/v1/auth/login",
        json={"email": email_a, "password": STANDARD_PASSWORD},
    )
    assert before_verify.status_code == 401
    assert before_verify.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Verificações simultâneas: exatamente um primeiro admin, atomicamente.
    verify_barrier = threading.Barrier(2)
    verify_results: list = [None, None]
    verify_errors: list[BaseException] = []

    def verify_worker(index: int, email_addr: str, code: str) -> None:
        try:
            verify_barrier.wait(timeout=10)
            with ctx.app.state.session_factory() as db:
                verify_results[index] = AuthService(ctx.settings).verify_email(
                    db,
                    email=email_addr,
                    code=code,
                    ip_address="127.0.0.1",
                    user_agent="pytest-race-verify",
                )
        except BaseException as exc:  # noqa: BLE001
            verify_errors.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(verify_worker, 0, email_a, raw_code_a),
            pool.submit(verify_worker, 1, email_b, raw_code_b),
        ]
        for future in futures:
            future.result(timeout=30)
    assert not verify_errors, verify_errors
    assert all(item is not None for item in verify_results)

    with ctx.app.state.session_factory() as db:
        users = db.scalars(
            select(AppUser).where(AppUser.email.in_([email_a, email_b]))
        ).all()
        roles = sorted(user.role for user in users)
        assert roles == ["admin", "viewer"]
        assert all(user.is_active for user in users)
        assert all(user.email_verified_at is not None for user in users)
        admins = db.scalars(select(AppUser).where(AppUser.role == "admin")).all()
        assert len(admins) == 1
        codes = db.scalars(select(EmailVerificationCode)).all()
        assert all(row.used_at is not None for row in codes)
        audits = db.scalars(
            select(AuditLog).where(AuditLog.action == "auth.email_verified")
        ).all()
        promoted = [row.metadata_["first_admin_promoted"] for row in audits]
        assert sorted(promoted) == [False, True]

    # Código é de uso único.
    reused = client.post(
        "/api/v1/auth/verify-email", json={"email": email_a, "code": raw_code_a}
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "INVALID_VERIFICATION_CODE"

    admin_email = next(
        item[0].email for item in verify_results if item[0].role == "admin"
    )
    viewer_email = next(
        item[0].email for item in verify_results if item[0].role == "viewer"
    )
    admin_tokens = _login(client, admin_email, STANDARD_PASSWORD)
    assert admin_tokens["user"]["role"] == "admin"
    viewer_tokens = _login(client, viewer_email, STANDARD_PASSWORD)
    assert viewer_tokens["user"]["role"] == "viewer"
    admin_headers = {"Authorization": f"Bearer {admin_tokens['access_token']}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_tokens['access_token']}"}
    assert client.get("/api/v1/users", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/users", headers=viewer_headers).status_code == 403

    # Cadastros simultâneos com o mesmo e-mail: um único usuário e um único envio.
    same_email = _unique("same-email")
    same_barrier = threading.Barrier(2)
    same_results: list = [None, None]
    same_errors: list[BaseException] = []

    def same_register_worker(index: int) -> None:
        try:
            same_barrier.wait(timeout=10)
            with ctx.app.state.session_factory() as db:
                same_results[index] = AuthService(ctx.settings).register(
                    db,
                    name=f"Same {index}",
                    email=same_email,
                    password=STANDARD_PASSWORD,
                    password_confirmation=STANDARD_PASSWORD,
                    accept_terms=True,
                    accept_privacy=True,
                    ip_address="127.0.0.1",
                    user_agent="pytest-same-email",
                )
        except BaseException as exc:  # noqa: BLE001
            same_errors.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(same_register_worker, 0), pool.submit(same_register_worker, 1)]
        for future in futures:
            future.result(timeout=30)
    assert not same_errors, same_errors
    assert all(item is not None for item in same_results)
    with ctx.app.state.session_factory() as db:
        same_rows = db.scalars(
            select(AppUser).where(AppUser.email == same_email)
        ).all()
        assert len(same_rows) == 1
        assert same_rows[0].role == "viewer"
    assert len(ctx.smtp.snapshot()) == 3


def test_02_codigos_incorretos_expirados_reenvio_e_limites(account_ctx) -> None:
    ctx = account_ctx(
        email_code_max_attempts=3,
        email_code_resend_cooldown_seconds=0,
        email_code_max_resends_per_hour=100,
    )
    client = ctx.client

    email_attempts = _unique("attempts")
    register = client.post(
        "/api/v1/auth/register", json=_register_payload(email_attempts)
    )
    assert register.status_code == 201, register.text
    good_code = _code_for(ctx.smtp, email_attempts)
    wrong_code = f"{(int(good_code) + 1) % 1_000_000:06d}"

    for attempt in range(1, 4):
        response = client.post(
            "/api/v1/auth/verify-email",
            json={"email": email_attempts, "code": wrong_code},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_VERIFICATION_CODE"
        with ctx.app.state.session_factory() as db:
            row = db.scalar(
                select(EmailVerificationCode)
                .where(
                    EmailVerificationCode.user_id
                    == select(AppUser.id)
                    .where(AppUser.email == email_attempts)
                    .scalar_subquery()
                )
                .order_by(EmailVerificationCode.created_at.desc())
            )
            assert row is not None
            assert row.attempts == attempt

    # Após o limite de tentativas, o código correto também é rejeitado.
    blocked_correct = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email_attempts, "code": good_code},
    )
    assert blocked_correct.status_code == 400
    assert blocked_correct.json()["error"]["code"] == "INVALID_VERIFICATION_CODE"
    with ctx.app.state.session_factory() as db:
        user = db.scalar(select(AppUser).where(AppUser.email == email_attempts))
        assert user is not None and user.email_verified_at is None

    # Reenvio invalida o código anterior e gera outro código por SMTP real.
    messages_before = len(ctx.smtp.snapshot())
    resent = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": email_attempts},
    )
    assert resent.status_code == 202, resent.text
    assert len(ctx.smtp.snapshot()) == messages_before + 1
    new_code = _code_for(ctx.smtp, email_attempts)
    assert new_code != good_code
    with ctx.app.state.session_factory() as db:
        rows = db.scalars(
            select(EmailVerificationCode)
            .join(AppUser, AppUser.id == EmailVerificationCode.user_id)
            .where(AppUser.email == email_attempts)
            .order_by(EmailVerificationCode.created_at.asc())
        ).all()
        assert len(rows) == 2
        assert rows[0].used_at is not None
        assert rows[1].used_at is None
        assert rows[1].code_hash != new_code

    old_after_resend = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email_attempts, "code": good_code},
    )
    assert old_after_resend.status_code == 400

    verified = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email_attempts, "code": new_code},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["user"]["role"] == "viewer"

    reused = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email_attempts, "code": new_code},
    )
    assert reused.status_code == 400

    # Código expirado.
    email_expired = _unique("expired")
    assert (
        client.post(
            "/api/v1/auth/register", json=_register_payload(email_expired)
        ).status_code
        == 201
    )
    expired_code = _code_for(ctx.smtp, email_expired)
    with ctx.app.state.session_factory() as db:
        row = db.scalar(
            select(EmailVerificationCode)
            .join(AppUser, AppUser.id == EmailVerificationCode.user_id)
            .where(AppUser.email == email_expired)
            .order_by(EmailVerificationCode.created_at.desc())
        )
        assert row is not None
        row.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    expired_response = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email_expired, "code": expired_code},
    )
    assert expired_response.status_code == 400
    assert expired_response.json()["error"]["code"] == "INVALID_VERIFICATION_CODE"

    # E-mail inexistente recebe a mesma resposta genérica.
    unknown = client.post(
        "/api/v1/auth/verify-email",
        json={"email": _unique("ghost"), "code": "123456"},
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "INVALID_VERIFICATION_CODE"

    # Reenvio: cooldown de frequência.
    cooldown_ctx = account_ctx(email_code_resend_cooldown_seconds=60)
    email_cool = _unique("cooldown")
    assert (
        cooldown_ctx.client.post(
            "/api/v1/auth/register", json=_register_payload(email_cool)
        ).status_code
        == 201
    )
    first_resend = cooldown_ctx.client.post(
        "/api/v1/auth/resend-verification", json={"email": email_cool}
    )
    assert first_resend.status_code == 202
    second_resend = cooldown_ctx.client.post(
        "/api/v1/auth/resend-verification", json={"email": email_cool}
    )
    assert second_resend.status_code == 429
    assert second_resend.json()["error"]["code"] == "RESEND_TOO_SOON"
    assert int(second_resend.headers["retry-after"]) >= 1

    # Reenvio: limite por hora.
    hourly_ctx = account_ctx(
        email_code_resend_cooldown_seconds=0,
        email_code_max_resends_per_hour=2,
    )
    email_hourly = _unique("hourly")
    assert (
        hourly_ctx.client.post(
            "/api/v1/auth/register", json=_register_payload(email_hourly)
        ).status_code
        == 201
    )
    assert (
        hourly_ctx.client.post(
            "/api/v1/auth/resend-verification", json={"email": email_hourly}
        ).status_code
        == 202
    )
    assert (
        hourly_ctx.client.post(
            "/api/v1/auth/resend-verification", json={"email": email_hourly}
        ).status_code
        == 202
    )
    third = hourly_ctx.client.post(
        "/api/v1/auth/resend-verification", json={"email": email_hourly}
    )
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "RESEND_RATE_LIMITED"


def test_03_forca_bruta_erros_genericos_e_admin_usuarios(account_ctx) -> None:
    ctx = account_ctx()
    client = ctx.client

    generic_user_email = _unique("generic")
    _register_verify(ctx, generic_user_email)
    client.cookies.clear()

    wrong_unknown = client.post(
        "/api/v1/auth/login",
        json={"email": _unique("unknown"), "password": "WrongPass!12345"},
    )
    wrong_known = client.post(
        "/api/v1/auth/login",
        json={"email": generic_user_email, "password": "WrongPass!12345"},
    )
    assert wrong_unknown.status_code == wrong_known.status_code == 401
    assert wrong_unknown.json() == wrong_known.json()
    assert wrong_unknown.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Recuperação: mesma resposta para e-mail existente e inexistente.
    forgot_unknown = client.post(
        "/api/v1/auth/forgot-password", json={"email": _unique("unknown-forgot")}
    )
    forgot_existing = client.post(
        "/api/v1/auth/forgot-password", json={"email": generic_user_email}
    )
    assert forgot_unknown.status_code == forgot_existing.status_code == 202
    assert forgot_unknown.json() == forgot_existing.json()
    assert _reset_token_for(ctx.smtp, generic_user_email)

    # Brute force em conta existente: bloqueio persistente e rate limit.
    brute_email = _unique("brute")
    _register_verify(ctx, brute_email)
    client.cookies.clear()
    for attempt in range(1, ctx.settings.login_max_attempts + 1):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": brute_email, "password": f"Errada!{attempt}999"},
        )
        assert response.status_code == 401, (attempt, response.text)
    limited = client.post(
        "/api/v1/auth/login",
        json={"email": brute_email, "password": STANDARD_PASSWORD},
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"
    with ctx.app.state.session_factory() as db:
        brute = db.scalar(select(AppUser).where(AppUser.email == brute_email))
        assert brute is not None
        assert brute.failed_login_attempts == ctx.settings.login_max_attempts
        assert brute.locked_until is not None

    # Rate limit por IP em app novo.
    ip_ctx = account_ctx(login_rate_limit_per_ip=2)
    assert (
        ip_ctx.client.post(
            "/api/v1/auth/login",
            json={"email": _unique("ip1"), "password": "WrongPass!12345"},
        ).status_code
        == 401
    )
    assert (
        ip_ctx.client.post(
            "/api/v1/auth/login",
            json={"email": _unique("ip2"), "password": "WrongPass!12345"},
        ).status_code
        == 401
    )
    ip_limited = ip_ctx.client.post(
        "/api/v1/auth/login",
        json={"email": _unique("ip3"), "password": "WrongPass!12345"},
    )
    assert ip_limited.status_code == 429
    assert ip_limited.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"

    # Administração de usuários.
    admin_headers, admin = _admin_login(ctx)
    management_email = _unique("managed")
    _register_verify(ctx, management_email)
    managed_tokens = _login(client, management_email, STANDARD_PASSWORD)
    managed_headers = {"Authorization": f"Bearer {managed_tokens['access_token']}"}
    with ctx.app.state.session_factory() as db:
        managed = db.scalar(select(AppUser).where(AppUser.email == management_email))
        assert managed is not None
        managed_id = str(managed.id)

    listed = client.get("/api/v1/users", headers=admin_headers)
    assert listed.status_code == 200
    listed_emails = {item["email"]: item for item in listed.json()}
    assert management_email in listed_emails
    assert listed_emails[management_email]["account_status"] == "active"
    assert listed_emails[management_email]["active_sessions"] >= 1

    assert client.get("/api/v1/users", headers=managed_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/users/{managed_id}/role",
            headers=managed_headers,
            json={"role": "operator"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/users/{managed_id}/block",
            headers=managed_headers,
            json={"reason": "auto"},
        ).status_code
        == 403
    )

    role_changed = client.patch(
        f"/api/v1/users/{managed_id}/role",
        headers=admin_headers,
        json={"role": "operator"},
    )
    assert role_changed.status_code == 200, role_changed.text
    assert role_changed.json()["role"] == "operator"

    # Promoção administrativa explícita para admin e proteção do último admin.
    promoted = client.patch(
        f"/api/v1/users/{managed_id}/role",
        headers=admin_headers,
        json={"role": "admin"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"
    asserted = client.get("/api/v1/users", headers=managed_headers)
    assert asserted.status_code == 200
    demoted = client.patch(
        f"/api/v1/users/{managed_id}/role",
        headers=admin_headers,
        json={"role": "operator"},
    )
    assert demoted.status_code == 200
    last_admin = client.patch(
        f"/api/v1/users/{admin.id}/role",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert last_admin.status_code == 409
    assert last_admin.json()["error"]["code"] == "LAST_ADMIN_PROTECTED"

    self_block = client.post(
        f"/api/v1/users/{admin.id}/block", headers=admin_headers
    )
    assert self_block.status_code == 400
    assert self_block.json()["error"]["code"] == "CANNOT_BLOCK_SELF"

    blocked = client.post(
        f"/api/v1/users/{managed_id}/block",
        headers=admin_headers,
        json={"reason": "teste administrativo"},
    )
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["is_blocked"] is True
    assert blocked.json()["account_status"] == "blocked"
    assert blocked.json()["active_sessions"] == 0
    after_block = client.get("/api/v1/auth/me", headers=managed_headers)
    assert after_block.status_code == 401
    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": management_email, "password": STANDARD_PASSWORD},
    )
    assert blocked_login.status_code == 401
    assert blocked_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    unblocked = client.post(
        f"/api/v1/users/{managed_id}/unblock", headers=admin_headers
    )
    assert unblocked.status_code == 200
    assert unblocked.json()["is_blocked"] is False
    assert unblocked.json()["account_status"] == "active"
    relogin = _login(client, management_email, STANDARD_PASSWORD)
    new_headers = {"Authorization": f"Bearer {relogin['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=new_headers).status_code == 200

    revoke = client.post(
        f"/api/v1/users/{managed_id}/revoke-sessions", headers=admin_headers
    )
    assert revoke.status_code == 200
    assert revoke.json()["revoked_count"] >= 1
    assert (
        client.get("/api/v1/auth/me", headers=new_headers).json()["error"]["code"]
        == "SESSION_REVOKED"
    )

    detail = client.get(f"/api/v1/users/{managed_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["account_status"] == "active"
    history = client.get(f"/api/v1/users/{managed_id}/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    actions = {event["action"] for event in history.json()["events"]}
    assert {"auth.login", "user.role_changed", "user.blocked", "user.unblocked"} <= actions
    history_text = history.text
    assert STANDARD_PASSWORD not in history_text
    assert "Bearer " not in history_text

    with ctx.app.state.session_factory() as db:
        logs = db.scalars(select(AuditLog)).all()
        serialized = " ".join(
            f"{row.action} {row.actor_email} {row.metadata_}" for row in logs
        )
        assert STANDARD_PASSWORD not in serialized
        assert "Errada!" not in serialized


def test_04_recuperacao_redefinicao_e_alteracao_de_senha(account_ctx) -> None:
    ctx = account_ctx()
    client = ctx.client
    email_addr = _unique("reset")
    _register_verify(ctx, email_addr)
    old_tokens = _login(client, email_addr, STANDARD_PASSWORD)
    old_headers = {"Authorization": f"Bearer {old_tokens['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200

    requested = client.post(
        "/api/v1/auth/forgot-password", json={"email": email_addr}
    )
    assert requested.status_code == 202
    token = _reset_token_for(ctx.smtp, email_addr)
    reset_message = _message_for(ctx.smtp, email_addr)
    assert "/reset-password" in reset_message["body"]
    assert token not in requested.text
    with ctx.app.state.session_factory() as db:
        row = db.scalar(
            select(PasswordResetToken)
            .join(AppUser, AppUser.id == PasswordResetToken.user_id)
            .where(AppUser.email == email_addr)
        )
        assert row is not None
        assert row.token_hash != token
        assert len(row.token_hash) == 64
        assert row.used_at is None
        assert row.expires_at > utcnow()

    invalid = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": "x" * 40,
            "password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_RESET_TOKEN"

    weak = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "password": "abcdefghij",
            "password_confirmation": "abcdefghij",
        },
    )
    assert weak.status_code == 400
    assert weak.json()["error"]["code"] == "WEAK_PASSWORD"

    mismatch = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "password": NEW_PASSWORD,
            "password_confirmation": "OutraSenha!12345",
        },
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "PASSWORD_MISMATCH"

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "password": NEW_PASSWORD,
            "password_confirmation": NEW_PASSWORD,
        },
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["ok"] is True
    assert token not in reset.text

    old_password_login = client.post(
        "/api/v1/auth/login",
        json={"email": email_addr, "password": STANDARD_PASSWORD},
    )
    assert old_password_login.status_code == 401
    revoked = client.get("/api/v1/auth/me", headers=old_headers)
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "SESSION_REVOKED"
    reused = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token,
            "password": "AnotherPass!12345",
            "password_confirmation": "AnotherPass!12345",
        },
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "INVALID_RESET_TOKEN"
    new_login = _login(client, email_addr, NEW_PASSWORD)
    new_headers = {"Authorization": f"Bearer {new_login['access_token']}"}

    # Token expirado.
    second_request = client.post(
        "/api/v1/auth/forgot-password", json={"email": email_addr}
    )
    assert second_request.status_code == 202
    expired_token = _reset_token_for(ctx.smtp, email_addr)
    with ctx.app.state.session_factory() as db:
        row = db.scalar(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == hash_refresh_token(expired_token))
        )
        assert row is not None
        row.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    expired = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": expired_token,
            "password": "ExpiredPass!12345",
            "password_confirmation": "ExpiredPass!12345",
        },
    )
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "INVALID_RESET_TOKEN"

    # Alteração de senha autenticada revoga sessões.
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=new_headers,
        json={
            "current_password": NEW_PASSWORD,
            "new_password": "ChangedPass!24680",
            "new_password_confirmation": "ChangedPass!24680",
        },
    )
    assert changed.status_code == 200, changed.text
    assert client.get("/api/v1/auth/me", headers=new_headers).status_code == 401
    _login(client, email_addr, "ChangedPass!24680")

    with ctx.app.state.session_factory() as db:
        logs = db.scalars(
            select(AuditLog).where(
                AuditLog.action.in_(
                    ["auth.password_reset_requested", "auth.password_reset", "auth.password_changed"]
                )
            )
        ).all()
        actions = {row.action for row in logs}
        assert {"auth.password_reset_requested", "auth.password_reset", "auth.password_changed"} <= actions
        serialized = " ".join(f"{row.action} {row.metadata_}" for row in logs)
        for secret in (token, expired_token, NEW_PASSWORD, STANDARD_PASSWORD, "ChangedPass!24680"):
            assert secret not in serialized


def test_05_smtp_ausente_falha_e_outbox_seguro_dev(account_ctx, caplog) -> None:
    # Sem SMTP e sem outbox: falha clara, sem simular envio e sem criar usuário.
    unavailable = account_ctx(
        smtp_host=None,
        smtp_from_email=None,
        dev_email_outbox_enabled=False,
    )
    email_addr = _unique("no-smtp")
    response = unavailable.client.post(
        "/api/v1/auth/register", json=_register_payload(email_addr)
    )
    assert response.status_code == 503
    body = response.json()["error"]
    assert body["code"] == "EMAIL_VERIFICATION_UNAVAILABLE"
    assert "SMTP" in body["message"]
    assert unavailable.client.post(
        "/api/v1/auth/resend-verification", json={"email": email_addr}
    ).status_code == 503
    assert unavailable.client.post(
        "/api/v1/auth/forgot-password", json={"email": email_addr}
    ).status_code == 503
    with unavailable.app.state.session_factory() as db:
        assert db.scalar(
            select(AppUser).where(AppUser.email == email_addr)
        ) is None
    assert unavailable.smtp.snapshot() == []

    # SMTP configurado porém inalcançável: erro real, rollback e sem sucesso falso.
    unreachable = account_ctx(
        smtp_port=_free_port(),
        smtp_timeout_seconds=1,
    )
    fail_email = _unique("smtp-fail")
    failed = unreachable.client.post(
        "/api/v1/auth/register", json=_register_payload(fail_email)
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"
    with unreachable.app.state.session_factory() as db:
        assert db.scalar(
            select(AppUser).where(AppUser.email == fail_email)
        ) is None

    # Modo de desenvolvimento seguro: outbox local, claramente identificado.
    dev = account_ctx(
        smtp_host=None,
        smtp_from_email=None,
        dev_email_outbox_enabled=True,
        environment="development",
    )
    dev_email = _unique("dev-outbox")
    registered = dev.client.post(
        "/api/v1/auth/register", json=_register_payload(dev_email)
    )
    assert registered.status_code == 201, registered.text
    assert registered.json()["email_delivery"] == "dev_outbox"
    outbox = Path(dev.settings.storage_dir) / "outbox"
    files = list(outbox.glob("*.eml"))
    assert files, "E-mail de desenvolvimento não foi gravado no outbox"
    raw = files[-1].read_bytes()
    body_text = _body_text(raw)
    code = re.search(r"\b(\d{6})\b", body_text)
    assert code is not None
    raw_code = code.group(1)
    assert raw_code not in registered.text
    assert raw_code not in caplog.text
    with dev.app.state.session_factory() as db:
        code_row = db.scalar(
            select(EmailVerificationCode)
            .join(AppUser, AppUser.id == EmailVerificationCode.user_id)
            .where(AppUser.email == dev_email)
        )
        assert code_row is not None
        assert code_row.code_hash != raw_code
    verified = dev.client.post(
        "/api/v1/auth/verify-email",
        json={"email": dev_email, "code": raw_code},
    )
    assert verified.status_code == 200, verified.text
    assert raw_code not in caplog.text

    # Em produção o outbox de desenvolvimento é proibido; nunca simula envio.
    production = account_ctx(
        smtp_host=None,
        smtp_from_email=None,
        dev_email_outbox_enabled=True,
        environment="production",
        storage_dir=str(dev.tmp_path / "production-uploads"),
    )
    prod_email = _unique("prod-outbox")
    prod_response = production.client.post(
        "/api/v1/auth/register", json=_register_payload(prod_email)
    )
    assert prod_response.status_code == 503
    assert prod_response.json()["error"]["code"] == "EMAIL_VERIFICATION_UNAVAILABLE"
    prod_outbox = Path(production.settings.storage_dir) / "outbox"
    assert not prod_outbox.exists() or not list(prod_outbox.glob("*.eml"))
    with production.app.state.session_factory() as db:
        assert db.scalar(
            select(AppUser).where(AppUser.email == prod_email)
        ) is None


def test_06_cookies_httponly_csrf_refresh_e_bearer(account_ctx) -> None:
    ctx = account_ctx(cookie_secure=True, base_url="https://testserver")
    client = ctx.client
    email_addr = _unique("cookies")
    _register_verify(ctx, email_addr)
    client.cookies.clear()

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": email_addr, "password": STANDARD_PASSWORD},
    )
    assert login_response.status_code == 200, login_response.text
    tokens = login_response.json()
    assert tokens["csrf_token"]
    set_cookies = login_response.headers.get_list("set-cookie")
    by_name = {item.split("=", 1)[0]: item for item in set_cookies}
    assert {"finance_access_token", "finance_refresh_token", "finance_csrf_token"} <= set(by_name)
    lower = {name: value.lower() for name, value in by_name.items()}
    assert "httponly" in lower["finance_access_token"]
    assert "secure" in lower["finance_access_token"]
    assert "samesite=lax" in lower["finance_access_token"]
    assert "httponly" in lower["finance_refresh_token"]
    assert "secure" in lower["finance_refresh_token"]
    assert "samesite=strict" in lower["finance_refresh_token"]
    assert "httponly" not in lower["finance_csrf_token"]
    assert "secure" in lower["finance_csrf_token"]
    assert client.cookies.get("finance_csrf_token") == tokens["csrf_token"]
    assert tokens["access_token"] not in (client.cookies.get("finance_csrf_token") or "")

    with ctx.app.state.session_factory() as db:
        session = db.scalar(
            select(UserSession)
            .join(AppUser, AppUser.id == UserSession.user_id)
            .where(AppUser.email == email_addr)
            .order_by(UserSession.created_at.desc())
        )
        assert session is not None
        assert session.csrf_token_hash != tokens["csrf_token"]
        assert len(session.csrf_token_hash or "") == 64

    # Autenticação por cookie sem header Authorization.
    me_cookie = client.get("/api/v1/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["email"] == email_addr

    no_csrf_logout = client.post("/api/v1/auth/logout")
    assert no_csrf_logout.status_code == 403
    assert no_csrf_logout.json()["error"]["code"] == "CSRF_INVALID"
    assert client.get("/api/v1/auth/me").status_code == 200

    csrf_token = client.cookies.get("finance_csrf_token")
    logout = client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_token}
    )
    assert logout.status_code == 200, logout.text
    assert client.get("/api/v1/auth/me").status_code == 401

    # Refresh por cookie exige CSRF e rotaciona tokens/cookies.
    second_login = client.post(
        "/api/v1/auth/login",
        json={"email": email_addr, "password": STANDARD_PASSWORD},
    )
    assert second_login.status_code == 200
    csrf_token = client.cookies.get("finance_csrf_token")
    old_refresh = client.cookies.get("finance_refresh_token")
    assert old_refresh
    refresh_no_csrf = client.post("/api/v1/auth/refresh")
    assert refresh_no_csrf.status_code == 403
    assert refresh_no_csrf.json()["error"]["code"] == "CSRF_INVALID"
    refreshed = client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_token}
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["csrf_token"] != csrf_token
    assert client.cookies.get("finance_refresh_token") != old_refresh
    assert client.get("/api/v1/auth/me").status_code == 200
    reuse_old = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": old_refresh}
    )
    assert reuse_old.status_code == 401

    # Fluxo Bearer (clientes API) permanece suportado, sem exigir CSRF.
    bearer_login = client.post(
        "/api/v1/auth/login",
        json={"email": email_addr, "password": STANDARD_PASSWORD},
    )
    assert bearer_login.status_code == 200
    bearer = bearer_login.json()
    headers = {"Authorization": f"Bearer {bearer['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    api_refresh = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": bearer["refresh_token"]}
    )
    assert api_refresh.status_code == 200
    new_headers = {
        "Authorization": f"Bearer {api_refresh.json()['access_token']}"
    }
    assert client.post("/api/v1/auth/logout", headers=new_headers).status_code == 200

    # Em produção, Secure é automático mesmo sem FINANCE_COOKIE_SECURE.
    production = account_ctx(environment="production", cookie_secure=None)
    assert production.settings.cookies_secure is True
    prod_login = production.client.post(
        "/api/v1/auth/login",
        json={"email": email_addr, "password": STANDARD_PASSWORD},
    )
    assert prod_login.status_code == 200, prod_login.text
    prod_cookies = prod_login.headers.get_list("set-cookie")
    assert all("secure" in item.lower() for item in prod_cookies)
