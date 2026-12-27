"""debts, installments, debt history, and monthly spreadsheets (Ordem 007)

Revision ID: 0006_debts_monthly_sheets
Revises: 0005_financial_entries
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_debts_monthly_sheets"
down_revision = "0005_financial_entries"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.create_table(
        "debts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("first_due_date", sa.Date(), nullable=False),
        sa.Column("installment_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_installments", sa.Integer(), nullable=False),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("frequency", sa.String(24), nullable=False),
        sa.Column("custom_interval_days", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "frequency IN ('weekly', 'biweekly', 'monthly', 'bimonthly', 'quarterly', 'semiannual', 'annual', 'custom')",
            name="ck_finance_debts_frequency",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'completed', 'cancelled')",
            name="ck_finance_debts_status",
        ),
        sa.CheckConstraint(
            "installment_amount >= 0 AND total_amount >= 0",
            name="ck_finance_debts_amounts_nonneg",
        ),
        sa.CheckConstraint(
            "total_installments >= 1 AND total_installments <= 360",
            name="ck_finance_debts_total_installments_range",
        ),
        sa.CheckConstraint(
            "custom_interval_days IS NULL OR (custom_interval_days >= 1 AND custom_interval_days <= 3650)",
            name="ck_finance_debts_custom_interval_range",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_debts_user_id", "debts", ["user_id"], schema=SCHEMA)
    op.create_index("ix_finance_debts_status", "debts", ["status"], schema=SCHEMA)

    op.create_table(
        "debt_installments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "debt_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.debts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("installment_number", sa.Integer(), nullable=False),
        sa.Column("total_installments", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("reference_year", sa.Integer(), nullable=False),
        sa.Column("reference_month", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("paid_date", sa.Date(), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column(
            "paid_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "was_overdue",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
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
            "debt_id",
            "installment_number",
            name="uq_finance_debt_installments_debt_number",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'paid', 'overdue', 'cancelled')",
            name="ck_finance_debt_installments_status",
        ),
        sa.CheckConstraint(
            "amount >= 0 AND (paid_amount IS NULL OR paid_amount >= 0)",
            name="ck_finance_debt_installments_amount_nonneg",
        ),
        sa.CheckConstraint(
            "reference_month >= 1 AND reference_month <= 12",
            name="ck_finance_debt_installments_month_range",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_installments_user_id",
        "debt_installments",
        ["user_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_installments_due_date",
        "debt_installments",
        ["due_date"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_installments_status",
        "debt_installments",
        ["status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_installments_user_period",
        "debt_installments",
        ["user_id", "reference_year", "reference_month"],
        schema=SCHEMA,
    )

    op.create_table(
        "debt_history",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "debt_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.debts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "installment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.debt_installments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("before_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_history_debt_id",
        "debt_history",
        ["debt_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_debt_history_created_at",
        "debt_history",
        ["created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "monthly_spreadsheets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("finance.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("locale", sa.String(20), nullable=False, server_default="pt-BR"),
        sa.Column("status", sa.String(24), nullable=False, server_default="ready"),
        sa.Column("pix_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("installments_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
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
            "user_id",
            "year",
            "month",
            name="uq_finance_monthly_spreadsheets_user_period",
        ),
        sa.CheckConstraint(
            "month >= 1 AND month <= 12 AND year >= 1990 AND year <= 2100",
            name="ck_finance_monthly_spreadsheets_period",
        ),
        sa.CheckConstraint(
            "status IN ('processing', 'ready', 'failed')",
            name="ck_finance_monthly_spreadsheets_status",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_monthly_spreadsheets_user_period",
        "monthly_spreadsheets",
        ["user_id", "year", "month"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_finance_monthly_spreadsheets_user_period",
        table_name="monthly_spreadsheets",
        schema=SCHEMA,
    )
    op.drop_table("monthly_spreadsheets", schema=SCHEMA)

    op.drop_index(
        "ix_finance_debt_history_created_at",
        table_name="debt_history",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_debt_history_debt_id",
        table_name="debt_history",
        schema=SCHEMA,
    )
    op.drop_table("debt_history", schema=SCHEMA)

    op.drop_index(
        "ix_finance_debt_installments_user_period",
        table_name="debt_installments",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_debt_installments_status",
        table_name="debt_installments",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_debt_installments_due_date",
        table_name="debt_installments",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_finance_debt_installments_user_id",
        table_name="debt_installments",
        schema=SCHEMA,
    )
    op.drop_table("debt_installments", schema=SCHEMA)

    op.drop_index("ix_finance_debts_status", table_name="debts", schema=SCHEMA)
    op.drop_index("ix_finance_debts_user_id", table_name="debts", schema=SCHEMA)
    op.drop_table("debts", schema=SCHEMA)
