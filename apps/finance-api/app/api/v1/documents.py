from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, Query, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_financial_workspace_context
from app.core.config import Settings
from app.core.errors import AppError, ForbiddenError
from app.core.request_meta import get_client_ip
from app.core.security import utcnow
from app.models import AppUser, Document, FinancialEntry, PixReceipt
from app.schemas.documents import (
    DocumentDetail,
    DocumentHistoryEntry,
    DocumentHistoryOut,
    DocumentReviewUpdate,
    DocumentStatusOut,
    DocumentSummary,
    ExtractedFieldsOut,
    ExtractionResultOut,
)
from app.schemas.entries import CreateEntryRequest
from app.services.audit import record_audit
from app.services.documents import DocumentService
from app.services.entries import suggest_movement_type
from app.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/documents", tags=["documents"])


def _service(request: Request) -> DocumentService:
    return request.app.state.document_service


def _serializer_fields(receipt: PixReceipt) -> ExtractedFieldsOut:
    metadata: dict[str, Any] = receipt.extraction_metadata or {}
    confidence_data = receipt.ocr_confidence or {}
    return ExtractedFieldsOut(
        amount=str(receipt.amount) if receipt.amount is not None else None,
        date=metadata.get("date"),
        time=metadata.get("time"),
        timezone=metadata.get("timezone"),
        occurred_at=metadata.get("occurred_at") or (
            receipt.occurred_at.isoformat() if receipt.occurred_at is not None else None
        ),
        payer_name=receipt.payer_name,
        receiver_name=receipt.receiver_name,
        financial_institution=receipt.financial_institution,
        transaction_id=receipt.transaction_id,
        end_to_end_id=receipt.end_to_end_id,
        description=receipt.description,
        document_type=metadata.get("document_type", "desconhecido"),
    )


def _serialize_document(
    document: Document,
    receipt: PixReceipt | None = None,
    entry: FinancialEntry | None = None,
    deleted_by_name: str | None = None,
) -> DocumentDetail:
    receipt_obj = receipt
    if receipt_obj is None:
        try:
            receipt_obj = document.receipt
        except Exception:  # noqa: BLE001
            receipt_obj = None
    metadata: dict[str, Any] = (
        receipt_obj.extraction_metadata if receipt_obj is not None else None
    ) or {}
    confidence_data: dict[str, Any] = (
        receipt_obj.ocr_confidence if receipt_obj is not None else None
    ) or {}
    extraction = None
    if receipt_obj is not None:
        confirmer = receipt_obj.confirmer
        extraction = ExtractionResultOut(
            receipt_id=receipt_obj.id,
            review_status=receipt_obj.review_status,
            fields=_serializer_fields(receipt_obj),
            missing_fields=list(metadata.get("missing_fields", [])),
            alerts=list(metadata.get("alerts", [])),
            confidence=dict(confidence_data.get("fields", {})),
            ocr_overall_confidence=confidence_data.get("ocr_overall"),
            ocr_text=receipt_obj.ocr_text,
            metadata=metadata,
            processed_at=receipt_obj.processed_at,
            confirmed_by=receipt_obj.confirmed_by,
            confirmed_by_name=confirmer.name if confirmer is not None else None,
            confirmed_at=receipt_obj.confirmed_at,
        )
    return DocumentDetail(
        id=document.id,
        original_filename=document.original_filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        sha256=document.sha256,
        page_count=document.page_count,
        status=document.status,
        uploaded_by=document.uploaded_by,
        uploaded_by_name=(
            document.uploader.name
            if getattr(document, "uploader", None) is not None
            else None
        ),
        deleted_at=document.deleted_at,
        deleted_by_user_id=document.deleted_by_user_id,
        deleted_by_name=deleted_by_name,
        processed_at=document.processed_at,
        processing_duration_ms=document.processing_duration_ms,
        error_message=document.error_message,
        created_at=document.created_at,
        updated_at=document.updated_at,
        review_status=receipt_obj.review_status if receipt_obj is not None else None,
        extracted_amount=(
            str(receipt_obj.amount) if receipt_obj is not None and receipt_obj.amount is not None else None
        ),
        transaction_id=receipt_obj.transaction_id if receipt_obj is not None else None,
        financial_entry_id=entry.id if entry is not None else None,
        financial_entry_status=entry.export_status if entry is not None else None,
        financial_entry_exported_at=entry.exported_at if entry is not None else None,
        suggested_movement_type=suggest_movement_type(receipt_obj),
        extraction=extraction,
    )


def _serialize_summary(
    document: Document,
    entry: FinancialEntry | None = None,
    deleted_by_name: str | None = None,
) -> DocumentSummary:
    detail = _serialize_document(
        document, entry=entry, deleted_by_name=deleted_by_name
    )
    return DocumentSummary.model_validate(detail.model_dump(exclude={"extraction"}))


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    ip_address = get_client_ip(request, settings)
    user_agent = request.headers.get("user-agent")
    return ip_address, user_agent


