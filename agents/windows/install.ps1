<#
  Installe l'agent Grafana Alloy (métriques + journaux d'événements) sur Windows Server 2016+ / Windows 10+.
  L'agent POUSSE ses données vers la supervision : aucun port à ouvrir sur le serveur.

  PowerShell en administrateur :
    Set-ExecutionPolicy -Scope Process Bypass
    .\install.ps1 -Server 10.10.0.50 -Token <JETON_DES_AGENTS>

  Options :
    -Token XXX        jeton des agents (AGENT_TOKEN du .env de la supervision, affiché à la fin de ./setup.sh)
    -Name SRV-XYZ     nom affiché (défaut : nom de l'ordinateur)
    -NoPing           ne pas autoriser le ping entrant (sinon la règle pare-feu "Echo Request" est activée)
#>
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [string]$Name = $env:COMPUTERNAME,
  [string]$Token = $env:NETCOCKPIT_AGENT_TOKEN,
  [switch]$NoPing
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Error "Lance PowerShell en tant qu'administrateur."; exit 1 }
if (-not $Name) { $Name = $env:COMPUTERNAME }   # -ArgumentList <supervision>,'',<jeton> avec Invoke-Command
if ($Token -and $Token -notmatch '^[A-Za-z0-9_-]{16,128}$') {
  Write-Error "Jeton invalide. Remplace <AGENT_TOKEN> par le jeton des agents : sur la machine de supervision, grep AGENT_TOKEN= .env dans le dossier de NetCockpit (il est aussi affiché à la fin de ./setup.sh)."
  exit 1
}
if (-not $Token) { Write-Warning "Sans -Token : l'agent n'est accepté que si la supervision n'exige pas encore le jeton (AGENT_AUTH=optional)." }

# IP utilisée pour joindre la supervision
# -Server accepte une IP ou un nom DNS (pratique pour changer d'adresse sans réinstaller)
$target = $Server
if ($Server -notmatch '^\d+\.\d+\.\d+\.\d+$') {
  try { $target = ([System.Net.Dns]::GetHostAddresses($Server) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1).IPAddressToString } catch { }
}
$ip = (Find-NetRoute -RemoteIPAddress $target -ErrorAction SilentlyContinue |
  Where-Object { $_.IPAddress } | Select-Object -First 1).IPAddress
Write-Host "==> $Name ($ip) -> supervision $Server"

