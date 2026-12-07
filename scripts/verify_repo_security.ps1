<#
.SYNOPSIS
Repeatable repository security verification for SiriusOS (exclusions, tracked files, bundle leaks, secret scan).
#>
[CmdletBinding()]
param(
  [switch]$SkipGitleaks
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path $PSScriptRoot -Parent
Push-Location $RepoRoot
try {
  Write-Host '== 1. Verifying ignored-but-tracked Git files =='
  $ignoredTracked = git ls-files -ci --exclude-standard
  if ($ignoredTracked) {
    throw "Found ignored files still tracked in Git index:`n$ignoredTracked"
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
    if (-not $matched) {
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
    'src/app/App.tsx'
  )
  foreach ($safePath in $mustAllow) {
    git check-ignore -q $safePath
    if ($LASTEXITCODE -eq 0) {
      throw "Overbroad exclusion detected: '$safePath' is unexpectedly ignored"
    }
  }
  Write-Host "PASS: All $($mustAllow.Count) legitimate repository asset paths remain trackable."

  if (Test-Path (Join-Path $RepoRoot 'dist')) {
    Write-Host '== 4. Scanning built frontend assets (dist/) for accidental backend secret variable names =='
    $hits = Get-ChildItem -Path (Join-Path $RepoRoot 'dist') -Recurse -File |
      Select-String -Pattern 'SIRIUSOS_DB_|SIRIUSOS_CSRF_SECRET_KEY|SIRIUSOS_TEST_DB_' -SimpleMatch:$false
    if ($hits) {
      throw "Found backend environment secret identifier references inside dist/:`n$hits"
    }
    Write-Host 'PASS: Zero backend secret identifiers present in dist/.'
  }

  if (-not $SkipGitleaks) {
    $gl = (Get-Command gitleaks -ErrorAction SilentlyContinue).Source
    if (-not $gl) {
      $gl = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet" -Filter 'gitleaks.exe' -Recurse -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
    }
    if (-not $gl) {
      Write-Warning 'Gitleaks binary not found; install Gitleaks.Gitleaks to execute full history & working-tree secret scans.'
    } else {
      Write-Host '== 5. Running Gitleaks redacted Git history & working-tree scan =='
      & $gl git . --config .gitleaks.toml --redact --no-banner
      if ($LASTEXITCODE -ne 0) { throw "Gitleaks git scan detected findings (exit $LASTEXITCODE)." }
      & $gl dir . --config .gitleaks.toml --redact --no-banner
      if ($LASTEXITCODE -ne 0) { throw "Gitleaks dir scan detected findings (exit $LASTEXITCODE)." }
      Write-Host 'PASS: Gitleaks git history and directory scans clean.'
    }
  }
}
finally {
  Pop-Location
}
