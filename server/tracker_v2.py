"""ADS-B-Seite: ein Kontakt im Detail, alle Tracks auf einer Lagekarte.

Gestaltung
- Raster: 16 px Rand, linke Spalte 356 px (Karte), rechte Spalte ab x = 392.
- Schrift: Bahnschrift in abgestuften Schnitten. Bezeichnungen klein, gesperrt, in
  Versalien; Werte gross im Halbfett; Karte in schmalen Schnitten.
- Karte: Relief als feines Raster (Licht aus Nordwest), Seen schraffiert mit glattem
  Ufer, Gitterkreuze alle 10 Bogenminuten, Distanzringe, Peilungsskala, Massstab.
"""
from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime

import numpy as np

import aviation as av
import karte
import seitenansicht
import silhouette
import sources
from kunst import Blatt, W, H

import pages as P   # Spuren, Militär-Markierung, Status

HERE = os.path.dirname(os.path.abspath(__file__))
LINKS, RECHTS, SPALTE = 16, W - 16, 392
KARTE = (16, 104, 372, 448)

# Pisten (Richtung in Grad, Länge in km), grob, nur für das Kartensymbol
PISTEN = {"LSME": (40, 2.5), "LSMA": (20, 2.0), "LSZC": (60, 2.0), "LSZH": (140, 3.3)}
ORTE = [("LUZERN", 47.050, 8.309), ("ZUG", 47.166, 8.515), ("SURSEE", 47.171, 8.111),
        ("SARNEN", 46.896, 8.245), ("STANS", 46.958, 8.366), ("SCHWYZ", 47.021, 8.653),
        ("ALTDORF", 46.881, 8.644), ("ENGELBERG", 46.820, 8.401), ("WILLISAU", 47.122, 7.994),
        ("ZÜRICH", 47.377, 8.540), ("AARAU", 47.392, 8.044), ("MEIRINGEN", 46.727, 8.187)]


# ================================================================ Karte

class Projektion:
    def __init__(self, box, lat0, lon0, radius_km):
        self.x0, self.y0, self.x1, self.y1 = box
        self.cx, self.cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        self.k = (min(self.x1 - self.x0, self.y1 - self.y0) / 2 - 4) / radius_km   # Pixel pro km
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111.32 * math.cos(math.radians(lat0))

    def xy(self, lat, lon):
        return (self.cx + (lon - self.lon0) * self.kx * self.k, self.cy - (lat - self.lat0) * 110.57 * self.k)

    def ll(self, x, y):
        return (self.lat0 - (y - self.cy) / (110.57 * self.k), self.lon0 + (x - self.cx) / (self.kx * self.k))

    def innen(self, x, y, rand=3):
        return self.x0 + rand < x < self.x1 - rand and self.y0 + rand < y < self.y1 - rand


def _relief(b: Blatt, m: Projektion):
    """Gebirge ruhig darstellen: ab 1500 m ein feines, regelmässiges Punktraster,
    ab 2500 m etwas dichter, die 1500-m-Grenze als Haarlinie."""
    dat = karte._laden()
    if not dat:
        return
    e, n, z, _ = dat
    x0, y0, x1, y1 = [int(v) for v in (m.x0, m.y0, m.x1, m.y1)]
    # in dreifacher Auflösung abtasten, damit die Grenzlinie glatt wird
    X, Y = np.meshgrid(np.arange(x0 * 3, x1 * 3) / 3, np.arange(y0 * 3, y1 * 3) / 3)
    lat, lon = m.ll(X, Y)
    E, N = karte._lv95(lat, lon)
    fi, fj = (E - e[0]) / (e[1] - e[0]), (N - n[0]) / (n[1] - n[0])
    ok = (fi >= 0) & (fi < len(e) - 1) & (fj >= 0) & (fj < len(n) - 1)
    from scipy import ndimage
    zg = ndimage.gaussian_filter(np.nan_to_num(z, nan=0.0), 1.6)
    zz = ndimage.map_coordinates(zg, [np.clip(fj, 0, len(n) - 1), np.clip(fi, 0, len(e) - 1)], order=1)
    zz = np.where(ok, zz, 0)
    hoch = zz > 1500
    from PIL import Image
    grenze = hoch ^ ndimage.binary_erosion(hoch, iterations=2)
    t = np.array(b.tinte.crop((x0 * 3, y0 * 3, x1 * 3, y1 * 3)))
    t[grenze] = 255
    b.tinte.paste(Image.fromarray(t), (x0 * 3, y0 * 3))
    klein = lambda a: np.array(Image.fromarray((a * 255).astype(np.uint8)).resize((x1 - x0, y1 - y0), Image.BOX)) > 127
    h1, h2 = klein(hoch), klein(zz > 2500)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    punkte = (h1 & (xx % 4 == 0) & (yy % 4 == 0)) | (h2 & (xx % 4 == 2) & (yy % 4 == 2))
    b.raster[y0:y1, x0:x1] |= punkte


