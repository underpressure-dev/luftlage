# E-Paper-Anzeige: Teileliste

## Bestellung (Stand 07.12.2026): maker-shop.ch, Zürich

**Ersetzt die Seeed-Variante unten.** Grund: Das deutsche Seeed-Lager liefert nur in die EU, das Driver Board war im China-Lager erst nach dem 24.12. lieferbar.

| Teil | Menge | Preis inkl. MwSt. | Total |
|---|---|---|---|
| **TRMNL 7.5" (OG) DIY Kit** (Seeed/TRMNL): 7.5" 800×480 schwarz-weiss, Treiberboard mit XIAO ESP32-S3 Plus, Akku 2000 mAh, FPC-Verlängerung 10 cm, ohne Gehäuse | 2 | CHF 54.90 | CHF 109.80 |
| Versand A-Post | 1 | CHF 8.90 | CHF 8.90 |
| **Total** | | | **CHF 118.70** |

- Im Warenkorb von maker-shop.ch (Browserfenster), **nicht bestellt**. Bestellungen vor 14 Uhr gehen laut Shop am selben Tag raus.
- Laut Aufdruck auf dem Display: ganzes Neuzeichnen 3.5 s, **Teilaktualisierung 0.34 s**. Gut für ADS-B.
- Damit nicht mehr nötig: XIAO ESP32-C3, Driver Board, Widerstände für die USB-Erkennung. Ob Netz- oder Akkubetrieb, stellst du auf der Steuerseite ein. Die Firmware wird für den ESP32-S3 geschrieben, die Pinbelegung prüfe ich am gelieferten Board.
- Die TRMNL-Firmware (kostenpflichtig) brauchen wir nicht, wir spielen eigene auf.

## Bedienung: zwei Edelstahltaster im Ständer (Stand 07.12.2026)

Ersetzt Konsole, Drehknopf und Magnet-Marke. Zwei gleich grosse Taster (16 mm Bohrung, Edelstahl) im Sockel des Ständers, direkt am Treiberboard des Displays (ESP32-S3). Freie Pins am gelieferten Board prüfen.

- **Taster mit Leuchtring = Militär**: drücken schaltet den Militärmodus ein oder aus. Ring leuchtet, solange der Modus an ist; pulsiert, wenn ein Militärflugzeug in Reichweite ist.
- **Taster ohne Licht = Blättern**: kurz = nächstes Flugzeug, lang = Wetter / ADS-B.

Nur für die zwei Militär-Anzeigen (Michael, Kommandant). Papa bekommt den Ständer ohne Taster.

**bastelgarage.ch** (purecrea GmbH, Subingen), alles an Lager, im Warenkorb, **nicht bestellt**. Laut Shop: bezahlt vor 15 Uhr = Versand am selben Tag, PostPac Priority CHF 8.90 = Lieferung am nächsten Werktag.

| Teil | Link | Menge | Preis | Total |
|---|---|---|---|---|
| Edelstahltaster 16 mm mit RGB-Leuchtring (PM161-10E), Taster schliesst nur beim Drücken, Vorwiderstände eingebaut | https://www.bastelgarage.ch/16mm-push-button-with-rgb-lighting-5v-stainless-steel | 2 | CHF 19.90 | CHF 39.80 |
| Edelstahltaster 16 mm, flach, ohne Licht, Schraubklemmen | https://www.bastelgarage.ch/panel-mount-push-button-ip67-stainless-steel-16mm-2p | 2 | CHF 4.50 | CHF 9.00 |
| **Total** inkl. MwSt., ohne Versand | | | | **CHF 48.80** |

- Leuchtring: Vorwiderstände sind für 5 V ausgelegt, laut Shop auch an 3.3 V nutzbar (dann etwas dunkler). Wir brauchen eine Farbe, z.B. Rot.
- Sockel: Platte für die Taster laut Shop 1 bis 6 mm (ohne Licht) bzw. 1 bis 7 mm (mit Licht) dick. Gesamtlänge ohne Licht laut Shop 23 mm, mit Licht "21.8 × 21.5 mm" (unklar, welches Mass). Vor dem Sockelentwurf beide Taster nachmessen.
- Distrelec-Warenkorb (2 Alu-Knöpfe) wird nicht mehr gebraucht.
- Laut Seeed-Wiki (Arduino Cookbook des Kits): drei Benutzertasten auf D1, D2, D4, Akkuspannung an D0 (GPIO1), Messung ein/aus über GPIO6. Die Edelstahltaster parallel zu zwei dieser Tasten anschliessen. Für den Leuchtring braucht es einen weiteren freien Pin, am Board prüfen.

