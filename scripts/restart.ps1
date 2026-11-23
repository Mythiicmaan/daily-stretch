#Requires -Version 5.1
<#
.SYNOPSIS
    Restart Daily Stretch so it picks up new code (database updates run on start).

.DESCRIPTION
    Run from an ADMIN PowerShell window. Only this app's processes are stopped; your data
    is not touched.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\restart.ps1
#>
[CmdletBinding()]
param(
    [string]$DataDir = $(if ($env:STRETCH_DATA_DIR) { $env:STRETCH_DATA_DIR } else { 'C:\StretchData' }),
    [string]$TaskName = 'Daily Stretch',
    [int]$Port = 8767
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Admin)) {
    Write-Host 'Run this from an admin PowerShell window.' -ForegroundColor Red
    exit 1
}
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) {
    Write-Host "Scheduled task '$TaskName' not found. Run install.ps1 first." -ForegroundColor Red
    exit 1
}

$sistersBefore = Get-SisterHealth
if (-not (Stop-Stretch $TaskName $Port)) {
    Write-Host "Something is still using port $Port; not starting a second copy." -ForegroundColor Red
    exit 1
}
Start-ScheduledTask -TaskName $TaskName
$h = Wait-Healthy $Port
if ($h) {
    Write-Host "App restarted and answering (running as: $(Get-PortOwner $Port))." -ForegroundColor Green
    if ($h.backup.ok) { Write-Host "Backups OK (last: $([datetime]$h.backup.last_ok_at))" -ForegroundColor Green }
    else { Write-Host "Backups: $($h.backup.problem)" -ForegroundColor Yellow }
} else {
    Write-Host "The app did not answer. Copy this message to Claude and check $DataDir\logs\stretch.log and server.log" -ForegroundColor Red
    exit 1
}
Assert-SistersStillUp $sistersBefore
