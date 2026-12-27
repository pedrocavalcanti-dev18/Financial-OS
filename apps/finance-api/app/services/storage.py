"""Validação e armazenamento seguro de comprovantes e avatares (local ou Supabase Storage)."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import shutil
import subprocess
import tempfile
from typing import Iterator
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

from app.core.config import Settings
from app.core.errors import AppError

ALLOWED_EXTENSIONS = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".pdf": "pdf",
}
EXT_BY_KIND = {"png": "png", "jpeg": "jpg", "pdf": "pdf"}
MIME_BY_KIND = {"png": "image/png", "jpeg": "image/jpeg", "pdf": "application/pdf"}
_DECLARED_MIME_ALIASES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/x-png": "image/png",
}
_ALLOWED_DECLARED_MIMES = {
    "image/png",
    "image/jpeg",
    "application/pdf",
    "application/octet-stream",
    "",
}
_STORAGE_KEY_RE = re.compile(r"^[a-f0-9]{32}\.(png|jpg|pdf)$")
_MAX_IMAGE_PIXELS = 50_000_000


@dataclass(frozen=True)
class ValidatedUpload:
    detected_kind: str
    mime_type: str
    extension: str
    page_count: int | None


def sanitize_original_filename(raw_name: str | None) -> str:
    if not raw_name or not raw_name.strip():
        raise AppError(400, "INVALID_FILENAME", "Nome de arquivo inválido")
    cleaned = raw_name.replace("\\", "/")
    base = PurePosixPath(cleaned).name
    base = "".join(ch for ch in base if ch.isprintable())
    base = base.strip().strip(".")
    base = re.sub(r"\s+", " ", base)
    if not base:
        raise AppError(400, "INVALID_FILENAME", "Nome de arquivo inválido")
    if len(base) > 255:
        suffix = PurePosixPath(base).suffix[:16]
        base = base[: 255 - len(suffix)] + suffix
    return base


class LocalDocumentStorage:
    def __init__(self, base_dir: str | Path) -> None:
        self.base = Path(base_dir).expanduser().resolve()
        self.documents_dir = self.base / "documents"
        self.tmp_dir = self.base / "tmp"
        self.documents_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)

    def new_temp_path(self, suffix: str = ".part") -> Path:
        return self.tmp_dir / f"{uuid4().hex}{suffix}"

    def finalize(self, temp_path: Path, extension: str) -> str:
        if not temp_path.exists():
            raise AppError(400, "UPLOAD_FAILED", "Arquivo temporário não encontrado")
        storage_key = f"{uuid4().hex}.{extension}"
        destination = self.resolve(storage_key, must_exist=False)
        os.replace(temp_path, destination)
        try:
            os.chmod(destination, 0o600)
        except OSError:
            pass
        return storage_key

    def resolve(self, storage_key: str, *, must_exist: bool = True) -> Path:
        if (
            not storage_key
            or "/" in storage_key
            or "\\" in storage_key
            or ".." in storage_key
            or not _STORAGE_KEY_RE.fullmatch(storage_key)
        ):
            raise AppError(400, "INVALID_STORAGE_KEY", "Chave de armazenamento inválida")
        path = (self.documents_dir / storage_key).resolve()
        if path.parent != self.documents_dir.resolve():
            raise AppError(400, "INVALID_STORAGE_KEY", "Chave de armazenamento inválida")
        if must_exist and not path.is_file():
            raise AppError(404, "DOCUMENT_FILE_NOT_FOUND", "Arquivo do documento não encontrado")
        return path

    def remove(self, storage_key: str) -> None:
        try:
            self.resolve(storage_key).unlink(missing_ok=True)
        except AppError:
            pass

    def read_bytes(self, storage_key: str) -> bytes:
        path = self.resolve(storage_key, must_exist=True)
        return path.read_bytes()

    @contextmanager
    def materialized_path(self, storage_key: str) -> Iterator[Path]:
        yield self.resolve(storage_key, must_exist=True)


class SupabaseStorageClient:
    """Cliente HTTP mínimo para Supabase Storage (buckets privados via service_role)."""

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        timeout_seconds: int = 30,
    ) -> None:
        base = supabase_url.strip().rstrip("/")
        if not base.startswith(("https://", "http://")):
            raise AppError(
                500,
                "STORAGE_CONFIG_ERROR",
                "FINANCE_SUPABASE_URL inválida para Supabase Storage",
            )
        if not service_role_key or not service_role_key.strip():
            raise AppError(
                500,
                "STORAGE_CONFIG_ERROR",
                "FINANCE_SUPABASE_SERVICE_ROLE_KEY não configurada",
            )
        self.base_url = base
        self.service_role_key = service_role_key.strip()
        self.timeout_seconds = timeout_seconds

    def _object_url(self, bucket: str, object_key: str) -> str:
        safe_bucket = urllib_parse.quote(bucket.strip("/"), safe="")
        safe_key = urllib_parse.quote(object_key.lstrip("/"), safe="/")
        return f"{self.base_url}/storage/v1/object/{safe_bucket}/{safe_key}"

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def upload_bytes(
        self,
        *,
        bucket: str,
        object_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        upsert: bool = True,
    ) -> None:
        req = urllib_request.Request(
            self._object_url(bucket, object_key),
            data=data,
            method="POST",
            headers=self._headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "true" if upsert else "false",
                }
            ),
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout_seconds) as resp:
                if resp.status not in (200, 201):
                    raise AppError(
                        502,
                        "STORAGE_UPLOAD_FAILED",
                        "Falha ao enviar arquivo ao armazenamento em nuvem",
                    )
        except AppError:
            raise
        except (urllib_error.HTTPError, urllib_error.URLError, TimeoutError, OSError) as exc:
            raise AppError(
                502,
                "STORAGE_UPLOAD_FAILED",
                "Falha ao enviar arquivo ao armazenamento em nuvem",
            ) from exc

    def download_bytes(self, *, bucket: str, object_key: str) -> bytes | None:
        req = urllib_request.Request(
            self._object_url(bucket, object_key),
            method="GET",
            headers=self._headers(),
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout_seconds) as resp:
                return resp.read()
        except urllib_error.HTTPError as exc:
            if exc.code in (400, 404):
                return None
            raise AppError(
                502,
                "STORAGE_DOWNLOAD_FAILED",
                "Falha ao recuperar arquivo do armazenamento em nuvem",
            ) from exc
        except (urllib_error.URLError, TimeoutError, OSError) as exc:
            raise AppError(
                502,
                "STORAGE_DOWNLOAD_FAILED",
                "Falha ao recuperar arquivo do armazenamento em nuvem",
            ) from exc

    def delete_object(self, *, bucket: str, object_key: str) -> bool:
        req = urllib_request.Request(
            self._object_url(bucket, object_key),
            method="DELETE",
            headers=self._headers(),
        )
        try:
            with urllib_request.urlopen(req, timeout=self.timeout_seconds):
                return True
        except urllib_error.HTTPError as exc:
            if exc.code in (400, 404):
                return False
            return False
        except (urllib_error.URLError, TimeoutError, OSError):
            return False


class SupabaseDocumentStorage:
    """Armazenamento privado de comprovantes no Supabase Storage com /tmp efêmero para OCR."""

    def __init__(
        self,
        *,
        client: SupabaseStorageClient,
        bucket: str,
        tmp_base_dir: str | Path | None = None,
    ) -> None:
        self.client = client
        self.bucket = bucket
        base = Path(tmp_base_dir or tempfile.gettempdir()).expanduser().resolve()
        self.tmp_dir = base / "finance_ocr_tmp"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)

    def _validate_key(self, storage_key: str) -> str:
        if (
            not storage_key
            or "/" in storage_key
            or "\\" in storage_key
            or ".." in storage_key
            or not _STORAGE_KEY_RE.fullmatch(storage_key)
        ):
            raise AppError(400, "INVALID_STORAGE_KEY", "Chave de armazenamento inválida")
        return storage_key

    def new_temp_path(self, suffix: str = ".part") -> Path:
        return self.tmp_dir / f"{uuid4().hex}{suffix}"

    def finalize(self, temp_path: Path, extension: str) -> str:
        if not temp_path.exists():
            raise AppError(400, "UPLOAD_FAILED", "Arquivo temporário não encontrado")
        ext = extension.lower().lstrip(".")
        storage_key = self._validate_key(f"{uuid4().hex}.{ext}")
        kind = ALLOWED_EXTENSIONS.get(f".{ext}", "pdf")
        mime = MIME_BY_KIND.get(kind, "application/octet-stream")
        data = temp_path.read_bytes()
        self.client.upload_bytes(
            bucket=self.bucket,
            object_key=storage_key,
            data=data,
            content_type=mime,
            upsert=False,
        )
        temp_path.unlink(missing_ok=True)
        return storage_key

    def read_bytes(self, storage_key: str) -> bytes:
        key = self._validate_key(storage_key)
        data = self.client.download_bytes(bucket=self.bucket, object_key=key)
        if data is None:
            raise AppError(
                404,
                "DOCUMENT_FILE_NOT_FOUND",
                "Arquivo do documento não encontrado",
            )
        return data

    @contextmanager
    def materialized_path(self, storage_key: str) -> Iterator[Path]:
        key = self._validate_key(storage_key)
        data = self.read_bytes(key)
        temp_file = self.tmp_dir / f"{uuid4().hex}_{key}"
        try:
            temp_file.write_bytes(data)
            yield temp_file
        finally:
            temp_file.unlink(missing_ok=True)

    def remove(self, storage_key: str) -> None:
        try:
            key = self._validate_key(storage_key)
        except AppError:
            return
        self.client.delete_object(bucket=self.bucket, object_key=key)


class AvatarStorage:
    """Armazenamento de avatares de perfil (local ou bucket privado no Supabase)."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: SupabaseStorageClient | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.local_root = Path(settings.storage_dir).expanduser().resolve() / "avatars"

    def _validate_key(self, key: str) -> str:
        if (
            not key
            or "\\" in key
            or ".." in key
            or key.startswith("/")
            or not re.fullmatch(r"[0-9a-fA-F-]+/avatar_[0-9a-f]{32}\.png", key)
        ):
            raise AppError(400, "INVALID_AVATAR_KEY", "Chave de avatar inválida")
        return key

    def put_bytes(self, key: str, data: bytes) -> None:
        safe_key = self._validate_key(key)
        if self.client is not None:
            self.client.upload_bytes(
                bucket=self.settings.supabase_bucket_avatars,
                object_key=safe_key,
                data=data,
                content_type="image/png",
                upsert=True,
            )
            return
        target = (self.local_root / safe_key).resolve()
        if self.local_root.resolve() not in target.parents:
            raise AppError(400, "INVALID_AVATAR_KEY", "Chave de avatar inválida")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get_bytes(self, key: str) -> bytes | None:
        try:
            safe_key = self._validate_key(key)
        except AppError:
            return None
        if self.client is not None:
            return self.client.download_bytes(
                bucket=self.settings.supabase_bucket_avatars,
                object_key=safe_key,
            )
        target = (self.local_root / safe_key).resolve()
        if self.local_root.resolve() not in target.parents or not target.is_file():
            return None
        return target.read_bytes()

    def delete(self, key: str) -> None:
        try:
            safe_key = self._validate_key(key)
        except AppError:
            return
        if self.client is not None:
            self.client.delete_object(
                bucket=self.settings.supabase_bucket_avatars,
                object_key=safe_key,
            )
            return
        target = (self.local_root / safe_key).resolve()
        if self.local_root.resolve() in target.parents and target.is_file():
            target.unlink(missing_ok=True)


