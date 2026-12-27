"""Migra comprovantes e avatares locais para os buckets privados do Supabase Storage.

Uso:
  set FINANCE_SUPABASE_URL=https://<ref>.supabase.co
  set FINANCE_SUPABASE_SERVICE_ROLE_KEY=<chave-service-role>
  python scripts/cloud/migrate_uploads_to_supabase.py --source ./uploads_backup --dry-run
  python scripts/cloud/migrate_uploads_to_supabase.py --source ./uploads_backup
"""
from __future__ import annotations

import argparse
import mimetypes
import os
from pathlib import Path
import sys
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request


def upload_file(
    *,
    base_url: str,
    service_key: str,
    bucket: str,
    object_key: str,
    file_path: Path,
) -> tuple[bool, str]:
    mime, _ = mimetypes.guess_type(str(file_path))
    content_type = mime or "application/octet-stream"
    safe_bucket = urllib_parse.quote(bucket.strip("/"), safe="")
    safe_key = urllib_parse.quote(object_key.lstrip("/"), safe="/")
    url = f"{base_url.rstrip('/')}/storage/v1/object/{safe_bucket}/{safe_key}"
    req = urllib_request.Request(
        url,
        data=file_path.read_bytes(),
        method="POST",
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": content_type,
            "x-upsert": "true",
        },
    )
    try:
        with urllib_request.urlopen(req, timeout=30) as resp:
            return resp.status in (200, 201), f"HTTP {resp.status}"
    except urllib_error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migra comprovantes e avatares locais para Supabase Storage privado."
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Diretório contendo as subpastas documents/ e avatars/",
    )
    parser.add_argument("--bucket-documents", default="finance-documents")
    parser.add_argument("--bucket-avatars", default="finance-avatars")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    source = Path(args.source).expanduser().resolve()
    if not source.is_dir():
        print(f"ERRO: diretório não encontrado: {source}", file=sys.stderr)
        return 1

    base_url = (os.environ.get("FINANCE_SUPABASE_URL") or "").strip()
    service_key = (os.environ.get("FINANCE_SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not args.dry_run and (not base_url or not service_key):
        print(
            "ERRO: defina FINANCE_SUPABASE_URL e FINANCE_SUPABASE_SERVICE_ROLE_KEY no ambiente.",
            file=sys.stderr,
        )
        return 1

    jobs: list[tuple[str, str, Path]] = []
    docs_dir = source / "documents"
    if docs_dir.is_dir():
        for file_path in sorted(docs_dir.iterdir()):
            if file_path.is_file():
                jobs.append((args.bucket_documents, file_path.name, file_path))

    avatars_dir = source / "avatars"
    if avatars_dir.is_dir():
        for file_path in sorted(avatars_dir.rglob("*.png")):
            if file_path.is_file():
                rel = file_path.relative_to(avatars_dir).as_posix()
                jobs.append((args.bucket_avatars, rel, file_path))

    print(f"Arquivos encontrados para migração: {len(jobs)}")
    ok_count = 0
    fail_count = 0
    for bucket, key, path in jobs:
        if args.dry_run:
            print(f"[DRY-RUN] {bucket}/{key} ({path.stat().st_size} bytes)")
            ok_count += 1
            continue
        ok, status = upload_file(
            base_url=base_url,
            service_key=service_key,
            bucket=bucket,
            object_key=key,
            file_path=path,
        )
        if ok:
            print(f"[OK] {bucket}/{key} ({status})")
            ok_count += 1
        else:
            print(f"[ERRO] {bucket}/{key} ({status})", file=sys.stderr)
            fail_count += 1

    print(f"Resumo: {ok_count} concluído(s), {fail_count} falha(s).")
    return 0 if fail_count == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
