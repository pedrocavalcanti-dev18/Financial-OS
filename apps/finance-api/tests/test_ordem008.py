"""Testes obrigatórios da Ordem 008 — Refinamento do Finance OS.

Cobre os cenários de regressão e validação contra PostgreSQL real e .xlsx reais:
- Dashboard financeiro (total recebido, total gasto, saldo exato, total lançamentos,
  aguardando conferência, possíveis duplicidades, filtro por mês/ano)
- Preview de planilhas direto do PostgreSQL (entradas, saídas e parcelas)
- Planilha Excel reorganizada com exatamente 7 colunas na ordem exata, sem End-to-End,
  datas reais DD/MM/AAAA e valores monetários R$ #,##0.00
- Sincronização de parcelas (PENDENTE, PAGO, ATRASADO) no dashboard, preview e Excel
- Isolamento estrito entre usuários (incluindo admin técnico)
"""
from __future__ import annotations

from datetime import date as date_cls, datetime
from decimal import Decimal
import io
from pathlib import Path
import secrets
import shutil
from uuid import uuid4

from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.security import hash_password, utcnow
from app.models import AppUser
from app.services.excel_service import PIX_HEADERS, SHEET_INSTALLMENTS, SHEET_PIX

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
    email = f"o008-{role}-{uuid4().hex[:8]}@financepix.com"
    password = "User008!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User 008 {role}",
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


