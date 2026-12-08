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
    'exports/private-export.csv',
    'certs/private.pem',
    'certs/server.key',
    'certs/keystore.p12',
    'db-backup.dump',
    'app.sqlite3',
    'backend/logs/api.log',
    'playwright/.auth/owner.json',
    'auth-state.json'
  )
  foreach ($sample in $mustIgnore) {
    $matched = git check-ignore $sample
    if ($LASTEXITCODE -ne 0 -or -not $matched) {
      throw "Security policy failure: '$sample' is NOT ignored by .gitignore"
    }
  }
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
    'backend/app/cli/storage.py',
    'src/app/App.tsx',
    'src/services/fileStorage.ts',
    'src/features/storage/StorageAndDataPage.tsx'
  )
  foreach ($safePath in $mustAllow) {
    git check-ignore -q $safePath
    if ($LASTEXITCODE -ne 1) {
      throw "Overbroad exclusion detected: '$safePath' is unexpectedly ignored"
    }
  }
  Write-Host "PASS: All $($mustAllow.Count) legitimate repository asset paths remain trackable."

  if (Test-Path (Join-Path $RepoRoot 'dist')) {
    Write-Host '== 4. Scanning built frontend assets (dist/) for accidental backend secret variable names =='
    $hits = Get-ChildItem -Path (Join-Path $RepoRoot 'dist') -Recurse -File |
      Select-String -Pattern 'SIRIUSOS_DB_|SIRIUSOS_CSRF_SECRET_KEY|SIRIUSOS_TEST_DB_' -SimpleMatch:$false
    if ($hits) {
      throw "Found backend environment secret identifier references inside dist/"
    }
    Write-Host 'PASS: Zero backend secret identifiers present in dist/.'
  }

  Write-Host '== 5. Executing mandatory Gitleaks history and public working-tree scan =='
  if ($DiagnosticOnly -or $SkipGitleaks) {
    Write-Warning 'INCOMPLETE: Gitleaks secret scan was skipped (diagnostic-only mode). Push is PROHIBITED.'
    exit 2
  }

  $glCmd = Get-Command gitleaks -CommandType Application -ErrorAction SilentlyContinue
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

  & $gl git . --log-opts=--all --config $cfgPath --redact --no-banner
  if ($LASTEXITCODE -ne 0) {
    Write-Error "SECURITY GATE FAILED: Gitleaks Git history/refs scan exited with code $LASTEXITCODE."
    exit 1
  }

  $pyCmd = Join-Path $RepoRoot 'backend\.venv\Scripts\python.exe'
  if (-not (Test-Path $pyCmd)) {
    $pyCmd = (Get-Command python -CommandType Application -ErrorAction Stop).Source
  }
  & $pyCmd (Join-Path $RepoRoot 'scripts\scan_public_tree.py') $gl
  if ($LASTEXITCODE -ne 0) {
    Write-Error "SECURITY GATE FAILED: Public working-tree Gitleaks scan exited with code $LASTEXITCODE."
    exit 1
  }

  Write-Host "PASS: Gitleaks v$version scanned all local Git refs and public working files cleanly (0 leaks)."
  exit 0
}
finally {
  Pop-Location
}
