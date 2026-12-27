"""Testes obrigatórios da Ordem 029 — Persistência de planilhas mensais no Supabase Storage."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import io
from pathlib import Path
from uuid import UUID, uuid4

from openpyxl import load_workbook
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password, utcnow
from app.models import (
    AppUser,
    Document,
    Export,
    FinancialEntry,
    MonthlySpreadsheet,
    PixReceipt,
    UserSession,
)
from app.services.debts import DebtService, MonthlySpreadsheetManager
from app.services.entries import FinancialEntryService
from app.services.storage import (
    XLSX_CONTENT_TYPE,
    ExportStorage,
    build_export_storage,
)
from app.services.workspaces import WorkspaceService


class _FakeSupabaseExportsClient:
    """Stub em memória do SupabaseStorageClient para testar finance-exports."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.upload_calls: list[tuple[str, str, bool]] = []
        self.download_calls: list[tuple[str, str]] = []
        self.fail_upload: bool = False
        self.fail_download: bool = False

    def upload_bytes(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        upsert: bool = True,
    ) -> None:
        self.upload_calls.append((bucket, object_key, upsert))
        if self.fail_upload:
            raise AppError(
                502,
                "STORAGE_UPLOAD_FAILED",
                "Falha ao enviar arquivo ao armazenamento em nuvem",
            )
        self.objects[(bucket, object_key)] = (data, content_type)

    def download_bytes(self, *, bucket: str, object_key: str) -> bytes | None:
        self.download_calls.append((bucket, object_key))
        if self.fail_download:
            raise AppError(
                502,
                "STORAGE_DOWNLOAD_FAILED",
                "Falha ao recuperar arquivo do armazenamento em nuvem",
            )
        entry = self.objects.get((bucket, object_key))
        return entry[0] if entry is not None else None

    def delete_object(self, *, bucket: str, object_key: str) -> bool:
        return self.objects.pop((bucket, object_key), None) is not None