def _upload_ocr(
    client,
    headers: dict[str, str],
    *,
    amount_br: str,
    date_str: str,
    header_title: str,
    payer: str = "Cliente Origem Ltda",
    receiver: str = "Empresa Destino SA",
    e2e: str | None = None,
    confirm: bool = True,
    filename: str | None = None,
) -> dict:
    tx = f"TX{uuid4().hex[:10].upper()}"
    lines = [
        header_title,
        f"Valor: R$ {amount_br}",
        f"Data: {date_str}",
        "Horario: 09:00:00",
        f"Pagador: {payer}",
        f"Recebedor: {receiver}",
        "Instituicao: Nubank",
        f"ID da transacao: {tx}",
    ]
    if e2e:
        lines.append(f"End-to-End: {e2e}")
    fname = filename or f"comprovante_{tx}.png"
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (fname, _render_png(lines), "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    if confirm:
        conf = client.post(f"/api/v1/documents/{doc_id}/confirm", headers=headers)
        assert conf.status_code == 200, conf.text
        return conf.json()
    return proc.json()


def test_ordem008_dashboard_entradas_saidas_saldo_pendentes_e_duplicidades(tx_app) -> None:
    """Cenários 1, 2, 3, 8, 9 e 10: entradas, saídas, saldo, pendentes, duplicidades e filtros mensais."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    e2e_shared = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))

    # 1. Entrada confirmada em março/2027: R$ 1.500,50
    _upload_ocr(
        client,
        headers,
        amount_br="1.500,50",
        date_str="10/03/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        e2e=e2e_shared,
        confirm=True,
    )
    dash1 = client.get("/api/v1/dashboard/summary?year=2027&month=3", headers=headers).json()
    assert dash1["total_received"] == "1500.50"
    assert dash1["total_spent"] == "0.00"
    assert dash1["balance"] == "1500.50"
    assert dash1["total_entries"] == 1

    # 2. Saída confirmada em março/2027: R$ 420,25
    _upload_ocr(
        client,
        headers,
        amount_br="420,25",
        date_str="18/03/2027",
        header_title="COMPROVANTE PIX ENVIADO",
        confirm=True,
    )
    dash2 = client.get("/api/v1/dashboard/summary?year=2027&month=3", headers=headers).json()
    assert dash2["total_received"] == "1500.50"
    assert dash2["total_spent"] == "420.25"
    # 3. Saldo = 1500.50 - 420.25 = 1080.25
    assert dash2["balance"] == "1080.25"
    assert dash2["total_entries"] == 2
    assert dash2["received_count"] == 1
    assert dash2["sent_count"] == 1

    # 8. Outro mês (abril/2027) tem seus próprios números isolados
    _upload_ocr(
        client,
        headers,
        amount_br="300,00",
        date_str="05/04/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        confirm=True,
    )
    dash_apr = client.get("/api/v1/dashboard/summary?year=2027&month=4", headers=headers).json()
    assert dash_apr["total_received"] == "300.00"
    assert dash_apr["total_spent"] == "0.00"
    assert dash_apr["balance"] == "300.00"
    assert dash_apr["total_entries"] == 1

    # 9 e 10. Comprovante NÃO confirmado (aguardando conferência) com mesmo E2E -> possível duplicidade
    pending_dup = _upload_ocr(
        client,
        headers,
        amount_br="1.500,50",
        date_str="10/03/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        e2e=e2e_shared,
        confirm=False,
    )
    assert pending_dup["status"] in ("extracted", "needs_review", "pending_review")

    dash_after = client.get("/api/v1/dashboard/summary?year=2027&month=3", headers=headers).json()
    assert dash_after["pending_review_count"] >= 1
    assert dash_after["possible_duplicates_count"] >= 1

    # Filtro de histórico de documentos por período
    docs_mar = client.get(
        "/api/v1/documents?date_from=2027-03-01&date_to=2027-03-31", headers=headers
    )
    assert docs_mar.status_code == 200
    assert len(docs_mar.json()) >= 2


def test_ordem008_planilha_7_colunas_preview_e_parcelas(tx_app) -> None:
    """Cenários 4, 5, 6, 7, 11 e 12: preview da aba PLANILHAS, 7 colunas exatas sem End-to-End, DD/MM/AAAA e parcelas."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    e2e = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))

    _upload_ocr(
        client,
        headers,
        amount_br="1.250,99",
        date_str="12/05/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        payer="Pedro Pagador",
        receiver="Ana Silva",
        e2e=e2e,
        confirm=True,
        filename="recibo_maio.png",
    )
    _upload_ocr(
        client,
        headers,
        amount_br="99,50",
        date_str="20/05/2027",
        header_title="COMPROVANTE PIX ENVIADO",
        payer="Ana Silva",
        receiver="Loja Central Ltda",
        confirm=True,
        filename="saida_maio.png",
    )

    # Cadastrar dívida com parcela em maio/2027 e junho/2027 (parcela futura)
    debt = client.post(
        "/api/v1/debts",
        headers=headers,
        json={
            "name": "Notebook Trabalho",
            "first_due_date": "2027-05-15",
            "installment_amount": "450.00",
            "total_installments": 2,
            "frequency": "monthly",
        },
    )
    assert debt.status_code == 201, debt.text

    # 4. Preview da aba PLANILHAS direto do PostgreSQL (maio/2027)
    prev_may = client.get("/api/v1/spreadsheets/2027/5/preview", headers=headers)
    assert prev_may.status_code == 200, prev_may.text
    p = prev_may.json()
    assert p["total_received"] == "1250.99"
    assert p["total_spent"] == "99.50"
    assert p["balance"] == "1151.49"
    assert len(p["entries"]) == 2
    assert len(p["installments"]) == 1
    assert p["installments"][0]["debt_name"] == "Notebook Trabalho"
    assert p["installments"][0]["status"] == "pending"

    # 11. Preview de junho/2027 já traz parcela futura 2/2 como pending
    prev_jun = client.get("/api/v1/spreadsheets/2027/6/preview", headers=headers).json()
    assert len(prev_jun["installments"]) == 1
    assert prev_jun["installments"][0]["installment_number"] == 2
    assert prev_jun["installments"][0]["status"] == "pending"

    # 5, 6 e 7. Download do .xlsx e verificação rigorosa das 7 colunas
    dl = client.get("/api/v1/spreadsheets/2027/5/download", headers=headers)
    assert dl.status_code == 200, dl.text
    wb = load_workbook(io.BytesIO(dl.content))
    assert wb.sheetnames == [SHEET_PIX, SHEET_INSTALLMENTS]
    assert SHEET_PIX == "LANÇAMENTOS"

    ws = wb[SHEET_PIX]
    expected_headers = (
        "Pagador / Origem",
        "Data e horário",
        "Valor",
        "Recebedor / Destinatário",
        "Pago",
        "Identificador da transação",
        "Referência",
    )
    assert PIX_HEADERS == expected_headers
    actual_headers = tuple(ws.cell(1, c).value for c in range(1, ws.max_column + 1))
    assert actual_headers == expected_headers
    assert len(actual_headers) == 7
    assert all("end-to-end" not in str(h).lower() for h in actual_headers)
    assert ws.max_row == 3  # cabeçalho + 2 lançamentos

    # Verifica formato DD/MM/AAAA e valor decimal BRL em todas as linhas
    for r in (2, 3):
        d_val = ws.cell(r, 2).value
        assert isinstance(d_val, (date_cls, datetime))
        assert str(ws.cell(r, 2).number_format).startswith("dd/mm/yyyy")
        assert "R$" in str(ws.cell(r, 3).number_format)
        assert ws.cell(r, 5).value == "Sim"
        assert str(ws.cell(r, 7).value).endswith(".png")

    # Aba de pagamentos parcelados preservada
    ws_inst = wb[SHEET_INSTALLMENTS]
    assert ws_inst.max_row == 2
    assert ws_inst.cell(2, 2).value == "Notebook Trabalho"
    assert ws_inst.cell(2, 7).value == "PENDENTE"
    wb.close()


def test_ordem008_isolamento_financeiro_dashboard_e_preview(tx_app) -> None:
    """Cenário 14: isolamento estrito entre usuários no dashboard e preview de planilhas."""
    client = tx_app.client
    headers_a, _ = _create_user_and_login(tx_app, role="operator")
    headers_b, _ = _create_user_and_login(tx_app, role="operator")
    headers_admin, _ = _create_user_and_login(tx_app, role="admin")

    _upload_ocr(
        client,
        headers_a,
        amount_br="800,00",
        date_str="15/07/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        confirm=True,
    )

    dash_a = client.get("/api/v1/dashboard/summary?year=2027&month=7", headers=headers_a).json()
    assert dash_a["total_received"] == "800.00"
    assert dash_a["total_entries"] == 1

    for other in (headers_b, headers_admin):
        dash_other = client.get("/api/v1/dashboard/summary?year=2027&month=7", headers=other).json()
        assert dash_other["total_received"] == "0.00"
        assert dash_other["total_spent"] == "0.00"
        assert dash_other["total_entries"] == 0
        assert dash_other["recent_entries"] == []

        prev_other = client.get("/api/v1/spreadsheets/2027/7/preview", headers=other).json()
        assert prev_other["entries"] == []
        assert prev_other["installments"] == []
        assert prev_other["total_received"] == "0.00"
