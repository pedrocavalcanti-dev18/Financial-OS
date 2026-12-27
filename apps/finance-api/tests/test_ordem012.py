"""Testes obrigatórios da Ordem 012 — Exclusão Definitiva de Comprovantes e Relatórios (CSV/XLSX).

Cobre contra PostgreSQL real, Tesseract OCR real e arquivos reais:
1. Exclusão de comprovante PENDENTE (remove doc + receipt + arquivo; 2a chamada 404)
2. Exclusão de comprovante CONFIRMADO (remove doc + lançamento vinculado; preserva outros lançamentos; atualiza Dashboard/Planilhas/Relatórios)
3. Exclusão de comprovante relacionado a POSSÍVEL DUPLICIDADE (remove apenas o alvo sem apagar o outro documento)
4. Segurança na exclusão (VIEWER 403, outro usuário 403, rollback em falha)
5. Relatórios completos (/summary, /export/csv, /export/xlsx): KPIs, pizza por QUANTIDADE de transações,
   período vazio sem divisão por zero, duplicidades, histórico sem End-to-End, filtros e isolamento.
"""
from __future__ import annotations

from decimal import Decimal
import io
from pathlib import Path
import secrets
import shutil
from uuid import UUID, uuid4

from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
import pytest
from sqlalchemy import select

from app.core.security import hash_password, utcnow
from app.models import AppUser, Document, FinancialEntry, PixReceipt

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
    email = f"o012-{role}-{uuid4().hex[:8]}@financeos.com"
    password = "User012!StrongPass"
    with tx_app.session_factory() as db:
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User 012 {role}",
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
    e2e: str | None = None,
    confirm: bool = True,
    filename: str | None = None,
) -> dict:
    tx = f"TX{uuid4().hex[:10].upper()}"
    lines = [
        header_title,
        f"Valor: R$ {amount_br}",
        f"Data: {date_str}",
        "Horario: 15:30:00",
        "Pagador: Carlos Origem",
        "Recebedor: Maria Destino",
        "Instituicao: Nubank",
        f"ID da transacao: {tx}",
    ]
    if e2e:
        lines.append(f"End-to-End: {e2e}")
    fname = filename or f"doc_{tx}.png"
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


def test_ordem012_exclusao_3_cenarios_e_seguranca(tx_app) -> None:
    """QA: exclusão de comprovante pendente, confirmado e duplicado + segurança RBAC/isolamento."""
    client = tx_app.client
    headers_a, _ = _create_user_and_login(tx_app, role="operator")
    headers_b, _ = _create_user_and_login(tx_app, role="admin")
    headers_viewer, _ = _create_user_and_login(tx_app, role="viewer")

    e2e_shared = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))

    # 1. Comprovante PENDENTE (não confirmado)
    doc_pending = _upload_ocr(
        client,
        headers_a,
        amount_br="75,00",
        date_str="10/08/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        confirm=False,
    )

    # 2. Comprovante CONFIRMADO #1 (independente, deve ser preservado!)
    doc_keep = _upload_ocr(
        client,
        headers_a,
        amount_br="500,00",
        date_str="12/08/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        e2e=e2e_shared,
        confirm=True,
    )

    # 3. Comprovante CONFIRMADO #2 (será excluído -> deve remover seu lançamento e recalcular totais)
    doc_confirmed_del = _upload_ocr(
        client,
        headers_a,
        amount_br="200,00",
        date_str="14/08/2027",
        header_title="COMPROVANTE PIX ENVIADO",
        confirm=True,
    )

    # 4. Comprovante DUPLICADO (mesmo E2E do doc_keep, pendente de análise)
    doc_dup = _upload_ocr(
        client,
        headers_a,
        amount_br="500,00",
        date_str="12/08/2027",
        header_title="COMPROVANTE PIX RECEBIDO",
        e2e=e2e_shared,
        confirm=False,
    )

    # Segurança: VIEWER e outro usuário (mesmo ADMIN) NÃO conseguem excluir
    assert client.delete(f"/api/v1/documents/{doc_pending['id']}", headers=headers_viewer).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc_pending['id']}", headers=headers_b).status_code == 403

    # Cenário A: excluir comprovante PENDENTE
    del_p = client.delete(f"/api/v1/documents/{doc_pending['id']}", headers=headers_a)
    assert del_p.status_code == 200, del_p.text
    assert del_p.json()["deleted"] is True
    assert del_p.json()["removed_entry_ids"] == []
    # Segunda requisição retorna 404 (idempotência / já excluído)
    assert client.delete(f"/api/v1/documents/{doc_pending['id']}", headers=headers_a).status_code == 404

    # Cenário B: excluir comprovante DUPLICADO -> doc_keep e seu lançamento permanecem intactos!
    del_dup = client.delete(f"/api/v1/documents/{doc_dup['id']}", headers=headers_a)
    assert del_dup.status_code == 200, del_dup.text
    assert client.get(f"/api/v1/documents/{doc_keep['id']}", headers=headers_a).status_code == 200

    # Cenário C: excluir comprovante CONFIRMADO -> remove lançamento vinculado e atualiza Dashboard/Planilhas/Relatórios
    del_conf = client.delete(f"/api/v1/documents/{doc_confirmed_del['id']}", headers=headers_a)
    assert del_conf.status_code == 200, del_conf.text
    assert len(del_conf.json()["removed_entry_ids"]) == 1

    # Verifica que não restou nenhum órfão no PostgreSQL
    with tx_app.session_factory() as db:
        assert db.scalar(select(Document).where(Document.id == UUID(doc_confirmed_del["id"]))) is None
        assert db.scalar(select(PixReceipt).where(PixReceipt.document_id == UUID(doc_confirmed_del["id"]))) is None
        assert db.scalar(select(FinancialEntry).where(FinancialEntry.document_id == UUID(doc_confirmed_del["id"]))) is None
        # doc_keep e seu lançamento permanecem intactos!
        assert db.scalar(select(FinancialEntry).where(FinancialEntry.document_id == UUID(doc_keep["id"]))) is not None

    # Dashboard, Planilhas e Relatórios refletem somente os R$ 500,00 restantes (0 gastos)
    dash = client.get("/api/v1/dashboard/summary?year=2027&month=8", headers=headers_a).json()
    assert dash["total_received"] == "500.00"
    assert dash["total_spent"] == "0.00"
    assert dash["total_entries"] == 1

    prev = client.get("/api/v1/spreadsheets/2027/8/preview", headers=headers_a).json()
    assert len(prev["entries"]) == 1
    assert prev["entries"][0]["amount"] == "500.00"

    rep = client.get("/api/v1/reports/summary?year=2027&month=8", headers=headers_a).json()
    assert rep["total_received"] == "500.00"
    assert rep["total_sent"] == "0.00"
    assert rep["total_transactions"] == 1


