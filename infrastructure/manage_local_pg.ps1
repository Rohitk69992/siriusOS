<#
.SYNOPSIS
Manages dedicated loopback-only local PostgreSQL 18 clusters for SiriusOS without touching
system PostgreSQL services on ports 5432/5433.

.DESCRIPTION
Requires PostgreSQL 18 CLI binaries (`initdb`, `pg_ctl`, `psql`, `pg_isready`) on PATH
or installed under `C:\Program Files\PostgreSQL\18\bin`.
Credentials must be provided via environment variables or gitignored `.env.local` / `.local/*.env`.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('init', 'start', 'stop', 'restart', 'status', 'psql', 'destroy-test', 'verify-acl')]
  [string]$Action,

  [ValidateSet('dev', 'test')]
  [string]$Mode = 'dev'
)

$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path $PSScriptRoot -Parent
$LocalRoot = Join-Path $RepoRoot '.local'
$LocalEnvFile = Join-Path $LocalRoot 'siriusos.env'
if (Test-Path $LocalEnvFile) {
  foreach ($line in (Get-Content $LocalEnvFile)) {
    if (-not $line -or $line.TrimStart().StartsWith('#')) { continue }
    $parts = $line -split '=', 2
    if ($parts.Count -eq 2) {
      $envKey = $parts[0].Trim()
      $envVal = $parts[1].Trim()
      if ($envKey -and -not (Test-Path "Env:\$envKey")) {
        Set-Item -Path "Env:\$envKey" -Value $envVal
      }
    }
  }
}

function Resolve-PgBinDir {
  $cmd = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
  if ($cmd) {
    return Split-Path $cmd.Source -Parent
  }
  $defaultDir = 'C:\Program Files\PostgreSQL\18\bin'
  if (Test-Path (Join-Path $defaultDir 'pg_ctl.exe')) {
    return $defaultDir
  }
  throw 'PostgreSQL 18 binaries (pg_ctl.exe, initdb.exe, psql.exe) were not found.'
}

$PgBin = Resolve-PgBinDir

$DataDir = Join-Path $LocalRoot "postgres-$Mode"
$LogFile = Join-Path $LocalRoot "postgres-$Mode.log"
$Port = if ($Mode -eq 'test') {
  if ($env:SIRIUSOS_TEST_DB_PORT) { [int]$env:SIRIUSOS_TEST_DB_PORT } else { 5436 }
} else {
  if ($env:SIRIUSOS_DB_PORT) { [int]$env:SIRIUSOS_DB_PORT } else { 5435 }
}

$DbName = if ($Mode -eq 'test') {
  if ($env:SIRIUSOS_TEST_DB_NAME) { $env:SIRIUSOS_TEST_DB_NAME } else { 'siriusos_test' }
} else {
  if ($env:SIRIUSOS_DB_NAME) { $env:SIRIUSOS_DB_NAME } else { 'siriusos' }
}

$MigratorUser = if ($Mode -eq 'test') {
  if ($env:SIRIUSOS_TEST_DB_MIGRATION_USER) { $env:SIRIUSOS_TEST_DB_MIGRATION_USER } else { 'siriusos_migrator' }
} else {
  if ($env:SIRIUSOS_DB_MIGRATION_USER) { $env:SIRIUSOS_DB_MIGRATION_USER } else { 'siriusos_migrator' }
}

$MigratorPass = if ($Mode -eq 'test') {
  $env:SIRIUSOS_TEST_DB_MIGRATION_PASSWORD
} else {
  $env:SIRIUSOS_DB_MIGRATION_PASSWORD
}

$AppUser = if ($Mode -eq 'test') {
  if ($env:SIRIUSOS_TEST_DB_APP_USER) { $env:SIRIUSOS_TEST_DB_APP_USER } else { 'siriusos_app' }
} else {
  if ($env:SIRIUSOS_DB_APP_USER) { $env:SIRIUSOS_DB_APP_USER } else { 'siriusos_app' }
}

$AppPass = if ($Mode -eq 'test') {
  $env:SIRIUSOS_TEST_DB_APP_PASSWORD
} else {
  $env:SIRIUSOS_DB_APP_PASSWORD
}

function Get-BroadAclRuleCount {
  param([string]$TargetPath)
  $broadSids = @('S-1-1-0', 'S-1-5-11', 'S-1-5-32-545', 'S-1-5-32-546')
  $acl = Get-Acl -LiteralPath $TargetPath
  $rules = $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
  return @($rules | Where-Object {
    $_.AccessControlType -eq 'Allow' -and $broadSids -contains $_.IdentityReference.Value
  }).Count
}

