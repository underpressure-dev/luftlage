# Raspberry Pi als Luftlage-Server

Der Pi läuft rund um die Uhr zuhause. An ihm hängt das SDR mit Antenne, er rechnet die Bilder für alle
Displays und hält den Tunnel nach aussen offen. Dein Laptop kann danach aus sein.

## Warum kein Pico

Ein Raspberry Pi **Pico** ist ein Mikrocontroller (wie der XIAO im Display): kein Linux, wenige
hundert KB Speicher, kein USB-Host für das SDR. Server, Relief und 3D-Seitenansichten brauchen einen
richtigen Rechner. Es braucht also einen **Raspberry Pi 5**. Die Picos bleiben für andere Bastelei.

## Einkaufsliste

| Teil | Empfehlung | Warum |
|---|---|---|
| Rechner | **Raspberry Pi 5, 4 GB** | Pi 4 geht knapp, der Empfang braucht Rechenleistung |
| Netzteil | **offizielles 27 W USB-C** (5,1 V, 5 A) | Mit schwächeren Netzteilen drosselt der Pi den USB-Strom für das SDR |
| Kühlung | **offizieller Active Cooler** | Läuft dauernd, bleibt so kühl und leise |
| Gehäuse | offizielles Pi-5-Gehäuse oder eines mit Platz für den Active Cooler | |
| Speicher | **microSD 32 GB, Klasse A2** (z. B. SanDisk Extreme) | Für Dauerbetrieb lieber eine Marken-Karte |
| Netzwerk | **LAN-Kabel** zum Router | Stabiler als WLAN, Pi steht idealerweise beim Router |
| SDR | dein vorhandener RTL-SDR-Stick mit Antenne | |
| Optional | kurzes USB-Verlängerungskabel | Der SDR-Stick wird warm und stört sonst die Nachbarbuchsen |

Du brauchst einmalig einen microSD-Kartenleser am Laptop.

## Bis der Pi da ist: alles vom PC

Es läuft schon heute alles auf dem Laptop (Server, Empfang, Tunnel mit `server/tunnel/start.ps1`).
Der Umzug später ändert für die Displays nichts: Sie kennen nur die Adresse
`https://luftlage.deine-domain.ch` und ihren Schlüssel. Beim Umzug kommen Schlüssel, Einstellungen
und der Tunnel mit; danach läuft der Tunnel nur noch auf dem Pi (auf dem Laptop beenden).

## Zusammenbauen (10 Minuten)

1. Active Cooler auf den Pi: die Wärmeleitpads sind schon drauf, Schutzfolie abziehen, die zwei
   Push-Pins in die Löcher neben dem Prozessor drücken, Lüfterstecker in die Buchse **FAN** stecken.
2. Pi ins Gehäuse.
3. microSD-Karte erst nach dem Beschreiben einsetzen (siehe unten).
4. LAN-Kabel einstecken, SDR in eine der **blauen** USB-3-Buchsen (oder per Verlängerung),
   Antenne möglichst hoch und mit freier Sicht, am besten am Fenster oder draussen.
5. Netzteil zuletzt einstecken. Der Pi hat keinen Schalter, er startet sofort.

## Karte beschreiben (am Laptop)

1. **Raspberry Pi Imager** installieren (raspberrypi.com/software) und öffnen.
2. Gerät: *Raspberry Pi 5*. Betriebssystem: *Raspberry Pi OS (other) > Raspberry Pi OS Lite (64-bit)*.
3. Bei *Einstellungen bearbeiten*:
   - Hostname: `luftlage`
   - Benutzername und Passwort festlegen (merken!)
   - Zeitzone `Europe/Zurich`, Tastatur `ch`
   - Reiter *Dienste*: **SSH aktivieren** (mit Passwort)
4. Schreiben, Karte in den Pi, Pi starten. Nach etwa 2 Minuten ist er im Netz.

## Software aufspielen (vom Laptop aus, ein Befehl)

