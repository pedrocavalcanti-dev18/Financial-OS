from __future__ import annotations

import io
import secrets
import shutil
import unicodedata
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.core.security import hash_password, utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import AppUser, AuditLog, Document, PixReceipt, ReceiptHistory

pytestmark = pytest.mark.skipif(
    not (shutil.which("tesseract") and shutil.which("pdftoppm")),
    reason="OCR real requer Tesseract e Poppler instalados (executar no container)",
)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]
FONT_PATH = next((path for path in FONT_CANDIDATES if Path(path).exists()), None)
if FONT_PATH is None:
    pytestmark = pytest.mark.skip(reason="Fonte DejaVu/Arial não encontrada para gerar documentos sintéticos")

ADMIN_EMAIL = "admin-ocr006@financepix.com"
ADMIN_PASSWORD = "AdminOCR006!StrongPass"
NUM_TOKEN = "".join(str(secrets.randbelow(10)) for _ in range(10))
E2E_ID = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))
LAYOUT_A_TX = f"TX{NUM_TOKEN}1234"
LAYOUT_B_TX = f"PIX{NUM_TOKEN}"
LAYOUT_C_TX = f"9{NUM_TOKEN}87"

LAYOUT_A_LINES = [
    "COMPROVANTE DE TRANSFERENCIA PIX",
    "Valor R$ 1.234,56",
    "Data 24/12/2026",
    "Horario 14:35:20",
    "Pagador: Joao Silva Teste",
    "Recebedor: Maria Souza Teste",
    "Instituicao: Nubank",
    f"ID da transacao: {LAYOUT_A_TX}",
    f"End-to-End: {E2E_ID}",
    "Descricao: Pagamento de servico de teste",
]

LAYOUT_B_LINES = [
    "COMPROVANTE PIX ENVIADO",
    "Para: Maria Souza Teste",
    "De: Joao Silva Teste",
    "Valor: 250,00",
    "Data: 23/12/2026 09:15 (BRT)",
    "Instituicao: Itau Unibanco",
    f"Identificador da transacao: {LAYOUT_B_TX}",
    "Descricao: Aluguel teste",
]

LAYOUT_C_LINES = [
    "COMPROVANTE PIX - PAGAMENTO",
    "Pago por: Empresa Teste Ltda",
    "Beneficiario: Fornecedor Teste ME",
    "Total: R$ 89,90",
    "Data: 22/12/2026",
    "Hora: 18:05",
    "Banco: Banco do Brasil",
    f"Numero de controle: {LAYOUT_C_TX}",
]


def _font(size: int = 30) -> ImageFont.FreeTypeFont:
    assert FONT_PATH
    return ImageFont.truetype(FONT_PATH, size)


def _render(
    lines: list[str],
    *,
    width: int = 1200,
    font_size: int = 30,
    line_gap: int = 50,
    background=(255, 255, 255),
    foreground=(0, 0, 0),
) -> Image.Image:
    font = _font(font_size)
    height = 50 + line_gap * len(lines) + 30
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=foreground, font=font)
        y += line_gap
    return image


def _to_bytes(image: Image.Image, fmt: str, **kwargs) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


def _pdf_from_images(images: list[Image.Image]) -> bytes:
    buffer = io.BytesIO()
    images[0].save(
        buffer,
        format="PDF",
        save_all=True,
        append_images=images[1:],
        resolution=120.0,
    )
    return buffer.getvalue()


def _folded(value: str | None) -> str:
    if not value:
        return ""
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()


