# Startet Server und Empfänger im Hintergrund und startet sie neu, falls einer beendet wird.
# Wird von der Aufgabe "Luftlage" beim Anmelden gestartet (siehe autostart_einrichten.ps1).
# Protokolle: server\server.log und receiver\live.log (nicht im Repo).
# starten.py sorgt dafür, dass Python seine Pakete auch als geplante Aufgabe findet.
$server = Split-Path -Parent $MyInvocation.MyCommand.Path
$wurzel = Split-Path -Parent $server
$empf = Join-Path $wurzel "receiver"
$python = (Get-Command python -ErrorAction Stop).Source
$starter = Join-Path $server "starten.py"

function Start-Teil($skript, $log) {
    Start-Process -FilePath $python -ArgumentList "-u", "`"$starter`"", "`"$skript`"" -WorkingDirectory (Split-Path $skript) `
        -WindowStyle Hidden -RedirectStandardOutput ($log -replace '\.log$', '_ausgabe.log') -RedirectStandardError $log -PassThru
}

# Laufwerk L: kann beim Anmelden einen Moment später bereit sein
for ($i = 0; $i -lt 30 -and -not (Test-Path (Join-Path $server "app.py")); $i++) { Start-Sleep 5 }

$teile = @(
    @{ skript = (Join-Path $server "app.py"); log = (Join-Path $server "server.log"); p = $null },
    @{ skript = (Join-Path $empf "live.py");  log = (Join-Path $empf "live.log");     p = $null }
)
while ($true) {
    foreach ($t in $teile) {
        if (-not $t.p -or $t.p.HasExited) {
            $t.p = Start-Teil $t.skript $t.log
        }
    }
    Start-Sleep 30
}