## Frühere Variante: alles bei Seeed Studio (nicht mehr aktuell)

Ein Lieferant für alle Display-Teile: **seeedstudio.com**, mit Lager in Deutschland. Zwei Sätze: einer für Michael, einer für Papa.

| Teil | Seeed-Nummer | Menge | Preis laut Seeed, ohne MwSt. | Total |
|---|---|---|---|---|
| ePaper Driver Board for Seeed Studio XIAO | 114993558 | 2 | 5.90 USD | 11.80 USD |
| 7.5" Monochrome ePaper Display 800×480 (UC8179) | 104990861 | 2 | im Warenkorb prüfen (DigiKey: 33.35 GBP) | offen |
| Lithium Ion polymer Battery 2A, 3.7 V, 2000 mAh, JST 2.0 mm, mit Schutzschaltung | 313010028 | 2 | 12.00 USD | 24.00 USD |
| Seeed Studio XIAO ESP32C3 (für Papa, deiner ist vorhanden) | im Shop suchen | 1 | im Warenkorb prüfen | offen |

Vor dem Bezahlen im Warenkorb prüfen:
1. Das Display muss **104990861** sein. Die Seeed-Produktseite spricht von einem 40-Pin-Treiberboard, das Driver Board hat einen 24-Pin-Stecker. Das Wiki des Driver Boards führt genau dieses Display als unterstützt. Steht im Shop etwas anderes, nicht bestellen.
2. Lager Deutschland wählen.
3. Akku-Polung trotzdem nachmessen (siehe unten).

Nicht bei Seeed, aus dem eigenen Sortiment oder dem Fachhandel: Widerstände 68 kΩ und 100 kΩ (je 2), USB-Netzteile.

ADS-B-Zubehör gibt es bei Seeed nicht. Ob ein Filter oder Verstärker überhaupt nötig ist, zeigt erst der Test mit dem eigenen Empfänger. Ein Filter hilft nur bei Störungen in der Nähe und kostet sonst etwas Empfang.

Stand: 07.12.2026. Preise und Lagerstand aus Shop-Listings vom selben Tag, **vor der Bestellung im Shop prüfen**. Preise teils ohne MwSt. und ohne Versand.

## A. Zu bestellen

