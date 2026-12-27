<#
.SYNOPSIS
  Gera backup completo e seguro do schema `finance` no PostgreSQL local (Docker)
  pronto para restauração no Supabase PostgreSQL e rollback local.
.NOTES
  - Somente leitura no banco local (não altera nem apaga dados).
  - Não exibe senhas ou credenciais.
#>
param(
  [string]$ContainerName = "ai_os_postgres",
  [string]$DbUser = "postgres18",
  [string]$DbName = "ai_company_os",
  [string]$Schema = "finance",
  [string]$OutDir = "backups/cloud-migration"
)

$ErrorActionPreference = "Stop"
$env:PATH = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;" + $env:PATH

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$targetDir = Join-Path $OutDir $timestamp
New-Item -ItemType Directory -Path $targetDir -Force | Out-Null

$dumpCustom = Join-Path $targetDir "finance_${timestamp}.dump"
$sqlRaw = Join-Path $targetDir "finance_${timestamp}_raw.sql"
$sqlSupabase = Join-Path $targetDir "finance_${timestamp}_supabase.sql"
$checksumFile = Join-Path $targetDir "finance_${timestamp}_integrity.txt"

Write-Host "[1/4] Gerando dump binário (rollback local) em $dumpCustom ..."
docker exec $ContainerName pg_dump -U $DbUser -d $DbName --schema=$Schema --format=custom --no-owner --no-privileges > $dumpCustom
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar dump binário." }

Write-Host "[2/4] Gerando dump SQL limpo em $sqlRaw ..."
docker exec $ContainerName pg_dump -U $DbUser -d $DbName --schema=$Schema --format=plain --no-owner --no-privileges --encoding=UTF8 | Out-File -FilePath $sqlRaw -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar dump SQL." }

Write-Host "[3/4] Sanitizando diretivas exclusivas do PG 18 para compatibilidade Supabase (PG 15/17) ..."
$lines = Get-Content -Path $sqlRaw -Encoding utf8
$filtered = $lines | Where-Object {
  $_ -notmatch '^SET transaction_timeout\b' -and
  $_ -notmatch '^SET idle_in_transaction_session_timeout\b'
}
$filtered | Set-Content -Path $sqlSupabase -Encoding utf8

Write-Host "[4/4] Coletando contagens de integridade e somas financeiras ..."
$integritySql = @"
SELECT 'app_users' AS tabela, count(*) AS total FROM finance.app_users
UNION ALL SELECT 'user_sessions', count(*) FROM finance.user_sessions
UNION ALL SELECT 'documents', count(*) FROM finance.documents
UNION ALL SELECT 'pix_receipts', count(*) FROM finance.pix_receipts
UNION ALL SELECT 'receipt_history', count(*) FROM finance.receipt_history
UNION ALL SELECT 'financial_entries', count(*) FROM finance.financial_entries
UNION ALL SELECT 'exports', count(*) FROM finance.exports
UNION ALL SELECT 'debts', count(*) FROM finance.debts
UNION ALL SELECT 'debt_installments', count(*) FROM finance.debt_installments
UNION ALL SELECT 'debt_history', count(*) FROM finance.debt_history
UNION ALL SELECT 'monthly_spreadsheets', count(*) FROM finance.monthly_spreadsheets
UNION ALL SELECT 'audit_logs', count(*) FROM finance.audit_logs
UNION ALL SELECT 'email_verification_codes', count(*) FROM finance.email_verification_codes
UNION ALL SELECT 'password_reset_tokens', count(*) FROM finance.password_reset_tokens
ORDER BY 1;
SELECT COALESCE(SUM(amount), 0) AS total_financial_entries FROM finance.financial_entries;
SELECT COALESCE(SUM(amount), 0) AS total_debt_installments FROM finance.debt_installments;
SELECT version_num FROM finance.alembic_version;
"@

docker exec -i $ContainerName psql -U $DbUser -d $DbName -v ON_ERROR_STOP=1 -c $integritySql | Out-File -FilePath $checksumFile -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw "Falha ao coletar relatório de integridade." }

Write-Host ""
Write-Host "Backup concluído com sucesso em: $targetDir" -ForegroundColor Green
Write-Host " - Rollback local (.dump): $dumpCustom"
Write-Host " - Restauração Supabase (.sql): $sqlSupabase"
Write-Host " - Integridade: $checksumFile"
