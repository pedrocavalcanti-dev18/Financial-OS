"""finance foundation

Revision ID: 0001_finance_foundation
Revises:
Create Date: 2026-12-24
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_finance_foundation"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS finance")

    op.create_table(
        "app_users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_finance_app_users"),
        sa.UniqueConstraint("email", name="uq_finance_app_users_email"),
        sa.CheckConstraint("role IN ('admin', 'operator', 'viewer')", name="ck_finance_app_users_role"),
        schema=SCHEMA,
    )

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["finance.app_users.id"], name="fk_finance_user_sessions_user", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_user_sessions"),
        sa.UniqueConstraint("refresh_token_hash", name="uq_finance_user_sessions_refresh_hash"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_user_sessions_user_id", "user_sessions", ["user_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_user_sessions_expires_at", "user_sessions", ["expires_at"], unique=False, schema=SCHEMA)

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=320), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), server_default="uploaded", nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["uploaded_by"], ["finance.app_users.id"], name="fk_finance_documents_uploaded_by", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_documents"),
        sa.UniqueConstraint("storage_key", name="uq_finance_documents_storage_key"),
        sa.CheckConstraint("char_length(sha256) = 64", name="ck_finance_documents_sha256_len"),
        sa.CheckConstraint("size_bytes >= 0", name="ck_finance_documents_size_nonneg"),
        sa.CheckConstraint(
            "status IN ('uploaded', 'processing', 'needs_review', 'processed', 'failed')",
            name="ck_finance_documents_status",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_documents_sha256", "documents", ["sha256"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_documents_status", "documents", ["status"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_documents_uploaded_by", "documents", ["uploaded_by"], unique=False, schema=SCHEMA)

    op.create_table(
        "pix_receipts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("payer_name", sa.String(length=240), nullable=True),
        sa.Column("receiver_name", sa.String(length=240), nullable=True),
        sa.Column("financial_institution", sa.String(length=160), nullable=True),
        sa.Column("transaction_id", sa.String(length=160), nullable=True),
        sa.Column("end_to_end_id", sa.String(length=64), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("ocr_confidence", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("extraction_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("review_status", sa.String(length=24), server_default="pending_review", nullable=False),
        sa.Column("duplicate_of_receipt_id", sa.Uuid(), nullable=True),
        sa.Column("duplicate_reason", sa.Text(), nullable=True),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["finance.documents.id"], name="fk_finance_pix_receipts_document", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["duplicate_of_receipt_id"], ["finance.pix_receipts.id"], name="fk_finance_pix_receipts_duplicate_of", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["confirmed_by"], ["finance.app_users.id"], name="fk_finance_pix_receipts_confirmed_by", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_pix_receipts"),
        sa.UniqueConstraint("document_id", name="uq_finance_pix_receipts_document_id"),
        sa.CheckConstraint(
            "review_status IN ('pending_review', 'confirmed', 'rejected', 'possible_duplicate')",
            name="ck_finance_pix_receipts_review_status",
        ),
        sa.CheckConstraint("amount IS NULL OR amount >= 0", name="ck_finance_pix_receipts_amount_nonneg"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_pix_receipts_transaction_id", "pix_receipts", ["transaction_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_pix_receipts_end_to_end_id", "pix_receipts", ["end_to_end_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_pix_receipts_occurred_at", "pix_receipts", ["occurred_at"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_pix_receipts_review_status", "pix_receipts", ["review_status"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_pix_receipts_duplicate_of_receipt_id", "pix_receipts", ["duplicate_of_receipt_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_pix_receipts_confirmed_by", "pix_receipts", ["confirmed_by"], unique=False, schema=SCHEMA)
    op.create_index(
        "uq_finance_pix_receipts_confirmed_transaction",
        "pix_receipts",
        ["transaction_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text(
            "review_status = 'confirmed' AND duplicate_of_receipt_id IS NULL AND transaction_id IS NOT NULL"
        ),
    )

    op.create_table(
        "receipt_history",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("before_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["receipt_id"], ["finance.pix_receipts.id"], name="fk_finance_receipt_history_receipt", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["finance.app_users.id"], name="fk_finance_receipt_history_actor", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_receipt_history"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_receipt_history_receipt_id", "receipt_history", ["receipt_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_receipt_history_created_at", "receipt_history", ["created_at"], unique=False, schema=SCHEMA)

    op.create_table(
        "exports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["requested_by"], ["finance.app_users.id"], name="fk_finance_exports_requested_by", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_exports"),
        sa.CheckConstraint("format IN ('csv', 'xlsx')", name="ck_finance_exports_format"),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_finance_exports_status",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_exports_requested_by", "exports", ["requested_by"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_exports_status", "exports", ["status"], unique=False, schema=SCHEMA)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_email", sa.String(length=320), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=True),
        sa.Column("entity_id", sa.String(length=120), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["finance.app_users.id"], name="fk_finance_audit_logs_actor", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_finance_audit_logs"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_audit_logs_action", "audit_logs", ["action"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_audit_logs_created_at", "audit_logs", ["created_at"], unique=False, schema=SCHEMA)
    op.create_index("ix_finance_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"], unique=False, schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_finance_audit_logs_entity", table_name="audit_logs", schema=SCHEMA)
    op.drop_index("ix_finance_audit_logs_created_at", table_name="audit_logs", schema=SCHEMA)
    op.drop_index("ix_finance_audit_logs_action", table_name="audit_logs", schema=SCHEMA)
    op.drop_index("ix_finance_audit_logs_actor_user_id", table_name="audit_logs", schema=SCHEMA)
    op.drop_table("audit_logs", schema=SCHEMA)

    op.drop_index("ix_finance_exports_status", table_name="exports", schema=SCHEMA)
    op.drop_index("ix_finance_exports_requested_by", table_name="exports", schema=SCHEMA)
    op.drop_table("exports", schema=SCHEMA)

    op.drop_index("ix_finance_receipt_history_created_at", table_name="receipt_history", schema=SCHEMA)
    op.drop_index("ix_finance_receipt_history_receipt_id", table_name="receipt_history", schema=SCHEMA)
    op.drop_table("receipt_history", schema=SCHEMA)

    op.drop_index("uq_finance_pix_receipts_confirmed_transaction", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_confirmed_by", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_duplicate_of_receipt_id", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_review_status", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_occurred_at", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_end_to_end_id", table_name="pix_receipts", schema=SCHEMA)
    op.drop_index("ix_finance_pix_receipts_transaction_id", table_name="pix_receipts", schema=SCHEMA)
    op.drop_table("pix_receipts", schema=SCHEMA)

    op.drop_index("ix_finance_documents_uploaded_by", table_name="documents", schema=SCHEMA)
    op.drop_index("ix_finance_documents_status", table_name="documents", schema=SCHEMA)
    op.drop_index("ix_finance_documents_sha256", table_name="documents", schema=SCHEMA)
    op.drop_table("documents", schema=SCHEMA)

    op.drop_index("ix_finance_user_sessions_expires_at", table_name="user_sessions", schema=SCHEMA)
    op.drop_index("ix_finance_user_sessions_user_id", table_name="user_sessions", schema=SCHEMA)
    op.drop_table("user_sessions", schema=SCHEMA)

    op.drop_table("app_users", schema=SCHEMA)
