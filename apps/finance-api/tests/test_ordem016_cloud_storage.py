"""Testes automatizados da preparação de nuvem (Ordem 016 — Supabase Storage e config)."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services.storage import (
    AvatarStorage,
    LocalDocumentStorage,
    SupabaseDocumentStorage,
    build_avatar_storage,
    build_document_storage,
)


class _FakeSupabaseClient:
    """Stub em memória que simula buckets privados do Supabase Storage."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    def upload_bytes(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        upsert: bool = True,
    ) -> None:
        self.objects[(bucket, object_key)] = (data, content_type)

    def download_bytes(self, *, bucket: str, object_key: str) -> bytes | None:
        entry = self.objects.get((bucket, object_key))
        return entry[0] if entry is not None else None

    def delete_object(self, *, bucket: str, object_key: str) -> bool:
        return self.objects.pop((bucket, object_key), None) is not None


def _make_settings(**overrides) -> Settings:
    base = {
        "database_url": "postgresql://user:pass@db.example.supabase.co:5432/postgres?sslmode=require",
        "jwt_secret": "x" * 40,
    }
    base.update(overrides)
    return Settings(**base)


def test_ordem016_normalize_database_url_para_psycopg() -> None:
    s1 = _make_settings(database_url="postgresql://u:p@host:5432/postgres?sslmode=require")
    assert s1.database_url.startswith("postgresql+psycopg://")
    s2 = _make_settings(database_url="postgres://u:p@host:5432/postgres")
    assert s2.database_url.startswith("postgresql+psycopg://")
    s3 = _make_settings(database_url="postgresql+psycopg://u:p@host:5432/postgres")
    assert s3.database_url == "postgresql+psycopg://u:p@host:5432/postgres"


def test_ordem016_supabase_document_storage_ciclo_completo(tmp_path: Path) -> None:
    fake = _FakeSupabaseClient()
    storage = SupabaseDocumentStorage(
        client=fake,  # type: ignore[arg-type]
        bucket="finance-documents",
        tmp_base_dir=tmp_path,
    )

    temp = storage.new_temp_path(".part")
    payload = b"\x89PNG\r\n\x1a\nfake-receipt-bytes"
    temp.write_bytes(payload)

    key = storage.finalize(temp, "png")
    assert not temp.exists()
    assert key.endswith(".png")
    assert ("finance-documents", key) in fake.objects
    assert storage.read_bytes(key) == payload

    # materialized_path cria arquivo temporário para OCR e apaga automaticamente ao sair
    materialized_ref: Path | None = None
    with storage.materialized_path(key) as mat_path:
        materialized_ref = mat_path
        assert mat_path.is_file()
        assert mat_path.read_bytes() == payload
    assert materialized_ref is not None
    assert not materialized_ref.exists()

    # Remoção limpa do bucket privado
    storage.remove(key)
    with pytest.raises(AppError) as exc_info:
        storage.read_bytes(key)
    assert exc_info.value.status_code == 404


def test_ordem016_supabase_document_storage_bloqueia_path_traversal(tmp_path: Path) -> None:
    fake = _FakeSupabaseClient()
    storage = SupabaseDocumentStorage(
        client=fake,  # type: ignore[arg-type]
        bucket="finance-documents",
        tmp_base_dir=tmp_path,
    )
    with pytest.raises(AppError) as exc_info:
        storage.read_bytes("../etc/passwd")
    assert exc_info.value.code == "INVALID_STORAGE_KEY"


def test_ordem016_avatar_storage_local_e_supabase(tmp_path: Path) -> None:
    user_id = uuid4()
    key = f"{user_id}/avatar_{uuid4().hex}.png"
    png_bytes = b"\x89PNG\r\n\x1a\navatar"

    # Local
    local_settings = _make_settings(storage_backend="local", storage_dir=str(tmp_path))
    local_avatars = build_avatar_storage(local_settings)
    local_avatars.put_bytes(key, png_bytes)
    assert local_avatars.get_bytes(key) == png_bytes
    local_avatars.delete(key)
    assert local_avatars.get_bytes(key) is None

    # Supabase
    fake = _FakeSupabaseClient()
    cloud_settings = _make_settings(
        storage_backend="supabase",
        supabase_url="https://demo.supabase.co",
        supabase_service_role_key="service-role-test-key",
    )
    cloud_avatars = AvatarStorage(settings=cloud_settings, client=fake)  # type: ignore[arg-type]
    cloud_avatars.put_bytes(key, png_bytes)
    assert cloud_avatars.get_bytes(key) == png_bytes
    cloud_avatars.delete(key)
    assert cloud_avatars.get_bytes(key) is None

    # Factory verifica backend selecionado
    assert isinstance(build_document_storage(local_settings), LocalDocumentStorage)
    assert isinstance(build_document_storage(cloud_settings), SupabaseDocumentStorage)
