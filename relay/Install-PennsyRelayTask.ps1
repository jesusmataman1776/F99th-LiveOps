# Run elevated on Pennsylvania. Stop the existing foreground relay first.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][System.Net.IPAddress]$Bind,
    [Parameter(Mandatory=$true)][System.Net.IPAddress]$AllowClient,
    [Parameter(Mandatory=$true)][string]$SavedGames,
    [string]$RelayPath = 'C:\F99th\LiveOps\pennsy_feed.py',
    [string]$PythonPath
)
$ErrorActionPreference = 'Stop'
$task = 'F99th-Pennsy-LiveOps-Relay'
if ($Bind.Equals($AllowClient)) { throw 'Use distinct tailnet addresses.' }
foreach ($ip in @($Bind, $AllowClient)) {
    $b = $ip.GetAddressBytes()
    if ($b.Length -ne 4 -or $b[0] -ne 100 -or $b[1] -lt 64 -or $b[1] -gt 127) {
        throw 'Use private Tailscale IPv4 addresses.'
    }
}
if (-not (Test-Path -LiteralPath $RelayPath -PathType Leaf)) { throw 'Relay not found.' }
if (-not (Test-Path -LiteralPath $SavedGames -PathType Container)) { throw 'DCS profile not found.' }
$RelayPath = (Resolve-Path -LiteralPath $RelayPath).Path
$SavedGames = (Resolve-Path -LiteralPath $SavedGames).Path
if (-not $PythonPath) {
    $PythonPath = (& py -3 -c 'import sys; print(sys.executable)' | Select-Object -Last 1)
    if ($LASTEXITCODE -ne 0) { throw 'Python lookup failed. Supply -PythonPath.' }
}
$PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) { throw 'Task already exists; inspect it first.' }
if (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue) { throw 'Stop the existing relay first.' }
$account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$cred = Get-Credential -UserName $account -Message 'Enter Windows account password (not PIN) for unattended relay startup.'
if (-not $cred) { throw 'Cancelled.' }
if ($cred.UserName -ne $account) { throw 'Use the current Windows account.' }
$relayArgs = '-u "{0}" --bind {1} --allow-client {2} --port 8766 --saved-games "{3}"' -f $RelayPath, $Bind, $AllowClient, $SavedGames
$action = New-ScheduledTaskAction -Execute $PythonPath -Argument $relayArgs -WorkingDirectory (Split-Path -Parent $RelayPath)
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -MultipleInstances IgnoreNew
try {
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -User $cred.UserName -Password ($cred.GetNetworkCredential().Password) -RunLevel Limited -Description 'Private read-only F99th telemetry relay' | Out-Null
} finally {
    Remove-Variable cred -ErrorAction SilentlyContinue
}
Start-ScheduledTask -TaskName $task
Write-Host "Start requested: $task"
Write-Host 'Verify port 8766 and fresh telemetry from Georgia; keep the firewall restricted.'
