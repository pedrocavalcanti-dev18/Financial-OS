"""Serviço de planilhas Excel mensais (.xlsx) por usuário com openpyxl.

Cada usuário possui planilhas mensais independentes em diretório privado:
  <storage_dir>/exports/<user_id>/<YYYY>/<YYYY>-<MM>.xlsx

Cada planilha mensal contém duas abas:
  1. LANÇAMENTOS (7 colunas na ordem exata da Ordem 008):
     1. Pagador / Origem
     2. Data da transação (DD/MM/AAAA)
     3. Valor (R$ #,##0.00)
     4. Recebedor / Destinatário
     5. Pago
     6. Identificador da transação
     7. Referência
  2. PAGAMENTOS PARCELADOS (9 colunas — Ordem 007 preservada)

PostgreSQL é a fonte principal da verdade. Toda gravação é atômica
(arquivo temporário + os.replace) e pode ser reconstruída a partir do banco
sem gerar linhas duplicadas. Sem CSV e sem LLM.
"""
from __future__ import annotations

from datetime import date as date_cls, datetime, time as time_cls, timezone
from decimal import Decimal
import io
import os
from pathlib import Path
import re
from typing import Sequence
from uuid import UUID, uuid4

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.errors import AppError
from app.models import DebtInstallment, FinancialEntry

SHEET_PIX = "LANÇAMENTOS"
SHEET_INSTALLMENTS = "PAGAMENTOS PARCELADOS"
SHEET_NAME = SHEET_PIX

PIX_HEADERS: tuple[str, ...] = (
    "Pagador / Origem",
    "Data e horário",
    "Valor",
    "Recebedor / Destinatário",
    "Pago",
    "Identificador da transação",
    "Referência",
)
HEADERS = PIX_HEADERS

INSTALLMENT_HEADERS: tuple[str, ...] = (
    "ID da dívida",
    "Nome da dívida",
    "Número da parcela",
    "Quantidade total de parcelas",
    "Data de vencimento",
    "Valor da parcela",
    "Status do pagamento",
    "Data do pagamento",
    "Observações",
)

MOVEMENT_TYPE_LABELS: dict[str, str] = {
    "pix_received": "Entrada (Recebido)",
    "pix_sent": "Saída (Gasto)",
}

STATUS_LABELS: dict[str, str] = {
    "exported": "Sim",
    "pending": "Não",
    "failed": "Não",
}

INSTALLMENT_STATUS_LABELS: dict[str, str] = {
    "pending": "PENDENTE",
    "paid": "PAGO",
    "overdue": "ATRASADO",
    "cancelled": "CANCELADO",
}

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def sanitize_excel_text(value: str | None) -> str | None:
    """Previne injeção de fórmulas Excel."""
    if value is None:
        return None
    cleaned = value.replace("\x00", "").strip()
    if not cleaned:
        return None
    if cleaned[0] in _FORMULA_PREFIXES:
        return f"'{cleaned}"
    return cleaned


def excel_date_number_format(_locale: str | None = None) -> str:
    # Padrão brasileiro DD/MM/AAAA em todo o sistema (Ordem 008)
    return "dd/mm/yyyy"


