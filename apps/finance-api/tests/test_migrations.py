from __future__ import annotations

from sqlalchemy import create_engine, inspect, text

from app.core.config import get_settings


def test_finance_schema_tables_columns_indexes_and_legacy_preserved() -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        inspector = inspect(engine)
        schemas = inspector.get_schema_names()
        assert settings.db_schema in schemas
        assert "public" in schemas

        finance_tables = set(inspector.get_table_names(schema="finance"))
        required = {
            "app_users",
            "user_sessions",
            "documents",
            "pix_receipts",
            "receipt_history",
            "exports",
            "financial_entries",
            "debts",
            "debt_installments",
            "debt_history",
            "monthly_spreadsheets",
            "audit_logs",
            "email_verification_codes",
            "password_reset_tokens",
        }
        assert required.issubset(finance_tables), (
            f"Tabelas ausentes no schema finance: {required - finance_tables}"
        )
        assert "alembic_version" in finance_tables

        expected_columns = {
            "app_users": {"email", "password_hash", "role", "is_active", "created_at", "updated_at", "email_verified_at", "is_blocked", "failed_login_attempts", "locked_until"},
            "user_sessions": {"user_id", "refresh_token_hash", "csrf_token_hash", "expires_at", "revoked_at"},
            "email_verification_codes": {"user_id", "code_hash", "expires_at", "used_at", "attempts", "max_attempts", "created_at"},
            "password_reset_tokens": {"user_id", "token_hash", "expires_at", "used_at", "created_at"},
            "documents": {"original_filename", "storage_key", "sha256", "mime_type", "size_bytes", "status", "uploaded_by", "processed_at", "processing_duration_ms"},
            "pix_receipts": {"document_id", "occurred_at", "amount", "payer_name", "receiver_name", "financial_institution", "transaction_id", "end_to_end_id", "description", "review_status", "duplicate_of_receipt_id", "confirmed_by", "confirmed_at", "processed_at"},
            "receipt_history": {"receipt_id", "action", "actor_user_id", "before_data", "after_data", "created_at"},
            "exports": {"format", "filters", "storage_key", "status", "requested_by", "completed_at"},
            "financial_entries": {"document_id", "receipt_id", "user_id", "export_id", "movement_type", "entry_date", "amount", "payer_name", "receiver_name", "financial_institution", "transaction_id", "end_to_end_id", "source_filename", "source_sha256", "export_status", "exported_at"},
            "debts": {"user_id", "name", "first_due_date", "installment_amount", "total_installments", "total_amount", "frequency", "status"},
            "debt_installments": {"debt_id", "user_id", "installment_number", "total_installments", "due_date", "reference_year", "reference_month", "amount", "status", "paid_date", "paid_at", "was_overdue"},
            "debt_history": {"debt_id", "user_id", "action", "before_data", "after_data"},
            "monthly_spreadsheets": {"user_id", "year", "month", "storage_key", "status", "pix_count", "installments_count", "last_generated_at"},
            "audit_logs": {"actor_user_id", "actor_email", "action", "entity_type", "entity_id", "metadata", "created_at"},
        }
        for table, columns in expected_columns.items():
            actual = {col["name"] for col in inspector.get_columns(table, schema="finance")}
            assert columns.issubset(actual), (
                f"Colunas ausentes em finance.{table}: {columns - actual}"
            )

        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM finance.alembic_version")
            ).scalar_one()
            assert version == "0007_user_preferences_avatar"

            indexes = {
                row[0]: row[1]
                for row in connection.execute(
                    text(
                        "SELECT indexname, indexdef FROM pg_indexes "
                        "WHERE schemaname = 'finance'"
                    )
                ).all()
            }
            for index_name in (
                "ix_finance_documents_sha256",
                "ix_finance_documents_created_at",
                "ix_finance_pix_receipts_transaction_id",
                "ix_finance_pix_receipts_review_status",
                "ix_finance_audit_logs_action",
            ):
                assert index_name in indexes, f"Índice ausente: {index_name}"
            assert "uq_finance_pix_receipts_confirmed_transaction" in indexes
            assert "WHERE" in indexes[
                "uq_finance_pix_receipts_confirmed_transaction"
            ].upper()

            checks = {
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT conname FROM pg_constraint "
                        "WHERE connamespace = 'finance'::regnamespace AND contype = 'c'"
                    )
                ).all()
            }
            for check in (
                "ck_finance_app_users_role",
                "ck_finance_app_users_failed_attempts_nonneg",
                "ck_finance_documents_status",
                "ck_finance_documents_duration_nonneg",
                "ck_finance_pix_receipts_review_status",
                "ck_finance_exports_format",
            ):
                assert check in checks, f"Check ausente: {check}"
            doc_status_def = connection.execute(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'ck_finance_documents_status' "
                    "AND connamespace = 'finance'::regnamespace"
                )
            ).scalar_one()
            assert "'confirmed'" in doc_status_def

            # Legado em public deve permanecer intacto (contagens da auditoria da Ordem 004).
            legacy_counts = {
                "agents": connection.execute(
                    text("SELECT count(*) FROM public.agents")
                ).scalar_one(),
                "tasks": connection.execute(
                    text("SELECT count(*) FROM public.tasks")
                ).scalar_one(),
                "task_executions": connection.execute(
                    text("SELECT count(*) FROM public.task_executions")
                ).scalar_one(),
                "users": connection.execute(
                    text("SELECT count(*) FROM public.users")
                ).scalar_one(),
                "schema_migrations": connection.execute(
                    text("SELECT count(*) FROM public.schema_migrations")
                ).scalar_one(),
            }
            assert legacy_counts == {
                "agents": 15,
                "tasks": 2,
                "task_executions": 1,
                "users": 1,
                "schema_migrations": 3,
            }

            public_tables = {
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
                    )
                ).all()
            }
            assert {
                "agents",
                "tasks",
                "task_executions",
                "agent_history",
                "agent_instruction_versions",
                "agent_memories",
                "agent_messages",
                "approvals",
                "model_routes",
                "audit_logs",
                "users",
                "schema_migrations",
            }.issubset(public_tables)
    finally:
        engine.dispose()
