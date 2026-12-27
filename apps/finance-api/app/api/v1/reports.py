"""Endpoints de Relatórios financeiros e exportação CSV / XLSX (Ordem 012).

Todos os cálculos são feitos diretamente sobre os registros persistidos no
PostgreSQL para o usuário autenticado (isolamento estrito por user_id).
"""
from __future__ import annotations

import csv
from datetime import date as date_cls, datetime
from decimal import Decimal
import io
import math
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, get_financial_workspace_context
from app.core.errors import AppError
from app.models import Document, FinancialEntry, PixReceipt
from app.services.debts import MONTH_NAMES_PT
from app.services.excel_service import MOVEMENT_TYPE_LABELS, sanitize_excel_text
from app.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/reports", tags=["reports"])


class ReportPieOut(BaseModel):
    positive_count: int
    negative_count: int
    total_count: int
    positive_pct: float
    negative_pct: float


class ReportDocumentsSummaryOut(BaseModel):
    total_documents: int
    processed_count: int
    pending_review_count: int
    confirmed_count: int
    failed_count: int
    possible_duplicates_count: int


class ReportDuplicateItemOut(BaseModel):
    document_id: str
    original_filename: str
    identified_at: datetime
    amount: str | None = None
    status: str
    review_status: str
    transaction_id: str | None = None
    related_documents: list[dict[str, str]]


class ReportHistoryItemOut(BaseModel):
    id: str
    document_id: str
    entry_date: str
    entry_time: str | None = None
    payer_name: str
    receiver_name: str
    movement_type: str
    movement_type_label: str
    amount: str
    transaction_id: str
    financial_institution: str


class ReportSummaryOut(BaseModel):
    period_label: str
    total_received: str
    total_sent: str
    balance: str
    total_transactions: int
    received_count: int
    sent_count: int
    pie: ReportPieOut
    documents: ReportDocumentsSummaryOut
    possible_duplicates: list[ReportDuplicateItemOut]
    history: list[ReportHistoryItemOut]
    total_history: int
    page: int
    page_size: int
    total_pages: int
    available_years: list[int]


def _parse_iso_date(raw: str | None, label: str) -> date_cls | None:
    if not raw or not raw.strip():
        return None
    try:
        return date_cls.fromisoformat(raw.strip())
    except ValueError as exc:
        raise AppError(
            400,
            "INVALID_DATE_FILTER",
            f"Data {label} inválida. Use o formato AAAA-MM-DD.",
        ) from exc


def _fmt_time_24h(raw: Any) -> str | None:
    if not raw:
        return None
    if hasattr(raw, "strftime"):
        return raw.strftime("%H:%M")
    return str(raw)[:5]


