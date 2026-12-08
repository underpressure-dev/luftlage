"""Seitenleitwerke mit Airline-Kennzeichen, als kleine Vektorzeichnung für das 1-Bit-Display.

Eigene, stark vereinfachte Darstellungen der Heckbemalung (keine Bilddateien), Nase nach rechts.
Schwarz steht für die dunkle Hauptfarbe des Hecks (Rot, Blau, Orange ...), Weiss für helle Teile.
Schlüssel ist der ICAO-Code der Airline (die ersten drei Buchstaben des Rufzeichens).
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw

from kunst import S, schrift

# Umriss des Leitwerks in Einheiten der Box (x 0..1 nach rechts = Flugrichtung, y 0..1 nach unten)
FORM = [(0.04, 1.0), (0.14, 0.0), (0.50, 0.0), (0.98, 1.0)]


class _Mal:
    """Eine Zeichenfläche, in Reihenfolge gemalt: 255 = schwarz (Heckfarbe), 0 = weiss."""
    def __init__(self, w, h):
        self.w, self.h = w * S, h * S
        self.bild = Image.new("L", (self.w, self.h), 0)
        self.d = ImageDraw.Draw(self.bild)

    def p(self, x, y):
        return (x * self.w, y * self.h)

    def poly(self, pts, weiss=False):
        self.d.polygon([self.p(*q) for q in pts], fill=0 if weiss else 255)

    def kreis(self, cx, cy, r, weiss=False, ring=0.0):
        X, Y = self.p(cx, cy)
        R = r * self.h
        if ring:
            self.d.ellipse((X - R, Y - R, X + R, Y + R), outline=0 if weiss else 255, width=max(1, round(ring * self.h)))
        else:
            self.d.ellipse((X - R, Y - R, X + R, Y + R), fill=0 if weiss else 255)

    def linie(self, pts, breite, weiss=False):
        self.d.line([self.p(*q) for q in pts], fill=0 if weiss else 255, width=max(1, round(breite * self.h)), joint="curve")

    def text(self, x, y, s, px, weiss=True, schnitt="SemiBold", drehen=0):
        f = schrift(px, schnitt)
        l, t, r, bt = f.getbbox(s)
        img = Image.new("L", (r - l + 4, bt - t + 4), 0)
        ImageDraw.Draw(img).text((2 - l, 2 - t), s, font=f, fill=255)
        if drehen:
            img = img.rotate(drehen, expand=True, resample=Image.BICUBIC)
        X, Y = self.p(x, y)
        farbe = Image.new("L", img.size, 0 if weiss else 255)
        self.bild.paste(farbe, (int(X - img.width / 2), int(Y - img.height / 2)), img)


def _voll(m):
    m.poly(FORM)


def _kreuz(m, cx, cy, s, weiss=True):
    a, b = s, s * 0.32
    m.poly([(cx - b, cy - a), (cx + b, cy - a), (cx + b, cy + a), (cx - b, cy + a)], weiss)
    m.poly([(cx - a * m.h / m.w, cy - b * 0.98), (cx + a * m.h / m.w, cy - b * 0.98),
            (cx + a * m.h / m.w, cy + b * 0.98), (cx - a * m.h / m.w, cy + b * 0.98)], weiss)


def swiss(m):                       # rotes Heck, weisses Kreuz
    _voll(m)
    _kreuz(m, 0.44, 0.45, 0.18)


def schweizer_luftwaffe(m):         # Schweizer Kreuz im roten Quadrat auf grauem Heck
    m.poly(FORM, False)
    m.poly([(0.20, 0.22), (0.62, 0.22), (0.62, 0.66), (0.20, 0.66)], True)
    m.poly([(0.24, 0.26), (0.58, 0.26), (0.58, 0.62), (0.24, 0.62)], False)
    _kreuz(m, 0.41, 0.44, 0.13)


def edelweiss(m):                   # Edelweissblüte: Sternblätter um ein Zentrum
    _voll(m)
    cx, cy = 0.44, 0.48
    for k in range(6):
        t = math.radians(k * 60 + 30)
        r = 0.22
        tip = (cx + math.cos(t) * r * m.h / m.w, cy + math.sin(t) * r)
        l = (cx + math.cos(t + 0.45) * 0.07 * m.h / m.w, cy + math.sin(t + 0.45) * 0.07)
        rr = (cx + math.cos(t - 0.45) * 0.07 * m.h / m.w, cy + math.sin(t - 0.45) * 0.07)
        m.poly([l, tip, rr], True)
    m.kreis(cx, cy, 0.06, False)
    for k in range(5):
        t = math.radians(k * 72)
        m.kreis(cx + math.cos(t) * 0.035 * m.h / m.w, cy + math.sin(t) * 0.035, 0.016, True)


def lufthansa(m):                   # dunkelblaues Heck, Ring mit Kranich
    _voll(m)
    cx, cy = 0.46, 0.46
    m.kreis(cx, cy, 0.25, True)
    m.kreis(cx, cy, 0.21, False)
    k = m.h / m.w
    # Kranich: Körper schräg, Flügel nach oben, Hals nach vorne oben
    m.linie([(cx - 0.12 * k, cy + 0.10), (cx + 0.02 * k, cy + 0.01), (cx + 0.15 * k, cy - 0.10)], 0.035, True)
    m.poly([(cx - 0.02 * k, cy + 0.02), (cx - 0.13 * k, cy - 0.15), (cx + 0.06 * k, cy - 0.02)], True)
    m.linie([(cx + 0.02 * k, cy + 0.01), (cx + 0.02 * k, cy + 0.14)], 0.025, True)


def easyjet(m):                     # oranges Heck, Schriftzug
    _voll(m)
    m.text(0.47, 0.52, "easyJet", 9.6, True, "SemiBold", 62)


def austrian(m):                    # rot-weiss-rot
    m.poly(FORM, False)
    m.poly([(0.0, 0.36), (1.0, 0.36), (1.0, 0.64), (0.0, 0.64)], True)


def airfrance(m):                   # weisses Heck mit schrägen Streifen hinten
    m.linie(FORM + [FORM[0]], 0.035)
    for i, d in enumerate((0.0, 0.12, 0.24)):
        x0 = 0.08 + d
        m.poly([(x0, 1.0), (x0 + 0.07, 1.0), (x0 + 0.07 + 0.42, 0.0), (x0 + 0.42, 0.0)])


def klm(m):                         # blaues Heck, KLM mit Krönchen
    _voll(m)
    m.text(0.52, 0.60, "KLM", 11, True)
    for i in range(5):
        m.kreis(0.40 + i * 0.05, 0.32, 0.025, True)
    m.poly([(0.38, 0.38), (0.64, 0.38), (0.62, 0.42), (0.40, 0.42)], True)


def british(m):                     # Flaggenschwung: drei Wellenbänder
    m.linie(FORM + [FORM[0]], 0.035)
    for j, w in enumerate((0.0, 0.16, 0.32)):
        pts = [(x / 20, 0.2 + w + 0.06 * math.sin(x / 20 * 5)) for x in range(21)]
        m.linie(pts, 0.07 if j != 1 else 0.035)


def ryanair(m):                     # dunkles Heck, Harfe
    _voll(m)
    cx, cy = 0.45, 0.5
    m.linie([(cx - 0.12, cy + 0.18), (cx - 0.04, cy - 0.22), (cx + 0.14, cy + 0.06), (cx - 0.12, cy + 0.18)], 0.035, True)
    for i in range(1, 4):
        t = i / 4
        x = cx - 0.12 + t * 0.26
        m.linie([(x, cy + 0.18 - t * 0.12), (x, cy - 0.22 + t * 0.28 if t < 0.5 else cy - 0.22 + (1 - t) * 0.3)], 0.02, True)


def emirates(m):                    # Landesflagge am Heck
    # Flagge der VAE: senkrechter Balken (rot), daneben drei gleich hohe Streifen grün, weiss, schwarz.
    # Auf 1 Bit: Balken, oberer und unterer Streifen dunkel, der mittlere weiss mit feinem Rand.
    m.linie(FORM + [FORM[0]], 0.035)
    y0, y1 = 0.20, 0.62
    d = (y1 - y0) / 3
    x0, xb, x1 = 0.20, 0.30, 0.56
    m.poly([(x0, y0), (xb, y0), (xb, y1), (x0, y1)])
    m.poly([(xb, y0), (x1, y0), (x1, y0 + d), (xb, y0 + d)])
    m.poly([(xb, y1 - d), (x1, y1 - d), (x1, y1), (xb, y1)])
    m.linie([(xb, y0 + d), (x1, y0 + d), (x1, y1 - d), (xb, y1 - d)], 0.03)


def turkish(m):                     # Kreis mit Vogel
    _voll(m)
    m.kreis(0.46, 0.48, 0.22, True)
    m.poly([(0.36, 0.58), (0.52, 0.36), (0.56, 0.44), (0.46, 0.50), (0.58, 0.56)], False)


def text_heck(s, px=11, drehen=0):
    def f(m):
        _voll(m)
        m.text(0.50, 0.52, s, px, True, "SemiBold", drehen)
    return f


AIRLINES = {
    "SWR": swiss, "EDW": edelweiss, "DLH": lufthansa, "EZY": easyjet, "EJU": easyjet, "EZS": easyjet,
    "AUA": austrian, "AFR": airfrance, "KLM": klm, "BAW": british, "RYR": ryanair, "RUK": ryanair,
    "UAE": emirates, "THY": turkish, "WZZ": text_heck("W", 15), "WMT": text_heck("W", 15),
    "SAS": text_heck("SAS", 8), "VLG": text_heck("V", 15), "TRA": text_heck("T", 15), "TVF": text_heck("T", 15),
    "REGA": text_heck("REGA", 8, 62), "OAW": text_heck("H", 15), "CTN": text_heck("C", 15),
    "BEL": text_heck("b", 15), "ITY": text_heck("ITA", 8), "IBE": text_heck("IB", 12), "TAP": text_heck("TAP", 8),
    "QTR": text_heck("Q", 15), "ETD": text_heck("E", 15), "DAL": text_heck("Δ", 15), "UAL": text_heck("U", 15),
    "AAL": text_heck("AA", 12), "CFG": text_heck("C", 15), "EWG": text_heck("E", 15), "EXS": text_heck("J2", 11),
    "SXS": text_heck("S", 15), "PGT": text_heck("P", 15), "AEE": text_heck("A", 15), "LOT": text_heck("LOT", 8),
}


def kennung(flight: str, reg: str = "", military: bool = False) -> str | None:
    cs = (flight or "").upper()
    if cs.startswith("REGA"):
        return "REGA"
    if military and ((reg or "").upper()[:2] in ("J-", "T-", "A-", "V-") or cs.startswith(("SUI", "SWISS"))):
        return "LUWA"
    k = cs[:3]
    return k if k in AIRLINES and cs[3:4].isdigit() else None


def zeichnen(b, box, k: str) -> bool:
    """Leitwerk mit Kennzeichen k in box (x0, y0, x1, y1) auf das Blatt. False, wenn unbekannt."""
    fn = schweizer_luftwaffe if k == "LUWA" else AIRLINES.get(k)
    if not fn:
        return False
    x0, y0, x1, y1 = box
    w, h = int(x1 - x0), int(y1 - y0)
    m = _Mal(w, h)
    fn(m)
    maske = Image.new("L", (m.w, m.h), 0)
    ImageDraw.Draw(maske).polygon([m.p(*q) for q in FORM], fill=255)
    tinte = ImageChops.multiply(m.bild, maske)
    # Umriss immer, damit auch helle Hecks eine Kante haben
    ImageDraw.Draw(tinte).polygon([m.p(*q) for q in FORM], outline=255, width=max(1, round(1.2 * S)))
    X, Y = int(x0 * S), int(y0 * S)
    for ebene, neu in (("tinte", tinte), ("frei", maske)):
        alt = getattr(b, ebene)
        teil = alt.crop((X, Y, X + m.w, Y + m.h))
        alt.paste(ImageChops.lighter(teil, neu), (X, Y))
    # Weisse Teile auf schwarzem Grund: aus der Tinte gelöscht ist genug, Papier nur über fremder Tinte nötig
    return True
