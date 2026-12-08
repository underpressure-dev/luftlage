"""Bilder, die fest in der Firmware stecken und ohne Server angezeigt werden.

bild(cfg)    ganzer Bildschirm, wenn das Display kein WLAN hat: Lagekarte und Hornet im Hintergrund,
             daneben eine kompakte Anleitung zur Einrichtung über das Handy.
hinweis()    kleiner Kasten unten rechts, wenn das WLAN steht, der Server aber nicht antwortet.

bauen.py rechnet beide Bilder beim Bauen und schreibt sie als C-Felder in die Firmware.
"""
from __future__ import annotations

from kunst import Blatt, W, H
import seitenansicht
import tracker
from tracker import KOPF, SP0, SP1, titel

AP_NAME = "Luftlage-Einrichtung"

# Hinweis bei Serverausfall: Lage auf dem Bildschirm (Bytes ganzzahlig, x und Breite Vielfache von 8)
HINWEIS_BOX = (512, 404, 288, 76)   # x, y, w, h


def _schritt(b: Blatt, x, y, nr, zeilen, breite):
    b.kreis(x + 8, y - 4, 8.5)
    b.text(x + 8, y, str(nr), 10.5, "SemiBold", anker="ms", ebene="papier")
    for i, z in enumerate(zeilen):
        b.text(x + 24, y + i * 15, z, 11, "SemiBold" if i == 0 else "Regular")


def bild(cfg: dict):
    b = Blatt()
    # Kopf wie auf der Lageseite
    b.rechteck((0, 0, W, KOPF))
    b.text(14, 16.5, titel(cfg), 9.6, "SemiBold", 1.8, "papier")
    b.text(W - 14, 16.5, "OHNE WLAN", 9.6, "SemiBold", 1.8, "papier", anker="rs")

    # Hintergrund: Lagekarte der Region, ohne Kontakte
    tracker.karte_zeichnen(b, {**cfg, "_ohne_sonne": True, "_kein_nachtmodus": True}, [], None)

    # Rechte Spalte: die Hornet
    b.text(SP0, 52, "F/A-18C/D HORNET", 19, "SemiBold", 0.4)
    b.text(SP0, 70, "Schweizer Luftwaffe", 11, "Regular")
    seitenansicht.zeichnen(b, (SP0 - 4, 82, SP1 + 4, 170), "F18", True)

    # Anleitung, kompakt im Kasten
    x0, y0, x1, y1 = SP0 - 6, 196, SP1 + 2, H - 12
    b.rechteck((x0, y0, x1, y1), fuellen=False, breite=1.6, radius=3)
    b.rechteck((x0, y0, x1, y0 + 26), radius=3)
    b.text(x0 + 12, y0 + 18, "WLAN EINRICHTEN", 10.5, "SemiBold", 1.8, "papier")
    y = y0 + 52
    _schritt(b, x0 + 10, y, 1, ["Handy: WLAN verbinden mit", f"«{AP_NAME}»"], x1 - x0)
    y += 46
    _schritt(b, x0 + 10, y, 2, ["Die Seite öffnet sich selbst,", "sonst 192.168.4.1 im Browser"], x1 - x0)
    y += 46
    _schritt(b, x0 + 10, y, 3, ["«Configure WiFi» tippen,", "eigenes WLAN und Passwort, «Save»"], x1 - x0)
    y += 50
    b.text(x0 + 12, y, "Danach startet das Display von selbst.", 10, "Regular")
    b.text(x0 + 12, y + 14, "Die übrigen Felder nicht ändern.", 10, "Regular")
    return b.fertig()


def hinweis():
    x, y, w, h = HINWEIS_BOX
    b = Blatt(w, h)
    b.rechteck((1, 1, w - 1, h - 1), fuellen=False, breite=1.6, radius=3)
    b.rechteck((1, 1, w - 1, 25), radius=3)
    b.text(12, 18, "KEINE VERBINDUNG ZUM SERVER", 9.6, "SemiBold", 1.6, "papier")
    b.text(12, 45, "WLAN steht, der Server antwortet nicht.", 10.5, "Regular")
    b.text(12, 62, "Das Display versucht es jede Minute neu.", 10.5, "Regular")
    return b.fertig()


def offline():
    """Statusfeld für die Kopfzeile, gleiches Format wie LIVE (tracker.LIVE_B x KOPF). Das Gerät setzt es
    selbst an die Stelle von LIVE, wenn es keine Verbindung mehr hat (kein WLAN oder Server stumm)."""
    from tracker import LIVE_B
    b = Blatt(LIVE_B, KOPF)
    b.rechteck((0, 0, LIVE_B, KOPF))
    b.kreis(6, 12.6, 3, fuellen=False, breite=1.2, ebene="papier")
    b.linie([(3.2, 15.4), (8.8, 9.8)], 1.2, "papier")      # durchgestrichener Punkt
    b.text(14, 16.5, "OFFLINE", 9.6, "SemiBold", 1.8, "papier")
    return b.fertig()


if __name__ == "__main__":
    import app
    cfg = app.device_cfg(app.load_config(), "kommandant")
    bild(cfg).save("einrichtung_vorschau.png")
    hinweis().save("hinweis_vorschau.png")
    print("Vorschau geschrieben")
