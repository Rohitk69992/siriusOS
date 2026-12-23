<#
.SYNOPSIS
    Non-destructive, idempotent recovery helper for SiriusOS (Windows PowerShell 5.1 & 7+).
.DESCRIPTION
    Checks prerequisites, validates encrypted backup envelope SHA-256 without reading secrets
    or key contents, optionally bootstraps venv & node_modules with -ApproveInstall, and prints
    the exact non-destructive restore command for an isolated database and vault.
#>
[CmdletBinding()]
param(
    [ValidateSet("Check", "Bootstrap", "Verify")]
    [string]$Mode = "Check",

    [string]$BackupRoot = "",
    [string]$DataRoot = "",
    [string]$KeyFile = "",
    [string]$EnvFile = "",
    [string]$BackupId = "",

    [switch]$ApproveInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Test-Tool([string]$Name) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Add-Check([string]$Item, [bool]$Ok, [string]$Detail) {
    $status = if ($Ok) { "OK" } else { "MISSING/WARN" }
    Write-Host ("[{0}] {1} -- {2}" -f $status, $Item, $Detail)
}

$Branch = (git -C $RepoRoot rev-parse --abbrev-ref HEAD 2>$null | Out-String).Trim()
$Commit = (git -C $RepoRoot rev-parse HEAD 2>$null | Out-String).Trim()

Write-Host "=== SiriusOS Recovery Helper ==="
Write-Host "RepoRoot : $RepoRoot"
Write-Host "Branch   : $Branch"
Write-Host "Commit   : $Commit"
Write-Host "Mode     : $Mode"

Add-Check "git" ($null -ne (Test-Tool "git")) ($(if (Test-Tool "git") { Test-Tool "git" } else { "Install Git for Windows" }))
$hasPy311 = $false
if (Test-Tool "py") {
    $v = (& py -3.11 --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0) { $hasPy311 = $true }
    Add-Check "py -3.11" $hasPy311 $v
} else {
    Add-Check "py launcher" $false "Install Python 3.11 with py launcher"
}
Add-Check "node" ($null -ne (Test-Tool "node")) ($(if (Test-Tool "node") { (& node --version 2>&1 | Out-String).Trim() } else { "Install Node.js LTS" }))
Add-Check "npm" ($null -ne (Test-Tool "npm")) ($(if (Test-Tool "npm") { Test-Tool "npm" } else { "Install Node.js/npm" }))
Add-Check "psql" ($null -ne (Test-Tool "psql")) ($(if (Test-Tool "psql") { (& psql --version 2>&1 | Out-String).Trim() } else { "Install PostgreSQL 18" }))
Add-Check "pg_restore" ($null -ne (Test-Tool "pg_restore")) ($(if (Test-Tool "pg_restore") { (& pg_restore --version 2>&1 | Out-String).Trim() } else { "Install PostgreSQL 18" }))

if ($BackupRoot) {
    if ($BackupId -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]+$') {throw 'Supply -BackupId from the trusted private catalog'}
    $bdir = Join-Path (Join-Path $BackupRoot "backups") $BackupId
    $envJsonPath = Join-Path $bdir "envelope.json"
    if (Test-Path -LiteralPath $envJsonPath -PathType Leaf) {
        $meta = Get-Content -LiteralPath $envJsonPath -Raw | ConvertFrom-Json
        if ($meta.manifestEntry -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]+$') {throw 'Invalid manifest file name'}
        $mfPath = Join-Path $bdir $meta.manifestEntry
        if (Test-Path -LiteralPath $mfPath -PathType Leaf) {
            $actual = (Get-FileHash -LiteralPath $mfPath -Algorithm SHA256).Hash.ToLower()
            $ok = ($actual -eq $meta.manifestStoredSha256.ToLower())
            Add-Check "Backup manifest ($BackupId)" $ok "rev=$($meta.alembicRevision) objs=$($meta.objectCount) hashMatch=$ok"
        } else {
            Add-Check "Backup manifest ($BackupId)" $false "manifestEntry missing"
        }
    } else {
        Add-Check "Backup set ($BackupId)" $false "Not found at $bdir"
    }
} else {
    Write-Host "[INFO] Pass -BackupRoot <path> and -BackupId <id> to check encrypted backup manifest SHA-256."
}

if ($KeyFile) {
    Add-Check "Backup key file" (Test-Path -LiteralPath $KeyFile -PathType Leaf) "Presence only (key contents never read or printed)"
}
if ($DataRoot) {
    Add-Check "Object storage root" (Test-Path -LiteralPath $DataRoot -PathType Container) $DataRoot
}
if ($EnvFile) {
    Add-Check "Env file" (Test-Path -LiteralPath $EnvFile -PathType Leaf) "Presence only (env contents never read or printed)"
}

if ($Mode -eq "Bootstrap") {
    if (-not $ApproveInstall) {
        Write-Host ""
        Write-Host "DRY-RUN: Pass -ApproveInstall to run npm ci and create backend\.venv."
        Write-Host "No changes were made."
        exit 0
    }
    if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot "node_modules"))) {
        Push-Location $RepoRoot
        try {
            & npm ci
            if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "[OK] node_modules already exists (idempotent skip)"
    }
    $backendDir = Join-Path $RepoRoot "backend"
    $venvDir = Join-Path $backendDir ".venv"
    $reqFile = Join-Path $backendDir "requirements.txt"
    $reqDev = Join-Path $backendDir "requirements-dev.txt"
    if (-not (Test-Path -LiteralPath $venvDir)) {
        if (-not $hasPy311) { throw "Python 3.11 required to create backend\.venv" }
        & py -3.11 -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
    }
    $pyExe = Join-Path $venvDir "Scripts\python.exe"
    $pyprojectFile = Join-Path $backendDir "pyproject.toml"
    if (Test-Path -LiteralPath $pyprojectFile) {
        Push-Location $backendDir
        try {
            & $pyExe -m pip install -e ".[dev]"
            if ($LASTEXITCODE -ne 0) { throw "pip install -e .[dev] failed" }
        } finally {
            Pop-Location
        }
    } else {
        if (Test-Path -LiteralPath $reqFile) {
            & $pyExe -m pip install -r $reqFile
            if ($LASTEXITCODE -ne 0) { throw "pip install requirements.txt failed" }
        }
        if (Test-Path -LiteralPath $reqDev) {
            & $pyExe -m pip install -r $reqDev
            if ($LASTEXITCODE -ne 0) { throw "pip install requirements-dev.txt failed" }
        }
    }
    Write-Host "Bootstrap complete. Re-run with -Mode Verify."
}

if ($Mode -eq "Verify") {
    Write-Host ""
    Write-Host "Isolated backup verification command (run from backend\ after restoring external key/backup):"
    Write-Host "  .\.venv\Scripts\python.exe -m app.cli.backup verify $BackupId --backup-root <BACKUP_ROOT> --key-file <KEY_FILE> --environment development"
    Write-Host "Isolated non-destructive restore command:"
    Write-Host "  .\.venv\Scripts\python.exe -m app.cli.backup restore $BackupId --backup-root <BACKUP_ROOT> --key-file <KEY_FILE> --target-db-host 127.0.0.1 --target-db-port <ISOLATED_PORT> --target-db-name <NEW_EMPTY_DB> --create-target-db --target-storage-root <NEW_EMPTY_DIR> --target-env test --verify-app-smoke --report-out <REPORT_JSON>"
    if (Test-Path -LiteralPath (Join-Path $RepoRoot "node_modules")) {
        Push-Location $RepoRoot
        try {
            & npm run build
            if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
        } finally {
            Pop-Location
        }
    }
}

exit 0
