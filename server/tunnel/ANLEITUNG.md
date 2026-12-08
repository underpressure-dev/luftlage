# Zugang von aussen über Cloudflare Tunnel

So holen Geräte ausserhalb deines Heimnetzes (Kommandant, Papa, weitere) ihr Bild von deinem Server.
Der Tunnel baut die Verbindung von deinem PC zu Cloudflare auf. Am Router wird kein Port geöffnet,
die Verbindung ist HTTPS.

## Was von aussen erreichbar ist

| Weg | Von aussen |
|---|---|
| `/d/<gerät>.bin`, `/api/state/<gerät>`, `/api/control/<gerät>` | nur mit dem Schlüssel des Geräts |
| Steuerseite, Simulator, Konfiguration | nein, nur im Heimnetz |

Die Regel gilt zweimal: Der Tunnel lässt nur die Gerätewege durch, und der Server prüft zusätzlich den Schlüssel.

## Einmalig einrichten

1. **Cloudflare-Konto** anlegen (gratis) auf cloudflare.com.
2. **Domain** bei Cloudflare: eine bestehende Domain dorthin umziehen oder bei Cloudflare eine kaufen.
   Für den Tunnel braucht es eine eigene Domain.
3. **cloudflared installieren:**
   ```powershell
   winget install --id Cloudflare.cloudflared
   ```
   Danach ein neues PowerShell-Fenster öffnen.
4. **Tunnel einrichten** (öffnet einmal den Browser zur Anmeldung, dort die Domain wählen):
   ```powershell
   cd L:\epaper-display\server\tunnel
   .\einrichten.ps1 -Hostname luftlage.deine-domain.ch
   ```
5. **Starten:**
   ```powershell
   .\start.ps1
   ```
   Das startet den Server und den Tunnel zusammen. Das Fenster offen lassen.

## Ein Gerät verbinden

1. Schlüssel anzeigen:
   ```powershell
   python L:\epaper-display\server\app.py --schluessel
   ```
2. Am Gerät die Taste D1 beim Einschalten 3 Sekunden halten. Das Display zeigt die Einrichtung.
3. Mit dem Handy ins WLAN **Luftlage-Einrichtung**, dort eintragen:
   - eigenes WLAN und Passwort
   - Serveradresse `https://luftlage.deine-domain.ch`
   - Gerätename, zum Beispiel `kommandant`
   - Geräteschlüssel aus Schritt 1
4. Speichern. Das Display holt danach sein erstes Bild.

Neue Geräte legst du in der Steuerseite an (oder in `config.json`). Beim nächsten Start bekommt jedes
neue Gerät automatisch einen Schlüssel.

## Wichtig

- Der PC mit dem Server muss laufen, sonst bleibt auf den Geräten das letzte Bild stehen.
- Schlüssel nie weitergeben ausser ins jeweilige Gerät. Ist einer bekannt geworden: den Eintrag in
  `server/schluessel.json` löschen, Server neu starten, neuen Schlüssel ins Gerät eintragen.
- `schluessel.json` und `tunnel/config.yml` gehören nicht ins Repo (stehen in `.gitignore`).