@router.post(
    "/upload",
    response_model=DocumentDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar comprovante PIX (PNG, JPG/JPEG ou PDF)",
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    auto_process: bool = Query(default=True),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    ip_address, user_agent = _request_meta(request)
    try:
        document = await _service(request).upload(
            db,
            user=ws_ctx.user,
            workspace_id=ws_ctx.workspace_id,
            upload=file,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    finally:
        await file.close()

    # Ordem 034: executar OCR automaticamente após o upload (sem mascarar falhas)
    receipt: PixReceipt | None = None
    if auto_process and document.status == "uploaded":
        try:
            document, receipt = _service(request).process_document(
                db,
                user=ws_ctx.user,
                workspace_id=ws_ctx.workspace_id,
                document_id=document.id,
                reprocess=False,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        except AppError:
            db.refresh(document)
            receipt = document.receipt
    return _serialize_document(document, receipt)


@router.get(
    "",
    response_model=list[DocumentSummary],
    summary="Listar documentos do workspace ativo",
)
def list_documents(
    request: Request,
    include_deleted: bool = Query(default=False),
    status_filter: str | None = Query(default=None, alias="status"),
    review_status: str | None = Query(default=None),
    date_from: str | None = Query(default=None, description="Data inicial AAAA-MM-DD"),
    date_to: str | None = Query(default=None, description="Data final AAAA-MM-DD"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    documents = _service(request).list_documents(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        include_deleted=include_deleted,
        status=status_filter,
        review_status=review_status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    doc_ids = [doc.id for doc in documents]
    entries_by_doc: dict[UUID, FinancialEntry] = {}
    if doc_ids:
        rows = db.scalars(
            select(FinancialEntry).where(
                FinancialEntry.document_id.in_(doc_ids),
                FinancialEntry.deleted_at.is_(None),
            )
        ).all()
        entries_by_doc = {row.document_id: row for row in rows}
    deleter_ids = {
        doc.deleted_by_user_id for doc in documents if doc.deleted_by_user_id is not None
    }
    deleter_names: dict[UUID, str] = {}
    if deleter_ids:
        for u in db.scalars(select(AppUser).where(AppUser.id.in_(deleter_ids))).all():
            deleter_names[u.id] = u.name
    return [
        _serialize_summary(
            document,
            entry=entries_by_doc.get(document.id),
            deleted_by_name=(
                deleter_names.get(document.deleted_by_user_id)
                if document.deleted_by_user_id is not None
                else None
            ),
        )
        for document in documents
    ]


@router.get(
    "/{document_id}",
    response_model=DocumentDetail,
    summary="Detalhe do documento e resultado da extraÃ§Ã£o",
)
def get_document(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    document = _service(request)._load_document(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
    )
    _ = document.receipt
    entry = db.scalar(
        select(FinancialEntry).where(
            FinancialEntry.document_id == document.id,
            FinancialEntry.deleted_at.is_(None),
        )
    )
    return _serialize_document(document, entry=entry)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusOut,
    summary="Status do processamento do documento",
)
def get_document_status(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentStatusOut:
    document = _service(request)._load_document(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
    )
    receipt = document.receipt
    metadata: dict[str, Any] = (
        receipt.extraction_metadata if receipt is not None else None
    ) or {}
    return DocumentStatusOut(
        id=document.id,
        status=document.status,
        error_message=document.error_message,
        processed_at=document.processed_at,
        processing_duration_ms=document.processing_duration_ms,
        updated_at=document.updated_at,
        review_status=receipt.review_status if receipt is not None else None,
        missing_fields=list(metadata.get("missing_fields", [])),
        alerts=list(metadata.get("alerts", [])),
        confirmed_by=receipt.confirmed_by if receipt is not None else None,
        confirmed_by_name=(
            receipt.confirmer.name
            if receipt is not None and receipt.confirmer is not None
            else None
        ),
        confirmed_at=receipt.confirmed_at if receipt is not None else None,
    )


@router.get(
    "/{document_id}/history",
    response_model=DocumentHistoryOut,
    summary="HistÃ³rico de OCR, revisÃµes e confirmaÃ§Ã£o do documento",
)
def get_document_history(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentHistoryOut:
    document, receipt, rows = _service(request).get_document_history(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
    )
    return DocumentHistoryOut(
        document_id=document.id,
        receipt_id=receipt.id,
        events=[
            DocumentHistoryEntry(
                id=row.id,
                action=row.action,
                actor_user_id=row.actor_user_id,
                actor_email=row.actor.email if row.actor is not None else None,
                actor_name=row.actor.name if row.actor is not None else None,
                created_at=row.created_at,
                before_data=row.before_data,
                after_data=row.after_data,
            )
            for row in rows
        ],
    )


@router.patch(
    "/{document_id}/review",
    response_model=DocumentDetail,
    summary="Revisar/editar campos extraÃ­dos antes da confirmaÃ§Ã£o",
)
def update_document_review(
    request: Request,
    document_id: UUID,
    body: DocumentReviewUpdate,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    ip_address, user_agent = _request_meta(request)
    document, receipt = _service(request).update_review(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
        payload=body,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _serialize_document(document, receipt)




@router.post(
    "/{document_id}/confirm",
    response_model=DocumentDetail,
    summary="Confirmar comprovante após conferência humana (atualiza planilha mensal automaticamente quando classificado)",
)
def confirm_document(
    request: Request,
    document_id: UUID,
    body: CreateEntryRequest | None = Body(default=None),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    ip_address, user_agent = _request_meta(request)
    document, receipt = _service(request).confirm_receipt(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    entry: FinancialEntry | None = None
    effective_movement = (body.movement_type if body else None) or suggest_movement_type(receipt)
    if effective_movement in ("pix_received", "pix_sent"):
        entry_payload = CreateEntryRequest(
            movement_type=effective_movement,
            category=body.category if body else None,
            locale=body.locale if body else "pt-BR",
        )
        try:
            entry = request.app.state.entry_service.create_entry_from_document(
                db,
                user=ws_ctx.user,
                workspace_id=ws_ctx.workspace_id,
                document_id=document.id,
                payload=entry_payload,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        except AppError as exc:
            if exc.code in ("ALREADY_EXPORTED", "DUPLICATE_END_TO_END", "POSSIBLE_DUPLICATE_TRANSACTION"):
                entry = db.scalar(
                    select(FinancialEntry).where(
                        FinancialEntry.document_id == document.id,
                        FinancialEntry.deleted_at.is_(None),
                    )
                )
            else:
                raise
    return _serialize_document(document, receipt, entry=entry)


@router.get(
    "/{document_id}/file",
    summary="Visualizar/baixar o arquivo original com autenticação",
)
def get_document_file(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> Response:
    document, content = _service(request).get_document_file(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
    )
    safe_name = document.original_filename.replace('"', "")
    return Response(
        content=content,
        media_type=document.mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="{safe_name}"',
        },
    )


@router.post(
    "/{document_id}/process",
    response_model=DocumentDetail,
    summary="Processar OCR e extrair dados PIX",
)
def process_document(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    ip_address, user_agent = _request_meta(request)
    document, receipt = _service(request).process_document(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
        reprocess=False,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _serialize_document(document, receipt)




@router.post(
    "/{document_id}/reprocess",
    response_model=DocumentDetail,
    summary="Reprocessar OCR do documento",
)
def reprocess_document(
    request: Request,
    document_id: UUID,
    overwrite_manual: bool = Query(
        default=False,
        description="Quando true, substitui alterações manuais anteriores pelos dados do novo OCR",
    ),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    ip_address, user_agent = _request_meta(request)
    document, receipt = _service(request).process_document(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
        reprocess=True,
        overwrite_manual=overwrite_manual,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _serialize_document(document, receipt)


@router.delete(
    "/{document_id}",
    summary="Excluir comprovante (exclusão lógica com auditoria e preservação de histórico)",
)
def delete_document_permanently(
    request: Request,
    document_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ws_ctx.user
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise AppError(
            404,
            "DOCUMENT_NOT_FOUND",
            "Comprovante não encontrado ou já excluído.",
        )
    if document.workspace_id != ws_ctx.workspace_id:
        raise ForbiddenError(
            "Você não tem permissão para excluir comprovantes de outro workspace."
        )

    original_filename = document.original_filename
    affected_periods: set[tuple[int, int]] = set()
    removed_entry_ids: list[str] = []
    now = utcnow()

    try:
        linked_entries = list(
            db.scalars(
                select(FinancialEntry).where(
                    FinancialEntry.document_id == document.id,
                    FinancialEntry.workspace_id == ws_ctx.workspace_id,
                    FinancialEntry.deleted_at.is_(None),
                )
            ).all()
        )
        for entry in linked_entries:
            removed_entry_ids.append(str(entry.id))
            affected_periods.add((entry.entry_date.year, entry.entry_date.month))
            entry.deleted_at = now
            entry.deleted_by_user_id = user.id
            entry.updated_at = now

        document.deleted_at = now
        document.deleted_by_user_id = user.id
        document.updated_at = now
        db.flush()

        ip_address, user_agent = _request_meta(request)
        record_audit(
            db,
            action="document.deleted",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_ctx.workspace_id,
            entity_type="document",
            entity_id=str(document_id),
            metadata={
                "original_filename": original_filename,
                "removed_entries": len(removed_entry_ids),
                "soft_delete": True,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    sheet_manager = getattr(request.app.state, "sheet_manager", None)
    if sheet_manager is not None and affected_periods:
        for year, month in affected_periods:
            try:
                sheet_manager.sync_month_spreadsheet(
                    db,
                    user_id=user.id,
                    workspace_id=ws_ctx.workspace_id,
                    year=year,
                    month=month,
                    locale="pt-BR",
                    record_export=False,
                    raise_on_error=False,
                )
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()

    return {
        "deleted": True,
        "document_id": str(document_id),
        "removed_entry_ids": removed_entry_ids,
        "file_removed": False,
        "message": "Comprovante excluído com registro de auditoria.",
    }
