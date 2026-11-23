#Requires -Version 5.1
<#
.SYNOPSIS
    One-time setup so Daily Stretch runs 24/7 on this PC, before anyone signs in.

.DESCRIPTION
    Run from an ADMIN PowerShell window. Safe to run again (it updates what exists).
      1. Creates a standard (non-admin) local account, stretchsvc, that runs the app.
      2. Lets that account run scheduled tasks ("Log on as a batch job"), adding it to
         the accounts already there (never replacing them).
      3. Gives it Modify on the data and backup folders, Read on the code and Python.
      4. Registers the "Daily Stretch" scheduled task: at startup, whether or not anyone
         is signed in, restart on failure (3 tries, 1 minute apart).
      5. Makes a first backup, test-restores it, starts the app, and checks that it answers.
      6. Phones: `tailscale serve` on HTTPS port 10000 only. The other apps' ports (443,
         8443) are read before and after, and the script stops loudly if either changed.
      7. Checks that the other two apps (ports 8765, 8766) still answer if they did before.
    The app listens on 127.0.0.1 only. No firewall rules, port forwarding or power settings
    are changed.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
#>
[CmdletBinding()]
param(
    [string]$DataDir = $(if ($env:STRETCH_DATA_DIR) { $env:STRETCH_DATA_DIR } else { 'C:\StretchData' }),
    [string]$BackupDir = '',
    [string]$ServiceUser = 'stretchsvc',
    [string]$TaskName = 'Daily Stretch',
    [int]$Port = 8767,
    [int]$TailscalePort = 10000,
    [switch]$SkipTailscale,
    [switch]$ShowUserOnSignInScreen
)

$ErrorActionPreference = 'Stop'
$RepoDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'common.ps1')

# --------------------------------------------------------------------------- 0. checks
Step 'Checking prerequisites'
if (-not (Test-Admin)) {
    Stop-Install 'This must run as administrator. Right-click Windows PowerShell > Run as administrator.'
}
Ok 'Running as administrator'

$Python = Join-Path $RepoDir '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { Stop-Install "Virtual environment not found at $Python." }
$PyHome = Get-PythonHome $RepoDir
if (-not $PyHome -or -not (Test-Path $PyHome)) { Stop-Install "Python install folder not found: $PyHome" }
Ok "Python: $PyHome"

if (-not (Test-Path (Join-Path $DataDir 'stretch.db'))) { Stop-Install "No database at $DataDir\stretch.db. Run the app once first." }
if (-not (Test-Path (Join-Path $DataDir 'config.toml'))) { Stop-Install "No config at $DataDir\config.toml." }
Ok "Data folder: $DataDir"

# The backup folder comes from [backup] dir in the private config.toml.
if (-not $BackupDir) { $BackupDir = Get-BackupDir $Python $DataDir }
if (-not $BackupDir) { Stop-Install "Set [backup] dir in $DataDir\config.toml." }
$BackupDrive = Split-Path -Qualifier $BackupDir
if (-not (Test-Path "$BackupDrive\")) {
    Stop-Install "Backup drive $BackupDrive is not connected. Plug in the backup drive (it must show as $BackupDrive)."
}
Ok "Backup folder: $BackupDir (drive connected)"

Step 'Checking the other two apps before changing anything'
$sistersBefore = Get-SisterHealth
Show-SisterHealth $sistersBefore

$ts = if ($SkipTailscale) { '' } else { Get-TailscaleExe }
$serveBefore = $null
if ($ts) {
    $serveBefore = Get-ServeConfig $ts
    $protectedBefore = Get-ProtectedServe $serveBefore
    foreach ($p in $ProtectedServePorts) {
        Ok "Tailscale port $p before: $(if ($protectedBefore[$p]) { $protectedBefore[$p] } else { 'not served' })"
    }
}

$existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existingTask) {
    Note "Task '$TaskName' already exists; stopping it so it can be updated."
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
}
if (Test-Listening $Port) {
    $holders = @(Get-StretchProcesses)
    if (-not $holders) {
        Stop-Install "Something other than Daily Stretch is using port $Port. Close it and run this script again."
    }
    Note "Daily Stretch is already running (started by hand, PID $($holders.ProcessId -join ', '))."
    $answer = Read-Host '    Stop it so the scheduled task can take over? [Y/n]'
    if ($answer -and $answer -notmatch '^[Yy]') { Stop-Install 'Left the running copy alone.' }
    $holders | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 15 -and (Test-Listening $Port); $i++) { Start-Sleep -Seconds 1 }
    if (Test-Listening $Port) { Stop-Install "Port $Port is still in use." }
}
Ok "Port $Port is free"