_SEEN = None


def _seen_laden():
    global _SEEN
    if _SEEN is None:
        pfad = os.path.join(HERE, "karte", "seen.json")
        _SEEN = []
        if os.path.exists(pfad):
            for ring in json.load(open(pfad)):
                a = np.array(ring, float)
                y, x = (a[:, 0] - 2600000) / 1e6, (a[:, 1] - 1200000) / 1e6   # LV95 -> WGS84 (swisstopo)
                lon = (2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3) * 100 / 36
                lat = (16.9023892 + 3.238272 * x - 0.270978 * y * y - 0.002528 * x * x
                       - 0.0447 * y * y * x - 0.0140 * x ** 3) * 100 / 36
                _SEEN.append((lat, lon))
    return _SEEN


def _seen(b: Blatt, m: Projektion):
    """Wasser: weiss freigestellt, waagrecht schraffiert (jede dritte Zeile), Ufer als Haarlinie."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = [int(v) for v in (m.x0, m.y0, m.x1, m.y1)]
    w, h = x1 - x0, y1 - y0
    maske = Image.new("L", (w * 3, h * 3), 0)
    md = ImageDraw.Draw(maske)
    ufer = Image.new("L", (w * 3, h * 3), 0)
    ud = ImageDraw.Draw(ufer)
    for lat, lon in _seen_laden():
        px, py = m.xy(lat, lon)
        if px.max() < x0 or px.min() > x1 or py.max() < y0 or py.min() > y1:
            continue
        if px.max() - px.min() < 1.5 and py.max() - py.min() < 1.5:
            continue
        P = list(zip(((px - x0) * 3).tolist(), ((py - y0) * 3).tolist()))
        md.polygon(P, fill=255)
        ud.line(P + [P[0]], fill=255, width=2)   # Ufer
    a = np.array(maske.resize((w, h), Image.BOX)) >= 128
    from PIL import ImageChops
    t = b.tinte.crop((x0 * 3, y0 * 3, x1 * 3, y1 * 3))
    b.tinte.paste(ImageChops.lighter(t, ufer), (x0 * 3, y0 * 3))
    b.raster[y0:y1, x0:x1] &= ~a          # Wasser deckt das Relief ab
    yy = np.arange(h)[:, None] + y0
    xx = np.arange(w)[None, :] + x0
    b.raster[y0:y1, x0:x1] |= a & (yy % 3 == 0) & (xx % 2 == 0)


def _gm(v):
    g = int(v + 1e-9)
    return f"{g}°{round((v - g) * 60):02d}'"


def _gitter(b: Blatt, m: Projektion):
    """Gitterkreuze alle 10', Randbeschriftung in Grad und Minuten."""
    la_min, lo_min = m.ll(m.x0, m.y1)
    la_max, lo_max = m.ll(m.x1, m.y0)
    schritt = 10 / 60 if (lo_max - lo_min) <= 1.2 else 20 / 60
    la = math.ceil(la_min / schritt) * schritt
    while la < la_max:
        lo = math.ceil(lo_min / schritt) * schritt
        while lo < lo_max:
            x, y = m.xy(la, lo)
            if m.innen(x, y, 10):
                b.linie([(x - 3, y), (x + 3, y)], 0.34)
                b.linie([(x, y - 3), (x, y + 3)], 0.34)
            lo += schritt
        la += schritt
    la = math.ceil(la_min / schritt) * schritt
    while la < la_max:
        _, y = m.xy(la, m.lon0)
        if m.y0 + 16 < y < m.y1 - 30:
            b.linie([(m.x0, y), (m.x0 + 5, y)], 0.5)
            b.text_frei(m.x0 + 7, y + 3, _gm(la), 7.6, "Regular Condensed", 0.3, rand=1)
        la += schritt
    lo = math.ceil(lo_min / schritt) * schritt
    while lo < lo_max:
        x, _ = m.xy(m.lat0, lo)
        if m.x0 + 110 < x < m.x1 - 80:
            b.linie([(x, m.y1), (x, m.y1 - 5)], 0.5)
            b.text_frei(x, m.y1 - 7, _gm(lo), 7.6, "Regular Condensed", 0.3, anker="ms", rand=1)
        lo += schritt


