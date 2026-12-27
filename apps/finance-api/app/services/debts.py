"""Serviço de dívidas, parcelas recorrentes e planilhas mensais (Ordem 007).

- Gera cronograma completo de parcelas com regras determinísticas de calendário
  (incluindo meses de 28/29/30/31 dias e anos bissextos).
- Detecta automaticamente parcelas atrasadas com base na data atual no fuso
  horário do usuário.
- Sincroniza automaticamente as planilhas mensais (.xlsx) afetadas com escrita
  atômica a partir do PostgreSQL.
- Garante isolamento estrito por usuário autenticado.
"""
from __future__ import annotations

import calendar
from datetime import date as date_cls, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
from pathlib import Path
import re
import threading
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import extract, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models import (
    AppUser,
    Debt,
    DebtHistory,
    DebtInstallment,
    Export,
    FinancialEntry,
    MonthlySpreadsheet,
)
from app.schemas.debts import (
    CreateDebtRequest,
    MarkInstallmentPaidRequest,
    UpdateDebtRequest,
)
from app.services.audit import record_audit
from app.services.excel_service import ExcelWorkbookService
from app.services.storage import ExportStorage, build_export_storage

logger = get_logger(__name__)

FREQUENCY_LABELS: dict[str, str] = {
    "weekly": "Semanal",
    "biweekly": "Quinzenal",
    "monthly": "Mensal",
    "bimonthly": "Bimestral",
    "quarterly": "Trimestral",
    "semiannual": "Semestral",
    "annual": "Anual",
    "custom": "Personalizado",
}

MONTH_NAMES_PT: dict[int, str] = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


