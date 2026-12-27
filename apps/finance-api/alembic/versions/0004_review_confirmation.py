"""review confirmation status and document date index

Revision ID: 0004_review_confirmation
Revises: 0003_accounts
Create Date: 2026-12-25
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_review_confirmation"
down_revision = "0003_accounts"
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
        "status IN ('uploaded', 'processing', 'extracted', 'needs_review', 'processed', 'confirmed', 'failed')",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_documents_created_at",
        "documents",
        ["created_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_finance_documents_created_at", table_name="documents", schema=SCHEMA
    )
    op.drop_constraint(
        "ck_finance_documents_status", "documents", schema=SCHEMA, type_="check"
    )
    # Mantém o histórico reversível sem perder registros: confirmados retornam
    # ao status legado 'processed' antes de restaurar o check anterior.
    op.execute(
        "UPDATE finance.documents SET status = 'processed' WHERE status = 'confirmed'"
    )
    op.create_check_constraint(
        "ck_finance_documents_status",
        "documents",
        "status IN ('uploaded', 'processing', 'extracted', 'needs_review', 'processed', 'failed')",
        schema=SCHEMA,
    )