def _create_user_and_token(
    tx_app, *, email: str, role: str = "admin"
) -> tuple[AppUser, str]:
    with tx_app.session_factory() as db:
        now = utcnow()
        user = AppUser(
            id=uuid4(),
            email=email,
            name=f"User {role}",
            password_hash=hash_password("SenhaForte12345"),
            role=role,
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


def _seed_exported_entry(
    tx_app, *, user_id: UUID, year: int = 2026, month: int = 8, amount: str = "250.00"
) -> FinancialEntry:
    with tx_app.session_factory() as db:
        owner = db.get(AppUser, user_id)
        assert owner is not None
        ws_id = owner.active_workspace_id
        assert ws_id is not None
        doc = Document(
            id=uuid4(),
            uploaded_by=user_id,
            workspace_id=ws_id,
            original_filename="comprovante.png",
            storage_key=f"{uuid4().hex}.png",
            mime_type="image/png",
            size_bytes=1234,
            sha256=uuid4().hex * 2,
            status="processed",
        )
        db.add(doc)
        db.flush()

        receipt = PixReceipt(
            id=uuid4(),
            document_id=doc.id,
            workspace_id=ws_id,
            review_status="confirmed",
            confirmed_by=user_id,
            confirmed_at=utcnow(),
            payer_name="Pagador Teste",
            receiver_name="Recebedor Teste",
            amount=Decimal(amount),
            occurred_at=utcnow(),
            transaction_id=f"E{uuid4().hex[:20]}",
        )
        db.add(receipt)
        db.flush()

        entry = FinancialEntry(
            id=uuid4(),
            user_id=user_id,
            workspace_id=ws_id,
            document_id=doc.id,
            receipt_id=receipt.id,
            created_by=user_id,
            entry_date=date(year, month, 15),
            amount=Decimal(amount),
            movement_type="pix_sent",
            payer_name="Pagador Teste",
            receiver_name="Recebedor Teste",
            financial_institution="Banco Teste",
            transaction_id=receipt.transaction_id,
            source_filename="comprovante.png",
            source_sha256=doc.sha256,
            export_status="exported",
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry


def _wire_supabase_exports(
    tx_app, fake_client: _FakeSupabaseExportsClient, storage_dir: Path | None = None
) -> MonthlySpreadsheetManager:
    cloud_settings = tx_app.settings.model_copy(
        update={
            "storage_backend": "supabase",
            "supabase_url": "https://demo.supabase.co",
            "supabase_service_role_key": "test-service-role-key",
            "supabase_bucket_exports": "finance-exports",
            "storage_dir": str(storage_dir) if storage_dir else tx_app.settings.storage_dir,
        }
    )
    export_storage = ExportStorage(
        settings=cloud_settings,
        client=fake_client,  # type: ignore[arg-type]
    )
    sheet_manager = MonthlySpreadsheetManager(cloud_settings, storage=export_storage)
    tx_app.app.state.sheet_manager = sheet_manager
    tx_app.app.state.entry_service = FinancialEntryService(
        cloud_settings, sheets=sheet_manager
    )
    tx_app.app.state.debt_service = DebtService(cloud_settings, sheets=sheet_manager)
    return sheet_manager


def test_ordem029_factory_e_validacao_de_chaves(tmp_path: Path) -> None:
    local_settings = Settings(
        database_url="postgresql://u:p@localhost:5432/db",
        jwt_secret="x" * 40,
        storage_backend="local",
        storage_dir=str(tmp_path),
    )
    local_storage = build_export_storage(local_settings)
    assert not local_storage.is_remote

    cloud_settings = Settings(
        database_url="postgresql://u:p@localhost:5432/db",
        jwt_secret="x" * 40,
        storage_backend="supabase",
        supabase_url="https://demo.supabase.co",
        supabase_service_role_key="service-role-test",
        supabase_bucket_exports="finance-exports",
    )
    cloud_storage = build_export_storage(cloud_settings)
    assert cloud_storage.is_remote

    with pytest.raises(AppError) as exc_info:
        cloud_storage.get_bytes("../etc/passwd")
    assert exc_info.value.code == "INVALID_EXPORT_KEY"

    with pytest.raises(AppError) as exc_info2:
        cloud_storage.put_bytes("exports/not-a-uuid/2026/2026-08.xlsx", b"abc")
    assert exc_info2.value.code == "INVALID_EXPORT_KEY"


def test_ordem029_geracao_upload_recuperacao_e_compatibilidade_endpoints(tx_app, tmp_path: Path) -> None:
    fake = _FakeSupabaseExportsClient()
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "ephemeral_render")

    user, token = _create_user_and_token(
        tx_app, email=f"admin_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    _seed_exported_entry(tx_app, user_id=user.id, year=2026, month=8, amount="199.90")
    headers = {"Authorization": f"Bearer {token}"}

    # 1 e 2. Rebuild gera planilha com openpyxl e faz upload para bucket privado finance-exports
    rebuild = tx_app.client.post("/api/v1/spreadsheets/2026/8/rebuild", headers=headers)
    assert rebuild.status_code == 200, rebuild.text
    body = rebuild.json()
    assert body["status"] == "ready"
    assert body["has_file"] is True
    assert body["pix_count"] == 1

    expected_key = f"exports/ws_{user.active_workspace_id}/2026/2026-08.xlsx"
    assert ("finance-exports", expected_key) in fake.objects
    stored_bytes, stored_mime = fake.objects[("finance-exports", expected_key)]
    assert stored_mime == XLSX_CONTENT_TYPE
    assert fake.upload_calls[-1] == ("finance-exports", expected_key, True)

    # Verifica integridade do .xlsx gerado pelo openpyxl
    wb = load_workbook(io.BytesIO(stored_bytes))
    assert "LANÇAMENTOS" in wb.sheetnames
    assert "PAGAMENTOS PARCELADOS" in wb.sheetnames
    wb.close()

    # Nenhum arquivo .xlsx foi gravado no disco efêmero local
    local_exports_dir = tmp_path / "ephemeral_render" / "exports"
    assert not list(local_exports_dir.rglob("*.xlsx"))

    # 3 e 9. Recuperação via endpoints atuais sem re-gerar desnecessariamente
    uploads_before = len(fake.upload_calls)
    dl1 = tx_app.client.get("/api/v1/spreadsheets/2026/8/download", headers=headers)
    assert dl1.status_code == 200
    assert dl1.content == stored_bytes
    assert len(fake.upload_calls) == uploads_before

    dl2 = tx_app.client.get(
        "/api/v1/entries/export/download?year=2026&month=8", headers=headers
    )
    assert dl2.status_code == 200
    assert dl2.content == stored_bytes
    assert len(fake.upload_calls) == uploads_before

    # Listagem e preview permanecem compatíveis
    listed = tx_app.client.get("/api/v1/spreadsheets?year=2026", headers=headers)
    assert listed.status_code == 200
    assert any(item["month"] == 8 and item["has_file"] is True for item in listed.json())

    preview = tx_app.client.get("/api/v1/spreadsheets/2026/8/preview", headers=headers)
    assert preview.status_code == 200
    assert preview.json()["total_spent"] == "199.90"


def test_ordem029_reconstrucao_automatica_quando_arquivo_ausente_no_storage(
    tx_app, tmp_path: Path
) -> None:
    fake = _FakeSupabaseExportsClient()
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "ephemeral_1")

    user, token = _create_user_and_token(
        tx_app, email=f"legacy_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    _seed_exported_entry(tx_app, user_id=user.id, year=2026, month=7, amount="320.00")

    # Simula registro antigo na tabela monthly_spreadsheets SEM arquivo correspondente no Storage
    expected_key = f"exports/ws_{user.active_workspace_id}/2026/2026-07.xlsx"
    with tx_app.session_factory() as db:
        db.add(
            MonthlySpreadsheet(
                id=uuid4(),
                user_id=user.id,
                workspace_id=user.active_workspace_id,
                year=2026,
                month=7,
                storage_key=expected_key,
                locale="pt-BR",
                status="ready",
                pix_count=1,
                installments_count=0,
                last_generated_at=utcnow(),
            )
        )
        db.commit()

    assert ("finance-exports", expected_key) not in fake.objects

    # Download deve reconstruir a partir do PostgreSQL, enviar para finance-exports e devolver o .xlsx
    resp = tx_app.client.get(
        "/api/v1/spreadsheets/2026/7/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert ("finance-exports", expected_key) in fake.objects
    assert resp.content == fake.objects[("finance-exports", expected_key)][0]


def test_ordem029_falha_upload_preserva_dados_financeiros(tx_app, tmp_path: Path) -> None:
    fake = _FakeSupabaseExportsClient()
    fake.fail_upload = True
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "ephemeral_fail_up")

    user, token = _create_user_and_token(
        tx_app, email=f"failup_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    entry = _seed_exported_entry(tx_app, user_id=user.id, year=2026, month=6, amount="410.50")

    resp = tx_app.client.post(
        "/api/v1/spreadsheets/2026/6/rebuild",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "STORAGE_UPLOAD_FAILED"

    # Dados financeiros no PostgreSQL permanecem intactos
    with tx_app.session_factory() as db:
        db_entry = db.scalar(
            select(FinancialEntry).where(FinancialEntry.id == entry.id)
        )
        assert db_entry is not None
        assert db_entry.amount == Decimal("410.50")


def test_ordem029_falha_download_retorna_erro_controlado(tx_app, tmp_path: Path) -> None:
    fake = _FakeSupabaseExportsClient()
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "ephemeral_fail_dl")

    user, token = _create_user_and_token(
        tx_app, email=f"faildl_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    _seed_exported_entry(tx_app, user_id=user.id, year=2026, month=5, amount="89.00")

    fake.fail_download = True
    resp = tx_app.client.get(
        "/api/v1/spreadsheets/2026/5/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "STORAGE_DOWNLOAD_FAILED"


def test_ordem029_autorizacao_rbac_e_isolamento_entre_usuarios(
    tx_app, tmp_path: Path
) -> None:
    fake = _FakeSupabaseExportsClient()
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "ephemeral_iso")

    user_a, token_a = _create_user_and_token(
        tx_app, email=f"usera_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    user_b, token_b = _create_user_and_token(
        tx_app, email=f"userb_{uuid4().hex[:8]}@financepix.com", role="viewer"
    )
    _seed_exported_entry(tx_app, user_id=user_a.id, year=2026, month=9, amount="500.00")

    # Sem autenticação -> 401
    unauth = tx_app.client.get("/api/v1/spreadsheets/2026/9/download")
    assert unauth.status_code == 401

    # User A gera sua planilha
    ok_rebuild = tx_app.client.post(
        "/api/v1/spreadsheets/2026/9/rebuild",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert ok_rebuild.status_code == 200

    # Ordem 033: User B não acessa workspace do User A (mesmo forçando X-Workspace-ID -> 403)
    forged_ws = tx_app.client.post(
        "/api/v1/spreadsheets/2026/9/rebuild",
        headers={
            "Authorization": f"Bearer {token_b}",
            "X-Workspace-ID": str(user_a.active_workspace_id),
        },
    )
    assert forged_ws.status_code == 403

    # User B não consegue baixar a planilha do User A (isolamento por usuário -> 404)
    cross_dl = tx_app.client.get(
        "/api/v1/spreadsheets/2026/9/download",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert cross_dl.status_code == 404


def test_ordem029_persistencia_apos_reinicializacao_do_servico(
    tx_app, tmp_path: Path
) -> None:
    fake = _FakeSupabaseExportsClient()
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "container_boot_1")

    user, token = _create_user_and_token(
        tx_app, email=f"restart_{uuid4().hex[:8]}@financepix.com", role="admin"
    )
    _seed_exported_entry(tx_app, user_id=user.id, year=2026, month=10, amount="777.00")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Gera planilha antes do reinício
    r1 = tx_app.client.post("/api/v1/spreadsheets/2026/10/rebuild", headers=headers)
    assert r1.status_code == 200
    expected_key = f"exports/ws_{user.active_workspace_id}/2026/2026-10.xlsx"
    original_bytes = fake.objects[("finance-exports", expected_key)][0]

    # 2. Simula reinicialização completa do container Render (novo /tmp vazio e nova instância do manager)
    _wire_supabase_exports(tx_app, fake, storage_dir=tmp_path / "container_boot_2_empty")
    uploads_before = len(fake.upload_calls)

    # 3. Download recupera diretamente do bucket finance-exports sem precisar reconstruir
    dl = tx_app.client.get("/api/v1/spreadsheets/2026/10/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content == original_bytes
    assert len(fake.upload_calls) == uploads_before
