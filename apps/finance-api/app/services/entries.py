"""Serviço de lançamentos financeiros e exportação para Excel (.xlsx).

Regras fundamentais (Ordem 007):
- Somente comprovantes com status CONFIRMED e revisão confirmada podem ser lançados.
- Controle rígido de duplicidade (document_id, receipt_id, end_to_end_id, transaction_id)
  com lock transacional e pg_advisory_xact_lock contra concorrência.
- PostgreSQL é a fonte da verdade; Excel é gerado atomicamente a partir do banco.
- Isolamento estrito por usuário: cada usuário só vê, lança e baixa sua própria planilha.
"""
from __future__ import annotations

from datetime import date as date_cls
from decimal import Decimal
import hashlib
from pathlib import Path
import re
import threading
import unicodedata
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models import (
    AppUser,
    Document,
    Export,
    FinancialEntry,
    PixReceipt,
    ReceiptHistory,
)
from app.schemas.entries import CreateEntryRequest
from app.services.audit import record_audit
from app.services.debts import MonthlySpreadsheetManager
from app.services.excel_service import ExcelWorkbookService
from app.services.pix_parser import ESSENTIAL_FIELDS

logger = get_logger(__name__)

_SENT_MARKERS_RE = re.compile(
    r"\b(?:pix\s+enviado|transferencia\s+enviada|pagamento\s+pix|"
    r"comprovante\s+de\s+pagamento|comprovante\s+de\s+envio|"
    r"voce\s+enviou|valor\s+enviado|pix\s*-\s*pagamento)\b",
    re.IGNORECASE,
)
_RECEIVED_MARKERS_RE = re.compile(
    r"\b(?:pix\s+recebido|transferencia\s+recebida|"
    r"comprovante\s+de\s+recebimento|voce\s+recebeu|valor\s+recebido)\b",
    re.IGNORECASE,
)


def _fold(text_val: str | None) -> str:
    if not text_val:
        return ""
    normalized = unicodedata.normalize("NFKD", text_val)
    return normalized.encode("ascii", "ignore").decode("ascii").lower()


def suggest_movement_type(receipt: PixReceipt | None) -> str | None:
    """Classifica PIX recebido vs PIX enviado apenas quando há evidência clara.

    Não presume que o pagador ou recebedor seja sempre o usuário.
    Retorna None quando não há evidência suficiente ou há sinais conflitantes.
    """
    if receipt is None:
        return None
    ocr_folded = _fold(receipt.ocr_text)
    sent = bool(_SENT_MARKERS_RE.search(ocr_folded))
    received = bool(_RECEIVED_MARKERS_RE.search(ocr_folded))
    if sent and not received:
        return "pix_sent"
    if received and not sent:
        return "pix_received"
    return None


