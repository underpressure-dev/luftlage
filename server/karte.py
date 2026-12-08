"""Kartenhintergrund für den Tracker: Seen, Höhenlinien und Orte, schwarz-weiss.

Grundlage ist das Höhenraster aus karte/hoehen_laden.py (swisstopo, 300 m).
Seen erkennt das Modul daran, dass ihre Oberfläche im Höhenmodell völlig flach ist.
Fehlt das Raster, bleibt der Hintergrund leer und die Karte funktioniert wie bisher.
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image

import render as r
from render import BLACK, WHITE

HERE = os.path.dirname(os.path.abspath(__file__))
RASTER = os.path.join(HERE, "karte", "hoehen.npz")

# Orte (WGS84, auf etwa 1 km genau) für die Beschriftung
ORTE = [
    ("Luzern", 47.050, 8.309), ("Zug", 47.166, 8.515), ("Sursee", 47.171, 8.111),
    ("Sarnen", 46.896, 8.245), ("Stans", 46.958, 8.366), ("Schwyz", 47.021, 8.653),
    ("Engelberg", 46.820, 8.401), ("Willisau", 47.122, 7.994), ("Altdorf", 46.881, 8.644),
    ("Aarau", 47.392, 8.044), ("Zürich", 47.377, 8.540), ("Langnau", 46.940, 7.787),
    ("Meiringen", 46.727, 8.187), ("Olten", 47.350, 7.903), ("Wohlen", 47.351, 8.278),
]
HOEHENLINIE_M = 500

_daten = None


def _laden():
    global _daten
    if _daten is None:
        if not os.path.exists(RASTER):
            _daten = False
            return _daten
        f = np.load(RASTER)
        e, n, z = f["e"], f["n"], f["z"]
        # Seen: Oberfläche im 3x3-Umfeld flach (< 0.5 m) und genügend gross
        zp = np.pad(z, 1, mode="edge")
        st = np.stack([zp[1 + dy:1 + dy + z.shape[0], 1 + dx:1 + dx + z.shape[1]]
                       for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
        flach = (np.nanmax(st, 0) - np.nanmin(st, 0)) < 1.0
        from scipy import ndimage
        lab, k = ndimage.label(flach)
        groesse = ndimage.sum(flach, lab, range(1, k + 1))
        see = np.isin(lab, 1 + np.nonzero(groesse >= 6)[0])
        see = ndimage.binary_fill_holes(ndimage.binary_dilation(see))
        z = ndimage.gaussian_filter(np.nan_to_num(z, nan=0.0), 1.5)   # ruhige Berggrenzen
        _daten = (e, n, z, see)
    return _daten


def _lv95(lat, lon):
    """WGS84 -> LV95 (Näherungsformel von swisstopo, auf etwa 1 m genau)."""
    p = (lat * 3600 - 169028.66) / 10000
    l = (lon * 3600 - 26782.5) / 10000
    E = 2600072.37 + 211455.93 * l - 10938.51 * l * p - 0.36 * l * p ** 2 - 44.54 * l ** 3
    N = 1200147.07 + 308807.95 * p + 3745.25 * l ** 2 + 76.63 * p ** 2 - 194.56 * l ** 2 * p + 119.79 * p ** 3
    return E, N


def zeichnen(d, box, cx, cy, k, lat0, lon0):
    """Hintergrund in das Kartenfeld zeichnen. k = Pixel pro km wie in pages._Map."""
    daten = _laden()
    x0, y0, x1, y1 = [int(v) for v in box]
    kx = 111.32 * np.cos(np.radians(lat0))
    if daten:
        e, n, z, see = daten
        xs = np.arange(x0 + 1, x1 - 1)
        ys = np.arange(y0 + 1, y1 - 1)
        X, Y = np.meshgrid(xs, ys)
        lon = lon0 + (X - cx) / (kx * k)
        lat = lat0 - (Y - cy) / (110.57 * k)
        E, N = _lv95(lat, lon)
        fi = (E - e[0]) / (e[1] - e[0])
        fj = (N - n[0]) / (n[1] - n[0])
        drin = (fi >= 0) & (fi <= len(e) - 1) & (fj >= 0) & (fj <= len(n) - 1)
        i = np.clip(np.round(fi).astype(int), 0, len(e) - 1)
        j = np.clip(np.round(fj).astype(int), 0, len(n) - 1)
        zz = np.where(drin, z[j, i], 0.0)
        # Seen weich abtasten (bilinear), sonst werden die Ufer treppig
        i0 = np.clip(np.floor(fi).astype(int), 0, len(e) - 2); j0 = np.clip(np.floor(fj).astype(int), 0, len(n) - 2)
        ti, tj = np.clip(fi - i0, 0, 1), np.clip(fj - j0, 0, 1)
        sf = see.astype(float)
        sv = (sf[j0, i0] * (1 - ti) * (1 - tj) + sf[j0, i0 + 1] * ti * (1 - tj)
              + sf[j0 + 1, i0] * (1 - ti) * tj + sf[j0 + 1, i0 + 1] * ti * tj)
        ss = drin & (sv > 0.5)

        bild = np.zeros(zz.shape, bool)
        # Seen: Ufer durchgezogen, Fläche mit waagrechten Linien
        rand = ss & ~(np.roll(ss, 1, 0) & np.roll(ss, -1, 0) & np.roll(ss, 1, 1) & np.roll(ss, -1, 1))
        bild |= rand | (ss & (Y % 2 == 0))
        # Berge: ab 1200 m lockere Punkte, ab 2000 m dichter, Fels/Gletscher ab 2800 m noch dichter
        b1 = (zz > 1200) & (X % 4 == 0) & (Y % 4 == 0)
        b2 = (zz > 2000) & (X % 4 == 2) & (Y % 4 == 2)
        b3 = (zz > 2800) & ((X + Y) % 2 == 0) & (Y % 2 == 0)
        bild |= (b1 | b2 | b3) & ~ss
        bild[0, :] = bild[:, 0] = False
        maske = Image.fromarray((bild * 255).astype(np.uint8)).convert("1")
        d.bitmap((x0 + 1, y0 + 1), maske, fill=BLACK)

    # Orte
    f = r.font(11)
    for name, la, lo in ORTE:
        x = cx + (lo - lon0) * kx * k
        y = cy - (la - lat0) * 110.57 * k
        tw = r.text_w(d, name, f)
        if not (x0 + 4 < x - 2 and x + tw + 8 < x1 - 4 and y0 + 4 < y - 8 and y + 8 < y1 - 4):
            continue
        d.rectangle((x + 3, y - 7, x + 6 + tw, y + 6), fill=WHITE)
        d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=BLACK)
        d.text((x + 5, y - 7), name, font=f, fill=BLACK)