def parse_entry_time(raw_time: str | None) -> time_cls | None:
    if not raw_time:
        return None
    parts = raw_time.strip().split(":")
    try:
        if len(parts) == 2:
            return time_cls(int(parts[0]), int(parts[1]), 0)
        if len(parts) == 3:
            return time_cls(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
    return None


class ExcelWorkbookService:
    """Gerencia planilhas mensais .xlsx privadas separadas por usuário e mês."""

    def __init__(self, base_storage_dir: str | Path) -> None:
        self.base = Path(base_storage_dir).expanduser().resolve()
        self.exports_dir = self.base / "exports"
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def _validate_period(self, year: int, month: int) -> None:
        if year < 1990 or year > 2100 or month < 1 or month > 12:
            raise AppError(400, "INVALID_PERIOD", "Ano ou mês inválido")

    def monthly_storage_key(self, scope_id: UUID, year: int, month: int) -> str:
        uid = str(scope_id)
        if not _UUID_RE.fullmatch(uid):
            raise AppError(400, "INVALID_USER_ID", "Identificador inválido")
        self._validate_period(year, month)
        return f"exports/{uid}/{year:04d}/{year:04d}-{month:02d}.xlsx"

    def monthly_workspace_storage_key(
        self, workspace_id: UUID, year: int, month: int
    ) -> str:
        wid = str(workspace_id)
        if not _UUID_RE.fullmatch(wid):
            raise AppError(400, "INVALID_WORKSPACE_ID", "Identificador de workspace inválido")
        self._validate_period(year, month)
        return f"exports/ws_{wid}/{year:04d}/{year:04d}-{month:02d}.xlsx"

    def resolve_monthly_path(
        self, user_id: UUID, year: int, month: int, *, must_exist: bool = False
    ) -> Path:
        uid = str(user_id)
        if not _UUID_RE.fullmatch(uid):
            raise AppError(400, "INVALID_USER_ID", "Identificador de usuário inválido")
        self._validate_period(year, month)
        user_dir = (self.exports_dir / uid).resolve()
        if user_dir.parent != self.exports_dir.resolve():
            raise AppError(400, "INVALID_STORAGE_PATH", "Caminho de planilha inválido")
        year_dir = (user_dir / f"{year:04d}").resolve()
        if year_dir.parent != user_dir:
            raise AppError(400, "INVALID_STORAGE_PATH", "Caminho de planilha inválido")
        target = (year_dir / f"{year:04d}-{month:02d}.xlsx").resolve()
        if target.parent != year_dir:
            raise AppError(400, "INVALID_STORAGE_PATH", "Caminho de planilha inválido")
        if must_exist and not target.is_file():
            raise AppError(
                404,
                "EXCEL_NOT_FOUND",
                "Planilha Excel mensal não encontrada para sua conta neste período.",
            )
        return target

    def build_monthly_workbook(
        self,
        pix_entries: Sequence[FinancialEntry],
        installments: Sequence[tuple[DebtInstallment, str]],
        *,
        locale: str = "pt-BR",
    ) -> Workbook:
        wb = Workbook()

        header_fill = PatternFill(
            start_color="1B2A38", end_color="1B2A38", fill_type="solid"
        )
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
        zebra_fill = PatternFill(
            start_color="F3F4F6", end_color="F3F4F6", fill_type="solid"
        )
        thin_side = Side(border_style="thin", color="D1D5DB")
        cell_border = Border(
            left=thin_side, right=thin_side, top=thin_side, bottom=thin_side
        )
        body_font = Font(name="Calibri", size=10, color="111827")

        status_styles = {
            "paid": (
                PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid"),
                Font(name="Calibri", size=10, bold=True, color="065F46"),
            ),
            "pending": (
                PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
                Font(name="Calibri", size=10, bold=True, color="92400E"),
            ),
            "overdue": (
                PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
                Font(name="Calibri", size=10, bold=True, color="991B1B"),
            ),
            "cancelled": (
                PatternFill(start_color="E5E7EB", end_color="E5E7EB", fill_type="solid"),
                Font(name="Calibri", size=10, bold=True, color="4B5563"),
            ),
        }

        date_fmt = excel_date_number_format(locale)
        money_fmt = "R$ #,##0.00"

        # ------------------------------------------------------------------
        # ABA 1: LANÇAMENTOS (7 colunas na ordem exata da Ordem 008)
        # ------------------------------------------------------------------
        ws_main = wb.active
        ws_main.title = SHEET_PIX
        ws_main.views.sheetView[0].showGridLines = True
        ws_main.row_dimensions[1].height = 26
        for col_idx, title in enumerate(PIX_HEADERS, start=1):
            cell = ws_main.cell(row=1, column=col_idx, value=title)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align
            cell.border = cell_border
        ws_main.freeze_panes = "A2"

        for row_idx, entry in enumerate(pix_entries, start=2):
            ws_main.row_dimensions[row_idx].height = 20
            amount_dec = (
                entry.amount
                if isinstance(entry.amount, Decimal)
                else Decimal(str(entry.amount))
            )
            entry_date_val = (
                entry.entry_date
                if isinstance(entry.entry_date, date_cls)
                else date_cls.fromisoformat(str(entry.entry_date))
            )
            entry_dt_val: date_cls | datetime = entry_date_val
            col2_fmt = date_fmt
            if entry.entry_time:
                t_str = (
                    entry.entry_time.strftime("%H:%M")
                    if hasattr(entry.entry_time, "strftime")
                    else str(entry.entry_time).strip()[:5]
                )
                try:
                    hh, mm = t_str.split(":")[:2]
                    entry_dt_val = datetime(
                        entry_date_val.year,
                        entry_date_val.month,
                        entry_date_val.day,
                        int(hh),
                        int(mm),
                    )
                    col2_fmt = f"{date_fmt} hh:mm"
                except (ValueError, TypeError):
                    entry_dt_val = entry_date_val
            pago_label = STATUS_LABELS.get(entry.export_status, "Não")
            row_vals = [
                sanitize_excel_text(entry.payer_name),
                entry_dt_val,
                amount_dec,
                sanitize_excel_text(entry.receiver_name),
                pago_label,
                sanitize_excel_text(entry.transaction_id),
                sanitize_excel_text(entry.source_filename),
            ]
            for col_idx, val in enumerate(row_vals, start=1):
                cell = ws_main.cell(row=row_idx, column=col_idx, value=val)
                cell.font = body_font
                cell.border = cell_border
                if row_idx % 2 == 1:
                    cell.fill = zebra_fill
                if col_idx == 2 and val is not None:
                    cell.number_format = col2_fmt
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx == 3:
                    cell.number_format = money_fmt
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_idx == 5:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    if pago_label == "Sim":
                        cell.fill = status_styles["paid"][0]
                        cell.font = status_styles["paid"][1]
                elif col_idx == 6 and val is not None:
                    cell.number_format = "@"
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        main_last_row = max(1, len(pix_entries) + 1)
        ws_main.auto_filter.ref = (
            f"A1:{get_column_letter(len(PIX_HEADERS))}{main_last_row}"
        )
        main_min_widths = {1: 28, 2: 18, 3: 16, 4: 28, 5: 12, 6: 30, 7: 32}
        for col_idx in range(1, len(PIX_HEADERS) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = len(PIX_HEADERS[col_idx - 1])
            for r in range(2, main_last_row + 1):
                v = ws_main.cell(row=r, column=col_idx).value
                if v is not None:
                    max_len = max(max_len, len(str(v)))
            ws_main.column_dimensions[col_letter].width = max(
                main_min_widths.get(col_idx, 14), min(max_len + 4, 52)
            )

        # ------------------------------------------------------------------
        # ABA 2: PAGAMENTOS PARCELADOS (Ordem 007 preservada)
        # ------------------------------------------------------------------
        ws_inst = wb.create_sheet(title=SHEET_INSTALLMENTS)
        ws_inst.views.sheetView[0].showGridLines = True
        ws_inst.row_dimensions[1].height = 26
        for col_idx, title in enumerate(INSTALLMENT_HEADERS, start=1):
            cell = ws_inst.cell(row=1, column=col_idx, value=title)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align
            cell.border = cell_border
        ws_inst.freeze_panes = "A2"

        for row_idx, (inst, debt_name) in enumerate(installments, start=2):
            ws_inst.row_dimensions[row_idx].height = 20
            amount_dec = (
                inst.amount
                if isinstance(inst.amount, Decimal)
                else Decimal(str(inst.amount))
            )
            obs_parts: list[str] = []
            if inst.notes:
                obs_parts.append(inst.notes)
            if inst.was_overdue and inst.status == "paid":
                obs_parts.append("Pago após vencimento")
            obs_text = sanitize_excel_text(" | ".join(obs_parts) if obs_parts else None)

            row_vals = [
                str(inst.debt_id),
                sanitize_excel_text(debt_name),
                int(inst.installment_number),
                int(inst.total_installments),
                inst.due_date
                if isinstance(inst.due_date, date_cls)
                else date_cls.fromisoformat(str(inst.due_date)),
                amount_dec,
                INSTALLMENT_STATUS_LABELS.get(inst.status, inst.status.upper()),
                inst.paid_date
                if isinstance(inst.paid_date, date_cls)
                else (
                    date_cls.fromisoformat(str(inst.paid_date))
                    if inst.paid_date
                    else None
                ),
                obs_text,
            ]
            for col_idx, val in enumerate(row_vals, start=1):
                cell = ws_inst.cell(row=row_idx, column=col_idx, value=val)
                cell.font = body_font
                cell.border = cell_border
                if row_idx % 2 == 1:
                    cell.fill = zebra_fill
                if col_idx in (3, 4):
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx in (5, 8) and val is not None:
                    cell.number_format = date_fmt
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx == 6:
                    cell.number_format = money_fmt
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_idx == 7:
                    fill_s, font_s = status_styles.get(inst.status, (None, body_font))
                    if fill_s is not None:
                        cell.fill = fill_s
                    cell.font = font_s
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        inst_last_row = max(1, len(installments) + 1)
        ws_inst.auto_filter.ref = (
            f"A1:{get_column_letter(len(INSTALLMENT_HEADERS))}{inst_last_row}"
        )
        inst_min_widths = {
            1: 38, 2: 28, 3: 18, 4: 26, 5: 18, 6: 18, 7: 20, 8: 18, 9: 34,
        }
        for col_idx in range(1, len(INSTALLMENT_HEADERS) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = len(INSTALLMENT_HEADERS[col_idx - 1])
            for r in range(2, inst_last_row + 1):
                v = ws_inst.cell(row=r, column=col_idx).value
                if v is not None:
                    max_len = max(max_len, len(str(v)))
            ws_inst.column_dimensions[col_letter].width = max(
                inst_min_widths.get(col_idx, 14), min(max_len + 4, 52)
            )

        return wb

    def build_monthly_workbook_bytes(
        self,
        pix_entries: Sequence[FinancialEntry],
        installments: Sequence[tuple[DebtInstallment, str]],
        *,
        locale: str = "pt-BR",
    ) -> bytes:
        """Gera os bytes da planilha mensal (.xlsx) com openpyxl sem persistir em disco."""
        wb = self.build_monthly_workbook(pix_entries, installments, locale=locale)
        buffer = io.BytesIO()
        try:
            wb.save(buffer)
            return buffer.getvalue()
        finally:
            wb.close()

    def write_monthly_workbook(
        self,
        user_id: UUID,
        year: int,
        month: int,
        pix_entries: Sequence[FinancialEntry],
        installments: Sequence[tuple[DebtInstallment, str]],
        *,
        locale: str = "pt-BR",
    ) -> tuple[str, Path]:
        """Grava a planilha mensal do usuário atomicamente (temp + os.replace)."""
        target = self.resolve_monthly_path(user_id, year, month, must_exist=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target.parent / f".{year:04d}-{month:02d}-{uuid4().hex}.tmp.xlsx"
        wb = self.build_monthly_workbook(pix_entries, installments, locale=locale)
        try:
            wb.save(temp_path)
            os.replace(temp_path, target)
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        finally:
            wb.close()
        return self.monthly_storage_key(user_id, year, month), target
