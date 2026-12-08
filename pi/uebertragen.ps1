# Kopiert das Projekt vom Laptop auf den Pi (über SSH) und startet dort die Einrichtung.
# Aufruf:  .\pi\uebertragen.ps1 -Pi luftlage.local -Nutzer michael
param(
    [string]$Pi = "luftlage.local",
    [Parameter(Mandatory = $true)][string]$Nutzer
)
$ErrorActionPreference = "Stop"
$wurzel = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $wurzel
# Ohne Bilder, Zwischenstände und FlightGear-Rohdaten (die fertigen Seitenansichten kommen mit)
$weg = @("--exclude=*.png", "--exclude=__pycache__", "--exclude=server/modelle/roh", "--exclude=receiver/*.log",
         "--exclude=receiver/aircraft.json", "--exclude=.git", "--exclude=console", "--exclude=staender",
         "--exclude=server/tracker_v1.py", "--exclude=server/tracker_v2.py", "--exclude=server/tunnel/config.yml")
tar -czf "$env:TEMP\luftlage.tgz" @weg server receiver pi
scp "$env:TEMP\luftlage.tgz" "${Nutzer}@${Pi}:/tmp/luftlage.tgz"
# Tunnel vom Laptop übernehmen (Anmeldung und Zugangsdaten), damit die Adresse der Geräte gleich bleibt
$cf = Join-Path $env:USERPROFILE ".cloudflared"
if (Test-Path $cf) {
    ssh "${Nutzer}@${Pi}" "mkdir -p ~/.cloudflared && chmod 700 ~/.cloudflared"
    scp (Get-ChildItem $cf -File | Where-Object { $_.Extension -in ".json", ".pem" }).FullName "${Nutzer}@${Pi}:~/.cloudflared/"
}
# Daten, die auf dem Pi weiterleben (Einstellungen der Steuerseite, Schlüssel, Gelerntes), nur beim ersten Mal mitgeben
$daten = "server/config.json server/schluessel.json server/geheim.json server/bekannte_flugzeuge.json server/ortung_k.json server/ereignisse.json server/boden.json server/aktivitaet.json server/flugwege.npz server/ortung_sektoren.json"
$aus = ($daten.Split(" ") | ForEach-Object { "--exclude=$_" }) -join " "
ssh -t "${Nutzer}@${Pi}" "sudo mkdir -p /opt/luftlage && sudo tar -xzf /tmp/luftlage.tgz -C /opt/luftlage $aus && sudo tar -xzf /tmp/luftlage.tgz -C /opt/luftlage --skip-old-files $daten 2>/dev/null; sudo bash /opt/luftlage/pi/installieren.sh"
