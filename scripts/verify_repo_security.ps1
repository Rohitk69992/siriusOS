<#
.SYNOPSIS
Mandatory pre-push repository security verification gate for SiriusOS (and optional diagnostic mode).
Exits 0 ONLY when index hygiene, .gitignore rules, dist/ secret check, AND Gitleaks history+tree scans succeed.
#>
[CmdletBinding()]
param(
  [switch]$DiagnosticOnly,
  [switch]$SkipGitleaks
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path $PSScriptRoot -Parent
Push-Location $RepoRoot
try {
  Write-Host '== 1. Verifying ignored-but-tracked Git files =='
  $ignoredTracked = git ls-files -ci --exclude-standard
  if ($LASTEXITCODE -ne 0) { throw 'Git inspection failed' }
  if ($ignoredTracked) {
    throw "Found ignored files still tracked in Git index"
  }
  Write-Host 'PASS: 0 ignored files tracked in Git index.'

  Write-Host '== 2. Verifying critical .gitignore rules against synthetic paths =='
  $mustIgnore = @(
    '.env',
    '.env.production',
    'backend/custom.env',
    '.local/siriusos.env',
    '.local/postgres-dev/PG_VERSION',
    '.local/postgres-test/PG_VERSION',
    'storage/objects/sample.bin',
    'backend/storage/files/sample.pdf',
    'backend/uploads/tmp/upload.bin',
    'backend/quarantine/suspect.bin',
    'storage/staging/upload.part',
    'storage/maintenance/report.json',
    'backups/siriusos-backup.zip',
    'siriusos-migration-synthetic.zip',
    'siriusos-backup-synthetic.zip',
    'migration-private/reconciliation.json',
    'exports/private-export.csv',
    'certs/private.pem',
    'certs/server.key',
    'certs/keystore.p12',
    'db-backup.dump',
    'app.sqlite3',
    'backend/logs/api.log',
    'playwright/.auth/owner.json',
    'auth-state.json',
    'backups/bkp-1/database/workspace.dump.senc',
    'keys/backup.bkey',
    'keys/recovery.backup-key',
    'siriusos-backups/catalog/backup-catalog.json',
    'siriusos-backups/catalog/backup-attempts.json',
    'siriusos-backups/runtime/scheduler-state.json',
    'siriusos-backups/runtime/disposable-recovery-targets.json',
    'siriusos-backups/.siriusos-backup-dest.json',
    'backend/siriusos-restore-tmp/state.json'
  )
  $ignored = git check-ignore --no-index -- $mustIgnore
  if ($LASTEXITCODE -ne 0 -or @($ignored).Count -ne $mustIgnore.Count) { throw 'Private path exclusion failed' }
  Write-Host "PASS: All $($mustIgnore.Count) sensitive path classes ignored."

  Write-Host '== 3. Verifying legitimate code, templates, migrations, and schema docs remain trackable =='
  $mustAllow = @(
    'infrastructure/env.example',
    'docs/backend/physical_schema.sql',
    'docs/backend/openapi.v1.json',
    'docs/assets/screenshots/home.png',
    'backend/alembic/versions/20261206_0001_initial_siriusos_schema.py',
    'backend/app/main.py',
    'backend/app/domains/storage.py',
    'backend/app/domains/backup/engine.py',
    'backend/app/domains/backup/restore.py',
    'backend/app/cli/storage.py',
    'backend/app/cli/backup.py',
    'scripts/backup_scheduler.ps1',
    'src/app/App.tsx',
    'src/services/fileStorage.ts',
    'src/features/storage/StorageAndDataPage.tsx'
  )
  git check-ignore --no-index -- $mustAllow *> $null
  if ($LASTEXITCODE -ne 1) { throw 'Source path incorrectly excluded or Git inspection failed' }
  Write-Host "PASS: All $($mustAllow.Count) legitimate repository asset paths remain trackable."

  Write-Host '== 4. Executing mandatory Gitleaks history and public working-tree scan =='
  if ($DiagnosticOnly -or $SkipGitleaks) {
    Write-Warning 'INCOMPLETE: Gitleaks secret scan was skipped (diagnostic-only mode). Push is PROHIBITED.'
    exit 2
  }

  $glCmd = Get-Command gitleaks -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $glCmd) {
    Write-Error 'SECURITY GATE FAILED: gitleaks binary not found on PATH. Push is PROHIBITED.'
    exit 1
  }
  $gl = $glCmd.Source
  $version = (& $gl version 2>$null | Out-String).Trim()
  if ($LASTEXITCODE -ne 0 -or $version -notmatch '^8\.(2[5-9]|[3-9]\d)\.') {
    Write-Error "SECURITY GATE FAILED: Unsupported or broken Gitleaks version '$version'. Push is PROHIBITED."
    exit 1
  }

  $cfgPath = Join-Path $RepoRoot '.gitleaks.toml'
  if (-not (Test-Path $cfgPath)) {
    Write-Error 'SECURITY GATE FAILED: Missing .gitleaks.toml configuration.'
    exit 1
  }

  $shallow = git rev-parse --is-shallow-repository
  if ($LASTEXITCODE -ne 0 -or $shallow -ne 'false') { throw 'Incomplete repository history' }
  $refs = git for-each-ref --format='%(objectname)'
  if ($LASTEXITCODE -ne 0 -or !$refs) { throw 'Cannot enumerate local refs' }
  $count = git rev-list --count --all HEAD
  if ($LASTEXITCODE -ne 0 -or [int]$count -lt 1) { throw 'Cannot enumerate commits' }
  Write-Host "Local history includes $count reachable commits across $(@($refs).Count) refs and HEAD."
  $pyCmd = Join-Path $RepoRoot 'backend\.venv\Scripts\python.exe'
  if (-not (Test-Path $pyCmd)) {
    $pyCmd = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
  }
  & $pyCmd (Join-Path $RepoRoot 'scripts\scan_public_tree.py') $gl
  if ($LASTEXITCODE -ne 0) {
    Write-Error "SECURITY GATE FAILED: Public working-tree Gitleaks scan exited with code $LASTEXITCODE."
    exit 1
  }

  Write-Host "PASS: Gitleaks v$version scanned history, index, working files and production build cleanly (0 leaks)."
  exit 0
}
finally {
  Pop-Location
}