def add_months_clamped(anchor: date_cls, months: int) -> date_cls:
    """Soma meses preservando o dia-âncora e limitando ao último dia do mês destino.

    Regra documentada para dias 29, 30 e 31:
    - Ex.: 31/01/2027 + 1 mês -> 28/02/2027; + 2 meses -> 31/03/2027; + 3 meses -> 30/04/2027.
    - Ex.: 31/01/2028 (bissexto) + 1 mês -> 29/02/2028.
    """
    zero_based = (anchor.month - 1) + months
    year = anchor.year + zero_based // 12
    month = (zero_based % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(anchor.day, last_day)
    return date_cls(year, month, day)


def calculate_due_dates(
    first_due_date: date_cls,
    total_installments: int,
    frequency: str,
    custom_interval_days: int | None = None,
) -> list[date_cls]:
    """Calcula todas as datas de vencimento conforme a frequência escolhida."""
    if frequency == "custom":
        if not custom_interval_days or custom_interval_days < 1:
            raise AppError(
                400,
                "CUSTOM_INTERVAL_REQUIRED",
                "Informe o intervalo em dias para frequência personalizada.",
            )
    dates: list[date_cls] = []
    for idx in range(total_installments):
        if idx == 0:
            dates.append(first_due_date)
        elif frequency == "weekly":
            dates.append(first_due_date + timedelta(days=7 * idx))
        elif frequency == "biweekly":
            dates.append(first_due_date + timedelta(days=14 * idx))
        elif frequency == "monthly":
            dates.append(add_months_clamped(first_due_date, idx))
        elif frequency == "bimonthly":
            dates.append(add_months_clamped(first_due_date, 2 * idx))
        elif frequency == "quarterly":
            dates.append(add_months_clamped(first_due_date, 3 * idx))
        elif frequency == "semiannual":
            dates.append(add_months_clamped(first_due_date, 6 * idx))
        elif frequency == "annual":
            dates.append(add_months_clamped(first_due_date, 12 * idx))
        elif frequency == "custom":
            assert custom_interval_days is not None
            dates.append(first_due_date + timedelta(days=custom_interval_days * idx))
        else:
            raise AppError(400, "INVALID_FREQUENCY", "Frequência de recorrência inválida")
    return dates


def parse_decimal_money_input(raw: str | Decimal) -> Decimal:
    if isinstance(raw, Decimal):
        val = raw
    else:
        text_val = str(raw).replace("\u00a0", " ").strip()
        text_val = re.sub(r"(?i)^(?:R\$|RS)\s*", "", text_val).strip()
        if not text_val:
            raise AppError(400, "INVALID_AMOUNT", "Valor financeiro inválido")
        if "," in text_val and "." in text_val:
            if text_val.rfind(",") > text_val.rfind("."):
                text_val = text_val.replace(".", "").replace(",", ".")
            else:
                text_val = text_val.replace(",", "")
        elif "," in text_val:
            text_val = text_val.replace(".", "").replace(",", ".")
        elif text_val.count(".") > 1:
            text_val = text_val.replace(".", "")
        try:
            val = Decimal(text_val.replace(" ", ""))
        except (InvalidOperation, ValueError) as exc:
            raise AppError(400, "INVALID_AMOUNT", "Valor financeiro inválido") from exc
    if not val.is_finite():
        raise AppError(400, "INVALID_AMOUNT", "Valor financeiro inválido")
    val = val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if val <= Decimal("0.00") or val > Decimal("999999999999.99"):
        raise AppError(
            400, "INVALID_AMOUNT", "Valor deve ser maior que zero e até 999.999.999.999,99"
        )
    return val


def today_in_timezone(tz_name: str | None = None) -> date_cls:
    name = (tz_name or "America/Sao_Paulo").strip()
    try:
        tz = ZoneInfo(name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("America/Sao_Paulo")
    return datetime.now(tz).date()


def _normalize_locale(raw: str | None) -> str:
    cleaned = (raw or "pt-BR").strip()
    if not cleaned or len(cleaned) > 20 or not re.fullmatch(r"[A-Za-z0-9_-]+", cleaned):
        return "pt-BR"
    return cleaned


def _lock_key(namespace: str, value: str) -> int:
    digest = hashlib.sha256(f"{namespace}:{value}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


class MonthlySpreadsheetManager:
    """Coordena geração, reconstrução e consulta das planilhas mensais por usuário."""

    def __init__(
        self,
        settings: Settings,
        *,
        storage: ExportStorage | None = None,
    ) -> None:
        self.settings = settings
        self.excel = ExcelWorkbookService(settings.storage_dir)
        self.storage = storage or build_export_storage(settings)
        self._locks_guard = threading.Lock()
        self._sheet_locks: dict[str, threading.Lock] = {}

    def _resolve_ws_id(
        self, db: Session, user_id: UUID, workspace_id: UUID | None
    ) -> UUID:
        if workspace_id is not None:
            return workspace_id
        user = db.get(AppUser, user_id)
        if user is not None and user.active_workspace_id is not None:
            return user.active_workspace_id
        if user is not None:
            from app.services.workspaces import WorkspaceService

            ws, _ = WorkspaceService(self.settings).ensure_personal_workspace(db, user)
            return ws.id
        return user_id

    def _get_sheet_lock(self, scope_id: UUID, year: int, month: int) -> threading.Lock:
        key = f"{scope_id}:{year:04d}-{month:02d}"
        with self._locks_guard:
            lock = self._sheet_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._sheet_locks[key] = lock
            return lock

    def sync_month_spreadsheet(
        self,
        db: Session,
        *,
        user_id: UUID,
        year: int,
        month: int,
        workspace_id: UUID | None = None,
        locale: str = "pt-BR",
        extra_entry: FinancialEntry | None = None,
        record_export: bool = True,
        raise_on_error: bool = False,
    ) -> MonthlySpreadsheet:
        """Regenera atomicamente a planilha mensal (PIX + Parcelas) a partir do PostgreSQL."""
        loc = _normalize_locale(locale)
        ws_id = self._resolve_ws_id(db, user_id, workspace_id)
        with self._get_sheet_lock(ws_id, year, month):
            lock_id = _lock_key("monthly_sheet", f"{ws_id}:{year:04d}-{month:02d}")
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_id})

            sheet = db.scalar(
                select(MonthlySpreadsheet)
                .where(
                    MonthlySpreadsheet.workspace_id == ws_id,
                    MonthlySpreadsheet.year == year,
                    MonthlySpreadsheet.month == month,
                )
                .with_for_update()
            )
            storage_key = self.excel.monthly_workspace_storage_key(ws_id, year, month)
            now = utcnow()
            if sheet is None:
                sheet = MonthlySpreadsheet(
                    id=uuid4(),
                    user_id=user_id,
                    workspace_id=ws_id,
                    year=year,
                    month=month,
                    storage_key=storage_key,
                    locale=loc,
                    status="processing",
                )
                db.add(sheet)
            else:
                sheet.status = "processing"
                sheet.locale = loc
                sheet.storage_key = storage_key
                sheet.error_message = None
                sheet.updated_at = now
            db.flush()

            # Consulta lançamentos PIX confirmados/exportados do mês no workspace
            pix_entries = list(
                db.scalars(
                    select(FinancialEntry)
                    .where(
                        FinancialEntry.workspace_id == ws_id,
                        FinancialEntry.deleted_at.is_(None),
                        FinancialEntry.export_status == "exported",
                        extract("year", FinancialEntry.entry_date) == year,
                        extract("month", FinancialEntry.entry_date) == month,
                    )
                    .order_by(
                        FinancialEntry.entry_date.asc(),
                        FinancialEntry.created_at.asc(),
                    )
                ).all()
            )
            if (
                extra_entry is not None
                and extra_entry.deleted_at is None
                and extra_entry.workspace_id == ws_id
                and extra_entry.entry_date.year == year
                and extra_entry.entry_date.month == month
                and all(e.id != extra_entry.id for e in pix_entries)
            ):
                pix_entries.append(extra_entry)
                pix_entries.sort(key=lambda e: (e.entry_date, e.created_at or now))

            # Consulta parcelas do mês no workspace (com nome da dívida)
            inst_rows = db.execute(
                select(DebtInstallment, Debt.name)
                .join(Debt, Debt.id == DebtInstallment.debt_id)
                .where(
                    DebtInstallment.workspace_id == ws_id,
                    Debt.deleted_at.is_(None),
                    DebtInstallment.reference_year == year,
                    DebtInstallment.reference_month == month,
                )
                .order_by(
                    DebtInstallment.due_date.asc(),
                    Debt.name.asc(),
                    DebtInstallment.installment_number.asc(),
                )
            ).all()
            installments = [(row[0], row[1]) for row in inst_rows]

            export_rec: Export | None = None
            if record_export:
                export_rec = Export(
                    id=uuid4(),
                    format="xlsx",
                    filters={"year": year, "month": month, "locale": loc},
                    storage_key=storage_key,
                    status="processing",
                    requested_by=user_id,
                    workspace_id=ws_id,
                )
                db.add(export_rec)
                db.flush()

            try:
                xlsx_bytes = self.excel.build_monthly_workbook_bytes(
                    pix_entries,
                    installments,
                    locale=loc,
                )
                self.storage.put_bytes(storage_key, xlsx_bytes)
                written_key = storage_key
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "Falha ao atualizar planilha mensal",
                    extra={
                        "context": {
                            "year": year,
                            "month": month,
                            "storage_backend": "supabase" if self.storage.is_remote else "local",
                            "error_type": type(exc).__name__,
                            "error_code": getattr(exc, "code", None),
                        }
                    },
                )
                sheet.status = "failed"
                sheet.error_message = "Falha ao gravar planilha Excel mensal"
                sheet.updated_at = utcnow()
                if export_rec is not None:
                    export_rec.status = "failed"
                    export_rec.error_message = "Falha ao gravar planilha Excel mensal"
                    export_rec.completed_at = utcnow()
                if raise_on_error:
                    raise
                return sheet

            finished = utcnow()
            sheet.storage_key = written_key
            sheet.status = "ready"
            sheet.pix_count = len(pix_entries)
            sheet.installments_count = len(installments)
            sheet.last_generated_at = finished
            sheet.error_message = None
            sheet.updated_at = finished
            if export_rec is not None:
                export_rec.storage_key = written_key
                export_rec.status = "completed"
                export_rec.completed_at = finished
            return sheet

    def _ensure_user_has_period_data(
        self,
        db: Session,
        *,
        user: AppUser,
        year: int,
        month: int,
        workspace_id: UUID | None = None,
    ) -> UUID:
        self.excel._validate_period(year, month)
        ws_id = self._resolve_ws_id(db, user.id, workspace_id)
        pix_count = db.scalar(
            select(FinancialEntry.id)
            .where(
                FinancialEntry.workspace_id == ws_id,
                FinancialEntry.deleted_at.is_(None),
                FinancialEntry.export_status == "exported",
                extract("year", FinancialEntry.entry_date) == year,
                extract("month", FinancialEntry.entry_date) == month,
            )
            .limit(1)
        )
        inst_count = db.scalar(
            select(DebtInstallment.id)
            .where(
                DebtInstallment.workspace_id == ws_id,
                DebtInstallment.reference_year == year,
                DebtInstallment.reference_month == month,
            )
            .limit(1)
        )
        if pix_count is None and inst_count is None:
            raise AppError(
                404,
                "EXCEL_NOT_FOUND",
                "Não há lançamentos nem parcelas registradas neste mês para este workspace.",
            )
        return ws_id

    def get_monthly_download_bytes(
        self,
        db: Session,
        *,
        user: AppUser,
        year: int,
        month: int,
        workspace_id: UUID | None = None,
        locale: str = "pt-BR",
    ) -> bytes:
        ws_id = self._ensure_user_has_period_data(
            db, user=user, workspace_id=workspace_id, year=year, month=month
        )
        storage_key = self.excel.monthly_workspace_storage_key(ws_id, year, month)
        data = self.storage.get_bytes(storage_key)
        if data is None:
            self.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=year,
                month=month,
                locale=locale,
                raise_on_error=True,
            )
            db.commit()
            data = self.storage.get_bytes(storage_key)
            if data is None:
                raise AppError(
                    502,
                    "STORAGE_DOWNLOAD_FAILED",
                    "Falha ao recuperar planilha Excel mensal do armazenamento.",
                )
        return data

    def get_monthly_download_path(
        self,
        db: Session,
        *,
        user: AppUser,
        year: int,
        month: int,
        workspace_id: UUID | None = None,
        locale: str = "pt-BR",
    ) -> Path:
        ws_id = self._ensure_user_has_period_data(
            db, user=user, workspace_id=workspace_id, year=year, month=month
        )
        data = self.get_monthly_download_bytes(
            db, user=user, workspace_id=ws_id, year=year, month=month, locale=locale
        )
        path = self.excel.resolve_monthly_path(ws_id, year, month, must_exist=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def list_months(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        ws_id = self._resolve_ws_id(db, user.id, workspace_id)
        pix_q = select(FinancialEntry).where(
            FinancialEntry.workspace_id == ws_id,
            FinancialEntry.deleted_at.is_(None),
            FinancialEntry.export_status == "exported",
        )
        inst_q = select(DebtInstallment).where(DebtInstallment.workspace_id == ws_id)
        sheet_q = select(MonthlySpreadsheet).where(
            MonthlySpreadsheet.workspace_id == ws_id
        )
        if year is not None:
            pix_q = pix_q.where(extract("year", FinancialEntry.entry_date) == year)
            inst_q = inst_q.where(DebtInstallment.reference_year == year)
            sheet_q = sheet_q.where(MonthlySpreadsheet.year == year)

        pix_rows = list(db.scalars(pix_q).all())
        inst_rows = list(db.scalars(inst_q).all())
        sheet_rows = list(db.scalars(sheet_q).all())

        sheets_by_key = {(s.year, s.month): s for s in sheet_rows}
        periods: set[tuple[int, int]] = set(sheets_by_key.keys())
        for e in pix_rows:
            periods.add((e.entry_date.year, e.entry_date.month))
        for i in inst_rows:
            periods.add((i.reference_year, i.reference_month))

        result: list[dict[str, Any]] = []
        for y, m in sorted(periods, reverse=True):
            m_pix = [e for e in pix_rows if e.entry_date.year == y and e.entry_date.month == m]
            m_inst = [i for i in inst_rows if i.reference_year == y and i.reference_month == m]
            sheet = sheets_by_key.get((y, m))
            if self.storage.is_remote:
                file_exists = bool(
                    sheet is not None
                    and sheet.status == "ready"
                    and sheet.last_generated_at is not None
                )
            else:
                file_exists = self.storage.exists_local(
                    self.excel.monthly_workspace_storage_key(ws_id, y, m)
                )
            received_sum = sum(
                (e.amount for e in m_pix if e.movement_type == "pix_received"),
                Decimal("0.00"),
            )
            sent_sum = sum(
                (e.amount for e in m_pix if e.movement_type == "pix_sent"),
                Decimal("0.00"),
            )
            has_data = bool(m_pix or m_inst)
            result.append(
                {
                    "year": y,
                    "month": m,
                    "month_label": f"{MONTH_NAMES_PT.get(m, str(m))}/{y}",
                    "pix_count": len(m_pix),
                    "pix_received_amount": f"{received_sum:.2f}",
                    "pix_sent_amount": f"{sent_sum:.2f}",
                    "installments_total": len(m_inst),
                    "installments_paid": sum(1 for i in m_inst if i.status == "paid"),
                    "installments_pending": sum(1 for i in m_inst if i.status == "pending"),
                    "installments_overdue": sum(1 for i in m_inst if i.status == "overdue"),
                    "installments_cancelled": sum(1 for i in m_inst if i.status == "cancelled"),
                    "has_data": has_data,
                    "has_file": file_exists and has_data,
                    "status": sheet.status if sheet else ("ready" if file_exists else "empty"),
                    "last_generated_at": sheet.last_generated_at if sheet else None,
                    "error_message": sheet.error_message if sheet else None,
                }
            )
        return result


class DebtService:
    """Gerencia dívidas parceladas, vencimentos, status e sincronização mensal."""

    def __init__(self, settings: Settings, sheets: MonthlySpreadsheetManager) -> None:
        self.settings = settings
        self.sheets = sheets

    def _resolve_ws_id(
        self, db: Session, user: AppUser, workspace_id: UUID | None
    ) -> UUID:
        return self.sheets._resolve_ws_id(db, user.id, workspace_id)

    def sync_overdue_for_user(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        reference_date: date_cls | None = None,
        timezone_name: str | None = None,
        locale: str = "pt-BR",
    ) -> int:
        """Identifica e atualiza parcelas vencidas (PENDENTE -> ATRASADO) automaticamente."""
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        today = reference_date or today_in_timezone(timezone_name)
        overdue_rows = list(
            db.scalars(
                select(DebtInstallment)
                .where(
                    DebtInstallment.workspace_id == ws_id,
                    DebtInstallment.status == "pending",
                    DebtInstallment.due_date < today,
                )
                .with_for_update()
            ).all()
        )
        if not overdue_rows:
            return 0

        now = utcnow()
        affected_periods: set[tuple[int, int]] = set()
        for inst in overdue_rows:
            inst.status = "overdue"
            inst.was_overdue = True
            inst.updated_at = now
            affected_periods.add((inst.reference_year, inst.reference_month))
            db.add(
                DebtHistory(
                    debt_id=inst.debt_id,
                    installment_id=inst.id,
                    user_id=user.id,
                    workspace_id=ws_id,
                    action="installment_overdue",
                    actor_user_id=user.id,
                    before_data={"status": "pending"},
                    after_data={
                        "status": "overdue",
                        "due_date": inst.due_date.isoformat(),
                        "checked_date": today.isoformat(),
                    },
                )
            )
        db.flush()
        for y, m in sorted(affected_periods):
            self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=y,
                month=m,
                locale=locale,
                record_export=False,
            )
        db.commit()
        return len(overdue_rows)

    def create_debt(
        self,
        db: Session,
        *,
        user: AppUser,
        payload: CreateDebtRequest,
        workspace_id: UUID | None = None,
        reference_date: date_cls | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Debt:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        installment_amount = parse_decimal_money_input(payload.installment_amount)
        due_dates = calculate_due_dates(
            payload.first_due_date,
            payload.total_installments,
            payload.frequency,
            payload.custom_interval_days,
        )
        total_amount = (installment_amount * payload.total_installments).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        today = reference_date or today_in_timezone(payload.timezone)

        debt = Debt(
            id=uuid4(),
            user_id=user.id,
            workspace_id=ws_id,
            name=payload.name.strip(),
            description=(payload.description or "").strip() or None,
            first_due_date=payload.first_due_date,
            installment_amount=installment_amount,
            total_installments=payload.total_installments,
            total_amount=total_amount,
            frequency=payload.frequency,
            custom_interval_days=payload.custom_interval_days
            if payload.frequency == "custom"
            else None,
            notes=(payload.notes or "").strip() or None,
            status="active",
        )
        db.add(debt)
        db.flush()

        affected_periods: set[tuple[int, int]] = set()
        for num, due in enumerate(due_dates, start=1):
            is_overdue = due < today
            inst = DebtInstallment(
                id=uuid4(),
                debt_id=debt.id,
                user_id=user.id,
                workspace_id=ws_id,
                installment_number=num,
                total_installments=payload.total_installments,
                due_date=due,
                reference_year=due.year,
                reference_month=due.month,
                amount=installment_amount,
                status="overdue" if is_overdue else "pending",
                was_overdue=is_overdue,
                notes=debt.notes,
            )
            db.add(inst)
            affected_periods.add((due.year, due.month))

        db.flush()
        db.add(
            DebtHistory(
                debt_id=debt.id,
                user_id=user.id,
                workspace_id=ws_id,
                action="debt_created",
                actor_user_id=user.id,
                before_data=None,
                after_data={
                    "name": debt.name,
                    "total_installments": debt.total_installments,
                    "installment_amount": f"{debt.installment_amount:.2f}",
                    "total_amount": f"{debt.total_amount:.2f}",
                    "frequency": debt.frequency,
                    "first_due_date": debt.first_due_date.isoformat(),
                },
            )
        )
        record_audit(
            db,
            action="debt.created",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_id,
            entity_type="debt",
            entity_id=str(debt.id),
            metadata={
                "total_installments": debt.total_installments,
                "frequency": debt.frequency,
                "affected_months": len(affected_periods),
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

        for y, m in sorted(affected_periods):
            self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=y,
                month=m,
                locale=payload.locale,
                record_export=False,
            )
        db.commit()
        return self.get_debt(db, user=user, workspace_id=ws_id, debt_id=debt.id)

    def list_debts(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        status: str | None = None,
        timezone_name: str | None = None,
        reference_date: date_cls | None = None,
    ) -> list[Debt]:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        self.sync_overdue_for_user(
            db,
            user=user,
            workspace_id=ws_id,
            reference_date=reference_date,
            timezone_name=timezone_name,
        )
        q = (
            select(Debt)
            .options(selectinload(Debt.installments))
            .where(Debt.workspace_id == ws_id, Debt.deleted_at.is_(None))
        )
        if status:
            if status not in ("active", "completed", "cancelled"):
                raise AppError(400, "INVALID_STATUS_FILTER", "Status de dívida inválido")
            q = q.where(Debt.status == status)
        return list(db.scalars(q.order_by(Debt.created_at.desc())).all())

    def get_debt(
        self,
        db: Session,
        *,
        user: AppUser,
        debt_id: UUID,
        workspace_id: UUID | None = None,
    ) -> Debt:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        debt = db.scalar(
            select(Debt)
            .options(selectinload(Debt.installments))
            .where(Debt.id == debt_id, Debt.deleted_at.is_(None))
        )
        if debt is None:
            raise AppError(404, "DEBT_NOT_FOUND", "Dívida não encontrada")
        if debt.workspace_id != ws_id:
            raise AppError(
                403,
                "DEBT_ACCESS_DENIED",
                "Você não tem permissão para acessar esta dívida",
            )
        return debt

    def update_debt(
        self,
        db: Session,
        *,
        user: AppUser,
        debt_id: UUID,
        payload: UpdateDebtRequest,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Debt:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        debt = db.scalar(
            select(Debt)
            .options(selectinload(Debt.installments))
            .where(Debt.id == debt_id, Debt.deleted_at.is_(None))
            .with_for_update()
        )
        if debt is None:
            raise AppError(404, "DEBT_NOT_FOUND", "Dívida não encontrada")
        if debt.workspace_id != ws_id:
            raise AppError(
                403,
                "DEBT_ACCESS_DENIED",
                "Você não tem permissão para editar esta dívida",
            )
        if debt.status == "cancelled":
            raise AppError(409, "DEBT_CANCELLED", "Dívida cancelada não pode ser editada")

        before = {
            "name": debt.name,
            "description": debt.description,
            "installment_amount": f"{debt.installment_amount:.2f}",
            "total_amount": f"{debt.total_amount:.2f}",
            "notes": debt.notes,
        }
        affected_periods: set[tuple[int, int]] = set()
        now = utcnow()

        if payload.name is not None:
            debt.name = payload.name.strip()
            for inst in debt.installments:
                affected_periods.add((inst.reference_year, inst.reference_month))
        if payload.description is not None:
            debt.description = payload.description.strip() or None
        if payload.notes is not None:
            debt.notes = payload.notes.strip() or None
            for inst in debt.installments:
                if inst.status in ("pending", "overdue"):
                    inst.notes = debt.notes
                    inst.updated_at = now
                    affected_periods.add((inst.reference_year, inst.reference_month))
        if payload.installment_amount is not None:
            new_amount = parse_decimal_money_input(payload.installment_amount)
            unpaid = [i for i in debt.installments if i.status in ("pending", "overdue")]
            if unpaid and not payload.confirm_future_changes:
                raise AppError(
                    409,
                    "CONFIRMATION_REQUIRED",
                    "Confirme que deseja atualizar o valor das parcelas futuras não pagas.",
                )
            # NUNCA altera parcelas já pagas (paid)!
            for inst in unpaid:
                inst.amount = new_amount
                inst.updated_at = now
                affected_periods.add((inst.reference_year, inst.reference_month))
            debt.installment_amount = new_amount
            debt.total_amount = sum(
                (i.amount for i in debt.installments if i.status != "cancelled"),
                Decimal("0.00"),
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        debt.updated_at = now
        after = {
            "name": debt.name,
            "description": debt.description,
            "installment_amount": f"{debt.installment_amount:.2f}",
            "total_amount": f"{debt.total_amount:.2f}",
            "notes": debt.notes,
        }
        db.add(
            DebtHistory(
                debt_id=debt.id,
                user_id=user.id,
                workspace_id=ws_id,
                action="debt_updated",
                actor_user_id=user.id,
                before_data=before,
                after_data=after,
            )
        )
        record_audit(
            db,
            action="debt.updated",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_id,
            entity_type="debt",
            entity_id=str(debt.id),
            metadata={"affected_months": len(affected_periods)},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.flush()
        for y, m in sorted(affected_periods):
            self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=y,
                month=m,
                locale=payload.locale,
                record_export=False,
            )
        db.commit()
        return self.get_debt(db, user=user, workspace_id=ws_id, debt_id=debt.id)

    def cancel_debt(
        self,
        db: Session,
        *,
        user: AppUser,
        debt_id: UUID,
        workspace_id: UUID | None = None,
        locale: str = "pt-BR",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Debt:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        debt = db.scalar(
            select(Debt)
            .options(selectinload(Debt.installments))
            .where(Debt.id == debt_id, Debt.deleted_at.is_(None))
            .with_for_update()
        )
        if debt is None:
            raise AppError(404, "DEBT_NOT_FOUND", "Dívida não encontrada")
        if debt.workspace_id != ws_id:
            raise AppError(
                403,
                "DEBT_ACCESS_DENIED",
                "Você não tem permissão para cancelar esta dívida",
            )
        if debt.status == "cancelled":
            return debt

        now = utcnow()
        affected_periods: set[tuple[int, int]] = set()
        cancelled_count = 0
        for inst in debt.installments:
            if inst.status in ("pending", "overdue"):
                inst.status = "cancelled"
                inst.updated_at = now
                cancelled_count += 1
                affected_periods.add((inst.reference_year, inst.reference_month))

        debt.status = "cancelled"
        debt.cancelled_at = now
        debt.updated_at = now
        db.add(
            DebtHistory(
                debt_id=debt.id,
                user_id=user.id,
                workspace_id=ws_id,
                action="debt_cancelled",
                actor_user_id=user.id,
                before_data={"status": "active"},
                after_data={
                    "status": "cancelled",
                    "cancelled_installments": cancelled_count,
                },
            )
        )
        record_audit(
            db,
            action="debt.cancelled",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_id,
            entity_type="debt",
            entity_id=str(debt.id),
            metadata={"cancelled_installments": cancelled_count},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.flush()
        for y, m in sorted(affected_periods):
            self.sheets.sync_month_spreadsheet(
                db,
                user_id=user.id,
                workspace_id=ws_id,
                year=y,
                month=m,
                locale=locale,
                record_export=False,
            )
        db.commit()
        return self.get_debt(db, user=user, workspace_id=ws_id, debt_id=debt.id)

    def mark_installment_paid(
        self,
        db: Session,
        *,
        user: AppUser,
        installment_id: UUID,
        payload: MarkInstallmentPaidRequest,
        workspace_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[DebtInstallment, str]:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        inst = db.scalar(
            select(DebtInstallment)
            .where(DebtInstallment.id == installment_id)
            .with_for_update()
        )
        if inst is None:
            raise AppError(404, "INSTALLMENT_NOT_FOUND", "Parcela não encontrada")
        if inst.workspace_id != ws_id:
            raise AppError(
                403,
                "DEBT_ACCESS_DENIED",
                "Você não tem permissão para alterar esta parcela",
            )
        if inst.status == "cancelled":
            raise AppError(409, "INSTALLMENT_CANCELLED", "Parcela cancelada não pode ser paga")
        if inst.status == "paid":
            raise AppError(409, "INSTALLMENT_ALREADY_PAID", "Esta parcela já foi marcada como paga")

        debt = db.scalar(
            select(Debt)
            .options(selectinload(Debt.installments))
            .where(Debt.id == inst.debt_id)
            .with_for_update()
        )
        assert debt is not None

        prev_status = inst.status
        now = utcnow()
        paid_date = payload.paid_date or today_in_timezone(payload.timezone)
        paid_amount = (
            parse_decimal_money_input(payload.paid_amount)
            if payload.paid_amount is not None
            else inst.amount
        )
        if prev_status == "overdue" or paid_date > inst.due_date:
            inst.was_overdue = True

        inst.status = "paid"
        inst.paid_date = paid_date
        inst.paid_at = now
        inst.paid_amount = paid_amount
        inst.paid_by = user.id
        if payload.notes is not None:
            inst.notes = payload.notes.strip() or None
        inst.updated_at = now

        # Se todas as parcelas não canceladas estão pagas, marca dívida como concluída
        if all(
            i.status in ("paid", "cancelled") for i in debt.installments
        ) and debt.status == "active":
            debt.status = "completed"
            debt.updated_at = now

        db.add(
            DebtHistory(
                debt_id=debt.id,
                installment_id=inst.id,
                user_id=user.id,
                workspace_id=ws_id,
                action="installment_paid",
                actor_user_id=user.id,
                before_data={"status": prev_status},
                after_data={
                    "status": "paid",
                    "paid_date": paid_date.isoformat(),
                    "paid_amount": f"{paid_amount:.2f}",
                    "was_overdue": inst.was_overdue,
                },
            )
        )
        record_audit(
            db,
            action="debt.installment_paid",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws_id,
            entity_type="debt_installment",
            entity_id=str(inst.id),
            metadata={
                "debt_id": str(debt.id),
                "installment_number": inst.installment_number,
                "previous_status": prev_status,
                "was_overdue": inst.was_overdue,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.flush()
        self.sheets.sync_month_spreadsheet(
            db,
            user_id=user.id,
            workspace_id=ws_id,
            year=inst.reference_year,
            month=inst.reference_month,
            locale=payload.locale,
            record_export=True,
        )
        db.commit()
        db.refresh(inst)
        return inst, debt.name

    def list_installments(
        self,
        db: Session,
        *,
        user: AppUser,
        workspace_id: UUID | None = None,
        year: int | None = None,
        month: int | None = None,
        status: str | None = None,
        debt_id: UUID | None = None,
        timezone_name: str | None = None,
        reference_date: date_cls | None = None,
    ) -> list[tuple[DebtInstallment, str]]:
        ws_id = self._resolve_ws_id(db, user, workspace_id)
        self.sync_overdue_for_user(
            db,
            user=user,
            workspace_id=ws_id,
            reference_date=reference_date,
            timezone_name=timezone_name,
        )
        q = (
            select(DebtInstallment, Debt.name)
            .join(Debt, Debt.id == DebtInstallment.debt_id)
            .where(DebtInstallment.workspace_id == ws_id, Debt.deleted_at.is_(None))
        )
        if year is not None:
            q = q.where(DebtInstallment.reference_year == year)
        if month is not None:
            q = q.where(DebtInstallment.reference_month == month)
        if status:
            if status not in ("pending", "paid", "overdue", "cancelled"):
                raise AppError(400, "INVALID_STATUS_FILTER", "Status de parcela inválido")
            q = q.where(DebtInstallment.status == status)
        if debt_id is not None:
            q = q.where(DebtInstallment.debt_id == debt_id)
        rows = db.execute(
            q.order_by(DebtInstallment.due_date.asc(), DebtInstallment.installment_number.asc())
        ).all()
        return [(row[0], row[1]) for row in rows]

    def get_debt_history(
        self,
        db: Session,
        *,
        user: AppUser,
        debt_id: UUID,
        workspace_id: UUID | None = None,
    ) -> list[DebtHistory]:
        _ = self.get_debt(db, user=user, workspace_id=workspace_id, debt_id=debt_id)
        return list(
            db.scalars(
                select(DebtHistory)
                .options(selectinload(DebtHistory.actor))
                .where(DebtHistory.debt_id == debt_id)
                .order_by(DebtHistory.created_at.asc(), DebtHistory.id.asc())
            ).all()
        )
