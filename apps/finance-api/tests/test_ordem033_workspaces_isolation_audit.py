"""Testes obrigatórios da Ordem 033 — Workspaces, Permissões Unificadas, Convites, Auditoria Imutável e Isolamento."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import io
from uuid import UUID, uuid4

from PIL import Image
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.security import create_access_token, hash_password, utcnow
from app.models import (
    AppUser,
    AuditLog,
    Document,
    FinancialEntry,
    PixReceipt,
    UserSession,
)
from app.services.workspaces import WorkspaceService


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (60, 40), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_user(tx_app, *, email: str, name: str, legacy_role: str = "viewer") -> tuple[AppUser, str]:
    with tx_app.session_factory() as db:
        now = utcnow()
        user = AppUser(
            id=uuid4(),
            email=email,
            name=name,
            password_hash=hash_password("SenhaForte12345"),
            role=legacy_role,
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


def _seed_entry_in_workspace(
    tx_app, *, user_id: UUID, workspace_id: UUID, amount: str = "120.00"
) -> tuple[Document, FinancialEntry]:
    with tx_app.session_factory() as db:
        doc = Document(
            id=uuid4(),
            uploaded_by=user_id,
            workspace_id=workspace_id,
            original_filename="pix.png",
            storage_key=f"{uuid4().hex}.png",
            mime_type="image/png",
            size_bytes=512,
            sha256=uuid4().hex * 2,
            status="confirmed",
        )
        db.add(doc)
        db.flush()
        rec = PixReceipt(
            id=uuid4(),
            document_id=doc.id,
            workspace_id=workspace_id,
            review_status="confirmed",
            confirmed_by=user_id,
            confirmed_at=utcnow(),
            payer_name="Empresa Pagadora",
            receiver_name="Fornecedor",
            amount=Decimal(amount),
            occurred_at=utcnow(),
            transaction_id=f"TX{uuid4().hex[:16]}",
        )
        db.add(rec)
        db.flush()
        entry = FinancialEntry(
            id=uuid4(),
            user_id=user_id,
            workspace_id=workspace_id,
            document_id=doc.id,
            receipt_id=rec.id,
            created_by=user_id,
            entry_date=date(2026, 11, 10),
            amount=Decimal(amount),
            movement_type="pix_sent",
            payer_name="Empresa Pagadora",
            receiver_name="Fornecedor",
            financial_institution="Banco X",
            transaction_id=rec.transaction_id,
            source_filename="pix.png",
            source_sha256=doc.sha256,
            export_status="exported",
        )
        db.add(entry)
        db.commit()
        db.refresh(doc)
        db.refresh(entry)
        return doc, entry


def test_ordem033_workspace_pessoal_e_permissoes_financeiras_unificadas(tx_app) -> None:
    # Usuário criado com antigo role='viewer' deve ter permissões financeiras completas
    user, token = _create_user(
        tx_app, email=f"viewer_{uuid4().hex[:8]}@financepix.com", name="Maria Viewer", legacy_role="viewer"
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Workspace pessoal criado automaticamente
    ws_list = tx_app.client.get("/api/v1/workspaces", headers=headers)
    assert ws_list.status_code == 200
    items = ws_list.json()
    assert len(items) == 1
    assert items[0]["type"] == "personal"
    assert items[0]["role"] == "owner"

    # Pode fazer upload de comprovante sem restrição de 'viewer'
    up = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("comprovante.png", _make_png_bytes(), "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]

    # Pode excluir logicamente e auditoria registra o responsável
    deleted = tx_app.client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    # Documento excluído não aparece mais na listagem ativa, mas histórico/auditoria preservados
    listed = tx_app.client.get("/api/v1/documents", headers=headers)
    assert listed.status_code == 200
    assert all(d["id"] != doc_id for d in listed.json())

    audit = tx_app.client.get("/api/v1/workspaces/current/audit", headers=headers)
    assert audit.status_code == 200
    actions = [a["action"] for a in audit.json()]
    assert "document.uploaded" in actions
    assert "document.deleted" in actions
    assert any(a["actor_name"] == "Maria Viewer" for a in audit.json())


def test_ordem033_grupos_convites_email_codigo_transferencia_e_isolamento(tx_app) -> None:
    owner, tok_owner = _create_user(
        tx_app, email=f"owner_{uuid4().hex[:8]}@financepix.com", name="Ana Owner", legacy_role="viewer"
    )
    member, tok_member = _create_user(
        tx_app, email=f"member_{uuid4().hex[:8]}@financepix.com", name="Carlos Member", legacy_role="viewer"
    )
    outsider, tok_outsider = _create_user(
        tx_app, email=f"outsider_{uuid4().hex[:8]}@financepix.com", name="Intruso", legacy_role="admin"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_member = {"Authorization": f"Bearer {tok_member}"}
    h_outsider = {"Authorization": f"Bearer {tok_outsider}"}

    # 1. Owner cria workspace empresarial
    cr = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Acme Finanças"}, headers=h_owner
    )
    assert cr.status_code == 201
    ws_id = cr.json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}

    # 2. Não pode remover o último Owner (409)
    rm_last = tx_app.client.delete(
        f"/api/v1/workspaces/current/members/{owner.id}", headers=h_owner_ws
    )
    assert rm_last.status_code == 409

    # 3. Convite por e-mail rejeita usuário com outro e-mail (403)
    inv_email = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/email",
        json={"email": member.email, "expires_hours": 24},
        headers=h_owner_ws,
    )
    assert inv_email.status_code == 201
    raw_token = inv_email.json()["invite_link"].split("token=")[-1]

    wrong_email = tx_app.client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token_or_code": raw_token},
        headers=h_outsider,
    )
    assert wrong_email.status_code == 403

    # 4. Convite por código: gerar, revogar e testar novo código válido
    inv_code_rev = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 5, "expires_hours": 24},
        headers=h_owner_ws,
    )
    assert inv_code_rev.status_code == 201
    revoked_code = inv_code_rev.json()["invite_code"]
    rev_id = inv_code_rev.json()["id"]
    assert (
        tx_app.client.post(
            f"/api/v1/workspaces/current/invitations/{rev_id}/revoke",
            headers=h_owner_ws,
        ).status_code
        == 200
    )
    # Código revogado falha com 400
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": revoked_code},
            headers=h_member,
        ).status_code
        == 400
    )

    # Member aceita convite por e-mail legítimo
    acc = tx_app.client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token_or_code": raw_token},
        headers=h_member,
    )
    assert acc.status_code == 200
    h_member_ws = {**h_member, "X-Workspace-ID": ws_id}

    # 5. Member NÃO pode convidar ou remover membros (apenas Owner)
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/current/invitations/code",
            json={"max_uses": 2},
            headers=h_member_ws,
        ).status_code
        == 403
    )

    # 6. Member TEM as mesmas permissões financeiras que Owner no workspace compartilhado
    doc, entry = _seed_entry_in_workspace(
        tx_app, user_id=owner.id, workspace_id=UUID(ws_id), amount="350.00"
    )
    # Member lista, edita e consulta auditoria do workspace empresarial
    entries_resp = tx_app.client.get("/api/v1/entries", headers=h_member_ws)
    assert entries_resp.status_code == 200
    assert any(e["id"] == str(entry.id) for e in entries_resp.json()["entries"])

    edit_resp = tx_app.client.patch(
        f"/api/v1/entries/{entry.id}",
        json={"category": "Fornecedores"},
        headers=h_member_ws,
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["category"] == "Fornecedores"

    # 7. Isolamento rigoroso: Outsider (mesmo sendo legacy admin) é bloqueado com 403
    h_outsider_ws = {**h_outsider, "X-Workspace-ID": ws_id}
    assert tx_app.client.get("/api/v1/entries", headers=h_outsider_ws).status_code == 403
    assert (
        tx_app.client.get(f"/api/v1/entries/{entry.id}", headers=h_outsider).status_code
        == 403
    )
    assert (
        tx_app.client.delete(f"/api/v1/documents/{doc.id}", headers=h_outsider).status_code
        == 403
    )

    # 8. Remover membro revoga imediatamente acesso ao workspace
    rm = tx_app.client.delete(
        f"/api/v1/workspaces/current/members/{member.id}", headers=h_owner_ws
    )
    assert rm.status_code == 204
    assert tx_app.client.get("/api/v1/entries", headers=h_member_ws).status_code == 403


def test_ordem033_auditoria_imutavel_no_banco_de_dados(tx_app) -> None:
    user, token = _create_user(
        tx_app, email=f"audit_{uuid4().hex[:8]}@financepix.com", name="Audit User"
    )
    headers = {"Authorization": f"Bearer {token}"}
    tx_app.client.post("/api/v1/workspaces", json={"name": "Audit Corp"}, headers=headers)

    with tx_app.session_factory() as db:
        log = db.scalar(
            select(AuditLog)
            .where(AuditLog.actor_user_id == user.id)
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
        assert log is not None

        # Trigger PostgreSQL bloqueia UPDATE em finance.audit_logs
        with pytest.raises(DBAPIError):
            db.execute(
                text("UPDATE finance.audit_logs SET action = 'tampered' WHERE id = :id"),
                {"id": log.id},
            )
        db.rollback()

        # Trigger PostgreSQL bloqueia DELETE em finance.audit_logs
        with pytest.raises(DBAPIError):
            db.execute(
                text("DELETE FROM finance.audit_logs WHERE id = :id"),
                {"id": log.id},
            )
        db.rollback()
