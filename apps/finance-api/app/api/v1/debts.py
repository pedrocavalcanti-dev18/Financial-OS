from __future__ import annotations

from datetime import date as date_cls
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_financial_workspace_context
from app.core.config import Settings
from app.core.request_meta import get_client_ip
from app.models import Debt, DebtInstallment, FinancialEntry
from app.schemas.debts import (
    CreateDebtRequest,
    DebtDetailOut,
    DebtHistoryEventOut,
    DebtSummaryOut,
    InstallmentOut,
    MarkInstallmentPaidRequest,
    MonthlySpreadsheetSummaryOut,
    UpdateDebtRequest,
)
from app.services.debts import (
    FREQUENCY_LABELS,
    DebtService,
    MonthlySpreadsheetManager,
)
from app.services.excel_service import (
    INSTALLMENT_STATUS_LABELS,
    MOVEMENT_TYPE_LABELS,
    STATUS_LABELS,
)
from app.services.workspaces import WorkspaceContext

debts_router = APIRouter(prefix="/debts", tags=["debts"])
spreadsheets_router = APIRouter(prefix="/spreadsheets", tags=["spreadsheets"])


def _debt_service(request: Request) -> DebtService:
    return request.app.state.debt_service


def _sheet_manager(request: Request) -> MonthlySpreadsheetManager:
    return request.app.state.sheet_manager


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    settings: Settings = request.app.state.settings
    return get_client_ip(request, settings), request.headers.get("user-agent")


def _serialize_installment(inst: DebtInstallment, debt_name: str) -> InstallmentOut:
    return InstallmentOut(
        id=inst.id,
        debt_id=inst.debt_id,
        debt_name=debt_name,
        installment_number=inst.installment_number,
        total_installments=inst.total_installments,
        due_date=inst.due_date,
        reference_year=inst.reference_year,
        reference_month=inst.reference_month,
        amount=f"{inst.amount:.2f}",
        status=inst.status,
        status_label=INSTALLMENT_STATUS_LABELS.get(inst.status, inst.status.upper()),
        paid_date=inst.paid_date,
        paid_at=inst.paid_at,
        paid_amount=f"{inst.paid_amount:.2f}" if inst.paid_amount is not None else None,
        paid_by=inst.paid_by,
        was_overdue=inst.was_overdue,
        notes=inst.notes,
        created_at=inst.created_at,
        updated_at=inst.updated_at,
    )


def _serialize_debt(debt: Debt, *, include_installments: bool = False) -> DebtSummaryOut | DebtDetailOut:
    insts = list(debt.installments or [])
    paid_count = sum(1 for i in insts if i.status == "paid")
    pending_count = sum(1 for i in insts if i.status == "pending")
    overdue_count = sum(1 for i in insts if i.status == "overdue")
    cancelled_count = sum(1 for i in insts if i.status == "cancelled")
    unpaid_dates = [i.due_date for i in insts if i.status in ("pending", "overdue")]
    next_due = min(unpaid_dates) if unpaid_dates else None
    last_due = max((i.due_date for i in insts), default=None)

    base_kwargs = dict(
        id=debt.id,
        user_id=debt.user_id,
        name=debt.name,
        description=debt.description,
        first_due_date=debt.first_due_date,
        last_due_date=last_due,
        next_due_date=next_due,
        installment_amount=f"{debt.installment_amount:.2f}",
        total_installments=debt.total_installments,
        total_amount=f"{debt.total_amount:.2f}",
        frequency=debt.frequency,
        frequency_label=FREQUENCY_LABELS.get(debt.frequency, debt.frequency),
        custom_interval_days=debt.custom_interval_days,
        notes=debt.notes,
        status=debt.status,
        paid_count=paid_count,
        pending_count=pending_count,
        overdue_count=overdue_count,
        cancelled_count=cancelled_count,
        cancelled_at=debt.cancelled_at,
        created_at=debt.created_at,
        updated_at=debt.updated_at,
    )
    if include_installments:
        return DebtDetailOut(
            **base_kwargs,
            installments=[_serialize_installment(i, debt.name) for i in insts],
        )
    return DebtSummaryOut(**base_kwargs)


# ---------------------------------------------------------------------------
# Dívidas e Parcelas (/api/v1/debts)
# ---------------------------------------------------------------------------


