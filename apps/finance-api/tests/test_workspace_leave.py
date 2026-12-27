"""Testes automatizados para saída voluntária de workspace empresarial (POST /workspaces/current/leave)."""
from __future__ import annotations

import io
from uuid import UUID, uuid4

from PIL import Image
from sqlalchemy import select

from app.core.security import create_access_token, hash_password, utcnow
from app.models import (
    AppUser,
    AuditLog,
    Document,
    UserSession,
    Workspace,
    WorkspaceMember,
)
from app.services.ocr import OcrResult
from app.services.workspaces import WorkspaceService


def _make_png(color: tuple[int, int, int] = (240, 240, 250)) -> bytes:
    img = Image.new("RGB", (80, 40), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_user(tx_app, *, email: str, name: str) -> tuple[AppUser, str]:
    with tx_app.session_factory() as db:
        now = utcnow()
        user = AppUser(
            id=uuid4(),
            email=email,
            name=name,
            password_hash=hash_password("SenhaForte2026!"),
            role="viewer",
            is_active=True,
            email_verified_at=now,
            is_blocked=False,
        )
        session = UserSession(
            id=uuid4(),
            user_id=user.id,
            refresh_token_hash=uuid4().hex * 2,
            csrf_token_hash=uuid4().hex * 2,
            expires_at=now.replace(year=now.year + 1),
        )
        db.add(user)
        db.add(session)
        db.flush()
        WorkspaceService(tx_app.settings).ensure_personal_workspace(db, user)
        db.commit()
        token = create_access_token(
            user_id=str(user.id),
            role=user.role,
            session_id=str(session.id),
            settings=tx_app.settings,
        )
        db.refresh(user)
        return user, token


def _fake_ocr() -> OcrResult:
    return OcrResult(
        text="COMPROVANTE PIX R$ 200,00 27/12/2026 11:00",
        page_count=1,
        duration_ms=25,
        languages="por+eng",
        mean_confidence=0.9,
        page_confidences=[0.9],
        line_confidences=[],
        word_confidences=[],
        rotation_applied=[0],
    )


def test_membro_sai_voluntariamente_preserva_dados_auditoria_e_revoga_acesso(
    tx_app, monkeypatch
) -> None:
    monkeypatch.setattr(
        tx_app.app.state.document_service.ocr,
        "process_file",
        lambda path, mime: _fake_ocr(),
    )
    owner, tok_owner = _create_user(
        tx_app, email=f"dono_leave_{uuid4().hex[:8]}@financepix.com", name="Dono Grupo"
    )
    member1, tok_m1 = _create_user(
        tx_app, email=f"m1_leave_{uuid4().hex[:8]}@financepix.com", name="Membro Sai"
    )
    member2, tok_m2 = _create_user(
        tx_app, email=f"m2_leave_{uuid4().hex[:8]}@financepix.com", name="Membro Fica"
    )
    outsider, tok_out = _create_user(
        tx_app, email=f"out_leave_{uuid4().hex[:8]}@financepix.com", name="Terceiro"
    )

    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_m1 = {"Authorization": f"Bearer {tok_m1}"}
    h_m2 = {"Authorization": f"Bearer {tok_m2}"}
    h_out = {"Authorization": f"Bearer {tok_out}"}

    # 1. Cria grupo empresarial e adiciona member1 e member2
    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa Saida"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}
    code = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 5, "expires_minutes": 15},
        headers=h_owner_ws,
    ).json()["invite_code"]

    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": code},
            headers=h_m1,
        ).status_code
        == 200
    )
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": code},
            headers=h_m2,
        ).status_code
        == 200
    )

    h_m1_ws = {**h_m1, "X-Workspace-ID": ws_id}
    h_m2_ws = {**h_m2, "X-Workspace-ID": ws_id}
    h_out_ws = {**h_out, "X-Workspace-ID": ws_id}

    # Member1 envia um comprovante no workspace empresarial
    up = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h_m1_ws,
        files={"file": ("comprovante_empresa.png", _make_png(), "image/png")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # 2. Proprietário NÃO pode sair do grupo
    owner_leave = tx_app.client.post(
        "/api/v1/workspaces/current/leave", headers=h_owner_ws
    )
    assert owner_leave.status_code == 403
    assert owner_leave.json()["error"]["code"] == "OWNER_CANNOT_LEAVE"

    # 3. Usuário NÃO pode sair do workspace pessoal
    personal_m1 = next(
        w
        for w in tx_app.client.get("/api/v1/workspaces", headers=h_m1).json()
        if w["type"] == "personal"
    )
    personal_leave = tx_app.client.post(
        "/api/v1/workspaces/current/leave",
        headers={**h_m1, "X-Workspace-ID": personal_m1["id"]},
    )
    assert personal_leave.status_code == 400
    assert personal_leave.json()["error"]["code"] == "PERSONAL_WORKSPACE_CANNOT_LEAVE"

    # 4. Usuário de fora (terceiro) NÃO pode sair de workspace do qual não participa
    outsider_leave = tx_app.client.post(
        "/api/v1/workspaces/current/leave", headers=h_out_ws
    )
    assert outsider_leave.status_code == 403

    # 5. Member1 sai voluntariamente do grupo empresarial
    leave_resp = tx_app.client.post(
        "/api/v1/workspaces/current/leave", headers=h_m1_ws
    )
    assert leave_resp.status_code == 200, leave_resp.text
    leave_data = leave_resp.json()
    assert leave_data["workspace"]["id"] == personal_m1["id"]
    assert leave_data["workspace"]["type"] == "personal"
    assert "Empresa Saida" in leave_data["message"]

    # 6. Sessão antiga de Member1 NÃO consegue mais acessar o workspace empresarial
    assert tx_app.client.get("/api/v1/workspaces/current", headers=h_m1_ws).status_code == 403
    assert tx_app.client.get("/api/v1/documents", headers=h_m1_ws).status_code == 403
    assert tx_app.client.get("/api/v1/entries", headers=h_m1_ws).status_code == 403
    assert tx_app.client.post("/api/v1/workspaces/current/leave", headers=h_m1_ws).status_code == 403

    # 7. Demais membros (Dono e Member2) continuam acessando normalmente, e os dados foram preservados
    assert tx_app.client.get("/api/v1/documents", headers=h_owner_ws).status_code == 200
    m2_docs = tx_app.client.get("/api/v1/documents", headers=h_m2_ws)
    assert m2_docs.status_code == 200
    assert any(d["id"] == doc_id for d in m2_docs.json())

    # 8. Verificações diretas no banco: soft removal preservado, active_workspace_id atualizado, auditoria gravada
    with tx_app.session_factory() as db:
        m1_db = db.get(AppUser, member1.id)
        assert m1_db is not None
        assert str(m1_db.active_workspace_id) == personal_m1["id"]

        ws_db = db.get(Workspace, UUID(ws_id))
        assert ws_db is not None

        doc_db = db.get(Document, UUID(doc_id))
        assert doc_db is not None
        assert doc_db.deleted_at is None

        membership_db = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == UUID(ws_id),
                WorkspaceMember.user_id == member1.id,
            )
        )
        assert membership_db is not None
        assert membership_db.removed_at is not None

        audit_db = db.scalar(
            select(AuditLog).where(
                AuditLog.workspace_id == UUID(ws_id),
                AuditLog.action == "workspace.member.left",
                AuditLog.actor_user_id == member1.id,
            )
        )
        assert audit_db is not None
        assert audit_db.entity_type == "workspace_member"
        assert audit_db.entity_id == str(member1.id)
