"""accounts verification, reset tokens and session csrf

Revision ID: 0003_accounts
Revises: 0002_ocr_documents
Create Date: 2026-12-25
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_accounts"
down_revision = "0002_ocr_documents"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    op.add_column(
        "app_users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "app_users",
        sa.Column(
            "is_blocked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "app_users",
        sa.Column(
            "failed_login_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "app_users",
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_finance_app_users_failed_attempts_nonneg",
        "app_users",
        "failed_login_attempts >= 0",
        schema=SCHEMA,
    )
    # Preserva contas já ativas (ex.: administrador existente) como verificadas.
    op.execute(
        "UPDATE finance.app_users "
        "SET email_verified_at = created_at "
        "WHERE email_verified_at IS NULL AND is_active = true"
    )
    op.add_column(
        "user_sessions",
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=True),
        schema=SCHEMA,
    )

    op.create_table(
        "email_verification_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["finance.app_users.id"], name="fk_finance_email_codes_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_finance_email_codes"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_email_codes_user_id", "email_verification_codes", ["user_id"], schema=SCHEMA)
    op.create_index("ix_finance_email_codes_expires_at", "email_verification_codes", ["expires_at"], schema=SCHEMA)
    op.create_index("ix_finance_email_codes_created_at", "email_verification_codes", ["created_at"], schema=SCHEMA)

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["finance.app_users.id"], name="fk_finance_password_resets_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_finance_password_resets"),
        sa.UniqueConstraint("token_hash", name="uq_finance_password_resets_token_hash"),
        schema=SCHEMA,
    )
    op.create_index("ix_finance_password_resets_user_id", "password_reset_tokens", ["user_id"], schema=SCHEMA)
    op.create_index("ix_finance_password_resets_expires_at", "password_reset_tokens", ["expires_at"], schema=SCHEMA)
    op.create_index("ix_finance_password_resets_created_at", "password_reset_tokens", ["created_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_finance_password_resets_created_at", table_name="password_reset_tokens", schema=SCHEMA)
    op.drop_index("ix_finance_password_resets_expires_at", table_name="password_reset_tokens", schema=SCHEMA)
    op.drop_index("ix_finance_password_resets_user_id", table_name="password_reset_tokens", schema=SCHEMA)
    op.drop_table("password_reset_tokens", schema=SCHEMA)
    op.drop_index("ix_finance_email_codes_created_at", table_name="email_verification_codes", schema=SCHEMA)
    op.drop_index("ix_finance_email_codes_expires_at", table_name="email_verification_codes", schema=SCHEMA)
    op.drop_index("ix_finance_email_codes_user_id", table_name="email_verification_codes", schema=SCHEMA)
    op.drop_table("email_verification_codes", schema=SCHEMA)
    op.drop_column("user_sessions", "csrf_token_hash", schema=SCHEMA)
    op.drop_constraint("ck_finance_app_users_failed_attempts_nonneg", "app_users", schema=SCHEMA, type_="check")
    op.drop_column("app_users", "locked_until", schema=SCHEMA)
    op.drop_column("app_users", "failed_login_attempts", schema=SCHEMA)
    op.drop_column("app_users", "is_blocked", schema=SCHEMA)
    op.drop_column("app_users", "email_verified_at", schema=SCHEMA)
