# Read-only Windows inspection. Outputs categories and counts, never ACL identities or paths.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$StorageRoot,
    [string]$PostgresDataDir = ''
)
$ErrorActionPreference = 'Stop'
$storageItem = Get-Item -LiteralPath $StorageRoot
if (-not $storageItem.PSIsContainer) { throw 'Expected existing storage directory' }
$areas = [ordered]@{ root = $storageItem.FullName; temp = [IO.Path]::GetTempPath() }
foreach ($name in 'objects','staging','quarantine','runtime','maintenance') {
    $areas[$name] = Join-Path $storageItem.FullName $name
}
if ($env:SIRIUSOS_STORAGE_STAGING_ROOT) { $areas['staging'] = $env:SIRIUSOS_STORAGE_STAGING_ROOT }
if ($env:SIRIUSOS_STORAGE_QUARANTINE_ROOT) { $areas['quarantine'] = $env:SIRIUSOS_STORAGE_QUARANTINE_ROOT }
$ok = $true
foreach ($entry in $areas.GetEnumerator()) {
    if (-not (Test-Path -LiteralPath $entry.Value -PathType Container)) {
        Write-Output "$($entry.Key) missing"
        $ok = $false
        continue
    }
    $item = Get-Item -LiteralPath $entry.Value
    $linked = $false
    for ($ancestor = $item; $ancestor; $ancestor = $ancestor.Parent) {
        if ($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { $linked = $true; break }
    }
    if ($linked) { Write-Output "$($entry.Key) reparse-point detected"; $ok = $false; continue }
    $rules = (Get-Acl -LiteralPath $item.FullName).GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
    $broad = @($rules | Where-Object {
        $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -in
            'S-1-1-0','S-1-5-11','S-1-5-32-545','S-1-5-32-546'
    }).Count
    Write-Output "$($entry.Key) broadAllow=$broad inherited=$(@($rules | Where-Object IsInherited).Count)"
    if ($broad) { $ok = $false }
}
if ($PostgresDataDir) {
    if (-not (Test-Path -LiteralPath $PostgresDataDir -PathType Container)) {
        Write-Output 'postgres missing'
        $ok = $false
    } else {
        $pgRootItem = Get-Item -LiteralPath $PostgresDataDir
        $pgLinked = $false
        for ($ancestor = $pgRootItem; $ancestor; $ancestor = $ancestor.Parent) {
            if ($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { $pgLinked = $true; break }
        }
        $pgChildren = Get-ChildItem -LiteralPath $pgRootItem.FullName -Recurse -Force
        $pgReparse = @($pgChildren | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count
        $pgBroad = 0
        foreach ($node in @($pgRootItem) + @($pgChildren)) {
            $r = (Get-Acl -LiteralPath $node.FullName).GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
            $c = @($r | Where-Object {
                $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -in
                    'S-1-1-0','S-1-5-11','S-1-5-32-545','S-1-5-32-546'
            }).Count
            if ($c -gt 0) { $pgBroad++ }
        }
        if ($pgLinked -or $pgReparse -gt 0) {
            Write-Output "postgres reparse-point detected count=$pgReparse"
            $ok = $false
        } else {
            Write-Output "postgres broadItems=$pgBroad totalChecked=$($pgChildren.Count + 1)"
            if ($pgBroad -gt 0) { $ok = $false }
        }
    }
}
try {
    $volume = Get-BitLockerVolume -MountPoint $storageItem.PSDrive.Root -ErrorAction Stop
    if ($null -eq $volume -or $null -eq $volume.ProtectionStatus) { throw 'Unknown volume status' }
    Write-Output "volume protection=$($volume.ProtectionStatus) encryption=$($volume.VolumeStatus)"
} catch { Write-Output 'volume encryption status unavailable to this account' }
try {
    $defender = Get-MpComputerStatus
    Write-Output "host antivirus=$($defender.AntivirusEnabled) realTime=$($defender.RealTimeProtectionEnabled)"
} catch { Write-Output 'host antivirus status unavailable to this account' }
if (-not $ok) { exit 2 }