Im Projektordner in PowerShell:

```powershell
.\pi\uebertragen.ps1 -Pi luftlage.local -Nutzer DEIN-BENUTZERNAME
```

Das kopiert Server und Empfänger auf den Pi, installiert alles Nötige und startet die Dienste.
Zweimal wird nach dem Passwort des Pi gefragt. Danach einmal neu starten, damit der SDR-Treiber
sauber frei ist:

```powershell
ssh DEIN-BENUTZERNAME@luftlage.local sudo reboot
```

Die Steuerseite ist dann im Heimnetz unter `http://luftlage.local:8090/` erreichbar.

## Tunnel einrichten (sobald Cloudflare-Konto und Domain da sind)

```powershell
ssh DEIN-BENUTZERNAME@luftlage.local
bash /opt/luftlage/pi/tunnel_einrichten.sh luftlage.deine-domain.ch
```

Es erscheint ein Link: auf dem Laptop öffnen, bei Cloudflare anmelden, Domain wählen. Fertig.

## MLAT: stumme Jets mit echter Position (wenn der Pi läuft)

Jets ohne ADS-B senden trotzdem Mode S. Hören mehrere Stationen dieselbe Antwort, rechnet das Netz aus
den Laufzeitunterschieden die Position (MLAT). Dafür muss dein Pi seine Rohdaten an adsb.lol und adsb.fi
liefern; im Gegenzug kommen die MLAT-Positionen zurück und erscheinen auf den Displays als «über MLAT».
Je mehr Stationen in der Zentralschweiz mitmachen, desto öfter klappt das.

Die Installer stammen von den Projekten selbst. Auf dem Pi, nacheinander (jeder fragt kurz nach
Standort und Höhe der Antenne; den Standort **genau** eingeben, sonst liegt MLAT daneben):

```bash
sudo bash -c "$(wget -O - https://github.com/wiedehopf/adsb-scripts/raw/master/readsb-install.sh)"
curl -fsL -o /tmp/adsblol.sh https://adsb.lol/feed.sh && sudo bash /tmp/adsblol.sh
curl -L -o /tmp/feed.sh https://adsb.fi/feed.sh && sudo bash /tmp/feed.sh
sudo bash /opt/luftlage/pi/mlat_einrichten.sh
```

Das letzte Skript schaltet den eigenen Decoder ab und lässt den Server die Daten von readsb lesen. Die
SDR-Freigabe auf der Steuerseite funktioniert weiter (stoppt und startet dann readsb). Den
Standort der Antenne in `server/config.json` unter `defaults.antenne` genau eintragen; der
Radarausschnitt für Kontakte ohne Position rechnet von dort aus.
Zurück zum eigenen Decoder: `sudo bash /opt/luftlage/pi/mlat_einrichten.sh zurueck`.

## Nachher

- **Laptop aus:** egal, der Pi macht alles.
- **SDR anderweitig brauchen, ohne es abzuziehen:** In der Steuerseite unter *Antenne* auf
  «SDR für andere Nutzung freigeben». Der Pi stellt den Stick dann übers Heimnetz bereit; in SDR++ auf
  dem Laptop als Quelle *RTL-TCP* mit `luftlage.local`, Port `1234` verbinden. Die Displays laufen
  solange über die Netzdienste weiter («NUR NETZ»). «Empfang wieder starten» gibt ihn zurück.
- **SDR mitnehmen:** einfach abziehen, gleiches Verhalten. Wieder einstecken, der Empfang startet
  nach spätestens 10 Sekunden neu.
- **Wer beides dauernd will:** einen zweiten Stick nur für ADS-B kaufen (am besten einer mit
  eingebautem 1090-MHz-Filter und Vorverstärker). Dann bleibt der erste ganz frei.
- **Zustand ansehen:** `ssh ... systemctl status luftlage-empfang luftlage-server luftlage-tunnel`
- **Neue Version vom Laptop:** `.\pi\uebertragen.ps1` nochmals ausführen.
