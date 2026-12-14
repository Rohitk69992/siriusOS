[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)]
  [ValidateSet('start','stop','restart','status','backend','frontend','readiness','test')]
  [string]$Action
)

# Foreground processes only. No port takeover, implicit migration, or dev profile.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$manage = Join-Path $root 'infrastructure\manage_local_pg.ps1'
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$env:SIRIUSOS_USE_TEST_DB = '1'
$env:SIRIUSOS_ENVIRONMENT = 'test'
$env:SIRIUSOS_TEST_DB_HOST = '127.0.0.1'
$env:SIRIUSOS_TEST_DB_PORT = '5436'
$env:SIRIUSOS_TEST_DB_NAME = 'siriusos_test'
$env:SIRIUSOS_TEST_DB_APP_USER = 'siriusos_app'
$env:SIRIUSOS_WORKSPACE_MODE = 'server-test'
$env:SIRIUSOS_E2E_BACKEND = '1'
$env:SIRIUSOS_ALLOWED_ORIGINS = '["http://127.0.0.1:4175"]'
$vault = Join-Path $env:LOCALAPPDATA 'SiriusOS\phase-28-test'
$env:SIRIUSOS_STORAGE_ROOT = $vault
$env:SIRIUSOS_STORAGE_STAGING_ROOT = Join-Path $vault 'staging'
$env:SIRIUSOS_STORAGE_QUARANTINE_ROOT = Join-Path $vault 'quarantine'
function Assert-SiriusPortFree([int]$Port) {
  if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $Port) {
    throw "Port $Port is occupied. Stop only the process you started."
  }
}
function Assert-SiriusBackend {
  $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8417/api/v1/health' -TimeoutSec 5 -MaximumRedirection 0 -Headers @{'X-Sirius-Workspace'='server-test'}
  if ($health.status -ne 'ok' -or $health.database -ne 'ok' -or $health.storage -ne 'ok') {
    throw 'Test backend not ready.'
  }
  Write-Output 'Test API, database and storage ready.'
}
Push-Location $root
try {
  if ($Action -in 'start','restart','stop','status') {
    if ($Action -in 'stop','restart') {
      Assert-SiriusPortFree 4175
      Assert-SiriusPortFree 8417
    }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $manage -Action $Action -Mode test
  } elseif ($Action -eq 'readiness') {
    Assert-SiriusBackend
    return
  } elseif ($Action -eq 'frontend') {
    Assert-SiriusPortFree 4175
    Assert-SiriusBackend
    & npm.cmd run dev -- --host 127.0.0.1 --port 4175 --strictPort
  } else {
    Assert-SiriusPortFree 8417
    Set-Location (Join-Path $root 'backend')
    if ($Action -eq 'test') {
      Assert-SiriusPortFree 4175
      $env:RUN_WORKSPACE_E2E = '1'
      & $python -m pytest tests/test_storage_restart.py::test_workspace_e2e -q --tb=short
    } else {
      $check = @"
from app.core.config import get_database_settings
from app.database.session import create_postgres_engine
from app.cli.personal_migration import validate_target
engine = create_postgres_engine(get_database_settings(),use_test_db=True,use_app_role=True)
with engine.connect() as connection:
    validate_target(connection,'test')
engine.dispose()
"@
      & $python -c $check *> $null
      if ($LASTEXITCODE -ne 0) { throw 'Check the isolated database, application role and Alembic head before starting.' }
      & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8417 --no-access-log
    }
  }
  if ($LASTEXITCODE -ne 0) { throw "Isolated $Action failed." }
} finally {
  Pop-Location
}