function Protect-PrivateWindowsPath {
  param([string]$TargetPath, [switch]$Directory)
  if (-not (Test-Path -LiteralPath $TargetPath)) { return }
  $item = Get-Item -LiteralPath $TargetPath -Force
  if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw "Refusing ACL hardening on reparse point: $TargetPath"
  }
  $meSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  if ($Directory) {
    & icacls $TargetPath /inheritance:r /grant:r "*${meSid}:(OI)(CI)(F)" "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" | Out-Null
  } else {
    & icacls $TargetPath /inheritance:r /grant:r "*${meSid}:(F)" "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" | Out-Null
  }
  if ($LASTEXITCODE -ne 0) {
    throw "Failed hardening ACL on $TargetPath (exit $LASTEXITCODE)."
  }
}

$InitDbExe = Join-Path $PgBin 'initdb.exe'
$PgCtlExe = Join-Path $PgBin 'pg_ctl.exe'
$PostgresExe = Join-Path $PgBin 'postgres.exe'
$PsqlExe = Join-Path $PgBin 'psql.exe'
$PgReadyExe = Join-Path $PgBin 'pg_isready.exe'
$LauncherExe = Join-Path $LocalRoot 'SiriusPgLauncher.exe'

function Ensure-PgLauncher {
  if (Test-Path $LauncherExe) { return }
  New-Item -ItemType Directory -Path $LocalRoot -Force | Out-Null
  $launcherSrc = @'
using System;
using System.Runtime.InteropServices;

public static class SiriusPgLauncher {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct STARTUPINFO {
        public int cb; public string lpReserved, lpDesktop, lpTitle;
        public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
        public short wShowWindow, cbReserved2;
        public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct PROCESS_INFORMATION { public IntPtr hProcess, hThread; public int dwProcessId, dwThreadId; }
    [StructLayout(LayoutKind.Sequential)]
    struct SECURITY_ATTRIBUTES { public int nLength; public IntPtr lpSecurityDescriptor; public bool bInheritHandle; }

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool CreateProcess(string lpApp, string lpCmd, IntPtr pa, IntPtr ta, bool inherit, uint flags, IntPtr env, string dir, ref STARTUPINFO si, out PROCESS_INFORMATION pi);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr CreateFile(string name, uint access, uint share, ref SECURITY_ATTRIBUTES sa, uint disp, uint attr, IntPtr tmpl);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr h);

    public static int Main(string[] args) {
        if (args.Length < 4) return 2;
        string pgExe = args[0], dataDir = args[1], port = args[2], logPath = args[3];
        var sa = new SECURITY_ATTRIBUTES { nLength = Marshal.SizeOf<SECURITY_ATTRIBUTES>(), bInheritHandle = true };
        // GENERIC_READ = 0x80000000, FILE_APPEND_DATA = 0x0004, FILE_SHARE_READ|WRITE|DELETE = 7
        IntPtr hNul = CreateFile("NUL", 0x80000000, 7, ref sa, 3, 0x80, IntPtr.Zero);
        IntPtr hLog = CreateFile(logPath, 0x0004, 7, ref sa, 4, 0x80, IntPtr.Zero);
        var si = new STARTUPINFO { cb = Marshal.SizeOf<STARTUPINFO>(), dwFlags = 0x100, hStdInput = hNul, hStdOutput = hLog, hStdError = hLog };
        string cmd = "\"" + pgExe + "\" -D \"" + dataDir + "\" -p " + port + " -h 127.0.0.1";
        PROCESS_INFORMATION pi;
        // CREATE_NO_WINDOW (0x08000000) | CREATE_NEW_PROCESS_GROUP (0x200): prevents Windows 11 Terminal popups & Ctrl+C inheritance
        if (!CreateProcess(pgExe, cmd, IntPtr.Zero, IntPtr.Zero, true, 0x08000200, IntPtr.Zero, dataDir, ref si, out pi)) {
            return Marshal.GetLastWin32Error();
        }
        CloseHandle(pi.hThread); CloseHandle(pi.hProcess); CloseHandle(hNul); CloseHandle(hLog);
        return 0;
    }
}
'@
  Add-Type -TypeDefinition $launcherSrc -OutputAssembly $LauncherExe -OutputType WindowsApplication
  Protect-PrivateWindowsPath -TargetPath $LauncherExe
}

function Start-PgDetached {
  param([string]$ClusterDir, [string]$ClusterLog, [int]$ClusterPort)
  Ensure-PgLauncher
  $taskName = "SiriusOS-PG-$Mode"
  $argsStr = "`"$PostgresExe`" `"$ClusterDir`" $ClusterPort `"$ClusterLog`""
  $action = New-ScheduledTaskAction -Execute $LauncherExe -Argument $argsStr
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Hidden
  Register-ScheduledTask -TaskName $taskName -Action $action -Settings $settings -Force | Out-Null
  Start-ScheduledTask -TaskName $taskName
  for ($i = 0; $i -lt 40; $i++) {
    & $PgReadyExe -h 127.0.0.1 -p $ClusterPort -q
    if ($LASTEXITCODE -eq 0) { return }
    Start-Sleep -Milliseconds 250
  }
  throw "PostgreSQL did not become ready on 127.0.0.1:$ClusterPort"
}

