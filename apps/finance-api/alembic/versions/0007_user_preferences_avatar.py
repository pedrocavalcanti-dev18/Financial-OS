"""user theme_preference and avatar_storage_key (Ordem 011)

Revision ID: 0007_user_preferences_avatar
Revises: 0006_debts_monthly_sheets
Create Date: 2026-12-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_user_preferences_avatar"
down_revision = "0006_debts_monthly_sheets"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.add_column(
        "app_users",
        sa.Column(
            "theme_preference",
            sa.String(length=16),
            nullable=False,
            server_default="light",
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "app_users",
        sa.Column("avatar_storage_key", sa.String(length=512), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_finance_app_users_theme_preference",
        "app_users",
        "theme_preference IN ('light', 'dark')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_finance_app_users_theme_preference",
        "app_users",
        type_="check",
        schema=SCHEMA,
    )
    op.drop_column("app_users", "avatar_storage_key", schema=SCHEMA)
    op.drop_column("app_users", "theme_preference", schema=SCHEMA)
