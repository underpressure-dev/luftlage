"""Zeichengrundlage für sauberes 1-Bit-E-Paper.

Alles Vektorielle (Schrift, Linien, Formen) wird in dreifacher Auflösung mit
Kantenglättung gezeichnet und erst am Schluss mit einer festen Schwelle auf
800x480 Punkte gebracht. Das ergibt glatte Kurven und gut geformte Buchstaben.
Flächen in Grautönen (Relief, Wasser) kommen als geordnetes Raster (Bayer 8x8)
direkt in Zielauflösung dazu, damit das Muster nicht verwischt.

Ebenen, von unten nach oben:
  raster  feine Muster in Zielauflösung (1 = schwarz)
  frei    weisse Flächen, die das Raster abdecken (z. B. hinter Beschriftungen)
  tinte   Schwarz
  papier  Weiss auf Schwarz (Schrift in der Kopfleiste)
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

S = 3                      # Überabtastung
W, H = 800, 480
SCHWELLE = 100             # ab diesem Deckungsgrad (0..255) wird ein Punkt schwarz
BAHNSCHRIFT = r"C:\Windows\Fonts\bahnschrift.ttf"

_BAYER = np.array([[0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
                   [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
                   [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
                   [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]]) / 64.0


FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
# Hausschrift: Barlow (frei, SIL OFL, Google Fonts) aus server/fonts, auf allen Rechnern gleich.
# Fehlt sie: Bahnschrift (nur Windows), sonst DejaVu aus dem System.
BARLOW = {
    "Regular": "Barlow-Regular.ttf",
    "SemiBold": "Barlow-SemiBold.ttf",
    "Regular Condensed": "BarlowCondensed-Regular.ttf",
    "SemiBold Condensed": "BarlowCondensed-SemiBold.ttf",
}
DEJAVU = {
    "Regular": "DejaVuSans.ttf",
    "SemiBold": "DejaVuSans-Bold.ttf",
    "Regular Condensed": "DejaVuSansCondensed.ttf",
    "SemiBold Condensed": "DejaVuSansCondensed-Bold.ttf",
}
SYSTEM = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/opentype/dejavu"]


def _datei(schnitt: str) -> str | None:
    """Pfad der Schriftdatei; None heisst Bahnschrift verwenden."""
    p = os.path.join(FONTS, BARLOW.get(schnitt, BARLOW["Regular"]))
    if os.path.exists(p):
        return p
    if os.path.exists(BAHNSCHRIFT):
        return None
    for d in SYSTEM:
        p = os.path.join(d, DEJAVU.get(schnitt, DEJAVU["Regular"]))
        if os.path.exists(p):
            return p
    raise FileNotFoundError("keine Schrift: Barlow nach server/fonts legen oder fonts-dejavu-core installieren")


@lru_cache(maxsize=128)
def schrift(px: float, schnitt: str = "Regular") -> ImageFont.FreeTypeFont:
    """Hausschrift in Pixelgrösse (Zielauflösung) und Schnitt, z. B. 'SemiBold Condensed'."""
    p = _datei(schnitt)
    if p and px < 11.5 and "Barlow" in p and schnitt.startswith("Regular"):
        # Kleine Schrift: Regular zerfällt auf dem 1-Bit-Display (Minuszeichen verschwinden), darum kräftiger
        p = _datei(schnitt.replace("Regular", "SemiBold"))
    if p:
        return ImageFont.truetype(p, max(4, round(px * S)))
    f = ImageFont.truetype(BAHNSCHRIFT, max(4, round(px * S)))
    try:
        f.set_variation_by_name(schnitt)
    except Exception:
        pass
    return f


KLEIN = 12.0               # darunter: Schrift direkt in Zielauflösung mit Hinting (scharfe 1-Bit-Striche)


@lru_cache(maxsize=64)
def schrift_klein(px: float, schnitt: str = "Regular") -> ImageFont.FreeTypeFont:
    """Kleine Schrift in Zielauflösung. Die Hinting-Anweisungen der Schrift legen die Striche auf ganze
    Punkte; heruntergerechnete Schrift zerfällt in dieser Grösse (1 sieht aus wie T, Buchstaben verkleben)."""
    p = _datei(schnitt)
    groesse = max(11, round(px))          # unter 11 Punkten verwechselt Barlow 9 und 8
    if p:
        return ImageFont.truetype(p, groesse)
    f = ImageFont.truetype(BAHNSCHRIFT, groesse)
    try:
        f.set_variation_by_name(schnitt)
    except Exception:
        pass
    return f


def _klein(px: float, schnitt: str, sperren: float = 0.0) -> bool:
    """Kleine Schrift geht den scharfen Weg (Hinting, Zielauflösung). Gesperrte SemiBold-Zeilen (Kopfzeilen,
    Feldnamen) bleiben kräftig gerechnet: dort tragen die Abstände die Lesbarkeit."""
    return px < KLEIN and (schnitt.startswith("Regular") or not sperren)


def bayer(grau: np.ndarray, x0: int = 0, y0: int = 0) -> np.ndarray:
    """Grauwerte 0 (weiss) .. 1 (schwarz) -> Punktmuster. x0/y0 halten das Muster seitenweit fest."""
    h, w = grau.shape
    yy = (np.arange(h)[:, None] + y0) % 8
    xx = (np.arange(w)[None, :] + x0) % 8
    return grau > _BAYER[yy, xx]


class Blatt:
    def __init__(self, w: int = W, h: int = H):
        self.w, self.h = w, h
        self.tinte = Image.new("L", (w * S, h * S), 0)
        self.frei = Image.new("L", (w * S, h * S), 0)
        self.papier = Image.new("L", (w * S, h * S), 0)
        self.raster = np.zeros((h, w), bool)
        self.tinte1 = Image.new("1", (w, h), 0)      # kleine Schrift, direkt in Zielauflösung
        self.papier1 = Image.new("1", (w, h), 0)
        self._d1 = {"tinte": ImageDraw.Draw(self.tinte1), "papier": ImageDraw.Draw(self.papier1)}
        for d in self._d1.values():
            d.fontmode = "1"                            # ohne Kantenglättung, mit Hinting
        self._d = {"tinte": ImageDraw.Draw(self.tinte), "frei": ImageDraw.Draw(self.frei),
                   "papier": ImageDraw.Draw(self.papier)}

    # ---------------------------------------------------------- Grundformen (Koordinaten in Zielpixeln)
    @staticmethod
    def _p(pts):
        return [(x * S, y * S) for x, y in pts]

    def linie(self, pts, breite: float = 1.0, ebene: str = "tinte"):
        """Linie; nie dünner als ein Bildpunkt. Waagrechte und senkrechte Haarlinien werden
        aufs Pixelraster gelegt, damit sie als saubere 1-px-Linie erscheinen."""
        breite = max(1.0, breite)
        pts = list(pts)
        if len(pts) == 2 and breite < 1.5:
            (x0, y0), (x1, y1) = pts
            if abs(y0 - y1) < 1e-6:
                y0 = y1 = math.floor(y0) + 0.5
            elif abs(x0 - x1) < 1e-6:
                x0 = x1 = math.floor(x0) + 0.5
            pts = [(x0, y0), (x1, y1)]
            if abs(y0 - y1) > 1e-6 and abs(x0 - x1) > 1e-6:
                breite = max(breite, 1.3)     # schräge Haarlinien zerfallen sonst in Striche
        elif breite < 1.3:
            breite = 1.3
        self._d[ebene].line(self._p(pts), fill=255, width=round(breite * S), joint="curve")

    def rechteck(self, box, fuellen=True, breite=1.0, ebene="tinte", radius=0):
        b = [box[0] * S, box[1] * S, box[2] * S - 1, box[3] * S - 1]
        d = self._d[ebene]
        if radius:
            d.rounded_rectangle(b, radius=radius * S, fill=255 if fuellen else None,
                                outline=None if fuellen else 255, width=round(breite * S))
        else:
            d.rectangle(b, fill=255 if fuellen else None, outline=None if fuellen else 255, width=round(breite * S))

    def ellipse(self, box, fuellen=True, breite=1.0, ebene="tinte"):
        b = [box[0] * S, box[1] * S, box[2] * S, box[3] * S]
        self._d[ebene].ellipse(b, fill=255 if fuellen else None, outline=None if fuellen else 255,
                               width=round(breite * S))

    def kreis(self, cx, cy, r, fuellen=True, breite=1.0, ebene="tinte"):
        self.ellipse((cx - r, cy - r, cx + r, cy + r), fuellen, breite, ebene)

    def vieleck(self, pts, fuellen=True, breite=1.0, ebene="tinte"):
        if fuellen:
            self._d[ebene].polygon(self._p(pts), fill=255)
        else:
            self.linie(list(pts) + [pts[0]], breite, ebene)

    def bogen(self, cx, cy, r, a0, a1, breite=1.0, ebene="tinte"):
        """Bogen, Winkel in Grad, 0 = Nord, im Uhrzeigersinn."""
        b = [(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S]
        self._d[ebene].arc(b, a0 - 90, a1 - 90, fill=255, width=max(1, round(breite * S)))

    # ---------------------------------------------------------- Schrift
    def breite(self, text: str, px: float, schnitt="Regular", sperren: float = 0.0) -> float:
        if _klein(px, schnitt, sperren):
            f = schrift_klein(px, schnitt)
            if not sperren:
                return f.getlength(text)
            return sum(round(f.getlength(c) + sperren) for c in text[:-1]) + (f.getlength(text[-1]) if text else 0)
        f = schrift(px, schnitt)
        if not sperren:
            return f.getlength(text) / S
        return (sum(f.getlength(c) for c in text) / S) + sperren * max(0, len(text) - 1)

    def text(self, x, y, text, px, schnitt="Regular", sperren=0.0, ebene="tinte", anker="ls"):
        """Text mit Grundlinie bei y (anker 'ls' links, 'rs' rechts, 'ms' Mitte). sperren in Zielpixeln."""
        w = self.breite(text, px, schnitt, sperren)
        if anker[0] == "r":
            x -= w
        elif anker[0] == "m":
            x -= w / 2
        if _klein(px, schnitt, sperren) and ebene in self._d1:
            f = schrift_klein(px, schnitt)
            d = self._d1[ebene]
            if not sperren:
                d.text((round(x), round(y)), text, font=f, fill=1, anchor="ls")
            else:
                cx = round(x)
                for c in text:
                    d.text((cx, round(y)), c, font=f, fill=1, anchor="ls")
                    cx += round(f.getlength(c) + sperren)
            return w
        f = schrift(px, schnitt)
        d = self._d[ebene]
        if not sperren:
            d.text((x * S, y * S), text, font=f, fill=255, anchor="ls")
        else:
            cx = x * S
            for c in text:
                d.text((cx, y * S), c, font=f, fill=255, anchor="ls")
                cx += f.getlength(c) + sperren * S
        return w

    def text_frei(self, x, y, text, px, schnitt="Regular", sperren=0.0, anker="ls", rand=2.0):
        """Text mit weissem Feld dahinter (über Raster und Linien gut lesbar)."""
        w = self.breite(text, px, schnitt, sperren)
        x0 = x - (w if anker[0] == "r" else w / 2 if anker[0] == "m" else 0)
        oben = y - px * 0.74
        self.rechteck((x0 - rand, oben - rand, x0 + w + rand, y + rand * 0.8), ebene="frei")
        self.text(x, y, text, px, schnitt, sperren, "tinte", anker)
        return (x0 - rand, oben - rand, x0 + w + rand, y + rand * 0.8)

    # ---------------------------------------------------------- Raster
    def grau(self, box, grau: np.ndarray):
        """Graufläche (Werte 0..1) an Position box[0], box[1] einrastern."""
        x0, y0 = int(box[0]), int(box[1])
        h, w = grau.shape
        self.raster[y0:y0 + h, x0:x0 + w] |= bayer(grau, x0, y0)

    def muster(self, box, maske: np.ndarray):
        x0, y0 = int(box[0]), int(box[1])
        h, w = maske.shape
        self.raster[y0:y0 + h, x0:x0 + w] |= maske

    def bild(self, x, y, img: Image.Image):
        """Fertiges 1-Bit-Bild (schwarz = 0) hineinsetzen, z. B. eine Seitenansicht in Zielauflösung."""
        a = np.array(img.convert("L")) < 128
        h, w = a.shape
        self.raster[y:y + h, x:x + w] |= a

    # ---------------------------------------------------------- Ergebnis
    def fertig(self) -> Image.Image:
        def klein(img):
            return np.array(img.resize((self.w, self.h), Image.BOX))
        schwarz = self.raster & ~(klein(self.frei) >= 128)
        schwarz |= klein(self.tinte) >= SCHWELLE
        schwarz |= np.array(self.tinte1, dtype=bool)
        schwarz &= ~(klein(self.papier) >= 110)
        schwarz &= ~np.array(self.papier1, dtype=bool)
        return Image.fromarray(np.where(schwarz, 0, 255).astype(np.uint8)).convert("1")
