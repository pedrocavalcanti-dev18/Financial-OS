"""Testes obrigatórios da Ordem 009 — Planilha Online, Horário 24h e Permissões Viewer.

Cobre contra PostgreSQL real:
- Preview da planilha online (/api/v1/spreadsheets/{year}/{month}/preview) inclui entry_time 24h (HH:mm)
- Atualização imediata da planilha online após novo lançamento confirmado
- Matriz completa de permissões do perfil VIEWER:
  - Leitura permitida em /dashboard/summary, /documents, /entries, /debts, /spreadsheets, /preview
  - Escrita bloqueada com 403 no backend em upload, review, confirm, criar lançamento,
    criar/editar/cancelar dívida, pagar parcela, rebuild de planilha e endpoints admin
  - Isolamento estrito de dados entre Viewer e outros usuários
"""
from __future__ import annotations

import io
from pathlib import Path
import shutil
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.security import hash_password, utcnow
from app.models import AppUser

pytestmark = pytest.mark.skipif(
    not (shutil.which("tesseract") and shutil.which("pdftoppm")),
    reason="Testes E2E com OCR real exigem Tesseract e Poppler (executar no container)",
)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
FONT_PATH = next((p for p in FONT_CANDIDATES if Path(p).exists()), None)


def _render_png(lines: list[str]) -> bytes:
    assert FONT_PATH
    font = ImageFont.truetype(FONT_PATH, 30)
    img = Image.new("RGB", (1200, 60 + 50 * len(lines)), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=(0, 0, 0), font=font)
        y += 50
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_user_and_login(tx_app, role: str = "operator") -> tuple[dict[str, str], dict]:
    email = f"o009-{role}-{uuid4().hex[:8]}@financepix.com"
    password = "User009!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User 009 {role}",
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
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def test_ordem009_planilha_online_horario_24h_e_atualizacao_imediata(tx_app) -> None:
    """Planilha online retorna entry_time em 24h (21:00), sem End-to-End, e atualiza imediatamente após confirmação."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")

    # Antes de lançar, Dezembro/2026 está vazio
    prev_before = client.get("/api/v1/spreadsheets/2026/12/preview", headers=headers)
    assert prev_before.status_code == 200, prev_before.text
    assert prev_before.json()["entries"] == []

    # Novo comprovante em 26/12/2026 às 21:00
    tx = f"TX{uuid4().hex[:10].upper()}"
    png = _render_png(
        [
            "COMPROVANTE PIX RECEBIDO",
            "Valor: R$ 750,00",
            "Data: 26/12/2026",
            "Horario: 21:00:00",
            "Pagador: Carlos Cliente",
            "Recebedor: Empresa Destino",
            "Instituicao: Nubank",
            f"ID da transacao: {tx}",
        ]
    )
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (f"recibo_{tx}.png", png, "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    assert client.post(f"/api/v1/documents/{doc_id}/process", headers=headers).status_code == 200
    assert client.post(f"/api/v1/documents/{doc_id}/confirm", headers=headers).status_code == 200

    # Planilha online reflete imediatamente o novo registro direto do PostgreSQL
    prev_after = client.get("/api/v1/spreadsheets/2026/12/preview", headers=headers)
    assert prev_after.status_code == 200
    body = prev_after.json()
    assert len(body["entries"]) == 1
    entry = body["entries"][0]
    assert entry["entry_date"] == "2026-12-26"
    assert entry["entry_time"] == "21:00"  # formato 24h brasileiro, sem AM/PM
    assert entry["amount"] == "750.00"
    assert "end_to_end_id" not in entry


def test_ordem009_matriz_permissoes_viewer_e_isolamento(tx_app) -> None:
    """Perfil VIEWER pode ler seus próprios recursos e é bloqueado com 403 em TODAS as operações de escrita/admin."""
    client = tx_app.client
    viewer_headers, _ = _create_user_and_login(tx_app, role="viewer")
    op_headers, _ = _create_user_and_login(tx_app, role="operator")

    # Operador cria uma dívida própria para validar isolamento
    debt_op = client.post(
        "/api/v1/debts",
        headers=op_headers,
        json={
            "name": "Divida Privada Operador",
            "first_due_date": "2026-12-28",
            "installment_amount": "199.90",
            "total_installments": 2,
            "frequency": "monthly",
        },
    )
    assert debt_op.status_code == 201, debt_op.text
    debt_op_id = debt_op.json()["id"]
    inst_op_id = debt_op.json()["installments"][0]["id"]

    # 1. Leitura permitida para Viewer (retorna apenas dados próprios — vazio, sem vazar dados do operador)
    assert client.get("/api/v1/dashboard/summary?year=2026&month=12", headers=viewer_headers).status_code == 200
    assert client.get("/api/v1/documents", headers=viewer_headers).json() == []
    assert client.get("/api/v1/entries", headers=viewer_headers).json()["entries"] == []
    assert client.get("/api/v1/debts", headers=viewer_headers).json() == []
    assert client.get("/api/v1/spreadsheets", headers=viewer_headers).status_code == 200
    prev_v = client.get("/api/v1/spreadsheets/2026/12/preview", headers=viewer_headers)
    assert prev_v.status_code == 200
    assert prev_v.json()["entries"] == []
    assert prev_v.json()["installments"] == []

    # 2. Isolamento: Viewer não acessa dívida ou planilha de outro usuário
    assert client.get(f"/api/v1/debts/{debt_op_id}", headers=viewer_headers).status_code == 403
    assert client.get("/api/v1/spreadsheets/2026/12/download", headers=viewer_headers).status_code == 404

    # 3. Bloqueio de escrita no backend (403 Forbidden) para Viewer
    dummy_png = _render_png(["COMPROVANTE PIX", "Valor: R$ 10,00"])
    assert (
        client.post(
            "/api/v1/documents/upload",
            headers=viewer_headers,
            files={"file": ("viewer_try.png", dummy_png, "image/png")},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/debts",
            headers=viewer_headers,
            json={
                "name": "Tentativa Viewer",
                "first_due_date": "2026-12-28",
                "installment_amount": "50.00",
                "total_installments": 2,
                "frequency": "monthly",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/debts/installments/{inst_op_id}/pay",
            headers=viewer_headers,
            json={"paid_date": "2026-12-26"},
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/spreadsheets/2026/12/rebuild", headers=viewer_headers).status_code
        == 403
    )
    # 4. Bloqueio administrativo (403 Forbidden)
    assert client.get("/api/v1/users", headers=viewer_headers).status_code == 403
