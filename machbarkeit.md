# E-Paper-Anzeige: Machbarkeit

Stand: 07.12.2026. Kurzstudie zu Stromversorgung, Empfänger und Anzeige.
Werte mit **Annahme** sind geschätzt und werden am fertigen Gerät gemessen.

## 1. Ausgangslage

| Teil | Stand |
|---|---|
| Rechner im Display | Seeed XIAO ESP32-C3 (vorhanden) |
| Display | 7.5 Zoll, 800×480, schwarz-weiss, über «ePaper Driver Board for Seeed Studio XIAO» (zu bestellen) |
| Akku | LiPo 3.7 V, 2000 mAh, JST 2.0 mm (zu bestellen). Das Driver Board hat Ladeschaltung (ETA9740), Akkustecker und Schalter |
| Empfänger | RTL-SDR-Stick (RTL2838) an diesem PC, Treiber WinUSB, heute mit SDR++ genutzt. Geprüft am 07.12.2026 |
| Server | läuft auf diesem PC, nur im eigenen Netz, nichts wird ins Internet gesendet |

## 2. Akku oder Steckdose

### Energie pro Aufwachen

| Schritt | Strom | Dauer | Ladung |
|---|---|---|---|
| WLAN verbinden, Bild holen (48 KB) | etwa 90 mA (**Annahme**) | etwa 4 s | 0.100 mAh |
| Display ganz neu zeichnen | etwa 10 mA (**Annahme**) | etwa 5 s | 0.014 mAh |
| **Total pro Aufwachen** | | | **etwa 0.11 mAh** |

Tiefschlaf: Seeed gibt für den XIAO ESP32-C3 44 µA an. Mit Driver Board und Ladeschaltung rechne ich vorsichtig mit **100 µA** (**Annahme**), also 2.4 mAh pro Tag. Achtung: Am USB gespeist zeigen Messungen anderer Nutzer etwa 230 µA, über den Akku etwa 35 µA. Für den Akkubetrieb zählt nur der Weg über den Akku.

Nutzbare Kapazität: 80 % von 2000 mAh = 1600 mAh (Reserve für Abschaltspannung, Kälte, Alterung).

### Laufzeit mit 2000 mAh

| Bild neu alle | Verbrauch pro Tag | Laufzeit |
|---|---|---|
| 30 Minuten | 7.9 mAh | etwa 6 Monate (Selbstentladung begrenzt eher) |
| 15 Minuten | 13.3 mAh | etwa 4 Monate |
| 5 Minuten | 35 mAh | etwa 6 Wochen |
| 1 Minute | 166 mAh | etwa 10 Tage |
| WLAN dauernd an (sofortige Reaktion) | etwa 530 mAh (22 mA, **Annahme**) | etwa 3 Tage |

Plausibilität: Seeed gibt für sein fertiges 7.5-Zoll-Panel mit demselben Chip und 2000 mAh «bis 3 Monate» an. Das passt zur Zeile 15 bis 30 Minuten.

### Folgerung

- **Wetter, Aktien, Kalender:** Akku geht problemlos. Alle 15 bis 30 Minuten reicht, Laden alle paar Monate.
- **ADS-B:** Flugzeuge sind nach Minuten weg. Sinnvoll ist ein Bild pro Minute oder schneller. Das hält der Akku nur etwa 10 Tage durch. **ADS-B braucht die Steckdose.**
- **Empfehlung: USB-Netzteil als Normalbetrieb, Akku als Puffer.** Das Gerät merkt, ob USB anliegt:
  - am USB: Bild alle 30 bis 60 Sekunden, Änderungen von der Steuerseite kommen fast sofort
  - nur Akku: Bild alle 15 Minuten, ADS-B-Seite wird ausgeblendet
  - Dafür braucht es einen Spannungsteiler (zwei Widerstände) von 5 V auf einen freien Analog-Pin. Welche Pins das Driver Board belegt, kläre ich im Schaltplan vor dem Löten.

## 3. Display

- Ganzes Neuzeichnen dauert einige Sekunden und flackert schwarz-weiss. Jede Minute wäre das störend.
- Das 7.5-Zoll-Display der Version 2 kann **Teilaktualisierung** (nur geänderte Bereiche, ohne Flackern). Nach mehreren Teilaktualisierungen muss einmal ganz neu gezeichnet werden, sonst bleiben Schatten. Plan: Teilaktualisierung jede Minute, ganz neu alle 30 bis 60 Minuten und nachts.
- **Offen:** Wie viele Bildwechsel das Display über seine Lebensdauer verträgt und welches minimale Intervall der Hersteller empfiehlt. Ein Bild pro Minute sind gut 500'000 im Jahr. Das prüfe ich im Datenblatt des bestellten Displays, bevor wir das Intervall festlegen.
- Speicher: Ein Bild mit 800×480 Punkten in Schwarz-Weiss sind 48 KB. Der ESP32-C3 hat 400 KB RAM, das reicht.

## 4. Empfänger am PC