# --------------------------------------------------------------------------- 1. account
Step "Setting up the standard (non-admin) account '$ServiceUser'"
$user = Get-LocalUser -Name $ServiceUser -ErrorAction SilentlyContinue
if ($user) {
    Note "Account '$ServiceUser' already exists. Enter its current password."
    $secure = Read-Host -AsSecureString "Password for $ServiceUser"
} else {
    Write-Host '    Choose a strong password (12+ characters) and save it in your password manager.'
    Write-Host '    Nobody signs in with this account; it only runs the app.'
    $secure = Read-Host -AsSecureString "New password for $ServiceUser"
    $again = Read-Host -AsSecureString 'Type it again'
    if ((ConvertTo-Plain $secure) -cne (ConvertTo-Plain $again)) { Stop-Install 'The two passwords did not match.' }
    if ((ConvertTo-Plain $secure).Length -lt 12) { Stop-Install 'Please use at least 12 characters.' }
    New-LocalUser -Name $ServiceUser -Password $secure -FullName 'Daily Stretch service' `
        -Description 'Runs Daily Stretch (not an admin)' `
        -PasswordNeverExpires -UserMayNotChangePassword -AccountNeverExpires | Out-Null
    Ok "Created account '$ServiceUser'"
}
# Standard user: member of Users (by SID, works in any Windows language), never Administrators.
Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $ServiceUser -ErrorAction SilentlyContinue
$admins = Get-LocalGroupMember -SID 'S-1-5-32-544' | Where-Object { $_.Name -like "*\$ServiceUser" }
if ($admins) { Stop-Install "'$ServiceUser' is an administrator. Remove it from Administrators first." }
Ok "'$ServiceUser' is a standard user"

$userListKey = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList'
if (-not $ShowUserOnSignInScreen) {
    New-Item -Path $userListKey -Force | Out-Null
    New-ItemProperty -Path $userListKey -Name $ServiceUser -Value 0 -PropertyType DWord -Force | Out-Null
    Ok 'Hidden from the sign-in screen'
}

# --------------------------------------------------------------------------- 2. batch logon right
Step "Allowing '$ServiceUser' to run scheduled tasks (Log on as a batch job)"
$sid = (New-Object Security.Principal.NTAccount($ServiceUser)).Translate([Security.Principal.SecurityIdentifier]).Value
# The other apps' tasks need their accounts to keep this right. Check before changing it.
$missing = @(Get-TaskAccountsWithoutBatchRight $TaskName)
if ($missing) {
    Stop-Install ("These scheduled tasks' accounts are missing 'Log on as a batch job', so they " +
        "would not start after a reboot: $($missing -join ', '). Nothing was changed for them. " +
        'Copy this window to Claude.')
}
$others = @(Get-PasswordTasks $TaskName | ForEach-Object { $_.TaskName })
if ($others.Count -lt 2) { Note "Expected to find the other two apps' tasks here; found $($others.Count)." }
Ok "The other scheduled tasks' accounts have the right ($($others.Count) checked: $($others -join ', '))"
$holdersBefore = @(Get-BatchLogonEntries).Count
if (Grant-BatchLogonRight $sid) {
    Ok "Allowed (added to the $holdersBefore entries already there; none removed)"
} else {
    Stop-Install 'The "Log on as a batch job" change did not work (see above).'
}
$missing = @(Get-TaskAccountsWithoutBatchRight $TaskName)
if ($missing) {
    Write-Host "`n    PROBLEM: after the change, these tasks' accounts lack the right: $($missing -join ', ')" -ForegroundColor Red
    Write-Host '    Copy this window to Claude.' -ForegroundColor Red
    exit 1
}
Ok "The other scheduled tasks' accounts still have the right"

# --------------------------------------------------------------------------- 3. folder permissions
Step "Setting folder permissions (only '$ServiceUser' entries are added)"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $DataDir 'logs') | Out-Null
$grants = @(
    @{ Path = $DataDir;   Right = '(OI)(CI)M';  Why = 'modify (database, config, logs)' },
    @{ Path = $BackupDir; Right = '(OI)(CI)M';  Why = 'modify (backups)' },
    @{ Path = $RepoDir;   Right = '(OI)(CI)RX'; Why = 'read and run (the code)' },
    @{ Path = $PyHome;    Right = '(OI)(CI)RX'; Why = 'read and run (Python, shared with the other apps)' }
)
foreach ($g in $grants) {
    icacls $g.Path /grant "${ServiceUser}:$($g.Right)" /T /C /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-Install "Could not set permissions on $($g.Path)." }
    Ok "$($g.Path): $($g.Why)"
}
if ($DataDir -ne 'C:\StretchData') {
    [Environment]::SetEnvironmentVariable('STRETCH_DATA_DIR', $DataDir, 'Machine')
    Ok "STRETCH_DATA_DIR set to $DataDir for all users"
}

