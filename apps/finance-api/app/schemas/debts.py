from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DebtFrequency = Literal[
    "weekly",
    "biweekly",
    "monthly",
    "bimonthly",
    "quarterly",
    "semiannual",
    "annual",
    "custom",
]


class CreateDebtRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    first_due_date: date
    installment_amount: str | Decimal
    total_installments: int = Field(ge=1, le=360)
    frequency: DebtFrequency = "monthly"
    custom_interval_days: int | None = Field(default=None, ge=1, le=3650)
    notes: str | None = Field(default=None, max_length=1000)
    locale: str = Field(default="pt-BR", max_length=20)
    timezone: str = Field(default="America/Sao_Paulo", max_length=60)


class UpdateDebtRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    installment_amount: str | Decimal | None = None
    notes: str | None = Field(default=None, max_length=1000)
    confirm_future_changes: bool = True
    locale: str = Field(default="pt-BR", max_length=20)
    timezone: str = Field(default="America/Sao_Paulo", max_length=60)


class MarkInstallmentPaidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paid_date: date | None = None
    paid_amount: str | Decimal | None = None
    notes: str | None = Field(default=None, max_length=1000)
    locale: str = Field(default="pt-BR", max_length=20)
    timezone: str = Field(default="America/Sao_Paulo", max_length=60)


class InstallmentOut(BaseModel):
    id: UUID
    debt_id: UUID
    debt_name: str
    installment_number: int
    total_installments: int
    due_date: date
    reference_year: int
    reference_month: int
    amount: str
    status: str
    status_label: str
    paid_date: date | None = None
    paid_at: datetime | None = None
    paid_amount: str | None = None
    paid_by: UUID | None = None
    was_overdue: bool = False
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class DebtSummaryOut(BaseModel):
    id: UUID
    user_id: UUID
    name: str
    description: str | None = None
    first_due_date: date
    last_due_date: date | None = None
    next_due_date: date | None = None
    installment_amount: str
    total_installments: int
    total_amount: str
    frequency: str
    frequency_label: str
    custom_interval_days: int | None = None
    notes: str | None = None
    status: str
    paid_count: int
    pending_count: int
    overdue_count: int
    cancelled_count: int
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DebtDetailOut(DebtSummaryOut):
    installments: list[InstallmentOut] = []


class DebtHistoryEventOut(BaseModel):
    id: int
    debt_id: UUID
    installment_id: UUID | None = None
    action: str
    actor_user_id: UUID | None = None
    actor_name: str | None = None
    actor_email: str | None = None
    before_data: dict[str, Any] | None = None
    after_data: dict[str, Any] | None = None
    created_at: datetime


class MonthlySpreadsheetSummaryOut(BaseModel):
    year: int
    month: int
    month_label: str
    pix_count: int
    pix_received_amount: str
    pix_sent_amount: str
    installments_total: int
    installments_paid: int
    installments_pending: int
    installments_overdue: int
    installments_cancelled: int
    has_data: bool
    has_file: bool
    status: str
    last_generated_at: datetime | None = None
    error_message: str | None = None
