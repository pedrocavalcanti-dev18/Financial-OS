from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_financial_workspace_context
from app.core.config import Settings
from app.core.request_meta import get_client_ip
from app.models import FinancialEntry
from app.schemas.entries import (
    CreateEntryRequest,
    ExportHistoryItemOut,
    FinancialEntryListOut,
    FinancialEntryOut,
    FinancialSummaryOut,
)
from app.services.entries import FinancialEntryService
from app.services.excel_service import MOVEMENT_TYPE_LABELS
from app.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/entries", tags=["entries"])


class UpdateEntryRequest(BaseModel):
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    movement_type: str | None = Field(default=None)


def _service(request: Request) -> FinancialEntryService:
    return request.app.state.entry_service


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    return get_client_ip(request, settings), request.headers.get("user-agent")


def _serialize_entry(entry: FinancialEntry) -> FinancialEntryOut:
    return FinancialEntryOut(
        id=entry.id,
        document_id=entry.document_id,
        receipt_id=entry.receipt_id,
        user_id=entry.user_id,
        export_id=entry.export_id,
        movement_type=entry.movement_type,
        movement_type_label=MOVEMENT_TYPE_LABELS.get(
            entry.movement_type, entry.movement_type
        ),
        category=entry.category,
        entry_date=entry.entry_date,
        entry_time=entry.entry_time,
        timezone=entry.timezone,
        occurred_at=entry.occurred_at,
        amount=f"{entry.amount:.2f}",
        payer_name=entry.payer_name,
        receiver_name=entry.receiver_name,
        financial_institution=entry.financial_institution,
        transaction_id=entry.transaction_id,
        end_to_end_id=entry.end_to_end_id,
        description=entry.description,
        source_filename=entry.source_filename,
        source_sha256=entry.source_sha256,
        export_status=entry.export_status,
        exported_at=entry.exported_at,
        export_error=entry.export_error,
        locale=entry.locale,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.post(
    "/from-document/{document_id}",
    response_model=FinancialEntryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Gerar lançamento financeiro e atualizar planilha Excel a partir de comprovante CONFIRMED",
)
def create_entry_from_document(
    request: Request,
    document_id: UUID,
    body: CreateEntryRequest,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> FinancialEntryOut:
    ip_address, user_agent = _request_meta(request)
    entry = _service(request).create_entry_from_document(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        document_id=document_id,
        payload=body,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _serialize_entry(entry)


@router.get(
    "",
    response_model=FinancialEntryListOut,
    summary="Listar lançamentos financeiros e KPIs do workspace ativo",
)
def list_entries(
    request: Request,
    date_from: str | None = Query(default=None, description="AAAA-MM-DD"),
    date_to: str | None = Query(default=None, description="AAAA-MM-DD"),
    movement_type: str | None = Query(default=None),
    institution: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> FinancialEntryListOut:
    entries, summary = _service(request).list_entries(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        date_from=date_from,
        date_to=date_to,
        movement_type=movement_type,
        institution=institution,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return FinancialEntryListOut(
        summary=FinancialSummaryOut(**summary),
        entries=[_serialize_entry(entry) for entry in entries],
    )


@router.get(
    "/exports/history",
    response_model=list[ExportHistoryItemOut],
    summary="Histórico de exportações Excel do workspace ativo",
)
def list_export_history(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[ExportHistoryItemOut]:
    rows = _service(request).list_export_history(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, limit=limit
    )
    return [
        ExportHistoryItemOut(
            id=row.id,
            format=row.format,
            status=row.status,
            filters=row.filters,
            error_message=row.error_message,
            created_at=row.created_at,
            completed_at=row.completed_at,
        )
        for row in rows
    ]


@router.get(
    "/export/download",
    summary="Baixar a planilha Excel mensal (.xlsx) atualizada do workspace ativo",
)
def download_user_excel(
    request: Request,
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    locale: str = Query(default="pt-BR"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> Response:
    data, y, m = _service(request).get_user_excel_download_bytes(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        year=year,
        month=month,
        locale=locale,
    )
    filename = f"finance-pix-{y:04d}-{m:02d}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.get(
    "/{entry_id}",
    response_model=FinancialEntryOut,
    summary="Detalhe de um lançamento financeiro do workspace ativo",
)
def get_entry(
    request: Request,
    entry_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> FinancialEntryOut:
    entry = _service(request).get_entry(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, entry_id=entry_id
    )
    return _serialize_entry(entry)


@router.patch(
    "/{entry_id}",
    response_model=FinancialEntryOut,
    summary="Editar categoria, descrição ou tipo de um lançamento financeiro",
)
def update_entry(
    request: Request,
    entry_id: UUID,
    body: UpdateEntryRequest,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> FinancialEntryOut:
    ip_address, user_agent = _request_meta(request)
    entry = _service(request).update_entry(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        entry_id=entry_id,
        category=body.category,
        description=body.description,
        movement_type=body.movement_type,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _serialize_entry(entry)


@router.delete(
    "/{entry_id}",
    summary="Excluir lançamento financeiro (exclusão lógica com auditoria)",
)
def delete_entry(
    request: Request,
    entry_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> dict:
    ip_address, user_agent = _request_meta(request)
    return _service(request).soft_delete_entry(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        entry_id=entry_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
