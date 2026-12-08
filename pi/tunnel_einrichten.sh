#!/usr/bin/env bash
# Cloudflare Tunnel auf dem Pi einrichten (einmalig, als normaler Nutzer, nicht mit sudo).
# Aufruf:  bash /opt/luftlage/pi/tunnel_einrichten.sh luftlage.deine-domain.ch
set -euo pipefail
HOST=${1:?Hostname fehlt, z. B. luftlage.deine-domain.ch}
NAME=luftlage
CF=$HOME/.cloudflared
HIER=/opt/luftlage/server/tunnel

# Anmelden: zeigt einen Link, den du auf dem Laptop öffnest und dort die Domain wählst
[ -f "$CF/cert.pem" ] || cloudflared tunnel login
cloudflared tunnel info "$NAME" >/dev/null 2>&1 || cloudflared tunnel create "$NAME"
ID=$(cloudflared tunnel list --output json | python3 -c "import json,sys; print(next(t['id'] for t in json.load(sys.stdin) if t['name']=='$NAME'))")
cloudflared tunnel route dns "$NAME" "$HOST"
sed -e "s|TUNNEL_ID|$ID|" -e "s|CREDENTIALS_PFAD|$CF/$ID.json|" -e "s|HOSTNAME|$HOST|" \
    "$HIER/config.example.yml" > "$HIER/config.yml"
sudo systemctl enable --now luftlage-tunnel
echo "Fertig. Serveradresse für die Geräte:  https://$HOST"
