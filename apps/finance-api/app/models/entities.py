from __future__ import annotations

from datetime import date as date_cls, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

SCHEMA = "finance"


class AppUser(Base):
    __tablename__ = "app_users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_finance_app_users_email"),
        CheckConstraint(
            "role IN ('admin', 'operator', 'viewer')",
            name="ck_finance_app_users_role",
        ),
        CheckConstraint(
            "failed_login_attempts >= 0",
            name="ck_finance_app_users_failed_attempts_nonneg",
        ),
        CheckConstraint(
            "theme_preference IN ('light', 'dark')",
            name="ck_finance_app_users_theme_preference",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_blocked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    theme_preference: Mapped[str] = mapped_column(
        String(16), nullable=False, default="light", server_default=text("'light'")
    )
    avatar_storage_key: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    active_workspace_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        UniqueConstraint(
            "refresh_token_hash", name="uq_finance_user_sessions_refresh_hash"
        ),
        Index("ix_finance_user_sessions_user_id", "user_id"),
        Index("ix_finance_user_sessions_expires_at", "expires_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    csrf_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["AppUser"] = relationship(back_populates="sessions")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "char_length(sha256) = 64", name="ck_finance_documents_sha256_len"
        ),
        CheckConstraint("size_bytes >= 0", name="ck_finance_documents_size_nonneg"),
        CheckConstraint(
            "status IN ('uploaded', 'processing', 'extracted', 'needs_review', 'processed', 'confirmed', 'failed')",
            name="ck_finance_documents_status",
        ),
        CheckConstraint(
            "processing_duration_ms IS NULL OR processing_duration_ms >= 0",
            name="ck_finance_documents_duration_nonneg",
        ),
        Index("ix_finance_documents_sha256", "sha256"),
        Index("ix_finance_documents_status", "status"),
        Index("ix_finance_documents_uploaded_by", "uploaded_by"),
        Index("ix_finance_documents_created_at", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    original_filename: Mapped[str] = mapped_column(String(320), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="uploaded", server_default="uploaded"
    )
    uploaded_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    processing_duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    uploader: Mapped["AppUser | None"] = relationship(
        foreign_keys=[uploaded_by]
    )
    receipt: Mapped["PixReceipt | None"] = relationship(
        back_populates="document",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PixReceipt(Base):
    __tablename__ = "pix_receipts"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_finance_pix_receipts_document_id"),
        CheckConstraint(
            "review_status IN ('pending_review', 'confirmed', 'rejected', 'possible_duplicate')",
            name="ck_finance_pix_receipts_review_status",
        ),
        CheckConstraint(
            "amount IS NULL OR amount >= 0",
            name="ck_finance_pix_receipts_amount_nonneg",
        ),
        Index("ix_finance_pix_receipts_transaction_id", "transaction_id"),
        Index("ix_finance_pix_receipts_end_to_end_id", "end_to_end_id"),
        Index("ix_finance_pix_receipts_occurred_at", "occurred_at"),
        Index("ix_finance_pix_receipts_review_status", "review_status"),
        Index(
            "ix_finance_pix_receipts_duplicate_of_receipt_id",
            "duplicate_of_receipt_id",
        ),
        Index("ix_finance_pix_receipts_confirmed_by", "confirmed_by"),
        Index(
            "uq_finance_pix_receipts_confirmed_transaction",
            "transaction_id",
            unique=True,
            postgresql_where=text(
                "review_status = 'confirmed' AND duplicate_of_receipt_id IS NULL AND transaction_id IS NOT NULL"
            ),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    payer_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    receiver_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    financial_institution: Mapped[str | None] = mapped_column(
        String(160), nullable=True
    )
    transaction_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    end_to_end_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_confidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    extraction_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending_review",
        server_default="pending_review",
    )
    duplicate_of_receipt_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.pix_receipts.id", ondelete="SET NULL"),
        nullable=True,
    )
    duplicate_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    document: Mapped["Document"] = relationship(back_populates="receipt")
    confirmer: Mapped["AppUser | None"] = relationship(
        foreign_keys=[confirmed_by]
    )
    duplicate_of: Mapped["PixReceipt | None"] = relationship(
        remote_side="PixReceipt.id",
        foreign_keys=[duplicate_of_receipt_id],
    )
    history_entries: Mapped[list["ReceiptHistory"]] = relationship(
        back_populates="receipt",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ReceiptHistory(Base):
    __tablename__ = "receipt_history"
    __table_args__ = (
        Index("ix_finance_receipt_history_receipt_id", "receipt_id"),
        Index("ix_finance_receipt_history_created_at", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    receipt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.pix_receipts.id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    receipt: Mapped["PixReceipt"] = relationship(back_populates="history_entries")
    actor: Mapped["AppUser | None"] = relationship(foreign_keys=[actor_user_id])


class Export(Base):
    __tablename__ = "exports"
    __table_args__ = (
        CheckConstraint("format IN ('csv', 'xlsx')", name="ck_finance_exports_format"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_finance_exports_status",
        ),
        Index("ix_finance_exports_requested_by", "requested_by"),
        Index("ix_finance_exports_status", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    filters: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    requested_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    requester: Mapped["AppUser | None"] = relationship(
        foreign_keys=[requested_by]
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_finance_audit_logs_actor_user_id", "actor_user_id"),
        Index("ix_finance_audit_logs_action", "action"),
        Index("ix_finance_audit_logs_created_at", "created_at"),
        Index("ix_finance_audit_logs_entity", "entity_type", "entity_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    workspace_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    result: Mapped[str] = mapped_column(
        String(20), nullable=False, default="success", server_default="success"
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    actor: Mapped["AppUser | None"] = relationship(foreign_keys=[actor_user_id])


class EmailVerificationCode(Base):
    __tablename__ = "email_verification_codes"
    __table_args__ = (
        Index("ix_finance_email_codes_user_id", "user_id"),
        Index("ix_finance_email_codes_expires_at", "expires_at"),
        Index("ix_finance_email_codes_created_at", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default=text("5")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["AppUser"] = relationship(foreign_keys=[user_id])


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        Index("ix_finance_password_resets_user_id", "user_id"),
        Index("ix_finance_password_resets_expires_at", "expires_at"),
        Index("ix_finance_password_resets_created_at", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["AppUser"] = relationship(foreign_keys=[user_id])


class FinancialEntry(Base):
    __tablename__ = "financial_entries"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_finance_financial_entries_document_id"),
        UniqueConstraint("receipt_id", name="uq_finance_financial_entries_receipt_id"),
        CheckConstraint(
            "movement_type IN ('pix_received', 'pix_sent')",
            name="ck_finance_financial_entries_movement_type",
        ),
        CheckConstraint(
            "export_status IN ('pending', 'exported', 'failed')",
            name="ck_finance_financial_entries_export_status",
        ),
        CheckConstraint(
            "amount >= 0",
            name="ck_finance_financial_entries_amount_nonneg",
        ),
        Index("ix_finance_financial_entries_user_id", "user_id"),
        Index("ix_finance_financial_entries_entry_date", "entry_date"),
        Index("ix_finance_financial_entries_movement_type", "movement_type"),
        Index("ix_finance_financial_entries_export_status", "export_status"),
        Index("ix_finance_financial_entries_institution", "financial_institution"),
        Index("ix_finance_financial_entries_transaction_id", "transaction_id"),
        Index("ix_finance_financial_entries_source_sha256", "source_sha256"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    receipt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.pix_receipts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    export_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.exports.id", ondelete="SET NULL"),
        nullable=True,
    )
    movement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    entry_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    entry_time: Mapped[str | None] = mapped_column(String(12), nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payer_name: Mapped[str] = mapped_column(String(240), nullable=False)
    receiver_name: Mapped[str] = mapped_column(String(240), nullable=False)
    financial_institution: Mapped[str] = mapped_column(String(160), nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(160), nullable=False)
    end_to_end_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_filename: Mapped[str] = mapped_column(String(320), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    excel_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    export_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", server_default="pending"
    )
    exported_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    export_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    locale: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pt-BR", server_default="pt-BR"
    )
    created_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    document: Mapped["Document"] = relationship(foreign_keys=[document_id])
    receipt: Mapped["PixReceipt"] = relationship(foreign_keys=[receipt_id])
    owner: Mapped["AppUser"] = relationship(foreign_keys=[user_id])
    creator: Mapped["AppUser | None"] = relationship(foreign_keys=[created_by])
    export_record: Mapped["Export | None"] = relationship(foreign_keys=[export_id])


class Debt(Base):
    __tablename__ = "debts"
    __table_args__ = (
        CheckConstraint(
            "frequency IN ('weekly', 'biweekly', 'monthly', 'bimonthly', 'quarterly', 'semiannual', 'annual', 'custom')",
            name="ck_finance_debts_frequency",
        ),
        CheckConstraint(
            "status IN ('active', 'completed', 'cancelled')",
            name="ck_finance_debts_status",
        ),
        CheckConstraint(
            "installment_amount >= 0 AND total_amount >= 0",
            name="ck_finance_debts_amounts_nonneg",
        ),
        CheckConstraint(
            "total_installments >= 1 AND total_installments <= 360",
            name="ck_finance_debts_total_installments_range",
        ),
        CheckConstraint(
            "custom_interval_days IS NULL OR (custom_interval_days >= 1 AND custom_interval_days <= 3650)",
            name="ck_finance_debts_custom_interval_range",
        ),
        Index("ix_finance_debts_user_id", "user_id"),
        Index("ix_finance_debts_status", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_due_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    installment_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_installments: Mapped[int] = mapped_column(Integer, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    frequency: Mapped[str] = mapped_column(String(24), nullable=False)
    custom_interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", server_default="active"
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner: Mapped["AppUser"] = relationship(foreign_keys=[user_id])
    installments: Mapped[list["DebtInstallment"]] = relationship(
        back_populates="debt",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DebtInstallment.installment_number",
    )


class DebtInstallment(Base):
    __tablename__ = "debt_installments"
    __table_args__ = (
        UniqueConstraint(
            "debt_id",
            "installment_number",
            name="uq_finance_debt_installments_debt_number",
        ),
        CheckConstraint(
            "status IN ('pending', 'paid', 'overdue', 'cancelled')",
            name="ck_finance_debt_installments_status",
        ),
        CheckConstraint(
            "amount >= 0 AND (paid_amount IS NULL OR paid_amount >= 0)",
            name="ck_finance_debt_installments_amount_nonneg",
        ),
        CheckConstraint(
            "reference_month >= 1 AND reference_month <= 12",
            name="ck_finance_debt_installments_month_range",
        ),
        Index("ix_finance_debt_installments_user_id", "user_id"),
        Index("ix_finance_debt_installments_due_date", "due_date"),
        Index("ix_finance_debt_installments_status", "status"),
        Index(
            "ix_finance_debt_installments_user_period",
            "user_id",
            "reference_year",
            "reference_month",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    debt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.debts.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    installment_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total_installments: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date_cls] = mapped_column(Date, nullable=False)
    reference_year: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_month: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", server_default="pending"
    )
    paid_date: Mapped[date_cls | None] = mapped_column(Date, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    paid_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    was_overdue: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    debt: Mapped["Debt"] = relationship(back_populates="installments")
    owner: Mapped["AppUser"] = relationship(foreign_keys=[user_id])
    payer_user: Mapped["AppUser | None"] = relationship(foreign_keys=[paid_by])


class DebtHistory(Base):
    __tablename__ = "debt_history"
    __table_args__ = (
        Index("ix_finance_debt_history_debt_id", "debt_id"),
        Index("ix_finance_debt_history_created_at", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    debt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.debts.id", ondelete="CASCADE"),
        nullable=False,
    )
    installment_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.debt_installments.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    actor: Mapped["AppUser | None"] = relationship(foreign_keys=[actor_user_id])


class MonthlySpreadsheet(Base):
    __tablename__ = "monthly_spreadsheets"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "year",
            "month",
            name="uq_finance_monthly_spreadsheets_ws_period",
        ),
        CheckConstraint(
            "month >= 1 AND month <= 12 AND year >= 1990 AND year <= 2100",
            name="ck_finance_monthly_spreadsheets_period",
        ),
        CheckConstraint(
            "status IN ('processing', 'ready', 'failed')",
            name="ck_finance_monthly_spreadsheets_status",
        ),
        Index("ix_finance_monthly_spreadsheets_user_period", "user_id", "year", "month"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="RESTRICT"),
        nullable=False,
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    locale: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pt-BR", server_default="pt-BR"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ready", server_default="ready"
    )
    pix_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    installments_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner: Mapped["AppUser"] = relationship(foreign_keys=[user_id])


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(
            "type IN ('personal', 'business')",
            name="ck_finance_workspaces_type",
        ),
        Index("ix_finance_workspaces_owner_user_id", "owner_user_id"),
        Index(
            "uq_finance_workspaces_personal_owner",
            "owner_user_id",
            unique=True,
            postgresql_where=text("type = 'personal'"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    owner_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    owner: Mapped["AppUser"] = relationship(foreign_keys=[owner_user_id])
    members: Mapped[list["WorkspaceMember"]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_finance_workspace_members_ws_user",
        ),
        CheckConstraint(
            "role IN ('owner', 'member')",
            name="ck_finance_workspace_members_role",
        ),
        Index("ix_finance_workspace_members_user_active", "user_id", "removed_at"),
        Index(
            "ix_finance_workspace_members_workspace_active",
            "workspace_id",
            "removed_at",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    removed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    workspace: Mapped["Workspace"] = relationship(
        back_populates="members", foreign_keys=[workspace_id]
    )
    user: Mapped["AppUser"] = relationship(foreign_keys=[user_id])


class WorkspaceInvitation(Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (
        UniqueConstraint(
            "token_hash",
            name="uq_finance_workspace_invitations_token_hash",
        ),
        CheckConstraint(
            "invite_type IN ('email', 'code')",
            name="ck_finance_workspace_invitations_type",
        ),
        CheckConstraint(
            "max_uses >= 1 AND use_count >= 0",
            name="ck_finance_workspace_invitations_uses",
        ),
        Index("ix_finance_workspace_invitations_workspace_id", "workspace_id"),
        Index("ix_finance_workspace_invitations_email", "invited_email"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    invite_type: Mapped[str] = mapped_column(String(16), nullable=False)
    invited_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_hint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    max_uses: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    use_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    accepted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("finance.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    workspace: Mapped["Workspace"] = relationship(foreign_keys=[workspace_id])
    creator: Mapped["AppUser | None"] = relationship(foreign_keys=[created_by_user_id])