| Punkt | Bewertung |
|---|---|
| Stick erkannt, Treiber WinUSB | geht, so braucht ihn auch die ADS-B-Software |
| **SDR++ und ADS-B gleichzeitig** | **geht nicht.** Ein Stick kann nur von einem Programm benutzt werden. Wenn SDR++ läuft, hat das Display keine Flugdaten und zeigt «Empfänger belegt» |
| ADS-B-Software unter Windows | dump1090 gibt es als Windows-Version. Die moderne Software readsb läuft nur unter Linux (unter Windows über WSL, dann hat SDR++ den Stick aber nicht mehr) |
| PC dauernd an | nötig für ADS-B. Ein Desktop-PC braucht im Leerlauf grob 50 bis 100 W (**Annahme**, nicht gemessen), also etwa 1 bis 2 kWh pro Tag |
| Antenne | die heutige reicht für einen Anfang. Flugzeuge in der Höhe kommen auch mit schwacher Antenne. Tief fliegende Jets bei Emmen und Alpnach am Boden oder hinter Hügeln eher nicht |

### Was der Empfänger über Militärjets liefert

Korrigiert am 07.12.2026: Militärflugzeuge senden oft **nur Mode A/C**, nicht Mode S.

- **Mode A/C** enthält nur den Squawk (vierstelliger Code) und die Höhe. **Keine Kennung, kein Typ, keine Position.** Die Antworten kommen nur, wenn ein Radar abfragt.
- Der Empfänger kann Mode A/C mitlesen (dump1090 und readsb haben dafür eine Option). Er gleicht sie mit den Mode-S-Flugzeugen ab: Was übrig bleibt, ist ein Flugzeug **ohne Mode S**. Das kann ein Militärflugzeug sein, aber auch ein älteres Kleinflugzeug.
- Mode-A/C-Erkennung liefert auch Fehlmeldungen (Rauschen, überlagerte Antworten). Die Anzeige muss filtern, zum Beispiel erst melden, wenn derselbe Code mehrmals hintereinander kommt.
- Transponder ganz aus: nichts.
- Anzeige also: «Kontakt ohne Mode S, Höhe etwa 4'500 m, zuletzt vor 20 s», ohne Typ und ohne Position, dazu eine Karte der Flugzeuge, die ihre Position senden.
- Ob das in Kriens brauchbar funktioniert, zeigt erst ein Test mit dem Stick.

### Varianten für den Empfänger

| Variante | Vorteil | Nachteil | Kosten |
|---|---|---|---|
| **A. Heute: PC, ein Stick, umschalten** | nichts kaufen | PC muss laufen, ADS-B weg, solange SDR++ läuft | 0 |
| **B. Zweiter Stick nur für 1090 MHz am PC** | SDR++ bleibt frei | PC muss trotzdem laufen | ein Stick, am besten mit eingebautem 1090-MHz-Filter |
| **C. Zweiter Stick an kleinem Rechner** (Raspberry Pi Zero 2 W) mit eigener Antenne am Fenster | läuft Tag und Nacht mit wenigen Watt, PC kann aus, SDR++ bleibt frei | etwas mehr Aufbau | Stick, Pi, Netzteil, Antenne selbst gelötet |

Empfehlung: **mit A beginnen** (kostet nichts, zeigt ob es Spass macht), später **C**. Die Software schreibe ich so, dass sie ohne Änderung von A nach C umzieht.

## 5. Gesamturteil

| Ziel | machbar? |
|---|---|
| Wetter, Aktien, Kalender auf E-Paper, Akku, monatelang | ja |
| Steuern per Webseite im eigenen Netz | ja |
| ADS-B-Flugzeuge mit Position auf dem Display | ja, an der Steckdose |
| Militärjets erkennen | nur als «Kontakt ohne Mode S» mit Höhe, ohne Kennung und Typ, wenn ihr Transponder sendet. Muss getestet werden |
| Militärjets mit Position, rein lokal | nein, braucht MLAT mit mehreren Empfängern |
| SDR++ und ADS-B gleichzeitig mit einem Stick | nein |

## 6. Noch zu prüfen

1. Schaltplan Driver Board: belegte Pins, freier Analog-Pin für die USB-Erkennung, Ruhestrom.
2. Datenblatt des Displays: Teilaktualisierung, empfohlenes Intervall, Lebensdauer.
3. Strom am fertigen Gerät messen und Tabelle in Abschnitt 2 ersetzen.
4. Ob dump1090 für Windows mit dem Stick unter WinUSB sauber läuft (Test am PC, sobald SDR++ geschlossen ist).

## 7. Grösseres Display

