"""Seitenansichten von Flugzeugen, aus Grundformen gezeichnet (keine Fotos, keine Logos).

Der ICAO-Typcode bestimmt die Bauart; jede Bauart ist eine Handvoll Parameter.
Gezeichnet wird vierfach überabgetastet und erst am Schluss auf 1 Bit gebracht,
damit die Kanten auf dem E-Paper sauber sind. Die Nase zeigt nach rechts.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

SS = 4  # Überabtastung

HELI = ("EC", "AS3", "AS5", "AS6", "H1", "H2", "H5", "H6", "R22", "R44", "R66", "B06", "B05", "B21", "B22", "B23", "B407", "B412", "B427",
        "B429", "B430", "B47G", "B505", "A109", "A119", "A129", "A139", "A149", "A169", "A189", "S76", "S61", "S64", "S70", "S92", "NH90",
        "AW", "EH10", "SUPU", "KMAX", "K126", "BK17", "MD52", "MD60", "MD90", "EXPL", "UH1", "SA31", "SA34", "SA36", "SA3", "ALO2",
        "ALO3", "LAMA", "GAZL", "PUMA", "CH47", "H47", "MI8", "MI17", "MI2", "KA32", "EN28", "EN48", "CABR", "GUIM", "HUCO", "TIGR")
FIGHTER = ("F18", "F5", "F16", "F35", "EUFI", "RFAL", "TOR", "F15", "GRIF", "HAWK", "M346", "L39", "AJET")
QUAD = ("A34", "A38", "B74", "A400", "C17", "A124")
WIDE = ("A30", "A31", "A33", "A35", "B76", "B77", "B78", "MD11", "B72", "IL96", "A3ST")
REAR = ("GALX", "G280", "G150", "ASTR", "GLF", "GL5", "GL6", "GL7", "GLEX", "C650", "C750", "CRJ", "E135", "E145", "C25", "C5", "C56", "C68", "C700", "GLF", "GLEX", "GL5", "GL7", "FA", "F2TH", "F900",
        "LJ", "PC24", "CL3", "CL6", "E55P", "E50P", "H25", "BE40", "HDJT")
HIWING_TP = ("DHC6", "DH8", "AT4", "AT7", "PC6", "C208", "D228", "DHC7", "SF34", "C130", "C295", "CN35", "KODI")
LOWWING_TP = ("PC7", "PC9", "PC21", "PC12", "TBM", "P46T", "BE20", "B350", "BE9L", "DA42", "DA62", "SR22", "SR20", "S22T", "P28", "P32", "PA34", "PA46", "DA40", "DA20", "DV20",
              "DR40", "DR10", "BE33", "BE35", "BE36", "M20", "RV", "TB20", "TB10", "TOBA", "AP32")
HIWING_GA = ("C15", "C17", "C18", "C82", "C20", "C21", "P18", "AT3", "PC6")


BALLON = ("BALL", "ZZZZBALL")
SEGLER = ("GLID", "ASK", "ASW", "ASG", "ASH", "DG", "LS", "VENT", "DISC", "DUOD", "NIMB", "JANU", "ARCS", "JS1", "JS3", "ANTA",
          "GROB", "G103", "G109", "SF25", "SF34X")


def bauart(code: str) -> str:
    c = (code or "").upper()
    if c.startswith(BALLON):
        return "ballon"
    if c.startswith(SEGLER) and not c.startswith(("LS1", "LS2")):
        return "segler"
    if c in ("C17", "C5", "C5M"):
        return "quad"
    if c.startswith("H25"):          # Hawker 800/900, kein Helikopter trotz "H2"
        return "rear"
    for name, liste in (("heli", HELI), ("fighter", FIGHTER), ("hiwing_tp", HIWING_TP), ("hiwing_ga", HIWING_GA),
                        ("quad", QUAD), ("lowwing_tp", LOWWING_TP), ("rear", REAR), ("wide", WIDE)):
        if c.startswith(liste):
            if name == "wide" and c.startswith(("A31", "A32")) and not c.startswith("A310"):
                return "narrow"
            return name
    if c in ("ULAC", "ULM", "PARA"):
        return "hiwing_ga"
    if c == "GYRO":
        return "heli"
    # Verkehrsflugzeuge stehen praktisch alle im ICAO-Verzeichnis. Was dort fehlt, ist meist klein.
    return aus_icao(c) or ("lowwing_tp" if c else "narrow")


_ICAO = None
HOCH_P = ("CESSNA", "MAULE", "AVIAT", "AERONCA", "CHAMPION", "BELLANCA", "PIPER PA-18", "PIPER PA-22", "PIPER J-3",
          "TECNAM P-92", "AEROPRAKT", "IKARUS", "COMCO", "SAVAGE", "ZENAIR CH-7", "KITFOX", "PARTENAVIA", "HELIO",
          "DE HAVILLAND CANADA DHC-2", "DE HAVILLAND CANADA DHC-3", "PILATUS PC-6", "WILGA", "STINSON", "TAYLORCRAFT")
TIEF_P = ("CESSNA 3", "CESSNA 4", "CESSNA T-3", "CESSNA TTX", "CESSNA 1-", "CESSNA 5", "CESSNA 6", "CESSNA 7")
HOCH_T = ("CESSNA 208", "DE HAVILLAND", "VIKING", "ATR", "DORNIER", "SHORTS", "LET ", "CASA", "AIRBUS DEFENCE",
          "QUEST", "DAHER Kodiak", "PILATUS PC-6", "GIPPSLAND", "ANTONOV", "FOKKER F-27", "FOKKER 50", "BOMBARDIER Dash",
          "LOCKHEED C-130", "LOCKHEED MARTIN C-130", "TRANSALL", "EMBRAER C-390")


def aus_icao(c: str) -> str | None:
    """Bauart aus dem ICAO-Typenverzeichnis (Doc 8643): Art (L/H/G...), Triebwerke, Antrieb, Wirbelschleppe.
    So wird ein unbekannter Typ nicht mehr zum Verkehrsflugzeug, nur weil er in keiner Liste steht."""
    global _ICAO
    if _ICAO is None:
        import json
        import os
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "karte", "icao_typen.json"),
                      encoding="utf-8") as f:
                _ICAO = json.load(f)
        except (OSError, ValueError):
            _ICAO = {}
    e = _ICAO.get(c)
    if not e or len(e[1]) < 3:
        return None
    name, desc, wtc = e[0].upper(), e[1], e[2]
    art, n, antrieb = desc[0], desc[1], desc[2]
    if art in ("H", "G"):
        return "heli"
    n = int(n) if n.isdigit() else 1
    if antrieb == "J":
        if wtc in ("H", "J") or n >= 4:
            return "quad" if n >= 4 else "wide"
        if wtc == "M" and n == 2:
            return "narrow"
        return "rear"                                   # Geschäftsreisejets, auch Dreistrahler
    if antrieb == "T":
        if n >= 4:
            return "quad"
        return "hiwing_tp" if name.startswith(tuple(x.upper() for x in HOCH_T)) else "lowwing_tp"
    if antrieb in ("P", "E"):                           # Kolben oder elektrisch
        hoch = name.startswith(HOCH_P) and not name.startswith(TIEF_P)
        return "hiwing_ga" if hoch else "lowwing_tp"
    return None


class _Pen:
    def __init__(self, w, h, length, cy, x0):
        self.img = Image.new("L", (w * SS, h * SS), 255)
        self.d = ImageDraw.Draw(self.img)
        self.L, self.cy, self.x0 = length * SS, cy * SS, x0 * SS
        self.lw = 2 * SS - 2

    def p(self, x, y):
        return (self.x0 + x * self.L, self.cy - y * self.L)

    def poly(self, pts, fill=255):
        self.d.polygon([self.p(*q) for q in pts], fill=fill, outline=0, width=self.lw)

    def ell(self, x0, y0, x1, y1, fill=255):
        a, b = self.p(x0, y1), self.p(x1, y0)
        self.d.ellipse((a[0], a[1], b[0], b[1]), fill=fill, outline=0, width=self.lw)

    def line(self, pts, w=1.0):
        self.d.line([self.p(*q) for q in pts], fill=0, width=max(1, int(self.lw * w)))

    def fertig(self):
        small = self.img.resize((self.img.width // SS, self.img.height // SS), Image.LANCZOS)
        return small.point(lambda v: 255 if v > 150 else 0).convert("1")


def _rumpf(p, h, nose=0.10, tail=0.22, x_end=1.0, tip_y=-0.15):
    """Rumpf mit runder Nase rechts und hochgezogenem Heck links (Koordinaten in Rumpflängen)."""
    top, bot = h / 2, -h / 2
    pts = [(0.0, top), (x_end - nose, top)]
    for k in range(1, 12):   # Nase: Viertelellipse oben, dann unten
        t = k / 12 * math.pi / 2
        pts.append((x_end - nose + nose * math.sin(t), tip_y * h + (top - tip_y * h) * math.cos(t)))
    for k in range(0, 12):
        t = k / 12 * math.pi / 2
        pts.append((x_end - nose + nose * math.cos(t), tip_y * h - (tip_y * h - bot) * math.sin(t)))
    pts += [(tail, bot), (0.01, top - h * 0.28), (0.0, top - h * 0.15)]
    p.poly(pts)


def _fenster(p, h, x0=0.22, x1=0.82, y=0.12, step=0.022):
    x = x0
    while x < x1:
        p.line([(x, y * h), (x + step * 0.45, y * h)], 1.1)
        x += step


def _cockpit(p, h, x_end=1.0, nose=0.10):
    p.line([(x_end - nose * 0.75, h * 0.22), (x_end - nose * 0.35, h * 0.16)], 1.2)


def zeichnen(code: str, w: int, h: int, military: bool = False) -> Image.Image:
    art = bauart(code)
    if art in ("heli",):
        return _heli(w, h, military)
    if art == "fighter":
        return _fighter(w, h)
    pad = 8
    L = w - 2 * pad
    hf = {"narrow": 0.10, "wide": 0.11, "quad": 0.11, "rear": 0.10, "hiwing_tp": 0.10,
          "lowwing_tp": 0.10, "hiwing_ga": 0.13}[art]
    fin = {"narrow": 0.16, "wide": 0.17, "quad": 0.17, "rear": 0.17, "hiwing_tp": 0.17,
           "lowwing_tp": 0.15, "hiwing_ga": 0.17}[art]
    # Höhe passend machen: Seitenleitwerk oben, Triebwerk/Fahrwerk unten
    total = hf / 2 + fin + hf * 0.9
    L = min(L, int((h - 6) / total))
    cy = 3 + (hf / 2 + fin) * L
    p = _Pen(w, h, L, cy, (w - L) / 2)
    top = hf / 2

    # Höhenleitwerk hinten (dünner Keil), bei T-Leitwerk oben auf der Flosse
    t_tail = art in ("rear", "lowwing_tp") and code.upper().startswith(("CRJ", "E135", "E145", "GLF", "GLEX", "LJ", "PC12", "PC24", "C25", "C5", "C68", "FA", "F2TH", "BE20", "B350", "PC7", "PC9", "PC21")) and not code.upper().startswith(("PC7", "PC9", "PC21"))
    # Seitenleitwerk
    sweep = 0.10 if art in ("narrow", "wide", "quad", "rear") else 0.06
    p.poly([(0.17, top - 0.005), (0.17 - sweep, top + fin), (0.02 - sweep * 0.2, top + fin), (0.0, top - 0.005)],
           fill=0 if military else 255)
    if t_tail:
        p.poly([(0.06 - sweep * 0.8, top + fin), (0.17 - sweep * 0.9, top + fin + 0.012), (0.0 - sweep * 0.2, top + fin + 0.006)])
    _rumpf(p, hf, nose=0.11 if art in ("narrow", "wide", "quad", "rear") else 0.09)
    if not t_tail:
        p.poly([(-0.02, top * 0.62), (0.05, top * 0.70), (0.15, top * 0.50), (0.13, top * 0.28), (0.0, top * 0.36)])

    if art in ("narrow", "wide", "quad"):
        _fenster(p, hf)
        _cockpit(p, hf, nose=0.11)
        # Flügel (von der Seite nur als flache Kante) und Triebwerke darunter
        p.poly([(0.33, -top * 0.70), (0.62, -top * 0.55), (0.64, -top * 0.80), (0.38, -top * 1.12)])
        eng_h = hf * (0.55 if art == "wide" else 0.48 if art == "quad" else 0.45)
        xs = [0.47, 0.40] if art == "quad" else [0.50]
        for xe in xs:
            el = 0.15 if art == "wide" else 0.12
            p.poly([(xe + 0.03, -top * 0.75), (xe + 0.07, -top * 0.75), (xe + 0.06, -top - eng_h * 0.2), (xe + 0.02, -top - eng_h * 0.2)])
            p.ell(xe, -top - eng_h * 1.05, xe + el, -top - eng_h * 0.05)
            p.line([(xe + el * 0.92, -top - eng_h * 0.95), (xe + el * 0.92, -top - eng_h * 0.15)], 0.8)
    elif art == "rear":
        _fenster(p, hf, x0=0.32, x1=0.80, step=0.04)
        _cockpit(p, hf, nose=0.11)
        p.poly([(0.40, -top * 0.70), (0.64, -top * 0.55), (0.66, -top * 0.80), (0.44, -top * 1.10)])
        p.poly([(0.27, top * 0.2), (0.31, top * 0.2), (0.30, top * 0.6), (0.26, top * 0.6)])
        p.ell(0.14, top * 0.30, 0.32, top * 1.25)
        p.line([(0.30, top * 0.42), (0.30, top * 1.13)], 0.8)
    elif art == "hiwing_tp":
        _fenster(p, hf, x0=0.28, x1=0.74, step=0.05)
        _cockpit(p, hf, nose=0.09)
        p.poly([(0.36, top * 0.92), (0.40, top * 1.30), (0.66, top * 1.30), (0.68, top * 0.92)])   # Flügel auf dem Rumpf
        p.ell(0.50, top * 0.55, 0.74, top * 1.45)                                                 # Triebwerksgondel
        p.line([(0.755, top * 2.05), (0.755, -top * 0.05)], 0.8)                                  # Propellerkreis
        p.line([(0.55, -top), (0.56, -top * 1.55)], 0.9)
        p.ell(0.535, -top * 1.80, 0.595, -top * 1.32)
        p.line([(0.86, -top), (0.87, -top * 1.45)], 0.9)
        p.ell(0.85, -top * 1.68, 0.90, -top * 1.28)
    elif art == "lowwing_tp":
        p.poly([(0.56, top * 0.95), (0.64, top * 1.75), (0.80, top * 1.70), (0.88, top * 0.95)])  # Kanzel
        p.line([(0.71, top * 1.72), (0.70, top * 0.98)], 0.7)
        p.poly([(0.42, -top * 0.55), (0.70, -top * 0.45), (0.72, -top * 0.75), (0.46, -top * 1.05)])
        p.line([(1.01, top * 1.1), (1.01, -top * 1.1)], 0.8)
        p.ell(0.995, -top * 0.15, 1.03, top * 0.15, fill=0)
    else:  # Hochdecker, Kleinflugzeug
        p.poly([(0.36, top * 1.02), (0.70, top * 1.06), (0.71, top * 0.92), (0.37, top * 0.86)])
        p.poly([(0.60, top * 0.55), (0.78, top * 0.70), (0.80, top * 0.10), (0.60, top * 0.10)])
        p.line([(0.48, top * 0.88), (0.62, -top * 0.95)], 0.8)
        p.line([(0.62, -top), (0.64, -top * 1.55)], 0.9)
        p.ell(0.62, -top * 1.75, 0.68, -top * 1.35)
        p.line([(1.01, top * 0.9), (1.01, -top * 0.9)], 0.8)
    return p.fertig()


def _heli(w, h, military):
    L = min(w - 16, int((h - 6) / 0.42))
    p = _Pen(w, h, L, 3 + 0.16 * L, (w - L) / 2)
    p.line([(0.08, 0.13), (0.92, 0.13)], 1.0)                                  # Hauptrotor
    p.poly([(0.44, 0.08), (0.48, 0.12), (0.52, 0.12), (0.56, 0.08)])            # Rotorkopf
    p.poly([(0.0, 0.10), (0.06, 0.10), (0.42, 0.03), (0.42, -0.02), (0.06, 0.02), (0.02, 0.0)])   # Heckausleger
    p.poly([(0.0, 0.03), (0.02, 0.17), (0.07, 0.17), (0.09, 0.05)], fill=0 if military else 255)  # Flosse
    p.ell(0.01, 0.04, 0.07, 0.12)                                                # Fenestron
    pts = [(0.34, 0.07), (0.62, 0.10)]
    for k in range(1, 13):                                                      # Bug: Viertelkreis nach unten
        t = math.pi / 2 * k / 12
        pts.append((0.62 + 0.30 * math.sin(t), -0.04 + 0.14 * math.cos(t)))
    pts += [(0.88, -0.10), (0.80, -0.15), (0.40, -0.15), (0.32, -0.07)]
    p.poly(pts)
    p.poly([(0.70, 0.085), (0.84, 0.05), (0.91, -0.03), (0.74, -0.03)])        # Cockpitscheibe
    p.poly([(0.50, 0.07), (0.62, 0.07), (0.62, -0.06), (0.50, -0.06)])         # Kabinentür
    p.line([(0.45, -0.16), (0.42, -0.23)], 0.9); p.line([(0.78, -0.16), (0.80, -0.23)], 0.9)
    p.line([(0.36, -0.23), (0.88, -0.23), (0.92, -0.20)], 1.0)               # Kufen
    return p.fertig()


def _fighter(w, h):
    L = min(w - 16, int((h - 6) / 0.30))
    p = _Pen(w, h, L, 3 + 0.19 * L, (w - L) / 2)
    p.poly([(0.06, 0.03), (0.0, 0.19), (0.07, 0.19), (0.20, 0.03)], fill=0)     # zwei Seitenleitwerke
    p.poly([(0.12, 0.03), (0.08, 0.17), (0.13, 0.17), (0.25, 0.03)])
    body = [(0.0, 0.03), (0.70, 0.04), (0.80, 0.03), (1.0, -0.005), (0.80, -0.035), (0.55, -0.05),
            (0.30, -0.055), (0.02, -0.035)]
    p.poly(body)
    p.poly([(0.62, 0.035), (0.70, 0.075), (0.78, 0.07), (0.84, 0.025)])           # Kanzel
    p.poly([(0.50, -0.05), (0.62, -0.03), (0.62, -0.075), (0.52, -0.08)])         # Lufteinlauf
    p.poly([(0.22, -0.02), (0.56, -0.01), (0.30, -0.06)])                         # Flügel
    p.poly([(0.0, 0.0), (0.12, -0.005), (0.02, -0.04)])                           # Höhenleitwerk
    p.ell(-0.02, -0.03, 0.02, 0.02, fill=0)                                      # Düse
    return p.fertig()
