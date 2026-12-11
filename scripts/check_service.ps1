#Requires -Version 5.1
<#
.SYNOPSIS
    Show whether Daily Stretch is running as a background service, how backups are doing,
    and whether phone access (and the other two apps) are fine. Changes nothing.
    Works without admin (some details need admin and are skipped otherwise).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\check_service.ps1
#>
[CmdletBinding()]
param(
    [string]$DataDir = $(if ($env:STRETCH_DATA_DIR) { $env:STRETCH_DATA_DIR } else { 'C:\StretchData' }),
    [string]$TaskName = 'Daily Stretch',
    [int]$Port = 8767,
    [int]$TailscalePort = 10000
)
. (Join-Path $PSScriptRoot 'common.ps1')

$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
$signIn = (Get-Process -Name explorer -ErrorAction SilentlyContinue | Sort-Object StartTime | Select-Object -First 1).StartTime
Write-Host "PC started:        $boot"
# When your Windows session began, not when you typed your PIN: after a restart, Windows can
# sign you in by itself and wait at the lock screen.
Write-Host "Session started:   $signIn  (Windows may do this itself after a restart)"

try {
    $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
    Write-Host "Task last started: $($info.LastRunTime)  (result $($info.LastTaskResult); 267009 = running)"
} catch {
    Write-Host 'Task details:      need an admin window (or the task is not installed).' -ForegroundColor Yellow
}

# Find the app by the process listening on the port. (Without admin, Windows hides other
# accounts' command lines, so matching on "-m stretch" would miss the service.)
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $owner = (Invoke-CimMethod -InputObject $proc -MethodName GetOwner -ErrorAction SilentlyContinue).User
    if (-not $owner) { $owner = 'another account (run as admin to see which)' }
    Write-Host "App process:       running since $($proc.CreationDate) as $owner"
    if ($signIn -and $proc.CreationDate -lt $signIn) {
        Write-Host '  -> Started before your session: startup without sign-in works.' -ForegroundColor Green
    } elseif ($signIn -and ($signIn - $boot).TotalSeconds -lt 90) {
        # Windows signed in by itself right after boot (automatic restart sign-on), so the
        # order of the two can't prove anything. The task's "At startup" trigger doesn't
        # depend on anyone signing in.
        Write-Host '  -> Windows opened a session by itself at boot, so this check is inconclusive.' -ForegroundColor Yellow
        Write-Host '     The task starts "At startup" either way.' -ForegroundColor Yellow
    }
} else {
    Write-Host "App process:       nothing is listening on port $Port" -ForegroundColor Red
}

try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 5
    Write-Host "Health:            $($h.status) (version $($h.version), commit $($h.commit))" -ForegroundColor Green
    if (-not $h.backup.configured) { Write-Host 'Backups:           not set up ([backup] dir in config.toml)' -ForegroundColor Yellow }
    elseif ($h.backup.ok) { Write-Host "Backups:           OK, last $([datetime]$h.backup.last_ok_at)" -ForegroundColor Green }
    else { Write-Host "Backups:           PROBLEM: $($h.backup.problem)" -ForegroundColor Red }
} catch {
    Write-Host "Health:            no answer on http://127.0.0.1:$Port" -ForegroundColor Red
}

$ts = Get-TailscaleExe
if ($ts) {
    $serve = Get-ServeConfig $ts
    $ours = Get-ServeProxy $serve $TailscalePort
    if ($ours -eq "http://127.0.0.1:$Port") { Write-Host "Phones (:$TailscalePort):  -> $ours" -ForegroundColor Green }
    else { Write-Host "Phones (:$TailscalePort):  $(if ($ours) { "-> $ours (unexpected)" } else { 'not set up' })" -ForegroundColor Yellow }
    foreach ($p in $ProtectedServePorts) {
        $t = Get-ServeProxy $serve $p
        Write-Host ("Other app (:{0}):  {1}" -f $p, $(if ($t) { "-> $t" } else { 'not served' }))
    }
}
foreach ($port in $SisterPorts) {
    if (Test-Health $port) { Write-Host "$($SisterNames[$port]):  answering on port $port" -ForegroundColor Green }
    else { Write-Host "$($SisterNames[$port]):  not answering on port $port" -ForegroundColor Yellow }
}

foreach ($name in @('watch.log', 'stretch.log', 'server.log')) {
    $log = Join-Path $DataDir "logs\$name"
    if (Test-Path $log) {
        Write-Host "`nLast lines of $log"
        Get-Content $log -Tail 6 | ForEach-Object { Write-Host "  $_" }
    }
}
