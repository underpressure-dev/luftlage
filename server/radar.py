"""Niederschlagsradar von RainViewer (freie API, Zoom bis 7, etwa 1 km pro Bildpunkt hier).

Die Kacheln kommen im Farbschema «Universal Blue». Über die offizielle Farbtabelle von RainViewer
wird jede Farbe wieder in dBZ zurückgerechnet, getrennt nach Regen und Schnee.
Ergebnis für eine Kartenfläche: dBZ je Kartenpunkt (NaN = trocken), Schneemaske, Zeitpunkt des Bildes.

Quelle bei Anzeige nennen: «Radar RainViewer».
"""
from __future__ import annotations

import csv
import io
import math
import os
import time
import urllib.request

import numpy as np
from PIL import Image
from scipy import ndimage

import sources

HIER = os.path.dirname(os.path.abspath(__file__))
FARBEN = os.path.join(HIER, "karte", "radar_farben.csv")
INDEX = "https://api.rainviewer.com/public/weather-maps.json"
TABELLE = "https://www.rainviewer.com/files/rainviewer_api_colors_table.csv"
Z = 7
_kacheln: dict = {}
_tab = None


def _tabelle():
    """(farben Nx4 RGBA, dbz N, schnee N) aus der Farbtabelle, Spalte Universal Blue."""
    global _tab
    if _tab is None:
        if not os.path.exists(FARBEN):
            req = urllib.request.Request(TABELLE, headers={"User-Agent": sources._UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                daten = r.read()
            with open(FARBEN, "wb") as f:
                f.write(daten)
        with open(FARBEN, encoding="utf-8") as f:
            rows = [r for r in csv.reader(f)]
        i = rows[0].index("Universal Blue")
        body = [r for r in rows[1:] if r and r[0].lstrip("-").isdigit()]
        half = len(body) // 2          # erste Hälfte Regen, zweite Schnee
        far, dbz, sch = [], [], []
        for n, r in enumerate(body):
            h = r[i].lstrip("#")
            a = int(h[6:8], 16)
            if a == 0 or int(r[0]) > 75:
                continue
            far.append((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a))
            dbz.append(int(r[0]))
            sch.append(n >= half)
        _tab = (np.array(far, float), np.array(dbz, float), np.array(sch, bool))
    return _tab


def _kachel(host, pfad, x, y):
    url = f"{host}{pfad}/256/{Z}/{x}/{y}/2/0_0.png"
    hit = _kacheln.get(url)
    if hit is not None:
        return hit
    req = urllib.request.Request(url, headers={"User-Agent": sources._UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        img = np.array(Image.open(io.BytesIO(r.read())).convert("RGBA"))
    if len(_kacheln) > 64:
        _kacheln.clear()
    _kacheln[url] = img
    return img


def _kachel_xy(lat, lon):
    n = 2 ** Z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _dbz(rgba: np.ndarray):
    """RGBA-Bild -> (dbz mit NaN, schnee). Nächste Farbe der Tabelle; schwache Echos unter 8 dBZ gelten als trocken."""
    far, dbz, sch = _tabelle()
    m = rgba[..., 3] > 0
    out = np.full(rgba.shape[:2], np.nan)
    schnee = np.zeros(rgba.shape[:2], bool)
    if m.any():
        px = rgba[m].astype(float)
        d = ((px[:, None, :] - far[None, :, :]) ** 2 * np.array([1, 1, 1, 0.5])).sum(-1)
        k = d.argmin(1)
        out[m] = dbz[k]
        schnee[m] = sch[k]
    out[out < 8] = np.nan
    return out, schnee


def bild(m, w: int, h: int, x0: int, y0: int):
    """Radar für eine Kartenfläche mit Projektion m (ll(x, y) -> lat, lon). None, wenn nicht verfügbar."""
    idx = sources._get_json(INDEX, 300)
    past = idx.get("radar", {}).get("past") or []
    if not past:
        return None
    letzt = past[-1]
    # Ecken der Karte in Kachelkoordinaten (Projektion ist lokal eben, Ecken genügen)
    ecken = [_kachel_xy(*m.ll(x, y)) for x, y in ((x0, y0), (x0 + w, y0), (x0, y0 + h), (x0 + w, y0 + h))]
    kx0, kx1 = int(min(e[0] for e in ecken)), int(max(e[0] for e in ecken))
    ky0, ky1 = int(min(e[1] for e in ecken)), int(max(e[1] for e in ecken))
    mosaik = np.zeros(((ky1 - ky0 + 1) * 256, (kx1 - kx0 + 1) * 256, 4), np.uint8)
    for ky in range(ky0, ky1 + 1):
        for kx in range(kx0, kx1 + 1):
            mosaik[(ky - ky0) * 256:(ky - ky0 + 1) * 256, (kx - kx0) * 256:(kx - kx0 + 1) * 256] = \
                _kachel(idx["host"], letzt["path"], kx, ky)
    dbz, schnee = _dbz(mosaik)
    # jeden Kartenpunkt auf das Mosaik abbilden (bilinear über die Ecken)
    gy, gx = np.mgrid[0:h, 0:w]
    u, v = gx / max(1, w - 1), gy / max(1, h - 1)
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = ecken
    tx = (ax * (1 - u) * (1 - v) + bx * u * (1 - v) + cx * (1 - u) * v + dx * u * v - kx0) * 256
    ty = (ay * (1 - u) * (1 - v) + by * u * (1 - v) + cy * (1 - u) * v + dy * u * v - ky0) * 256
    roh = np.nan_to_num(dbz, nan=0.0)
    wert = ndimage.map_coordinates(roh, [ty - 0.5, tx - 0.5], order=1, mode="nearest")
    sch = ndimage.map_coordinates(schnee.astype(float), [ty - 0.5, tx - 0.5], order=1, mode="nearest") > 0.5
    # Radarpixel sind 5- bis 6-mal grösser als Kartenpunkte: weich ziehen, damit Ränder rund werden
    wert = ndimage.gaussian_filter(wert, 2.2)
    wert[wert < 8] = np.nan
    return {"dbz": wert, "schnee": sch, "zeit": letzt["time"], "alter_min": (time.time() - letzt["time"]) / 60}
