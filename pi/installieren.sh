#!/usr/bin/env bash
# Richtet den Raspberry Pi als Luftlage-Server ein: Empfang (RTL-SDR), Bildserver, Tunnel.
# Aufruf auf dem Pi, im Projektordner:  sudo bash pi/installieren.sh
# Mehrfach ausführbar: bereits Erledigtes wird übersprungen.
set -euo pipefail

ZIEL=/opt/luftlage
NUTZER=${SUDO_USER:-$(logname)}
QUELLE=$(cd "$(dirname "$0")/.." && pwd)

echo "== Pakete"
apt-get update
apt-get install -y python3 python3-numpy python3-scipy python3-pil rtl-sdr librtlsdr0 fonts-dejavu-core curl python3-pypdf poppler-utils

echo "== DVB-Treiber sperren (sonst belegt der Kernel den Stick)"
cat > /etc/modprobe.d/luftlage-rtlsdr.conf <<'X'
blacklist dvb_usb_rtl28xxu
blacklist rtl2832
blacklist rtl2830
X
modprobe -r dvb_usb_rtl28xxu 2>/dev/null || true
usermod -aG plugdev "$NUTZER"

echo "== Programm nach $ZIEL"
if [ "$QUELLE" != "$ZIEL" ]; then
    mkdir -p "$ZIEL"
    cp -a "$QUELLE/." "$ZIEL/"
fi
chown -R "$NUTZER":"$NUTZER" "$ZIEL"

echo "== cloudflared"
if ! command -v cloudflared >/dev/null; then
    # offizielles Paket-Repository von Cloudflare
    mkdir -p --mode=0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
    echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
        > /etc/apt/sources.list.d/cloudflared.list
    apt-get update && apt-get install -y cloudflared
fi

echo "== Freigabe des SDR aus der Steuerseite erlauben (nur diese zwei Befehle)"
cat > /etc/sudoers.d/luftlage <<X
$NUTZER ALL=(root) NOPASSWD: /bin/systemctl start luftlage-rtltcp, /bin/systemctl stop luftlage-rtltcp, /bin/systemctl start luftlage-empfang, /bin/systemctl start readsb
X
chmod 440 /etc/sudoers.d/luftlage
visudo -cf /etc/sudoers.d/luftlage

echo "== Dienste"
for d in luftlage-empfang luftlage-server luftlage-tunnel luftlage-rtltcp; do
    sed "s/__NUTZER__/$NUTZER/g" "$ZIEL/pi/$d.service" > "/etc/systemd/system/$d.service"
done
systemctl daemon-reload
if systemctl list-unit-files readsb.service >/dev/null 2>&1 && [ -f /etc/systemd/system/luftlage-server.service.d/readsb.conf ]; then
    systemctl enable --now luftlage-server          # mit MLAT: readsb empfängt, der eigene Decoder bleibt aus
else
    systemctl enable --now luftlage-empfang luftlage-server
fi
if [ -f "$ZIEL/server/tunnel/config.yml" ]; then
    systemctl enable --now luftlage-tunnel
else
    echo "Tunnel noch nicht eingerichtet: danach  bash $ZIEL/pi/tunnel_einrichten.sh luftlage.deine-domain.ch"
fi

echo
echo "Fertig. Steuerseite im Heimnetz:  http://$(hostname).local:8090/"
echo "Zustand:  systemctl status luftlage-empfang luftlage-server luftlage-tunnel"
