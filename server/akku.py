"""Akkuanzeige oben rechts in der Kopfzeile: Ladestand in Prozent, Blitz beim Laden.

Die Anzeige meldet bei jedem Abruf die Akkuspannung (bat) und ob USB anliegt (usb). Der Ladestand wird
in 10er-Schritten angezeigt, damit sich das Bild nicht bei jedem Millivolt ändert (spart Aktualisierungen).
Die Seiten lassen rechts oben Platz frei (tracker.kopf_rechts), gezeichnet wird hier ins fertige Bild.
"""
from __future__ import annotations

import os

from PIL import ImageDraw, ImageFont

BREITE = 84           # Platz, den die Seiten in der Kopfzeile frei lassen
SEITEN = {"adsb", "alarm", "tag", "weather", "woche", "uebergabe"}

# LiPo-Kennlinie (Ruhespannung): Volt -> Prozent
_KURVE = [(3.40, 0), (3.60, 10), (3.70, 25), (3.80, 45), (3.90, 65), (4.00, 80), (4.10, 92), (4.18, 100)]


def prozent(v: float) -> int:
    if v <= _KURVE[0][0]:
        return 0
    for (v0, p0), (v1, p1) in zip(_KURVE, _KURVE[1:]):
        if v <= v1:
            return round(p0 + (p1 - p0) * (v - v0) / (v1 - v0))
    return 100


def status(q: dict) -> dict | None:
    """Aus den Abrufparametern: {'p': Prozent in 10er-Schritten, 'laedt': bool, 'netz': bool} oder None."""
    try:
        v = float(q.get("bat", ""))
    except ValueError:
        return None
    if not 2.5 < v < 4.6:
        return None                       # kein Akku angeschlossen oder Messung unbrauchbar
    netz = q.get("usb") == "1"
    p = prozent(v)
    return {"p": min(100, int(round(p / 10.0)) * 10), "laedt": netz and v < 4.15, "netz": netz}


_FONT = None


def _font():
    global _FONT
    if _FONT is None:
        _FONT = ImageFont.truetype(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts",
                                                "Barlow-SemiBold.ttf"), 11)
    return _FONT


def zeichnen(img, st: dict, rand: int = 14):
    """Weiss auf die schwarze Kopfzeile (Bildmodus '1': 0 schwarz, 1 weiss)."""
    d = ImageDraw.Draw(img)
    x1 = img.width - rand
    # Batteriesymbol: Körper 22 x 11, Pol rechts
    bx1 = x1 - 3
    bx0 = bx1 - 22
    y0, y1 = 7, 18
    d.rectangle((bx1 + 1, y0 + 3, bx1 + 2, y1 - 3), fill=1)
    d.rectangle((bx0, y0, bx1, y1), outline=1, width=1)
    innen = bx1 - bx0 - 4
    fuell = max(1, round(innen * st["p"] / 100))
    d.rectangle((bx0 + 2, y0 + 2, bx0 + 2 + fuell - 1, y1 - 2), fill=1)
    if st["laedt"]:
        # Blitz in der Mitte, schwarz mit weissem Rand, damit er auf voll und leer lesbar ist
        cx, cy = (bx0 + bx1) / 2, (y0 + y1) / 2
        blitz = [(cx + 1, y0 - 1), (cx - 4, cy + 1), (cx, cy + 1), (cx - 1, y1 + 1), (cx + 4, cy - 1), (cx, cy - 1)]
        d.polygon(blitz, fill=0, outline=1)
    t = f"{st['p']} %"
    w = d.textlength(t, font=_font())
    tx = bx0 - 6 - w
    d.text((tx, 16.5), t, font=_font(), fill=1, anchor="ls")
    d.rectangle((tx - 13, 12, tx - 12, 13), fill=1)          # Trennpunkt wie zwischen den übrigen Angaben
