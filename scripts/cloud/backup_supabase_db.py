"""Backup automatizado e seguro do schema `finance` no Supabase PostgreSQL.

Caracteristicas:
- Somente leitura no banco de producao (default_transaction_read_only=on).
- Nao exige Docker nem pg_dump nativo (usa psycopg direto; se pg_dump nativo
  estiver disponivel no PATH, tambem gera o dump binario .dump oficial).
- Compacta o backup SQL em .sql.gz e gera relatorio de integridade (.json)
  com contagens, somas financeiras e inventario dos buckets do Supabase Storage.
- Nunca exibe senhas, chaves ou URLs com credenciais no console/logs.
- Aplica politica de retencao automatica (padrao: mantem os ultimos 30 backups).

Uso:
  apps\\finance-api\\.venv\\Scripts\\python.exe scripts/cloud/backup_supabase_db.py
  apps\\finance-api\\.venv\\Scripts\\python.exe scripts/cloud/backup_supabase_db.py --keep 30
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib import request as urllib_request
from uuid import UUID

import psycopg
from psycopg import sql

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = REPO_ROOT / ".env.cloud"
DEFAULT_OUT_DIR = REPO_ROOT / "backups" / "supabase"

# Ordem respeitando Foreign Keys para restauracao limpa em banco com schema criado
TABLES_IN_FK_ORDER = [
    "alembic_version",
    "app_users",
    "user_sessions",
    "email_verification_codes",
    "password_reset_tokens",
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
]

BUCKETS = ("finance-documents", "finance-avatars", "finance-exports")


def load_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Arquivo de ambiente nao encontrado: {path.name}. "
            "Crie .env.cloud com FINANCE_DATABASE_URL."
        )
    env: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip()
    return env


def normalize_psycopg_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    return url


def sql_literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return "'" + value.isoformat().replace("'", "''") + "'"
    if isinstance(value, UUID):
        return f"'{value}'"
    if isinstance(value, (dict, list)):
        encoded = json.dumps(value, ensure_ascii=False, default=str)
        return "'" + encoded.replace("'", "''") + "'"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "'\\x" + bytes(value).hex() + "'"
    text = str(value).replace("'", "''")
    return f"'{text}'"


def list_storage_bucket(base_url: str, service_key: str, bucket: str) -> list[str]:
    if not base_url or not service_key:
        return []
    url = f"{base_url.rstrip('/')}/storage/v1/object/list/{bucket}"
    payload = json.dumps({"prefix": "", "limit": 1000}).encode("utf-8")
    req = urllib_request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib_request.urlopen(req, timeout=20) as resp:
            items = json.loads(resp.read().decode("utf-8"))
            if isinstance(items, list):
                return [
                    str(item.get("name"))
                    for item in items
                    if isinstance(item, dict) and item.get("name")
                ]
    except Exception:
        return []
    return []


def prune_old_backups(out_dir: Path, keep: int) -> int:
    if keep <= 0:
        return 0
    dirs = sorted(
        [p for p in out_dir.iterdir() if p.is_dir()],
        key=lambda p: p.name,
        reverse=True,
    )
    removed = 0
    for old_dir in dirs[keep:]:
        shutil.rmtree(old_dir, ignore_errors=True)
        removed += 1
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Backup seguro e automatizado do Supabase PostgreSQL (schema finance)."
    )
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--keep",
        type=int,
        default=30,
        help="Quantidade de backups recentes a manter (padrao: 30).",
    )
    args = parser.parse_args()

    env = load_env_file(args.env_file)
    db_url = normalize_psycopg_url(env.get("FINANCE_DATABASE_URL", ""))
    if not db_url or "[COLAR_SENHA_DO_BANCO_AQUI]" in db_url:
        print("ERRO: FINANCE_DATABASE_URL ausente ou invalida.", file=sys.stderr)
        return 1

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target_dir = args.out_dir / ts
    target_dir.mkdir(parents=True, exist_ok=True)

    sql_gz_path = target_dir / f"finance_{ts}_data.sql.gz"
    integrity_path = target_dir / f"finance_{ts}_integrity.json"
    dump_path = target_dir / f"finance_{ts}.dump"

    integrity: dict[str, object] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "schema": "finance",
        "alembic_version": [],
        "table_counts": {},
        "financial_sums": {},
        "storage_buckets": {},
        "native_pg_dump_created": False,
    }

    with psycopg.connect(
        db_url, options="-c default_transaction_read_only=on"
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version_num FROM finance.alembic_version;")
            integrity["alembic_version"] = [r[0] for r in cur.fetchall()]

            with gzip.open(sql_gz_path, "wt", encoding="utf-8") as gz:
                gz.write("-- Finance OS Supabase Backup (schema finance)\n")
                gz.write(f"-- Generated UTC: {integrity['timestamp_utc']}\n")
                gz.write("BEGIN;\n")
                gz.write("SET search_path TO finance, public;\n\n")

                table_counts: dict[str, int] = {}
                for table_name in TABLES_IN_FK_ORDER:
                    cur.execute(
                        sql.SQL("SELECT * FROM finance.{}").format(
                            sql.Identifier(table_name)
                        )
                    )
                    cols = [desc.name for desc in (cur.description or [])]
                    rows = cur.fetchall()
                    table_counts[table_name] = len(rows)

                    if not rows:
                        continue

                    col_list = ", ".join(f'"{c}"' for c in cols)
                    gz.write(f"-- Table: finance.{table_name} ({len(rows)} rows)\n")
                    for row in rows:
                        vals = ", ".join(sql_literal(v) for v in row)
                        gz.write(
                            f'INSERT INTO finance."{table_name}" ({col_list}) '
                            f"VALUES ({vals}) ON CONFLICT DO NOTHING;\n"
                        )
                    gz.write("\n")

                # Preserva valores atuais das sequencias
                cur.execute(
                    """
                    SELECT sequence_name
                    FROM information_schema.sequences
                    WHERE sequence_schema = 'finance'
                    ORDER BY sequence_name;
                    """
                )
                for (seq_name,) in cur.fetchall():
                    cur.execute(
                        sql.SQL("SELECT last_value, is_called FROM finance.{}").format(
                            sql.Identifier(seq_name)
                        )
                    )
                    last_val, is_called = cur.fetchone()
                    called_str = "true" if is_called else "false"
                    gz.write(
                        f"SELECT setval('finance.\"{seq_name}\"', {last_val}, {called_str});\n"
                    )

                gz.write("COMMIT;\n")

            integrity["table_counts"] = table_counts

            cur.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM finance.financial_entries;"
            )
            entries_sum = str(cur.fetchone()[0])
            cur.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM finance.debt_installments;"
            )
            installments_sum = str(cur.fetchone()[0])
            integrity["financial_sums"] = {
                "financial_entries_total": entries_sum,
                "debt_installments_total": installments_sum,
            }

    # Se pg_dump nativo existir no sistema, tambem gera o dump binario oficial
    pg_dump_bin = shutil.which("pg_dump")
    if pg_dump_bin:
        res = subprocess.run(
            [
                pg_dump_bin,
                db_url,
                "--schema=finance",
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                f"--file={dump_path}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and dump_path.is_file():
            integrity["native_pg_dump_created"] = True

    # Inventario dos buckets privados do Supabase Storage
    base_url = env.get("FINANCE_SUPABASE_URL", "")
    service_key = env.get("FINANCE_SUPABASE_SERVICE_ROLE_KEY", "")
    bucket_inventory: dict[str, dict[str, object]] = {}
    for bucket in BUCKETS:
        names = list_storage_bucket(base_url, service_key, bucket)
        bucket_inventory[bucket] = {"count": len(names), "objects": names}
    integrity["storage_buckets"] = bucket_inventory

    integrity_path.write_text(
        json.dumps(integrity, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    removed = prune_old_backups(args.out_dir, args.keep)

    print(f"BACKUP_OK: {target_dir}")
    print(f"  SQL compactado: {sql_gz_path.name} ({sql_gz_path.stat().st_size} bytes)")
    print(f"  Integridade:    {integrity_path.name}")
    if integrity["native_pg_dump_created"]:
        print(f"  Dump binario:   {dump_path.name}")
    print(f"  Retencao:       mantendo ate {args.keep} backups ({removed} antigo(s) removido(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
