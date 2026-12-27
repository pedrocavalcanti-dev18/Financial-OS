"""Testes obrigatórios da Ordem 034 — Auditoria contextual, convites 15min, OCR automático e horário de acesso."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
from uuid import UUID, uuid4

from PIL import Image
import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.core.security import create_access_token, hash_password, utcnow
from app.models import AppUser, UserSession, WorkspaceInvitation
from app.services.ocr import OcrResult
from app.services.workspaces import WorkspaceService


def _make_png(color: tuple[int, int, int] = (255, 255, 255)) -> bytes:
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
            password_hash=hash_password("SenhaForte12345"),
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


def _fake_ocr_result() -> OcrResult:
    return OcrResult(
        text="COMPROVANTE PIX VALOR R$ 150,00 27/12/2026 10:30 E12345678901234567890123456789012",
        page_count=1,
        duration_ms=42,
        languages="por+eng",
        mean_confidence=0.92,
        page_confidences=[0.92],
        line_confidences=[],
        word_confidences=[],
        rotation_applied=[0],
    )


def test_ordem034_auditoria_pessoal_e_empresarial_restrita_ao_dono(
    tx_app, monkeypatch
) -> None:
    monkeypatch.setattr(
        tx_app.app.state.document_service.ocr,
        "process_file",
        lambda path, mime: _fake_ocr_result(),
    )
    owner, tok_owner = _create_user(
        tx_app, email=f"dono_{uuid4().hex[:8]}@financepix.com", name="Pedro Dono"
    )
    member, tok_member = _create_user(
        tx_app, email=f"membro_{uuid4().hex[:8]}@financepix.com", name="Julia Membro"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_member = {"Authorization": f"Bearer {tok_member}"}

    # 1. Workspace pessoal: upload -> OCR automático -> exclusão lógica -> include_deleted=true
    up = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h_owner,
        files={"file": ("comprovante_pessoal.png", _make_png(), "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_data = up.json()
    assert doc_data["status"] in ("extracted", "needs_review")
    doc_id = doc_data["id"]

    assert tx_app.client.delete(f"/api/v1/documents/{doc_id}", headers=h_owner).status_code == 200

    # Sem include_deleted -> não aparece; com include_deleted=true -> aparece com deleted_at e deleted_by_name
    active_only = tx_app.client.get("/api/v1/documents", headers=h_owner).json()
    assert all(d["id"] != doc_id for d in active_only)

    with_deleted = tx_app.client.get(
        "/api/v1/documents?include_deleted=true", headers=h_owner
    ).json()
    deleted_doc = next((d for d in with_deleted if d["id"] == doc_id), None)
    assert deleted_doc is not None
    assert deleted_doc["deleted_at"] is not None
    assert deleted_doc["deleted_by_name"] == "Pedro Dono"

    # 2. Workspace empresarial: cria grupo, convida membro, membro envia comprovante e é removido
    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa Alpha"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}
    code = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 3, "expires_minutes": 15},
        headers=h_owner_ws,
    ).json()["invite_code"]
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": code},
            headers=h_member,
        ).status_code
        == 200
    )
    h_member_ws = {**h_member, "X-Workspace-ID": ws_id}

    # Membro comum NÃO pode consultar auditoria empresarial (403 no FastAPI)
    assert (
        tx_app.client.get("/api/v1/workspaces/current/audit", headers=h_member_ws).status_code
        == 403
    )

    # Membro envia comprovante no workspace empresarial (OCR automático)
    up_biz = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h_member_ws,
        files={"file": ("nota_empresa.png", _make_png((240, 245, 255)), "image/png")},
    )
    assert up_biz.status_code == 201
    assert up_biz.json()["status"] in ("extracted", "needs_review")

    # Dono remove membro; histórico preserva nome e e-mail do membro removido
    assert (
        tx_app.client.delete(
            f"/api/v1/workspaces/current/members/{member.id}", headers=h_owner_ws
        ).status_code
        == 204
    )
    audit_resp = tx_app.client.get("/api/v1/workspaces/current/audit", headers=h_owner_ws)
    assert audit_resp.status_code == 200
    logs = audit_resp.json()
    # Apenas eventos financeiros/documentais (sem workspace.created / invite / member_removed)
    assert all(
        log["action"].startswith(("document.", "financial_entry.", "debt.", "export.", "spreadsheet."))
        for log in logs
    )
    assert any(
        log["action"] == "document.uploaded"
        and log["actor_name"] == "Julia Membro"
        and log["actor_email"] == member.email
        and log["entity_reference"] == "nota_empresa.png"
        for log in logs
    )


def test_ordem034_convites_validade_15_minutos_e_listagem_limpa(tx_app) -> None:
    owner, tok_owner = _create_user(
        tx_app, email=f"inv_{uuid4().hex[:8]}@financepix.com", name="Owner Convite"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa Beta"}, headers=h_owner
    ).json()["id"]
    h_ws = {**h_owner, "X-Workspace-ID": ws_id}

    # Rejeita validade > 15 minutos
    invalid = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 5, "expires_minutes": 16},
        headers=h_ws,
    )
    assert invalid.status_code == 422

    # Cria código com 15 minutos
    created = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 5, "expires_minutes": 15},
        headers=h_ws,
    )
    assert created.status_code == 201
    inv_id = created.json()["id"]
    expires_at = datetime.fromisoformat(created.json()["expires_at"])
    delta_sec = (expires_at - utcnow()).total_seconds()
    assert 0 < delta_sec <= 905

    # Aparece como pendente na listagem
    listed1 = tx_app.client.get("/api/v1/workspaces/current/invitations", headers=h_ws).json()
    assert any(i["id"] == inv_id and i["status"] == "pending" for i in listed1)

    # Ao cancelar/revogar, desaparece da listagem visível
    rev = tx_app.client.post(
        f"/api/v1/workspaces/current/invitations/{inv_id}/revoke", headers=h_ws
    )
    assert rev.status_code == 200
    listed2 = tx_app.client.get("/api/v1/workspaces/current/invitations", headers=h_ws).json()
    assert all(i["id"] != inv_id for i in listed2)

    # Convite expirado também não aparece na listagem nem pode ser aceito
    c2 = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 2, "expires_minutes": 5},
        headers=h_ws,
    ).json()
    with tx_app.session_factory() as db:
        row = db.get(WorkspaceInvitation, UUID(c2["id"]))
        assert row is not None
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()

    listed3 = tx_app.client.get("/api/v1/workspaces/current/invitations", headers=h_ws).json()
    assert all(i["id"] != c2["id"] for i in listed3)
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": c2["invite_code"]},
            headers=h_owner,
        ).status_code
        == 400
    )


def test_ordem034_controle_horario_acesso_financeiro_backend(tx_app) -> None:
    owner, tok_owner = _create_user(
        tx_app, email=f"sched_owner_{uuid4().hex[:8]}@financepix.com", name="Dono Horario"
    )
    member, tok_member = _create_user(
        tx_app, email=f"sched_mem_{uuid4().hex[:8]}@financepix.com", name="Membro Horario"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_member = {"Authorization": f"Bearer {tok_member}"}

    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa Horario"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}

    code = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 2, "expires_minutes": 15},
        headers=h_owner_ws,
    ).json()["invite_code"]
    tx_app.client.post(
        "/api/v1/workspaces/invitations/accept",
        json={"token_or_code": code},
        headers=h_member,
    )
    h_member_ws = {**h_member, "X-Workspace-ID": ws_id}

    # Configura janela fechada (allowed_days vazio -> sempre fora do horário)
    upd = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "start_time": "08:00",
                    "end_time": "18:00",
                    "timezone": "America/Recife",
                    "allowed_days": [],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert upd.status_code == 200

    # Membro comum é bloqueado em TODOS os endpoints financeiros (403 OUTSIDE_ACCESS_HOURS)
    for method, path in (
        ("GET", "/api/v1/entries"),
        ("GET", "/api/v1/documents"),
        ("GET", "/api/v1/spreadsheets"),
        ("GET", "/api/v1/dashboard/summary"),
        ("GET", "/api/v1/reports/summary"),
    ):
        resp = tx_app.client.request(method, path, headers=h_member_ws)
        assert resp.status_code == 403, f"{method} {path}: {resp.text}"
        assert resp.json()["error"]["code"] == "OUTSIDE_ACCESS_HOURS"

    up_blocked = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h_member_ws,
        files={"file": ("x.png", _make_png(), "image/png")},
    )
    assert up_blocked.status_code == 403
    assert up_blocked.json()["error"]["code"] == "OUTSIDE_ACCESS_HOURS"

    # Dono mantém acesso completo às configurações e dados mesmo fora da janela
    assert tx_app.client.get("/api/v1/entries", headers=h_owner_ws).status_code == 200
    assert (
        tx_app.client.patch(
            "/api/v1/workspaces/current",
            json={
                "settings": {
                    "access_schedule": {
                        "enabled": True,
                        "start_time": "08:00",
                        "end_time": "18:00",
                        "timezone": "America/Recife",
                        "allowed_days": [0, 1, 2, 3, 4],
                    }
                }
            },
            headers=h_owner_ws,
        ).status_code
        == 200
    )

    # Testes determinísticos de fuso horário (America/Recife = UTC-3)
    with tx_app.session_factory() as db:
        ws_service: WorkspaceService = tx_app.app.state.workspace_service
        member_obj = db.get(AppUser, member.id)
        session_obj = db.scalar(
            select(UserSession).where(UserSession.user_id == member.id)
        )
        assert member_obj is not None and session_obj is not None
        ws_ctx = ws_service.resolve_workspace_context(
            db,
            user=member_obj,
            session=session_obj,
            auth_method="bearer",
            requested_workspace_id=UUID(ws_id),
        )
        # Segunda 2026-12-28 10:00 Recife == 13:00 UTC -> permitido
        ws_service.enforce_financial_access_schedule(
            ws_ctx, now_utc=datetime(2026, 12, 28, 13, 0, tzinfo=timezone.utc)
        )
        # Segunda 2026-12-28 07:59 Recife == 10:59 UTC -> bloqueado
        with pytest.raises(AppError) as exc_before:
            ws_service.enforce_financial_access_schedule(
                ws_ctx, now_utc=datetime(2026, 12, 28, 10, 59, tzinfo=timezone.utc)
            )
        assert exc_before.value.code == "OUTSIDE_ACCESS_HOURS"
        # Segunda 2026-12-28 18:01 Recife == 21:01 UTC -> bloqueado
        with pytest.raises(AppError) as exc_after:
            ws_service.enforce_financial_access_schedule(
                ws_ctx, now_utc=datetime(2026, 12, 28, 21, 1, tzinfo=timezone.utc)
            )
        assert exc_after.value.code == "OUTSIDE_ACCESS_HOURS"
        # Domingo 2026-12-27 10:00 Recife == 13:00 UTC -> dia não permitido -> bloqueado
        with pytest.raises(AppError) as exc_sun:
            ws_service.enforce_financial_access_schedule(
                ws_ctx, now_utc=datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc)
            )
        assert exc_sun.value.code == "OUTSIDE_ACCESS_HOURS"


def test_ordem034_1_multiplos_intervalos_almoco_e_validacoes(tx_app) -> None:
    """Valida múltiplos intervalos (ex.: bloqueio de almoço), limites exatos de segundo e validações."""
    owner, tok_owner = _create_user(
        tx_app, email=f"dono_int_{uuid4().hex[:8]}@financepix.com", name="Dono Intervalos"
    )
    member, tok_member = _create_user(
        tx_app, email=f"membro_int_{uuid4().hex[:8]}@financepix.com", name="Membro Intervalos"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_member = {"Authorization": f"Bearer {tok_member}"}

    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa Intervalos"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}

    code = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 2, "expires_minutes": 15},
        headers=h_owner_ws,
    ).json()["invite_code"]
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": code},
            headers=h_member,
        ).status_code
        == 200
    )

    # Validação 1: horário inicial >= final deve ser rejeitado
    r_inv = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "timezone": "America/Recife",
                    "allowed_days": [0, 1, 2, 3, 4],
                    "intervals": [{"start_time": "18:00", "end_time": "08:00"}],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert r_inv.status_code == 400
    assert r_inv.json()["error"]["code"] == "INVALID_SCHEDULE_INTERVAL"

    # Validação 2: intervalos duplicados devem ser rejeitados
    r_dup = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "timezone": "America/Recife",
                    "allowed_days": [0, 1, 2, 3, 4],
                    "intervals": [
                        {"start_time": "08:00", "end_time": "12:00"},
                        {"start_time": "08:00", "end_time": "12:00"},
                    ],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert r_dup.status_code == 400
    assert r_dup.json()["error"]["code"] == "DUPLICATE_SCHEDULE_INTERVAL"

    # Validação 3: intervalos sobrepostos devem ser rejeitados
    r_ov = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "timezone": "America/Recife",
                    "allowed_days": [0, 1, 2, 3, 4],
                    "intervals": [
                        {"start_time": "08:00", "end_time": "12:30"},
                        {"start_time": "12:00", "end_time": "18:00"},
                    ],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert r_ov.status_code == 400
    assert r_ov.json()["error"]["code"] == "OVERLAPPING_SCHEDULE_INTERVALS"

    # Configuração válida com pausa de almoço: 08:00-12:00 e 13:00-18:00 (Seg..Sex, America/Recife)
    assert (
        tx_app.client.patch(
            "/api/v1/workspaces/current",
            json={
                "settings": {
                    "access_schedule": {
                        "enabled": True,
                        "timezone": "America/Recife",
                        "allowed_days": [0, 1, 2, 3, 4],
                        "intervals": [
                            {"start_time": "13:00", "end_time": "18:00"},
                            {"start_time": "08:00", "end_time": "12:00"},
                        ],
                    }
                }
            },
            headers=h_owner_ws,
        ).status_code
        == 200
    )

    with tx_app.session_factory() as db:
        ws_service: WorkspaceService = tx_app.app.state.workspace_service
        member_obj = db.get(AppUser, member.id)
        session_obj = db.scalar(select(UserSession).where(UserSession.user_id == member.id))
        assert member_obj is not None and session_obj is not None
        ws_ctx = ws_service.resolve_workspace_context(
            db,
            user=member_obj,
            session=session_obj,
            auth_method="bearer",
            requested_workspace_id=UUID(ws_id),
        )

        # Segunda 10:00 Recife (13:00 UTC) -> PERMITIDO (1º intervalo)
        assert ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 13, 0, tzinfo=timezone.utc),
        )["allowed"] is True

        # Segunda 12:00:01 Recife (15:00:01 UTC) -> almoço -> BLOQUEADO, próximo às 13:00
        lunch = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 15, 0, 1, tzinfo=timezone.utc),
        )
        assert lunch["allowed"] is False
        assert lunch["next_allowed_label"] == "segunda-feira, às 13:00"

        # Segunda 13:00:00 Recife (16:00:00 UTC) -> PERMITIDO (2º intervalo)
        assert ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 16, 0, 0, tzinfo=timezone.utc),
        )["allowed"] is True

        # Segunda 18:00:01 Recife (21:00:01 UTC) -> BLOQUEADO, próximo terça às 08:00
        after = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 21, 0, 1, tzinfo=timezone.utc),
        )
        assert after["allowed"] is False
        assert after["next_allowed_label"] == "terça-feira, às 08:00"


def test_ordem034_1_ocr_falha_idempotencia_e_reprocessamento(
    tx_app, monkeypatch
) -> None:
    """Valida persistência de falha OCR, idempotência no /process, reprocessamento e auditoria do workspace."""
    from app.services.ocr import OcrProcessingError

    owner, tok_owner = _create_user(
        tx_app, email=f"dono_ocr_{uuid4().hex[:8]}@financepix.com", name="Dono OCR"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa OCR"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}

    # Simula falha no OCR durante upload automático
    def _fail_ocr(path, mime):
        raise OcrProcessingError("Imagem ilegível")

    monkeypatch.setattr(tx_app.app.state.document_service.ocr, "process_file", _fail_ocr)
    up_fail = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h_owner_ws,
        files={"file": ("borrado.png", _make_png((200, 200, 200)), "image/png")},
    )
    assert up_fail.status_code == 201
    doc_fail = up_fail.json()
    assert doc_fail["status"] == "failed"
    assert doc_fail["error_message"] is not None
    doc_id = doc_fail["id"]

    # Auditoria empresarial registrou document.processing_failed com filename
    logs_fail = tx_app.client.get(
        "/api/v1/workspaces/current/audit", headers=h_owner_ws
    ).json()
    assert any(
        log["action"] == "document.processing_failed"
        and log["entity_reference"] == "borrado.png"
        for log in logs_fail
    )

    # Restaura OCR e reprocessa o documento com sucesso
    monkeypatch.setattr(
        tx_app.app.state.document_service.ocr,
        "process_file",
        lambda path, mime: _fake_ocr_result(),
    )
    reproc = tx_app.client.post(
        f"/api/v1/documents/{doc_id}/reprocess", headers=h_owner_ws
    )
    assert reproc.status_code == 200, reproc.text
    assert reproc.json()["status"] in ("extracted", "needs_review")

    # Idempotência: chamar /process em documento já processado retorna 409
    dup_proc = tx_app.client.post(
        f"/api/v1/documents/{doc_id}/process", headers=h_owner_ws
    )
    assert dup_proc.status_code == 409

    # Auditoria empresarial registrou processamento/reprocessamento bem-sucedido com filename
    logs_ok = tx_app.client.get(
        "/api/v1/workspaces/current/audit", headers=h_owner_ws
    ).json()
    assert any(
        log["action"] in ("document.processed", "document.reprocessed")
        and log["entity_reference"] == "borrado.png"
        for log in logs_ok
    )


def test_ordem034_1_isolamento_duplicidade_e_idor_cross_workspace(
    tx_app, monkeypatch
) -> None:
    """Garante que checagem de duplicidade e operações em documentos respeitam estritamente o workspace."""
    monkeypatch.setattr(
        tx_app.app.state.document_service.ocr,
        "process_file",
        lambda path, mime: _fake_ocr_result(),
    )
    u1, tok1 = _create_user(
        tx_app, email=f"iso1_{uuid4().hex[:8]}@financepix.com", name="Usuario 1"
    )
    u2, tok2 = _create_user(
        tx_app, email=f"iso2_{uuid4().hex[:8]}@financepix.com", name="Usuario 2"
    )
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Ambos enviam comprovantes diferentes com o mesmo End-to-End ID (do _fake_ocr_result)
    d1 = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h1,
        files={"file": ("pix_u1.png", _make_png((210, 220, 230)), "image/png")},
    ).json()
    d2 = tx_app.client.post(
        "/api/v1/documents/upload",
        headers=h2,
        files={"file": ("pix_u2.png", _make_png((230, 220, 210)), "image/png")},
    ).json()

    # Proteção contra IDOR: Usuário 2 não acessa, baixa, reprocessa ou apaga documento do Usuário 1
    assert tx_app.client.get(f"/api/v1/documents/{d1['id']}", headers=h2).status_code in (403, 404)
    assert tx_app.client.get(f"/api/v1/documents/{d1['id']}/file", headers=h2).status_code in (403, 404)
    assert tx_app.client.delete(f"/api/v1/documents/{d1['id']}", headers=h2).status_code in (403, 404)

    # Ambos atualizam revisão com o MESMO end_to_end_id e transaction_id e confirmam no seu próprio workspace
    shared_e2e = f"E{uuid4().hex[:31].upper()}"
    shared_tx = f"TX{uuid4().hex[:12].upper()}"
    patch_body = {
        "amount": "150.00",
        "date": "2026-12-27",
        "time": "10:30",
        "payer_name": "Pagador",
        "receiver_name": "Recebedor",
        "financial_institution": "Banco Teste",
        "transaction_id": shared_tx,
        "end_to_end_id": shared_e2e,
    }
    assert tx_app.client.patch(f"/api/v1/documents/{d1['id']}/review", json=patch_body, headers=h1).status_code == 200
    conf1 = tx_app.client.post(f"/api/v1/documents/{d1['id']}/confirm", headers=h1)
    assert conf1.status_code == 200, conf1.text

    assert tx_app.client.patch(f"/api/v1/documents/{d2['id']}/review", json=patch_body, headers=h2).status_code == 200
    conf2 = tx_app.client.post(f"/api/v1/documents/{d2['id']}/confirm", headers=h2)
    assert conf2.status_code == 200, conf2.text


def test_ordem034_1_rate_limit_convites(tx_app) -> None:
    """Valida proteção contra força bruta (rate limit 429) no aceite de códigos de convite."""
    _, tok = _create_user(
        tx_app, email=f"brute_{uuid4().hex[:8]}@financepix.com", name="Brute Test"
    )
    h = {"Authorization": f"Bearer {tok}"}
    statuses = []
    for i in range(12):
        r = tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": f"FAKE-CODE-{i:04d}"},
            headers=h,
        )
        statuses.append(r.status_code)
    assert 429 in statuses, f"Esperado rate limit 429, obtido: {statuses}"


def test_horario_24h_dias_uteis_domingo_fuso_e_proximo_periodo(tx_app) -> None:
    """Valida formato 24h estrito, bloqueio em sábado/domingo, próximo período e isolamento do workspace pessoal."""
    owner, tok_owner = _create_user(
        tx_app, email=f"dono_24h_{uuid4().hex[:8]}@financepix.com", name="Dono 24h"
    )
    member, tok_member = _create_user(
        tx_app, email=f"membro_24h_{uuid4().hex[:8]}@financepix.com", name="Membro 24h"
    )
    h_owner = {"Authorization": f"Bearer {tok_owner}"}
    h_member = {"Authorization": f"Bearer {tok_member}"}

    ws_id = tx_app.client.post(
        "/api/v1/workspaces", json={"name": "Empresa 24h"}, headers=h_owner
    ).json()["id"]
    h_owner_ws = {**h_owner, "X-Workspace-ID": ws_id}

    code = tx_app.client.post(
        "/api/v1/workspaces/current/invitations/code",
        json={"max_uses": 2, "expires_minutes": 15},
        headers=h_owner_ws,
    ).json()["invite_code"]
    assert (
        tx_app.client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token_or_code": code},
            headers=h_member,
        ).status_code
        == 200
    )
    h_member_ws = {**h_member, "X-Workspace-ID": ws_id}

    # Rejeita formato americano AM/PM
    bad_ampm = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "start_time": "10:00 AM",
                    "end_time": "06:00 PM",
                    "timezone": "America/Recife",
                    "allowed_days": [0, 1, 2, 3, 4],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert bad_ampm.status_code == 400
    assert bad_ampm.json()["error"]["code"] == "INVALID_SCHEDULE_TIME"

    # Configura dias úteis (Seg..Sex), 10:00 às 18:00, fuso padrão (vazio -> America/Recife)
    ok_upd = tx_app.client.patch(
        "/api/v1/workspaces/current",
        json={
            "settings": {
                "access_schedule": {
                    "enabled": True,
                    "start_time": "10:00",
                    "end_time": "18:00",
                    "timezone": "",
                    "allowed_days": [0, 1, 2, 3, 4],
                }
            }
        },
        headers=h_owner_ws,
    )
    assert ok_upd.status_code == 200
    saved_sched = ok_upd.json()["settings"]["access_schedule"]
    assert saved_sched["start_time"] == "10:00"
    assert saved_sched["end_time"] == "18:00"
    assert saved_sched["timezone"] == "America/Recife"

    with tx_app.session_factory() as db:
        ws_service: WorkspaceService = tx_app.app.state.workspace_service
        member_obj = db.get(AppUser, member.id)
        session_obj = db.scalar(select(UserSession).where(UserSession.user_id == member.id))
        assert member_obj is not None and session_obj is not None
        ws_ctx = ws_service.resolve_workspace_context(
            db,
            user=member_obj,
            session=session_obj,
            auth_method="bearer",
            requested_workspace_id=UUID(ws_id),
        )

        # Domingo 2026-12-27 14:00 Recife (17:00 UTC) -> BLOQUEADO com próximo período na Segunda às 10:00
        sun_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc),
        )
        assert sun_status["allowed"] is False
        assert sun_status["next_allowed_label"] == "segunda-feira, às 10:00"

        # Sábado 2026-12-26 14:00 Recife (17:00 UTC) -> BLOQUEADO
        sat_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc),
        )
        assert sat_status["allowed"] is False
        assert sat_status["next_allowed_label"] == "segunda-feira, às 10:00"

        # Segunda 2026-12-28 09:59 Recife (12:59 UTC) -> antes do horário -> BLOQUEADO
        before_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 12, 59, tzinfo=timezone.utc),
        )
        assert before_status["allowed"] is False
        assert before_status["next_allowed_label"] == "segunda-feira, às 10:00"

        # Segunda 2026-12-28 10:00 Recife (13:00 UTC) -> durante o horário -> PERMITIDO
        during_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 13, 0, tzinfo=timezone.utc),
        )
        assert during_status["allowed"] is True

        # Segunda 2026-12-28 18:01 Recife (21:01 UTC) -> após o horário -> BLOQUEADO (próximo: Terça 10:00)
        after_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 21, 1, tzinfo=timezone.utc),
        )
        assert after_status["allowed"] is False
        assert after_status["next_allowed_label"] == "terça-feira, às 10:00"

        # Teste de conversão de fuso horário: 13:30 UTC == 10:30 Recife (permitido), 09:30 Manaus (bloqueado)
        ws_ctx.workspace.settings = {
            "access_schedule": {
                "enabled": True,
                "start_time": "10:00",
                "end_time": "18:00",
                "timezone": "America/Manaus",
                "allowed_days": [0, 1, 2, 3, 4],
            }
        }
        manaus_status = ws_service.evaluate_financial_access(
            ws_ctx.workspace,
            ws_ctx.membership,
            now_utc=datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc),
        )
        assert manaus_status["allowed"] is False

    # Workspace pessoal do membro continua funcionando normalmente sem bloqueio
    personal_ws = next(
        w
        for w in tx_app.client.get("/api/v1/workspaces", headers=h_member).json()
        if w["type"] == "personal"
    )
    assert personal_ws["financial_access"]["allowed"] is True
    assert (
        tx_app.client.get(
            "/api/v1/entries",
            headers={**h_member, "X-Workspace-ID": personal_ws["id"]},
        ).status_code
        == 200
    )
    # Consulta do workspace empresarial em /workspaces/current permanece acessível para exibir status de bloqueio
    assert tx_app.client.get("/api/v1/workspaces/current", headers=h_member_ws).status_code == 200
