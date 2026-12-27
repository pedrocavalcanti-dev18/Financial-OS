"""Escopa o índice único de transação confirmada em pix_receipts por workspace_id.

Revision ID: 0009_ws_receipt_uniques
Revises: 0008_workspaces_groups_audit
Create Date: 2026-12-27 10:15:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0009_ws_receipt_uniques"
down_revision = "0008_workspaces_groups_audit"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.drop_index(
        "uq_finance_pix_receipts_confirmed_transaction",
        table_name="pix_receipts",
        schema=SCHEMA,
    )
    op.create_index(
        "uq_finance_pix_receipts_confirmed_transaction",
        "pix_receipts",
        ["workspace_id", "transaction_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text(
            "review_status = 'confirmed' AND duplicate_of_receipt_id IS NULL AND transaction_id IS NOT NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_finance_pix_receipts_confirmed_transaction",
        table_name="pix_receipts",
        schema=SCHEMA,
    )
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