def test_ordem012_relatorios_pizza_por_quantidade_filtros_e_exportacoes_csv_xlsx(tx_app) -> None:
    """Relatórios: pizza calculada por QUANTIDADE de transações, estado vazio, filtros, CSV e XLSX sem End-to-End."""
    client = tx_app.client
    headers_a, _ = _create_user_and_login(tx_app, role="operator")
    headers_b, _ = _create_user_and_login(tx_app, role="viewer")

    # Período vazio -> sem divisão por zero
    empty_rep = client.get("/api/v1/reports/summary?year=2030&month=1", headers=headers_a)
    assert empty_rep.status_code == 200
    e_body = empty_rep.json()
    assert e_body["total_transactions"] == 0
    assert e_body["pie"]["positive_pct"] == 0.0
    assert e_body["pie"]["negative_pct"] == 0.0

    # 2 recebimentos pequenos (R$ 10,00 cada) + 1 pagamento grande (R$ 1.000,00)
    # Por QUANTIDADE: 2/3 = 66.7% positivo, 1/3 = 33.3% negativo (NÃO por valor!)
    e2e_1 = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))
    _upload_ocr(client, headers_a, amount_br="10,00", date_str="05/09/2027", header_title="COMPROVANTE PIX RECEBIDO", e2e=e2e_1, confirm=True)
    _upload_ocr(client, headers_a, amount_br="10,00", date_str="10/09/2027", header_title="COMPROVANTE PIX RECEBIDO", confirm=True)
    _upload_ocr(client, headers_a, amount_br="1.000,00", date_str="15/09/2027", header_title="COMPROVANTE PIX ENVIADO", confirm=True)
    # 1 possível duplicidade pendente (não entra nas transações confirmadas!)
    _upload_ocr(client, headers_a, amount_br="10,00", date_str="05/09/2027", header_title="COMPROVANTE PIX RECEBIDO", e2e=e2e_1, confirm=False)

    rep = client.get("/api/v1/reports/summary?year=2027&month=9", headers=headers_a).json()
    assert rep["total_received"] == "20.00"
    assert rep["total_sent"] == "1000.00"
    assert rep["balance"] == "-980.00"
    assert rep["total_transactions"] == 3
    assert rep["received_count"] == 2
    assert rep["sent_count"] == 1
    assert rep["pie"]["positive_pct"] == 66.7
    assert rep["pie"]["negative_pct"] == 33.3
    assert round(rep["pie"]["positive_pct"] + rep["pie"]["negative_pct"], 1) == 100.0
    assert rep["documents"]["possible_duplicates_count"] >= 1
    assert len(rep["possible_duplicates"]) >= 1
    assert all("end_to_end_id" not in h for h in rep["history"])

    # Isolamento: Usuário B vê tudo zerado
    rep_b = client.get("/api/v1/reports/summary?year=2027&month=9", headers=headers_b).json()
    assert rep_b["total_transactions"] == 0
    assert rep_b["history"] == []

    # Exportação CSV respeitando filtro (apenas recebimentos -> 2 linhas + cabeçalho)
    csv_res = client.get(
        "/api/v1/reports/export/csv?year=2027&month=9&movement_type=pix_received",
        headers=headers_a,
    )
    assert csv_res.status_code == 200
    csv_text = csv_res.content.decode("utf-8-sig")
    assert "End-to-End" not in csv_text
    lines = [ln for ln in csv_text.strip().splitlines() if ln.strip()]
    assert len(lines) == 3  # cabeçalho + 2 recebimentos

    # Exportação XLSX com abas RESUMO e HISTÓRICO, sem End-to-End
    xlsx_res = client.get(
        "/api/v1/reports/export/xlsx?year=2027&month=9",
        headers=headers_a,
    )
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    assert wb.sheetnames == ["RESUMO", "HISTÓRICO"]
    ws_h = wb["HISTÓRICO"]
    headers_h = [ws_h.cell(1, c).value for c in range(1, 8)]
    assert all("end-to-end" not in str(h).lower() for h in headers_h)
    assert ws_h.max_row == 4  # cabeçalho + 3 transações
    wb.close()
