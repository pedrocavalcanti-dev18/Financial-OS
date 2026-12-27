from __future__ import annotations

from hashlib import sha256
import io
from pathlib import Path
import shutil
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

HAS_POPPLER = bool(shutil.which("pdfinfo") and shutil.which("pdftoppm"))

from app.core.errors import AppError
from app.core.security import hash_password, utcnow
from app.models import AppUser, AuditLog, Document

ADMIN_PASSWORD = "AdminDoc006!StrongPass"


def _make_user(tx_app, email: str, role: str, password: str) -> AppUser:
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


def _login(client, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _png_bytes(color=(255, 255, 255), size=(240, 120)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def _jpg_bytes(color=(10, 120, 80), size=(240, 120)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color=color).save(buffer, format="JPEG")
    return buffer.getvalue()


def _pdf_bytes(pages: int = 1, colors=None) -> bytes:
    images = []
    for index in range(pages):
        color = (colors[index] if colors else (255, 255, 255))
        images.append(Image.new("RGB", (400, 220), color=color))
    buffer = io.BytesIO()
    images[0].save(
        buffer,
        format="PDF",
        save_all=True,
        append_images=images[1:],
        resolution=100.0,
    )
    return buffer.getvalue()


def _upload(client, headers, filename, data, content_type):
    return client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (filename, data, content_type)},
    )