| # | Teil (einfach gesagt) | Korrekte Bezeichnung | Menge | Bezug | Preis laut Quelle |
|---|---|---|---|---|---|
| 1 | Platine zwischen XIAO und Display, mit Akkuladung und Schalter | **ePaper Driver Board for Seeed Studio XIAO**, Seeed SKU **114993558** | 1 | [openelab.io](https://openelab.io/de/products/seeed-studio-epaper-driver-xiao) (Lager China), [Robotshop](https://eu.robotshop.com/products/epaper-driver-board-seeed-studio-xiao), [DigiKey CH](https://www.digikey.ch/en/products/detail/seeed-technology-co-ltd/114993558/26553869) (31 Wochen Lieferzeit, nein) | etwa 5 EUR / 5 USD |
| 2 | Das Display | **7.5" Monochrome ePaper Display, 800×480**, Seeed **104990861**, Treiberchip UC8179, 24-Pin-Flachkabel | 1 | [DigiKey](https://www.digikey.co.uk/en/products/detail/seeed/104990861/22109367) (11 an Lager), [Seeed](https://www.seeedstudio.com/7-5-Monochrome-ePaper-Display-with-800x480-Pixels-p-5788.html), [Antratek](https://www.antratek.com/7-5-monochrome-eink-epaper-display) (1 bis 2 Wochen) | etwa 33 GBP ohne MwSt. (DigiKey UK) |
| 3 | Flacher Akku | **LiPo-Akku 3.7 V, 1S, etwa 2000 mAh, mit Schutzschaltung, Stecker JST PH 2.0 mm 2-polig** | 1 | Schweizer Fachhandel (zum Beispiel bastelgarage.ch) | wenige Franken |
| 4 | Widerstand für USB-Erkennung, oben | **Widerstand 68 kΩ, 1/4 W, 1 %**, Farbringe **blau, grau, schwarz, rot, braun** (5 Ringe) oder **blau, grau, orange, gold** (4 Ringe) | 1 | Fachhandel, oft im Sortiment vorhanden | Rappen |
| 5 | Widerstand für USB-Erkennung, unten | **Widerstand 100 kΩ, 1/4 W, 1 %**, Farbringe **braun, schwarz, schwarz, orange, braun** (5 Ringe) oder **braun, schwarz, gelb, gold** (4 Ringe) | 1 | wie oben | Rappen |

**Wichtig zu 1:** Digitec, Galaxus und Bastelgarage führen ein «XIAO **ePaper Breakout Board**». Das ist laut den Listings ein anderes Produkt. Ob es dieselbe Ladeschaltung hat, ist nicht geklärt. **Nur mit SKU 114993558 bestellen.** Aus China kommen bei openelab 19.95 EUR Versand und Einfuhrabgaben dazu, darum am besten alles in einem Shop bestellen, der beide Teile (1 und 2) hat.

**Wichtig zu 3: Polung prüfen, bevor der Akku eingesteckt wird.** Bei JST-PH-Steckern ist die Belegung je nach Hersteller vertauscht. Falsch gepolt zerstört die Ladeschaltung. Am Board die Markierung «+» suchen, am Akku mit dem Messgerät nachmessen, notfalls die Kontakte im Stecker umstecken.

**Zu 4 und 5:** Der Spannungsteiler macht aus 5 V vom USB rund 3.0 V (bei 4.75 V: 2.8 V, bei 5.25 V: 3.1 V). Das liest ein normaler Eingang des ESP32-C3 sicher als «USB steckt», ohne über 3.3 V zu gehen. Ohne USB liest er 0. **Welcher Pin, kläre ich vor dem Löten**: Das Display belegt D0, D1, D2, D3, D8 und D10. Infrage kommen D4, D5, D6 oder D7. Den Schaltplan des Boards konnte ich noch nicht lesen, um zu prüfen, ob einer davon auf dem Board schon verwendet wird.

## B. Hast du schon

| Teil | Korrekte Bezeichnung |
|---|---|
| Rechner im Display | Seeed Studio XIAO ESP32-C3 |
| Empfänger | RTL-SDR-Stick (RTL2838), WinUSB-Treiber, am PC |
| Gehäuse | Filament, 3D-Drucker |
| Strom | USB-C-Kabel und USB-Netzteil 5 V, mindestens 1 A |
| Kleinkram | Schrumpfschlauch, Litze, Lötzinn |

## C. Fürs Gehäuse (nach dem Entwurf festlegen)

| Teil | Hinweis |
|---|---|
| Gewindeeinsätze zum Einschmelzen (heat-set inserts) und passende Schrauben | Grösse lege ich mit dem Gehäuseentwurf fest |
| Klebeband, doppelseitig, dünn | um das Display ohne Druck im Rahmen zu halten |

Das Display ist Glas, 7.5 Zoll und dünn. Im Gehäuse ohne Druck auf der Fläche einbauen, das Flachkabel nicht knicken.

## D. Später, wenn ADS-B Spass macht (nicht jetzt bestellen)

| Teil | Zweck |
|---|---|
| Zweiter RTL-SDR-Stick, am besten mit eingebautem 1090-MHz-Filter und Verstärker | Damit SDR++ frei bleibt |
| Raspberry Pi Zero 2 W mit Netzteil und microSD | Empfänger läuft dauernd mit wenigen Watt, PC kann aus |
| Material für eine selbst gelötete 1090-MHz-Antenne | Masse lege ich mit Quelle vor, bevor du baust |

## Kostenrahmen

Teile 1 bis 5: grob **50 bis 70 CHF inklusive Versand**, je nach Shop. Das ist eine Schätzung aus den Listings oben, kein Angebot.
