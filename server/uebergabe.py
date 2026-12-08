"""Übergabebild: steht auf dem Display, bis es am neuen Ort zum ersten Mal Daten holt.

Aufbau wie das Einrichtungsbild (Lagekarte, Hornet), dazu die Inbetriebnahme in drei Schritten.
Keine Uhrzeit und keine Lagedaten: das Bild bleibt gleich und damit stehen, auch ohne Strom.
"""
from __future__ import annotations

from kunst import Blatt, W, H
import seitenansicht
import tracker
from tracker import KOPF, SP0, SP1, kopf_rechts, titel
from einrichtung import _schritt


def page(cfg: dict, slot: int = 0):
    b = Blatt()
    b.rechteck((0, 0, W, KOPF))
    b.text(14, 16.5, titel(cfg), 9.6, "SemiBold", 1.8, "papier")
    b.text(kopf_rechts(cfg), 16.5, "BEREIT ZUR ÜBERGABE", 9.6, "SemiBold", 1.8, "papier", anker="rs")

    tracker.karte_zeichnen(b, {**cfg, "_ohne_sonne": True, "_kein_nachtmodus": True}, [], None)

    b.text(SP0, 52, "F/A-18C/D HORNET", 19, "SemiBold", 0.4)
    b.text(SP0, 70, "Schweizer Luftwaffe", 11, "Regular")
    seitenansicht.zeichnen(b, (SP0 - 4, 82, SP1 + 4, 170), "F18", True)

    x0, y0, x1, y1 = SP0 - 6, 196, SP1 + 2, H - 12
    b.rechteck((x0, y0, x1, y1), fuellen=False, breite=1.6, radius=3)
    b.rechteck((x0, y0, x1, y0 + 26), radius=3)
    b.text(x0 + 12, y0 + 18, "INBETRIEBNAHME", 10.5, "SemiBold", 1.8, "papier")
    y = y0 + 52
    _schritt(b, x0 + 10, y, 1, ["Netzteil anschliessen", "USB-C, Dauerbetrieb am Netz"], x1 - x0)
    y += 46
    _schritt(b, x0 + 10, y, 2, ["WLAN-Einrichtung abwarten", "erscheint nach wenigen Minuten"], x1 - x0)
    y += 46
    _schritt(b, x0 + 10, y, 3, ["Handy verbinden, eigenes WLAN", "wählen, Anleitung auf dem Display"], x1 - x0)
    y += 50
    b.text(x0 + 12, y, "Danach zeigt das Display die Luftlage", 10, "Regular")
    b.text(x0 + 12, y + 14, "selbständig. Updates kommen von selbst.", 10, "Regular")
    return b.fertig()


if __name__ == "__main__":
    import sys
    import app
    cfg = app.device_cfg(app.load_config(), "kommandant")
    page(cfg).save(sys.argv[1] if len(sys.argv) > 1 else "uebergabe_vorschau.png")
    print("Vorschau geschrieben")