def _skala(b: Blatt, m: Projektion):
    """Peilungsskala am Kartenrand, Striche alle 5°, 10°, 30°; Nordmarke."""
    for deg in range(0, 360, 5):
        a = math.radians(deg)
        dx, dy = math.sin(a), -math.cos(a)
        ts = []
        if dx > 1e-9: ts.append((m.x1 - 1 - m.cx) / dx)
        if dx < -1e-9: ts.append((m.x0 + 1 - m.cx) / dx)
        if dy > 1e-9: ts.append((m.y1 - 1 - m.cy) / dy)
        if dy < -1e-9: ts.append((m.y0 + 1 - m.cy) / dy)
        t = min(ts)
        ex, ey = m.cx + dx * t, m.cy + dy * t
        ln = 7 if deg % 30 == 0 else 4 if deg % 10 == 0 else 2
        b.linie([(ex, ey), (ex - dx * ln, ey - dy * ln)], 0.7 if deg % 30 == 0 else 0.4)
    x, y = m.cx, m.y0 + 10
    b.vieleck([(x, y - 1), (x + 3.2, y + 7), (x, y + 5.2), (x - 3.2, y + 7)])
    b.text_frei(x, y + 17, "N", 7.5, "SemiBold", anker="ms", rand=1)


def _ringe(b: Blatt, m: Projektion):
    for km in (10, 25, 50, 75, 100):
        rad = km * m.k
        if rad > (m.x1 - m.x0) * 0.62:
            break
        n = max(40, int(2 * math.pi * rad / 3.2))
        for i in range(n):
            a = 2 * math.pi * i / n
            x, y = m.cx + rad * math.sin(a), m.cy - rad * math.cos(a)
            if m.innen(x, y, 6):
                b.kreis(x, y, 0.42)
        x, y = m.cx + rad * math.sin(math.radians(135)), m.cy - rad * math.cos(math.radians(135))
        if m.innen(x, y, 14):
            b.text_frei(x, y + 3, f"{km} KM", 7.6, "SemiBold Condensed", 0.4, anker="ms", rand=1.2)


def _kollision(r, belegt):
    return any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in belegt)


def _flugplaetze(b: Blatt, m: Projektion, belegt):
    for icao, _, la, lo in av.AIRFIELDS:
        x, y = m.xy(la, lo)
        if not m.innen(x, y, 12):
            continue
        hdg, len_km = PISTEN.get(icao, (0, 1.5))
        L = max(4.0, len_km * m.k / 2)
        a = math.radians(hdg)
        dx, dy = math.sin(a) * L, -math.cos(a) * L
        b.linie([(x - dx, y - dy), (x + dx, y + dy)], 3.0, "frei")
        b.linie([(x - dx, y - dy), (x + dx, y + dy)], 1.6)
        b.kreis(x, y, 5.4, False, 0.45)
        belegt.append(b.text_frei(x + 7, y + 11, icao, 7.6, "SemiBold Condensed", 0.5, rand=1))


def _orte(b: Blatt, m: Projektion, belegt):
    for name, la, lo in ORTE:
        x, y = m.xy(la, lo)
        if not m.innen(x, y, 24):
            continue
        w = b.breite(name, 7.6, "Regular Condensed", 0.9)
        rect = (x + 3, y - 6, x + 6 + w, y + 2)
        if rect[2] > m.x1 - 6 or _kollision(rect, belegt):
            continue
        b.kreis(x, y, 1.1)
        belegt.append(b.text_frei(x + 4, y + 2.5, name, 7.6, "Regular Condensed", 0.9, rand=0.8))


def _massstab(b: Blatt, m: Projektion):
    """Massstabsleiste unten links, abwechselnd schwarz und weiss."""
    km = 10 if m.k * 10 < 70 else 5
    seg = km * m.k / 2
    x, y = m.x0 + 12, m.y1 - 20
    b.rechteck((x - 4, y - 11, x + 4 * seg + 26, y + 6), ebene="frei")
    for i in range(4):
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 2.6), fuellen=(i % 2 == 0))
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 2.6), fuellen=False, breite=0.4)
    b.text(x, y - 3, "0", 7.6, "Regular Condensed", anker="ms")
    b.text(x + 2 * seg, y - 3, f"{km}", 7.6, "Regular Condensed", anker="ms")
    b.text(x + 4 * seg - 2, y - 3, f"{2 * km} KM", 7.6, "Regular Condensed", anker="ls")