| Variante | Bildfläche (gerechnet aus Diagonale und Seitenverhältnis) | Auflösung | Farbe | Bildwechsel | Steuerung | Preis laut Quelle |
|---|---|---|---|---|---|---|
| 7.5 Zoll (heute geplant) | etwa 16.5 × 9.9 cm | 800×480 | schwarz-weiss | einige Sekunden, Teilaktualisierung möglich | dein XIAO ESP32-C3 + Driver Board | etwa 40 USD |
| **13.3 Zoll Spectra 6, Seeed EE02 Kit** | etwa 27 × 20 cm, also ungefähr A4 | 1600×1200 | 6 Farben | 12 bis 19 s laut verschiedenen Quellen, Teilaktualisierung offenbar nicht vorhanden | eigenes Board mit ESP32-S3 (dein XIAO wird nicht gebraucht) | 163.90 USD für das Kit, vor Steuern und Versand (CNX, Jan. 2026) |
| 13.3 Zoll (K), Waveshare | etwa 27 × 20 cm | 960×680 | schwarz-weiss, 4 Graustufen | Teilaktualisierung laut Waveshare möglich | Treiberboard für ESP32 nicht bestätigt | etwa 137 bis 140 USD nur Display |

Grösser als 13.3 Zoll (Wandkalender A3) gibt es nur als 25- oder 31-Zoll-Displays im Bereich mehrerer hundert bis über tausend Franken. Für dieses Projekt nicht sinnvoll.

**Folgerung:**
- Als Bild oder Kalender an der Wand: **13.3 Zoll Spectra 6.** Farbige Wetterkarte, Kalender, Fotos. Akku hält wegen der wenigen Bildwechsel lange.
- Für ADS-B mit Bild jede Minute: **ungeeignet**. 12 bis 19 s Bildwechsel mit Flackern, keine Teilaktualisierung. Dafür bleibt 7.5 Zoll schwarz-weiss die richtige Wahl.

## 8. Version für einen Standort in Deutschland

Was sich ändert, wenn das Gerät nicht im eigenen Netz steht:

| Punkt | Lösung |
|---|---|
| Server | Läuft nicht mehr auf deinem PC, sondern im Internet (Cloudflare Worker, wie deine anderen Werkzeuge). Ein Server für alle Geräte, jedes Gerät mit eigener Kennung und eigenem Schlüssel |
| WLAN einrichten | Beim ersten Start öffnet das Gerät ein eigenes WLAN. Handy verbinden, WLAN-Name und Passwort eintippen, fertig. Ohne WLAN zeigt das Display eine kurze Anleitung |
| Steuern | Webseite mit Anmeldung. Du und dein Vater können je die eigenen Geräte steuern, du auf Wunsch auch seines |
| Updates | Firmware kommt übers Internet (OTA). Du musst nie ans Gerät |
| Inhalte | Wetter für seinen Ort, Kalender, Fotos, Aktien. ADS-B ohne eigenen Empfänger nur über eine öffentliche Datenquelle, das ist dann nicht mehr rein lokal. Nur wenn er das will |
| Dein Gerät | Holt seine Bilder ebenfalls vom Internet-Server. Die ADS-B-Seite rechnet weiterhin dein PC und lädt sie hoch |
| Akku verschicken | Lithium-Akkus im Postversand von der Schweiz nach Deutschland sind eingeschränkt. Vor dem Versand bei der Post klären, oder den Akku direkt an seine Adresse bestellen oder mitbringen |
| Zoll | Geschenke aus der Schweiz in die EU sind nur bis zu einem tiefen Wert abgabenfrei. Grenze und Ablauf vor dem Versand prüfen |

## Quellen

- Seeed Wiki, XIAO ESP32C3: https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/
- Seeed Forum, Tiefschlafstrom USB gegen Akku: https://forum.seeedstudio.com/t/xiao-esp32-c3-and-esp32-s3-deep-sleep-current-high/284207
- Seeed Wiki, ePaper Driver Board: https://wiki.seeedstudio.com/xiao_eink_expansion_board_v2/
- Robotshop, Driver Board (Ladechip, Akkustecker): https://eu.robotshop.com/products/epaper-driver-board-seeed-studio-xiao
- Seeed Wiki, XIAO 7.5" ePaper Panel (3 Monate mit 2000 mAh): https://wiki.seeedstudio.com/xiao_075inch_epaper_panel/
- Waveshare, 7.5inch e-Paper HAT Manual (Teilaktualisierung V2): https://www.waveshare.com/wiki/7.5inch_e-Paper_HAT_Manual
- CNX Software, XIAO ePaper DIY Kit EE02 (13.3 Zoll, Preis): https://www.cnx-software.com/2026/01/10/xiao-epaper-diy-kit-ee02-an-esp32-s3-board-designed-for-13-3-inch-spectra-6-color-e-ink-display/
- Hackster, Spectra 6 Bildwechsel 12 s laut Datenblatt: https://www.hackster.io/news/seeed-studio-s-epaper-kits-go-big-with-a-13-3-e-ink-spectra-6-six-color-panel-f75f81290c29
- Waveshare, 13.3inch e-Paper HAT+ (E), 19 s: https://www.waveshare.com/13.3inch-e-paper-hat-plus-e.htm
- Waveshare, 13.3inch e-Paper (K): https://www.waveshare.com/13.3inch-e-Paper-K.htm
- Seeed Wiki EE02: https://wiki.seeedstudio.com/getting_started_with_ee02/
