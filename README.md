# Luftlage

E-Paper-Anzeigen (800 × 480, Seeed XIAO ESP32-S3) für die Luftlage über der Zentralschweiz: Flugbewegungen
aus ADS-B und Mode S, Wetter, Luftraum und Tagesübersicht. Ein Server rechnet die Bilder, die Anzeigen holen
sie regelmässig ab.

## Aufbau

| Ordner | Inhalt |
|---|---|
| `firmware/` | Firmware der Anzeige (Arduino-ESP32): Bild abholen, anzeigen, Updates, WLAN-Einrichtung |
| `server/` | Python-Server: Lagekarte mit Relief, Seitenansichten, Wetter, Meldungen, Bildausgabe |
| `receiver/` | Empfang der eigenen Antenne (RTL-SDR) |
| `pi/` | Einrichtung auf einem Raspberry Pi |
| `console/` | Bedienteil mit Tasten |
| `staender/` | Gehäuse und Ständer (3D-Druck) |

## Datenflüsse und Sicherheit

- Die Anzeige baut nur ausgehende Verbindungen zum eigenen Server auf (HTTPS). Das Serverzertifikat wird
  gegen die Stammzertifikate in `firmware/epaper_display/wurzeln.h` geprüft, auch bei Firmware-Updates.
- Übermittelt werden Gerätename, Geräteschlüssel, Akkuspannung, Stromversorgung, Firmware-Version,
  Kennung des angezeigten Bilds und Tastendrücke. Kein Standort, keine WLAN-Daten.
- Alle angezeigten Daten stammen aus offen empfangbaren Funksignalen oder öffentlichen Quellen
  (adsb.lol, adsb.fi, adsbdb.com, Open-Meteo, RainViewer, DABS über SHV/FSVL, vtg.admin.ch, CelesTrak).
- WLAN-Zugang, Geräteschlüssel und Tunnel-Konfiguration liegen nicht im Repo (siehe `.gitignore` und die
  `*.example.*`-Dateien).

## Kartendaten

Höhenmodell: swisstopo. Gewässer, Orte, Landeplätze: OpenStreetMap-Mitwirkende (ODbL).
3D-Modelle für die Seitenansichten stammen aus FlightGear (GPL) und sind deshalb nicht enthalten.
