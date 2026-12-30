# Runs the token-folder and token-file functions of agents/windows/install.ps1 with simulated takeown.exe, icacls.exe and Get-Acl,
# on real folders and links (PowerShell 7, Linux or Windows). Called by tests/test_agent_token.py; prints "ok <case>".
param([Parameter(Mandatory = $true)][string]$Installer)
$ErrorActionPreference = "Stop"

$ast = [Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$null, [ref]$null)
$wanted = "Remove-Link", "Test-TokenFolder", "Protect-TokenFolder", "Get-ServiceSid", "Test-TokenFile", "Protect-TokenFile"
foreach ($f in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
  if ($wanted -contains $f.Name) { . ([ScriptBlock]::Create($f.Extent.Text)) }
}
$keep = $ast.FindAll({ $args[0] -is [Management.Automation.Language.AssignmentStatementAst] -and $args[0].Left.Extent.Text -eq '$keepSids' }, $true) | Select-Object -First 1
. ([ScriptBlock]::Create($keep.Extent.Text))

$ADMINS = "S-1-5-32-544"; $SYSTEM = "S-1-5-18"; $USERS = "S-1-5-32-545"; $EVERYONE = "S-1-1-0"
$INTRUDER = "S-1-5-21-1111111111-2222222222-3333333333-1001"

# Simulated security descriptor of the token folder
function Reset-Acl([string]$Owner, [object[]]$Rules, [bool]$Protected = $false) {
  $script:Sd = @{ Owner = $Owner; Rules = @($Rules); Protected = $Protected }
  $script:Fail = @{}; $script:Calls = [Collections.ArrayList]@()
}
function Remove-Explicit([string]$Sid) { $script:Sd.Rules = @($script:Sd.Rules | Where-Object { -not ($_.Sid -eq $Sid -and -not $_.Inherited) }) }
function rule([string]$Sid, [bool]$Inherited) { [pscustomobject]@{ Sid = $Sid; Inherited = $Inherited } }

function takeown.exe {
  [void]$script:Calls.Add("takeown $args")
  if ($script:Fail.takeown) { $global:LASTEXITCODE = 1; return "ERROR" }
  if ($args -contains "/A") { $script:Sd.Owner = $ADMINS }
  $global:LASTEXITCODE = 0; "SUCCESS"
}
function icacls.exe {
  [void]$script:Calls.Add("icacls $args")
  $a = @($args)
  if ($a -contains "/remove") {
    if ($script:Fail.removeRefused) { $global:LASTEXITCODE = 5; return }
    if (-not $script:Fail.removeIgnored) {
      $sid = $a[$a.IndexOf("/remove") + 1].TrimStart("*")
      Remove-Explicit $sid
    }
  }
  if ($a -contains "/inheritance:r") {
    $script:Sd.Protected = $true
    $script:Sd.Rules = @($script:Sd.Rules | Where-Object { -not $_.Inherited })
  }
  if ($a -contains "/grant:r") {
    foreach ($g in $a[($a.IndexOf("/grant:r") + 1)..($a.Count - 1)]) {
      $sid = ($g -split ":")[0].TrimStart("*")
      Remove-Explicit $sid
      $script:Sd.Rules = @($script:Sd.Rules) + @(rule $sid $false)
    }
  }
  $global:LASTEXITCODE = 0
}
function Get-Acl([string]$LiteralPath) {
  $o = [pscustomobject]@{ AreAccessRulesProtected = $script:Sd.Protected }
  $o | Add-Member ScriptMethod GetOwner { param($t) [pscustomobject]@{ Value = $script:Sd.Owner } }
  $o | Add-Member ScriptMethod GetAccessRules { param($e, $i, $t)
    foreach ($r in $script:Sd.Rules) { [pscustomobject]@{ IdentityReference = [pscustomobject]@{ Value = $r.Sid } } } }
  $o
}

function Check([bool]$Cond, [string]$What) { if (-not $Cond) { throw "FAILED: $What (calls: $($script:Calls -join ' | '); rules: $(@($script:Sd.Rules | ForEach-Object { "$($_.Sid)/$($_.Inherited)" }) -join ', '))" } }
function Only-Kept { $sids = @($script:Sd.Rules | ForEach-Object Sid | Sort-Object -Unique); ($sids -join ",") -eq (($keepSids | Sort-Object) -join ",") }