def _advisory_lock_key(namespace: str, value: str) -> int:
    digest = hashlib.sha256(f"{namespace}:{value}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _normalize_locale(raw: str | None) -> str:
    cleaned = (raw or "pt-BR").strip()
    if not cleaned or len(cleaned) > 20 or not re.fullmatch(r"[A-Za-z0-9_-]+", cleaned):
        return "pt-BR"
    return cleaned


class FinancialEntryService:
    def __init__(
        self,
        settings: Settings,
        sheets: MonthlySpreadsheetManager | None = None,
    ) -> None:
        self.settings = settings
        self.sheets = sheets or MonthlySpreadsheetManager(settings)
        self.excel = self.sheets.excel
        self._locks_guard = threading.Lock()
        self._doc_locks: dict[str, threading.Lock] = {}

    def _get_doc_lock(self, document_id: UUID) -> threading.Lock:
        key = str(document_id)
        with self._locks_guard:
            lock = self._doc_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._doc_locks[key] = lock
            return lock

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

    def create_entry_from_document(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        payload: CreateEntryRequest,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FinancialEntry:
        with self._get_doc_lock(document_id):
            return self._create_entry_locked(
                db,
                user=user,
                workspace_id=workspace_id,
                document_id=document_id,
                payload=payload,
                ip_address=ip_address,
                user_agent=user_agent,
            )

    def _create_entry_locked(
        self,
        db: Session,
        *,
        user: AppUser,
        document_id: UUID,
        payload: CreateEntryRequest,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FinancialEntry:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)

        # Lock transacional no PostgreSQL contra requisições simultâneas para o mesmo documento
        doc_lock = _advisory_lock_key("financial_entry_doc", str(document_id))
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": doc_lock})

        document = db.scalar(
            select(Document)
            .where(Document.id == document_id, Document.deleted_at.is_(None))
            .with_for_update()
        )
        if document is None:
            raise AppError(404, "DOCUMENT_NOT_FOUND", "Documento não encontrado")

        # Isolamento estrito por workspace
        if document.workspace_id != ws_id:
            raise AppError(
                403,
                "ENTRY_ACCESS_DENIED",
                "Você não tem permissão para gerar lançamento para o comprovante de outro workspace",
            )

        receipt = db.scalar(
            select(PixReceipt)
            .where(PixReceipt.document_id == document.id)
            .with_for_update()
        )
        if receipt is None:
            raise AppError(
                422,
                "DOCUMENT_NOT_CONFIRMED",
                "O comprovante precisa ser processado, revisado e confirmado antes do lançamento.",
            )

        if document.status != "confirmed" or receipt.review_status != "confirmed":
            raise AppError(
                422,
                "DOCUMENT_NOT_CONFIRMED",
                "Somente comprovantes com status CONFIRMED podem gerar lançamentos financeiros.",
            )

        # Controle de duplicidade pelo próprio comprovante (idempotência + recuperação de falha)
        existing_for_doc = db.scalar(
            select(FinancialEntry)
            .where(FinancialEntry.document_id == document.id)
            .with_for_update()
        )
        if existing_for_doc is not None and existing_for_doc.export_status == "exported":
            raise AppError(
                409,
                "ALREADY_EXPORTED",
                "Este comprovante já possui um lançamento financeiro.",
                details={"entry_id": str(existing_for_doc.id)},
            )

        # Valida campos essenciais confirmados
        metadata: dict[str, Any] = receipt.extraction_metadata or {}
        date_str = metadata.get("date")
        if not date_str and receipt.occurred_at is not None:
            date_str = receipt.occurred_at.date().isoformat()
        time_str = metadata.get("time")
        tz_str = metadata.get("timezone")

        confirmed_fields = {
            "amount": receipt.amount,
            "date": date_str,
            "time": time_str,
            "payer_name": receipt.payer_name,
            "receiver_name": receipt.receiver_name,
            "financial_institution": receipt.financial_institution,
            "transaction_id": receipt.transaction_id,
        }
        missing = [f for f in ESSENTIAL_FIELDS if confirmed_fields.get(f) is None]
        if missing:
            raise AppError(
                422,
                "INCOMPLETE_CONFIRMED_RECEIPT",
                "Campos essenciais ausentes no comprovante confirmado.",
                details={"missing_fields": missing},
            )

        try:
            entry_date = date_cls.fromisoformat(str(date_str))
        except ValueError as exc:
            raise AppError(
                422, "INVALID_CONFIRMED_DATE", "Data confirmada inválida para lançamento"
            ) from exc

        # Classificação da movimentação (não presume pagador/recebedor)
        movement_type = payload.movement_type or suggest_movement_type(receipt)
        if movement_type not in ("pix_received", "pix_sent"):
            raise AppError(
                422,
                "MOVEMENT_TYPE_REQUIRED",
                "Selecione o tipo de movimentação (PIX recebido ou PIX enviado) antes de gerar o lançamento.",
            )

        # Lock por workspace para serializar verificação de duplicidade e atualização da planilha
        user_lock = _advisory_lock_key("financial_entry_ws", str(ws_id))
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": user_lock})

        # Controle de duplicidade por End-to-End (bloqueio rígido no mesmo workspace)
        if receipt.end_to_end_id:
            e2e_dup = db.scalar(
                select(FinancialEntry).where(
                    FinancialEntry.workspace_id == ws_id,
                    FinancialEntry.deleted_at.is_(None),
                    FinancialEntry.document_id != document.id,
                    func.upper(FinancialEntry.end_to_end_id)
                    == receipt.end_to_end_id.upper(),
                )
            )
            if e2e_dup is not None:
                raise AppError(
                    409,
                    "DUPLICATE_END_TO_END",
                    "Já existe um lançamento com este código End-to-End na sua conta.",
                    details={"existing_entry_id": str(e2e_dup.id)},
                )

        # Alerta de possível duplicidade por identificador da transação (mesmo usuário)
        if receipt.transaction_id and not payload.allow_duplicate_transaction_id:
            tx_dup = db.scalar(
                select(FinancialEntry).where(
                    FinancialEntry.user_id == user.id,
                    FinancialEntry.document_id != document.id,
                    func.upper(FinancialEntry.transaction_id)
                    == receipt.transaction_id.upper(),
                )
            )
            if tx_dup is not None:
                raise AppError(
                    409,
                    "POSSIBLE_DUPLICATE_TRANSACTION",
                    "Possível duplicidade: já existe um lançamento com este identificador da transação.",
                    details={"existing_entry_id": str(tx_dup.id)},
                )

        now = utcnow()
        locale = _normalize_locale(payload.locale)
        category = (payload.category or "").strip() or None

        year = entry_date.year
        month = entry_date.month
        monthly_key = self.excel.monthly_workspace_storage_key(ws_id, year, month)

        # Registra intenção de exportação em finance.exports
        export_record = Export(
            id=uuid4(),
            format="xlsx",
            filters={"document_id": str(document.id), "year": year, "month": month, "locale": locale},
            storage_key=monthly_key,
            status="processing",
            requested_by=user.id,
            workspace_id=ws_id,
        )
        db.add(export_record)

        if existing_for_doc is not None:
            # Retentativa segura sobre registro que falhou anteriormente (sem duplicar)
            entry = existing_for_doc
            entry.export_id = export_record.id
            entry.movement_type = movement_type
            entry.category = category
            entry.entry_date = entry_date
            entry.entry_time = time_str
            entry.timezone = tz_str
            entry.occurred_at = receipt.occurred_at
            entry.amount = receipt.amount
            entry.payer_name = receipt.payer_name
            entry.receiver_name = receipt.receiver_name
            entry.financial_institution = receipt.financial_institution
            entry.transaction_id = receipt.transaction_id
            entry.end_to_end_id = receipt.end_to_end_id
            entry.description = receipt.description
            entry.excel_storage_key = monthly_key
            entry.export_status = "pending"
            entry.export_error = None
            entry.locale = locale
            entry.updated_at = now
        else:
            entry = FinancialEntry(
                id=uuid4(),
                document_id=document.id,
                receipt_id=receipt.id,
                user_id=user.id,
                workspace_id=ws_id,
                export_id=export_record.id,
                movement_type=movement_type,
                category=category,
                entry_date=entry_date,
                entry_time=time_str,
                timezone=tz_str,
                occurred_at=receipt.occurred_at,
                amount=receipt.amount,
                payer_name=receipt.payer_name,
                receiver_name=receipt.receiver_name,
                financial_institution=receipt.financial_institution,
                transaction_id=receipt.transaction_id,
                end_to_end_id=receipt.end_to_end_id,
                description=receipt.description,
                source_filename=document.original_filename,
                source_sha256=document.sha256,
                excel_storage_key=monthly_key,
                export_status="pending",
                locale=locale,
                created_by=user.id,
            )
            db.add(entry)

        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(
                409,
                "ALREADY_EXPORTED",
                "Este comprovante ou código End-to-End já possui um lançamento financeiro.",
            ) from exc

        # Atualiza atomicamente a planilha MENSAL (PIX + Parcelas) daquele usuário e mês
        entry.export_status = "exported"
        entry.exported_at = now

        try:
            sheet = self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=year,
                month=month,
                locale=locale,
                extra_entry=entry,
                record_export=False,
                raise_on_error=True,
            )
            storage_key = sheet.storage_key
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Falha ao gravar planilha Excel mensal do usuário",
                extra={"context": {"error_type": type(exc).__name__, "year": year, "month": month}},
            )
            entry.export_status = "failed"
            entry.exported_at = None
            entry.export_error = "Falha ao atualizar a planilha Excel mensal"
            entry.updated_at = utcnow()
            export_record.status = "failed"
            export_record.error_message = "Falha ao gravar planilha Excel mensal"
            export_record.completed_at = utcnow()
            record_audit(
                db,
                action="entry.export_failed",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=entry.workspace_id,
                entity_type="financial_entry",
                entity_id=str(entry.id),
                result="error",
                metadata={
                    "filename": document.original_filename,
                    "document_id": str(document.id),
                    "export_id": str(export_record.id),
                    "year": year,
                    "month": month,
                    "error_type": type(exc).__name__,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            raise AppError(
                500,
                "EXCEL_EXPORT_FAILED",
                "Não foi possível gravar a planilha Excel mensal. O comprovante não foi marcado como exportado; tente novamente.",
            ) from exc

        entry.excel_storage_key = storage_key
        entry.export_status = "exported"
        entry.exported_at = now
        entry.export_error = None
        entry.updated_at = now

        export_record.storage_key = storage_key
        export_record.status = "completed"
        export_record.completed_at = now

        db.add(
            ReceiptHistory(
                receipt_id=receipt.id,
                action="financial_entry_exported",
                actor_user_id=user.id,
                before_data={"exported": False},
                after_data={
                    "exported": True,
                    "entry_id": str(entry.id),
                    "export_id": str(export_record.id),
                    "movement_type": movement_type,
                    "year": year,
                    "month": month,
                    "exported_at": now.isoformat(),
                },
            )
        )
        record_audit(
            db,
            action="entry.exported",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=entry.workspace_id,
            entity_type="financial_entry",
            entity_id=str(entry.id),
            metadata={
                "filename": document.original_filename,
                "document_id": str(document.id),
                "export_id": str(export_record.id),
                "movement_type": movement_type,
                "year": year,
                "month": month,
                "pix_rows_in_month": sheet.pix_count,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(entry)
        return entry

    def list_entries(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        movement_type: str | None = None,
        institution: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[FinancialEntry], dict[str, Any]]:
        if movement_type and movement_type not in ("pix_received", "pix_sent"):
            raise AppError(400, "INVALID_MOVEMENT_TYPE", "Tipo de movimentação inválido")
        if status and status not in ("pending", "exported", "failed"):
            raise AppError(400, "INVALID_STATUS_FILTER", "Status de lançamento inválido")

        parsed_from: date_cls | None = None
        parsed_to: date_cls | None = None
        if date_from:
            try:
                parsed_from = date_cls.fromisoformat(date_from.strip())
            except ValueError as exc:
                raise AppError(400, "INVALID_DATE_FILTER", "Data inicial inválida") from exc
        if date_to:
            try:
                parsed_to = date_cls.fromisoformat(date_to.strip())
            except ValueError as exc:
                raise AppError(400, "INVALID_DATE_FILTER", "Data final inválida") from exc
        if parsed_from and parsed_to and parsed_from > parsed_to:
            raise AppError(
                400,
                "INVALID_DATE_FILTER",
                "Data inicial deve ser anterior ou igual à data final",
            )

        # Isolamento estrito por workspace (ignorando excluídos logicamente)
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        query = select(FinancialEntry).where(
            FinancialEntry.workspace_id == ws_id,
            FinancialEntry.deleted_at.is_(None),
        )
        if parsed_from:
            query = query.where(FinancialEntry.entry_date >= parsed_from)
        if parsed_to:
            query = query.where(FinancialEntry.entry_date <= parsed_to)
        if movement_type:
            query = query.where(FinancialEntry.movement_type == movement_type)
        if institution and institution.strip():
            query = query.where(
                FinancialEntry.financial_institution.ilike(f"%{institution.strip()}%")
            )
        if status:
            query = query.where(FinancialEntry.export_status == status)

        entries = list(
            db.scalars(
                query.order_by(
                    FinancialEntry.entry_date.desc(), FinancialEntry.created_at.desc()
                )
                .limit(limit)
                .offset(offset)
            ).all()
        )

        # KPIs calculados a partir de todos os lançamentos exportados do workspace no PostgreSQL
        all_exported = list(
            db.scalars(
                select(FinancialEntry).where(
                    FinancialEntry.workspace_id == ws_id,
                    FinancialEntry.deleted_at.is_(None),
                    FinancialEntry.export_status == "exported",
                )
            ).all()
        )
        received_entries = [e for e in all_exported if e.movement_type == "pix_received"]
        sent_entries = [e for e in all_exported if e.movement_type == "pix_sent"]
        total_received = sum((e.amount for e in received_entries), Decimal("0.00"))
        total_sent = sum((e.amount for e in sent_entries), Decimal("0.00"))
        last_entry_at = max((e.created_at for e in all_exported), default=None)

        last_export = db.scalar(
            select(Export)
            .where(Export.workspace_id == ws_id, Export.status == "completed")
            .order_by(Export.completed_at.desc())
            .limit(1)
        )
        has_any_sheet = len(all_exported) > 0
        summary = {
            "total_entries": len(all_exported),
            "total_received_count": len(received_entries),
            "total_sent_count": len(sent_entries),
            "total_received_amount": f"{total_received:.2f}",
            "total_sent_amount": f"{total_sent:.2f}",
            "last_entry_at": last_entry_at,
            "last_export_at": last_export.completed_at if last_export else None,
            "has_excel_file": has_any_sheet,
        }
        return entries, summary

    def get_entry(
        self,
        db: Session,
        *,
        user: AppUser,
        entry_id: UUID,
        workspace_id: UUID | None = None,
    ) -> FinancialEntry:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        entry = db.scalar(
            select(FinancialEntry).where(
                FinancialEntry.id == entry_id,
                FinancialEntry.deleted_at.is_(None),
            )
        )
        if entry is None:
            raise AppError(404, "ENTRY_NOT_FOUND", "Lançamento não encontrado")
        if entry.workspace_id != ws_id:
            raise AppError(
                403,
                "ENTRY_ACCESS_DENIED",
                "Você não tem permissão para acessar este lançamento",
            )
        return entry

    def update_entry(
        self,
        db: Session,
        *,
        user: AppUser,
        entry_id: UUID,
        workspace_id: UUID | None = None,
        category: str | None = None,
        description: str | None = None,
        movement_type: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FinancialEntry:
        entry = self.get_entry(
            db, user=user, workspace_id=workspace_id, entry_id=entry_id
        )
        changes: dict[str, Any] = {}
        if category is not None:
            cleaned = category.strip() or None
            if cleaned != entry.category:
                changes["category"] = {"before": entry.category, "after": cleaned}
                entry.category = cleaned
        if description is not None:
            cleaned_desc = description.strip() or None
            if cleaned_desc != entry.description:
                changes["description"] = {
                    "before": entry.description,
                    "after": cleaned_desc,
                }
                entry.description = cleaned_desc
        if movement_type is not None:
            if movement_type not in ("pix_received", "pix_sent"):
                raise AppError(400, "INVALID_MOVEMENT_TYPE", "Tipo de movimentação inválido")
            if movement_type != entry.movement_type:
                changes["movement_type"] = {
                    "before": entry.movement_type,
                    "after": movement_type,
                }
                entry.movement_type = movement_type
        if changes:
            entry.updated_at = utcnow()
            record_audit(
                db,
                action="financial_entry.updated",
                actor_user_id=user.id,
                actor_email=user.email,
                actor_name=user.name,
                workspace_id=entry.workspace_id,
                entity_type="financial_entry",
                entity_id=str(entry.id),
                metadata={"changes": changes},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            try:
                self.sheets.sync_month_spreadsheet(
                    db,
                    user_id=user.id,
                    workspace_id=entry.workspace_id,
                    year=entry.entry_date.year,
                    month=entry.entry_date.month,
                    locale=entry.locale or "pt-BR",
                    record_export=False,
                    raise_on_error=False,
                )
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
            db.refresh(entry)
        return entry

    def soft_delete_entry(
        self,
        db: Session,
        *,
        user: AppUser,
        entry_id: UUID,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        entry = self.get_entry(
            db, user=user, workspace_id=workspace_id, entry_id=entry_id
        )
        now = utcnow()
        year, month = entry.entry_date.year, entry.entry_date.month
        ws_id = entry.workspace_id
        entry.deleted_at = now
        entry.deleted_by_user_id = user.id
        entry.updated_at = now
        record_audit(
            db,
            action="financial_entry.deleted",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_id,
            entity_type="financial_entry",
            entity_id=str(entry.id),
            metadata={"amount": f"{entry.amount:.2f}", "soft_delete": True},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        try:
            self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=year,
                month=month,
                locale=entry.locale or "pt-BR",
                record_export=False,
                raise_on_error=False,
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
        return {"deleted": True, "entry_id": str(entry_id)}

    def list_export_history(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        limit: int = 50,
    ) -> list[Export]:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        return list(
            db.scalars(
                select(Export)
                .where(Export.workspace_id == ws_id)
                .order_by(Export.created_at.desc())
                .limit(limit)
            ).all()
        )

    def get_user_excel_download_bytes(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        year: int | None = None,
        month: int | None = None,
        locale: str = "pt-BR",
    ) -> tuple[bytes, int, int]:
        ws_id = self._resolve_workspace_id(db, user, workspace_id)
        if year is not None and month is not None:
            data = self.sheets.get_monthly_download_bytes(
                db,
                user=user,
                workspace_id=ws_id,
                year=year,
                month=month,
                locale=locale,
            )
            return data, year, month

        latest = db.scalar(
            select(FinancialEntry)
            .where(
                FinancialEntry.workspace_id == ws_id,
                FinancialEntry.deleted_at.is_(None),
                FinancialEntry.export_status == "exported",
            )
            .order_by(FinancialEntry.entry_date.desc(), FinancialEntry.created_at.desc())
            .limit(1)
        )
        if latest is None:
            raise AppError(
                404,
                "EXCEL_NOT_FOUND",
                "Nenhum lançamento financeiro exportado encontrado para este workspace.",
            )
        y, m = latest.entry_date.year, latest.entry_date.month
        data = self.sheets.get_monthly_download_bytes(
            db, user=user, workspace_id=ws_id, year=y, month=m, locale=locale
        )
        return data, y, m

    def get_user_excel_download_path(
        self,
        db: Session,
        *,
        user: AppUser,
        year: int | None = None,
        month: int | None = None,
        locale: str = "pt-BR",
    ) -> tuple[Path, int, int]:
        if year is not None and month is not None:
            path = self.sheets.get_monthly_download_path(
                db, user=user, year=year, month=month, locale=locale
            )
            return path, year, month

        # Se período não informado, seleciona o mês mais recente com lançamento exportado
        latest = db.scalar(
            select(FinancialEntry)
            .where(
                FinancialEntry.user_id == user.id,
                FinancialEntry.export_status == "exported",
            )
            .order_by(FinancialEntry.entry_date.desc(), FinancialEntry.created_at.desc())
            .limit(1)
        )
        if latest is None:
            raise AppError(
                404,
                "EXCEL_NOT_FOUND",
                "Nenhum lançamento financeiro exportado encontrado para sua conta.",
            )
        y, m = latest.entry_date.year, latest.entry_date.month
        path = self.sheets.get_monthly_download_path(
            db, user=user, year=y, month=m, locale=locale
        )
        return path, y, m
