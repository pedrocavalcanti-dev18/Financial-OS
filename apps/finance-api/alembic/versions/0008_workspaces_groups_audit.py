"""workspaces, workspace_members, workspace_invitations, soft-delete and immutable audit_logs (Ordem 033)

Revision ID: 0008_workspaces_groups_audit
Revises: 0007_user_preferences_avatar
Create Date: 2026-12-27
"""
from __future__ import annotations

from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_workspaces_groups_audit"
down_revision = "0007_user_preferences_avatar"
branch_labels = None
depends_on = None

SCHEMA = "finance"


def upgrade() -> None:
    # 1. Novas tabelas: workspaces, workspace_members, workspace_invitations
    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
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
        sa.CheckConstraint(
            "type IN ('personal', 'business')",
            name="ck_finance_workspaces_type",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_workspaces_owner_user_id",
        "workspaces",
        ["owner_user_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "uq_finance_workspaces_personal_owner",
        "workspaces",
        ["owner_user_id"],
        unique=True,
        postgresql_where=sa.text("type = 'personal'"),
        schema=SCHEMA,
    )

    op.create_table(
        "workspace_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_finance_workspace_members_ws_user",
        ),
        sa.CheckConstraint(
            "role IN ('owner', 'member')",
            name="ck_finance_workspace_members_role",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_workspace_members_user_active",
        "workspace_members",
        ["user_id", "removed_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_workspace_members_workspace_active",
        "workspace_members",
        ["workspace_id", "removed_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "workspace_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("invite_type", sa.String(length=16), nullable=False),
        sa.Column("invited_email", sa.String(length=320), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("code_hint", sa.String(length=16), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "max_uses",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "use_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "accepted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "token_hash",
            name="uq_finance_workspace_invitations_token_hash",
        ),
        sa.CheckConstraint(
            "invite_type IN ('email', 'code')",
            name="ck_finance_workspace_invitations_type",
        ),
        sa.CheckConstraint(
            "max_uses >= 1 AND use_count >= 0",
            name="ck_finance_workspace_invitations_uses",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_workspace_invitations_workspace_id",
        "workspace_invitations",
        ["workspace_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_workspace_invitations_email",
        "workspace_invitations",
        ["invited_email"],
        schema=SCHEMA,
    )

    # 2. Colunas aditivas (não destrutivas) nas tabelas existentes
    op.add_column(
        "app_users",
        sa.Column(
            "active_workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        schema=SCHEMA,
    )

    for tbl in (
        "documents",
        "pix_receipts",
        "financial_entries",
        "debts",
        "debt_installments",
        "debt_history",
        "monthly_spreadsheets",
        "exports",
    ):
        op.add_column(
            tbl,
            sa.Column(
                "workspace_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            schema=SCHEMA,
        )
        op.create_index(
            f"ix_finance_{tbl}_workspace_id",
            tbl,
            ["workspace_id"],
            schema=SCHEMA,
        )

    # Exclusão lógica para comprovantes, lançamentos e dívidas
    for tbl in ("documents", "financial_entries", "debts"):
        op.add_column(
            tbl,
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            schema=SCHEMA,
        )
        op.add_column(
            tbl,
            sa.Column(
                "deleted_by_user_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey(f"{SCHEMA}.app_users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            schema=SCHEMA,
        )

    # Enriquecimento da tabela de auditoria (workspace, actor_name, result)
    op.add_column(
        "audit_logs",
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "audit_logs",
        sa.Column("actor_name", sa.String(length=160), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "audit_logs",
        sa.Column(
            "result",
            sa.String(length=20),
            nullable=False,
            server_default="success",
        ),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_finance_audit_logs_result",
        "audit_logs",
        "result IN ('success', 'failure')",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_audit_logs_workspace_created",
        "audit_logs",
        ["workspace_id", "created_at"],
        schema=SCHEMA,
    )

    # 3. Migração transacional dos dados existentes (preservando 100% dos registros)
    bind = op.get_bind()
    users = bind.execute(
        sa.text(f"SELECT id, name FROM {SCHEMA}.app_users ORDER BY created_at ASC")
    ).fetchall()

    user_ws_map: dict[str, str] = {}
    for user_id, _name in users:
        ws_id = uuid4()
        member_id = uuid4()
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.workspaces (id, name, type, owner_user_id, settings)
                VALUES (:ws_id, :name, 'personal', :owner_id, '{{}}'::jsonb)
                """
            ),
            {
                "ws_id": ws_id,
                "name": "Meu espaço pessoal",
                "owner_id": user_id,
            },
        )
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.workspace_members (id, workspace_id, user_id, role)
                VALUES (:member_id, :ws_id, :user_id, 'owner')
                """
            ),
            {"member_id": member_id, "ws_id": ws_id, "user_id": user_id},
        )
        bind.execute(
            sa.text(
                f"UPDATE {SCHEMA}.app_users SET active_workspace_id = :ws_id WHERE id = :user_id"
            ),
            {"ws_id": ws_id, "user_id": user_id},
        )
        user_ws_map[str(user_id)] = str(ws_id)

    # Backfill workspace_id nas tabelas financeiras a partir do proprietário original
    bind.execute(
        sa.text(
            f"""
            UPDATE {SCHEMA}.documents d
            SET workspace_id = w.id
            FROM {SCHEMA}.workspaces w
            WHERE w.owner_user_id = d.uploaded_by AND w.type = 'personal'
              AND d.workspace_id IS NULL
            """
        )
    )
    bind.execute(
        sa.text(
            f"""
            UPDATE {SCHEMA}.pix_receipts p
            SET workspace_id = d.workspace_id
            FROM {SCHEMA}.documents d
            WHERE p.document_id = d.id AND p.workspace_id IS NULL
            """
        )
    )
    for tbl in (
        "financial_entries",
        "debts",
        "debt_installments",
        "debt_history",
        "monthly_spreadsheets",
    ):
        bind.execute(
            sa.text(
                f"""
                UPDATE {SCHEMA}.{tbl} t
                SET workspace_id = w.id
                FROM {SCHEMA}.workspaces w
                WHERE w.owner_user_id = t.user_id AND w.type = 'personal'
                  AND t.workspace_id IS NULL
                """
            )
        )
    bind.execute(
        sa.text(
            f"""
            UPDATE {SCHEMA}.exports e
            SET workspace_id = w.id
            FROM {SCHEMA}.workspaces w
            WHERE w.owner_user_id = e.requested_by AND w.type = 'personal'
              AND e.workspace_id IS NULL
            """
        )
    )
    bind.execute(
        sa.text(
            f"""
            UPDATE {SCHEMA}.audit_logs a
            SET workspace_id = w.id,
                actor_name = u.name
            FROM {SCHEMA}.app_users u
            JOIN {SCHEMA}.workspaces w
              ON w.owner_user_id = u.id AND w.type = 'personal'
            WHERE a.actor_user_id = u.id AND a.workspace_id IS NULL
            """
        )
    )

    # Verificação de integridade: interromper se houver registros órfãos ambíguos
    for tbl in (
        "documents",
        "pix_receipts",
        "financial_entries",
        "debts",
        "debt_installments",
        "debt_history",
        "monthly_spreadsheets",
    ):
        orphans = bind.execute(
            sa.text(f"SELECT count(*) FROM {SCHEMA}.{tbl} WHERE workspace_id IS NULL")
        ).scalar_one()
        if orphans and int(orphans) > 0:
            raise RuntimeError(
                f"Migração interrompida: {orphans} registro(s) órfão(s) sem workspace_id em {SCHEMA}.{tbl}"
            )
        op.alter_column(tbl, "workspace_id", nullable=False, schema=SCHEMA)

    # Atualiza unicidade de planilhas mensais para (workspace_id, year, month)
    op.drop_constraint(
        "uq_finance_monthly_spreadsheets_user_period",
        "monthly_spreadsheets",
        type_="unique",
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_finance_monthly_spreadsheets_ws_period",
        "monthly_spreadsheets",
        ["workspace_id", "year", "month"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_finance_monthly_spreadsheets_ws_period",
        "monthly_spreadsheets",
        ["workspace_id", "year", "month"],
        schema=SCHEMA,
    )

    # 4. Trigger PostgreSQL de imutabilidade em finance.audit_logs (bloqueia UPDATE e DELETE)
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {SCHEMA}.fn_finance_audit_logs_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'finance.audit_logs is immutable: % not allowed', TG_OP;
        END;
        $$;
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_finance_audit_logs_immutable
        BEFORE UPDATE OR DELETE ON {SCHEMA}.audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION {SCHEMA}.fn_finance_audit_logs_immutable();
        """
    )


def downgrade() -> None:
    op.execute(
        f"DROP TRIGGER IF EXISTS trg_finance_audit_logs_immutable ON {SCHEMA}.audit_logs;"
    )
    op.execute(
        f"DROP FUNCTION IF EXISTS {SCHEMA}.fn_finance_audit_logs_immutable();"
    )

    op.drop_index(
        "ix_finance_monthly_spreadsheets_ws_period",
        table_name="monthly_spreadsheets",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "uq_finance_monthly_spreadsheets_ws_period",
        "monthly_spreadsheets",
        type_="unique",
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_finance_monthly_spreadsheets_user_period",
        "monthly_spreadsheets",
        ["user_id", "year", "month"],
        schema=SCHEMA,
    )

    op.drop_index(
        "ix_finance_audit_logs_workspace_created",
        table_name="audit_logs",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "ck_finance_audit_logs_result",
        "audit_logs",
        type_="check",
        schema=SCHEMA,
    )
    op.drop_column("audit_logs", "result", schema=SCHEMA)
    op.drop_column("audit_logs", "actor_name", schema=SCHEMA)
    op.drop_column("audit_logs", "workspace_id", schema=SCHEMA)

    for tbl in ("debts", "financial_entries", "documents"):
        op.drop_column(tbl, "deleted_by_user_id", schema=SCHEMA)
        op.drop_column(tbl, "deleted_at", schema=SCHEMA)

    for tbl in (
        "exports",
        "monthly_spreadsheets",
        "debt_history",
        "debt_installments",
        "debts",
        "financial_entries",
        "pix_receipts",
        "documents",
    ):
        op.drop_index(f"ix_finance_{tbl}_workspace_id", table_name=tbl, schema=SCHEMA)
        op.drop_column(tbl, "workspace_id", schema=SCHEMA)

    op.drop_column("app_users", "active_workspace_id", schema=SCHEMA)

    op.drop_table("workspace_invitations", schema=SCHEMA)
    op.drop_table("workspace_members", schema=SCHEMA)
    op.drop_table("workspaces", schema=SCHEMA)
