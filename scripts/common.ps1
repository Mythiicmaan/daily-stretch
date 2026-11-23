# Shared helpers for install.ps1, uninstall.ps1, restart.ps1, restore.ps1, check_service.ps1.
# Dot-source it: . (Join-Path $PSScriptRoot 'common.ps1')
#
# Coexistence rules (this PC also runs two other apps on ports 8765 and 8766):
#   - stop only python.exe processes whose command line has "-m stretch"
#   - Tailscale: only HTTPS port 10000; never "tailscale serve reset"
#   - "Log on as a batch job": append or remove only this app's account
#   - folder permissions: grant or remove only this app's account; never reset or
#     change inheritance (the Python folder is shared)
#   - never change power settings

# Plain arrays and hashtables: an [ordered] dictionary would treat an int key as a position.
$SisterPorts = @(8765, 8766)
$SisterNames = @{ 8765 = 'Budget app'; 8766 = 'Network Watcher' }
$ProtectedServePorts = @(443, 8443)

function Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Ok([string]$Message) { Write-Host "    OK    $Message" -ForegroundColor Green }
function Note([string]$Message) { Write-Host "    NOTE  $Message" -ForegroundColor Yellow }
function Stop-Install([string]$Message) {
    Write-Host "`n    STOPPED: $Message" -ForegroundColor Red
    Write-Host '    Fix the above and run this script again (it is safe to re-run).' -ForegroundColor Red
    exit 1
}

function Test-Admin {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function ConvertTo-Plain([Security.SecureString]$Secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Test-Listening([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-PythonHome([string]$RepoDir) {
    $cfg = Join-Path $RepoDir '.venv\pyvenv.cfg'
    if (-not (Test-Path $cfg)) { return '' }
    return (Get-Content $cfg | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1) -replace '^\s*home\s*=\s*', ''
}

function Get-BackupDir([string]$Python, [string]$DataDir) {
    # [backup] dir from the private config.toml (empty when not set).
    $env:STRETCH_DATA_DIR = $DataDir
    return "$(& $Python -c 'from stretch.config import load_config; print(load_config().backup_dir or str())')".Trim()
}

# ---------------------------------------------------------------- this app's processes

function Get-StretchProcesses {
    # Only this app: python.exe started with "-m stretch". Needs admin to see other
    # accounts' command lines.
    return Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -like '*-m stretch*' }
}

function Stop-Stretch([string]$TaskName, [int]$Port) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    }
    Get-StretchProcesses | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 15 -and (Test-Listening $Port); $i++) { Start-Sleep -Seconds 1 }
    return -not (Test-Listening $Port)
}

function Wait-Healthy([int]$Port, [int]$Seconds = 60) {
    for ($i = 0; $i -lt ($Seconds / 2); $i++) {
        Start-Sleep -Seconds 2
        try {
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
            if ($r.status -eq 'ok' -and $r.app -eq 'daily-stretch') { return $r }
        } catch { }
    }
    return $null
}

function Get-PortOwner([int]$Port) {
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $listener) { return '' }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    return (Invoke-CimMethod -InputObject $proc -MethodName GetOwner -ErrorAction SilentlyContinue).User
}

# ---------------------------------------------------------------- the other two apps

function Test-Health([int]$Port) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -UseBasicParsing -TimeoutSec 5
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

function Get-SisterHealth {
    # Which of the other two apps answer right now: @{ 8765 = $true; 8766 = $false }
    $up = @{}
    foreach ($port in $SisterPorts) { $up[$port] = Test-Health $port }
    return $up
}

function Show-SisterHealth($Up) {
    foreach ($port in $SisterPorts) {
        if ($Up[$port]) { Ok "$($SisterNames[$port]) answers on port $port" }
        else { Note "$($SisterNames[$port]) is not answering on port $port (it was like that before; not touched)" }
    }
}

function Assert-SistersStillUp($Before) {
    # Anything that answered before must still answer (give it up to 30 seconds).
    $down = @()
    foreach ($port in $SisterPorts) {
        if (-not $Before[$port]) { continue }
        $ok = $false
        for ($i = 0; $i -lt 10 -and -not $ok; $i++) {
            $ok = Test-Health $port
            if (-not $ok) { Start-Sleep -Seconds 3 }
        }
        if ($ok) { Ok "$($SisterNames[$port]) still answers on port $port" }
        else { $down += "$($SisterNames[$port]) (port $port)" }
    }
    if ($down) {
        Write-Host "`n    PROBLEM: answered before this script and does not now: $($down -join ', ')" -ForegroundColor Red
        Write-Host '    This script never stops or changes those apps, but stop here and check them' -ForegroundColor Red
        Write-Host '    (copy this window to Claude).' -ForegroundColor Red
        exit 1
    }
}

# ---------------------------------------------------------------- "Log on as a batch job"

function Get-BatchLogonEntries {
    # The accounts/SIDs that currently hold SeBatchLogonRight, as written by secedit.
    $inf = Join-Path $env:TEMP ("stretch-rights-{0}.inf" -f [guid]::NewGuid())
    try {
        secedit /export /cfg $inf /areas USER_RIGHTS | Out-Null
        $line = Get-Content $inf | Where-Object { $_ -match '^\s*SeBatchLogonRight\s*=' } | Select-Object -First 1
        if (-not $line) { return @() }
        return @(($line -replace '^\s*SeBatchLogonRight\s*=\s*', '').Split(',') |
            ForEach-Object { $_.Trim() } | Where-Object { $_ })
    } finally {
        Remove-Item $inf -ErrorAction SilentlyContinue
    }
}

