"""Testes obrigatórios A–L da Ordem 007 (Planilhas Mensais, Dívidas/Parcelas e Privacidade Estrita).

Executa contra PostgreSQL real, Tesseract OCR real e arquivos .xlsx reais lidos com openpyxl.
"""
from __future__ import annotations

from datetime import date as date_cls, datetime, time as time_cls
from decimal import Decimal
import io
from pathlib import Path
import secrets
import shutil
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
import pytest
from sqlalchemy import select

from app.core.security import hash_password, utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import AppUser, DebtInstallment, FinancialEntry
from app.services.debts import calculate_due_dates
from app.services.excel_service import (
    INSTALLMENT_HEADERS,
    PIX_HEADERS,
    SHEET_INSTALLMENTS,
    SHEET_PIX,
)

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
    email = f"m007-{role}-{uuid4().hex[:8]}@financepix.com"
    password = "User007M!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User {role}",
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


def _upload_ocr_confirm(
    client,
    headers: dict[str, str],
    *,
    amount_br: str = "150,00",
    date_str: str = "15/01/2027",
    time_str: str = "10:30:00",
    header_title: str = "COMPROVANTE PIX ENVIADO",
    e2e: str | None = None,
    confirm_body: dict | None = None,
) -> dict:
    tx = f"TX{uuid4().hex[:12].upper()}"
    lines = [
        header_title,
        f"Valor: R$ {amount_br}",
        f"Data: {date_str}",
        f"Horario: {time_str}",
        "Pagador: Joao Silva Teste",
        "Recebedor: Maria Souza Teste",
        "Instituicao: Nubank",
        f"ID da transacao: {tx}",
    ]
    if e2e:
        lines.append(f"End-to-End: {e2e}")
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (f"pix_{tx}.png", _render_png(lines), "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    conf = client.post(
        f"/api/v1/documents/{doc_id}/confirm",
        headers=headers,
        json=confirm_body,
    )
    assert conf.status_code == 200, conf.text
    return conf.json()


def test_A_privacidade_estrita_entre_usuarios_e_admin(tx_app) -> None:
    """Teste A: Usuário A, Usuário B e Admin técnico — zero acesso cruzado."""
    client = tx_app.client
    headers_a, _ = _create_user_and_login(tx_app, role="operator")
    headers_b, _ = _create_user_and_login(tx_app, role="operator")
    headers_admin, _ = _create_user_and_login(tx_app, role="admin")

    doc_a = _upload_ocr_confirm(client, headers_a, amount_br="120,00", date_str="10/01/2027")
    debt_a = client.post(
        "/api/v1/debts",
        headers=headers_a,
        json={
            "name": "Monitor A",
            "first_due_date": "2027-01-15",
            "installment_amount": "250.00",
            "total_installments": 3,
            "frequency": "monthly",
        },
    ).json()

    # Usuário B e Admin NÃO acessam documento, lançamento, dívida ou planilha de A
    for other_headers in (headers_b, headers_admin):
        assert client.get(f"/api/v1/documents/{doc_a['id']}", headers=other_headers).status_code == 403
        assert client.get("/api/v1/documents", headers=other_headers).json() == []
        assert client.get("/api/v1/entries", headers=other_headers).json()["entries"] == []
        assert client.get(f"/api/v1/entries/{doc_a['financial_entry_id']}", headers=other_headers).status_code == 403
        assert client.get("/api/v1/debts", headers=other_headers).json() == []
        assert client.get(f"/api/v1/debts/{debt_a['id']}", headers=other_headers).status_code == 403
        assert client.get("/api/v1/spreadsheets/2027/1/download", headers=other_headers).status_code == 404


