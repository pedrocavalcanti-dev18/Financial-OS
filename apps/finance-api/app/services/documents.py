from __future__ import annotations

from datetime import date as date_cls
from datetime import datetime, time as time_cls, timedelta, timezone as tz_cls
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import re
import time
from typing import Any
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models import AppUser, Document, PixReceipt, ReceiptHistory
from app.schemas.documents import DocumentReviewUpdate
from app.services.audit import record_audit
from app.services.bank_profiles import detect_bank_profile_by_name
from app.services.ocr import OcrProcessingError, OcrService
from app.services.pix_parser import (
    ESSENTIAL_FIELDS,
    PARSER_FIELD_NAMES,
    _build_occurred_at,
    missing_field_alerts,
    parse_pix_text,
)
from app.services.storage import (
    build_document_storage,
    sanitize_original_filename,
    validate_uploaded_file,
)

logger = get_logger(__name__)

DOCUMENT_STATUSES = {
    "uploaded",
    "processing",
    "extracted",
    "needs_review",
    "processed",
    "confirmed",
    "failed",
}
REVIEW_STATUSES = {
    "pending_review",
    "confirmed",
    "rejected",
    "possible_duplicate",
}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _receipt_snapshot(receipt: PixReceipt) -> dict[str, Any]:
    metadata = receipt.extraction_metadata or {}
    return {
        "occurred_at": _iso(receipt.occurred_at),
        "date": metadata.get("date"),
        "time": metadata.get("time"),
        "timezone": metadata.get("timezone"),
        "amount": str(receipt.amount) if receipt.amount is not None else None,
        "payer_name": receipt.payer_name,
        "receiver_name": receipt.receiver_name,
        "financial_institution": receipt.financial_institution,
        "transaction_id": receipt.transaction_id,
        "end_to_end_id": receipt.end_to_end_id,
        "description": receipt.description,
        "document_type": metadata.get("document_type"),
        "review_status": receipt.review_status,
        "duplicate_of_receipt_id": (
            str(receipt.duplicate_of_receipt_id)
            if receipt.duplicate_of_receipt_id is not None
            else None
        ),
        "confirmed_by": (
            str(receipt.confirmed_by) if receipt.confirmed_by is not None else None
        ),
        "confirmed_at": _iso(receipt.confirmed_at),
        "processed_at": _iso(receipt.processed_at),
    }


def _receipt_fields(receipt: PixReceipt) -> dict[str, Any]:
    metadata = receipt.extraction_metadata or {}
    return {
        "amount": receipt.amount,
        "date": metadata.get("date"),
        "time": metadata.get("time"),
        "timezone": metadata.get("timezone"),
        "occurred_at": metadata.get("occurred_at"),
        "payer_name": receipt.payer_name,
        "receiver_name": receipt.receiver_name,
        "financial_institution": receipt.financial_institution,
        "transaction_id": receipt.transaction_id,
        "end_to_end_id": receipt.end_to_end_id,
        "description": receipt.description,
    }


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s{2,}", " ", value.replace("\u00a0", " ")).strip()
    return cleaned or None