def _fmt_brl(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    abs_val = abs(value)
    whole, frac = f"{abs_val:.2f}".split(".")
    whole_dots = f"{int(whole):,}".replace(",", ".")
    return f"{sign}R$ {whole_dots},{frac}"


def _build_period_label(
    from_d: date_cls | None,
    to_d: date_cls | None,
    year: int | None,
    month: int | None,
) -> str:
    if from_d and to_d:
        return f"{from_d.strftime('%d/%m/%Y')} a {to_d.strftime('%d/%m/%Y')}"
    if from_d:
        return f"A partir de {from_d.strftime('%d/%m/%Y')}"
    if to_d:
        return f"Até {to_d.strftime('%d/%m/%Y')}"
    if year and month:
        return f"{MONTH_NAMES_PT.get(month, str(month))}/{year}"
    if year:
        return f"Ano {year}"
    if month:
        return MONTH_NAMES_PT.get(month, str(month))
    return "Todos os períodos"


def _query_report_data(
    db: Session,
    *,
    workspace_id: Any,
    date_from: str | None,
    date_to: str | None,
    year: int | None,
    month: int | None,
    movement_type: str | None,
) -> dict[str, Any]:
    from_d = _parse_iso_date(date_from, "inicial")
    to_d = _parse_iso_date(date_to, "final")
    if from_d and to_d and from_d > to_d:
        raise AppError(
            400,
            "INVALID_DATE_FILTER",
            "Data inicial deve ser anterior ou igual à data final.",
        )
    if movement_type and movement_type not in ("pix_received", "pix_sent"):
        raise AppError(
            400,
            "INVALID_MOVEMENT_TYPE",
            "Tipo de movimentação inválido.",
        )

    all_entries = list(
        db.scalars(
            select(FinancialEntry)
            .where(
                FinancialEntry.workspace_id == workspace_id,
                FinancialEntry.deleted_at.is_(None),
                FinancialEntry.export_status == "exported",
            )
            .order_by(FinancialEntry.entry_date.desc(), FinancialEntry.created_at.desc())
        ).all()
    )
    available_years = sorted(
        {e.entry_date.year for e in all_entries} | {datetime.now().year},
        reverse=True,
    )

    filtered_entries: list[FinancialEntry] = []
    for e in all_entries:
        if from_d and e.entry_date < from_d:
            continue
        if to_d and e.entry_date > to_d:
            continue
        if year is not None and e.entry_date.year != year:
            continue
        if month is not None and e.entry_date.month != month:
            continue
        if movement_type and e.movement_type != movement_type:
            continue
        filtered_entries.append(e)

    received = [e for e in filtered_entries if e.movement_type == "pix_received"]
    sent = [e for e in filtered_entries if e.movement_type == "pix_sent"]
    total_received = sum((e.amount for e in received), Decimal("0.00"))
    total_sent = sum((e.amount for e in sent), Decimal("0.00"))
    balance = total_received - total_sent
    total_tx = len(filtered_entries)
    rec_count = len(received)
    sent_count = len(sent)

    if total_tx > 0:
        pos_pct = round((rec_count / total_tx) * 100.0, 1)
        neg_pct = round(100.0 - pos_pct, 1)
    else:
        pos_pct = 0.0
        neg_pct = 0.0

    # Comprovantes do usuário no período
    all_docs = list(
        db.scalars(
            select(Document)
            .options(selectinload(Document.receipt))
            .where(
                Document.workspace_id == workspace_id,
                Document.deleted_at.is_(None),
            )
            .order_by(Document.created_at.desc())
        ).all()
    )
    filtered_docs: list[Document] = []
    for d in all_docs:
        ref_date = (
            d.receipt.occurred_at.date()
            if d.receipt is not None and d.receipt.occurred_at is not None
            else d.created_at.date()
        )
        if from_d and ref_date < from_d:
            continue
        if to_d and ref_date > to_d:
            continue
        if year is not None and ref_date.year != year:
            continue
        if month is not None and ref_date.month != month:
            continue
        filtered_docs.append(d)

    docs_by_receipt_id = {
        d.receipt.id: d for d in all_docs if d.receipt is not None
    }
    possible_dups: list[ReportDuplicateItemOut] = []
    for d in filtered_docs:
        rec = d.receipt
        if rec is None or rec.review_status != "possible_duplicate":
            continue
        related: list[dict[str, str]] = []
        if rec.duplicate_of_receipt_id and rec.duplicate_of_receipt_id in docs_by_receipt_id:
            orig = docs_by_receipt_id[rec.duplicate_of_receipt_id]
            related.append(
                {
                    "document_id": str(orig.id),
                    "original_filename": orig.original_filename,
                }
            )
        else:
            for other in all_docs:
                if other.id == d.id or other.receipt is None:
                    continue
                if (
                    (rec.end_to_end_id and other.receipt.end_to_end_id == rec.end_to_end_id)
                    or (rec.transaction_id and other.receipt.transaction_id == rec.transaction_id)
                    or (d.sha256 and other.sha256 == d.sha256)
                ):
                    related.append(
                        {
                            "document_id": str(other.id),
                            "original_filename": other.original_filename,
                        }
                    )
        possible_dups.append(
            ReportDuplicateItemOut(
                document_id=str(d.id),
                original_filename=d.original_filename,
                identified_at=rec.processed_at or d.created_at,
                amount=f"{rec.amount:.2f}" if rec.amount is not None else None,
                status=d.status,
                review_status=rec.review_status,
                transaction_id=rec.transaction_id,
                related_documents=related[:5],
            )
        )

    docs_summary = ReportDocumentsSummaryOut(
        total_documents=len(filtered_docs),
        processed_count=sum(
            1
            for d in filtered_docs
            if d.status in ("extracted", "needs_review", "confirmed")
        ),
        pending_review_count=sum(
            1
            for d in filtered_docs
            if d.status in ("uploaded", "processing", "extracted", "needs_review")
        ),
        confirmed_count=sum(1 for d in filtered_docs if d.status == "confirmed"),
        failed_count=sum(1 for d in filtered_docs if d.status == "failed"),
        possible_duplicates_count=len(possible_dups),
    )

    return {
        "period_label": _build_period_label(from_d, to_d, year, month),
        "entries": filtered_entries,
        "total_received": total_received,
        "total_sent": total_sent,
        "balance": balance,
        "total_transactions": total_tx,
        "received_count": rec_count,
        "sent_count": sent_count,
        "pie": ReportPieOut(
            positive_count=rec_count,
            negative_count=sent_count,
            total_count=total_tx,
            positive_pct=pos_pct,
            negative_pct=neg_pct,
        ),
        "documents": docs_summary,
        "possible_duplicates": possible_dups,
        "available_years": available_years,
    }


@router.get(
    "/summary",
    response_model=ReportSummaryOut,
    summary="Resumo completo de relatórios financeiros (PostgreSQL)",
)
def get_reports_summary(
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    movement_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> ReportSummaryOut:
    data = _query_report_data(
        db,
        workspace_id=ws_ctx.workspace_id,
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        movement_type=movement_type,
    )
    entries: list[FinancialEntry] = data["entries"]
    total_history = len(entries)
    total_pages = max(1, math.ceil(total_history / page_size))
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    page_items = entries[start : start + page_size]

    return ReportSummaryOut(
        period_label=data["period_label"],
        total_received=f"{data['total_received']:.2f}",
        total_sent=f"{data['total_sent']:.2f}",
        balance=f"{data['balance']:.2f}",
        total_transactions=data["total_transactions"],
        received_count=data["received_count"],
        sent_count=data["sent_count"],
        pie=data["pie"],
        documents=data["documents"],
        possible_duplicates=data["possible_duplicates"],
        history=[
            ReportHistoryItemOut(
                id=str(e.id),
                document_id=str(e.document_id),
                entry_date=e.entry_date.isoformat(),
                entry_time=_fmt_time_24h(e.entry_time),
                payer_name=e.payer_name,
                receiver_name=e.receiver_name,
                movement_type=e.movement_type,
                movement_type_label=MOVEMENT_TYPE_LABELS.get(
                    e.movement_type, e.movement_type
                ),
                amount=f"{e.amount:.2f}",
                transaction_id=e.transaction_id,
                financial_institution=e.financial_institution,
            )
            for e in page_items
        ],
        total_history=total_history,
        page=safe_page,
        page_size=page_size,
        total_pages=total_pages,
        available_years=data["available_years"],
    )


@router.get(
    "/export/csv",
    summary="Exportar relatório financeiro filtrado em formato CSV",
)
def export_report_csv(
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    movement_type: str | None = Query(default=None),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> Response:
    data = _query_report_data(
        db,
        workspace_id=ws_ctx.workspace_id,
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        movement_type=movement_type,
    )
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "Data",
            "Horário",
            "Pagador / Origem",
            "Recebedor / Destinatário",
            "Tipo de movimentação",
            "Valor",
            "Identificador da transação",
        ]
    )
    for e in data["entries"]:
        writer.writerow(
            [
                e.entry_date.strftime("%d/%m/%Y"),
                _fmt_time_24h(e.entry_time) or "",
                sanitize_excel_text(e.payer_name) or "",
                sanitize_excel_text(e.receiver_name) or "",
                MOVEMENT_TYPE_LABELS.get(e.movement_type, e.movement_type),
                _fmt_brl(e.amount),
                sanitize_excel_text(e.transaction_id) or "",
            ]
        )

    csv_bytes = buf.getvalue().encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="relatorio-finance-os.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/export/xlsx",
    summary="Exportar relatório financeiro filtrado em formato XLSX",
)
def export_report_xlsx(
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    year: int | None = Query(default=None, ge=1990, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    movement_type: str | None = Query(default=None),
    ws_ctx: WorkspaceContext = Depends(get_financial_workspace_context),
    db: Session = Depends(get_db),
) -> Response:
    data = _query_report_data(
        db,
        workspace_id=ws_ctx.workspace_id,
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        movement_type=movement_type,
    )
    wb = Workbook()

    header_fill = PatternFill(start_color="1B2A38", end_color="1B2A38", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="1B2A38")
    bold_font = Font(name="Calibri", size=11, bold=True, color="1B2A38")
    thin = Side(style="thin", color="E1E7EC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Aba 1: RESUMO
    ws_sum = wb.active
    assert ws_sum is not None
    ws_sum.title = "RESUMO"
    ws_sum["A1"] = "Relatório Financeiro — Finance OS"
    ws_sum["A1"].font = title_font
    ws_sum["A2"] = f"Período: {data['period_label']}"
    ws_sum["A2"].font = bold_font

    docs: ReportDocumentsSummaryOut = data["documents"]
    pie: ReportPieOut = data["pie"]
    rows_summary = [
        ("Indicador", "Valor"),
        ("Total recebido", data["total_received"]),
        ("Total enviado", data["total_sent"]),
        ("Saldo do período", data["balance"]),
        ("Quantidade total de transações", data["total_transactions"]),
        ("Quantidade de recebimentos", data["received_count"]),
        ("Quantidade de pagamentos", data["sent_count"]),
        ("Percentual positivo (%)", f"{pie.positive_pct:.1f}%"),
        ("Percentual negativo (%)", f"{pie.negative_pct:.1f}%"),
        ("Total de comprovantes cadastrados", docs.total_documents),
        ("Comprovantes processados", docs.processed_count),
        ("Comprovantes aguardando conferência", docs.pending_review_count),
        ("Comprovantes confirmados", docs.confirmed_count),
        ("Comprovantes com falha", docs.failed_count),
        ("Possíveis duplicidades", docs.possible_duplicates_count),
    ]
    for idx, (label, val) in enumerate(rows_summary, start=4):
        c1 = ws_sum.cell(row=idx, column=1, value=label)
        c2 = ws_sum.cell(row=idx, column=2, value=val)
        c1.border = border
        c2.border = border
        if idx == 4:
            c1.fill = header_fill
            c2.fill = header_fill
            c1.font = header_font
            c2.font = header_font
        elif isinstance(val, Decimal):
            c2.number_format = 'R$ #,##0.00'
    ws_sum.column_dimensions["A"].width = 40
    ws_sum.column_dimensions["B"].width = 24

    # Aba 2: HISTÓRICO DE MOVIMENTAÇÕES
    ws_hist = wb.create_sheet("HISTÓRICO")
    hist_headers = (
        "Data",
        "Horário",
        "Pagador / Origem",
        "Recebedor / Destinatário",
        "Tipo de movimentação",
        "Valor",
        "Identificador da transação",
    )
    for col_idx, text in enumerate(hist_headers, start=1):
        cell = ws_hist.cell(row=1, column=col_idx, value=text)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = border

    for r_idx, e in enumerate(data["entries"], start=2):
        vals = [
            e.entry_date,
            _fmt_time_24h(e.entry_time),
            sanitize_excel_text(e.payer_name),
            sanitize_excel_text(e.receiver_name),
            MOVEMENT_TYPE_LABELS.get(e.movement_type, e.movement_type),
            e.amount,
            sanitize_excel_text(e.transaction_id),
        ]
        for c_idx, v in enumerate(vals, start=1):
            cell = ws_hist.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border
            if c_idx == 1:
                cell.number_format = "dd/mm/yyyy"
            elif c_idx == 6:
                cell.number_format = 'R$ #,##0.00'

    ws_hist.freeze_panes = "A2"
    ws_hist.auto_filter.ref = f"A1:G{max(1, len(data['entries']) + 1)}"
    widths = [14, 10, 28, 28, 20, 16, 36]
    for i, w in enumerate(widths, start=1):
        ws_hist.column_dimensions[get_column_letter(i)].width = w

    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="relatorio-finance-os.xlsx"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
