#!/bin/bash
# Umstellung auf readsb mit MLAT. Vorher (einmal, als Nutzer auf dem Pi) die offiziellen Installer ausführen,
# siehe pi/ANLEITUNG.md, Abschnitt «MLAT». Dieses Skript verbindet danach readsb mit dem Luftlage-Server:
#   - eigener Decoder (luftlage-empfang) aus, readsb liefert /run/readsb/aircraft.json
#   - Server liest diese Datei, SDR-Freigabe stoppt und startet readsb statt des eigenen Decoders
# Zurück zum eigenen Decoder: sudo bash mlat_einrichten.sh zurueck
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "bitte mit sudo starten"; exit 1; }

DROP_S=/etc/systemd/system/luftlage-server.service.d
DROP_R=/etc/systemd/system/luftlage-rtltcp.service.d

if [ "${1:-}" = "zurueck" ]; then
    rm -f "$DROP_S/readsb.conf" "$DROP_R/readsb.conf"
    systemctl daemon-reload
    systemctl disable --now readsb || true
    systemctl enable --now luftlage-empfang
    systemctl restart luftlage-server
    echo "Eigener Decoder wieder aktiv."
    exit 0
fi

systemctl list-unit-files readsb.service >/dev/null 2>&1 || { echo "readsb fehlt: zuerst den readsb-Installer ausführen"; exit 1; }

# Standort der Antenne für readsb (MLAT braucht ihn genau, bitte auf 5 Dezimalstellen anpassen)
LAT=$(python3 -c "import json;c=json.load(open('/opt/luftlage/server/config.json'));a=c['defaults'].get('antenne',{});print(a.get('lat',47.0))")
LON=$(python3 -c "import json;c=json.load(open('/opt/luftlage/server/config.json'));a=c['defaults'].get('antenne',{});print(a.get('lon',8.25))")
if command -v readsb-set-location >/dev/null; then
    readsb-set-location "$LAT" "$LON"
fi

systemctl disable --now luftlage-empfang || true
mkdir -p "$DROP_S" "$DROP_R"
cat > "$DROP_S/readsb.conf" <<X
[Service]
Environment=ADSB_LOCAL_URL=file:///run/readsb/aircraft.json
Environment=LUFTLAGE_DECODER=readsb
X
cat > "$DROP_R/readsb.conf" <<X
[Unit]
Conflicts=readsb.service
X
systemctl daemon-reload
systemctl enable --now readsb
systemctl restart luftlage-server
echo "Umgestellt: readsb empfängt, Server liest /run/readsb/aircraft.json."
echo "Prüfen: systemctl status readsb adsblol-mlat adsbfi-mlat luftlage-server"
