"""Testes obrigatórios da Ordem 014 — Restrição de Sistema para VIEWER no backend."""
from __future__ import annotations

from uuid import uuid4

from app.core.security import hash_password, utcnow
from app.models import AppUser


def _create_user_and_login(tx_app, role: str) -> dict[str, str]:
    email = f"o014-{role}-{uuid4().hex[:8]}@financeos.com"
    password = "User014!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User 014 {role}",
            password_hash=hash_password(password),
            role=role,
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.commit()
    resp = tx_app.client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_ordem014_system_status_restrito_a_admin(tx_app) -> None:
    """GET /api/v1/system/status permite apenas ADMIN; VIEWER e OPERATOR recebem 403; anônimo recebe 401."""
    client = tx_app.client

    # Anônimo (sem cookie/token) recebe 401
    client.cookies.clear()
    assert client.get("/api/v1/system/status").status_code == 401

    admin_headers = _create_user_and_login(tx_app, "admin")
    operator_headers = _create_user_and_login(tx_app, "operator")
    viewer_headers = _create_user_and_login(tx_app, "viewer")
    client.cookies.clear()
    assert client.get("/api/v1/system/status", headers=viewer_headers).status_code == 403
    assert client.get("/api/v1/system/status", headers=operator_headers).status_code == 403

    ok = client.get("/api/v1/system/status", headers=admin_headers)
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "ok"
