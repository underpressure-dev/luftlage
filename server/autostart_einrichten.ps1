# Richtet einmalig die Aufgabe "Luftlage" ein: startet autostart.ps1 beim Anmelden dieses Benutzers.
# Keine Administratorrechte nötig. Entfernen:  Unregister-ScheduledTask -TaskName Luftlage
$skript = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "autostart.ps1"
$aktion = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$skript`""
$ausloeser = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$einst = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Luftlage" -Action $aktion -Trigger $ausloeser -Settings $einst `
    -Description "Luftlage-Server und Empfänger für die E-Paper-Anzeigen" -Force | Out-Null
Write-Host "Aufgabe Luftlage eingerichtet: startet beim Anmelden."
