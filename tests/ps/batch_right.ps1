# Exercise the batch-right helpers with secedit and Task Scheduler faked (no admin needed).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\..\scripts\common.ps1')

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$meName = $me.Name.Split('\')[-1]
$meSid = $me.User.Value
$fakeSvc = 'S-1-5-21-111-222-333-4444'

# The "policy": exported with a mix of *SIDs and plain names, as secedit does.
$global:Policy = @('*S-1-5-32-544', '*S-1-5-32-551', $meName)
$global:Written = $null

function secedit {
    $a = $args
    if ($a[0] -eq '/export') {
        $cfg = $a[$a.IndexOf('/cfg') + 1]
        Set-Content -Path $cfg -Encoding Unicode -Value @('[Unicode]', 'Unicode=yes', '[Privilege Rights]',
            'SeNetworkLogonRight = *S-1-1-0', ('SeBatchLogonRight = ' + ($global:Policy -join ',')))
    } else {
        $cfg = $a[$a.IndexOf('/cfg') + 1]
        $global:Written = @(Get-Content $cfg)
        $line = $global:Written | Where-Object { $_ -match '^SeBatchLogonRight' }
        $global:Policy = @(($line -replace '^SeBatchLogonRight\s*=\s*', '').Split(',') | Where-Object { $_ })
    }
    $global:LASTEXITCODE = 3  # "completed with warnings"
}

function Check($cond, $what) { if ($cond) { "PASS  $what" } else { "FAIL  $what"; $global:Failed = $true } }

$sids = Get-BatchLogonSids
Check ($sids -contains $meSid) 'a name in the export resolves to its SID'
Check ($sids -contains 'S-1-5-32-544') 'a *SID entry resolves'
Check ((ConvertTo-SidKey 'no-such-account-xyz') -eq 'name:no-such-account-xyz') 'unknown names are kept as text'

function Get-PasswordTasks($ExceptTask) {
    @([pscustomobject]@{ TaskName = 'Sister'; Principal = [pscustomobject]@{ UserId = $meName; LogonType = 'Password' } })
}
Check (@(Get-TaskAccountsWithoutBatchRight 'Daily Stretch').Count -eq 0) 'a task account listed by NAME counts as having the right'

$ok = Grant-BatchLogonRight $fakeSvc
Check $ok 'grant succeeds even though secedit exits 3'
Check ($global:Policy -contains "*$fakeSvc") 'our SID was appended'
Check ($global:Policy -contains $meName -and $global:Policy -contains '*S-1-5-32-551') 'every earlier entry kept as written'
Check (@($global:Written | Where-Object { $_ -match '^Se' }).Count -eq 1) 'the template holds only SeBatchLogonRight'
$global:Written = $null
Check (Grant-BatchLogonRight $fakeSvc) 'granting again is a no-op'
Check ($null -eq $global:Written) 'no secedit call when nothing changes'

Check (Revoke-BatchLogonRight $fakeSvc) 'revoke succeeds'
Check (-not ($global:Policy -contains "*$fakeSvc")) 'our SID removed'
Check ($global:Policy -contains $meName -and $global:Policy.Count -eq 3) 'others untouched by revoke'

$global:Policy = @('*S-1-5-32-544')
function Get-PasswordTasks($ExceptTask) {
    @([pscustomobject]@{ TaskName = 'Sister'; Principal = [pscustomobject]@{ UserId = 'no-such-account-xyz'; LogonType = 'Password' } })
}
Check (@(Get-TaskAccountsWithoutBatchRight 'Daily Stretch').Count -eq 1) 'a really missing account is still reported'

if ($global:Failed) { exit 1 }