def flugzeug_oben(b: Blatt, x, y, hdg, s, voll=True, ebene="tinte"):
    """Flugzeug von oben, Nase in Flugrichtung: Rumpf, gepfeilte Flügel, Leitwerk."""
    form = [(0, -1.0), (0.07, -0.90), (0.10, -0.70), (0.10, -0.28), (0.98, 0.14), (0.98, 0.24),
            (0.10, 0.10), (0.08, 0.60), (0.40, 0.84), (0.40, 0.94), (0.05, 0.88), (0, 0.96)]
    pts = form + [(-px, py) for px, py in reversed(form[:-1])]
    a = math.radians(hdg or 0)
    ca, sa = math.cos(a), math.sin(a)
    poly = [(x + s * (px * ca - py * sa), y + s * (px * sa + py * ca)) for px, py in pts]
    rand = [(x + (s + 1.2) * (px * ca - py * sa), y + (s + 1.2) * (px * sa + py * ca)) for px, py in pts]
    b.vieleck(rand, True, ebene="frei")
    if voll:
        b.vieleck(poly, True, ebene=ebene)
    else:
        b.vieleck(poly, False, 0.55, ebene=ebene)


def _fl(a) -> str:
    if a["ground"]:
        return "GND"
    if a["alt_ft"] is None:
        return ""
    return f"FL{round(a['alt_ft'] / 100):03d}" if a["alt_ft"] >= 5000 else f"A{round(a['alt_ft'] / 100):03d}"


def _schild(b: Blatt, x, y, zeilen, belegt, m: Projektion, fett=False):
    """Datenschild: sucht eine freie Ecke, verbindet mit feiner Führungslinie."""
    px = 8.4 if fett else 7.8
    schnitte = ["SemiBold Condensed", "Regular Condensed"] if fett else ["Regular Condensed", "Regular Condensed"]
    w = max(b.breite(z, px, schnitte[min(i, 1)], 0.3) for i, z in enumerate(zeilen)) + 3
    h = px * 1.15 * len(zeilen) + 2
    for ox, oy in ((10, -h - 6), (10, 6), (-w - 10, -h - 6), (-w - 10, 6), (12, -h / 2), (-w - 12, -h / 2)):
        r = (x + ox, y + oy, x + ox + w, y + oy + h)
        if not (m.x0 + 4 < r[0] and r[2] < m.x1 - 4 and m.y0 + 4 < r[1] and r[3] < m.y1 - 4):
            continue
        if _kollision(r, belegt):
            continue
        belegt.append(r)
        b.rechteck(r, ebene="frei")
        ax = r[0] if ox > 0 else r[2]
        ay = r[3] if oy < 0 else r[1] if oy > 0 else (r[1] + r[3]) / 2
        b.linie([(x + (4 if ox > 0 else -4), y + (-4 if oy < 0 else 4 if oy > 0 else 0)), (ax, ay)], 0.34)
        for i, z in enumerate(zeilen):
            b.text(r[0] + 1.5, r[1] + px * 1.15 * (i + 1) - 1, z, px, schnitte[min(i, 1)], 0.3)
        return True
    return False