$root = Join-Path ([IO.Path]::GetTempPath()) ("nc-token-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $root | Out-Null
try {
  # 1. Fresh install: the folder is created, owned by Administrators, SYSTEM and Administrators only
  $dir = Join-Path $root "fresh"
  Reset-Acl "S-1-5-21-1-2-3-500" @((rule $SYSTEM $true), (rule $ADMINS $true), (rule $USERS $true))
  Check (Protect-TokenFolder $dir) "fresh folder protected"
  Check (Test-Path -LiteralPath $dir -PathType Container) "folder created"
  Check ($script:Sd.Owner -eq $ADMINS -and $script:Sd.Protected -and (Only-Kept)) "fresh folder ACL"
  Check ($script:Calls[0] -like "takeown*") "ownership taken before the rights are set"
  "ok fresh"

  # 2. Folder created beforehand by another user, who added rights for himself and for everyone
  $dir = Join-Path $root "squatted"; New-Item -ItemType Directory -Path $dir | Out-Null
  Reset-Acl $INTRUDER @((rule $INTRUDER $false), (rule $EVERYONE $false), (rule $USERS $true), (rule $ADMINS $true)) $true
  Check (Protect-TokenFolder $dir) "squatted folder protected"
  Check ($script:Sd.Owner -eq $ADMINS) "owner is Administrators"
  Check (Only-Kept) "the intruder and Everyone lost their rights: $($script:Sd.Rules.Sid -join ',')"
  "ok squatted"

  # 3. A link put in place of the folder: the link goes, what it points to stays as it was
  $target = Join-Path $root "elsewhere"; New-Item -ItemType Directory -Path $target | Out-Null
  Set-Content -LiteralPath (Join-Path $target "keep.txt") -Value "untouched"
  $dir = Join-Path $root "linked"
  New-Item -ItemType SymbolicLink -Path $dir -Target $target | Out-Null
  Reset-Acl $INTRUDER @((rule $INTRUDER $false))
  Check (Protect-TokenFolder $dir) "linked folder replaced"
  $item = Get-Item -LiteralPath $dir -Force
  Check (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) "a real folder now"
  Check ((Get-Content -LiteralPath (Join-Path $target "keep.txt")) -eq "untouched") "target left alone"
  "ok link"

  # 4. A file link in place of the token file is removed, its target is not written
  $victim = Join-Path $root "victim.txt"; Set-Content -LiteralPath $victim -Value "original"
  $tokenFile = Join-Path $dir "agent-token"
  New-Item -ItemType SymbolicLink -Path $tokenFile -Target $victim | Out-Null
  Remove-Link $tokenFile
  [IO.File]::WriteAllText($tokenFile, "token")
  Check ((Get-Content -LiteralPath $victim) -eq "original") "link target not overwritten"
  Check (-not ((Get-Item -LiteralPath $tokenFile -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) "token is a plain file"
  "ok token-link"

  # 5. Anything that cannot be done means no token
  $dir = Join-Path $root "fresh"
  Reset-Acl $INTRUDER @((rule $INTRUDER $false)); $script:Fail.takeown = $true
  Check (-not (Protect-TokenFolder $dir)) "takeown refused"
  Reset-Acl $INTRUDER @((rule $INTRUDER $false)); $script:Fail.removeRefused = $true
  Check (-not (Protect-TokenFolder $dir)) "icacls /remove refused"
  Reset-Acl $INTRUDER @((rule $INTRUDER $false)); $script:Fail.removeIgnored = $true
  Check (-not (Protect-TokenFolder $dir)) "a right that stays is caught by the check"
  Reset-Acl $ADMINS @((rule $SYSTEM $false), (rule $ADMINS $false)) $false
  Check (-not (Test-TokenFolder $dir)) "inherited rights not protected"
  "ok refused"

  # 6. The token file gets its own rights, whatever its folder gives it
  $dir = Join-Path $root "fresh"; $file = Join-Path $dir "agent-token"
  [IO.File]::WriteAllText($file, "token")
  Reset-Acl "S-1-5-21-1-2-3-500" @((rule $SYSTEM $true), (rule $ADMINS $true), (rule $USERS $true))
  Check (Protect-TokenFile $file "") "token file protected"
  Check ($script:Sd.Owner -eq $ADMINS -and $script:Sd.Protected -and (Only-Kept)) "token file ACL: nothing inherited, SYSTEM and Administrators only"
  Check ($script:Calls[0] -like "takeown /F*agent-token /A") "ownership of the file taken first"
  Check (-not ($script:Calls -match "/grant:r \*:R")) "no reader granted when Alloy runs as SYSTEM"
  "ok file"

  # 7. Alloy under its own account: that account may read the token, nothing more
  $SVC = "S-1-5-21-1111111111-2222222222-3333333333-1002"
  Reset-Acl $ADMINS @((rule $SYSTEM $true), (rule $ADMINS $true))
  Check (Protect-TokenFile $file $SVC) "token file protected with a service account"
  Check ($script:Calls -contains "icacls $file /grant:r *${SVC}:R") "service account granted read only"
  Check (Test-TokenFile $file $SVC) "service account accepted"
  Check (-not (Test-TokenFile $file "")) "the same account is refused when Alloy runs as SYSTEM"
  Check ((Get-ServiceSid "LocalSystem") -eq "" -and (Get-ServiceSid "NT AUTHORITY\SYSTEM") -eq "" -and (Get-ServiceSid "") -eq "") "SYSTEM needs no reader"
  Check ((Get-ServiceSid "NT AUTHORITY\LocalService") -eq "S-1-5-19" -and (Get-ServiceSid "NT AUTHORITY\NetworkService") -eq "S-1-5-20") "built-in service accounts"
  Check ($null -eq (Get-ServiceSid "EXAMPLE\nc-no-such-account-1f3a")) "unknown account"
  "ok service"

  # 8. Anything that cannot be done on the file means no token
  Reset-Acl $INTRUDER @((rule $ADMINS $true)); $script:Fail.takeown = $true
  Check (-not (Protect-TokenFile $file "")) "takeown refused on the file"
  Reset-Acl $INTRUDER @((rule $INTRUDER $false), (rule $ADMINS $true))
  Check (-not (Protect-TokenFile $file "")) "a right given beforehand to someone else is caught by the check"
  Reset-Acl $ADMINS @((rule $SYSTEM $false), (rule $ADMINS $false)) $false
  Check (-not (Test-TokenFile $file "")) "inherited rights on the file not protected"
  Reset-Acl $ADMINS @((rule $SYSTEM $false), (rule $ADMINS $false)) $true
  Check (Test-TokenFile $file "") "a protected file passes"
  Check (-not (Test-TokenFile $dir "")) "a folder is not a token file"
  $victim2 = Join-Path $root "victim2.txt"; Set-Content -LiteralPath $victim2 -Value "original"
  $link2 = Join-Path $root "token-link2"; New-Item -ItemType SymbolicLink -Path $link2 -Target $victim2 | Out-Null
  Check (-not (Test-TokenFile $link2 "")) "a link is not a token file"
  "ok file-refused"
} finally {
  Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}