# --------------------------------------------------------------------------- 4. scheduled task
Step "Registering scheduled task '$TaskName'"
$action = New-ScheduledTaskAction -Execute $Python -Argument '-m stretch' -WorkingDirectory $RepoDir
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$plain = ConvertTo-Plain $secure
try {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
        -User "$env:COMPUTERNAME\$ServiceUser" -Password $plain -RunLevel Limited -Force `
        -Description "Daily Stretch on 127.0.0.1:$Port (reached from phones via Tailscale)." | Out-Null
} catch {
    Stop-Install "Could not register the task. If '$ServiceUser' already existed, the password may be wrong. ($($_.Exception.Message))"
} finally {
    $plain = $null
}
Ok 'Runs at startup, whether or not anyone is signed in; restarts on failure (3 x 1 min)'

# --------------------------------------------------------------------------- 5. first backup, start, verify
Step "First backup to $BackupDir"
$env:STRETCH_DATA_DIR = $DataDir
& $Python -m stretch backup
if ($LASTEXITCODE -ne 0) { Note 'The first backup failed (see above). The app retries hourly and shows you a banner.' }
else {
    Ok 'Backup written'
    & $Python -m stretch check-backup
    if ($LASTEXITCODE -ne 0) { Note 'The test restore failed (see above).' } else { Ok 'Test restore passed' }
}
# Files the backup (run as you) just created must stay writable by the service account.
icacls $DataDir /grant "${ServiceUser}:(OI)(CI)M" /T /C /Q | Out-Null
icacls $BackupDir /grant "${ServiceUser}:(OI)(CI)M" /T /C /Q | Out-Null

Step 'Starting the app'
Start-ScheduledTask -TaskName $TaskName
$health = Wait-Healthy $Port
if (-not $health) {
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Stop-Install ("The app did not answer. Task result code: $($info.LastTaskResult). " +
        "Check $DataDir\logs\stretch.log and $DataDir\logs\server.log, and Task Scheduler > '$TaskName' > History.")
}
$owner = Get-PortOwner $Port
Ok "App is up at http://localhost:$Port (running as: $owner)"
if ($owner -and $owner -ne $ServiceUser) { Note "Expected it to run as $ServiceUser." }
if ($health.backup.ok) { Ok "Backups OK (last: $($health.backup.last_ok_at))" } else { Note "Backup status: $($health.backup.problem)" }

# --------------------------------------------------------------------------- 6. phones (Tailscale)
if ($SkipTailscale) {
    Note 'Skipped Tailscale (-SkipTailscale).'
} elseif (-not $ts) {
    Note 'Tailscale is not installed; skipped. Run this again after installing it.'
} else {
    Step "Phone access: tailscale serve on HTTPS port $TailscalePort only"
    $target = "http://127.0.0.1:$Port"
    if ((Get-ServeProxy $serveBefore $TailscalePort) -eq $target) {
        Ok "Port $TailscalePort already points at the app; nothing to change"
    } else {
        & $ts serve --bg "--https=$TailscalePort" $target | Out-Null
        if ($LASTEXITCODE -ne 0) { Stop-Install 'tailscale serve failed. Is Tailscale signed in and HTTPS turned on for the tailnet?' }
    }
    $serveAfter = Get-ServeConfig $ts
    $ours = Get-ServeProxy $serveAfter $TailscalePort
    if ($ours -ne $target) { Stop-Install "Port $TailscalePort is not pointing at the app (it shows: $ours)." }
    Ok "Port $TailscalePort -> $ours"
    Assert-ProtectedServeUnchanged $protectedBefore (Get-ProtectedServe $serveAfter)
    $url = Get-PhoneUrl $ts $TailscalePort
    if ($url) { Ok "Phones (signed in to Tailscale): $url" }
}

# --------------------------------------------------------------------------- 7. the other apps
Step 'Checking the other two apps again'
Assert-SistersStillUp $sistersBefore

Write-Host "`nAll set. Next: restart the PC and DON'T sign in for 2 minutes. Then sign in and run:" -ForegroundColor Cyan
Write-Host '    powershell -ExecutionPolicy Bypass -File .\scripts\check_service.ps1' -ForegroundColor Cyan
