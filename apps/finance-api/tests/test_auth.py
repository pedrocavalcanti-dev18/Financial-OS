from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.core.security import hash_password, utcnow, verify_password
from app.models import AppUser, AuditLog
from app.services.audit import record_audit
from app.services.auth import AuthService

ADMIN_EMAIL = "admin-order005@financepix.com"
ADMIN_PASSWORD = "AdminOrder005!StrongPass"


def _create_test_admin(tx_app) -> AppUser:
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=ADMIN_EMAIL,
            name="Admin Teste",
            password_hash=hash_password(ADMIN_PASSWORD),
            role="admin",
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        record_audit(
            db,
            action="user.created",
            actor_user_id=user.id,
            actor_email=user.email,
            entity_type="user",
            entity_id=str(user.id),
            metadata={"role": "admin", "source": "test_fixture"},
        )
        db.commit()
        db.refresh(user)
        return user


def _login(client, email: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_bootstrap_admin_argon2id_and_secure_rules(tx_app) -> None:
    service = AuthService(tx_app.settings)
    user = _create_test_admin(tx_app)
    assert user.role == "admin"
    assert user.password_hash.startswith("$argon2id$")
    assert ADMIN_PASSWORD not in user.password_hash
    assert verify_password(user.password_hash, ADMIN_PASSWORD)
    assert not verify_password(user.password_hash, "senha-errada")

    with tx_app.session_factory() as db:
        audit = db.scalars(
            select(AuditLog).where(AuditLog.action == "user.created")
        ).all()
        assert len(audit) >= 1

        existing_admin = db.scalar(
            select(AppUser).where(AppUser.role == "admin").limit(1)
        )
        assert existing_admin is not None
        same = service.bootstrap_admin(
            db,
            email=existing_admin.email,
            password=ADMIN_PASSWORD,
            name="Admin Teste",
        )
        assert same.id == existing_admin.id

        with pytest.raises(AppError) as conflict:
            service.bootstrap_admin(
                db,
                email="outro-admin-order005@financepix.com",
                password=ADMIN_PASSWORD,
                name="Outro",
            )
        assert conflict.value.status_code == 409
        assert conflict.value.code == "ADMIN_ALREADY_EXISTS"

        with pytest.raises(AppError) as weak:
            service.bootstrap_admin(
                db,
                email="curto-order005@financepix.com",
                password="curta",
                name="Curto",
            )
        assert weak.value.status_code == 400
        assert weak.value.code == "WEAK_ADMIN_PASSWORD"


def test_login_me_logout_refresh_permissions_and_audit(tx_app) -> None:
    client = tx_app.client
    _create_test_admin(tx_app)

    failed = client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": "senha-errada"},
    )
    assert failed.status_code == 401
    assert failed.json()["error"]["code"] == "INVALID_CREDENTIALS"

    admin_tokens = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert admin_tokens["token_type"] == "bearer"
    assert admin_tokens["expires_in"] == 1800
    assert admin_tokens["user"]["role"] == "admin"
    admin_access = admin_tokens["access_token"]
    admin_refresh = admin_tokens["refresh_token"]
    admin_headers = {"Authorization": f"Bearer {admin_access}"}

    # Cliente sem cookies para validar ausência de autenticação.
    anonymous = tx_app.app and __import__(
        "fastapi.testclient", fromlist=["TestClient"]
    ).TestClient(tx_app.app)
    try:
        assert anonymous.get("/api/v1/auth/me").status_code == 401
        assert (
            anonymous.get(
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer token.invalido"},
            ).status_code
            == 401
        )
    finally:
        anonymous.close()

    me = client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["email"] == ADMIN_EMAIL
    assert me.json()["role"] == "admin"

    operator = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "operator005@financepix.com",
            "password": "OperatorPass!123",
            "name": "Operador",
            "role": "operator",
        },
    )
    assert operator.status_code == 201, operator.text
    viewer = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "viewer005@financepix.com",
            "password": "ViewerPass!123",
            "name": "Visualizador",
            "role": "viewer",
        },
    )
    assert viewer.status_code == 201, viewer.text
    duplicate = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "operator005@financepix.com",
            "password": "OperatorPass!123",
            "name": "Duplicado",
            "role": "operator",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "USER_EMAIL_EXISTS"
    invalid_role = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "x-role@financepix.com",
            "password": "Xpass!12345",
            "name": "X",
            "role": "superadmin",
        },
    )
    assert invalid_role.status_code == 422

    with tx_app.session_factory() as db:
        operator_row = db.scalar(
            select(AppUser).where(AppUser.email == "operator005@financepix.com")
        )
        assert operator_row is not None
        assert operator_row.password_hash.startswith("$argon2id$")
        assert verify_password(operator_row.password_hash, "OperatorPass!123")

    operator_tokens = _login(client, "operator005@financepix.com", "OperatorPass!123")
    viewer_tokens = _login(client, "viewer005@financepix.com", "ViewerPass!123")
    operator_headers = {
        "Authorization": f"Bearer {operator_tokens['access_token']}"
    }
    viewer_headers = {"Authorization": f"Bearer {viewer_tokens['access_token']}"}

    assert client.get("/api/v1/users", headers=operator_headers).status_code == 403
    assert client.get("/api/v1/users", headers=viewer_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            headers=operator_headers,
            json={
                "email": "novo-order005@financepix.com",
                "password": "NovoPass!123",
                "name": "Novo",
                "role": "viewer",
            },
        ).status_code
        == 403
    )
    assert client.get("/api/v1/auth/me", headers=operator_headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=viewer_headers).status_code == 200
    users = client.get("/api/v1/users", headers=admin_headers)
    assert users.status_code == 200
    assert {u["email"] for u in users.json()} >= {
        ADMIN_EMAIL,
        "operator005@financepix.com",
        "viewer005@financepix.com",
    }

    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": admin_refresh}
    )
    assert refreshed.status_code == 200, refreshed.text
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != admin_refresh
    new_headers = {"Authorization": f"Bearer {new_tokens['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=new_headers).status_code == 200
    reused = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": admin_refresh}
    )
    assert reused.status_code == 401

    logout = client.post("/api/v1/auth/logout", headers=new_headers)
    assert logout.status_code == 200, logout.text
    assert logout.json()["ok"] is True
    revoked = client.get("/api/v1/auth/me", headers=new_headers)
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "SESSION_REVOKED"
    assert (
        client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": new_tokens["refresh_token"]},
        ).status_code
        == 401
    )

    with tx_app.session_factory() as db:
        audit_rows = db.scalars(select(AuditLog)).all()
        actions = {row.action for row in audit_rows}
        for expected in (
            "user.created",
            "auth.login_failed",
            "auth.login",
            "auth.refresh",
            "auth.logout",
        ):
            assert expected in actions, f"Auditoria sem {expected}: {actions}"
        serialized = " ".join(
            f"{row.action} {row.actor_email} {row.metadata_}"
            for row in audit_rows
        )
        for secret in (
            ADMIN_PASSWORD,
            admin_access,
            admin_refresh,
            new_tokens["access_token"],
        ):
            assert secret not in serialized
