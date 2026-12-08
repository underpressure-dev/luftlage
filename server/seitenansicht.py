"""Detaillierte Seitenansichten (Nase rechts), gezeichnet auf ein kunst.Blatt.

Jede Bauart besteht aus echten Bauteilen in typischen Proportionen:
Rumpf aus glatten Kurven (Heckkonus, zylindrischer Teil, Bug), Cockpitscheiben,
Kabinenfenster, Türen, Seitenleitwerk mit Ruder, Höhenleitwerk, Flügel mit
Winglet, Rumpf-Flügel-Verkleidung, Triebwerke mit Einlauflippe, Fan-Haube und
Schubdüse, Propeller als Kreisscheibe mit Spinner, Hubschrauber mit Rotorkopf,
Fenestron und Kufen. Die Unterseiten sind wie bei einem Stich fein schraffiert.

Koordinaten der Teile: x in Rumpflängen von 0 (Heckspitze) bis 1 (Bugspitze),
y in Rumpflängen nach oben, 0 = Rumpfmitte.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from kunst import Blatt
from silhouette import bauart


class Zeichner:
    def __init__(self, b: Blatt, box, laenge_px, mitte_y, x0):
        self.b, self.box = b, box
        self.L, self.cy, self.x0 = laenge_px, mitte_y, x0

    def p(self, x, y):
        return (self.x0 + x * self.L, self.cy - y * self.L)

    def pts(self, liste):
        return [self.p(x, y) for x, y in liste]

    # Fläche weiss mit Kontur (verdeckt, was dahinter liegt)
    def teil(self, liste, kontur=0.75, schwarz=False, schraffur_unter=None):
        P = self.pts(liste)
        self._frei_tinte(P)
        if schwarz:
            self.b.vieleck(P, True)
        else:
            self.b.vieleck(P, False, max(1.0, kontur * 1.35))
        if schraffur_unter is not None:
            self.schraffur(liste, schraffur_unter)

    def _frei_tinte(self, P):
        """Weisse Fläche muss auch die Tinte darunter löschen (spätere Teile liegen vorne)."""
        from PIL import ImageDraw as D
        m = Image.new("L", self.b.tinte.size, 0)
        D.Draw(m).polygon([(x * 3, y * 3) for x, y in P], fill=255)
        t = np.array(self.b.tinte)
        t[np.array(m) > 0] = 0
        self.b.tinte = Image.fromarray(t)
        self.b._d["tinte"] = ImageDraw.Draw(self.b.tinte)
        # Raster unter dem Teil ebenfalls weg
        k = np.array(m.resize((self.b.w, self.b.h), Image.BOX)) > 127
        self.b.raster &= ~k

    def linie(self, liste, breite=0.5):
        self.b.linie(self.pts(liste), max(0.7, breite * 1.4))

    def ellipse(self, cx, cy, rx, ry, fuellen=False, breite=0.6, frei=True):
        X, Y = self.p(cx, cy)
        box = (X - rx * self.L, Y - ry * self.L, X + rx * self.L, Y + ry * self.L)
        if frei and not fuellen:
            P = [(X + rx * self.L * math.cos(t), Y + ry * self.L * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 48)]
            self._frei_tinte(P)
        self.b.ellipse(box, fuellen, max(0.8, breite * 1.3))

    def schraffur(self, liste, y_grenze, abstand=2):
        """Gravur: waagrechte Linien im Teil unterhalb y_grenze (Rumpfeinheiten)."""
        P = self.pts(liste)
        m = Image.new("L", (self.b.w * 3, self.b.h * 3), 0)
        ImageDraw.Draw(m).polygon([(x * 3, y * 3) for x, y in P], fill=255)
        a = np.array(m.resize((self.b.w, self.b.h), Image.BOX)) > 160
        yg = self.p(0, y_grenze)[1]
        yy = np.arange(self.b.h)[:, None]
        self.b.raster |= a & (yy > yg) & (yy % abstand == 0)

    def fenster(self, x0, x1, y, schritt, w, h):
        x = x0
        while x <= x1:
            X, Y = self.p(x, y)
            self.b.rechteck((X - w / 2, Y - h / 2, X + w / 2, Y + h / 2), radius=min(w, h) / 2.2)
            x += schritt


def _kurve(x0, x1, y0, y1, n=14, form="cos"):
    out = []
    for i in range(n + 1):
        t = i / n
        if form == "cos":
            f = (1 - math.cos(math.pi * t)) / 2
        elif form == "ell":      # Viertelellipse, steil am Ende
            f = math.sin(math.pi / 2 * t)
        else:                    # Viertelellipse, steil am Anfang
            f = 1 - math.cos(math.pi / 2 * t)
        out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * f))
    return out


def rumpf(R, bug=0.12, heck=0.30, heck_oben=0.20, spitze_unten=0.30, spitze_oben=0.62, bug_spitze=-0.18):
    """Umriss im Uhrzeigersinn: Heckspitze, Oberseite, Bug, Unterseite."""
    oben = _kurve(0.0, heck_oben, R * spitze_oben, R, form="ell")
    oben += [(1 - bug, R)]
    # Bug oben: Superellipse, Cockpit leicht abgeflacht
    for i in range(1, 19):
        t = i / 18
        oben.append((1 - bug + bug * math.sin(t * math.pi / 2) ** 0.9, bug_spitze * R + (R - bug_spitze * R) * math.cos(t * math.pi / 2) ** 1.25))
    unten = []
    for i in range(1, 15):
        t = i / 14
        unten.append((1 - bug * (1 - math.cos(t * math.pi / 2) ** 0.8), bug_spitze * R - (R + bug_spitze * R) * math.sin(t * math.pi / 2) ** 1.4))
    unten.append((heck, -R))
    unten += _kurve(heck, 0.0, -R, R * spitze_unten, form="cos")[1:]
    return oben + unten


def _leitwerk_senkrecht(z: Zeichner, R, hoehe, wurzel=(0.03, 0.22), spitze=(0.0, 0.09), schwarz=False, t_leitwerk=False):
    w0, w1 = wurzel
    s0, s1 = spitze
    P = [(w1 + 0.03, R * 0.98), (w1, R * 1.05), (s1, R + hoehe), (s0, R + hoehe), (w0 - 0.012, R * 0.70)]
    z.teil(P, 0.75, schwarz=schwarz)
    # Ruder: Linie parallel zur Hinterkante
    z.linie([(w0 + 0.03, R * 1.02), (s0 + 0.022, R + hoehe * 0.95)], 0.4)
    z.linie([(s0 + 0.022, R + hoehe * 0.95), (s0 + 0.004, R + hoehe * 0.95)], 0.4)
    # Rückenflosse (Dorsal) als sanfter Übergang
    z.linie(_kurve(w1 + 0.09, w1 - 0.01, R * 1.0, R * 1.18, form="ein"), 0.5)
    if t_leitwerk:
        z.teil([(s0 - 0.03, R + hoehe + 0.004), (s1 + 0.035, R + hoehe + 0.012),
                (s1 + 0.03, R + hoehe - 0.006), (s0 - 0.03, R + hoehe - 0.006)], 0.6)


def _hoehenleitwerk(z: Zeichner, R, x0=0.0, x1=0.15, y=0.25):
    z.teil([(x0 - 0.02, R * (y + 0.18)), (x0 + 0.05, R * (y + 0.24)), (x1, R * (y + 0.05)),
            (x1 - 0.02, R * (y - 0.08)), (x0 + 0.02, R * (y + 0.02))], 0.6)


def _turbofan(z: Zeichner, cx, cy, r, laenge, pylon_zu=None):
    """Triebwerk: Pylon, Fan-Haube, Einlauflippe, Kernmotor mit Schubdüse."""
    vorne, hinten = cx + laenge / 2, cx - laenge / 2
    if pylon_zu:
        z.teil([(hinten + laenge * 0.05, cy + r * 0.6), (vorne - laenge * 0.25, cy + r * 0.8),
                (pylon_zu[0], pylon_zu[1]), (hinten - laenge * 0.12, pylon_zu[1] - r * 0.1)], 0.6)
    # Kernmotor hinten (schmaler) mit Düsenkegel
    z.teil([(hinten + laenge * 0.1, cy + r * 0.62), (hinten - laenge * 0.22, cy + r * 0.40),
            (hinten - laenge * 0.22, cy - r * 0.40), (hinten + laenge * 0.1, cy - r * 0.62)], 0.6,
           schraffur_unter=cy - r * 0.05)
    z.teil([(hinten - laenge * 0.22, cy + r * 0.28), (hinten - laenge * 0.36, cy), (hinten - laenge * 0.22, cy - r * 0.28)], 0.5)
    # Fan-Haube
    haube = _kurve(hinten, vorne - laenge * 0.08, cy + r * 0.86, cy + r, form="ell") + \
        [(vorne, cy + r * 0.97), (vorne, cy - r * 0.97)] + \
        _kurve(vorne - laenge * 0.08, hinten, cy - r, cy - r * 0.86, form="ein")
    z.teil(haube, 0.75, schraffur_unter=cy - r * 0.15)
    z.linie([(cx + laenge * 0.08, cy + r * 0.97), (cx + laenge * 0.08, cy - r * 0.97)], 0.35)   # Trennfuge
    z.ellipse(vorne, cy, laenge * 0.055, r * 0.99, fuellen=False, breite=0.6)                     # Einlauflippe
    z.ellipse(vorne + laenge * 0.004, cy, laenge * 0.025, r * 0.78, fuellen=True)                 # Einlauf dunkel


def _propeller(z: Zeichner, x, y, r, spinner=0.018):
    z.ellipse(x + 0.004, y, 0.012, r, fuellen=False, breite=0.45)                                 # Propellerkreis
    for k in (-0.55, 0.0, 0.55):                                                                  # angedeutete Blätter
        z.linie([(x + 0.003, y), (x + 0.006, y + r * 0.92 * math.cos(k * 1.2) * (1 if k >= 0 else -1))], 0.9)
    z.teil(_kurve(x - 0.002, x + spinner * 1.6, y + spinner * 0.9, y, form="ell") +
           _kurve(x + spinner * 1.6, x - 0.002, y, y - spinner * 0.9, form="ein"), 0.6)


def _abzeichen(z: Zeichner, x, y, s=0.022):
    """Hoheitszeichen der Schweizer Luftwaffe: Quadrat mit weissem Kreuz (rot ist auf dem Panel schwarz)."""
    X, Y = z.p(x, y)
    h = s * z.L / 2
    z.b.rechteck((X - h, Y - h, X + h, Y + h))
    a, d = h * 0.62, h * 0.2
    z.b.rechteck((X - a, Y - d, X + a, Y + d), ebene="papier")
    z.b.rechteck((X - d, Y - a, X + d, Y + a), ebene="papier")


def _kabine_glas(z: Zeichner, scheiben, streben=()):
    """Verglasung schwarz, Rahmen weiss ausgespart."""
    for P in scheiben:
        z.b.vieleck(z.pts(P), True)
    for (x0, y0), (x1, y1) in streben:
        z.b.linie(z.pts([(x0, y0), (x1, y1)]), 1.2, "papier")


def _fahrwerk_fest(z: Zeichner, x, y_rumpf, y_rad, r=0.018, schuh=True):
    z.linie([(x + 0.012, y_rumpf), (x, y_rad + r * 0.5)], 1.1)
    if schuh:
        z.teil(_kurve(x - 0.035, x - 0.005, y_rad - r * 0.1, y_rad + r, form="ell") + [(x + 0.02, y_rad + r)] +
               _kurve(x + 0.02, x + 0.045, y_rad + r, y_rad - r * 0.3, form="ein") + [(x + 0.035, y_rad - r), (x - 0.03, y_rad - r)],
               0.7, schraffur_unter=y_rad)
    else:
        z.ellipse(x, y_rad, r * 0.9, r, fuellen=False, breite=0.8)


# =========================================================================== Bauarten

def _verkehrsflugzeug(z: Zeichner, art: str, mil: bool, code: str):
    breit = art in ("wide", "quad")
    R = 0.060 if breit else 0.056
    # Höhenleitwerk und Seitenleitwerk liegen hinter dem Rumpf
    _hoehenleitwerk(z, R, 0.0, 0.16, 0.20)
    umriss = rumpf(R, bug=0.11, heck=0.30, heck_oben=0.20, spitze_unten=0.25, spitze_oben=0.55)
    if code.upper().startswith(("B74",)):    # Oberdeck
        umriss = [(x, y + (R * 0.42 * max(0, min(1, (x - 0.66) / 0.10)) if 0.66 < x < 0.94 and y > 0 else 0)) for x, y in umriss]
    z.teil(umriss, 0.8, schraffur_unter=-R * 0.30)
    _leitwerk_senkrecht(z, R, 0.155 if breit else 0.15, (0.035, 0.22), (0.0, 0.085))
    if mil:
        _abzeichen(z, 0.085, R + 0.085, 0.03)
    # Bauchverkleidung Flügelansatz
    z.teil(_kurve(0.40, 0.50, -R * 0.92, -R * 1.16, form="ell") + [(0.60, -R * 1.16)] +
           _kurve(0.60, 0.66, -R * 1.16, -R * 0.92, form="ein"), 0.6, schraffur_unter=-R * 1.05)
    # Fenster, Türen, Cockpit
    z.fenster(0.20, 0.84, R * 0.28, 0.0125 if not breit else 0.0105, 1.6, 2.3)
    for xt in (0.86, 0.505, 0.20) if not breit else (0.86, 0.71, 0.51, 0.33, 0.19):
        X, Y = z.p(xt, R * 0.18)
        z.b.rechteck((X - 2.4, Y - R * z.L * 0.62, X + 2.4, Y + R * z.L * 0.48), fuellen=False, breite=0.4, radius=1.2)
    cp = [(0.915, R * 0.50), (0.935, R * 0.53), (0.948, R * 0.30), (0.925, R * 0.28)]
    z.b.vieleck(z.pts(cp), True)
    z.b.vieleck(z.pts([(0.938, R * 0.52), (0.952, R * 0.45), (0.958, R * 0.30), (0.951, R * 0.30)]), True)
    z.linie([(0.986, -R * 0.05), (0.97, -R * 0.55)], 0.35)                                       # Radomfuge
    # Ferner Flügel (Hinterkante sichtbar unter dem Rumpf) und naher Flügel mit Winglet
    z.teil([(0.37, -R * 0.55), (0.62, -R * 0.78), (0.60, -R * 0.95), (0.36, -R * 0.70)], 0.6)
    vorn = [(0.60, -R * 0.85), (0.47, -R * 0.62), (0.33, -R * 0.36), (0.30, -R * 0.30), (0.305, -R * 0.42),
            (0.41, -R * 0.72), (0.56, -R * 1.02)]
    z.teil(vorn, 0.7, schraffur_unter=-R * 0.75)
    for xk in (0.40, 0.45, 0.50):                                                                # Klappenschienen
        z.teil([(xk, -R * (0.53 + (0.5 - xk) * 1.6)), (xk - 0.022, -R * (0.62 + (0.5 - xk) * 1.6)),
                (xk + 0.004, -R * (0.62 + (0.5 - xk) * 1.6))], 0.4)
    if not code.upper().startswith(("A33", "A34", "B77", "B76")):                               # Winglet
        z.teil([(0.305, -R * 0.36), (0.29, R * 0.55), (0.272, R * 0.62), (0.287, -R * 0.40)], 0.6)
    # Triebwerke
    if art == "quad":
        _turbofan(z, 0.395, -R * 1.25, R * 0.40, 0.085, pylon_zu=(0.43, -R * 0.62))
        _turbofan(z, 0.515, -R * 1.45, R * 0.46, 0.095, pylon_zu=(0.55, -R * 0.88))
    else:
        r = R * (0.62 if breit else 0.52)
        _turbofan(z, 0.535, -R * 1.38 - (r - R * 0.52), r, 0.115 if breit else 0.10, pylon_zu=(0.565, -R * 0.88))
    z.linie([(0.79, R * 1.0), (0.79, R * 1.12)], 0.6)                                            # Antenne
    z.linie([(0.70, -R * 1.0), (0.70, -R * 1.1)], 0.5)


def _geschaeftsreise(z: Zeichner, mil: bool, code: str):
    R = 0.050
    umriss = rumpf(R, bug=0.15, heck=0.30, heck_oben=0.22, spitze_unten=0.30, spitze_oben=0.62, bug_spitze=-0.22)
    z.teil(umriss, 0.8, schraffur_unter=-R * 0.30)
    _leitwerk_senkrecht(z, R, 0.15, (0.04, 0.20), (0.0, 0.075), t_leitwerk=True)
    if mil:
        _abzeichen(z, 0.085, R + 0.075, 0.03)
    # Flügel tief, mit Winglet
    z.teil([(0.42, -R * 0.55), (0.66, -R * 0.72), (0.64, -R * 0.92), (0.40, -R * 0.75)], 0.6)
    z.teil([(0.64, -R * 0.80), (0.50, -R * 0.62), (0.38, -R * 0.40), (0.36, -R * 0.36), (0.365, -R * 0.50),
            (0.46, -R * 0.78), (0.60, -R * 1.02)], 0.7, schraffur_unter=-R * 0.80)
    z.teil([(0.366, -R * 0.40), (0.35, R * 0.60), (0.334, R * 0.66), (0.348, -R * 0.45)], 0.6)
    # Ovale Fenster, Tür vorne, Cockpit
    z.fenster(0.43, 0.78, R * 0.18, 0.05, 3.6, 3.0)
    X, Y = z.p(0.82, R * 0.05)
    z.b.rechteck((X - 3.4, Y - R * z.L * 0.68, X + 3.4, Y + R * z.L * 0.62), fuellen=False, breite=0.45, radius=1.5)
    z.b.vieleck(z.pts([(0.885, R * 0.55), (0.912, R * 0.55), (0.928, R * 0.22), (0.895, R * 0.24)]), True)
    z.b.vieleck(z.pts([(0.916, R * 0.52), (0.934, R * 0.40), (0.942, R * 0.22), (0.932, R * 0.22)]), True)
    # Heckmotoren mit Pylon
    _turbofan(z, 0.235, R * 0.78, R * 0.46, 0.115, pylon_zu=(0.25, R * 0.45))


def _turboprop_hoch(z: Zeichner, mil: bool, code: str):
    R = 0.060
    twin = code.upper().startswith("DHC6")
    _hoehenleitwerk(z, R, 0.0, 0.14, 0.45)
    umriss = rumpf(R, bug=0.10, heck=0.36, heck_oben=0.12, spitze_unten=0.45, spitze_oben=0.80, bug_spitze=-0.10)
    z.teil(umriss, 0.8, schraffur_unter=-R * 0.30)
    _leitwerk_senkrecht(z, R, 0.15, (0.03, 0.17), (0.0, 0.08))
    if mil:
        _abzeichen(z, 0.075, R + 0.075, 0.03)
    z.fenster(0.30, 0.72, R * 0.30, 0.05 if twin else 0.035, 3.4 if twin else 2.6, 3.4 if twin else 2.8)
    X, Y = z.p(0.26, R * 0.05)
    z.b.rechteck((X - 4, Y - R * z.L * 0.75, X + 4, Y + R * z.L * 0.70), fuellen=False, breite=0.45, radius=1)
    z.b.vieleck(z.pts([(0.86, R * 0.75), (0.905, R * 0.70), (0.93, R * 0.22), (0.88, R * 0.25)]), True)
    # Flügel oben, Gondel mit Propeller
    z.teil([(0.40, R * 1.02), (0.43, R * 1.24), (0.66, R * 1.24), (0.68, R * 1.02)], 0.7)
    gond = _kurve(0.48, 0.70, R * 0.55, R * 1.05, form="ell") + [(0.74, R * 0.95), (0.74, R * 0.35)] + _kurve(0.70, 0.52, R * 0.30, R * 0.65, form="ein")
    z.teil(gond, 0.7, schraffur_unter=R * 0.55)
    _propeller(z, 0.745, R * 0.66, R * 1.35)
    if twin:   # festes Fahrwerk
        z.linie([(0.60, -R), (0.58, -R * 1.9)], 1.0)
        z.ellipse(0.578, -R * 2.05, 0.022, R * 0.36, fuellen=False, breite=0.7)
        z.linie([(0.90, -R * 0.9), (0.905, -R * 1.75)], 0.9)
        z.ellipse(0.905, -R * 1.9, 0.017, R * 0.28, fuellen=False, breite=0.7)
    else:      # Fahrwerksgondel
        z.teil(_kurve(0.45, 0.52, -R * 0.85, -R * 1.25, form="ell") + [(0.62, -R * 1.25)] + _kurve(0.62, 0.66, -R * 1.25, -R * 0.85, form="ein"),
               0.6, schraffur_unter=-R * 1.0)


def _tiefdecker_klein(z: Zeichner, mil: bool, code: str):
    """Einmotoriger Tiefdecker mit Kolbenmotor (SR22, PA-28, DA40, ...): schlanker Rumpf,
    hohe Kabine, gepfeiltes Seitenleitwerk, festes Fahrwerk mit Radverkleidungen."""
    # Höhenleitwerk hinten
    z.teil([(0.0, 0.040), (0.03, 0.050), (0.135, 0.038), (0.13, 0.026), (0.01, 0.026)], 0.6)
    oben = [(0.0, 0.042), (0.20, 0.050), (0.40, 0.062)] + _kurve(0.40, 0.54, 0.062, 0.104, form="ell") +         [(0.64, 0.106)] + _kurve(0.64, 0.76, 0.106, 0.064, form="ein") + [(0.80, 0.058)] +         _kurve(0.80, 0.985, 0.058, 0.012, form="ein")
    unten = _kurve(0.985, 0.93, -0.012, -0.050, form="ell") + [(0.74, -0.062), (0.52, -0.064)] +         _kurve(0.52, 0.0, -0.064, 0.024, form="cos")[1:]
    umriss = oben + unten
    z.teil(umriss, 0.8, schraffur_unter=-0.028)
    # Seitenleitwerk, gepfeilt, mit Ruder
    fin = [(0.0, 0.040), (0.018, 0.168), (0.078, 0.170), (0.16, 0.056)]
    z.teil(fin, 0.8, schwarz=mil)
    if not mil:
        z.linie([(0.035, 0.050), (0.038, 0.160)], 0.4)
    # Kabine: Seitenscheibe und Windschutz
    z.b.vieleck(z.pts([(0.545, 0.096), (0.625, 0.099), (0.625, 0.066), (0.53, 0.066)]), True)
    z.b.vieleck(z.pts([(0.645, 0.099), (0.668, 0.097), (0.742, 0.066), (0.645, 0.066)]), True)
    z.b.vieleck(z.pts([(0.46, 0.080), (0.515, 0.090), (0.515, 0.066), (0.46, 0.066)]), True)
    z.linie([(0.64, 0.066), (0.64, -0.045)], 0.35)        # Türfuge
    z.linie([(0.52, 0.066), (0.52, -0.050)], 0.35)
    z.linie([(0.80, 0.058), (0.80, -0.055)], 0.35)        # Motorhaube
    for xl in (0.86, 0.88, 0.90):                         # Kühlluftschlitze
        z.linie([(xl, -0.018), (xl + 0.01, -0.018)], 0.6)
    # Flügel: Profil von der Seite, leicht V-förmig, ferne Spitze sichtbar
    z.linie([(0.53, -0.040), (0.60, -0.018)], 0.6)
    z.teil([(0.50, -0.040), (0.56, -0.030), (0.70, -0.036), (0.71, -0.050), (0.52, -0.058)], 0.7, schraffur_unter=-0.045)
    # Fahrwerk mit Radverkleidungen
    z.linie([(0.60, -0.058), (0.585, -0.098)], 1.1)
    z.teil(_kurve(0.55, 0.585, -0.106, -0.088, form="ell") + [(0.61, -0.088)] +
           _kurve(0.61, 0.635, -0.088, -0.108, form="ein") + [(0.62, -0.124), (0.555, -0.124)], 0.7,
           schraffur_unter=-0.108)
    z.linie([(0.90, -0.050), (0.905, -0.098)], 1.0)
    z.teil(_kurve(0.88, 0.90, -0.108, -0.094, form="ell") + [(0.915, -0.094)] +
           _kurve(0.915, 0.932, -0.094, -0.110, form="ein") + [(0.925, -0.122), (0.885, -0.122)], 0.6,
           schraffur_unter=-0.110)
    z.linie([(0.72, 0.106), (0.72, 0.118)], 0.5)          # Antenne
    _propeller(z, 0.99, 0.0, 0.085, spinner=0.022)


def _trainer(z: Zeichner, mil: bool, code: str):
    """Turboprop-Trainer mit Tandemkanzel (PC-7, PC-9, PC-21), Fahrwerk eingefahren."""
    pc21 = code.upper().startswith("PC21")
    z.teil([(0.0, 0.036), (0.035, 0.046), (0.15, 0.036), (0.145, 0.022), (0.01, 0.022)], 0.6)   # Höhenleitwerk
    oben = [(0.0, 0.034), (0.25, 0.050), (0.45, 0.062), (0.80, 0.064)] + _kurve(0.80, 0.99, 0.064, 0.012, form="ein")
    unten = _kurve(0.99, 0.92, -0.012, -0.052, form="ell") + [(0.62, -0.062), (0.45, -0.060)] + \
        _kurve(0.45, 0.0, -0.060, 0.020, form="cos")[1:]
    z.teil(oben + unten, 0.8, schraffur_unter=-0.026)
    # Seitenleitwerk mit Rückenflosse, Ruder
    z.teil([(0.0, 0.034), (0.022, 0.172), (0.085, 0.176), (0.16, 0.058), (0.26, 0.050)], 0.8)
    z.linie([(0.038, 0.046), (0.042, 0.166)], 0.4)
    if mil:
        _abzeichen(z, 0.075, 0.115, 0.034)
    # Bauchflosse
    z.teil([(0.03, 0.022), (0.05, -0.010), (0.14, 0.002), (0.15, 0.024)], 0.6)
    # Tandemkanzel
    kan = _kurve(0.47, 0.55, 0.062, 0.112, form="ell") + [(0.70, 0.118)] + _kurve(0.70, 0.80, 0.118, 0.064, form="ein")
    z.teil(kan, 0.8)
    _kabine_glas(z, [_kurve(0.48, 0.55, 0.064, 0.105, form="ell") + [(0.695, 0.111)] + _kurve(0.695, 0.788, 0.111, 0.066, form="ein")],
                 [((0.585, 0.066), (0.585, 0.112)), ((0.655, 0.066), (0.655, 0.114)), ((0.75, 0.066), (0.735, 0.100))])
    # Motorhaube, Auspuff, Lufteinlauf
    z.linie([(0.82, 0.062), (0.82, -0.054)], 0.35)
    z.teil([(0.86, -0.012), (0.89, -0.004), (0.895, -0.020), (0.865, -0.026)], 0.5, schwarz=True)
    z.teil(_kurve(0.88, 0.96, -0.050, -0.064, form="ell") + [(0.965, -0.050)], 0.5)
    # Tiefdecker-Flügel, Profil und ferne Spitze
    z.linie([(0.52, -0.042), (0.60, -0.020)], 0.6)
    z.teil([(0.46, -0.044), (0.53, -0.034), (0.70, -0.040), (0.71, -0.054), (0.48, -0.064)], 0.7, schraffur_unter=-0.05)
    z.linie([(0.79, 0.065), (0.79, 0.074)], 0.5)
    _propeller(z, 0.99, 0.0, 0.10 if pc21 else 0.092, spinner=0.024)


def _tiefdecker_prop(z: Zeichner, mil: bool, code: str):
    c = code.upper()
    if c.startswith(("PC7", "PC9", "PC21")):
        return _trainer(z, mil, code)
    if not c.startswith(("PC12", "TBM", "P46", "M600", "BE20", "B350", "BE9L", "DA42", "DA62", "PA34")):
        return _tiefdecker_klein(z, mil, code)
    R = 0.062
    _hoehenleitwerk(z, R, 0.0, 0.15, 0.10)
    umriss = rumpf(R, bug=0.16, heck=0.42, heck_oben=0.10, spitze_unten=0.30, spitze_oben=0.75, bug_spitze=-0.05)
    z.teil(umriss, 0.8, schraffur_unter=-R * 0.30)
    _leitwerk_senkrecht(z, R, 0.13, (0.02, 0.17), (0.0, 0.08), schwarz=False, t_leitwerk=c.startswith("PC12"))
    if mil:
        _abzeichen(z, 0.07, R + 0.07, 0.03)
    z.fenster(0.42, 0.70, R * 0.30, 0.05, 3.2, 3.0)
    z.b.vieleck(z.pts([(0.76, R * 0.80), (0.80, R * 0.78), (0.82, R * 0.30), (0.77, R * 0.32)]), True)
    z.teil([(0.40, -R * 0.55), (0.68, -R * 0.45), (0.70, -R * 0.75), (0.44, -R * 1.02)], 0.7, schraffur_unter=-R * 0.8)
    _propeller(z, 1.0, -R * 0.05, R * 1.6, spinner=0.03)


def _kleinflugzeug(z: Zeichner, mil: bool, code: str):
    """Einmotoriger Hochdecker (C172 und Verwandte): Kabine unter dem Flügel, Strebe, festes Fahrwerk."""
    z.teil([(0.0, 0.040), (0.03, 0.050), (0.135, 0.038), (0.13, 0.026), (0.01, 0.026)], 0.6)
    oben = [(0.0, 0.042), (0.20, 0.050), (0.44, 0.066)] + _kurve(0.44, 0.56, 0.066, 0.106, form="ell") + \
        [(0.71, 0.108)] + _kurve(0.71, 0.79, 0.108, 0.060, form="ein") + [(0.81, 0.058)] + \
        _kurve(0.81, 0.985, 0.058, 0.014, form="ein")
    unten = _kurve(0.985, 0.93, -0.012, -0.050, form="ell") + [(0.74, -0.062), (0.54, -0.064)] + \
        _kurve(0.54, 0.0, -0.064, 0.024, form="cos")[1:]
    z.teil(oben + unten, 0.8, schraffur_unter=-0.028)
    z.teil([(0.0, 0.042), (0.02, 0.170), (0.07, 0.172), (0.15, 0.058), (0.22, 0.052)], 0.8)
    z.linie([(0.034, 0.050), (0.036, 0.160)], 0.4)
    if mil:
        _abzeichen(z, 0.065, 0.11, 0.032)
    # Fenster unter dem Flügel
    _kabine_glas(z, [[(0.47, 0.072), (0.54, 0.096), (0.56, 0.096), (0.56, 0.066), (0.47, 0.066)],
                     [(0.585, 0.098), (0.69, 0.098), (0.69, 0.064), (0.585, 0.064)],
                     [(0.71, 0.098), (0.725, 0.098), (0.775, 0.064), (0.71, 0.064)]])
    z.linie([(0.70, 0.064), (0.70, -0.050)], 0.35)
    z.linie([(0.58, 0.064), (0.58, -0.055)], 0.35)
    z.linie([(0.81, 0.058), (0.81, -0.056)], 0.35)
    # Flügel oben (Profil) und Strebe
    z.teil([(0.54, 0.106), (0.57, 0.122), (0.74, 0.120), (0.75, 0.108)], 0.7)
    z.linie([(0.62, 0.108), (0.585, -0.050)], 1.0)
    # Fahrwerk
    _fahrwerk_fest(z, 0.58, -0.062, -0.112, 0.018)
    _fahrwerk_fest(z, 0.905, -0.050, -0.112, 0.016)
    _propeller(z, 0.99, 0.0, 0.085, spinner=0.022)


def _hubschrauber(z: Zeichner, mil: bool, code: str):
    # Heckausleger, Fenestron, Leitwerk
    z.teil([(0.04, 0.115), (0.10, 0.10), (0.40, 0.082), (0.40, 0.035), (0.10, 0.06), (0.05, 0.055)], 0.7)
    z.teil([(0.13, 0.06), (0.11, 0.035), (0.20, 0.04), (0.20, 0.065)], 0.5)                 # Höhenflosse
    z.teil([(0.0, 0.06), (0.015, 0.20), (0.075, 0.205), (0.10, 0.10), (0.08, 0.045)], 0.75)
    z.ellipse(0.055, 0.105, 0.034, 0.055, fuellen=False, breite=0.7)
    z.ellipse(0.055, 0.105, 0.022, 0.038, fuellen=False, breite=0.5)
    # Kabine
    kab = [(0.36, 0.10), (0.42, 0.135), (0.66, 0.14)] + \
        [(0.66 + 0.25 * math.sin(t), 0.02 + 0.12 * math.cos(t)) for t in np.linspace(0.15, math.pi / 2, 12)] + \
        [(0.92, -0.02), (0.88, -0.09), (0.78, -0.12), (0.42, -0.12), (0.36, -0.06), (0.34, 0.02)]
    z.teil(kab, 0.8, schraffur_unter=-0.07)
    if mil:
        _abzeichen(z, 0.47, 0.03, 0.04)
    # Triebwerksverkleidung oben
    z.teil(_kurve(0.40, 0.52, 0.13, 0.19, form="ell") + [(0.68, 0.19)] + _kurve(0.68, 0.74, 0.19, 0.14, form="ein"), 0.7)
    z.linie([(0.45, 0.145), (0.45, 0.185)], 0.4)
    z.linie([(0.60, 0.145), (0.60, 0.185)], 0.4)
    # Verglasung
    z.b.vieleck(z.pts([(0.74, 0.125), (0.85, 0.10), (0.905, 0.02), (0.79, 0.015)]), True)
    z.b.vieleck(z.pts([(0.80, 0.0), (0.905, 0.0), (0.885, -0.06), (0.82, -0.07)]), True)
    z.teil([(0.56, 0.11), (0.70, 0.115), (0.70, -0.08), (0.56, -0.08)], 0.5)                 # Schiebetür
    z.b.vieleck(z.pts([(0.585, 0.09), (0.68, 0.09), (0.68, 0.02), (0.585, 0.02)]), True)
    # Rotorkopf und Blätter
    z.teil([(0.535, 0.19), (0.545, 0.235), (0.575, 0.235), (0.585, 0.19)], 0.6)
    z.linie([(0.06, 0.226), (0.56, 0.245), (1.04, 0.222)], 1.1)
    z.linie([(0.56, 0.245), (0.56, 0.262)], 1.0)
    # Kufen
    z.linie([(0.48, -0.12), (0.46, -0.18)], 0.9)
    z.linie([(0.78, -0.12), (0.80, -0.18)], 0.9)
    z.linie([(0.36, -0.185), (0.86, -0.185)] + _kurve(0.86, 0.90, -0.185, -0.16, form="ell"), 1.2)


def _kampfjet(z: Zeichner, mil: bool, code: str):
    """Zweistrahliger Jet mit zwei schrägen Seitenleitwerken (Bauart F/A-18)."""
    R = 0.045
    # ferner Stabilisator und fernes Seitenleitwerk (hinten)
    z.teil([(0.02, -R * 0.10), (0.16, R * 0.05), (0.13, -R * 0.35), (0.03, -R * 0.55)], 0.6)
    z.teil([(0.13, R * 0.95), (0.075, R * 3.25), (0.135, R * 3.3), (0.27, R * 0.95)], 0.7)
    # Rumpf: Heck mit Düsen, Mittelteil, lange spitze Nase
    umriss = [(0.04, R * 0.80), (0.30, R * 1.0), (0.56, R * 1.0)] + \
        _kurve(0.56, 0.66, R * 1.0, R * 0.85, form="ein") + \
        _kurve(0.66, 1.0, R * 0.85, -R * 0.02, n=16, form="ell") + \
        _kurve(1.0, 0.76, -R * 0.02, -R * 0.80, n=12, form="ein") + \
        [(0.62, -R * 0.92), (0.40, -R * 1.05), (0.16, -R * 0.95), (0.04, -R * 0.70)]
    z.teil(umriss, 0.8, schraffur_unter=-R * 0.30)
    # nahes Seitenleitwerk mit Ruder
    fin = [(0.18, R * 0.95), (0.115, R * 3.55), (0.18, R * 3.62), (0.33, R * 0.95)]
    z.teil(fin, 0.8)
    z.linie([(0.14, R * 1.2), (0.12, R * 3.3)], 0.4)
    if mil:
        _abzeichen(z, 0.19, R * 2.15, 0.034)
    # Kanzel mit Rahmen
    kanzel = _kurve(0.60, 0.67, R * 0.95, R * 1.85, form="ell") + [(0.72, R * 1.9)] + \
        _kurve(0.72, 0.84, R * 1.9, R * 0.62, form="ein")
    z.teil(kanzel, 0.8)
    z.schraffur(kanzel, R * 2.4, 3)
    z.linie([(0.665, R * 0.98), (0.668, R * 1.83)], 0.8)
    z.linie([(0.80, R * 0.80), (0.79, R * 1.20)], 0.6)
    # LEX (Flügelwurzelvorderkante) entlang des Rumpfs bis unter die Kanzel
    z.linie(_kurve(0.42, 0.74, -R * 0.05, R * 0.25, form="ein"), 0.7)
    # Lufteinlauf unter dem LEX
    z.teil([(0.46, -R * 0.20), (0.585, -R * 0.24), (0.60, -R * 1.02), (0.47, -R * 1.00)], 0.6, schraffur_unter=-R * 0.55)
    z.b.vieleck(z.pts([(0.57, -R * 0.32), (0.595, -R * 0.32), (0.598, -R * 0.95), (0.573, -R * 0.95)]), True)
    # naher Flügel (dünn, von der Seite) und naher Stabilisator
    z.teil([(0.24, -R * 0.25), (0.50, -R * 0.05), (0.52, -R * 0.22), (0.30, -R * 0.55)], 0.6)
    z.teil([(0.0, -R * 0.20), (0.15, -R * 0.05), (0.12, -R * 0.38), (0.02, -R * 0.62)], 0.6)
    # Düsen
    z.teil([(0.045, R * 0.72), (0.0, R * 0.62), (0.0, -R * 0.55), (0.045, -R * 0.66)], 0.7, schraffur_unter=-R * 0.9)
    for xr in (0.012, 0.028):
        z.linie([(xr, R * 0.64), (xr, -R * 0.58)], 0.35)
    # Paneelfugen, Radomfuge, Staurohr
    for xp in (0.36, 0.48):
        z.linie([(xp, R * 0.98), (xp, -R * 0.15)], 0.3)
    z.linie([(0.905, R * 0.42), (0.905, -R * 0.45)], 0.4)
    z.linie([(1.0, -R * 0.02), (1.04, -R * 0.02)], 0.6)
    # Zusatztank unter dem Rumpf
    tank = _kurve(0.34, 0.40, -R * 1.70, -R * 1.30, form="ell") + [(0.56, -R * 1.30)] + \
        _kurve(0.56, 0.64, -R * 1.30, -R * 1.70, form="ein") + _kurve(0.64, 0.34, -R * 1.70, -R * 1.70, n=2)
    z.teil(tank, 0.6, schraffur_unter=-R * 1.52)
    z.linie([(0.45, -R * 1.05), (0.45, -R * 1.30)], 0.6)


def _ballon(z: Zeichner, mil: bool, code: str):
    """Heissluftballon: Hülle mit Bahnen, Mund, Seile, Korb mit Brenner. Hier ist x waagrecht, Ursprung Mitte."""
    cx, cy, r = 0.5, 0.17, 0.25
    huelle = [(cx + r * math.sin(t), cy + r * math.cos(t)) for t in np.linspace(-math.pi * 0.62, math.pi * 0.62, 40)]
    huelle = [(cx - 0.075, -0.13)] + huelle + [(cx + 0.075, -0.13)]
    z.teil(huelle, 0.9)
    # Bahnen: Ellipsenbögen, die zum Mund zusammenlaufen
    for k in (-0.72, -0.38, 0.0, 0.38, 0.72):
        bahn = [(cx + k * r * math.sin(t), cy + r * math.cos(t)) for t in np.linspace(0.05, math.pi * 0.62, 20)]
        z.linie(bahn + [(cx + k * 0.075, -0.13)], 0.45)
    # Gürtel und Schraffur unten
    z.schraffur(huelle, cy - r * 0.35, 3)
    z.linie([(cx - 0.075, -0.13), (cx - 0.045, -0.215)], 0.5)
    z.linie([(cx + 0.075, -0.13), (cx + 0.045, -0.215)], 0.5)
    z.linie([(cx - 0.03, -0.16), (cx + 0.03, -0.16)], 0.6)               # Brenner
    z.teil([(cx - 0.05, -0.215), (cx + 0.05, -0.215), (cx + 0.045, -0.275), (cx - 0.045, -0.275)], 0.7,
           schraffur_unter=-0.235)


def _segler(z: Zeichner, mil: bool, code: str):
    """Segelflugzeug: schlanker Rumpf, T-Leitwerk, grosse Haube, Flügel im Profil als Strich."""
    rumpf = [(0.02, 0.05), (0.30, 0.025), (0.60, 0.045), (0.70, 0.07)] + \
        _kurve(0.70, 1.0, 0.07, 0.0, form="ell") + [(0.97, -0.03), (0.78, -0.055), (0.60, -0.05), (0.30, -0.005), (0.02, 0.02)]
    z.teil(rumpf, 0.8, schraffur_unter=-0.02)
    z.teil([(0.01, 0.03), (0.0, 0.20), (0.05, 0.20), (0.11, 0.04)], 0.75)       # Seitenleitwerk
    z.teil([(-0.01, 0.20), (0.11, 0.205), (0.11, 0.19), (-0.01, 0.185)], 0.6)    # Höhenleitwerk oben
    z.b.vieleck(z.pts([(0.70, 0.07), (0.80, 0.085), (0.90, 0.06), (0.93, 0.03), (0.74, 0.04)]), True)  # Haube
    z.teil([(0.50, 0.05), (0.66, 0.055), (0.66, 0.035), (0.50, 0.03)], 0.6)      # Flügelwurzel
    z.ellipse(0.62, -0.075, 0.018, 0.018, fuellen=False, breite=0.6)            # Rad
    if mil:
        _abzeichen(z, 0.40, 0.02, 0.02)


def zeichnen(b: Blatt, box, code: str, military: bool = False):
    """Seitenansicht in box (x0, y0, x1, y1) zeichnen. Zuerst aus einem 3D-Modell (FlightGear), sonst gezeichnet."""
    try:
        from modelle import bauen
        m = bauen.modell_fuer(code)
        if m and bauen.einsetzen(b, box, m, military):
            bauen.rotor(b, box, m)
            return
    except Exception:
        pass
    x0, y0, x1, y1 = box
    art = bauart(code)
    w, h = x1 - x0, y1 - y0
    # Höhenbedarf in Rumpflängen: (über Mitte, unter Mitte)
    bedarf = {"narrow": (0.215, 0.115), "wide": (0.225, 0.13), "quad": (0.225, 0.14), "rear": (0.215, 0.10),
              "hiwing_tp": (0.23, 0.16), "lowwing_tp": (0.22, 0.12), "hiwing_ga": (0.23, 0.16),
              "heli": (0.27, 0.20), "fighter": (0.17, 0.085), "ballon": (0.43, 0.29), "segler": (0.21, 0.10)}[art]
    L = min((w - 12) / (1.08 if art in ("heli", "fighter") else 1.04), (h - 4) / (bedarf[0] + bedarf[1]))
    cy = y0 + 2 + bedarf[0] * L + ((h - 4) - (bedarf[0] + bedarf[1]) * L) / 2
    z = Zeichner(b, box, L, cy, x0 + (w - L) / 2 - (0.02 * L if art == "fighter" else 0))
    {"narrow": lambda: _verkehrsflugzeug(z, "narrow", military, code),
     "wide": lambda: _verkehrsflugzeug(z, "wide", military, code),
     "quad": lambda: _verkehrsflugzeug(z, "quad", military, code),
     "rear": lambda: _geschaeftsreise(z, military, code),
     "hiwing_tp": lambda: _turboprop_hoch(z, military, code),
     "lowwing_tp": lambda: _tiefdecker_prop(z, military, code),
     "hiwing_ga": lambda: _kleinflugzeug(z, military, code),
     "heli": lambda: _hubschrauber(z, military, code),
     "fighter": lambda: _kampfjet(z, military, code),
     "ballon": lambda: _ballon(z, military, code),
     "segler": lambda: _segler(z, military, code)}[art]()