def test_B_and_C_lancamento_automatico_e_persistencia_pos_restart(tx_app) -> None:
    """Testes B e C: confirmar 2 comprovantes atualiza automaticamente a planilha mensal e persiste após restart."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")

    doc1 = _upload_ocr_confirm(client, headers, amount_br="100,00", date_str="10/01/2027")
    doc2 = _upload_ocr_confirm(
        client,
        headers,
        amount_br="250,00",
        date_str="20/01/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
    )
    assert doc1["financial_entry_status"] == "exported"
    assert doc2["financial_entry_status"] == "exported"

    # Baixa planilha mensal de Jan/2027 (gerada automaticamente na confirmação!)
    dl = client.get("/api/v1/spreadsheets/2027/1/download", headers=headers)
    assert dl.status_code == 200, dl.text
    wb = load_workbook(io.BytesIO(dl.content))
    assert wb.sheetnames == [SHEET_PIX, SHEET_INSTALLMENTS]
    ws_pix = wb[SHEET_PIX]
    assert tuple(ws_pix.cell(1, c).value for c in range(1, 8)) == PIX_HEADERS
    assert ws_pix.max_row == 3  # cabeçalho + 2 lançamentos
    wb.close()

    # Simula reinício do backend
    restarted = create_app(tx_app.settings)

    def override_get_db():
        session = tx_app.session_factory()
        try:
            yield session
        finally:
            session.close()

    restarted.dependency_overrides[get_db] = override_get_db
    rc = TestClient(restarted)
    try:
        sheets = rc.get("/api/v1/spreadsheets?year=2027", headers=headers).json()
        jan = next(s for s in sheets if s["year"] == 2027 and s["month"] == 1)
        assert jan["pix_count"] == 2
        assert jan["pix_sent_amount"] == "100.00"
        assert jan["pix_received_amount"] == "250.00"
    finally:
        rc.close()
        restarted.dependency_overrides.clear()
        restarted.state.engine.dispose()


def test_D_and_E_planilhas_mensais_bissexto_e_historico_permanente(tx_app) -> None:
    """Testes D e E: meses de 30, 31 dias, fevereiro bissexto (29/02/2028) e histórico permanente."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")

    dates = [
        ("31/01/2027", 2027, 1),   # 31 dias
        ("28/02/2027", 2027, 2),   # 28 dias
        ("31/03/2027", 2027, 3),   # 31 dias
        ("30/04/2027", 2027, 4),   # 30 dias
        ("29/02/2028", 2028, 2),   # Fevereiro bissexto!
    ]
    for raw_date, y, m in dates:
        doc = _upload_ocr_confirm(client, headers, amount_br="40,00", date_str=raw_date)
        assert doc["financial_entry_status"] == "exported"

    # Todos os 5 meses (incluindo meses anteriores de 2027 após avançar para 2028) continuam disponíveis!
    for _, y, m in dates:
        dl = client.get(f"/api/v1/spreadsheets/{y}/{m}/download", headers=headers)
        assert dl.status_code == 200, f"Falhou download de {y}-{m}"
        wb = load_workbook(io.BytesIO(dl.content))
        ws = wb[SHEET_PIX]
        assert ws.max_row == 2
        cell_d = ws.cell(2, 2).value
        d_obj = cell_d.date() if isinstance(cell_d, datetime) else cell_d
        assert d_obj.year == y and d_obj.month == m
        wb.close()


