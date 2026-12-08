# Richtet den Cloudflare Tunnel einmalig ein.
# Voraussetzung: cloudflared installiert, Cloudflare-Konto, Domain bei Cloudflare.
# Aufruf:  .\einrichten.ps1 -Hostname luftlage.deine-domain.ch
param(
    [Parameter(Mandatory = $true)][string]$Hostname,
    [string]$Name = "luftlage"
)
$ErrorActionPreference = "Stop"
$hier = Split-Path -Parent $MyInvocation.MyCommand.Path
$cf = Join-Path $env:USERPROFILE ".cloudflared"

# 1. Anmelden (öffnet den Browser, dort die Domain wählen). Nur beim ersten Mal nötig.
if (-not (Test-Path (Join-Path $cf "cert.pem"))) { cloudflared tunnel login }

# 2. Tunnel anlegen, falls es ihn noch nicht gibt
$liste = cloudflared tunnel list --output json | ConvertFrom-Json
$t = $liste | Where-Object { $_.name -eq $Name } | Select-Object -First 1
if (-not $t) {
    cloudflared tunnel create $Name
    $liste = cloudflared tunnel list --output json | ConvertFrom-Json
    $t = $liste | Where-Object { $_.name -eq $Name } | Select-Object -First 1
}
$id = $t.id
$cred = Join-Path $cf "$id.json"

# 3. DNS-Eintrag für den Hostnamen auf den Tunnel zeigen lassen
cloudflared tunnel route dns $Name $Hostname

# 4. config.yml aus der Vorlage
$vorlage = Get-Content (Join-Path $hier "config.example.yml") -Raw
$cfg = $vorlage.Replace("TUNNEL_ID", $id).Replace("CREDENTIALS_PFAD", $cred).Replace("HOSTNAME", $Hostname)
Set-Content -Path (Join-Path $hier "config.yml") -Value $cfg -Encoding utf8

Write-Host ""
Write-Host "Fertig. Serveradresse für die Geräte:  https://$Hostname"
Write-Host "Starten mit:  .\start.ps1"