def karte_zeichnen(b: Blatt, cfg, ac, fokus):
    radius = cfg.get("map_radius_km", 40)
    if fokus is not None and fokus.get("dist_km"):
        radius = max(radius, fokus["dist_km"] * 1.18)
    elif fokus is not None and fokus.get("est_km"):
        radius = min(90, max(radius, fokus["est_max_km"] * 1.05))
    m = Projektion(KARTE, cfg["lat"], cfg["lon"], radius)

    _relief(b, m)
    _seen(b, m)
    _gitter(b, m)
    _ringe(b, m)
    belegt = []
    _flugplaetze(b, m, belegt)

    # Eigener Standort
    b.kreis(m.cx, m.cy, 7, ebene="frei")
    b.kreis(m.cx, m.cy, 3.2, False, 0.6)
    b.kreis(m.cx, m.cy, 0.8)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.linie([(m.cx + dx * 3.2, m.cy + dy * 3.2), (m.cx + dx * 6.5, m.cy + dy * 6.5)], 0.6)
    belegt.append((m.cx - 7, m.cy - 7, m.cx + 7, m.cy + 7))

    # Kontakt ohne Position: Ring der geschätzten Entfernung
    if fokus is not None and fokus.get("dist_km") is None and fokus.get("est_km"):
        for km in (fokus["est_min_km"], fokus["est_max_km"]):
            rad = km * m.k
            n = max(30, int(2 * math.pi * rad / 6))
            for i in range(n):
                a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 0.5) / n
                b.linie([(m.cx + rad * math.sin(a0), m.cy - rad * math.cos(a0)),
                         (m.cx + rad * math.sin(a1), m.cy - rad * math.cos(a1))], 0.5)
        b.kreis(m.cx, m.cy, fokus["est_km"] * m.k, False, 1.6)

    reihen = [a for a in ac if a["lat"] is not None and (fokus is None or a["hex"] != fokus["hex"])]
    if fokus is not None and fokus["lat"] is not None:
        reihen.append(fokus)
    pos = {}
    for a in reihen:
        x, y = m.xy(a["lat"], a["lon"])
        if not m.innen(x, y, 5):
            continue
        pos[a["hex"]] = (x, y)
        ist_f = fokus is not None and a["hex"] == fokus["hex"]
        if ist_f:
            spur = [m.xy(la, lo) for _, la, lo in list(P._trails.get(a["hex"], []))[:-1]]
            for k, (sx, sy) in enumerate(spur):
                if m.innen(sx, sy, 4):
                    b.kreis(sx, sy, 0.55 + 0.5 * k / max(1, len(spur)))
        if a.get("gs") and a.get("track") is not None and not a["ground"]:   # Vektor: Weg in 1 Minute
            L = a["gs"] * 1.852 / 60 * m.k
            t = math.radians(a["track"])
            ex, ey = x + L * math.sin(t), y - L * math.cos(t)
            k = 1.0
            for lim, v0, dv in ((m.x0 + 4, x, ex - x), (m.x1 - 4, x, ex - x), (m.y0 + 4, y, ey - y), (m.y1 - 4, y, ey - y)):
                if dv and 0 < (lim - v0) / dv < k:
                    k = (lim - v0) / dv
            b.linie([(x, y), (x + (ex - x) * k, y + (ey - y) * k)], 0.9 if ist_f else 0.5)
        if ist_f:
            b.kreis(x, y, 12.5, False, 1.2)
            for wdeg in (0, 90, 180, 270):
                wa = math.radians(wdeg)
                b.linie([(x + 12.5 * math.sin(wa), y - 12.5 * math.cos(wa)),
                         (x + 16.5 * math.sin(wa), y - 16.5 * math.cos(wa))], 1.0)
        groesse = 7.2 if ist_f else 4.6
        if a["ground"] and not ist_f:
            b.kreis(x, y, 1.3)
        else:
            flugzeug_oben(b, x, y, a["track"], groesse, voll=a["military"] or ist_f)
        belegt.append((x - groesse, y - groesse, x + groesse, y + groesse))

    _orte(b, m, belegt)

    for a in sorted(reihen, key=lambda a: (fokus is None or a["hex"] != fokus["hex"], not a["military"], a["dist_km"] or 999)):
        if a["hex"] not in pos or (a["ground"] and a is not fokus):
            continue
        x, y = pos[a["hex"]]
        name = a["flight"] or a["reg"] or a["hex"].upper()
        if fokus is not None and a["hex"] == fokus["hex"]:
            hoehe = "" if a["alt_ft"] is None else ("GND" if a["ground"] else f"{av.thousands(a['alt_ft'])} FT")
            zweite = "  ·  ".join(t for t in (hoehe, f"{round(a['gs'])} KT" if a.get("gs") else "") if t)
            _schild(b, x, y, [name, zweite] if zweite else [name], belegt, m, fett=True)
        else:
            _schild(b, x, y, [f"{name}  {_fl(a)}".strip()], belegt, m)

    _skala(b, m)
    _massstab(b, m)
    ohne = sum(1 for a in ac if a["lat"] is None)
    if ohne:
        b.text_frei(m.x1 - 8, m.y1 - 10, f"+{ohne} OHNE POSITION", 7.6, "SemiBold Condensed", 0.6, anker="rs", rand=1.5)
    b.rechteck(KARTE, fuellen=False, breite=1.0, radius=5)


# ================================================================ Bausteine rechts

def _etikett(b: Blatt, x, y, text, linie_bis=None):
    w = b.text(x, y, text.upper(), 8, "SemiBold", 1.5)
    if linie_bis:
        b.linie([(x + w + 6, y - 2.6), (linie_bis, y - 2.6)], 0.34)


def _wert(b: Blatt, x, y, text, px=20, schnitt="SemiBold", max_w=None, anker="ls"):
    while max_w and px > 11 and b.breite(text, px, schnitt) > max_w:
        px -= 0.5
    return b.text(x, y, text, px, schnitt, anker=anker)


def _gc_km(la1, lo1, la2, lo2):
    p1, p2 = math.radians(la1), math.radians(la2)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(math.radians(lo2 - lo1))
    return 6371 * math.acos(max(-1, min(1, c)))


