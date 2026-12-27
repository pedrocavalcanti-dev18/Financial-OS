from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import extract, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, get_financial_workspace_context
from app.models import Debt, DebtInstallment, Document, FinancialEntry, PixReceipt
from app.services.debts import MONTH_NAMES_PT
from app.services.excel_service import INSTALLMENT_STATUS_LABELS, MOVEMENT_TYPE_LABELS
from app.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DashboardRecentEntryOut(BaseModel):
    id: str
    document_id: str
    entry_date: str
    entry_time: str | None = None
    movement_type: str
    movement_type_label: str
    amount: str
    payer_name: str
    receiver_name: str
    financial_institution: str
    transaction_id: str
    source_filename: str
    export_status: str


class DashboardPendingDocOut(BaseModel):
    id: str
    original_filename: str
    status: str
    review_status: str | None = None
    extracted_amount: str | None = None
    created_at: datetime


class DashboardSummaryOut(BaseModel):
    year: int | None = None
    month: int | None = None
    period_label: str
    total_received: str
    total_spent: str
    balance: str
    total_entries: int
    received_count: int
    sent_count: int
    pending_review_count: int
    possible_duplicates_count: int
    installments_pending_count: int
    installments_overdue_count: int
    available_years: list[int]
    recent_entries: list[DashboardRecentEntryOut]
    pending_documents: list[DashboardPendingDocOut]


@router.get(
    "/summary",
    response_model=DashboardSummaryOut,
    summary="Métricas financeiras reais e resumo mensal da conta autenticada (PostgreSQL)",
)
def get_dashboard_summary(
    request: Request,
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    timezone: str | None = Query(default="America/Sao_Paulo"),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> DashboardSummaryOut:
    user = ws_ctx.user
    ws_id = ws_ctx.workspace_id
    request.app.state.debt_service.sync_overdue_for_user(
        db, user=user, workspace_id=ws_id, timezone_name=timezone
    )

    entries_q = select(FinancialEntry).where(
        FinancialEntry.workspace_id == ws_id,
        FinancialEntry.deleted_at.is_(None),
        FinancialEntry.export_status == "exported",
    )
    all_user_entries = list(db.scalars(entries_q).all())
    available_years_set = {e.entry_date.year for e in all_user_entries}

    filtered_entries = all_user_entries
    if year is not None:
        filtered_entries = [e for e in filtered_entries if e.entry_date.year == year]
    if month is not None:
        filtered_entries = [e for e in filtered_entries if e.entry_date.month == month]

    received = [e for e in filtered_entries if e.movement_type == "pix_received"]
    spent = [e for e in filtered_entries if e.movement_type == "pix_sent"]
    total_received = sum((e.amount for e in received), Decimal("0.00"))
    total_spent = sum((e.amount for e in spent), Decimal("0.00"))
    balance = total_received - total_spent

    user_docs = list(
        db.scalars(
            select(Document)
            .options(selectinload(Document.receipt))
            .where(
                Document.workspace_id == ws_id,
                Document.deleted_at.is_(None),
            )
            .order_by(Document.created_at.desc())
        ).all()
    )
    pending_docs = [
        d
        for d in user_docs
        if d.status in ("uploaded", "processing", "extracted", "needs_review")
    ]
    possible_dup_count = sum(
        1
        for d in user_docs
        if d.receipt is not None and d.receipt.review_status == "possible_duplicate"
    )

    inst_q = select(DebtInstallment).where(DebtInstallment.workspace_id == ws_id)
    all_insts = list(db.scalars(inst_q).all())
    for i in all_insts:
        available_years_set.add(i.reference_year)
    filtered_insts = all_insts
    if year is not None:
        filtered_insts = [i for i in filtered_insts if i.reference_year == year]
    if month is not None:
        filtered_insts = [i for i in filtered_insts if i.reference_month == month]

    inst_pending = sum(1 for i in filtered_insts if i.status == "pending")
    inst_overdue = sum(1 for i in filtered_insts if i.status == "overdue")

    if year is not None and month is not None:
        period_label = f"{MONTH_NAMES_PT.get(month, str(month))}/{year}"
    elif year is not None:
        period_label = f"Ano {year}"
    else:
        period_label = "Todos os períodos"

    sorted_recent = sorted(
        filtered_entries,
        key=lambda e: (e.entry_date, e.created_at),
        reverse=True,
    )[:8]

    return DashboardSummaryOut(
        year=year,
        month=month,
        period_label=period_label,
        total_received=f"{total_received:.2f}",
        total_spent=f"{total_spent:.2f}",
        balance=f"{balance:.2f}",
        total_entries=len(filtered_entries),
        received_count=len(received),
        sent_count=len(spent),
        pending_review_count=len(pending_docs),
        possible_duplicates_count=possible_dup_count,
        installments_pending_count=inst_pending,
        installments_overdue_count=inst_overdue,
        available_years=sorted(available_years_set, reverse=True),
        recent_entries=[
            DashboardRecentEntryOut(
                id=str(e.id),
                document_id=str(e.document_id),
                entry_date=e.entry_date.isoformat(),
                entry_time=e.entry_time,
                movement_type=e.movement_type,
                movement_type_label=MOVEMENT_TYPE_LABELS.get(
                    e.movement_type, e.movement_type
                ),
                amount=f"{e.amount:.2f}",
                payer_name=e.payer_name,
                receiver_name=e.receiver_name,
                financial_institution=e.financial_institution,
                transaction_id=e.transaction_id,
                source_filename=e.source_filename,
                export_status=e.export_status,
            )
            for e in sorted_recent
        ],
        pending_documents=[
            DashboardPendingDocOut(
                id=str(d.id),
                original_filename=d.original_filename,
                status=d.status,
                review_status=d.receipt.review_status if d.receipt else None,
                extracted_amount=(
                    f"{d.receipt.amount:.2f}"
                    if d.receipt and d.receipt.amount is not None
                    else None
                ),
                created_at=d.created_at,
            )
            for d in pending_docs[:6]
        ],
    )
