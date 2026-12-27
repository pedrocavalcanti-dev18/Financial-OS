from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MovementType = Literal["pix_received", "pix_sent"]


class CreateEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movement_type: MovementType | None = None
    category: str | None = Field(default=None, max_length=80)
    locale: str = Field(default="pt-BR", max_length=20)
    allow_duplicate_transaction_id: bool = False


class FinancialEntryOut(BaseModel):
    id: UUID
    document_id: UUID
    receipt_id: UUID
    user_id: UUID
    export_id: UUID | None = None
    movement_type: str
    movement_type_label: str
    category: str | None = None
    entry_date: date
    entry_time: str | None = None
    timezone: str | None = None
    occurred_at: datetime | None = None
    amount: str
    payer_name: str
    receiver_name: str
    financial_institution: str
    transaction_id: str
    end_to_end_id: str | None = None
    description: str | None = None
    source_filename: str
    source_sha256: str
    export_status: str
    exported_at: datetime | None = None
    export_error: str | None = None
    locale: str
    created_at: datetime
    updated_at: datetime


class FinancialSummaryOut(BaseModel):
    total_entries: int
    total_received_count: int
    total_sent_count: int
    total_received_amount: str
    total_sent_amount: str
    last_entry_at: datetime | None = None
    last_export_at: datetime | None = None
    has_excel_file: bool = False


class FinancialEntryListOut(BaseModel):
    summary: FinancialSummaryOut
    entries: list[FinancialEntryOut]


class ExportHistoryItemOut(BaseModel):
    id: UUID
    format: str
    status: str
    filters: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
