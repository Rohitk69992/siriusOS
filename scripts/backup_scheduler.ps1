<#
.SYNOPSIS
Manage SiriusOS automated daily backup scheduling in Windows Task Scheduler.

.DESCRIPTION
Inspects, shows exact commands for, installs, enables, disables, or removes a Windows Task Scheduler job
that invokes `python -m app.cli backup scheduled-run`. Never activates a persistent task without `-ConfirmInstall`.
Never stores or passes encryption passphrases or database passwords on the task command line.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('show-commands', 'status', 'install', 'enable', 'disable', 'remove')]
  [string]$Action,

  [string]$TaskName = 'SiriusOS-Backup-Daily',

  [ValidateSet('dev', 'test')]
  [string]$Target = 'dev',

  [string]$At = '03:00',

  [switch]$ApplyRetention,

  [switch]$ConfirmInstall
)

$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path $PSScriptRoot -Parent
$BackendDir = Join-Path $RepoRoot 'backend'
$PyExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
if (-not (Test-Path $PyExe)) {
  $PyExe = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}

if ($At -notmatch '^([01]\d|2[0-3]):([0-5]\d)$') {
  throw "Invalid -At time '$At'. Expected 24-hour HH:MM format."
}

$CliArgs = "-m app.cli backup scheduled-run --target $Target"
if ($ApplyRetention) {
  $CliArgs = "$CliArgs --apply-retention"
}

function Show-TaskCommands {
  Write-Output "Task Name: $TaskName"
  Write-Output "Command:   `"$PyExe`" $CliArgs"
  Write-Output "WorkDir:   $BackendDir"
  Write-Output "Schedule:  Daily at $At (StartWhenAvailable=True, MultipleInstances=IgnoreNew)"
  Write-Output ""
  Write-Output "Install:   powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action install -TaskName $TaskName -Target $Target -At $At -ConfirmInstall"
  Write-Output "Status:    powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action status -TaskName $TaskName"
  Write-Output "Disable:   powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action disable -TaskName $TaskName"
  Write-Output "Enable:    powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action enable -TaskName $TaskName"
  Write-Output "Remove:    powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action remove -TaskName $TaskName"
}

switch ($Action) {
  'show-commands' {
    Show-TaskCommands
  }

  'status' {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
      [pscustomobject]@{
        taskName = $TaskName
        installed = $false
        state = 'NotInstalled'
        lastRunTime = $null
        lastTaskResult = $null
        nextRunTime = $null
        numberOfMissedRuns = 0
      } | ConvertTo-Json
      exit 0
    }
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    [pscustomobject]@{
      taskName = $TaskName
      installed = $true
      state = [string]$task.State
      lastRunTime = if ($info.LastRunTime.Year -gt 1900) { $info.LastRunTime.ToString('o') } else { $null }
      lastTaskResult = $info.LastTaskResult
      nextRunTime = if ($info.NextRunTime.Year -gt 1900) { $info.NextRunTime.ToString('o') } else { $null }
      numberOfMissedRuns = $info.NumberOfMissedRuns
    } | ConvertTo-Json
  }

  'install' {
    if (-not $ConfirmInstall) {
      throw 'Refusing to install scheduled task without explicit -ConfirmInstall.'
    }
    if ($Target -eq 'dev' -and -not $env:SIRIUSOS_BACKUP_ROOT) {
      Write-Warning 'SIRIUSOS_BACKUP_ROOT is not set in the current environment; ensure .local\siriusos.env defines backup settings.'
    }
    $taskAction = New-ScheduledTaskAction -Execute $PyExe -Argument $CliArgs -WorkingDirectory $BackendDir
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet `
      -AllowStartIfOnBatteries `
      -DontStopIfGoingOnBatteries `
      -StartWhenAvailable `
      -MultipleInstances IgnoreNew `
      -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask `
      -TaskName $TaskName `
      -Action $taskAction `
      -Trigger $trigger `
      -Settings $settings `
      -Description 'SiriusOS consistent PostgreSQL + Private File Vault encrypted backup' `
      -Force | Out-Null
    Write-Output "Installed Windows Task Scheduler job '$TaskName' (Daily at $At, Target=$Target)."
  }

  'enable' {
    Enable-ScheduledTask -TaskName $TaskName | Out-Null
    Write-Output "Enabled scheduled task '$TaskName'."
  }

  'disable' {
    Disable-ScheduledTask -TaskName $TaskName | Out-Null
    Write-Output "Disabled scheduled task '$TaskName'."
  }

  'remove' {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Removed scheduled task '$TaskName'."
  }
}
