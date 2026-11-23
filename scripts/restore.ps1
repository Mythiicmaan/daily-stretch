#Requires -Version 5.1
<#
.SYNOPSIS
    Restore the database from a backup file.

.DESCRIPTION
    Run from an ADMIN PowerShell window (it stops and restarts the scheduled task).
    Asks for confirmation. The current database is renamed aside, never deleted.
    To only TEST a backup without touching anything:
        .\.venv\Scripts\python -m stretch check-backup <file>

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 X:\Backups\Stretch\daily\stretch-2027-01-31.db
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$BackupFile,
    [string]$DataDir = $(if ($env:STRETCH_DATA_DIR) { $env:STRETCH_DATA_DIR } else { 'C:\StretchData' }),
    [string]$ServiceUser = 'stretchsvc',
    [string]$TaskName = 'Daily Stretch',
    [int]$Port = 8767
)
$ErrorActionPreference = 'Stop'
$RepoDir = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoDir '.venv\Scripts\python.exe'
. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Path $BackupFile)) { Write-Host "Backup file not found: $BackupFile" -ForegroundColor Red; exit 1 }
$BackupFile = (Resolve-Path $BackupFile).Path
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task -and -not (Test-Admin)) {
    Write-Host 'Run this from an admin PowerShell window (it needs to stop the app).' -ForegroundColor Red
    exit 1
}

$env:STRETCH_DATA_DIR = $DataDir
& $Python -m stretch check-backup $BackupFile
if ($LASTEXITCODE -ne 0) { Write-Host 'That backup did not pass the test restore. Nothing changed.' -ForegroundColor Red; exit 1 }

Write-Host "This replaces $DataDir\stretch.db with:" -ForegroundColor Yellow
Write-Host "    $BackupFile ($((Get-Item $BackupFile).LastWriteTime))" -ForegroundColor Yellow
Write-Host 'Sessions and changes after that backup will not be in the restored database' -ForegroundColor Yellow
Write-Host '(the current database is kept as stretch-before-restore-<time>.db).' -ForegroundColor Yellow
if ((Read-Host 'Type RESTORE to continue') -cne 'RESTORE') { Write-Host 'Cancelled. Nothing changed.'; exit 1 }

if (-not (Stop-Stretch $TaskName $Port)) {
    Write-Host "The app is still running on port $Port (close any window running it). Nothing changed." -ForegroundColor Red
    if ($task) { Start-ScheduledTask -TaskName $TaskName }
    exit 1
}

& $Python -m stretch restore $BackupFile --yes
$ok = ($LASTEXITCODE -eq 0)
if ($task) {
    # The restored file was copied by you; keep it writable by the service account.
    icacls $DataDir /grant "${ServiceUser}:(OI)(CI)M" /T /C /Q | Out-Null
    Start-ScheduledTask -TaskName $TaskName
    if (Wait-Healthy $Port) { Write-Host 'App restarted and answering.' -ForegroundColor Green }
    else { Write-Host "App did not answer; check $DataDir\logs\stretch.log" -ForegroundColor Red; exit 1 }
}
if (-not $ok) { exit 1 }
Write-Host 'Restore complete.' -ForegroundColor Green