def _route(b: Blatt, a, y0):
    x, xr = SPALTE, RECHTS
    rt = a.get("route")
    if not rt:
        her = a.get("owner") or ("Schweizer Luftwaffe" if a["military"] else "")
        if her:
            _etikett(b, x, y0, "Halter", xr)
            _wert(b, x, y0 + 34, her, 22, "SemiBold", xr - x)
        else:
            _etikett(b, x, y0, "Route", xr)
            _wert(b, x, y0 + 34, "Nicht gemeldet", 22, "Regular", xr - x)
            b.text(x, y0 + 52, "Privat-, Schul- oder Staatsflug ohne Flugplandaten", 9, "Regular", 0.2)
        return
    o, z = rt
    _etikett(b, x, y0, "Route", xr)
    oc, zc = o["iata"] or o["icao"], z["iata"] or z["icao"]
    wo = _wert(b, x, y0 + 40, oc, 36, "SemiBold")
    wz = b.breite(zc, 36, "SemiBold")
    _wert(b, xr, y0 + 40, zc, 36, "SemiBold", anker="rs")
    b.text(x, y0 + 56, (o["city"] or o["name"])[:26], 9.5, "Regular")
    b.text(xr, y0 + 56, (z["city"] or z["name"])[:26], 9.5, "Regular", anker="rs")
    lx0, lx1, ly = x + wo + 12, xr - wz - 12, y0 + 26
    anteil = None
    if a["lat"] is not None and o.get("lat") is not None and z.get("lat") is not None:
        ges = _gc_km(o["lat"], o["lon"], z["lat"], z["lon"])
        weg = _gc_km(o["lat"], o["lon"], a["lat"], a["lon"])
        rest = _gc_km(a["lat"], a["lon"], z["lat"], z["lon"])
        if ges > 20:
            anteil = max(0.0, min(1.0, weg / (weg + rest)))
            b.text((lx0 + lx1) / 2, ly + 17, f"NOCH {av.thousands(rest)} KM", 8, "Regular", 1.0, anker="ms")
    px = lx0 + (lx1 - lx0) * (anteil if anteil is not None else 0.5)
    b.linie([(lx0, ly), (px, ly)], 1.0)
    for i in range(int((lx1 - px - 6) / 4)):
        b.kreis(px + 6 + 4 * (i + 0.5), ly, 0.5)
    b.kreis(lx0, ly, 2.2)
    b.kreis(lx1, ly, 2.2, False, 0.8)
    flugzeug_oben(b, px, ly, 90, 6.5, True)


def _bauart_text(code: str) -> str:
    return {"narrow": "Schmalrumpf, zweistrahlig", "wide": "Grossraum, zweistrahlig", "quad": "Vierstrahlig",
            "rear": "Heckmotoren", "hiwing_tp": "Hochdecker, Turboprop", "lowwing_tp": "Tiefdecker, Propeller",
            "hiwing_ga": "Hochdecker, Kolbenmotor", "heli": "Hubschrauber", "fighter": "Kampfflugzeug"}.get(
        silhouette.bauart(code), "")


def _kompass(b: Blatt, cx, cy, r, kurs):
    b.kreis(cx, cy, r, False, 0.6)
    for deg in range(0, 360, 30):
        a = math.radians(deg)
        l = 3.2 if deg % 90 == 0 else 1.8
        b.linie([(cx + r * math.sin(a), cy - r * math.cos(a)), (cx + (r - l) * math.sin(a), cy - (r - l) * math.cos(a))],
                0.8 if deg % 90 == 0 else 0.45)
    if kurs is not None:
        flugzeug_oben(b, cx, cy, kurs, r * 0.62, True)


def _pegel(b: Blatt, x, y, rssi):
    """Fünf Balken: -35 dBFS schwach, -5 dBFS stark."""
    stufe = 0 if rssi is None else max(1, min(5, int((rssi + 35) / 6) + 1))
    for i in range(5):
        h = 4 + i * 2.8
        b.rechteck((x + i * 5, y - h, x + i * 5 + 3.2, y), fuellen=i < stufe, breite=0.5)


# ================================================================ Seite

