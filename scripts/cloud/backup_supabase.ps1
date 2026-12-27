<#
.SYNOPSIS
  Executa o backup seguro e automatizado do Supabase PostgreSQL (schema finance)
  com retencao automatica dos ultimos 30 backups em backups/supabase/.
.EXAMPLE
  .\scripts\cloud\backup_supabase.ps1
  .\scripts\cloud\backup_supabase.ps1 -Keep 14
#>
param(
  [int]$Keep = 30
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$PythonExe = Join-Path $RepoRoot "apps\finance-api\.venv\Scripts\python.exe"
$ScriptPath = Join-Path $RepoRoot "scripts\cloud\backup_supabase_db.py"

if (-not (Test-Path $PythonExe)) {
  throw "Python da venv nao encontrado em: $PythonExe"
}

& $PythonExe $ScriptPath --keep $Keep
if ($LASTEXITCODE -ne 0) {
  throw "Falha ao executar backup do Supabase (exit code $LASTEXITCODE)."
}