def _normalize_amount_input(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        parsed = value
    else:
        text = str(value).replace("\u00a0", " ").strip()
        text = re.sub(r"(?i)^(?:R\$|RS)\s*", "", text).strip()
        if not text:
            return None
        if "," in text and "." in text:
            if text.rfind(",") > text.rfind("."):
                text = text.replace(".", "").replace(",", ".")
            else:
                text = text.replace(",", "")
        elif "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif text.count(".") > 1:
            text = text.replace(".", "")
        text = text.replace(" ", "")
        try:
            parsed = Decimal(text)
        except (InvalidOperation, ValueError) as exc:
            raise AppError(400, "INVALID_AMOUNT", "Valor inválido") from exc
    if not parsed.is_finite():
        raise AppError(400, "INVALID_AMOUNT", "Valor inválido")
    try:
        parsed = parsed.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise AppError(400, "INVALID_AMOUNT", "Valor inválido") from exc
    if parsed < 0 or parsed > Decimal("999999999999.99"):
        raise AppError(
            400, "INVALID_AMOUNT", "Valor deve estar entre 0 e 999.999.999.999,99"
        )
    return parsed


def _normalize_date_input(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            parsed = date_cls.fromisoformat(text)
        else:
            match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
            if not match:
                raise ValueError
            parsed = date_cls(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    except ValueError as exc:
        raise AppError(400, "INVALID_DATE", "Data inválida; use AAAA-MM-DD") from exc
    return parsed.isoformat()


def _normalize_time_input(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?", text)
    if not match:
        raise AppError(400, "INVALID_TIME", "Horário inválido; use HH:MM ou HH:MM:SS")
    hour, minute, second = match.groups()
    return f"{int(hour):02d}:{int(minute):02d}" + (
        f":{int(second):02d}" if second is not None else ""
    )


def _normalize_timezone_input(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip().upper()
    if not text:
        return None
    if text in {"UTC", "GMT", "Z", "BRT", "BRST"}:
        return text
    match = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", text)
    if not match:
        raise AppError(
            400,
            "INVALID_TIMEZONE",
            "Fuso horário inválido; use UTC/GMT/Z/BRT/BRST ou ±HH:MM",
        )
    hours = int(match.group(2))
    minutes = int(match.group(3))
    if hours > 14 or minutes > 59:
        raise AppError(400, "INVALID_TIMEZONE", "Fuso horário inválido")
    return f"{match.group(1)}{hours:02d}:{minutes:02d}"


def _parse_filter_date(value: str | None, *, label: str) -> date_cls | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return date_cls.fromisoformat(text)
    except ValueError as exc:
        raise AppError(
            400,
            "INVALID_DATE_FILTER",
            f"Data {label} inválida; use AAAA-MM-DD",
        ) from exc


def _amount_text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


class DocumentService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = build_document_storage(settings)
        self.ocr = OcrService(settings)

    def _resolve_workspace_id(
        self, db: Session, user: AppUser, workspace_id: UUID | None
    ) -> UUID:
        if workspace_id is not None:
            return workspace_id
        if user.active_workspace_id is not None:
            return user.active_workspace_id
        from app.services.workspaces import WorkspaceService

        ws, _ = WorkspaceService(self.settings).ensure_personal_workspace(db, user)
        return ws.id

    def _load_document(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
        for_update: bool = False,
    ) -> Document:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        query = select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
        if for_update:
            query = query.with_for_update()
        document = db.scalar(query)
        if document is None:
            raise AppError(404, "DOCUMENT_NOT_FOUND", "Documento não encontrado")
        if document.workspace_id != ws_id:
            raise AppError(
                403,
                "DOCUMENT_ACCESS_DENIED",
                "Você não tem permissão para acessar este documento",
            )
        return document

    async def upload(
        self,
        db: Session,
        *,
        user: AppUser,
        upload: UploadFile,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Document:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        original_filename = sanitize_original_filename(upload.filename)
        temp_path = self.storage.new_temp_path(".part")
        total_bytes = 0
        digest = sha256()
        finalized_key: str | None = None
        try:
            with temp_path.open("wb") as target:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > self.settings.max_upload_bytes:
                        raise AppError(
                            413,
                            "FILE_TOO_LARGE",
                            f"Arquivo excede o limite de {self.settings.max_upload_bytes} bytes",
                        )
                    digest.update(chunk)
                    target.write(chunk)

            if total_bytes == 0:
                raise AppError(400, "EMPTY_FILE", "Arquivo vazio não é permitido")

            validated = validate_uploaded_file(
                temp_path,
                original_filename,
                upload.content_type,
                self.settings,
            )
            file_hash = digest.hexdigest()

            existing = db.scalar(
                select(Document).where(Document.sha256 == file_hash).limit(1)
            )
            if existing is not None:
                raise AppError(
                    409,
                    "DUPLICATE_FILE",
                    "Este arquivo já foi enviado anteriormente (mesmo SHA-256)",
                    details={"existing_document_id": str(existing.id)},
                )

            finalized_key = self.storage.finalize(
                temp_path, validated.extension
            )
            document = Document(
                id=uuid4(),
                original_filename=original_filename,
                storage_key=finalized_key,
                sha256=file_hash,
                mime_type=validated.mime_type,
                size_bytes=total_bytes,
                page_count=validated.page_count,
                status="uploaded",
                uploaded_by=user.id,
                workspace_id=ws_id,
            )
            db.add(document)
            record_audit(
                db,
                action="document.uploaded",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=ws_id,
                entity_type="document",
                entity_id=str(document.id),
                metadata={
                    "filename": original_filename,
                    "mime_type": validated.mime_type,
                    "size_bytes": total_bytes,
                    "sha256": file_hash,
                    "page_count": validated.page_count,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(document)
            return document
        except Exception:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            if finalized_key:
                try:
                    exists_in_db = db.scalar(
                        select(Document.id).where(Document.storage_key == finalized_key)
                    )
                    if not exists_in_db:
                        self.storage.remove(finalized_key)
                except Exception:  # noqa: BLE001
                    self.storage.remove(finalized_key)
            db.rollback()
            raise
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def list_documents(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        include_deleted: bool = False,
        status: str | None = None,
        review_status: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Document]:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        if status is not None and status not in DOCUMENT_STATUSES:
            raise AppError(400, "INVALID_STATUS_FILTER", "Status de documento inválido")
        if review_status is not None and review_status not in REVIEW_STATUSES:
            raise AppError(
                400, "INVALID_REVIEW_STATUS_FILTER", "Status de revisão inválido"
            )
        from_date = _parse_filter_date(date_from, label="inicial")
        to_date = _parse_filter_date(date_to, label="final")
        if from_date and to_date and from_date > to_date:
            raise AppError(
                400,
                "INVALID_DATE_FILTER",
                "Data inicial deve ser anterior ou igual à data final",
            )
        query = (
            select(Document)
            .options(selectinload(Document.receipt), selectinload(Document.uploader))
            .where(Document.workspace_id == ws_id)
        )
        if not include_deleted:
            query = query.where(Document.deleted_at.is_(None))
        if status:
            query = query.where(Document.status == status)
        if review_status:
            query = query.join(
                PixReceipt, PixReceipt.document_id == Document.id
            ).where(PixReceipt.review_status == review_status)
        elif from_date or to_date:
            query = query.outerjoin(
                PixReceipt, PixReceipt.document_id == Document.id
            )
        if from_date or to_date:
            created_conds = []
            occurred_conds = [PixReceipt.occurred_at.is_not(None)]
            if from_date:
                start = datetime.combine(from_date, time_cls.min, tzinfo=tz_cls.utc)
                created_conds.append(Document.created_at >= start)
                occurred_conds.append(PixReceipt.occurred_at >= start)
            if to_date:
                end = datetime.combine(
                    to_date + timedelta(days=1), time_cls.min, tzinfo=tz_cls.utc
                )
                created_conds.append(Document.created_at < end)
                occurred_conds.append(PixReceipt.occurred_at < end)
            query = query.where(or_(and_(*created_conds), and_(*occurred_conds)))
        query = query.order_by(Document.created_at.desc()).limit(limit).offset(offset)
        return list(db.scalars(query).all())

    async def get_document(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
    ) -> Document:
        document = self._load_document(
            db, user=user, workspace_id=workspace_id, document_id=document_id
        )
        _ = document.receipt
        return document

    def get_document_file(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
    ) -> tuple[Document, bytes]:
        document = self._load_document(
            db, user=user, workspace_id=workspace_id, document_id=document_id
        )
        return document, self.storage.read_bytes(document.storage_key)

    def _find_duplicate_receipt(
        self,
        db: Session,
        *,
        document_id: UUID,
        workspace_id: UUID | None = None,
        transaction_id: str | None,
        end_to_end_id: str | None,
    ) -> PixReceipt | None:
        if transaction_id:
            q = select(PixReceipt).where(
                PixReceipt.document_id != document_id,
                func.upper(PixReceipt.transaction_id) == transaction_id.upper(),
            )
            if workspace_id is not None:
                q = q.where(PixReceipt.workspace_id == workspace_id)
            duplicate = db.scalar(q.order_by(PixReceipt.created_at.asc()).limit(1))
            if duplicate is not None:
                return duplicate
        if end_to_end_id:
            q = select(PixReceipt).where(
                PixReceipt.document_id != document_id,
                func.upper(PixReceipt.end_to_end_id) == end_to_end_id.upper(),
            )
            if workspace_id is not None:
                q = q.where(PixReceipt.workspace_id == workspace_id)
            duplicate = db.scalar(q.order_by(PixReceipt.created_at.asc()).limit(1))
            if duplicate is not None:
                return duplicate
        return None

    def process_document(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
        reprocess: bool = False,
        overwrite_manual: bool = False,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Document, PixReceipt]:
        document = self._load_document(
            db,
            user=user,
            workspace_id=workspace_id,
            document_id=document_id,
            for_update=True,
        )
        if document.status == "processing":
            raise AppError(
                409,
                "PROCESSING_IN_PROGRESS",
                "Documento já está em processamento",
            )
        if not reprocess and document.status != "uploaded":
            raise AppError(
                409,
                "DOCUMENT_ALREADY_PROCESSED",
                "Documento já foi processado; use o endpoint de reprocessamento",
            )
        if reprocess and document.status not in (
            "uploaded",
            "extracted",
            "needs_review",
            "processed",
            "failed",
        ):
            raise AppError(409, "INVALID_DOCUMENT_STATUS", "Documento não pode ser reprocessado")

        started = time.perf_counter()
        document.status = "processing"
        document.error_message = None
        document.updated_at = utcnow()
        db.commit()
        db.refresh(document)

        try:
            with self.storage.materialized_path(document.storage_key) as path:
                ocr_result = self.ocr.process_file(path, document.mime_type)
        except OcrProcessingError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            document.status = "failed"
            document.error_message = str(exc)[:1000]
            document.processed_at = utcnow()
            document.processing_duration_ms = duration_ms
            document.updated_at = utcnow()
            record_audit(
                db,
                action="document.processing_failed",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=document.workspace_id,
                entity_type="document",
                entity_id=str(document.id),
                result="error",
                metadata={
                    "filename": document.original_filename,
                    "error": str(exc)[:300],
                    "duration_ms": duration_ms,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(
                422,
                "PROCESSING_FAILED",
                f"Falha no processamento OCR: {exc}",
            ) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Erro inesperado no OCR", extra={"context": {"error_type": type(exc).__name__}})
            duration_ms = int((time.perf_counter() - started) * 1000)
            document.status = "failed"
            document.error_message = "Falha interna no processamento OCR"
            document.processed_at = utcnow()
            document.processing_duration_ms = duration_ms
            document.updated_at = utcnow()
            record_audit(
                db,
                action="document.processing_failed",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=document.workspace_id,
                entity_type="document",
                entity_id=str(document.id),
                result="error",
                metadata={
                    "filename": document.original_filename,
                    "error_type": type(exc).__name__,
                    "duration_ms": duration_ms,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(
                422, "PROCESSING_FAILED", "Falha interna no processamento OCR"
            ) from exc

        parsed = parse_pix_text(
            ocr_result.text,
            ocr_confidence=ocr_result.mean_confidence,
            line_confidences=ocr_result.line_confidences,
            word_confidences=ocr_result.word_confidences,
        )
        now = utcnow()
        duration_ms = int((time.perf_counter() - started) * 1000)

        receipt = db.scalar(
            select(PixReceipt).where(PixReceipt.document_id == document.id)
        )
        before_data = _receipt_snapshot(receipt) if receipt is not None else None
        existing_metadata = dict(receipt.extraction_metadata or {}) if receipt is not None else {}
        existing_manual = existing_metadata.get("manual_review")
        preserve_manual = (
            reprocess
            and not overwrite_manual
            and receipt is not None
            and isinstance(existing_manual, dict)
            and bool(existing_manual.get("edited_fields"))
        )

        merged_fields = dict(parsed.fields)
        preserved_fields: list[str] = []
        if preserve_manual and receipt is not None:
            current_fields = _receipt_fields(receipt)
            manual_field_set = set(existing_manual.get("edited_fields") or [])
            for fname in manual_field_set:
                if fname in current_fields:
                    merged_fields[fname] = current_fields[fname]
                    preserved_fields.append(fname)
            merged_fields["occurred_at"] = _build_occurred_at(
                merged_fields.get("date"),
                merged_fields.get("time"),
                merged_fields.get("timezone"),
            )

        alerts = list(parsed.alerts)
        if preserve_manual:
            alerts = missing_field_alerts(merged_fields)
            if parsed.date_ambiguous and "date" not in preserved_fields:
                for a in parsed.alerts:
                    if "ambígua" in a.lower():
                        alerts.append(a)
            if parsed.document_type == "desconhecido":
                alerts.append("Tipo de comprovante não identificado.")
            if (
                merged_fields.get("date")
                and merged_fields.get("time")
                and merged_fields.get("timezone") is None
            ):
                alerts.append("Fuso horário não informado no comprovante.")
        if not ocr_result.text.strip():
            alerts.insert(0, "OCR não extraiu texto legível do documento.")
        if ocr_result.mean_confidence < self.settings.ocr_min_confidence:
            alerts.append(
                "Baixa confiança média do OCR; revise os campos manualmente."
            )

        missing_fields = [
            name for name in PARSER_FIELD_NAMES if merged_fields.get(name) is None
        ]
        essential_missing = [
            field for field in ESSENTIAL_FIELDS if merged_fields.get(field) is None
        ]
        duplicate = self._find_duplicate_receipt(
            db,
            document_id=document.id,
            workspace_id=document.workspace_id,
            transaction_id=merged_fields.get("transaction_id"),
            end_to_end_id=merged_fields.get("end_to_end_id"),
        )
        if duplicate is not None:
            alerts.append(
                "Possível duplicidade: identificador já extraído em outro comprovante."
            )
            review_status = "possible_duplicate"
            duplicate_of_id = duplicate.id
            duplicate_reason = "Identificador da transação/End-to-End já existe em outro comprovante"
        else:
            review_status = "pending_review"
            duplicate_of_id = None
            duplicate_reason = None

        alerts = list(dict.fromkeys(alerts))
        date_needs_review = parsed.date_ambiguous and "date" not in preserved_fields
        complete_extraction = (
            not essential_missing
            and not date_needs_review
            and bool(ocr_result.text.strip())
            and ocr_result.mean_confidence >= self.settings.ocr_min_confidence
            and duplicate is None
        )
        document_status = "extracted" if complete_extraction else "needs_review"

        if receipt is None:
            receipt = PixReceipt(
                id=uuid4(),
                document_id=document.id,
                workspace_id=document.workspace_id,
            )
            db.add(receipt)
            history_action = "ocr_processed"
            audit_action = "document.processed"
        else:
            history_action = "reprocessed"
            audit_action = "document.reprocessed"

        occurred_at_dt: datetime | None = None
        if merged_fields.get("occurred_at"):
            try:
                occurred_at_dt = datetime.fromisoformat(merged_fields["occurred_at"])
            except ValueError:
                occurred_at_dt = None

        bank_profile_meta = parsed.bank_profile
        if preserve_manual and "financial_institution" in preserved_fields:
            manual_profile = detect_bank_profile_by_name(
                merged_fields.get("financial_institution")
            )
            bank_profile_meta = manual_profile.to_metadata() if manual_profile else None

        ocr_metadata = {
            "engine": ocr_result.engine,
            "languages": ocr_result.languages,
            "pages": ocr_result.page_count,
            "duration_ms": ocr_result.duration_ms,
            "mean_confidence": ocr_result.mean_confidence,
            "page_confidences": ocr_result.page_confidences,
            "rotation_applied": ocr_result.rotation_applied,
            "text_length": len(ocr_result.text),
            "notes": ocr_result.notes,
        }
        extraction_metadata: dict[str, Any] = {
            "parser_version": parsed.parser_version,
            "document_type": parsed.document_type,
            "bank_profile": bank_profile_meta,
            "date": merged_fields.get("date"),
            "time": merged_fields.get("time"),
            "timezone": merged_fields.get("timezone"),
            "occurred_at": merged_fields.get("occurred_at"),
            "date_ambiguous": date_needs_review,
            "date_format_detected": parsed.date_format_detected,
            "missing_fields": missing_fields,
            "essential_missing_fields": essential_missing,
            "alerts": alerts,
            "ocr": ocr_metadata,
            "duplicate_check": {
                "transaction_id": merged_fields.get("transaction_id"),
                "end_to_end_id": merged_fields.get("end_to_end_id"),
                "possible_duplicate": duplicate is not None,
                "duplicate_of_receipt_id": str(duplicate.id) if duplicate else None,
            },
        }
        if preserve_manual and isinstance(existing_manual, dict):
            preserved_manual = dict(existing_manual)
            preserved_manual["preserved_on_reprocess_at"] = now.isoformat()
            extraction_metadata["manual_review"] = preserved_manual

        ocr_confidence_data = {
            "fields": parsed.field_confidence,
            "ocr_overall": round(ocr_result.mean_confidence, 4),
        }

        receipt.occurred_at = occurred_at_dt
        receipt.amount = merged_fields.get("amount")
        receipt.payer_name = merged_fields.get("payer_name")
        receipt.receiver_name = merged_fields.get("receiver_name")
        receipt.financial_institution = merged_fields.get("financial_institution")
        receipt.transaction_id = merged_fields.get("transaction_id")
        receipt.end_to_end_id = merged_fields.get("end_to_end_id")
        receipt.description = merged_fields.get("description")
        receipt.ocr_text = ocr_result.text
        receipt.ocr_confidence = ocr_confidence_data
        receipt.extraction_metadata = extraction_metadata
        flag_modified(receipt, "extraction_metadata")
        flag_modified(receipt, "ocr_confidence")
        receipt.review_status = review_status
        receipt.duplicate_of_receipt_id = duplicate_of_id
        receipt.duplicate_reason = duplicate_reason
        receipt.confirmed_by = None
        receipt.confirmed_at = None
        receipt.processed_at = now
        receipt.updated_at = now

        document.page_count = ocr_result.page_count
        document.status = document_status
        document.processed_at = now
        document.processing_duration_ms = duration_ms
        document.error_message = None
        document.updated_at = now

        db.flush()
        after_data = _receipt_snapshot(receipt)
        db.add(
            ReceiptHistory(
                receipt_id=receipt.id,
                action=history_action,
                actor_user_id=user.id,
                before_data=before_data,
                after_data=after_data,
            )
        )
        record_audit(
            db,
            action=audit_action,
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=document.workspace_id,
            entity_type="document",
            entity_id=str(document.id),
            metadata={
                "filename": document.original_filename,
                "document_status": document_status,
                "review_status": review_status,
                "missing_fields": missing_fields,
                "alert_count": len(alerts),
                "duration_ms": duration_ms,
                "ocr_confidence": round(ocr_result.mean_confidence, 4),
                "possible_duplicate": duplicate is not None,
                "preserved_manual_fields": sorted(preserved_fields),
                "overwrite_manual": overwrite_manual,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(document)
        db.refresh(receipt)
        return document, receipt

    def _compose_review_alerts(
        self,
        *,
        metadata: dict[str, Any],
        receipt: PixReceipt,
        fields: dict[str, Any],
        duplicate: PixReceipt | None,
    ) -> list[str]:
        alerts: list[str] = []
        ocr_meta = metadata.get("ocr") or {}
        mean_confidence = ocr_meta.get("mean_confidence")
        if mean_confidence is None:
            mean_confidence = (receipt.ocr_confidence or {}).get("ocr_overall")
        if not (receipt.ocr_text or "").strip():
            alerts.append("OCR não extraiu texto legível do documento.")
        if (
            mean_confidence is not None
            and float(mean_confidence) < self.settings.ocr_min_confidence
        ):
            alerts.append(
                "Baixa confiança média do OCR; revise os campos manualmente."
            )
        if fields.get("date") and fields.get("time") and not fields.get("timezone"):
            alerts.append("Fuso horário não informado no comprovante.")
        if metadata.get("document_type", "desconhecido") == "desconhecido":
            alerts.append("Tipo de comprovante não identificado.")
        alerts.extend(missing_field_alerts(fields))
        if duplicate is not None:
            alerts.append(
                "Possível duplicidade: identificador já extraído em outro comprovante."
            )
        return list(dict.fromkeys(alerts))

    def update_review(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        payload: DocumentReviewUpdate,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Document, PixReceipt]:
        document = self._load_document(
            db,
            user=user,
            workspace_id=workspace_id,
            document_id=document_id,
            for_update=True,
        )
        receipt = db.scalar(
            select(PixReceipt)
            .where(PixReceipt.document_id == document.id)
            .with_for_update()
        )
        if receipt is None:
            raise AppError(
                409,
                "DOCUMENT_NOT_PROCESSED",
                "Processe o OCR do documento antes de editar os campos",
            )
        if receipt.review_status == "confirmed" or document.status == "confirmed":
            raise AppError(
                409,
                "DOCUMENT_ALREADY_CONFIRMED",
                "Comprovante já confirmado; os campos estão bloqueados",
            )
        if document.status not in ("extracted", "needs_review", "processed"):
            raise AppError(
                409,
                "DOCUMENT_NOT_READY",
                "Documento não está pronto para revisão",
            )
        provided = set(payload.model_fields_set)
        if not provided:
            raise AppError(
                400,
                "NO_FIELDS_TO_UPDATE",
                "Informe ao menos um campo para atualizar",
            )

        before_data = _receipt_snapshot(receipt)
        current_fields = _receipt_fields(receipt)
        new_fields = dict(current_fields)

        if "amount" in provided:
            new_fields["amount"] = _normalize_amount_input(payload.amount)
        if "date" in provided:
            new_fields["date"] = _normalize_date_input(payload.date)
        if "time" in provided:
            new_fields["time"] = _normalize_time_input(payload.time)
        if "timezone" in provided:
            new_fields["timezone"] = _normalize_timezone_input(payload.timezone)
        for name in (
            "payer_name",
            "receiver_name",
            "financial_institution",
            "transaction_id",
            "end_to_end_id",
            "description",
        ):
            if name in provided:
                value = _clean_text(getattr(payload, name))
                if name == "end_to_end_id" and value:
                    value = value.upper()
                new_fields[name] = value

        occurred_at: str | None = None
        if new_fields.get("date"):
            try:
                occurred_at = _build_occurred_at(
                    new_fields["date"],
                    new_fields.get("time"),
                    new_fields.get("timezone"),
                )
            except ValueError as exc:
                raise AppError(400, "INVALID_DATE", "Data inválida") from exc
        new_fields["occurred_at"] = occurred_at

        editable_names = (
            "amount",
            "date",
            "time",
            "timezone",
            "payer_name",
            "receiver_name",
            "financial_institution",
            "transaction_id",
            "end_to_end_id",
            "description",
        )
        changed_fields = [
            name for name in editable_names if new_fields.get(name) != current_fields.get(name)
        ]
        if not changed_fields:
            return document, receipt

        now = utcnow()
        duplicate = self._find_duplicate_receipt(
            db,
            document_id=document.id,
            workspace_id=document.workspace_id,
            transaction_id=new_fields.get("transaction_id"),
            end_to_end_id=new_fields.get("end_to_end_id"),
        )
        if duplicate is not None:
            review_status = "possible_duplicate"
            duplicate_of_id = duplicate.id
            duplicate_reason = (
                "Identificador da transação/End-to-End já existe em outro comprovante"
            )
        else:
            review_status = "pending_review"
            duplicate_of_id = None
            duplicate_reason = None

        missing_fields = [
            name for name in PARSER_FIELD_NAMES if new_fields.get(name) is None
        ]
        essential_missing = [
            field for field in ESSENTIAL_FIELDS if new_fields.get(field) is None
        ]
        metadata = dict(receipt.extraction_metadata or {})
        alerts = self._compose_review_alerts(
            metadata=metadata,
            receipt=receipt,
            fields=new_fields,
            duplicate=duplicate,
        )
        new_metadata = dict(metadata)
        updated_bank_profile = detect_bank_profile_by_name(
            new_fields.get("financial_institution")
        )
        new_metadata.update(
            {
                "date": new_fields.get("date"),
                "time": new_fields.get("time"),
                "timezone": new_fields.get("timezone"),
                "occurred_at": occurred_at,
                "date_ambiguous": False if "date" in changed_fields else bool(metadata.get("date_ambiguous", False)),
                "bank_profile": (
                    updated_bank_profile.to_metadata()
                    if updated_bank_profile is not None
                    else (None if "financial_institution" in changed_fields else metadata.get("bank_profile"))
                ),
                "missing_fields": missing_fields,
                "essential_missing_fields": essential_missing,
                "alerts": alerts,
                "duplicate_check": {
                    "transaction_id": new_fields.get("transaction_id"),
                    "end_to_end_id": new_fields.get("end_to_end_id"),
                    "possible_duplicate": duplicate is not None,
                    "duplicate_of_receipt_id": str(duplicate.id) if duplicate else None,
                },
            }
        )
        previous_manual = metadata.get("manual_review")
        previous_count = (
            int(previous_manual.get("edit_count", 0))
            if isinstance(previous_manual, dict)
            else 0
        )
        previous_edited = (
            set(previous_manual.get("edited_fields") or [])
            if isinstance(previous_manual, dict)
            else set()
        )
        cumulative_edited = sorted(previous_edited | set(changed_fields))
        new_metadata["manual_review"] = {
            "edited_at": now.isoformat(),
            "edited_by": str(user.id),
            "last_edited_fields": sorted(changed_fields),
            "edited_fields": cumulative_edited,
            "edit_count": previous_count + 1,
        }

        occurred_at_dt: datetime | None = None
        if occurred_at:
            try:
                occurred_at_dt = datetime.fromisoformat(occurred_at)
            except ValueError:
                occurred_at_dt = None

        receipt.occurred_at = occurred_at_dt
        receipt.amount = new_fields.get("amount")
        receipt.payer_name = new_fields.get("payer_name")
        receipt.receiver_name = new_fields.get("receiver_name")
        receipt.financial_institution = new_fields.get("financial_institution")
        receipt.transaction_id = new_fields.get("transaction_id")
        receipt.end_to_end_id = new_fields.get("end_to_end_id")
        receipt.description = new_fields.get("description")
        receipt.review_status = review_status
        receipt.duplicate_of_receipt_id = duplicate_of_id
        receipt.duplicate_reason = duplicate_reason
        receipt.extraction_metadata = new_metadata
        flag_modified(receipt, "extraction_metadata")
        receipt.updated_at = now

        document.status = (
            "extracted" if not essential_missing and duplicate is None else "needs_review"
        )
        document.error_message = None
        document.updated_at = now

        db.flush()
        db.add(
            ReceiptHistory(
                receipt_id=receipt.id,
                action="fields_updated",
                actor_user_id=user.id,
                before_data=before_data,
                after_data=_receipt_snapshot(receipt),
            )
        )
        record_audit(
            db,
            action="document.review_updated",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=document.workspace_id,
            entity_type="document",
            entity_id=str(document.id),
            metadata={
                "filename": document.original_filename,
                "changed_fields": sorted(changed_fields),
                "document_status": document.status,
                "review_status": review_status,
                "missing_count": len(missing_fields),
                "possible_duplicate": duplicate is not None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(document)
        db.refresh(receipt)
        return document, receipt

    def confirm_receipt(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Document, PixReceipt]:
        document = self._load_document(
            db,
            user=user,
            workspace_id=workspace_id,
            document_id=document_id,
            for_update=True,
        )
        receipt = db.scalar(
            select(PixReceipt)
            .where(PixReceipt.document_id == document.id)
            .with_for_update()
        )
        if receipt is None:
            raise AppError(
                409,
                "DOCUMENT_NOT_PROCESSED",
                "Processe o OCR do documento antes de confirmar",
            )
        if receipt.review_status == "confirmed" or document.status == "confirmed":
            raise AppError(
                409,
                "DOCUMENT_ALREADY_CONFIRMED",
                "Comprovante já confirmado",
            )
        if document.status not in ("extracted", "needs_review", "processed"):
            raise AppError(
                409,
                "DOCUMENT_NOT_READY",
                "Documento não está pronto para confirmação",
            )
        fields = _receipt_fields(receipt)
        essential_missing = [
            field for field in ESSENTIAL_FIELDS if fields.get(field) is None
        ]
        if essential_missing:
            raise AppError(
                422,
                "INCOMPLETE_REVIEW",
                "Preencha os campos essenciais antes de confirmar o comprovante",
                details={"missing_fields": essential_missing},
            )

        now = utcnow()
        duplicate = self._find_duplicate_receipt(
            db,
            document_id=document.id,
            workspace_id=document.workspace_id,
            transaction_id=fields.get("transaction_id"),
            end_to_end_id=fields.get("end_to_end_id"),
        )
        metadata = dict(receipt.extraction_metadata or {})
        if duplicate is not None:
            before_data = _receipt_snapshot(receipt)
            alerts = self._compose_review_alerts(
                metadata=metadata,
                receipt=receipt,
                fields=fields,
                duplicate=duplicate,
            )
            receipt.review_status = "possible_duplicate"
            receipt.duplicate_of_receipt_id = duplicate.id
            receipt.duplicate_reason = (
                "Identificador da transação/End-to-End já existe em outro comprovante"
            )
            new_metadata = dict(metadata)
            new_metadata["alerts"] = alerts
            new_metadata["duplicate_check"] = {
                "transaction_id": fields.get("transaction_id"),
                "end_to_end_id": fields.get("end_to_end_id"),
                "possible_duplicate": True,
                "duplicate_of_receipt_id": str(duplicate.id),
            }
            receipt.extraction_metadata = new_metadata
            receipt.updated_at = now
            document.status = "needs_review"
            document.updated_at = now
            db.flush()
            db.add(
                ReceiptHistory(
                    receipt_id=receipt.id,
                    action="duplicate_blocked",
                    actor_user_id=user.id,
                    before_data=before_data,
                    after_data=_receipt_snapshot(receipt),
                )
            )
            record_audit(
                db,
                action="document.confirmation_blocked",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=document.workspace_id,
                entity_type="document",
                entity_id=str(document.id),
                result="blocked",
                metadata={
                    "filename": document.original_filename,
                    "reason": "duplicate_identifier",
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(
                409,
                "DUPLICATE_TRANSACTION",
                "Identificador já existe em outro comprovante; corrija os dados antes de confirmar",
                details={"duplicate_receipt_id": str(duplicate.id)},
            )

        before_data = _receipt_snapshot(receipt)
        missing_fields = [
            name for name in PARSER_FIELD_NAMES if fields.get(name) is None
        ]
        alerts = self._compose_review_alerts(
            metadata=metadata,
            receipt=receipt,
            fields=fields,
            duplicate=None,
        )
        new_metadata = dict(metadata)
        new_metadata.update(
            {
                "missing_fields": missing_fields,
                "essential_missing_fields": [],
                "alerts": alerts,
                "duplicate_check": {
                    "transaction_id": fields.get("transaction_id"),
                    "end_to_end_id": fields.get("end_to_end_id"),
                    "possible_duplicate": False,
                    "duplicate_of_receipt_id": None,
                },
                "confirmation": {
                    "confirmed_by": str(user.id),
                    "confirmed_at": now.isoformat(),
                },
            }
        )
        receipt.review_status = "confirmed"
        receipt.confirmed_by = user.id
        receipt.confirmed_at = now
        receipt.duplicate_of_receipt_id = None
        receipt.duplicate_reason = None
        receipt.extraction_metadata = new_metadata
        receipt.updated_at = now
        document.status = "confirmed"
        document.error_message = None
        document.updated_at = now
        try:
            db.flush()
            db.add(
                ReceiptHistory(
                    receipt_id=receipt.id,
                    action="confirmed",
                    actor_user_id=user.id,
                    before_data=before_data,
                    after_data=_receipt_snapshot(receipt),
                )
            )
            record_audit(
                db,
                action="document.confirmed",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=document.workspace_id,
                entity_type="document",
                entity_id=str(document.id),
                metadata={
                    "filename": document.original_filename,
                    "document_status": "confirmed",
                    "review_status": "confirmed",
                    "has_transaction_id": fields.get("transaction_id") is not None,
                    "has_end_to_end_id": fields.get("end_to_end_id") is not None,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(
                409,
                "DUPLICATE_TRANSACTION",
                "Identificador já confirmado em outro comprovante",
            ) from exc
        db.refresh(document)
        db.refresh(receipt)
        return document, receipt

    def get_document_history(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        workspace_id: UUID | None = None,
    ) -> tuple[Document, PixReceipt, list[ReceiptHistory]]:
        document = self._load_document(
            db, user=user, workspace_id=workspace_id, document_id=document_id
        )
        receipt = db.scalar(
            select(PixReceipt).where(PixReceipt.document_id == document.id)
        )
        if receipt is None:
            raise AppError(
                409,
                "DOCUMENT_NOT_PROCESSED",
                "Documento ainda não foi processado",
            )
        rows = list(
            db.scalars(
                select(ReceiptHistory)
                .options(selectinload(ReceiptHistory.actor))
                .where(ReceiptHistory.receipt_id == receipt.id)
                .order_by(
                    ReceiptHistory.created_at.asc(), ReceiptHistory.id.asc()
                )
            ).all()
        )
        return document, receipt, rows
