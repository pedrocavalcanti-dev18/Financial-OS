from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentSummary(BaseModel):
    id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    page_count: int | None
    status: str
    uploaded_by: UUID | None
    uploaded_by_name: str | None = None
    deleted_at: datetime | None = None
    deleted_by_user_id: UUID | None = None
    deleted_by_name: str | None = None
    processed_at: datetime | None
    processing_duration_ms: int | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    review_status: str | None = None
    extracted_amount: str | None = None
    transaction_id: str | None = None
    financial_entry_id: UUID | None = None
    financial_entry_status: str | None = None
    financial_entry_exported_at: datetime | None = None
    suggested_movement_type: str | None = None


class ExtractedFieldsOut(BaseModel):
    amount: str | None = None
    date: str | None = None
    time: str | None = None
    timezone: str | None = None
    occurred_at: str | None = None
    payer_name: str | None = None
    receiver_name: str | None = None
    financial_institution: str | None = None
    transaction_id: str | None = None
    end_to_end_id: str | None = None
    description: str | None = None
    document_type: str = "desconhecido"


class ExtractionResultOut(BaseModel):
    receipt_id: UUID
    review_status: str
    fields: ExtractedFieldsOut
    missing_fields: list[str] = []
    alerts: list[str] = []
    confidence: dict[str, float | None] = {}
    ocr_overall_confidence: float | None = None
    ocr_text: str | None = None
    metadata: dict[str, Any] = {}
    processed_at: datetime | None = None
    confirmed_by: UUID | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None


class DocumentDetail(DocumentSummary):
    extraction: ExtractionResultOut | None = None


class DocumentStatusOut(BaseModel):
    id: UUID
    status: str
    error_message: str | None = None
    processed_at: datetime | None = None
    processing_duration_ms: int | None = None
    updated_at: datetime
    review_status: str | None = None
    missing_fields: list[str] = []
    alerts: list[str] = []
    confirmed_by: UUID | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None


class DocumentReviewUpdate(BaseModel):
    """Edição humana dos campos extraídos antes da confirmação."""

    model_config = ConfigDict(extra="forbid")

    amount: str | Decimal | None = Field(default=None, max_length=40)
    date: str | None = Field(default=None, max_length=20)
    time: str | None = Field(default=None, max_length=20)
    timezone: str | None = Field(default=None, max_length=20)
    payer_name: str | None = Field(default=None, max_length=240)
    receiver_name: str | None = Field(default=None, max_length=240)
    financial_institution: str | None = Field(default=None, max_length=160)
    transaction_id: str | None = Field(default=None, max_length=160)
    end_to_end_id: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=500)


class DocumentHistoryEntry(BaseModel):
    id: int
    action: str
    actor_user_id: UUID | None = None
    actor_email: str | None = None
    actor_name: str | None = None
    created_at: datetime
    before_data: dict[str, Any] | None = None
    after_data: dict[str, Any] | None = None


class DocumentHistoryOut(BaseModel):
    document_id: UUID
    receipt_id: UUID
    events: list[DocumentHistoryEntry]