function Edit-BatchLogonRight([string]$Sid, [bool]$Grant) {
    # Appends or removes ONLY "*<Sid>" on the SeBatchLogonRight line; every other entry
    # (the other apps' accounts) is kept exactly as it was.
    $inf = Join-Path $env:TEMP ("stretch-rights-{0}.inf" -f [guid]::NewGuid())
    $sdb = Join-Path $env:TEMP ("stretch-rights-{0}.sdb" -f [guid]::NewGuid())
    try {
        secedit /export /cfg $inf /areas USER_RIGHTS | Out-Null
        $lines = @(Get-Content $inf)
        $idx = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*SeBatchLogonRight\s*=') { $idx = $i } }
        $has = $idx -ge 0 -and $lines[$idx] -match ([regex]::Escape("*$Sid") + '(?![\d-])')
        if ($Grant -eq $has) { return $true }
        if ($Grant) {
            if ($idx -ge 0) {
                $lines[$idx] = $lines[$idx].TrimEnd() + ",*$Sid"
            } else {
                $at = [array]::IndexOf($lines, '[Privilege Rights]')
                if ($at -lt 0) { return $false }
                $before = @($lines[0..$at])
                $after = if ($at -lt $lines.Count - 1) { @($lines[($at + 1)..($lines.Count - 1)]) } else { @() }
                $lines = $before + @("SeBatchLogonRight = *$Sid") + $after
            }
        } else {
            $lines[$idx] = ($lines[$idx] -replace (',?\*' + [regex]::Escape($Sid) + '(?![\d-])'), '') -replace '=\s*,', '= '
        }
        Set-Content -Path $inf -Value $lines -Encoding Unicode
        secedit /configure /db $sdb /cfg $inf /areas USER_RIGHTS | Out-Null
        return ($LASTEXITCODE -eq 0)
    } finally {
        Remove-Item $inf, $sdb, ($sdb -replace '\.sdb$', '.jfm') -ErrorAction SilentlyContinue
    }
}

function Grant-BatchLogonRight([string]$Sid) {
    $before = Get-BatchLogonEntries
    if (-not (Edit-BatchLogonRight $Sid $true)) { return $false }
    $after = Get-BatchLogonEntries
    $lost = @($before | Where-Object { $after -notcontains $_ })
    if ($lost) {
        Write-Host "    PROBLEM: these lost 'Log on as a batch job': $($lost -join ', ')" -ForegroundColor Red
        return $false
    }
    return ($after -contains "*$Sid")
}

function Revoke-BatchLogonRight([string]$Sid) {
    $before = Get-BatchLogonEntries
    if (-not (Edit-BatchLogonRight $Sid $false)) { return $false }
    $after = Get-BatchLogonEntries
    $lost = @($before | Where-Object { $_ -ne "*$Sid" -and $after -notcontains $_ })
    if ($lost) {
        Write-Host "    PROBLEM: these lost 'Log on as a batch job': $($lost -join ', ')" -ForegroundColor Red
        return $false
    }
    return $true
}

# ---------------------------------------------------------------- Tailscale

function Get-TailscaleExe {
    $default = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path $default) { return $default }
    $cmd = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return ''
}

function Get-ServeConfig([string]$Ts) {
    $raw = & $Ts serve status --json 2>$null
    if (-not $raw) { return $null }
    return ($raw | Out-String | ConvertFrom-Json)
}

function Get-ServeProxy($Config, [int]$Port) {
    # The proxy target served at https://<this PC>:<Port>/ (empty when nothing is).
    if (-not $Config -or -not $Config.Web) { return '' }
    foreach ($site in $Config.Web.PSObject.Properties) {
        if ($site.Name -like "*:$Port") {
            $root = $site.Value.Handlers.PSObject.Properties | Where-Object { $_.Name -eq '/' }
            if ($root) { return [string]$root.Value.Proxy }
        }
    }
    return ''
}

function Get-ProtectedServe($Config) {
    # What the other apps' Tailscale ports point at: @{ 443 = '...'; 8443 = '...' }
    $map = @{}
    foreach ($p in $ProtectedServePorts) { $map[$p] = Get-ServeProxy $Config $p }
    return $map
}

function Assert-ProtectedServeUnchanged($Before, $After) {
    $changed = @()
    foreach ($p in $ProtectedServePorts) {
        if ($Before[$p] -ne $After[$p]) { $changed += "port ${p}: '$($Before[$p])' -> '$($After[$p])'" }
        else { Ok "Tailscale port $p unchanged ($(if ($After[$p]) { $After[$p] } else { 'not served' }))" }
    }
    if ($changed) {
        Write-Host "`n    PROBLEM: the other apps' Tailscale settings changed: $($changed -join '; ')" -ForegroundColor Red
        Write-Host '    Put them back with:  tailscale serve --bg --https=<port> <target>' -ForegroundColor Red
        Write-Host '    (copy this window to Claude).' -ForegroundColor Red
        exit 1
    }
}

function Get-PhoneUrl([string]$Ts, [int]$Port) {
    $status = & $Ts status --json 2>$null | Out-String | ConvertFrom-Json
    $dns = if ($status) { [string]$status.Self.DNSName } else { '' }
    if (-not $dns) { return '' }
    return "https://$($dns.TrimEnd('.')):$Port"
}