def page(cfg: dict, slot: int):
    data = sources.adsb(cfg)
    ac = data["aircraft"]
    P._mark_military(cfg, ac)
    ac.sort(key=lambda a: (not a["military"], a["lat"] is None, a["dist_km"] if a["dist_km"] is not None else 9e9))
    P._remember(ac)
    P.STATS.update(aircraft=len(ac), military=sum(1 for a in ac if a["military"]))
    b = Blatt()

    # Kopfleiste
    b.rechteck((0, 0, W, 26))
    links = f"LUFTRAUM {cfg.get('place_name', '').upper()}".strip()
    b.text(LINKS, 17, links, 9, "SemiBold", 1.6, "papier")
    if cfg.get("_mil_mode"):
        b.text(LINKS + b.breite(links, 9, "SemiBold", 1.6) + 14, 17, "MILITÄRMODUS", 9, "Regular", 1.6, "papier")
    quelle = {"local": "EIGENE ANTENNE", "adsblol": "ADSB.LOL", "mix": "ANTENNE + ADSB.LOL"}.get(data["source"], data["source"].upper())
    rechts = f"{len(ac)} TRACKS   ·   {quelle}   ·   {datetime.now().strftime('%H:%M')}"
    w = b.text(RECHTS, 17, rechts, 9, "SemiBold", 1.1, "papier", anker="rs")
    lx = RECHTS - w - 44
    b.kreis(lx, 13.8, 2.6, ebene="papier")
    b.text(lx + 7, 17, "LIVE", 9, "SemiBold", 1.6, "papier")

    if data["error"] or not ac:
        karte_zeichnen(b, cfg, [], None)
        _wert(b, SPALTE, 70, "Empfänger nicht erreichbar" if data["error"] else "Kein Flugzeug in Reichweite", 22)
        if data["error"]:
            b.text(SPALTE, 92, data["error"][:60], 9, "Regular")
        return b.fertig()

    mil = [a for a in ac if a["military"]]
    if mil:
        P.LAST_MIL.update(time=time.time(), label=mil[0]["flight"] or mil[0]["reg"] or mil[0]["hex"].upper())
    luft = [x for x in ac if (not x["ground"] or x["military"])
            and (x["lat"] is not None or x["type"] or x.get("est_km") or x["military"])] or ac
    pool = mil if (cfg.get("_mil_mode") and mil) else luft
    takt = cfg.get("adsb_cycle_s")
    idx = int(time.time() // takt) if takt else slot
    a = pool[idx % len(pool)]

    # ---- links: Rufzeichen und Betreiber
    cs = a["flight"] or a["reg"] or a["hex"].upper()
    _wert(b, LINKS - 1, 70, cs, 44, "SemiBold", 356)
    if a["military"]:
        tag = "MILITÄR"
        tw = b.breite(tag, 8, "SemiBold", 1.5)
        b.rechteck((LINKS, 83, LINKS + tw + 10, 95), radius=1.5)
        b.text(LINKS + 5, 92.2, tag, 8, "SemiBold", 1.5, "papier")
        sub = "SCHWEIZER LUFTWAFFE" if av.is_swiss_military_reg(a["reg"]) else (a.get("owner") or "").upper()
        b.text(LINKS + tw + 18, 92.2, sub[:40], 8, "SemiBold", 1.5)
    else:
        sub = (a.get("airline_name") or av.airline(a["flight"]) or a.get("owner") or "").upper()
        b.text(LINKS, 92.2, sub[:46], 8, "SemiBold", 1.5)
    karte_zeichnen(b, cfg, ac, a)

    # ---- rechts: Route
    _route(b, a, 42)
    b.linie([(SPALTE, 112), (RECHTS, 112)], 0.34)

    # ---- Typ, Kennzeichen
    typ = a.get("type_long") or av.type_name(a["type"])
    if a.get("maker") and a.get("type_long") and not typ.lower().startswith(a["maker"].split()[0].lower()):
        typ = f"{a['maker'].split()[0].title()} {typ}"
    _etikett(b, SPALTE, 128, "Flugzeug")
    _wert(b, SPALTE, 149, typ or "Typ unbekannt", 18, "SemiBold", 236)
    _etikett(b, 644, 128, "Kennzeichen")
    _wert(b, 644, 149, a["reg"] or "–", 18, "SemiBold", RECHTS - 644)
    bauart = _bauart_text(a["type"]) if a["type"] else ""
    if bauart:
        b.text(SPALTE, 163, bauart, 9, "Regular", 0.3)
    if a.get("owner") and a.get("route"):
        b.text(644, 163, a["owner"][:28], 9, "Regular", 0.3)

    # ---- Seitenansicht
    if a["type"]:
        seitenansicht.zeichnen(b, (SPALTE, 170, RECHTS, 294), a["type"], a["military"])
    else:
        msg = "Nur Mode S: Typ nicht gemeldet" if a.get("mode_s_only") else "Typ wird ermittelt"
        b.text(SPALTE + 196, 236, msg, 10, "Regular", 0.5, anker="ms")
    b.linie([(SPALTE, 298), (RECHTS, 298)], 0.34)

    # ---- Höhe, Geschwindigkeit, Kurs
    y = 313
    _etikett(b, SPALTE, y, "Höhe")
    if a["alt_ft"] is not None and not a["ground"]:
        _wert(b, SPALTE, y + 24, f"{av.thousands(a['alt_ft'])} ft", 22)
        rate = a.get("baro_rate")
        zusatz = f"{av.thousands(a['alt_ft'] * 0.3048)} m"
        if rate is not None and abs(rate) > 300:
            zusatz += f"   {'steigt' if rate > 0 else 'sinkt'} {av.thousands(abs(rate))} ft/min"
        b.text(SPALTE, y + 38, zusatz, 9, "Regular", 0.3)
    elif a["ground"]:
        _wert(b, SPALTE, y + 24, "Am Boden", 22)
    _etikett(b, 528, y, "Geschwindigkeit")
    if a["gs"] is not None:
        _wert(b, 528, y + 24, f"{round(a['gs'])} kt", 22)
        b.text(528, y + 38, f"{round(a['gs'] * 1.852)} km/h", 9, "Regular", 0.3)
    _etikett(b, 644, y, "Kurs")
    if a.get("track") is not None:
        _kompass(b, 660, y + 19, 14, a["track"])
        _wert(b, 682, y + 24, f"{round(a['track']):03d}°", 22)
        b.text(682, y + 38, av.compass(a["track"]).upper(), 9, "Regular", 0.8)
    b.linie([(SPALTE, 360), (RECHTS, 360)], 0.34)

    # ---- Entfernung, Signal, Squawk
    y = 375
    _etikett(b, SPALTE, y, "Entfernung")
    if a["dist_km"] is not None:
        _wert(b, SPALTE, y + 24, f"{a['dist_km']:.0f} km", 22)
        b.text(SPALTE, y + 38, f"Peilung {round(a['bearing']):03d}°  {av.compass(a['bearing'])}", 9, "Regular", 0.3)
    elif a.get("est_km"):
        _wert(b, SPALTE, y + 24, f"{a['est_min_km']:.0f}–{a['est_max_km']:.0f} km", 22)
        b.text(SPALTE, y + 38, "aus Signalstärke geschätzt", 9, "Regular", 0.3)
    else:
        _wert(b, SPALTE, y + 24, "in Hörweite" if a.get("sdr") else "–", 22)
    _etikett(b, 528, y, "Signal")
    if a.get("rssi") is not None:
        _pegel(b, 528, y + 23, a["rssi"])
        _wert(b, 556, y + 24, f"{a['rssi']:.0f} dBFS", 16)
        b.text(528, y + 38, "eigene Antenne", 9, "Regular", 0.3)
    else:
        _wert(b, 528, y + 24, "Netz", 22)
        b.text(528, y + 38, "über adsb.lol", 9, "Regular", 0.3)
    _etikett(b, 644, y, "Squawk")
    sq = a["squawk"] or "–"
    if sq in ("7500", "7600", "7700"):
        w = b.breite(sq, 22, "SemiBold")
        b.rechteck((642, y + 6, 648 + w, y + 29), radius=2)
        b.text(645, y + 24, sq, 22, "SemiBold", ebene="papier")
        b.text(644, y + 38, {"7500": "Entführung", "7600": "Funkausfall", "7700": "Notfall"}[sq], 8.4, "SemiBold", 0.3)
    else:
        _wert(b, 644, y + 24, sq, 22)

    # ---- Fusszeile
    b.linie([(LINKS, 456), (RECHTS, 456)], 0.34)
    quelle = "EIGENE ANTENNE" if a.get("sdr") else "ADSB.LOL"
    if a.get("mode_s_only"):
        quelle += "   ·   NUR MODE S"
    b.text(LINKS, 470, f"{quelle}   ·   SIGNAL VOR {a.get('seen') or 0:.0f} S   ·   ICAO {a['hex'].upper()}", 8, "Regular", 1.0)
    nr = f"{(idx % len(pool)) + 1:02d} / {len(pool):02d}"
    b.text(RECHTS, 470, nr, 8, "SemiBold", 1.4, anker="rs")
    n = min(len(pool), 24)
    bx = RECHTS - b.breite(nr, 8, "SemiBold", 1.4) - 12 - (n - 1) * 5
    for i in range(n):
        b.kreis(bx + i * 5, 467.2, 1.3, fuellen=(i == (idx % len(pool)) % n), breite=0.4)
    return b.fertig()