def test_upload_png_jpg_and_metadata(tx_app) -> None:
    client = tx_app.client
    admin = _make_user(tx_app, "admin-doc006@financepix.com", "admin", ADMIN_PASSWORD)
    headers = _login(client, admin.email, ADMIN_PASSWORD)

    png = _png_bytes()
    r_png = _upload(client, headers, "sintetico-layout-a.png", png, "image/png")
    assert r_png.status_code == 201, r_png.text
    doc_png = r_png.json()
    assert doc_png["status"] == "uploaded"
    assert doc_png["mime_type"] == "image/png"
    assert doc_png["page_count"] == 1
    assert doc_png["sha256"] == sha256(png).hexdigest()
    assert doc_png["original_filename"] == "sintetico-layout-a.png"
    assert doc_png["uploaded_by"] == str(admin.id)
    assert doc_png["extraction"] is None

    jpg = _jpg_bytes()
    r_jpg = _upload(client, headers, "sintetico-layout-b.jpg", jpg, "image/jpeg")
    assert r_jpg.status_code == 201, r_jpg.text
    assert r_jpg.json()["mime_type"] == "image/jpeg"

    service = tx_app.app.state.document_service
    with tx_app.session_factory() as db:
        docs = db.scalars(
            select(Document).where(Document.uploaded_by == admin.id).order_by(Document.created_at)
        ).all()
        assert len(docs) == 2
        for doc in docs:
            assert service.storage.resolve(doc.storage_key).is_file()
        audit_count = db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == "document.uploaded",
                AuditLog.actor_email == admin.email,
            )
        )
        assert audit_count == 2

    listing = client.get("/api/v1/documents", headers=headers)
    assert listing.status_code == 200
    listed_ids = {item["id"] for item in listing.json()}
    assert {doc_png["id"], r_jpg.json()["id"]}.issubset(listed_ids)

    detail = client.get(f"/api/v1/documents/{doc_png['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == doc_png["id"]
    assert detail.json()["extraction"] is None

    status_resp = client.get(
        f"/api/v1/documents/{doc_png['id']}/status", headers=headers
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "uploaded"

    file_resp = client.get(f"/api/v1/documents/{doc_png['id']}/file", headers=headers)
    assert file_resp.status_code == 200
    assert file_resp.content == png
    assert file_resp.headers["content-type"].startswith("image/png")
    assert file_resp.headers["x-content-type-options"] == "nosniff"

    client.cookies.clear()
    assert client.get("/api/v1/documents").status_code == 401
    assert (
        client.get(f"/api/v1/documents/{doc_png['id']}").status_code == 401
    )


@pytest.mark.skipif(not HAS_POPPLER, reason="Poppler não disponível no host (roda no container)")
def test_upload_pdf_single_and_multipage(tx_app) -> None:
    client = tx_app.client
    admin = _make_user(tx_app, "admin-pdf006@financepix.com", "admin", ADMIN_PASSWORD)
    headers = _login(client, admin.email, ADMIN_PASSWORD)

    pdf1 = _pdf_bytes(1)
    r_pdf1 = _upload(client, headers, "sintetico-layout-review.pdf", pdf1, "application/pdf")
    assert r_pdf1.status_code == 201, r_pdf1.text
    assert r_pdf1.json()["page_count"] == 1
    assert r_pdf1.json()["mime_type"] == "application/pdf"

    pdf2 = _pdf_bytes(2, colors=[(255, 255, 255), (240, 240, 240)])
    r_pdf2 = _upload(client, headers, "sintetico-multipagina.pdf", pdf2, "application/pdf")
    assert r_pdf2.status_code == 201, r_pdf2.text
    assert r_pdf2.json()["page_count"] == 2

    service = tx_app.app.state.document_service
    with tx_app.session_factory() as db:
        admin_row = db.scalar(select(AppUser).where(AppUser.email == admin.email))
        docs = db.scalars(
            select(Document).where(Document.uploaded_by == admin_row.id)
        ).all()
        assert len(docs) == 2
        for doc in docs:
            assert service.storage.resolve(doc.storage_key).is_file()


def test_upload_validation_malicious_limit_and_duplicate(tx_app, monkeypatch) -> None:
    client = tx_app.client
    operator = _make_user(tx_app, "operator-doc006@financepix.com", "operator", "OperatorPass!123")
    headers = _login(client, operator.email, "OperatorPass!123")
    service = tx_app.app.state.document_service

    png = _png_bytes((200, 30, 30), (260, 140))
    first = _upload(client, headers, "unico.png", png, "image/png")
    assert first.status_code == 201, first.text
    first_doc = first.json()

    duplicate = _upload(client, headers, "copia.png", png, "image/png")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE_FILE"
    assert duplicate.json()["error"]["details"]["existing_document_id"] == first_doc["id"]

    fake_type = _upload(client, headers, "fake.png", b"texto qualquer", "image/png")
    assert fake_type.status_code == 400
    assert fake_type.json()["error"]["code"] == "INVALID_FILE_TYPE"

    wrong_ext = _upload(client, headers, "foto.txt", png, "image/png")
    assert wrong_ext.status_code == 400
    assert wrong_ext.json()["error"]["code"] == "INVALID_FILE_TYPE"

    mismatch_ext = _upload(client, headers, "foto.jpg", png, "image/jpeg")
    assert mismatch_ext.status_code == 400
    assert mismatch_ext.json()["error"]["code"] == "INVALID_FILE_TYPE"

    mismatch_mime = _upload(client, headers, "foto.png", png, "text/plain")
    assert mismatch_mime.status_code == 400
    assert mismatch_mime.json()["error"]["code"] == "INVALID_MIME_TYPE"

    corrupt_png = _upload(
        client,
        headers,
        "corrompido.png",
        b"\x89PNG\r\n\x1a\n" + b"garbage-invalido",
        "image/png",
    )
    assert corrupt_png.status_code == 400
    assert corrupt_png.json()["error"]["code"] == "CORRUPT_FILE"

    if HAS_POPPLER:
        corrupt_pdf = _upload(
            client,
            headers,
            "corrompido.pdf",
            b"%PDF-1.4\nconteudo-invalido",
            "application/pdf",
        )
        assert corrupt_pdf.status_code == 400
        assert corrupt_pdf.json()["error"]["code"] == "CORRUPT_FILE"

    monkeypatch.setattr(tx_app.settings, "max_upload_bytes", len(png) - 1)
    too_large = _upload(client, headers, "grande.png", png, "image/png")
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "FILE_TOO_LARGE"
    monkeypatch.setattr(tx_app.settings, "max_upload_bytes", 10 * 1024 * 1024)

    traversal_png = _png_bytes((20, 200, 20), (250, 130))
    traversal = _upload(
        client, headers, "..\\..\\evil.png", traversal_png, "image/png"
    )
    assert traversal.status_code == 201, traversal.text
    doc = traversal.json()
    assert doc["original_filename"] == "evil.png"
    assert "storage_key" not in doc
    storage = service.storage
    with tx_app.session_factory() as db:
        doc_row = db.scalar(select(Document).where(Document.id == UUID(doc["id"])))
        assert doc_row is not None
        resolved = storage.resolve(doc_row.storage_key)
        assert resolved.parent == storage.documents_dir.resolve()
        assert len(doc_row.storage_key) == 36
    with pytest.raises(AppError):
        storage.resolve("../evil.png")
    with pytest.raises(AppError):
        storage.resolve("..\\evil.png")

    with tx_app.session_factory() as db:
        docs = db.scalars(
            select(Document).where(Document.uploaded_by == operator.id)
        ).all()
        assert len(docs) == 2
        assert len(list(storage.documents_dir.iterdir())) == 2
        assert not list(storage.tmp_dir.iterdir())


def test_permissions_and_owner_isolation(tx_app) -> None:
    client = tx_app.client
    admin = _make_user(tx_app, "adminperm006@financepix.com", "admin", ADMIN_PASSWORD)
    operator = _make_user(tx_app, "operatorperm006@financepix.com", "operator", "OperatorPass!123")
    viewer = _make_user(tx_app, "viewerperm006@financepix.com", "viewer", "ViewerPass!123")
    admin_h = _login(client, admin.email, ADMIN_PASSWORD)
    operator_h = _login(client, operator.email, "OperatorPass!123")
    viewer_h = _login(client, viewer.email, "ViewerPass!123")

    png_viewer = _png_bytes((1, 2, 3))
    denied_upload = _upload(client, viewer_h, "viewer.png", png_viewer, "image/png")
    assert denied_upload.status_code == 403

    png_op = _png_bytes((50, 60, 70))
    op_doc = _upload(client, operator_h, "operador.png", png_op, "image/png")
    assert op_doc.status_code == 201, op_doc.text
    op_doc_id = op_doc.json()["id"]

    png_admin = _png_bytes((80, 90, 100))
    admin_doc = _upload(client, admin_h, "admin.png", png_admin, "image/png")
    assert admin_doc.status_code == 201, admin_doc.text
    admin_doc_id = admin_doc.json()["id"]

    assert client.get("/api/v1/documents", headers=viewer_h).json() == []
    assert client.get(f"/api/v1/documents/{op_doc_id}", headers=viewer_h).status_code == 403
    assert client.get(f"/api/v1/documents/{op_doc_id}/file", headers=viewer_h).status_code == 403
    assert client.post(f"/api/v1/documents/{op_doc_id}/process", headers=viewer_h).status_code == 403

    op_list = client.get("/api/v1/documents", headers=operator_h).json()
    assert [d["id"] for d in op_list] == [op_doc_id]
    assert client.get(f"/api/v1/documents/{admin_doc_id}", headers=operator_h).status_code == 403
    assert client.get(f"/api/v1/documents/{admin_doc_id}/file", headers=operator_h).status_code == 403
    assert client.post(f"/api/v1/documents/{admin_doc_id}/process", headers=operator_h).status_code == 403

    # Privacidade estrita (Ordem 007): admin técnico não acessa automaticamente documentos de outros usuários
    admin_list = client.get("/api/v1/documents", headers=admin_h).json()
    admin_ids = {d["id"] for d in admin_list}
    assert admin_doc_id in admin_ids
    assert op_doc_id not in admin_ids
    assert client.get(f"/api/v1/documents/{op_doc_id}", headers=admin_h).status_code == 403
    assert client.get(f"/api/v1/documents/{op_doc_id}/file", headers=admin_h).status_code == 403
    assert client.get(f"/api/v1/documents/{admin_doc_id}", headers=admin_h).status_code == 200
    assert client.get("/api/v1/documents?status=uploaded", headers=admin_h).status_code == 200
    bad_filter = client.get("/api/v1/documents?status=inexistente", headers=admin_h)
    assert bad_filter.status_code == 400
    assert bad_filter.json()["error"]["code"] == "INVALID_STATUS_FILTER"
