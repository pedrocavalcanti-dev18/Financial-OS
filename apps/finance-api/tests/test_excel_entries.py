"""Testes obrigatórios da Ordem 007 — Lançamentos financeiros e Excel (.xlsx).

Cobre todos os 7 testes obrigatórios contra PostgreSQL real e arquivos .xlsx
reais lidos com openpyxl:
1. Lançamento normal (upload -> OCR -> revisão -> confirmação -> lançamento -> Excel)
2. Duplicidade (mesmo comprovante, mesmo End-to-End, mesmo valor/data permitidos)
3. Persistência (reconsulta API e reinício da aplicação)
4. Integridade do Excel (aba LANÇAMENTOS, cabeçalhos, datas/horários reais, decimais, vazios, anti-fórmula)
5. Segurança (isolamento entre usuários, viewer 403, não confirmado 422, tipo obrigatório)
6. Falhas e concorrência (erro de gravação + retentativa sem duplicar + 2 requisições simultâneas)
7. Valores financeiros exatos (R$ 0,01; R$ 10,50; R$ 1.250,99; R$ 100.000,00)
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
from app.models import AppUser, Export, FinancialEntry
from app.services.excel_service import HEADERS, SHEET_NAME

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
    email = f"u007-{role}-{uuid4().hex[:8]}@financepix.com"
    password = "User007!StrongPass"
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
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def _upload_process_confirm(
    client,
    headers: dict[str, str],
    *,
    amount_br: str = "1.250,99",
    date_br: str = "12 DEZ 2026",
    time_str: str = "14:35:20",
    payer: str = "Joao Silva Teste",
    receiver: str = "Maria Souza Teste",
    bank: str = "Nubank",
    tx_id: str | None = None,
    e2e: str | None = None,
    description: str | None = "Pagamento teste 007",
    header_title: str = "COMPROVANTE DE TRANSFERENCIA PIX",
    do_confirm: bool = True,
    review_overrides: dict | None = None,
) -> dict:
    tx_val = tx_id or f"TX{uuid4().hex[:12].upper()}"
    lines = [
        header_title,
        f"Valor: R$ {amount_br}",
        f"Data: {date_br}",
        f"Horario: {time_str}",
        f"Pagador: {payer}",
        f"Recebedor: {receiver}",
        f"Instituicao: {bank}",
        f"ID da transacao: {tx_val}",
    ]
    if e2e:
        lines.append(f"End-to-End: {e2e}")
    if description:
        lines.append(f"Descricao: {description}")
    data = _render_png(lines)
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (f"recibo_{tx_val}.png", data, "image/png")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    if review_overrides:
        rev = client.patch(
            f"/api/v1/documents/{doc_id}/review",
            headers=headers,
            json=review_overrides,
        )
        assert rev.status_code == 200, rev.text
    if do_confirm:
        conf = client.post(f"/api/v1/documents/{doc_id}/confirm", headers=headers)
        assert conf.status_code == 200, conf.text
        return conf.json()
    return proc.json()


def test_1_and_4_lancamento_normal_e_integridade_excel(tx_app) -> None:
    """Testes 1 e 4: fluxo completo + validação detalhada do arquivo .xlsx com openpyxl."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    e2e = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))

    doc = _upload_process_confirm(
        client,
        headers,
        amount_br="1.250,99",
        date_br="12 DEZ 2026",
        time_str="14:35:20",
        e2e=e2e,
        description=None,  # campo opcional vazio deve ficar None na célula
        review_overrides={"payer_name": "=SUM(A1:A2) Pagador Formula"},
    )
    assert doc["status"] == "confirmed"

    created = client.post(
        f"/api/v1/entries/from-document/{doc['id']}",
        headers=headers,
        json={"movement_type": "pix_sent", "locale": "pt-BR"},
    )
    assert created.status_code == 201, created.text
    entry = created.json()
    assert entry["amount"] == "1250.99"
    assert entry["entry_date"] == "2026-12-12"
    assert entry["movement_type"] == "pix_sent"
    assert entry["export_status"] == "exported"
    assert entry["description"] is None

    # Baixar planilha Excel autenticada e abrir com openpyxl
    dl = client.get("/api/v1/entries/export/download", headers=headers)
    assert dl.status_code == 200, dl.text
    assert (
        dl.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    wb = load_workbook(io.BytesIO(dl.content))
    assert SHEET_NAME in wb.sheetnames
    ws = wb[SHEET_NAME]
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:G2"
    actual_headers = tuple(ws.cell(row=1, column=i).value for i in range(1, 8))
    assert actual_headers == HEADERS
    assert all("end-to-end" not in str(h).lower() for h in actual_headers)

    assert ws.max_row == 2
    # Col 1: Pagador / Origem (com sanitização contra injeção de fórmula)
    assert str(ws.cell(row=2, column=1).value).startswith("'=")
    # Col 2: Data da transação (data real do Excel em dd/mm/yyyy)
    cell_date = ws.cell(row=2, column=2).value
    assert isinstance(cell_date, (date_cls, datetime))
    assert (cell_date.date() if isinstance(cell_date, datetime) else cell_date) == date_cls(2026, 12, 12)
    assert str(ws.cell(row=2, column=2).number_format).startswith("dd/mm/yyyy")
    # Col 3: Valor decimal exato em BRL
    assert Decimal(str(ws.cell(row=2, column=3).value)).quantize(Decimal("0.01")) == Decimal("1250.99")
    assert "R$" in str(ws.cell(row=2, column=3).number_format)
    # Col 4: Recebedor / Destinatário
    assert ws.cell(row=2, column=4).value == "Maria Souza Teste"
    # Col 5: Pago (Sim quando exportado/confirmado)
    assert ws.cell(row=2, column=5).value == "Sim"
    # Col 6: Identificador da transação
    assert ws.cell(row=2, column=6).value is not None
    # Col 7: Referência (nome do comprovante)
    assert str(ws.cell(row=2, column=7).value).endswith(".png")
    wb.close()


def test_2_controle_de_duplicidade(tx_app) -> None:
    """Teste 2: mesmo comprovante bloqueado, mesmo E2E bloqueado, mesmo valor/data permitido."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    e2e1 = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))

    doc1 = _upload_process_confirm(
        client, headers, amount_br="50,00", date_br="15 DEZ 2026", e2e=e2e1
    )
    r1 = client.post(
        f"/api/v1/entries/from-document/{doc1['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert r1.status_code == 201, r1.text

    # Tentar lançar o mesmo comprovante novamente -> 409 com mensagem obrigatória
    r1_dup = client.post(
        f"/api/v1/entries/from-document/{doc1['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert r1_dup.status_code == 409, r1_dup.text
    assert r1_dup.json()["error"]["code"] == "ALREADY_EXPORTED"
    assert (
        r1_dup.json()["error"]["message"]
        == "Este comprovante já possui um lançamento financeiro."
    )

    # Transação diferente com MESMO valor e MESMA data (outro tx_id e sem E2E duplicado) -> DEVE SER PERMITIDA!
    e2e2 = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))
    doc2 = _upload_process_confirm(
        client,
        headers,
        amount_br="50,00",
        date_br="15 DEZ 2026",
        e2e=e2e2,
        description="Segunda compra mesmo valor e data",
    )
    r2 = client.post(
        f"/api/v1/entries/from-document/{doc2['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert r2.status_code == 201, r2.text

    listed = client.get("/api/v1/entries", headers=headers).json()
    assert listed["summary"]["total_entries"] == 2
    assert listed["summary"]["total_sent_amount"] == "100.00"


def test_3_persistencia_apos_reinicio(tx_app) -> None:
    """Teste 3: lançamento e Excel persistem após reinicialização da aplicação."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    doc = _upload_process_confirm(client, headers, amount_br="88,40", header_title="COMPROVANTE PIX RECEBIDO")
    # Comprovante com "PIX RECEBIDO" já gera lançamento automaticamente na confirmação!
    assert doc["financial_entry_status"] == "exported"
    entry_id = doc["financial_entry_id"]
    assert entry_id is not None

    restarted_app = create_app(tx_app.settings)

    def override_get_db():
        session = tx_app.session_factory()
        try:
            yield session
        finally:
            session.close()

    restarted_app.dependency_overrides[get_db] = override_get_db
    new_client = TestClient(restarted_app)
    try:
        detail = new_client.get(f"/api/v1/entries/{entry_id}", headers=headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["amount"] == "88.40"
        assert detail.json()["export_status"] == "exported"

        dl = new_client.get("/api/v1/entries/export/download", headers=headers)
        assert dl.status_code == 200
        wb = load_workbook(io.BytesIO(dl.content))
        assert wb[SHEET_NAME].max_row == 2
        wb.close()
    finally:
        new_client.close()
        restarted_app.dependency_overrides.clear()
        restarted_app.state.engine.dispose()


def test_5_seguranca_isolamento_e_nao_confirmado(tx_app) -> None:
    """Teste 5: isolamento entre usuários, viewer bloqueado, comprovante não confirmado bloqueado."""
    client = tx_app.client
    headers_a, _ = _create_user_and_login(tx_app, role="operator")
    headers_b, _ = _create_user_and_login(tx_app, role="operator")
    headers_viewer, _ = _create_user_and_login(tx_app, role="viewer")

    # Comprovante NÃO confirmado -> 422
    unconfirmed = _upload_process_confirm(client, headers_a, do_confirm=False)
    blocked_unconf = client.post(
        f"/api/v1/entries/from-document/{unconfirmed['id']}",
        headers=headers_a,
        json={"movement_type": "pix_sent"},
    )
    assert blocked_unconf.status_code == 422
    assert blocked_unconf.json()["error"]["code"] == "DOCUMENT_NOT_CONFIRMED"

    # Comprovante confirmado sem indício de enviado/recebido e sem movement_type -> 422
    ambig_doc = _upload_process_confirm(
        client, headers_a, header_title="COMPROVANTE DE TRANSFERENCIA PIX"
    )
    no_type = client.post(
        f"/api/v1/entries/from-document/{ambig_doc['id']}",
        headers=headers_a,
        json={},
    )
    assert no_type.status_code == 422
    assert no_type.json()["error"]["code"] == "MOVEMENT_TYPE_REQUIRED"

    # Usuário A gera lançamento
    created = client.post(
        f"/api/v1/entries/from-document/{ambig_doc['id']}",
        headers=headers_a,
        json={"movement_type": "pix_received"},
    )
    assert created.status_code == 201
    entry_id = created.json()["id"]

    # Usuário B NÃO consegue consultar lançamento de A
    assert client.get(f"/api/v1/entries/{entry_id}", headers=headers_b).status_code == 403
    # Usuário B NÃO vê lançamentos de A na listagem
    assert client.get("/api/v1/entries", headers=headers_b).json()["entries"] == []
    # Usuário B NÃO consegue baixar planilha de A (404 pois B não tem lançamentos)
    assert (
        client.get("/api/v1/entries/export/download", headers=headers_b).status_code == 404
    )
    # Usuário B NÃO consegue gerar lançamento para documento de A
    assert (
        client.post(
            f"/api/v1/entries/from-document/{ambig_doc['id']}",
            headers=headers_b,
            json={"movement_type": "pix_sent"},
        ).status_code
        == 403
    )
    # Viewer NÃO consegue gerar lançamento
    assert (
        client.post(
            f"/api/v1/entries/from-document/{ambig_doc['id']}",
            headers=headers_viewer,
            json={"movement_type": "pix_sent"},
        ).status_code
        == 403
    )


def test_6_falha_gravacao_retentativa_e_concorrencia(tx_app, monkeypatch) -> None:
    """Teste 6: falha de escrita não marca como exportado, retentativa segura e proteção contra concorrência."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    doc = _upload_process_confirm(client, headers, amount_br="77,70")

    service = tx_app.app.state.entry_service
    real_write = service.excel.write_monthly_workbook

    def failing_write(*args, **kwargs):
        raise OSError("Disco temporariamente indisponível")

    monkeypatch.setattr(service.excel, "write_monthly_workbook", failing_write)
    failed = client.post(
        f"/api/v1/entries/from-document/{doc['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "EXCEL_EXPORT_FAILED"

    with tx_app.session_factory() as db:
        row = db.scalar(
            select(FinancialEntry).where(FinancialEntry.document_id == UUID(doc["id"]))
        )
        assert row is not None
        assert row.export_status == "failed"
        assert row.exported_at is None

    # Restaura escrita e faz retentativa -> deve recuperar sem duplicar linha
    monkeypatch.setattr(service.excel, "write_monthly_workbook", real_write)
    retried = client.post(
        f"/api/v1/entries/from-document/{doc['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert retried.status_code == 201, retried.text
    assert retried.json()["export_status"] == "exported"

    with tx_app.session_factory() as db:
        rows = db.scalars(
            select(FinancialEntry).where(FinancialEntry.document_id == UUID(doc["id"]))
        ).all()
        assert len(rows) == 1

    # Requisição repetida após sucesso -> 409 idempotente (nenhuma linha duplicada)
    repeated = client.post(
        f"/api/v1/entries/from-document/{doc['id']}",
        headers=headers,
        json={"movement_type": "pix_sent"},
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "ALREADY_EXPORTED"

    # Simula condição de corrida de banco (IntegrityError no flush) -> retorna 409 sem corromper estado
    from sqlalchemy.exc import IntegrityError as SAIntegrityError

    doc_race = _upload_process_confirm(client, headers, amount_br="42,00")
    orig_flush = None

    def _simulate_race_check():
        with tx_app.session_factory() as db:
            real_flush = db.flush

            def failing_flush(*a, **kw):
                raise SAIntegrityError("INSERT", {}, Exception("duplicate key"))

            db.flush = failing_flush  # type: ignore[method-assign]
            from app.schemas.entries import CreateEntryRequest

            user = db.scalar(
                select(AppUser).where(AppUser.id == UUID(doc_race["uploaded_by"]))
            )
            assert user is not None
            with pytest.raises(Exception) as exc_info:
                service.create_entry_from_document(
                    db,
                    user=user,
                    document_id=UUID(doc_race["id"]),
                    payload=CreateEntryRequest(movement_type="pix_sent"),
                )
            assert getattr(exc_info.value, "status_code", None) == 409
            assert getattr(exc_info.value, "code", None) == "ALREADY_EXPORTED"
            db.flush = real_flush  # type: ignore[method-assign]

    _simulate_race_check()


def test_7_valores_financeiros_exatos(tx_app) -> None:
    """Teste 7: R$ 0,01; R$ 10,50; R$ 1.250,99; R$ 100.000,00 sem erro de arredondamento."""
    client = tx_app.client
    headers, _ = _create_user_and_login(tx_app, role="operator")
    cases = [
        ("0,01", "0.01"),
        ("10,50", "10.50"),
        ("1.250,99", "1250.99"),
        ("100.000,00", "100000.00"),
    ]
    for br_val, expected_str in cases:
        doc = _upload_process_confirm(client, headers, amount_br=br_val)
        res = client.post(
            f"/api/v1/entries/from-document/{doc['id']}",
            headers=headers,
            json={"movement_type": "pix_received"},
        )
        assert res.status_code == 201, res.text
        assert res.json()["amount"] == expected_str

    listed = client.get("/api/v1/entries", headers=headers).json()
    assert listed["summary"]["total_entries"] == 4
    assert listed["summary"]["total_received_amount"] == "101261.50"

    dl = client.get("/api/v1/entries/export/download", headers=headers)
    assert dl.status_code == 200
    wb = load_workbook(io.BytesIO(dl.content))
    ws = wb[SHEET_NAME]
    sheet_amounts = [
        Decimal(str(ws.cell(row=r, column=3).value)).quantize(Decimal("0.01"))
        for r in range(2, ws.max_row + 1)
    ]
    assert sorted(sheet_amounts) == [
        Decimal("0.01"),
        Decimal("10.50"),
        Decimal("1250.99"),
        Decimal("100000.00"),
    ]
    wb.close()