@debts_router.post(
    "",
    response_model=DebtDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar dívida parcelada e gerar parcelas + planilhas mensais automaticamente",
)
def create_debt(
    request: Request,
    body: CreateDebtRequest,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DebtDetailOut:
    ip, ua = _request_meta(request)
    debt = _debt_service(request).create_debt(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        payload=body,
        ip_address=ip,
        user_agent=ua,
    )
    return _serialize_debt(debt, include_installments=True)  # type: ignore[return-value]


@debts_router.get(
    "",
    response_model=list[DebtSummaryOut],
    summary="Listar dívidas do workspace ativo",
)
def list_debts(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[DebtSummaryOut]:
    debts = _debt_service(request).list_debts(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        status=status_filter,
        timezone_name=timezone,
    )
    return [_serialize_debt(d, include_installments=False) for d in debts]


@debts_router.get(
    "/installments",
    response_model=list[InstallmentOut],
    summary="Consultar parcelas do workspace ativo",
)
def list_installments(
    request: Request,
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    status_filter: str | None = Query(default=None, alias="status"),
    debt_id: UUID | None = Query(default=None),
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[InstallmentOut]:
    rows = _debt_service(request).list_installments(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        year=year,
        month=month,
        status=status_filter,
        debt_id=debt_id,
        timezone_name=timezone,
    )
    return [_serialize_installment(inst, debt_name) for inst, debt_name in rows]


@debts_router.post(
    "/sync-overdue",
    summary="Atualizar status de parcelas atrasadas e sincronizar planilhas mensais",
)
def sync_overdue(
    request: Request,
    timezone: str | None = Query(default="America/Sao_Paulo"),
    locale: str = Query(default="pt-BR"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    updated = _debt_service(request).sync_overdue_for_user(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        timezone_name=timezone,
        locale=locale,
    )
    return {"updated_overdue_count": updated}


@debts_router.post(
    "/installments/{installment_id}/pay",
    response_model=InstallmentOut,
    summary="Marcar parcela como paga e atualizar planilha mensal correspondente",
)
def mark_installment_paid(
    request: Request,
    installment_id: UUID,
    body: MarkInstallmentPaidRequest,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> InstallmentOut:
    ip, ua = _request_meta(request)
    inst, debt_name = _debt_service(request).mark_installment_paid(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        installment_id=installment_id,
        payload=body,
        ip_address=ip,
        user_agent=ua,
    )
    return _serialize_installment(inst, debt_name)


@debts_router.get(
    "/{debt_id}",
    response_model=DebtDetailOut,
    summary="Detalhe de uma dívida do workspace ativo",
)
def get_debt(
    request: Request,
    debt_id: UUID,
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DebtDetailOut:
    _debt_service(request).sync_overdue_for_user(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, timezone_name=timezone
    )
    debt = _debt_service(request).get_debt(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, debt_id=debt_id
    )
    return _serialize_debt(debt, include_installments=True)  # type: ignore[return-value]


@debts_router.patch(
    "/{debt_id}",
    response_model=DebtDetailOut,
    summary="Editar dívida do workspace ativo (preservando parcelas já pagas)",
)
def update_debt(
    request: Request,
    debt_id: UUID,
    body: UpdateDebtRequest,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DebtDetailOut:
    ip, ua = _request_meta(request)
    debt = _debt_service(request).update_debt(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        debt_id=debt_id,
        payload=body,
        ip_address=ip,
        user_agent=ua,
    )
    return _serialize_debt(debt, include_installments=True)  # type: ignore[return-value]


@debts_router.post(
    "/{debt_id}/cancel",
    response_model=DebtDetailOut,
    summary="Cancelar dívida preservando histórico e pagamentos anteriores",
)
def cancel_debt(
    request: Request,
    debt_id: UUID,
    locale: str = Query(default="pt-BR"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DebtDetailOut:
    ip, ua = _request_meta(request)
    debt = _debt_service(request).cancel_debt(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        debt_id=debt_id,
        locale=locale,
        ip_address=ip,
        user_agent=ua,
    )
    return _serialize_debt(debt, include_installments=True)  # type: ignore[return-value]


@debts_router.get(
    "/{debt_id}/history",
    response_model=list[DebtHistoryEventOut],
    summary="Histórico de eventos e pagamentos da dívida",
)
def get_debt_history(
    request: Request,
    debt_id: UUID,
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[DebtHistoryEventOut]:
    rows = _debt_service(request).get_debt_history(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, debt_id=debt_id
    )
    return [
        DebtHistoryEventOut(
            id=row.id,
            debt_id=row.debt_id,
            installment_id=row.installment_id,
            action=row.action,
            actor_user_id=row.actor_user_id,
            actor_name=row.actor.name if row.actor else None,
            actor_email=row.actor.email if row.actor else None,
            before_data=row.before_data,
            after_data=row.after_data,
            created_at=row.created_at,
        )
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Planilhas Financeiras Mensais (/api/v1/spreadsheets)
# ---------------------------------------------------------------------------


@spreadsheets_router.get(
    "",
    response_model=list[MonthlySpreadsheetSummaryOut],
    summary="Listar planilhas mensais disponíveis para o usuário autenticado",
)
def list_monthly_spreadsheets(
    request: Request,
    year: int | None = Query(default=None, ge=1990, le=2100),
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> list[MonthlySpreadsheetSummaryOut]:
    _debt_service(request).sync_overdue_for_user(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, timezone_name=timezone
    )
    items = _sheet_manager(request).list_months(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, year=year
    )
    return [MonthlySpreadsheetSummaryOut(**item) for item in items]


@spreadsheets_router.get(
    "/{year}/{month}/preview",
    summary="Visualizar os dados da planilha mensal diretamente do PostgreSQL antes de exportar",
)
def preview_monthly_spreadsheet(
    request: Request,
    year: int,
    month: int,
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> dict:
    user = ws_ctx.user
    ws_id = ws_ctx.workspace_id
    _sheet_manager(request).excel._validate_period(year, month)
    _debt_service(request).sync_overdue_for_user(
        db, user=user, workspace_id=ws_id, timezone_name=timezone
    )
    entries = list(
        db.scalars(
            select(FinancialEntry)
            .where(
                FinancialEntry.workspace_id == ws_id,
                FinancialEntry.deleted_at.is_(None),
                FinancialEntry.export_status == "exported",
                extract("year", FinancialEntry.entry_date) == year,
                extract("month", FinancialEntry.entry_date) == month,
            )
            .order_by(FinancialEntry.entry_date.asc(), FinancialEntry.created_at.asc())
        ).all()
    )
    inst_rows = db.execute(
        select(DebtInstallment, Debt.name)
        .join(Debt, Debt.id == DebtInstallment.debt_id)
        .where(
            DebtInstallment.workspace_id == ws_id,
            Debt.deleted_at.is_(None),
            DebtInstallment.reference_year == year,
            DebtInstallment.reference_month == month,
        )
        .order_by(DebtInstallment.due_date.asc(), DebtInstallment.installment_number.asc())
    ).all()

    from decimal import Decimal

    total_received = sum(
        (e.amount for e in entries if e.movement_type == "pix_received"),
        Decimal("0.00"),
    )
    total_spent = sum(
        (e.amount for e in entries if e.movement_type == "pix_sent"),
        Decimal("0.00"),
    )
    return {
        "year": year,
        "month": month,
        "total_received": f"{total_received:.2f}",
        "total_spent": f"{total_spent:.2f}",
        "balance": f"{(total_received - total_spent):.2f}",
        "entries": [
            {
                "id": str(e.id),
                "document_id": str(e.document_id),
                "payer_name": e.payer_name,
                "entry_date": e.entry_date.isoformat(),
                "entry_time": (
                    e.entry_time.strftime("%H:%M")
                    if hasattr(e.entry_time, "strftime")
                    else str(e.entry_time)[:5]
                )
                if e.entry_time
                else None,
                "amount": f"{e.amount:.2f}",
                "receiver_name": e.receiver_name,
                "paid": STATUS_LABELS.get(e.export_status, "Não"),
                "transaction_id": e.transaction_id,
                "reference": e.source_filename,
                "movement_type": e.movement_type,
                "movement_type_label": MOVEMENT_TYPE_LABELS.get(
                    e.movement_type, e.movement_type
                ),
            }
            for e in entries
        ],
        "installments": [
            {
                "id": str(inst.id),
                "debt_id": str(inst.debt_id),
                "debt_name": debt_name,
                "installment_number": inst.installment_number,
                "total_installments": inst.total_installments,
                "due_date": inst.due_date.isoformat(),
                "amount": f"{inst.amount:.2f}",
                "status": inst.status,
                "status_label": INSTALLMENT_STATUS_LABELS.get(
                    inst.status, inst.status.upper()
                ),
                "paid_date": inst.paid_date.isoformat() if inst.paid_date else None,
                "notes": inst.notes,
            }
            for inst, debt_name in inst_rows
        ],
    }


@spreadsheets_router.get(
    "/{year}/{month}/download",
    summary="Baixar a planilha Excel mensal (.xlsx) do usuário autenticado",
)
def download_monthly_spreadsheet(
    request: Request,
    year: int,
    month: int,
    locale: str = Query(default="pt-BR"),
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> Response:
    _debt_service(request).sync_overdue_for_user(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        timezone_name=timezone,
        locale=locale,
    )
    data = _sheet_manager(request).get_monthly_download_bytes(
        db,
        user=ws_ctx.user,
        workspace_id=ws_ctx.workspace_id,
        year=year,
        month=month,
        locale=locale,
    )
    filename = f"finance-pix-{year:04d}-{month:02d}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@spreadsheets_router.post(
    "/{year}/{month}/rebuild",
    response_model=MonthlySpreadsheetSummaryOut,
    summary="Reconstruir planilha Excel mensal a partir do PostgreSQL sem duplicações",
)
def rebuild_monthly_spreadsheet(
    request: Request,
    year: int,
    month: int,
    locale: str = Query(default="pt-BR"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> MonthlySpreadsheetSummaryOut:
    _sheet_manager(request).sync_month_spreadsheet(
        db,
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace_id,
        year=year,
        month=month,
        locale=locale,
        record_export=True,
        raise_on_error=True,
    )
    db.commit()
    items = _sheet_manager(request).list_months(
        db, user=ws_ctx.user, workspace_id=ws_ctx.workspace_id, year=year
    )
    match = next((i for i in items if i["year"] == year and i["month"] == month), None)
    assert match is not None
    return MonthlySpreadsheetSummaryOut(**match)