switch ($Action) {
  'destroy-test' {
    if ($Mode -ne 'test') {
      throw 'Refusing destructive reset for Mode=dev. destroy-test is strictly limited to Mode=test.'
    }
    Unregister-ScheduledTask -TaskName "SiriusOS-PG-$Mode" -Confirm:$false -ErrorAction SilentlyContinue
    if (Test-Path $DataDir) {
      & $PgCtlExe -D $DataDir status *> $null
      if ($LASTEXITCODE -eq 0) {
        & $PgCtlExe -D $DataDir stop -m fast | Out-Null
      }
      Remove-Item -Path $DataDir -Recurse -Force
    }
    Write-Output "Isolated test cluster removed at $DataDir"
  }

  'verify-acl' {
    $checked = @($LocalRoot, $DataDir, $LogFile) | Where-Object { Test-Path -LiteralPath $_ }
    $broadItems = 0
    $reparseItems = 0
    foreach ($p in $checked) {
      if ((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { $reparseItems++ }
      if ((Get-BroadAclRuleCount -TargetPath $p) -gt 0) { $broadItems++ }
    }
    if (Test-Path -LiteralPath $DataDir) {
      foreach ($child in Get-ChildItem -LiteralPath $DataDir -Recurse -Force) {
        if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) { $reparseItems++ }
        if ((Get-BroadAclRuleCount -TargetPath $child.FullName) -gt 0) { $broadItems++ }
      }
    }
    Write-Output "pg_acl mode=$Mode checked=$($checked.Count) broadItems=$broadItems reparseItems=$reparseItems"
    if ($broadItems -gt 0 -or $reparseItems -gt 0) { exit 2 }
    exit 0
  }

  'status' {
    if (-not (Test-Path $DataDir)) {
      Write-Output "Cluster [$Mode] is not initialized ($DataDir)."
      exit 0
    }
    if ((Get-BroadAclRuleCount -TargetPath $DataDir) -gt 0) {
      Write-Warning "PostgreSQL runtime directory [$Mode] has broad Windows Allow ACL entries. Stop the cluster and harden permissions before continued use."
    }
    & $PgCtlExe -D $DataDir status
    & $PgReadyExe -h 127.0.0.1 -p $Port -d $DbName
  }

  'psql' {
    if (-not (Test-Path $DataDir)) {
      throw "Cluster [$Mode] not initialized. Run '-Action init -Mode $Mode' first."
    }
    if (-not $MigratorPass) {
      throw "Missing migration password in environment or .local\siriusos.env."
    }
    & $PgCtlExe -D $DataDir status *> $null
    if ($LASTEXITCODE -ne 0) {
      Start-PgDetached -ClusterDir $DataDir -ClusterLog $LogFile -ClusterPort $Port
    }
    $prevPw = $env:PGPASSWORD
    $env:PGPASSWORD = $MigratorPass
    try {
      & $PsqlExe -w -h 127.0.0.1 -p $Port -U $MigratorUser -d $DbName
      exit $LASTEXITCODE
    } finally {
      if ($null -eq $prevPw) {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
      } else {
        $env:PGPASSWORD = $prevPw
      }
    }
  }

  'stop' {
    if (-not (Test-Path $DataDir)) {
      Write-Output "Cluster [$Mode] is not initialized."
      exit 0
    }
    & $PgCtlExe -D $DataDir status *> $null
    if ($LASTEXITCODE -eq 0) {
      & $PgCtlExe -D $DataDir stop -m fast
    } else {
      Write-Output "Cluster [$Mode] is already stopped."
    }
  }

  'restart' {
    & $PgCtlExe -D $DataDir status *> $null
    if ($LASTEXITCODE -eq 0) {
      & $PgCtlExe -D $DataDir stop -m fast | Out-Null
    }
    Start-PgDetached -ClusterDir $DataDir -ClusterLog $LogFile -ClusterPort $Port
    & $PgReadyExe -h 127.0.0.1 -p $Port -d $DbName
  }

  'start' {
    if (-not (Test-Path $DataDir)) {
      throw "Cluster [$Mode] not initialized. Run '-Action init -Mode $Mode' first."
    }
    & $PgCtlExe -D $DataDir status *> $null
    if ($LASTEXITCODE -eq 0) {
      Write-Output "Cluster [$Mode] already running on 127.0.0.1:$Port"
      exit 0
    }
    Start-PgDetached -ClusterDir $DataDir -ClusterLog $LogFile -ClusterPort $Port
    & $PgReadyExe -h 127.0.0.1 -p $Port -d $DbName
  }

  'init' {
    if (-not $MigratorPass -or -not $AppPass) {
      throw "Set migration and app passwords in environment variables before running init."
    }
    if ($Port -eq 5432 -or $Port -eq 5433) {
      throw "Refusing to bind port $Port (reserved for pre-existing OS PostgreSQL services)."
    }

    New-Item -ItemType Directory -Path $LocalRoot -Force | Out-Null
    Protect-PrivateWindowsPath -TargetPath $LocalRoot -Directory
    if (Test-Path $DataDir) {
      Write-Output "Cluster [$Mode] already exists at $DataDir"
      exit 0
    }

    # Temporary bootstrap superuser password strictly for initdb setup; file deleted immediately after
    $BootstrapPass = $env:SIRIUSOS_PG_BOOTSTRAP_PASSWORD
    if (-not $BootstrapPass) {
      $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
      $bytes = New-Object byte[] 24
      $rng.GetBytes($bytes)
      $BootstrapPass = [Convert]::ToBase64String($bytes)
    }
    $PwFile = Join-Path $LocalRoot ".pwfile-$Mode.tmp"
    [System.IO.File]::WriteAllText($PwFile, $BootstrapPass, [System.Text.UTF8Encoding]::new($false))

    try {
      & $InitDbExe -D $DataDir -U sirius_bootstrap --pwfile=$PwFile --encoding=UTF8 --locale=C --auth=scram-sha-256 | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "initdb failed with exit code $LASTEXITCODE" }
      Protect-PrivateWindowsPath -TargetPath $DataDir -Directory
    } finally {
      Remove-Item $PwFile -ErrorAction SilentlyContinue
    }

    # Harden postgresql.conf strictly to loopback
    $ConfPath = Join-Path $DataDir 'postgresql.conf'
    Add-Content -Path $ConfPath -Value "`n# SiriusOS isolated local settings`nlisten_addresses = '127.0.0.1'`nport = $Port`npassword_encryption = scram-sha-256`ntimezone = 'UTC'`n"

    # Harden pg_hba.conf strictly to local loopback SCRAM-SHA-256
    $HbaPath = Join-Path $DataDir 'pg_hba.conf'
    $HbaContent = @"
# TYPE  DATABASE        USER            ADDRESS                 METHOD
host    all             all             127.0.0.1/32            scram-sha-256
host    all             all             ::1/128                 scram-sha-256
"@
    [System.IO.File]::WriteAllText($HbaPath, $HbaContent, [System.Text.UTF8Encoding]::new($false))

    # Start cleanly to create non-superuser migrator and least-privilege app roles + database
    Start-PgDetached -ClusterDir $DataDir -ClusterLog $LogFile -ClusterPort $Port
    Protect-PrivateWindowsPath -TargetPath $LogFile

    $prevPw = $env:PGPASSWORD
    $env:PGPASSWORD = $BootstrapPass
    try {
      $SetupSql = @'
SELECT format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'migrator_user', :'migrator_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'migrator_user') \gexec
SELECT format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'app_user', :'app_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') \gexec
'@
      $SetupSql | & $PsqlExe -w -h 127.0.0.1 -p $Port -U sirius_bootstrap -d postgres -v ON_ERROR_STOP=1 -v migrator_user="$MigratorUser" -v migrator_pass="$MigratorPass" -v app_user="$AppUser" -v app_pass="$AppPass" | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "Failed creating database roles." }

      $CreateDbSql = "SELECT format('CREATE DATABASE %I OWNER %I ENCODING ''UTF8''', :'db_name', :'migrator_user') WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name') \gexec"
      $CreateDbSql | & $PsqlExe -w -h 127.0.0.1 -p $Port -U sirius_bootstrap -d postgres -v ON_ERROR_STOP=1 -v db_name="$DbName" -v migrator_user="$MigratorUser" | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "Failed creating database $DbName." }

      $PrivSql = @'
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db_name') \gexec
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SELECT format('GRANT CONNECT ON DATABASE %I TO %I, %I', :'db_name', :'migrator_user', :'app_user') \gexec
SELECT format('GRANT ALL ON SCHEMA public TO %I', :'migrator_user') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I', :'migrator_user', :'app_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I', :'migrator_user', :'app_user') \gexec
'@
      $PrivSql | & $PsqlExe -w -h 127.0.0.1 -p $Port -U sirius_bootstrap -d $DbName -v ON_ERROR_STOP=1 -v db_name="$DbName" -v migrator_user="$MigratorUser" -v app_user="$AppUser" | Out-Null
      if ($LASTEXITCODE -ne 0) { throw "Failed configuring schema privileges." }
    } finally {
      $env:PGPASSWORD = $prevPw
    }

    Write-Output "Initialized SiriusOS PostgreSQL 18 [$Mode] cluster on 127.0.0.1:$Port (db=$DbName)."
  }
}