def build_supabase_storage_client(settings: Settings) -> SupabaseStorageClient | None:
    if settings.storage_backend != "supabase":
        return None
    return SupabaseStorageClient(
        supabase_url=settings.supabase_url or "",
        service_role_key=settings.supabase_service_role_key or "",
        timeout_seconds=settings.supabase_timeout_seconds,
    )


def build_document_storage(
    settings: Settings,
) -> LocalDocumentStorage | SupabaseDocumentStorage:
    client = build_supabase_storage_client(settings)
    if client is not None:
        return SupabaseDocumentStorage(
            client=client,
            bucket=settings.supabase_bucket_documents,
            tmp_base_dir=tempfile.gettempdir(),
        )
    return LocalDocumentStorage(settings.storage_dir)


def build_avatar_storage(settings: Settings) -> AvatarStorage:
    return AvatarStorage(
        settings=settings,
        client=build_supabase_storage_client(settings),
    )


_EXPORT_KEY_RE = re.compile(
    r"^exports/(?:ws_)?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/\d{4}/\d{4}-\d{2}\.xlsx$"
)
XLSX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


class ExportStorage:
    """Armazenamento privado de planilhas mensais (.xlsx) (local ou Supabase Storage)."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: SupabaseStorageClient | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.local_root = Path(settings.storage_dir).expanduser().resolve()

    @property
    def is_remote(self) -> bool:
        return self.client is not None

    def _validate_key(self, key: str) -> str:
        if (
            not key
            or "\\" in key
            or ".." in key
            or key.startswith("/")
            or not _EXPORT_KEY_RE.fullmatch(key)
        ):
            raise AppError(
                400, "INVALID_EXPORT_KEY", "Chave de planilha de exportação inválida"
            )
        return key

    def _resolve_local_path(self, key: str) -> Path:
        safe_key = self._validate_key(key)
        target = (self.local_root / safe_key).resolve()
        if self.local_root.resolve() not in target.parents:
            raise AppError(
                400, "INVALID_EXPORT_KEY", "Chave de planilha de exportação inválida"
            )
        return target

    def put_bytes(self, key: str, data: bytes) -> None:
        safe_key = self._validate_key(key)
        if self.client is not None:
            self.client.upload_bytes(
                bucket=self.settings.supabase_bucket_exports,
                object_key=safe_key,
                data=data,
                content_type=XLSX_CONTENT_TYPE,
                upsert=True,
            )
            return
        target = self._resolve_local_path(safe_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target.parent / f".{target.stem}-{uuid4().hex}.tmp.xlsx"
        try:
            temp_path.write_bytes(data)
            os.replace(temp_path, target)
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    def get_bytes(self, key: str) -> bytes | None:
        safe_key = self._validate_key(key)
        if self.client is not None:
            return self.client.download_bytes(
                bucket=self.settings.supabase_bucket_exports,
                object_key=safe_key,
            )
        target = self._resolve_local_path(safe_key)
        if not target.is_file():
            return None
        return target.read_bytes()

    def exists_local(self, key: str) -> bool:
        try:
            return self._resolve_local_path(key).is_file()
        except AppError:
            return False

    def delete(self, key: str) -> None:
        try:
            safe_key = self._validate_key(key)
        except AppError:
            return
        if self.client is not None:
            self.client.delete_object(
                bucket=self.settings.supabase_bucket_exports,
                object_key=safe_key,
            )
            return
        target = self._resolve_local_path(safe_key)
        if target.is_file():
            target.unlink(missing_ok=True)


def build_export_storage(settings: Settings) -> ExportStorage:
    return ExportStorage(
        settings=settings,
        client=build_supabase_storage_client(settings),
    )


def _detect_signature(header: bytes) -> str | None:
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if header[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    return None


def _validate_image(path: Path, expected_format: str) -> None:
    try:
        with Image.open(path) as image:
            if (image.format or "").upper() != expected_format.upper():
                raise AppError(
                    400,
                    "INVALID_FILE_TYPE",
                    "O conteúdo real da imagem não corresponde ao tipo detectado",
                )
            width, height = image.size
            if width <= 0 or height <= 0:
                raise AppError(400, "CORRUPT_FILE", "Imagem com dimensões inválidas")
            if width * height > _MAX_IMAGE_PIXELS:
                raise AppError(
                    400,
                    "IMAGE_TOO_LARGE",
                    "Imagem excede o limite de pixels permitido de forma segura",
                )
            image.verify()
        with Image.open(path) as image:
            image.load()
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppError(
            400,
            "CORRUPT_FILE",
            "Arquivo de imagem corrompido ou inválido",
        ) from exc


def _validate_pdf(path: Path, settings: Settings) -> int:
    pdfinfo = shutil.which("pdfinfo")
    if not pdfinfo:
        raise AppError(
            503,
            "PDF_TOOL_UNAVAILABLE",
            "Poppler pdfinfo não está disponível no ambiente",
        )
    try:
        result = subprocess.run(
            [pdfinfo, str(path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AppError(400, "CORRUPT_FILE", "Tempo esgotado ao validar o PDF") from exc
    except OSError as exc:
        raise AppError(400, "CORRUPT_FILE", "Não foi possível validar o PDF") from exc
    if result.returncode != 0:
        raise AppError(400, "CORRUPT_FILE", "Arquivo PDF corrompido ou inválido")
    output = result.stdout or ""
    if re.search(r"Encrypted:\s+yes", output, re.IGNORECASE):
        raise AppError(
            400,
            "ENCRYPTED_PDF_NOT_SUPPORTED",
            "PDF protegido por senha/criptografia não é suportado",
        )
    pages_match = re.search(r"Pages:\s+(\d+)", output)
    if not pages_match:
        raise AppError(400, "CORRUPT_FILE", "Não foi possível identificar páginas do PDF")
    pages = int(pages_match.group(1))
    if pages < 1:
        raise AppError(400, "CORRUPT_FILE", "PDF sem páginas")
    if pages > settings.max_pdf_pages:
        raise AppError(
            400,
            "PDF_TOO_MANY_PAGES",
            f"PDF excede o limite de {settings.max_pdf_pages} páginas",
        )
    return pages


def validate_uploaded_file(
    path: Path,
    original_filename: str,
    declared_content_type: str | None,
    settings: Settings,
) -> ValidatedUpload:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise AppError(400, "UPLOAD_FAILED", "Arquivo enviado indisponível") from exc
    if size <= 0:
        raise AppError(400, "EMPTY_FILE", "Arquivo vazio não é permitido")
    if size > settings.max_upload_bytes:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            f"Arquivo excede o limite de {settings.max_upload_bytes} bytes",
        )

    try:
        with path.open("rb") as handle:
            header = handle.read(1024)
    except OSError as exc:
        raise AppError(400, "UPLOAD_FAILED", "Não foi possível ler o arquivo") from exc

    detected_kind = _detect_signature(header)
    if detected_kind is None:
        raise AppError(
            400,
            "INVALID_FILE_TYPE",
            "Arquivo não é PNG, JPG/JPEG ou PDF válido (assinatura não reconhecida)",
        )

    suffix = PurePosixPath(original_filename).suffix.lower()
    ext_kind = ALLOWED_EXTENSIONS.get(suffix)
    if ext_kind is None:
        raise AppError(
            400,
            "INVALID_FILE_TYPE",
            "Extensão não permitida; envie PNG, JPG/JPEG ou PDF",
        )
    if ext_kind != detected_kind:
        raise AppError(
            400,
            "INVALID_FILE_TYPE",
            "Extensão do arquivo não corresponde ao conteúdo real",
        )

    declared = (declared_content_type or "").split(";")[0].strip().lower()
    declared = _DECLARED_MIME_ALIASES.get(declared, declared)
    if declared not in _ALLOWED_DECLARED_MIMES:
        raise AppError(400, "INVALID_MIME_TYPE", "MIME type declarado não permitido")
    mime_type = MIME_BY_KIND[detected_kind]
    if declared not in ("", "application/octet-stream", mime_type):
        raise AppError(
            400,
            "INVALID_MIME_TYPE",
            "MIME type declarado não corresponde ao conteúdo real",
        )

    page_count: int | None = None
    if detected_kind == "png":
        _validate_image(path, "PNG")
        page_count = 1
    elif detected_kind == "jpeg":
        _validate_image(path, "JPEG")
        page_count = 1
    else:
        page_count = _validate_pdf(path, settings)

    return ValidatedUpload(
        detected_kind=detected_kind,
        mime_type=mime_type,
        extension=EXT_BY_KIND[detected_kind],
        page_count=page_count,
    )


def read_upload_capped(path: Path, settings: Settings) -> None:
    """Helper de teste para garantir leitura segura do arquivo."""
    if path.stat().st_size > settings.max_upload_bytes:
        raise AppError(413, "FILE_TOO_LARGE", "Arquivo excede o limite permitido")
