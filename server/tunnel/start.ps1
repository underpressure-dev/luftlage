# Startet den Server und den Tunnel. Fenster offen lassen; Strg+C beendet beides.
$hier = Split-Path -Parent $MyInvocation.MyCommand.Path
$server = Split-Path -Parent $hier
$app = Start-Process python -ArgumentList "app.py" -WorkingDirectory $server -PassThru -NoNewWindow
try {
    cloudflared tunnel --config (Join-Path $hier "config.yml") run
} finally {
    Stop-Process -Id $app.Id -ErrorAction SilentlyContinue
}
