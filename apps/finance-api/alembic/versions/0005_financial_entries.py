"""financial entries table for Excel integration (Ordem 007)

Revision ID: 0005_financial_entries
Revises: 0004_review_confirmation
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_financial_entries"
down_revision = "0004_review_confirmation"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.create_table(
        "financial_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "receipt_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.pix_receipts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "export_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.exports.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("movement_type", sa.String(24), nullable=False),
        sa.Column("category", sa.String(80), nullable=True),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_time", sa.String(12), nullable=True),
        sa.Column("timezone", sa.String(20), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("payer_name", sa.String(240), nullable=False),
        sa.Column("receiver_name", sa.String(240), nullable=False),
        sa.Column("financial_institution", sa.String(160), nullable=False),
        sa.Column("transaction_id", sa.String(160), nullable=False),
        sa.Column("end_to_end_id", sa.String(64), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_filename", sa.String(320), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("excel_storage_key", sa.String(512), nullable=True),
        sa.Column(
            "export_status",
            sa.String(24),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("exported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("export_error", sa.Text(), nullable=True),
        sa.Column("locale", sa.String(20), nullable=False, server_default="pt-BR"),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "document_id", name="uq_finance_financial_entries_document_id"
        ),
        sa.UniqueConstraint(
            "receipt_id", name="uq_finance_financial_entries_receipt_id"
        ),
        sa.CheckConstraint(
            "movement_type IN ('pix_received', 'pix_sent')",
            name="ck_finance_financial_entries_movement_type",
        ),
        sa.CheckConstraint(
            "export_status IN ('pending', 'exported', 'failed')",
            name="ck_finance_financial_entries_export_status",
        ),
        sa.CheckConstraint(
            "amount >= 0",
            name="ck_finance_financial_entries_amount_nonneg",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_user_id",
        "financial_entries",
        ["user_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_entry_date",
        "financial_entries",
        ["entry_date"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_movement_type",
        "financial_entries",
        ["movement_type"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_export_status",
        "financial_entries",
        ["export_status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_institution",
        "financial_entries",
        ["financial_institution"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_transaction_id",
        "financial_entries",
        ["transaction_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_financial_entries_source_sha256",
        "financial_entries",
        ["source_sha256"],
        schema=SCHEMA,
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_finance_financial_entries_user_e2e "
        "ON finance.financial_entries (user_id, UPPER(end_to_end_id)) "
        "WHERE end_to_end_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS finance.uq_finance_financial_entries_user_e2e"
    )
    op.drop_index(
        "ix_finance_financial_entries_source_sha256",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_transaction_id",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_institution",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_export_status",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_movement_type",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_entry_date",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_financial_entries_user_id",
        table_name="financial_entries",
        schema=SCHEMA,
    )
    op.drop_table("financial_entries", schema=SCHEMA)
