"""Testes obrigatórios da Ordem 011 — Preferência de tema por usuário, nome de exibição e foto de perfil.

Executa contra PostgreSQL real:
- Alternância e persistência de tema claro/escuro por usuário após logout/login
- Isolamento de preferências de tema entre usuários diferentes
- Atualização de nome de exibição (ADMIN e VIEWER) preservando e-mail e papel
- Upload, visualização, substituição, remoção e validação de segurança da foto de perfil
"""
from __future__ import annotations

import io
from uuid import uuid4

from PIL import Image

from app.core.security import hash_password, utcnow
from app.models import AppUser


def _make_png(color: tuple[int, int, int] = (27, 42, 56)) -> bytes:
    img = Image.new("RGB", (120, 90), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_user_and_login(
    tx_app, role: str = "operator"
) -> tuple[dict[str, str], str, str]:
    email = f"o011-{role}-{uuid4().hex[:8]}@financeos.com"
    password = "User011!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"Usuario {role}",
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
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, email, password


def test_ordem011_tema_persistencia_e_isolamento_entre_usuarios(tx_app) -> None:
    """Tema escuro salvo para Usuário A persiste após novo login e não altera Usuário B."""
    client = tx_app.client
    headers_a, email_a, pass_a = _create_user_and_login(tx_app, role="operator")
    headers_b, _, _ = _create_user_and_login(tx_app, role="viewer")

    # Padrão inicial é light
    assert client.get("/api/v1/auth/me", headers=headers_a).json()["theme_preference"] == "light"
    assert client.get("/api/v1/auth/me", headers=headers_b).json()["theme_preference"] == "light"

    # Usuário A muda para dark
    upd = client.patch(
        "/api/v1/auth/me", headers=headers_a, json={"theme_preference": "dark"}
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["theme_preference"] == "dark"

    # Usuário B permanece em light (isolamento)
    assert client.get("/api/v1/auth/me", headers=headers_b).json()["theme_preference"] == "light"

    # Usuário A faz logout e login novamente -> continua em dark
    relogin = client.post(
        "/api/v1/auth/login", json={"email": email_a, "password": pass_a}
    )
    assert relogin.status_code == 200
    assert relogin.json()["user"]["theme_preference"] == "dark"


def test_ordem011_nome_exibicao_e_foto_perfil_upload_substituicao_remocao(tx_app) -> None:
    """Atualização de nome de exibição e ciclo completo de foto de perfil (upload, GET, substituição, remoção, validação)."""
    client = tx_app.client
    headers_viewer, email_v, _ = _create_user_and_login(tx_app, role="viewer")

    # Viewer pode atualizar seu próprio nome de exibição sem alterar e-mail ou papel
    upd = client.patch(
        "/api/v1/auth/me", headers=headers_viewer, json={"name": "Pedro Costa"}
    )
    assert upd.status_code == 200, upd.text
    body = upd.json()
    assert body["name"] == "Pedro Costa"
    assert body["email"] == email_v
    assert body["role"] == "viewer"

    # Sem foto inicialmente -> 404
    assert client.get("/api/v1/auth/me/avatar", headers=headers_viewer).status_code == 404

    # Arquivo inválido (não imagem) -> 400
    bad = client.post(
        "/api/v1/auth/me/avatar",
        headers=headers_viewer,
        files={"file": ("evil.png", b"nao e uma imagem valida", "image/png")},
    )
    assert bad.status_code == 400

    # Upload válido -> 200 e has_avatar = True
    up1 = client.post(
        "/api/v1/auth/me/avatar",
        headers=headers_viewer,
        files={"file": ("avatar1.png", _make_png((27, 42, 56)), "image/png")},
    )
    assert up1.status_code == 200, up1.text
    assert up1.json()["has_avatar"] is True

    get1 = client.get("/api/v1/auth/me/avatar", headers=headers_viewer)
    assert get1.status_code == 200
    assert get1.headers["content-type"] == "image/png"

    # Substituição por nova foto -> 200
    up2 = client.post(
        "/api/v1/auth/me/avatar",
        headers=headers_viewer,
        files={"file": ("avatar2.png", _make_png((22, 163, 106)), "image/png")},
    )
    assert up2.status_code == 200
    assert up2.json()["has_avatar"] is True

    # Remoção -> has_avatar = False e GET retorna 404
    rem = client.delete("/api/v1/auth/me/avatar", headers=headers_viewer)
    assert rem.status_code == 200
    assert rem.json()["has_avatar"] is False
    assert client.get("/api/v1/auth/me/avatar", headers=headers_viewer).status_code == 404
