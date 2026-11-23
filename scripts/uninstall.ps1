#Requires -Version 5.1
<#
.SYNOPSIS
    Undo install.ps1: remove the scheduled task, phone access on port 10000, and the
    service account's permissions.

.DESCRIPTION
    Run from an ADMIN PowerShell window. Your data and backups are NOT touched, and the
    other apps' Tailscale ports (443, 8443) are left alone (checked before and after).
    Add -RemoveUser to also delete the 'stretchsvc' account and its batch-logon right.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\uninstall.ps1 -RemoveUser
#>
[CmdletBinding()]
param(
    [string]$DataDir = $(if ($env:STRETCH_DATA_DIR) { $env:STRETCH_DATA_DIR } else { 'C:\StretchData' }),
    [string]$BackupDir = '',
    [string]$ServiceUser = 'stretchsvc',
    [string]$TaskName = 'Daily Stretch',
    [int]$Port = 8767,
    [int]$TailscalePort = 10000,
    [switch]$RemoveUser
)
$ErrorActionPreference = 'Stop'
$RepoDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Admin)) {
    Write-Host 'Run this from an admin PowerShell window.' -ForegroundColor Red
    exit 1
}
$sistersBefore = Get-SisterHealth

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-Stretch $TaskName $Port | Out-Null
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Ok "Removed scheduled task '$TaskName'"
}

$ts = Get-TailscaleExe
if ($ts) {
    $before = Get-ServeConfig $ts
    if ((Get-ServeProxy $before $TailscalePort) -eq "http://127.0.0.1:$Port") {
        # Only our port. Never `tailscale serve reset`: that would also remove 443 and 8443.
        & $ts serve "--https=$TailscalePort" off | Out-Null
        Ok "Turned off phone access on port $TailscalePort"
    }
    Assert-ProtectedServeUnchanged (Get-ProtectedServe $before) (Get-ProtectedServe (Get-ServeConfig $ts))
}

$PyHome = Get-PythonHome $RepoDir
if (-not $BackupDir) { $BackupDir = Get-BackupDir (Join-Path $RepoDir '.venv\Scripts\python.exe') $DataDir }
foreach ($p in @($DataDir, $BackupDir, $RepoDir, $PyHome)) {
    if ($p -and (Test-Path $p)) {
        # /remove:g takes away only this account's entries; nothing else changes.
        icacls $p /remove:g $ServiceUser /T /C /Q | Out-Null
        Ok "Removed '$ServiceUser' permissions from $p"
    }
}

if ($RemoveUser -and (Get-LocalUser -Name $ServiceUser -ErrorAction SilentlyContinue)) {
    $sid = (Get-LocalUser -Name $ServiceUser).SID.Value
    if (Revoke-BatchLogonRight $sid) { Ok "Removed only '$ServiceUser' from 'Log on as a batch job'" }
    else { Note "Could not update 'Log on as a batch job' (see above)." }
    $missing = @(Get-TaskAccountsWithoutBatchRight $TaskName)
    if ($missing) { Write-Host "    PROBLEM: these tasks' accounts lack 'Log on as a batch job': $($missing -join ', ')" -ForegroundColor Red }
    Remove-LocalUser -Name $ServiceUser
    Remove-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList' `
        -Name $ServiceUser -ErrorAction SilentlyContinue
    Ok "Removed account '$ServiceUser'. (Its empty profile folder under C:\Users can be deleted by hand.)"
}

Assert-SistersStillUp $sistersBefore
Write-Host 'Done. Data and backups were not touched.' -ForegroundColor Green
