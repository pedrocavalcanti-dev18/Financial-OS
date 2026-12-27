"""ocr extraction document status/duration

Revision ID: 0002_ocr_documents
Revises: 0001_finance_foundation
Create Date: 2026-12-25
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_ocr_documents"
down_revision = "0001_finance_foundation"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.drop_constraint(
        "ck_finance_documents_status", "documents", schema=SCHEMA, type_="check"
    )
    op.create_check_constraint(
        "ck_finance_documents_status",
        "documents",
        "status IN ('uploaded', 'processing', 'extracted', 'needs_review', 'processed', 'failed')",
        schema=SCHEMA,
    )
    op.add_column(
        "documents",
        sa.Column("processing_duration_ms", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_finance_documents_duration_nonneg",
        "documents",
        "processing_duration_ms IS NULL OR processing_duration_ms >= 0",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_finance_documents_duration_nonneg",
        "documents",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_column("documents", "processing_duration_ms", schema=SCHEMA)
    op.drop_constraint(
        "ck_finance_documents_status", "documents", schema=SCHEMA, type_="check"
    )
    op.create_check_constraint(
        "ck_finance_documents_status",
        "documents",
        "status IN ('uploaded', 'processing', 'needs_review', 'processed', 'failed')",
        schema=SCHEMA,
    )