def test_F_G_H_J_dividas_parcelas_futuras_status_e_edicao(tx_app) -> None:
    """Testes F, G, H e J: dívida 10x, parcelas futuras em fevereiro, status (PENDENTE/PAGO/ATRASADO/atrasada->paga), edição preservando pagas e cancelamento."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")

    # Teste F: cadastrar dívida de 10 parcelas (Monitor, R$ 250,00 = R$ 2.500,00)
    created = client.post(
        "/api/v1/debts",
        headers=headers,
        json={
            "name": "Monitor",
            "first_due_date": "2027-01-15",
            "installment_amount": "250,00",
            "total_installments": 10,
            "frequency": "monthly",
        },
    )
    assert created.status_code == 201, created.text
    debt = created.json()
    assert debt["total_amount"] == "2500.00"
    assert len(debt["installments"]) == 10
    assert debt["installments"][0]["due_date"] == "2027-01-15"
    assert debt["installments"][9]["due_date"] == "2027-10-15"

    # Teste G: abrir planilha de Fevereiro/2027 ainda antes do vencimento -> parcela 2/10 já aparece PENDENTE!
    dl_feb = client.get("/api/v1/spreadsheets/2027/2/download", headers=headers)
    assert dl_feb.status_code == 200, dl_feb.text
    wb = load_workbook(io.BytesIO(dl_feb.content))
    ws_inst = wb[SHEET_INSTALLMENTS]
    assert tuple(ws_inst.cell(1, c).value for c in range(1, 10)) == INSTALLMENT_HEADERS
    assert ws_inst.max_row == 2
    assert ws_inst.cell(2, 2).value == "Monitor"
    assert ws_inst.cell(2, 3).value == 2
    assert ws_inst.cell(2, 4).value == 10
    assert ws_inst.cell(2, 7).value == "PENDENTE"
    wb.close()

    # Teste H (parte 1): marcar parcela 1/10 como PAGA -> sincroniza planilha de Jan/2027
    inst1_id = debt["installments"][0]["id"]
    paid1 = client.post(
        f"/api/v1/debts/installments/{inst1_id}/pay",
        headers=headers,
        json={"paid_date": "2027-01-14"},
    )
    assert paid1.status_code == 200, paid1.text
    assert paid1.json()["status"] == "paid"

    dl_jan = client.get("/api/v1/spreadsheets/2027/1/download", headers=headers)
    wb_jan = load_workbook(io.BytesIO(dl_jan.content))
    assert wb_jan[SHEET_INSTALLMENTS].cell(2, 7).value == "PAGO"
    wb_jan.close()

    # Teste J: editar valor das parcelas futuras para R$ 300,00 -> parcela 1 (paga) fica R$ 250,00, parcelas 2..10 viram R$ 300,00!
    edited = client.patch(
        f"/api/v1/debts/{debt['id']}",
        headers=headers,
        json={"installment_amount": "300,00", "confirm_future_changes": True},
    )
    assert edited.status_code == 200, edited.text
    ed_insts = edited.json()["installments"]
    assert ed_insts[0]["amount"] == "250.00"  # PAGA NÃO ALTERADA!
    assert all(i["amount"] == "300.00" for i in ed_insts[1:])
    assert edited.json()["total_amount"] == "2950.00"  # 250 + 9*300

    # Teste H (parte 2): parcela vencida no passado -> ATRASADO automaticamente -> depois PAGA preservando was_overdue=True
    past_debt = client.post(
        "/api/v1/debts",
        headers=headers,
        json={
            "name": "Internet Atrasada",
            "first_due_date": "2025-05-10",
            "installment_amount": "120.00",
            "total_installments": 1,
            "frequency": "monthly",
        },
    ).json()
    past_inst = past_debt["installments"][0]
    assert past_inst["status"] == "overdue"
    assert past_inst["was_overdue"] is True

    dl_past = client.get("/api/v1/spreadsheets/2025/5/download", headers=headers)
    wb_p = load_workbook(io.BytesIO(dl_past.content))
    assert wb_p[SHEET_INSTALLMENTS].cell(2, 7).value == "ATRASADO"
    wb_p.close()

    paid_late = client.post(
        f"/api/v1/debts/installments/{past_inst['id']}/pay",
        headers=headers,
        json={"paid_date": "2025-05-20"},
    )
    assert paid_late.status_code == 200
    assert paid_late.json()["status"] == "paid"
    assert paid_late.json()["was_overdue"] is True

    dl_past2 = client.get("/api/v1/spreadsheets/2025/5/download", headers=headers)
    wb_p2 = load_workbook(io.BytesIO(dl_past2.content))
    assert wb_p2[SHEET_INSTALLMENTS].cell(2, 7).value == "PAGO"
    assert "Pago após vencimento" in str(wb_p2[SHEET_INSTALLMENTS].cell(2, 9).value)
    wb_p2.close()

    # Cancelamento preserva parcela 1 paga e cancela parcelas futuras
    cancelled = client.post(f"/api/v1/debts/{debt['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    c_insts = cancelled.json()["installments"]
    assert c_insts[0]["status"] == "paid"
    assert all(i["status"] == "cancelled" for i in c_insts[1:])


def test_I_frequencias_e_clamp_calendario() -> None:
    """Teste I: semanal, quinzenal, mensal (com dia 31 e ano bissexto), bimestral, anual e personalizada."""
    assert calculate_due_dates(date_cls(2027, 1, 1), 3, "weekly") == [
        date_cls(2027, 1, 1),
        date_cls(2027, 1, 8),
        date_cls(2027, 1, 15),
    ]
    assert calculate_due_dates(date_cls(2027, 1, 1), 3, "biweekly") == [
        date_cls(2027, 1, 1),
        date_cls(2027, 1, 15),
        date_cls(2027, 1, 29),
    ]
    # Regra documentada para dia 31 em meses com menos dias
    assert calculate_due_dates(date_cls(2027, 1, 31), 4, "monthly") == [
        date_cls(2027, 1, 31),
        date_cls(2027, 2, 28),
        date_cls(2027, 3, 31),
        date_cls(2027, 4, 30),
    ]
    # Ano bissexto 2028
    assert calculate_due_dates(date_cls(2028, 1, 31), 2, "monthly") == [
        date_cls(2028, 1, 31),
        date_cls(2028, 2, 29),
    ]
    assert calculate_due_dates(date_cls(2027, 1, 15), 3, "bimonthly") == [
        date_cls(2027, 1, 15),
        date_cls(2027, 3, 15),
        date_cls(2027, 5, 15),
    ]
    assert calculate_due_dates(date_cls(2027, 1, 15), 2, "annual") == [
        date_cls(2027, 1, 15),
        date_cls(2028, 1, 15),
    ]
    assert calculate_due_dates(date_cls(2027, 1, 1), 3, "custom", 45) == [
        date_cls(2027, 1, 1),
        date_cls(2027, 2, 15),
        date_cls(2027, 4, 1),
    ]


def test_K_and_L_valores_exatos_e_reconstrucao_sem_duplicacao(tx_app) -> None:
    """Testes K e L: valores exatos (0,01; 10,50; 250,00; 1.250,99; 100.000,00) + reconstrução de planilha após remoção."""
    client = tx_app.client
    headers, user = _create_user_and_login(tx_app, role="operator")
    amounts = [
        ("0,01", Decimal("0.01")),
        ("10,50", Decimal("10.50")),
        ("250,00", Decimal("250.00")),
        ("1.250,99", Decimal("1250.99")),
        ("100.000,00", Decimal("100000.00")),
    ]
    for br, _ in amounts:
        _upload_ocr_confirm(client, headers, amount_br=br, date_str="10/06/2027")

    # Simula arquivo indisponível/apagado -> reconstrução a partir do PostgreSQL sem duplicar linhas
    sheet_path = tx_app.app.state.sheet_manager.excel.resolve_monthly_path(
        UUID(user["id"]), 2027, 6, must_exist=False
    )
    if sheet_path.exists():
        sheet_path.unlink()

    rebuilt = client.post("/api/v1/spreadsheets/2027/6/rebuild", headers=headers)
    assert rebuilt.status_code == 200, rebuilt.text
    assert rebuilt.json()["pix_count"] == 5

    dl = client.get("/api/v1/spreadsheets/2027/6/download", headers=headers)
    assert dl.status_code == 200
    wb = load_workbook(io.BytesIO(dl.content))
    ws = wb[SHEET_PIX]
    assert ws.max_row == 6  # cabeçalho + 5 linhas exatas
    excel_vals = sorted(
        Decimal(str(ws.cell(r, 3).value)).quantize(Decimal("0.01"))
        for r in range(2, ws.max_row + 1)
    )
    assert excel_vals == [dec for _, dec in amounts]
    wb.close()