def _create_admin_and_login(tx_app) -> dict[str, str]:
    with tx_app.session_factory() as db:
        admin = AppUser(
            id=uuid4(),
            email=ADMIN_EMAIL,
            name="Admin OCR",
            password_hash=hash_password(ADMIN_PASSWORD),
            role="admin",
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(admin)
        db.commit()
    login = tx_app.client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _upload(client, headers, filename: str, data: bytes, content_type: str) -> dict:
    response = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (filename, data, content_type)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _process(client, headers, document_id: str) -> dict:
    response = client.post(f"/api/v1/documents/{document_id}/process", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_ocr_png_com_texto_portugues_e_extracao_completa(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)
    image = _render(LAYOUT_A_LINES)
    data = _to_bytes(image, "PNG")
    document = _upload(
        tx_app.client, headers, "sintetico_layout_a.png", data, "image/png"
    )
    assert document["status"] == "uploaded"

    result = _process(tx_app.client, headers, document["id"])
    assert result["status"] in ("extracted", "needs_review")
    assert result["review_status"] == "pending_review"
    extraction = result["extraction"]
    assert extraction is not None
    fields = extraction["fields"]
    assert fields["amount"] == "1234.56"
    assert fields["date"] == "2026-12-24"
    assert fields["time"] == "14:35:20"
    assert "joao" in _folded(fields["payer_name"])
    assert "maria" in _folded(fields["receiver_name"])
    assert "nubank" in _folded(fields["financial_institution"])
    assert fields["transaction_id"] == LAYOUT_A_TX
    assert fields["end_to_end_id"] == E2E_ID
    assert "pagamento" in _folded(fields["description"])
    assert fields["document_type"] == "comprovante_pix"
    assert extraction["ocr_text"] and "PIX" in extraction["ocr_text"].upper()
    assert extraction["confidence"]["amount"] is not None
    assert 0.0 < extraction["confidence"]["amount"] <= 1.0
    assert extraction["metadata"]["ocr"]["engine"] == "tesseract"
    assert extraction["metadata"]["ocr"]["languages"] == "por+eng"
    assert extraction["metadata"]["ocr"]["pages"] == 1
    assert result["processing_duration_ms"] >= 0

    detail = tx_app.client.get(f"/api/v1/documents/{document['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["extraction"]["fields"]["amount"] == "1234.56"
    status_resp = tx_app.client.get(
        f"/api/v1/documents/{document['id']}/status", headers=headers
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["review_status"] == "pending_review"
    file_resp = tx_app.client.get(
        f"/api/v1/documents/{document['id']}/file", headers=headers
    )
    assert file_resp.status_code == 200
    assert file_resp.content == data

    with tx_app.session_factory() as db:
        history = db.scalars(
            select(ReceiptHistory).where(
                ReceiptHistory.receipt_id == extraction["receipt_id"]
            )
        ).all()
        assert any(h.action == "ocr_processed" for h in history)
        assert db.scalar(
            select(AuditLog).where(AuditLog.action == "document.processed").limit(1)
        ) is not None


def test_ocr_jpg_layout_diferente(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)
    image = _render(LAYOUT_C_LINES, font_size=31)
    data = _to_bytes(image, "JPEG", quality=95)
    document = _upload(
        tx_app.client, headers, "sintetico_layout_c.jpg", data, "image/jpeg"
    )
    result = _process(tx_app.client, headers, document["id"])
    fields = result["extraction"]["fields"]
    assert fields["amount"] == "89.90"
    assert fields["date"] == "2026-12-22"
    assert fields["time"] == "18:05"
    assert "empresa" in _folded(fields["payer_name"])
    assert "fornecedor" in _folded(fields["receiver_name"])
    assert "banco do brasil" in _folded(fields["financial_institution"])
    assert fields["transaction_id"] == LAYOUT_C_TX
    assert fields["end_to_end_id"] is None
    assert "end_to_end_id" in result["extraction"]["missing_fields"]
    assert fields["document_type"] == "comprovante_pix"
    assert result["status"] in ("extracted", "needs_review")


def test_ocr_pdf_single_page_e_multipagina(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)
    single_pdf = _pdf_from_images([_render(LAYOUT_B_LINES)])
    doc1 = _upload(
        tx_app.client, headers, "sintetico_layout_b.pdf", single_pdf, "application/pdf"
    )
    assert doc1["page_count"] == 1
    result1 = _process(tx_app.client, headers, doc1["id"])
    fields1 = result1["extraction"]["fields"]
    assert fields1["amount"] == "250.00"
    assert fields1["date"] == "2026-12-23"
    assert fields1["time"] == "09:15"
    assert fields1["timezone"] == "BRT"
    assert "joao" in _folded(fields1["payer_name"])
    assert "maria" in _folded(fields1["receiver_name"])
    assert "itau" in _folded(fields1["financial_institution"])
    assert fields1["transaction_id"] == LAYOUT_B_TX
    assert fields1["document_type"] == "comprovante_pix"

    page_two = _render(
        ["Pagina dois - documento adicional", "Sem dados bancarios nesta pagina"]
    )
    multipage_pdf = _pdf_from_images([_render(LAYOUT_A_LINES), page_two])
    doc2 = _upload(
        tx_app.client,
        headers,
        "sintetico_multipagina.pdf",
        multipage_pdf,
        "application/pdf",
    )
    assert doc2["page_count"] == 2
    result2 = _process(tx_app.client, headers, doc2["id"])
    assert result2["page_count"] == 2
    assert result2["extraction"]["metadata"]["ocr"]["pages"] == 2
    assert result2["extraction"]["fields"]["amount"] == "1234.56"
    ocr_text_folded = _folded(result2["extraction"]["ocr_text"])
    assert "pagina dois" in ocr_text_folded
    assert "documento adicional" in ocr_text_folded


def test_ocr_imagem_rotacionada_e_reprocessamento(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)
    rotated = _render(LAYOUT_A_LINES).rotate(90, expand=True, fillcolor=(255, 255, 255))
    data = _to_bytes(rotated, "PNG")
    document = _upload(tx_app.client, headers, "sintetico_rotacionado.png", data, "image/png")
    result = _process(tx_app.client, headers, document["id"])
    fields = result["extraction"]["fields"]
    assert fields["amount"] == "1234.56"
    assert "joao" in _folded(fields["payer_name"])
    assert fields["transaction_id"] == LAYOUT_A_TX

    quote = _render(LAYOUT_C_LINES)
    doc_rep = _upload(
        tx_app.client,
        headers,
        "sintetico_reprocessar.png",
        _to_bytes(quote, "PNG"),
        "image/png",
    )
    first = _process(tx_app.client, headers, doc_rep["id"])
    receipt_id = first["extraction"]["receipt_id"]

    already = tx_app.client.post(
        f"/api/v1/documents/{doc_rep['id']}/process", headers=headers
    )
    assert already.status_code == 409
    assert already.json()["error"]["code"] == "DOCUMENT_ALREADY_PROCESSED"

    again = tx_app.client.post(
        f"/api/v1/documents/{doc_rep['id']}/reprocess", headers=headers
    )
    assert again.status_code == 200, again.text
    body = again.json()
    assert body["extraction"]["receipt_id"] == receipt_id
    assert body["extraction"]["fields"]["amount"] == "89.90"
    assert body["extraction"]["fields"]["transaction_id"] == LAYOUT_C_TX
    with tx_app.session_factory() as db:
        history = db.scalars(
            select(ReceiptHistory).where(ReceiptHistory.receipt_id == receipt_id)
        ).all()
        actions = [h.action for h in history]
        assert "ocr_processed" in actions
        assert "reprocessed" in actions
        assert db.scalar(
            select(AuditLog).where(AuditLog.action == "document.reprocessed").limit(1)
        ) is not None


def test_ocr_ilegivel_e_campos_ausentes_nao_inventam(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)

    # Documento ilegível: ruído/cinza sem texto estruturado.
    noise = Image.effect_noise((600, 300), 90).convert("RGB")
    doc_blank = _upload(
        tx_app.client,
        headers,
        "sintetico_ilegivel.png",
        _to_bytes(noise, "PNG"),
        "image/png",
    )
    result_blank = _process(tx_app.client, headers, doc_blank["id"])
    assert result_blank["status"] in ("needs_review", "failed")
    assert result_blank["review_status"] == "pending_review"
    fields_blank = result_blank["extraction"]["fields"]
    for name in (
        "amount",
        "date",
        "time",
        "payer_name",
        "receiver_name",
        "financial_institution",
        "transaction_id",
        "end_to_end_id",
        "description",
    ):
        assert fields_blank[name] is None, name
    assert len(result_blank["extraction"]["missing_fields"]) >= 8
    assert result_blank["extraction"]["alerts"]

    incomplete = _render(
        ["COMPROVANTE PIX", "Valor: R$ 10,00", "Data: 24/12/2026"]
    )
    doc_inc = _upload(
        tx_app.client,
        headers,
        "sintetico_incompleto.png",
        _to_bytes(incomplete, "PNG"),
        "image/png",
    )
    result_inc = _process(tx_app.client, headers, doc_inc["id"])
    assert result_inc["status"] == "needs_review"
    assert result_inc["review_status"] == "pending_review"
    fields_inc = result_inc["extraction"]["fields"]
    assert fields_inc["amount"] == "10.00"
    assert fields_inc["date"] == "2026-12-24"
    for name in (
        "time",
        "payer_name",
        "receiver_name",
        "financial_institution",
        "transaction_id",
        "end_to_end_id",
        "description",
    ):
        assert fields_inc[name] is None, name
    missing = result_inc["extraction"]["missing_fields"]
    for name in ("payer_name", "receiver_name", "transaction_id"):
        assert name in missing
    assert result_inc["extraction"]["alerts"]


def test_ocr_transacao_duplicada_e_persistencia_apos_restart(tx_app) -> None:
    headers = _create_admin_and_login(tx_app)

    doc1 = _upload(
        tx_app.client,
        headers,
        "sintetico_original.png",
        _to_bytes(_render(LAYOUT_B_LINES), "PNG"),
        "image/png",
    )
    result1 = _process(tx_app.client, headers, doc1["id"])
    first_receipt_id = result1["extraction"]["receipt_id"]

    duplicate_lines = list(LAYOUT_B_LINES) + [
        "Descricao: Teste de possivel duplicidade"
    ]
    doc2 = _upload(
        tx_app.client,
        headers,
        "sintetico_duplicado.png",
        _to_bytes(_render(duplicate_lines, background=(252, 252, 250)), "PNG"),
        "image/png",
    )
    result2 = _process(tx_app.client, headers, doc2["id"])
    assert result2["review_status"] == "possible_duplicate"
    assert result2["status"] == "needs_review"
    assert any("duplicidade" in alert.lower() for alert in result2["extraction"]["alerts"])
    with tx_app.session_factory() as db:
        receipt = db.scalar(
            select(PixReceipt).where(
                PixReceipt.id == UUID(result2["extraction"]["receipt_id"])
            )
        )
        assert receipt is not None
        assert str(receipt.duplicate_of_receipt_id) == first_receipt_id

    # Simula reinício do app: nova aplicação sobre a mesma sessão/transação do PostgreSQL.
    new_app = create_app(tx_app.settings)

    def override_get_db():
        session = tx_app.session_factory()
        try:
            yield session
        finally:
            session.close()

    new_app.dependency_overrides[get_db] = override_get_db
    new_client = TestClient(new_app)
    try:
        persisted = new_client.get(
            f"/api/v1/documents/{doc1['id']}", headers=headers
        )
        assert persisted.status_code == 200, persisted.text
        assert persisted.json()["status"] == result1["status"]
        assert persisted.json()["extraction"]["fields"]["amount"] == "250.00"
        assert persisted.json()["extraction"]["fields"]["transaction_id"] == LAYOUT_B_TX
        file_after = new_client.get(
            f"/api/v1/documents/{doc1['id']}/file", headers=headers
        )
        assert file_after.status_code == 200
    finally:
        new_client.close()
        new_app.dependency_overrides.clear()
        new_app.state.engine.dispose()


def _make_role_user(tx_app, email: str, role: str, password: str):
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
        db.refresh(user)
        return user


def _login_headers(client, email: str, password: str) -> tuple[dict[str, str], dict]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


def test_review_edit_confirm_history_filters_and_permissions(tx_app) -> None:
    client = tx_app.client
    admin_headers = _create_admin_and_login(tx_app)
    admin_me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    admin_id = admin_me["id"]

    viewer_email = f"viewer-rev-{uuid4().hex[:8]}@financepix.com"
    _make_role_user(tx_app, viewer_email, "viewer", "ViewerReview!123")
    viewer_headers, _ = _login_headers(client, viewer_email, "ViewerReview!123")

    image = _render(LAYOUT_A_LINES)
    document = _upload(
        client,
        admin_headers,
        "revisao_confirmacao.png",
        _to_bytes(image, "PNG"),
        "image/png",
    )
    processed = _process(client, admin_headers, document["id"])
    assert processed["status"] == "extracted"
    original_fields = processed["extraction"]["fields"]
    assert original_fields["amount"] == "1234.56"
    original_history = client.get(
        f"/api/v1/documents/{document['id']}/history", headers=admin_headers
    )
    assert original_history.status_code == 200, original_history.text
    assert "ocr_processed" in {
        event["action"] for event in original_history.json()["events"]
    }

    unauthorized = TestClient(tx_app.app)
    try:
        assert (
            unauthorized.patch(
                f"/api/v1/documents/{document['id']}/review",
                json={"amount": "10.00"},
            ).status_code
            == 401
        )
        assert (
            unauthorized.post(
                f"/api/v1/documents/{document['id']}/confirm"
            ).status_code
            == 401
        )
        assert (
            unauthorized.get(
                f"/api/v1/documents/{document['id']}/history"
            ).status_code
            == 401
        )
    finally:
        unauthorized.close()

    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=viewer_headers,
            json={"amount": "10.00"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/documents/{document['id']}/confirm", headers=viewer_headers
        ).status_code
        == 403
    )

    new_tx = f"REV{uuid4().hex[:12].upper()}"
    new_e2e = "E" + uuid4().hex.upper()[:31]
    review_payload = {
        "amount": "99.90",
        "date": "2026-12-26",
        "time": "08:15",
        "timezone": "BRT",
        "payer_name": "Pagador Revisado",
        "receiver_name": "Recebedor Revisado",
        "financial_institution": "Banco Revisado",
        "transaction_id": new_tx,
        "end_to_end_id": new_e2e,
        "description": "Descricao revisada manualmente",
    }
    reviewed = client.patch(
        f"/api/v1/documents/{document['id']}/review",
        headers=admin_headers,
        json=review_payload,
    )
    assert reviewed.status_code == 200, reviewed.text
    reviewed_body = reviewed.json()
    fields = reviewed_body["extraction"]["fields"]
    assert fields["amount"] == "99.90"
    assert fields["date"] == "2026-12-26"
    assert fields["time"] == "08:15"
    assert fields["timezone"] == "BRT"
    assert fields["occurred_at"] == "2026-12-26T08:15:00-03:00"
    assert fields["payer_name"] == "Pagador Revisado"
    assert fields["receiver_name"] == "Recebedor Revisado"
    assert fields["financial_institution"] == "Banco Revisado"
    assert fields["transaction_id"] == new_tx
    assert fields["end_to_end_id"] == new_e2e
    assert fields["description"] == "Descricao revisada manualmente"
    assert reviewed_body["status"] == "extracted"
    assert reviewed_body["extraction"]["review_status"] == "pending_review"
    assert reviewed_body["extraction"]["missing_fields"] == []
    assert reviewed_body["extraction"]["confirmed_by"] is None
    assert reviewed_body["extraction"]["metadata"]["manual_review"]["edit_count"] == 1
    assert "amount" in reviewed_body["extraction"]["metadata"]["manual_review"]["edited_fields"]

    history = client.get(
        f"/api/v1/documents/{document['id']}/history", headers=admin_headers
    )
    assert history.status_code == 200, history.text
    events = history.json()["events"]
    edit_event = next(event for event in events if event["action"] == "fields_updated")
    assert edit_event["actor_email"] == admin_me["email"]
    assert edit_event["before_data"]["amount"] == "1234.56"
    assert edit_event["after_data"]["amount"] == "99.90"

    today = utcnow().date().isoformat()
    filtered = client.get(
        f"/api/v1/documents?status=extracted&review_status=pending_review"
        f"&date_from={today}&date_to={today}",
        headers=admin_headers,
    )
    assert filtered.status_code == 200, filtered.text
    assert document["id"] in {item["id"] for item in filtered.json()}
    assert client.get(
        "/api/v1/documents?date_from=2099-01-01", headers=admin_headers
    ).json() == []
    assert client.get(
        "/api/v1/documents?date_from=2026-12-25&date_to=2026-12-24",
        headers=admin_headers,
    ).status_code == 400
    assert client.get(
        "/api/v1/documents?date_from=invalido", headers=admin_headers
    ).json()["error"]["code"] == "INVALID_DATE_FILTER"
    assert client.get(
        "/api/v1/documents?review_status=invalido", headers=admin_headers
    ).json()["error"]["code"] == "INVALID_REVIEW_STATUS_FILTER"

    confirmed = client.post(
        f"/api/v1/documents/{document['id']}/confirm", headers=admin_headers
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmed_body = confirmed.json()
    assert confirmed_body["status"] == "confirmed"
    assert confirmed_body["extraction"]["review_status"] == "confirmed"
    assert confirmed_body["extraction"]["confirmed_by"] == admin_id
    assert confirmed_body["extraction"]["confirmed_by_name"] == admin_me["name"]
    assert confirmed_body["extraction"]["confirmed_at"] is not None
    assert confirmed_body["extraction"]["metadata"]["confirmation"]["confirmed_by"] == admin_id

    assert (
        client.post(
            f"/api/v1/documents/{document['id']}/confirm", headers=admin_headers
        ).json()["error"]["code"]
        == "DOCUMENT_ALREADY_CONFIRMED"
    )
    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=admin_headers,
            json={"amount": "1.00"},
        ).json()["error"]["code"]
        == "DOCUMENT_ALREADY_CONFIRMED"
    )
    assert (
        client.post(
            f"/api/v1/documents/{document['id']}/reprocess", headers=admin_headers
        ).json()["error"]["code"]
        == "INVALID_DOCUMENT_STATUS"
    )

    history_after = client.get(
        f"/api/v1/documents/{document['id']}/history", headers=admin_headers
    ).json()["events"]
    assert [event["action"] for event in history_after] == [
        "ocr_processed",
        "fields_updated",
        "confirmed",
    ]
    confirm_event = history_after[-1]
    assert confirm_event["before_data"]["review_status"] == "pending_review"
    assert confirm_event["after_data"]["review_status"] == "confirmed"
    assert confirm_event["after_data"]["confirmed_by"] == admin_id

    confirmed_filter = client.get(
        f"/api/v1/documents?status=confirmed&review_status=confirmed"
        f"&date_from={today}&date_to={today}",
        headers=admin_headers,
    )
    assert confirmed_filter.status_code == 200
    assert document["id"] in {item["id"] for item in confirmed_filter.json()}

    with tx_app.session_factory() as db:
        receipt = db.scalar(
            select(PixReceipt).where(PixReceipt.document_id == UUID(document["id"]))
        )
        assert receipt is not None
        assert receipt.review_status == "confirmed"
        assert str(receipt.confirmed_by) == admin_id
        assert receipt.confirmed_at is not None
        history_rows = db.scalars(
            select(ReceiptHistory)
            .where(ReceiptHistory.receipt_id == receipt.id)
            .order_by(ReceiptHistory.id.asc())
        ).all()
        assert [row.action for row in history_rows] == [
            "ocr_processed",
            "fields_updated",
            "confirmed",
        ]
        actions = {
            row.action
            for row in db.scalars(
                select(AuditLog).where(AuditLog.entity_id == document["id"])
            ).all()
        }
        assert {"document.review_updated", "document.confirmed"} <= actions


def test_review_incomplete_blocks_confirm_and_edit_enables(tx_app) -> None:
    client = tx_app.client
    headers = _create_admin_and_login(tx_app)
    incomplete = _render(
        ["COMPROVANTE PIX", "Valor: R$ 10,00", "Data: 24/12/2026"]
    )
    document = _upload(
        client,
        headers,
        "revisao_incompleto.png",
        _to_bytes(incomplete, "PNG"),
        "image/png",
    )
    processed = _process(client, headers, document["id"])
    assert processed["status"] == "needs_review"
    assert processed["extraction"]["review_status"] == "pending_review"
    assert "payer_name" in processed["extraction"]["missing_fields"]

    blocked = client.post(
        f"/api/v1/documents/{document['id']}/confirm", headers=headers
    )
    assert blocked.status_code == 422, blocked.text
    assert blocked.json()["error"]["code"] == "INCOMPLETE_REVIEW"
    missing = blocked.json()["error"]["details"]["missing_fields"]
    for field in ("time", "payer_name", "receiver_name", "financial_institution", "transaction_id"):
        assert field in missing

    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=headers,
            json={"amount": "abc"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=headers,
            json={"date": "31/02/2026"},
        ).json()["error"]["code"]
        == "INVALID_DATE"
    )
    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=headers,
            json={"time": "25:99"},
        ).json()["error"]["code"]
        == "INVALID_TIME"
    )
    assert (
        client.patch(
            f"/api/v1/documents/{document['id']}/review",
            headers=headers,
            json={"timezone": "XYZ"},
        ).json()["error"]["code"]
        == "INVALID_TIMEZONE"
    )

    cleared = client.patch(
        f"/api/v1/documents/{document['id']}/review",
        headers=headers,
        json={"amount": None, "payer_name": "Pagador Parcial"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["extraction"]["fields"]["amount"] is None
    assert cleared.json()["status"] == "needs_review"
    assert "amount" in cleared.json()["extraction"]["missing_fields"]
    still_blocked = client.post(
        f"/api/v1/documents/{document['id']}/confirm", headers=headers
    )
    assert still_blocked.status_code == 422
    assert "amount" in still_blocked.json()["error"]["details"]["missing_fields"]

    new_tx = f"EDIT{uuid4().hex[:10].upper()}"
    new_e2e = "E" + uuid4().hex.upper()[:31]
    completed = client.patch(
        f"/api/v1/documents/{document['id']}/review",
        headers=headers,
        json={
            "amount": "25,50",
            "time": "12:00",
            "timezone": "BRT",
            "payer_name": "Pagador Editado",
            "receiver_name": "Recebedor Editado",
            "financial_institution": "Banco Editado",
            "transaction_id": new_tx,
            "end_to_end_id": new_e2e,
            "description": "Descricao editada",
        },
    )
    assert completed.status_code == 200, completed.text
    completed_body = completed.json()
    assert completed_body["status"] == "extracted"
    assert completed_body["extraction"]["fields"]["amount"] == "25.50"
    assert completed_body["extraction"]["fields"]["occurred_at"] == "2026-12-24T12:00:00-03:00"
    assert completed_body["extraction"]["missing_fields"] == []
    assert completed_body["extraction"]["metadata"]["manual_review"]["edit_count"] == 2

    confirmed = client.post(
        f"/api/v1/documents/{document['id']}/confirm", headers=headers
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["extraction"]["fields"]["transaction_id"] == new_tx


def test_review_duplicate_confirm_blocked_and_resolved_by_edit(tx_app) -> None:
    client = tx_app.client
    headers = _create_admin_and_login(tx_app)

    first = _upload(
        client,
        headers,
        "revisao_duplicidade_original.png",
        _to_bytes(_render(LAYOUT_B_LINES), "PNG"),
        "image/png",
    )
    first_processed = _process(client, headers, first["id"])
    assert first_processed["status"] == "extracted"
    first_confirmed = client.post(
        f"/api/v1/documents/{first['id']}/confirm", headers=headers
    )
    assert first_confirmed.status_code == 200, first_confirmed.text
    assert first_confirmed.json()["status"] == "confirmed"

    second_lines = list(LAYOUT_B_LINES) + ["Descricao: copia para revisao"]
    second = _upload(
        client,
        headers,
        "revisao_duplicidade_copia.png",
        _to_bytes(_render(second_lines, background=(252, 252, 250)), "PNG"),
        "image/png",
    )
    second_processed = _process(client, headers, second["id"])
    assert second_processed["status"] == "needs_review"
    assert second_processed["extraction"]["review_status"] == "possible_duplicate"
    assert any(
        "duplicidade" in alert.lower()
        for alert in second_processed["extraction"]["alerts"]
    )

    duplicate_confirm = client.post(
        f"/api/v1/documents/{second['id']}/confirm", headers=headers
    )
    assert duplicate_confirm.status_code == 409, duplicate_confirm.text
    assert duplicate_confirm.json()["error"]["code"] == "DUPLICATE_TRANSACTION"

    duplicate_history = client.get(
        f"/api/v1/documents/{second['id']}/history", headers=headers
    ).json()["events"]
    assert duplicate_history[-1]["action"] == "duplicate_blocked"

    new_tx = f"UNIQ{uuid4().hex[:12].upper()}"
    new_e2e = "E" + uuid4().hex.upper()[:31]
    resolved = client.patch(
        f"/api/v1/documents/{second['id']}/review",
        headers=headers,
        json={"transaction_id": new_tx, "end_to_end_id": new_e2e},
    )
    assert resolved.status_code == 200, resolved.text
    resolved_body = resolved.json()
    assert resolved_body["extraction"]["review_status"] == "pending_review"
    assert resolved_body["status"] == "extracted"
    assert resolved_body["extraction"]["fields"]["transaction_id"] == new_tx

    confirmed_second = client.post(
        f"/api/v1/documents/{second['id']}/confirm", headers=headers
    )
    assert confirmed_second.status_code == 200, confirmed_second.text
    assert confirmed_second.json()["status"] == "confirmed"

    with tx_app.session_factory() as db:
        confirmed_receipts = db.scalars(
            select(PixReceipt).where(
                PixReceipt.document_id.in_(
                    [UUID(first["id"]), UUID(second["id"])]
                )
            )
        ).all()
        assert len(confirmed_receipts) == 2
        assert {row.review_status for row in confirmed_receipts} == {"confirmed"}
        assert {row.transaction_id for row in confirmed_receipts} == {
            LAYOUT_B_TX,
            new_tx,
        }


def test_nubank_ocr_real_e_persistencia_revisao_e_reprocessamento(tx_app) -> None:
    """Testa comprovante sintético Nubank (ORIGEM/DESTINO + data textual),
    persistência real de edição manual (incluindo occurred_at no PostgreSQL),
    preservação no reprocessamento, isolamento entre usuários e sobrevivência ao restart.
    """
    client = tx_app.client
    owner_email = f"op-nubank-{uuid4().hex[:8]}@financepix.com"
    other_email = f"op-other-{uuid4().hex[:8]}@financepix.com"
    _make_role_user(tx_app, owner_email, "operator", "OpNubank!12345")
    _make_role_user(tx_app, other_email, "operator", "OpOther!12345")
    owner_headers, _ = _login_headers(client, owner_email, "OpNubank!12345")
    other_headers, _ = _login_headers(client, other_email, "OpOther!12345")

    nu_e2e = "E" + "".join(str(secrets.randbelow(10)) for _ in range(31))
    nubank_lines = [
        "Comprovante de transferencia",
        "12 DEZ 2026 - 14:35:20",
        "Valor",
        "R$ 349,90",
        "Tipo de transferencia",
        "Pix",
        "Destino",
        "Nome",
        "Maria Clara Oliveira",
        "Instituicao",
        "ITAU UNIBANCO S.A.",
        "Origem",
        "Nome",
        "Joao Pedro Santos",
        "Instituicao",
        "NU PAGAMENTOS - IP",
        "ID da transacao",
        nu_e2e,
    ]
    doc = _upload(
        client,
        owner_headers,
        "sintetico_nubank_ordem0061.png",
        _to_bytes(_render(nubank_lines), "PNG"),
        "image/png",
    )
    processed = _process(client, owner_headers, doc["id"])
    ext = processed["extraction"]
    fields = ext["fields"]
    assert fields["amount"] == "349.90"
    assert fields["date"] == "2026-12-12"
    assert fields["time"] == "14:35:20"
    assert "joao" in _folded(fields["payer_name"])
    assert "maria" in _folded(fields["receiver_name"])
    assert fields["financial_institution"] == "Nubank"
    assert fields["transaction_id"] == nu_e2e
    assert ext["metadata"]["bank_profile"]["id"] == "nubank"
    assert ext["metadata"]["bank_profile"]["field_labels"] == {
        "payer_name": "Origem",
        "receiver_name": "Destino",
    }

    # Edição manual de vários campos e persistência real no PostgreSQL
    edited_payload = {
        "amount": "512,75",
        "date": "2026-12-18",
        "time": "16:45:10",
        "timezone": "BRT",
        "payer_name": "Joao Pedro Revisado",
        "receiver_name": "Maria Clara Revisada",
        "financial_institution": "Nubank",
        "description": "Pagamento consultoria revisado",
    }
    saved = client.patch(
        f"/api/v1/documents/{doc['id']}/review",
        headers=owner_headers,
        json=edited_payload,
    )
    assert saved.status_code == 200, saved.text
    saved_fields = saved.json()["extraction"]["fields"]
    assert saved_fields["amount"] == "512.75"
    assert saved_fields["date"] == "2026-12-18"
    assert saved_fields["time"] == "16:45:10"
    assert saved_fields["timezone"] == "BRT"
    assert saved_fields["occurred_at"] == "2026-12-18T16:45:10-03:00"
    assert saved_fields["payer_name"] == "Joao Pedro Revisado"
    assert saved_fields["receiver_name"] == "Maria Clara Revisada"
    assert saved_fields["description"] == "Pagamento consultoria revisado"

    # Verifica persistência direta na tabela PostgreSQL (incluindo coluna occurred_at!)
    with tx_app.session_factory() as db:
        receipt = db.scalar(
            select(PixReceipt).where(PixReceipt.document_id == UUID(doc["id"]))
        )
        assert receipt is not None
        assert str(receipt.amount) == "512.75"
        assert receipt.payer_name == "Joao Pedro Revisado"
        assert receipt.receiver_name == "Maria Clara Revisada"
        assert receipt.description == "Pagamento consultoria revisado"
        assert receipt.occurred_at is not None
        assert receipt.occurred_at.date().isoformat() == "2026-12-18"

    # Outro usuário não pode acessar nem editar o comprovante
    assert (
        client.get(f"/api/v1/documents/{doc['id']}", headers=other_headers).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/documents/{doc['id']}/review",
            headers=other_headers,
            json={"amount": "1.00"},
        ).status_code
        == 403
    )

    # Reprocessar OCR padrão PRESERVA edições manuais
    reprocessed_keep = client.post(
        f"/api/v1/documents/{doc['id']}/reprocess", headers=owner_headers
    )
    assert reprocessed_keep.status_code == 200, reprocessed_keep.text
    kept_fields = reprocessed_keep.json()["extraction"]["fields"]
    assert kept_fields["amount"] == "512.75"
    assert kept_fields["date"] == "2026-12-18"
    assert kept_fields["payer_name"] == "Joao Pedro Revisado"
    assert kept_fields["description"] == "Pagamento consultoria revisado"

    # Simula reinício do backend e confirma que os dados editados continuam persistidos
    restarted_app = create_app(tx_app.settings)

    def override_get_db():
        session = tx_app.session_factory()
        try:
            yield session
        finally:
            session.close()

    restarted_app.dependency_overrides[get_db] = override_get_db
    restarted_client = TestClient(restarted_app)
    try:
        reloaded = restarted_client.get(
            f"/api/v1/documents/{doc['id']}", headers=owner_headers
        )
        assert reloaded.status_code == 200, reloaded.text
        rf = reloaded.json()["extraction"]["fields"]
        assert rf["amount"] == "512.75"
        assert rf["date"] == "2026-12-18"
        assert rf["time"] == "16:45:10"
        assert rf["payer_name"] == "Joao Pedro Revisado"
        assert rf["receiver_name"] == "Maria Clara Revisada"
        assert rf["description"] == "Pagamento consultoria revisado"
    finally:
        restarted_client.close()
        restarted_app.dependency_overrides.clear()
        restarted_app.state.engine.dispose()

    # Reprocessar com overwrite_manual=true substitui pelos dados originais do OCR
    reprocessed_overwrite = client.post(
        f"/api/v1/documents/{doc['id']}/reprocess?overwrite_manual=true",
        headers=owner_headers,
    )
    assert reprocessed_overwrite.status_code == 200, reprocessed_overwrite.text
    over_fields = reprocessed_overwrite.json()["extraction"]["fields"]
    assert over_fields["amount"] == "349.90"
    assert over_fields["date"] == "2026-12-12"
    assert "joao" in _folded(over_fields["payer_name"])
    assert over_fields["payer_name"] != "Joao Pedro Revisado"