# 1. Téléchargement et installation silencieuse d'Alloy : la version testée avec NetCockpit, vérifiée par son empreinte
#    (SHA256SUMS de la version sur github.com/grafana/alloy). Une version déjà installée, la même ou plus récente, est gardée.
$alloyVersion = "1.22.0"
$alloySha256 = "b3de884e65e8400cef1ee3079e99c6f2c125745723b40cb33236c63dd8029252"
$installed = $null
$alloyExe = Join-Path $env:ProgramFiles "GrafanaLabs\Alloy\alloy-windows-amd64.exe"
if (Test-Path $alloyExe) {
  try { if ((& $alloyExe --version 2>$null | Select-Object -First 1) -match 'v(\d+\.\d+\.\d+)') { $installed = [version]$Matches[1] } } catch { }
}
$tmp = Join-Path $env:TEMP ("alloy-install-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
if ($installed -and $installed -ge [version]$alloyVersion) {
  Write-Host "==> Alloy $installed déjà installé."
} else {
$zip = Join-Path $tmp "alloy.zip"
Write-Host "==> Téléchargement d'Alloy $alloyVersion..."
Invoke-WebRequest -UseBasicParsing -OutFile $zip `
  -Uri "https://github.com/grafana/alloy/releases/download/v$alloyVersion/alloy-installer-windows-amd64.exe.zip"
$got = (Get-FileHash -Algorithm SHA256 -Path $zip).Hash
if ($got -ne $alloySha256) {
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
  Write-Error "Le fichier d'Alloy téléchargé n'est pas celui attendu (empreinte $got) : rien n'a été installé."
  exit 1
}
Expand-Archive -Path $zip -DestinationPath $tmp -Force
$exe = Get-ChildItem $tmp -Filter "alloy-installer-windows-amd64.exe" -Recurse | Select-Object -First 1
Write-Host "==> Installation..."
$p = Start-Process -FilePath $exe.FullName -ArgumentList "/S", "/DISABLEREPORTING=yes" -Wait -PassThru
if ($p.ExitCode -ne 0) { Write-Error "Installation d'Alloy échouée (code $($p.ExitCode))"; exit 1 }
}

# 2. Jeton d'agent : dans un fichier lisible par SYSTEM (le service Alloy) et les administrateurs seulement.
#    Tout utilisateur peut créer un dossier dans C:\ProgramData : si C:\ProgramData\NetCockpit existait déjà, créé par
#    quelqu'un d'autre, son propriétaire pourrait rouvrir les droits et lire le jeton. Le script prend donc lui-même la
#    propriété du dossier (groupe Administrateurs), ne garde que SYSTEM et les administrateurs, et vérifie le résultat
#    avant d'écrire le jeton. Un lien (jonction, lien symbolique) posé à la place du dossier ou du fichier est retiré, sans
#    toucher à ce vers quoi il pointe. Le fichier du jeton reçoit ensuite ses propres droits (rien d'hérité), vérifiés eux
#    aussi : il reste protégé même si quelqu'un rouvre plus tard les droits du dossier.
$keepSids = @("S-1-5-18", "S-1-5-32-544")   # SYSTEM, Administrateurs (SID : indépendant de la langue du système)

function Remove-Link([string]$Path) {
  $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
  if (-not $item) { return }
  # non récursif : une jonction ou un lien est supprimé seul ; un vrai dossier non vide fait échouer (et arrête) le script
  if ($item.PSIsContainer) { [IO.Directory]::Delete($Path, $false) } else { [IO.File]::Delete($Path) }
}

function Test-TokenFolder([string]$Dir) {
  $item = Get-Item -LiteralPath $Dir -Force -ErrorAction SilentlyContinue
  if (-not $item -or -not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
  $acl = Get-Acl -LiteralPath $Dir
  if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne "S-1-5-32-544") { return $false }
  if (-not $acl.AreAccessRulesProtected) { return $false }
  $sids = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object { $_.IdentityReference.Value })
  return ($sids.Count -gt 0) -and -not ($sids | Where-Object { $keepSids -notcontains $_ })
}

function Protect-TokenFolder([string]$Dir) {
  $item = Get-Item -LiteralPath $Dir -Force -ErrorAction SilentlyContinue
  if ($item -and (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) { Remove-Link $Dir }
  New-Item -ItemType Directory -Force -Path $Dir | Out-Null
  # 1) propriétaire : le groupe Administrateurs (takeown /A l'impose, même si le dossier appartenait à un autre compte)
  & takeown.exe /F $Dir /A | Out-Null
  if ($LASTEXITCODE -ne 0) { return $false }
  # 2) rien d'hérité de C:\ProgramData, SYSTEM et Administrateurs en contrôle total
  & icacls.exe $Dir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
  if ($LASTEXITCODE -ne 0) { return $false }
  # 3) toute autre autorisation ajoutée avant (par l'ancien propriétaire) est retirée
  $others = @((Get-Acl -LiteralPath $Dir).GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) |
    ForEach-Object { $_.IdentityReference.Value } | Where-Object { $keepSids -notcontains $_ } | Sort-Object -Unique)
  foreach ($sid in $others) {
    & icacls.exe $Dir /remove "*$sid" | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
  }
  return (Test-TokenFolder $Dir)
}

function Get-ServiceSid([string]$RunAs) {
  # compte du service Alloy (« .\svc-alloy », « EXEMPLE\svc-alloy ») -> son SID ; SYSTEM (cas normal) -> rien à ajouter
  if (-not $RunAs -or $RunAs -match '^(LocalSystem|NT AUTHORITY\\SYSTEM)$') { return "" }
  if ($RunAs -match '^NT AUTHORITY\\Local ?Service$') { return "S-1-5-19" }     # comptes de service intégrés de Windows
  if ($RunAs -match '^NT AUTHORITY\\Network ?Service$') { return "S-1-5-20" }
  $name = $RunAs -replace '^\.\\', ($env:COMPUTERNAME + '\')
  try { return (New-Object Security.Principal.NTAccount $name).Translate([Security.Principal.SecurityIdentifier]).Value }
  catch { return $null }
}

function Test-TokenFile([string]$File, [string]$ReaderSid) {
  $item = Get-Item -LiteralPath $File -Force -ErrorAction SilentlyContinue
  if (-not $item -or $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
  $acl = Get-Acl -LiteralPath $File
  if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne "S-1-5-32-544") { return $false }
  if (-not $acl.AreAccessRulesProtected) { return $false }
  $allowed = @($keepSids) + @($ReaderSid | Where-Object { $_ })
  $sids = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object { $_.IdentityReference.Value })
  return ($sids.Count -gt 0) -and -not ($sids | Where-Object { $allowed -notcontains $_ })
}

function Protect-TokenFile([string]$File, [string]$ReaderSid) {
  # droits propres au fichier, sans compter sur ceux du dossier : propriétaire Administrateurs, rien d'hérité,
  # SYSTEM et Administrateurs en contrôle total, le compte du service Alloy (s'il n'est pas SYSTEM) en lecture seule
  & takeown.exe /F $File /A | Out-Null
  if ($LASTEXITCODE -ne 0) { return $false }
  & icacls.exe $File /inheritance:r /grant:r "*S-1-5-18:F" "*S-1-5-32-544:F" | Out-Null
  if ($LASTEXITCODE -ne 0) { return $false }
  if ($ReaderSid) {
    & icacls.exe $File /grant:r "*${ReaderSid}:R" | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
  }
  return (Test-TokenFile $File $ReaderSid)
}

$tokenDir = Join-Path $env:ProgramData "NetCockpit"
$tokenFile = Join-Path $tokenDir "agent-token"
$auth = ""
if ($Token) {
  if (-not (Protect-TokenFolder $tokenDir)) {
    Write-Error "Impossible de protéger le dossier $tokenDir (propriétaire Administrateurs, accès SYSTEM et administrateurs seulement) : le jeton n'a pas été écrit. Supprime ce dossier s'il ne vient pas de NetCockpit, puis relance le script."
    exit 1
  }
  # le service Alloy tourne en principe sous SYSTEM ; s'il a son propre compte, ce compte peut lire le jeton (lecture seule)
  $runAs = (Get-CimInstance Win32_Service -Filter "Name='Alloy'" -ErrorAction SilentlyContinue).StartName
  $readerSid = Get-ServiceSid $runAs
  if ($null -eq $readerSid) {
    Write-Error "Le service Alloy tourne sous le compte $runAs, introuvable : le jeton n'a pas été écrit. Remets le service sous le compte Système local, puis relance le script."
    exit 1
  }
  Remove-Link $tokenFile   # un fichier déjà là (ou un lien vers un autre fichier) est remplacé, jamais suivi
  [IO.File]::WriteAllText($tokenFile, $Token, (New-Object Text.UTF8Encoding $false))
  if (-not (Protect-TokenFile $tokenFile $readerSid)) {
    Remove-Item -LiteralPath $tokenFile -Force -ErrorAction SilentlyContinue
    Write-Error "Impossible de donner au fichier $tokenFile ses propres droits (propriétaire Administrateurs, accès SYSTEM et administrateurs seulement) : le jeton a été retiré. Relance le script ; si cela recommence, supprime le dossier $tokenDir puis relance-le."
    exit 1
  }
  $auth = 'bearer_token_file = "' + ($tokenFile -replace '\\', '/') + '"'
} else {
  Remove-Item $tokenFile -Force -ErrorAction SilentlyContinue
}

# 3. Configuration
$cfgDir = Join-Path $env:ProgramFiles "GrafanaLabs\Alloy"
$cfg = @'
// Généré par install.ps1 : supervision __SERVER__

// "memory" n'est plus activé par défaut dans les versions récentes d'Alloy : sans lui, pas de RAM
prometheus.exporter.windows "default" {
  enabled_collectors = ["cpu", "logical_disk", "memory", "net", "os", "service", "system"]
}

discovery.relabel "win" {
  targets = prometheus.exporter.windows.default.targets
  rule {
    target_label = "instance"
    replacement  = "__NAME__"
  }
  rule {
    target_label = "job"
    replacement  = "windows"
  }
}

prometheus.scrape "win" {
  targets         = discovery.relabel.win.output
  forward_to      = [prometheus.remote_write.main.receiver]
  scrape_interval = "30s"
}

prometheus.remote_write "main" {
  endpoint {
    url = "http://__SERVER__:9090/api/v1/write"
    __AUTH__
  }
  external_labels = {
    os = "windows",
    ip = "__IP__",
  }
}

loki.source.windowsevent "system" {
  eventlog_name          = "System"
  use_incoming_timestamp = true
  forward_to             = [loki.process.win.receiver]
  labels                 = { job = "windows", host = "__NAME__", channel = "System" }
}

loki.source.windowsevent "application" {
  eventlog_name          = "Application"
  use_incoming_timestamp = true
  forward_to             = [loki.process.win.receiver]
  labels                 = { job = "windows", host = "__NAME__", channel = "Application" }
}

// Niveau numérique Windows -> libellé (indépendant de la langue du système)
loki.process "win" {
  forward_to = [loki.write.main.receiver]
  stage.json {
    expressions = { lvl = "level", source = "source", event_id = "event_id" }
  }
  stage.template {
    source   = "lvl"
    template = "{{ if eq .Value \"1\" }}critical{{ else if eq .Value \"2\" }}error{{ else if eq .Value \"3\" }}warning{{ else }}info{{ end }}"
  }
  stage.labels {
    values = { level = "lvl", source = "source" }
  }
  stage.structured_metadata {
    values = { event_id = "event_id" }
  }
}

loki.write "main" {
  endpoint {
    url = "http://__SERVER__:3100/loki/api/v1/push"
    __AUTH__
  }
}
'@
$cfg = $cfg.Replace('__SERVER__', $Server).Replace('__NAME__', $Name).Replace('__IP__', "$ip").Replace('__AUTH__', $auth)
# UTF-8 sans BOM (Alloy refuse le BOM de PowerShell 5)
[IO.File]::WriteAllText((Join-Path $cfgDir "config.alloy"), $cfg, (New-Object Text.UTF8Encoding $false))

# 4. Ping entrant autorisé (sinon le serveur apparaît "injoignable" sur la carte)
if (-not $NoPing) {
  Get-NetFirewallRule -Name "FPS-ICMP4-ERQ-In*" -ErrorAction SilentlyContinue | Enable-NetFirewallRule
}

# 5. Redémarrage du service
Restart-Service -Name "Alloy"
Start-Sleep -Seconds 4

# La supervision accepte-t-elle cet agent ? (un envoi vide, refusé avec 401 si le jeton manque ou ne correspond pas)
$headers = @{}
if ($Token) { $headers["Authorization"] = "Bearer $Token" }
$accepted = $false
try {
  $accepted = $true
  Invoke-WebRequest -UseBasicParsing -Method Post -Uri "http://${Server}:3100/loki/api/v1/push" -Headers $headers `
    -ContentType "application/json" -Body '{"streams":[]}' -TimeoutSec 10 | Out-Null
} catch {
  $code = $null
  if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
  if ($code -eq 401) {
    Write-Error "La supervision refuse cet agent : jeton absent ou faux. Relance ce script avec -Token <AGENT_TOKEN> (sur la machine de supervision : grep AGENT_TOKEN= .env dans le dossier de NetCockpit)."
    exit 1
  } elseif (-not $code) {
    $accepted = $false
    Write-Warning "${Server}:3100 injoignable depuis ce serveur : vérifie le pare-feu (sortie vers les ports 9090 et 3100)."
  }
  # autre code (422 pour cet envoi vide) : la passerelle a laissé passer, seul 401 vient du jeton
}
if ($accepted) {
  if ($Token) { Write-Host "==> Jeton accepté par la supervision." -ForegroundColor Green }
  else { Write-Warning "Accepté sans jeton (la supervision ne l'exige pas encore) : à réinstaller avec -Token avant de l'exiger." }
}
$svc = Get-Service -Name "Alloy"
if ($svc.Status -eq "Running") {
  Write-Host "==> Alloy actif. '$Name' apparaîtra dans Grafana et sur la carte d'ici 1 minute." -ForegroundColor Green
} else {
  Write-Warning "Le service Alloy ne tourne pas. Journal : Observateur d'événements > Application (source Alloy)."
}
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
