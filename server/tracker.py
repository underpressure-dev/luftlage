"""ADS-B-Seite, Fassung 3: grosse Lagekarte links, Steckbrief rechts.

Gestaltungsregeln
- Karte randlos über die ganze Höhe, 500 x 456 Punkte. Sie ist das Bild; alles andere ordnet sich unter.
- Grauwerte nur über Muster: Wasser 25 % (Punkte), Gebirgsgrenze punktiert, alles andere weiss.
  Schwarz gehört den Flugzeugen, ihren Schildern und dem Rahmen.
- Schrift: Bahnschrift. Auf der Karte nie unter 9 px und nie schmal (sonst bricht sie auf dem Panel),
  Bezeichnungen gesperrt in Versalien, Werte halbfett.
- Hervorgehobenes Flugzeug: grosses Symbol, Zielkreis, Spur, Schild invertiert (weiss auf schwarz).
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime

import numpy as np
from scipy import ndimage
from PIL import Image, ImageChops, ImageDraw

import aviation as av
import ereignisse
import karte
import seitenansicht
import silhouette
import sources
from kunst import Blatt, W, H

import pages as P   # Spuren, Militär-Markierung, Status

HERE = os.path.dirname(os.path.abspath(__file__))
KOPF = 24
LIVE_B = 72          # Breite des Statusfelds LIVE / STÖRUNG / OFFLINE in der Kopfzeile


def kopf_rechts(cfg: dict) -> float:
    """Rechter Rand für den Text in der Kopfzeile: lässt Platz für die Akkuanzeige (akku.py)."""
    import akku
    return W - 14 - (akku.BREITE if cfg.get("_akku") else 0)
KARTE = (0, KOPF, 500, H)
SP0, SP1 = 518, W - 14          # rechte Spalte
MITTE = (SP0 + SP1) // 2 + 4

PISTEN = {"LSME": (40, 2.5), "LSMA": (20, 2.0), "LSZC": (60, 2.0), "LSZH": (140, 3.3),
          "LFSB": (155, 3.9), "EDTF": (160, 1.4)}
ORTE = [("LUZERN", 47.050, 8.309, 1), ("ZÜRICH", 47.377, 8.540, 1), ("ZUG", 47.166, 8.515, 2),
        ("SURSEE", 47.171, 8.111, 2), ("SARNEN", 46.896, 8.245, 2), ("STANS", 46.958, 8.366, 2),
        ("SCHWYZ", 47.021, 8.653, 2), ("ALTDORF", 46.881, 8.644, 2), ("ENGELBERG", 46.820, 8.401, 3),
        ("WILLISAU", 47.122, 7.994, 3), ("AARAU", 47.392, 8.044, 2), ("MEIRINGEN", 46.727, 8.187, 3),
        ("OLTEN", 47.350, 7.903, 3), ("BADEN", 47.473, 8.307, 3), ("LANGNAU", 46.940, 7.787, 3),
        ("INTERLAKEN", 46.686, 7.863, 3), ("WOHLEN", 47.351, 8.278, 3),
        # Markgräflerland, Oberrhein und Südbaden
        ("FREIBURG", 47.995, 7.850, 1), ("BASEL", 47.558, 7.588, 1), ("MULHOUSE", 47.750, 7.336, 1),
        ("COLMAR", 48.079, 7.358, 1), ("MÜLLHEIM", 47.808, 7.630, 2), ("LÖRRACH", 47.615, 7.664, 2),
        ("BAD KROZINGEN", 47.917, 7.701, 2), ("NEUENBURG", 47.814, 7.562, 3), ("BADENWEILER", 47.802, 7.672, 3),
        ("SCHOPFHEIM", 47.650, 7.823, 3), ("BREISACH", 48.031, 7.581, 3), ("TODTNAU", 47.829, 7.946, 3),
        # Elsass
        ("GUEBWILLER", 47.910, 7.210, 2), ("ENSISHEIM", 47.865, 7.353, 2), ("ROUFFACH", 47.958, 7.300, 3),
        ("NEUF-BRISACH", 48.017, 7.528, 3), ("CERNAY", 47.807, 7.176, 3), ("MUNSTER", 48.040, 7.135, 3),
        ("THANN", 47.808, 7.103, 3)]
FLUESSE = {"Reuss", "Kleine Emme", "Aare", "Limmat", "Emme", "Sarner Aa", "Engelberger Aa", "Muota",
           "Lorze", "Wigger", "Suhre", "Wyna", "Sihl", "Grosse Aa", "Linth"}
GROSSE_FLUESSE = {"Reuss", "Aare", "Limmat"}


# ================================================================ Projektion

class Projektion:
    def __init__(self, box, lat0, lon0, radius_km):
        self.x0, self.y0, self.x1, self.y1 = box
        self.cx = (self.x0 + self.x1) / 2
        self.cy = (self.y0 + self.y1) / 2
        self.k = (min(self.x1 - self.x0, self.y1 - self.y0) / 2 - 6) / radius_km
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111.32 * math.cos(math.radians(lat0))

    def xy(self, lat, lon):
        return (self.cx + (lon - self.lon0) * self.kx * self.k, self.cy - (lat - self.lat0) * 110.57 * self.k)

    def ll(self, x, y):
        return (self.lat0 - (y - self.cy) / (110.57 * self.k), self.lon0 + (x - self.cx) / (self.kx * self.k))

    def innen(self, x, y, rand=3):
        return self.x0 + rand < x < self.x1 - rand and self.y0 + rand < y < self.y1 - rand


def _lv95_zu_wgs(a):
    y, x = (a[:, 0] - 2600000) / 1e6, (a[:, 1] - 1200000) / 1e6
    lon = (2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3) * 100 / 36
    lat = (16.9023892 + 3.238272 * x - 0.270978 * y * y - 0.002528 * x * x - 0.0447 * y * y * x - 0.0140 * x ** 3) * 100 / 36
    return lat, lon


_GEO = {}


def _geo(name):
    """Vektordaten aus karte/<name>.json als Liste (name, lat[], lon[])."""
    if name not in _GEO:
        pfad = os.path.join(HERE, "karte", f"{name}.json")
        out = []
        if os.path.exists(pfad):
            for el in json.load(open(pfad, encoding="utf-8")):
                pts = el["pts"] if isinstance(el, dict) else el
                a = np.array(pts, float)
                if a.ndim != 2 or len(a) < 2:
                    continue
                out.append(((el.get("name") or "").strip() if isinstance(el, dict) else "", *_lv95_zu_wgs(a)))
        _GEO[name] = out
    return _GEO[name]


class Ebene:
    """Hilfsebene in dreifacher Auflösung, auf die Kartenfläche beschnitten."""
    def __init__(self, m: Projektion):
        self.x0, self.y0 = int(m.x0), int(m.y0)
        self.w, self.h = int(m.x1) - self.x0, int(m.y1) - self.y0
        self.img = Image.new("L", (self.w * 3, self.h * 3), 0)
        self.d = ImageDraw.Draw(self.img)

    def p(self, px, py):
        return list(zip(((px - self.x0) * 3).tolist(), ((py - self.y0) * 3).tolist()))

    def maske(self, schwelle=128):
        return np.array(self.img.resize((self.w, self.h), Image.BOX)) >= schwelle

    def auf_tinte(self, b: Blatt):
        box = (self.x0 * 3, self.y0 * 3, (self.x0 + self.w) * 3, (self.y0 + self.h) * 3)
        b.tinte.paste(ImageChops.lighter(b.tinte.crop(box), self.img), box[:2])


def _einbrennen(b: Blatt):
    """Bisher Gezeichnetes (Grundkarte) ins Raster verschieben. Alles danach liegt obenauf, und
    weisse Felder hinter Beschriftungen decken die Grundkarte sauber ab."""
    t = np.array(b.tinte.resize((b.w, b.h), Image.BOX)) >= 100
    b.raster |= t & ~(np.array(b.frei.resize((b.w, b.h), Image.BOX)) >= 128)
    b.tinte.paste(0, (0, 0, b.tinte.width, b.tinte.height))
    b.frei.paste(0, (0, 0, b.frei.width, b.frei.height))


def _ausserhalb(m, px, py):
    return px.max() < m.x0 or px.min() > m.x1 or py.max() < m.y0 or py.min() > m.y1


# ================================================================ Kartenschichten

def _gebirge(b: Blatt, m: Projektion):
    """Gelände über 1500 m als sehr lockeres Punktraster (6 %), über 2500 m doppelt so dicht.
    Stark geglättet und ohne Kleinstflächen, damit die Fläche ruhig bleibt."""
    dat = karte._laden()
    if not dat:
        return
    e, n, z, _ = dat
    from scipy import ndimage
    if "zg" not in _GEO:
        _GEO["zg"] = ndimage.gaussian_filter(z, 2.2)
    zg = _GEO["zg"]
    x0, y0 = int(m.x0), int(m.y0)
    w, h = int(m.x1) - x0, int(m.y1) - y0
    X, Y = np.meshgrid(np.arange(x0, x0 + w) + 0.5, np.arange(y0, y0 + h) + 0.5)
    lat, lon = m.ll(X, Y)
    E, N = karte._lv95(lat, lon)
    fi, fj = (E - e[0]) / (e[1] - e[0]), (N - n[0]) / (n[1] - n[0])
    ok = (fi >= 0) & (fi < len(e) - 1) & (fj >= 0) & (fj < len(n) - 1)
    zz = np.where(ok, ndimage.map_coordinates(zg, [np.clip(fj, 0, len(n) - 1), np.clip(fi, 0, len(e) - 1)], order=1), 0)
    yy, xx = np.mgrid[y0:y0 + h, x0:x0 + w]
    for grenze, muster in ((1500, (xx % 4 == 0) & (yy % 4 == 0)),
                           (2500, (xx % 4 == 2) & (yy % 4 == 2))):
        f = zz > grenze
        lab, k = ndimage.label(f)
        if k:
            gr = ndimage.sum(f, lab, range(1, k + 1))
            f = np.isin(lab, 1 + np.nonzero(gr >= 150)[0])
        b.raster[y0:y0 + h, x0:x0 + w] |= f & muster


def _wasser(b: Blatt, m: Projektion):
    """Seen: Fläche 25 % gepunktet, Ufer 1 px. Flüsse: feine Linie, nicht über den Seen."""
    flaeche, ufer, fl = Ebene(m), Ebene(m), Ebene(m)
    for _, lat, lon in _geo("seen"):
        px, py = m.xy(lat, lon)
        if _ausserhalb(m, px, py) or (px.max() - px.min() < 1.5 and py.max() - py.min() < 1.5):
            continue
        pts = flaeche.p(px, py)
        flaeche.d.polygon(pts, fill=255)
        ufer.d.line(pts + [pts[0]], fill=255, width=3)
    for name, lat, lon in _geo("fluesse"):
        if name not in FLUESSE:
            continue
        px, py = m.xy(lat, lon)
        if _ausserhalb(m, px, py):
            continue
        fl.d.line(fl.p(px, py), fill=255, width=4 if name in GROSSE_FLUESSE else 3, joint="curve")
    a = flaeche.maske()
    sl = (slice(flaeche.y0, flaeche.y0 + flaeche.h), slice(flaeche.x0, flaeche.x0 + flaeche.w))
    b.raster[sl] &= ~a
    yy, xx = np.mgrid[sl[0], sl[1]]
    b.raster[sl] |= a & (xx % 2 == 0) & (yy % 2 == 0)
    fl.img = Image.fromarray(np.where(np.array(flaeche.img) > 0, 0, np.array(fl.img)).astype(np.uint8))
    fl.auf_tinte(b)
    ufer.auf_tinte(b)


def _gitter(b: Blatt, m: Projektion):
    """Gitterkreuze alle 10 Bogenminuten (bei grossem Ausschnitt alle 20)."""
    la_min, lo_min = m.ll(m.x0, m.y1)
    la_max, lo_max = m.ll(m.x1, m.y0)
    s = 10 / 60 if (lo_max - lo_min) <= 1.4 else 20 / 60
    la = math.ceil(la_min / s) * s
    while la < la_max:
        lo = math.ceil(lo_min / s) * s
        while lo < lo_max:
            x, y = m.xy(la, lo)
            if m.innen(x, y, 14):
                b.linie([(x - 3.5, y), (x + 3.5, y)], 1)
                b.linie([(x, y - 3.5), (x, y + 3.5)], 1)
            lo += s
        la += s


def _ringe(b: Blatt, m: Projektion):
    out = []
    for km in (10, 25, 50, 75, 100, 150):
        rad = km * m.k
        if rad > max(m.x1 - m.x0, m.y1 - m.y0) * 0.72:
            break
        n = max(48, int(2 * math.pi * rad / 7))
        for i in range(n):
            a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 0.42) / n
            p0 = (m.cx + rad * math.sin(a0), m.cy - rad * math.cos(a0))
            p1 = (m.cx + rad * math.sin(a1), m.cy - rad * math.cos(a1))
            if m.innen(*p0, 4) and m.innen(*p1, 4):
                b.linie([p0, p1], 1)
        out.append((km, rad))
    return out


def _ring_texte(b: Blatt, m: Projektion, ringe, belegt):
    for km, rad in ringe:
        t = f"{km} KM"
        w = b.breite(t, 9, "SemiBold", 0.8)
        for deg in (135, 225, 45, 315, 160, 200, 110, 250):
            a = math.radians(deg)
            x, y = m.cx + rad * math.sin(a), m.cy - rad * math.cos(a)
            r = (x - w / 2 - 2, y - 6, x + w / 2 + 2, y + 6)
            if m.innen(x, y, 24) and not _kollision(r, belegt):
                belegt.append(b.text_frei(x, y + 3.5, t, 9, "SemiBold", 0.8, anker="ms", rand=1.6))
                break


def _skala(b: Blatt, m: Projektion, sperre=()):
    """Peilungsskala am Kartenrand, alle 5°, Hauptstriche alle 30°, Himmelsrichtungen."""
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
        ln = 9 if deg % 90 == 0 else 6 if deg % 30 == 0 else 3
        b.linie([(ex, ey), (ex - dx * ln, ey - dy * ln)], 1.4 if deg % 90 == 0 else 1)
        if deg % 90 == 0:
            lab = {0: "N", 90: "O", 180: "S", 270: "W"}[deg]
            b.text_frei(ex - dx * 19, ey - dy * 19 + 4, lab, 11, "SemiBold", anker="ms", rand=1.5)
        elif deg % 30 == 0:
            lx, ly = ex - dx * 17, ey - dy * 17 + 3.5
            if not _kollision((lx - 10, ly - 9, lx + 10, ly + 2), sperre):
                b.text_frei(lx, ly, f"{deg:03d}", 9, "Regular", anker="ms", rand=1)


def _kollision(r, belegt):
    return any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in belegt)


_FLAECHEN = None
_WALD_CACHE: dict = {}


def _oberrhein_flaechen(b: Blatt, m: Projektion, sl, ausser=None):
    """Wald in der Rheinebene als feines Baumraster, Autobahnen als Doppellinie, die Ill als Fluss
    (karte/oberrhein_flaechen.json, falls geladen). Füllt die flache Ebene, die das Relief leer lässt."""
    global _FLAECHEN
    if _FLAECHEN is None:
        try:
            with open(os.path.join(HERE, "karte", "oberrhein_flaechen.json"), encoding="utf-8") as f:
                _FLAECHEN = json.load(f)
        except (OSError, ValueError):
            _FLAECHEN = {}
    if not _FLAECHEN:
        return
    x0, y0 = int(m.x0), int(m.y0)
    w, h = int(m.x1) - x0, int(m.y1) - y0
    key = (x0, y0, w, h, round(m.k, 4), round(m.lat0, 4), round(m.lon0, 4))
    if key not in _WALD_CACHE:
        S = 2
        img = Image.new("L", (w * S, h * S), 0)
        d = ImageDraw.Draw(img)
        for ring in _FLAECHEN.get("wald", []):
            if len(ring) < 4 or abs(ring[0][0] - ring[-1][0]) > 1e-3 or abs(ring[0][1] - ring[-1][1]) > 1e-3:
                continue                                   # nur geschlossene Umrisse füllen
            a = np.array(ring, float)
            px, py = m.xy(a[:, 0], a[:, 1])
            if px.max() < x0 or px.min() > x0 + w or py.max() < y0 or py.min() > y0 + h:
                continue
            d.polygon(list(zip(((px - x0) * S).tolist(), ((py - y0) * S).tolist())), fill=255)
        wald = np.array(img.resize((w, h), Image.BOX)) > 127
        wald = ndimage.binary_opening(wald, iterations=1)    # kleine Gehölze weg, ruhiges Bild
        yy, xx = np.mgrid[0:h, 0:w]
        # Baumraster wie auf der Landeskarte: versetzte Punkte, dazu ein feiner Rand
        punkte = ((xx + (yy // 3 % 2) * 2) % 4 == 0) & (yy % 3 == 0)
        rand = wald & ~ndimage.binary_erosion(wald)
        _WALD_CACHE.clear()
        _WALD_CACHE[key] = (wald & punkte) | (rand & ((xx + yy) % 2 == 0))
    wald = _WALD_CACHE[key]
    if ausser is not None and ausser.shape == wald.shape:
        wald = wald & ~ausser          # Wetterkarte: Regen und Nebel bleiben lesbar
    b.raster[y0:y0 + h, x0:x0 + w] |= wald

    def stuecke(pts, rand=2):
        aus, cur = [], []
        for x, y in pts:
            if m.x0 + rand <= x <= m.x1 - rand and m.y0 + rand <= y <= m.y1 - rand:
                cur.append((x, y))
            else:
                if len(cur) > 1:
                    aus.append(cur)
                cur = []
        if len(cur) > 1:
            aus.append(cur)
        return aus

    for linie in _FLAECHEN.get("ill", []):
        a = np.array(linie, float)
        px, py = m.xy(a[:, 0], a[:, 1])
        for pts in stuecke(list(zip(px.tolist(), py.tolist()))):
            b.linie(pts, 3.0, "frei")
            b.linie(pts, 1.3)
    for linie in _FLAECHEN.get("autobahn", []):
        a = np.array(linie, float)
        px, py = m.xy(a[:, 0], a[:, 1])
        for pts in stuecke(list(zip(px.tolist(), py.tolist()))):
            b.linie(pts, 2.6, "frei")
            b.linie(pts, 0.8)


GROSSE_PLAETZE = {"LFSB": "EUROAIRPORT", "LSZH": "ZÜRICH"}
LABEL_LINKS = {"LFSB"}
_OBERRHEIN = None


def _oberrhein(b: Blatt, m: Projektion, sl):
    """Rhein, Rheinseitenkanal und Landesgrenzen aus karte/oberrhein.json (falls geladen)."""
    global _OBERRHEIN
    if _OBERRHEIN is None:
        try:
            with open(os.path.join(HERE, "karte", "oberrhein.json"), encoding="utf-8") as f:
                _OBERRHEIN = json.load(f)
        except (OSError, ValueError):
            _OBERRHEIN = []
    def stuecke(pts, rand=2):
        """Linie in Stücke zerlegen, die ganz in der Karte liegen (sonst malt sie über den Rand)."""
        aus, cur = [], []
        for x, y in pts:
            if m.x0 + rand <= x <= m.x1 - rand and m.y0 + rand <= y <= m.y1 - rand:
                cur.append((x, y))
            else:
                if len(cur) > 1:
                    aus.append(cur)
                cur = []
        if len(cur) > 1:
            aus.append(cur)
        return aus

    # erst die Grenzen, dann die Gewässer darüber (am Rhein fallen beide zusammen)
    for el in sorted(_OBERRHEIN, key=lambda e: e["art"] != "grenze"):
        a = np.array(el["pts"], float)
        px, py = m.xy(a[:, 0], a[:, 1])
        if px.max() < m.x0 or px.min() > m.x1 or py.max() < m.y0 or py.min() > m.y1:
            continue
        for pts in stuecke(list(zip(px.tolist(), py.tolist())), 3 if el["art"] == "grenze" else 2):
            if el["art"] == "grenze":
                # Strich-Punkt wie auf der Landeskarte, Gelände darunter freigestellt
                laenge = 0.0
                for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                    ph = laenge % 14
                    if ph < 9:
                        b.linie([(x0, y0), (x1, y1)], 3.2, "frei")
                        b.linie([(x0, y0), (x1, y1)], 1.4)
                    elif ph > 11:
                        b.kreis(x0, y0, 0.9)
                    laenge += math.hypot(x1 - x0, y1 - y0)
            else:
                b.linie(pts, 4.4 if el["art"] == "rhein" else 3.4, "frei")
                b.linie(pts, 2.0 if el["art"] == "rhein" else 1.3)


def _flugplaetze(b: Blatt, m: Projektion, belegt):
    for icao, _, la, lo in list(av.AIRFIELDS) + EXTRA_PLAETZE:
        x, y = m.xy(la, lo)
        if not m.innen(x, y, 14):
            continue
        hdg, len_km = PISTEN.get(icao, (0, 1.5))
        L = max(5.0, len_km * m.k / 2)
        a = math.radians(hdg)
        dx, dy = math.sin(a) * L, -math.cos(a) * L
        b.kreis(x, y, 7, ebene="frei")
        b.kreis(x, y, 7, False, 1)
        b.linie([(x - dx, y - dy), (x + dx, y + dy)], 4.4, "frei")
        b.linie([(x - dx, y - dy), (x + dx, y + dy)], 2.4)
        belegt.append((x - 8, y - 8, x + 8, y + 8))
        links = icao in LABEL_LINKS    # Beschriftung auf die freie Seite (Basel: Rhein und Stadt liegen östlich)
        anker = "rs" if links else "ls"
        tx = x - 10 if links else x + 10
        belegt.append(b.text_frei(tx, y + 14, icao, 9.4, "SemiBold", 0.7, rand=1.3, anker=anker))
        if icao in GROSSE_PLAETZE:     # grosse Flughäfen zusätzlich mit Namen
            belegt.append(b.text_frei(tx, y + 25, GROSSE_PLAETZE[icao], 8, "Regular", 0.7, rand=1.2, anker=anker))


def _orte(b: Blatt, m: Projektion, belegt):
    stufe_max = 3 if m.k > 4.5 else 2 if m.k > 3 else 1
    for name, la, lo, stufe in ORTE:
        if stufe > stufe_max:
            continue
        x, y = m.xy(la, lo)
        if not m.innen(x, y, 30):
            continue
        px = 9.6 if stufe == 1 else 9
        schnitt = "SemiBold" if stufe == 1 else "Regular"
        w = b.breite(name, px, schnitt, 0.9)
        for ox, oy in ((6, 3.5), (-w - 6, 3.5), (-w / 2, 14), (-w / 2, -6), (6, 13), (-w - 6, 13), (6, -5), (-w - 6, -5)):
            r = (x + ox - 1.5, y + oy - px * 0.78, x + ox + w + 1.5, y + oy + 1.5)
            if r[2] < m.x1 - 10 and r[0] > m.x0 + 10 and not _kollision(r, belegt):
                b.kreis(x, y, 3.2, ebene="frei")
                b.kreis(x, y, 1.8 if stufe == 1 else 1.3)
                belegt.append(b.text_frei(x + ox, y + oy, name, px, schnitt, 0.9, rand=1.2))
                break


def _massstab(b: Blatt, m: Projektion):
    km = 10 if m.k * 10 < 90 else 5
    seg = km * m.k / 2
    x, y = m.x0 + 16, m.y1 - 15
    b.rechteck((x - 6, y - 14, x + 4 * seg + 36, y + 7), ebene="frei")
    for i in range(4):
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 3.4), fuellen=(i % 2 == 0))
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 3.4), fuellen=False, breite=1)
    b.text(x, y - 4, "0", 9, "Regular", anker="ms")
    b.text(x + 2 * seg, y - 4, f"{km}", 9, "Regular", anker="ms")
    b.text(x + 4 * seg - 2, y - 4, f"{2 * km} KM", 9, "Regular", anker="ls")
    return (x - 6, y - 14, x + 4 * seg + 36, y + 7)


def flugzeug_oben(b: Blatt, x, y, hdg, s, voll=True, halo=1.6):
    """Flugzeug von oben, Nase in Flugrichtung."""
    form = [(0, -1.0), (0.08, -0.88), (0.11, -0.62), (0.11, -0.25), (1.0, 0.16), (1.0, 0.28),
            (0.11, 0.14), (0.09, 0.60), (0.42, 0.84), (0.42, 0.96), (0.06, 0.90), (0, 0.98)]
    pts = form + [(-px, py) for px, py in reversed(form[:-1])]
    a = math.radians(hdg or 0)
    ca, sa = math.cos(a), math.sin(a)

    def tr(sk):
        return [(x + sk * (px * ca - py * sa), y + sk * (px * sa + py * ca)) for px, py in pts]
    if halo:
        b.vieleck(tr(s + halo), True, ebene="frei")
        b.kreis(x, y, s * 0.35 + halo, ebene="frei")
    if voll:
        b.vieleck(tr(s), True)
    else:
        b.vieleck(tr(s), True, ebene="frei")
        b.vieleck(tr(s), False, 1)


def ballon_oben(b: Blatt, x, y, s, halo=1.6):
    """Ballon auf der Karte: Hülle als Kreis mit Bahnen, Korb darunter."""
    if halo:
        b.kreis(x, y - s * 0.25, s * 0.8 + halo, ebene="frei")
        b.rechteck((x - s * 0.3 - halo, y + s * 0.5 - halo, x + s * 0.3 + halo, y + s + halo), ebene="frei")
    b.kreis(x, y - s * 0.25, s * 0.8)
    b.linie([(x, y - s * 1.05), (x, y + s * 0.55)], 1, "papier")
    b.linie([(x - s * 0.45, y - s * 0.85), (x - s * 0.45, y + s * 0.35)], 1, "papier")
    b.linie([(x + s * 0.45, y - s * 0.85), (x + s * 0.45, y + s * 0.35)], 1, "papier")
    b.rechteck((x - s * 0.25, y + s * 0.65, x + s * 0.25, y + s))


def heli_oben(b: Blatt, x, y, hdg, s, halo=1.6):
    """Hubschrauber von oben: Rumpf, Heckausleger, Rotorkreis gestrichelt angedeutet."""
    a = math.radians(hdg or 0)
    ca, sa = math.cos(a), math.sin(a)

    def tr(px, py):
        return (x + s * (px * ca - py * sa), y + s * (px * sa + py * ca))
    if halo:
        b.kreis(x, y, s * 1.0 + halo, ebene="frei")
    b.kreis(x, y, s * 1.0, fuellen=False, breite=0.8)
    b.ellipse((x - s * 0.32, y - s * 0.32, x + s * 0.32, y + s * 0.32))
    b.linie([tr(0, 0), tr(0, 1.15)], 1.6)
    b.linie([tr(-0.25, 1.1), tr(0.25, 1.1)], 1.2)


def _hoehe_kurz(a) -> str:
    if a["ground"]:
        return "GND"
    if a["alt_ft"] is None:
        return ""
    return f"{round(a['alt_ft'] / 100):03d}"


def _schild(b: Blatt, x, y, name, zusatz, belegt, m, fokus=False, militaer=False, erzwingen=False):
    """Datenschild neben dem Flugzeug. Fokus: invertiert, zweizeilig. Militär: unterstrichen."""
    p1, p2 = (12, 9.6) if fokus else (9.4, 9)
    w1 = b.breite(name, p1, "SemiBold", 0.3)
    w2 = b.breite(zusatz, p2, "SemiBold" if fokus else "Regular", 0.3) if zusatz else 0
    if fokus:
        w = max(w1, w2) + 10
        h = p1 * 0.76 + 7 + (p2 * 0.76 + 5 if zusatz else 0)
    else:
        w, h = w1 + (w2 + 4 if zusatz else 0) + 4, p1 * 0.78 + 5
    for ox, oy in ((10, -h - 8), (10, 8), (-w - 10, -h - 8), (-w - 10, 8), (14, -h / 2), (-w - 14, -h / 2),
                   (-w / 2, -h - 14), (-w / 2, 14)):
        r = (x + ox, y + oy, x + ox + w, y + oy + h)
        if not (m.x0 + 6 < r[0] and r[2] < m.x1 - 6 and m.y0 + 6 < r[1] and r[3] < m.y1 - 6):
            continue
        if _kollision(r, belegt) and not erzwingen:
            continue
        belegt.append(r)
        ax = min(max(x, r[0]), r[2])
        ay = min(max(y, r[1]), r[3])
        if math.hypot(ax - x, ay - y) > (20 if fokus else 8):
            k = (22 if fokus else 7) / math.hypot(ax - x, ay - y)
            b.linie([(x + (ax - x) * k, y + (ay - y) * k), (ax, ay)], 1)
        if fokus:
            b.rechteck((r[0] - 1.5, r[1] - 1.5, r[2] + 1.5, r[3] + 1.5), ebene="frei")
            b.rechteck(r, radius=2)
            b.text(r[0] + 5, r[1] + p1 * 0.76 + 4, name, p1, "SemiBold", 0.3, "papier")
            if zusatz:
                b.text(r[0] + 5, r[1] + p1 * 0.76 + 5 + p2 * 0.76 + 4.5, zusatz, p2, "SemiBold", 0.3, "papier")
        else:
            b.rechteck((r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1), ebene="frei")
            b.text(r[0] + 2, r[1] + p1 * 0.78 + 2.5, name, p1, "SemiBold", 0.3)
            if zusatz:
                b.text(r[0] + 2 + w1 + 4, r[1] + p1 * 0.78 + 2.5, zusatz, p2, "Regular", 0.3)
            if militaer:
                b.linie([(r[0] + 2, r[3]), (r[0] + 2 + w1, r[3])], 1.3)
        return True
    return False


# Militärflugplätze für die Schätzung bei reinen Mode-S-Kontakten (Pisten grob, nur Symbol)
MIL_PLAETZE = [("LSME", 47.092, 8.305), ("LSMA", 46.944, 8.284), ("LSMM", 46.743, 8.110), ("LSMP", 46.843, 6.915)]
EXTRA_PLAETZE = [("LSMM", "Meiringen", 46.743, 8.110), ("LSMP", "Payerne", 46.843, 6.915),
                 ("LFSB", "Basel-Mulhouse", 47.590, 7.529), ("EDTF", "Freiburg", 48.022, 7.833),
                 ("LFGA", "Colmar", 48.110, 7.359), ("LFSC", "Colmar-Meyenheim", 47.922, 7.400),
                 ("LFGB", "Mulhouse-Habsheim", 47.738, 7.432)]
PISTEN.update({"LSMM": (100, 2.0), "LSMP": (50, 2.8)})
GIPFEL_WAHL = ["Pilatus", "Rigi", "Titlis", "Eiger", "Jungfrau", "Finsteraarhorn", "Napf", "Säntis", "Glärnisch",
               "Uri Rotstock", "Brienzer Rothorn", "Dammastock", "Stanserhorn", "Bristen", "Niesen", "Clariden"]
RADIEN = (35, 45, 60, 80, 100)
_NAMEN = None


def _namen():
    global _NAMEN
    if _NAMEN is None:
        try:
            _NAMEN = json.load(open(os.path.join(HERE, "karte", "namen.json"), encoding="utf-8"))
        except (OSError, ValueError):
            _NAMEN = {"gipfel": [], "orte": []}
    return _NAMEN


def _gipfel(b: Blatt, m: Projektion, belegt, max_n=7):
    """Wenige markante Gipfel: kleines Dreieck, Name und Höhe in feiner Schrift."""
    nach = {g["name"]: g for g in _namen()["gipfel"]}
    n = 0
    for name in GIPFEL_WAHL:
        g = nach.get(name)
        if not g or n >= max_n:
            continue
        x, y = m.xy(g["lat"], g["lon"])
        if not m.innen(x, y, 40):
            continue
        t = f"{name} {g['hoehe']}"
        w = b.breite(t, 9, "Regular", 0.3)
        r = (x - w / 2 - 2, y + 4, x + w / 2 + 2, y + 15)
        if _kollision(r, belegt) or _kollision((x - 5, y - 5, x + 5, y + 4), belegt):
            continue
        b.vieleck([(x, y - 4.6), (x + 4.4, y + 3), (x - 4.4, y + 3)], True, ebene="frei")
        b.vieleck([(x, y - 3.2), (x + 3.2, y + 2.2), (x - 3.2, y + 2.2)], True)
        belegt.append((x - 5, y - 5, x + 5, y + 4))
        belegt.append(b.text_frei(x, y + 13.5, t, 9, "Regular", 0.3, anker="ms", rand=1.2))
        n += 1


def flugzeug_kampfjet(b: Blatt, x, y, hdg, s, voll=True, halo=1.6):
    """Kampfjet von oben (Pfeilflügel, Doppelleitwerk), Nase in Flugrichtung."""
    form = [(0, -1.0), (0.07, -0.78), (0.10, -0.42), (0.20, -0.28), (0.62, 0.18), (0.62, 0.32), (0.14, 0.30),
            (0.14, 0.58), (0.42, 0.86), (0.42, 0.98), (0.08, 0.92), (0, 0.98)]
    pts = form + [(-px, py) for px, py in reversed(form[:-1])]
    a = math.radians(hdg or 0)
    ca, sa = math.cos(a), math.sin(a)

    def tr(sk):
        return [(x + sk * (px * ca - py * sa), y + sk * (px * sa + py * ca)) for px, py in pts]
    if halo:
        b.vieleck(tr(s + halo), True, ebene="frei")
    if voll:
        b.vieleck(tr(s), True)
    else:
        b.vieleck(tr(s), True, ebene="frei")
        b.vieleck(tr(s), False, 1.3)


def _flugdienst_aktiv() -> bool:
    try:
        import flugdienst
        return flugdienst.lage()["jets_aktiv"]
    except Exception:
        return True


def titel(cfg) -> str:
    """Kopfzeile: eigener Titel je Gerät (Liste, wechselt täglich), sonst «LUFTLAGE <Ort>»."""
    t = cfg.get("titel")
    if isinstance(t, list) and t:
        return t[datetime.now().toordinal() % len(t)].upper()
    if isinstance(t, str) and t:
        return t.upper()
    return f"LUFTLAGE {cfg.get('place_name', '').upper()}".strip()


def schaetzung(a, cfg):
    """Lage eines reinen Mode-S-Kontakts aus Signal, Höhe, Gelände und Flugplätzen (peilung.py).
    Einmal je Kontakt und Bild gerechnet, Karte und Felder zeigen dasselbe."""
    if a.get("lat") is not None or not a.get("est_km"):
        return None
    if "_ort" not in a:
        import peilung
        ant = cfg.get("antenne") or {"lat": cfg["lat"], "lon": cfg["lon"]}
        try:
            import flugdienst
            heute = set(flugdienst.aktive_jetplaetze())
        except Exception:
            heute = {"LSMP", "LSMM", "LSME"}
        plaetze = [p for p in MIL_PLAETZE if p[0] in heute] or MIL_PLAETZE
        a["_ort"] = peilung.orten(a, ant, plaetze)
        try:
            import lagebild
            ic = next((i for i in lagebild.intercepts(cfg.get("_ac") or []) if i["jaeger"] is a), None)
        except Exception:
            ic = None
        if ic and a["_ort"]:
            # Höhe und Entfernung passen über Minuten zu einem zivilen Ziel: der Jet ist dort
            z = ic["ziel"]
            kx = 111.32 * math.cos(math.radians(ant["lat"]))
            dx, dy = (z["lon"] - ant["lon"]) * kx, (z["lat"] - ant["lat"]) * 110.57
            km = math.hypot(dx, dy)
            a["_ort"].update(peilung=math.degrees(math.atan2(dx, dy)) % 360, km=km, r0=max(0.5, km - 2.5),
                             r1=km + 2.5, breite=max(6, int(math.degrees(2.6 / max(km, 1)))),
                             lat=z["lat"], lon=z["lon"], ziel=z)
    return a["_ort"]


def _ziel(b: Blatt, x, y, r=15, breite=1.7):
    """Zielmarke: vier Ecken statt Kreis."""
    L = r * 0.55
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.linie([(x + sx * r, y + sy * (r - L)), (x + sx * r, y + sy * r), (x + sx * (r - L), y + sy * r)], breite)


def _sperrgebiete(b: Blatt, m, sl, belegt):
    """Aktive Gebiete aus dem DABS (Schiessen, Drohnen, Fesselballon ...): schraffierter Kreis mit Namen."""
    try:
        import dabs
        gs = [g for g in dabs.lage()["lokal"] if dabs.aktiv(g)]
    except Exception:
        return
    yy, xx = np.mgrid[sl[0], sl[1]]
    for g in gs:
        x, y = m.xy(g["lat"], g["lon"])
        r = max(4.0, g["radius_km"] * m.k)
        if not (m.x0 - r < x < m.x1 + r and m.y0 - r < y < m.y1 + r):
            continue
        innen = (xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2 <= r * r
        b.raster[sl] &= ~innen
        b.raster[sl] |= innen & ((xx + yy) % 5 == 0)
        n = max(12, int(r * 0.9))
        for i in range(n):
            a0, a1 = 360 * i / n, 360 * (i + 0.6) / n
            b.bogen(x, y, r, a0, a1, 1.4)
        t = f"{dabs.grund(g).upper()} {dabs.name(g).upper()}"
        if m.innen(x, y - r - 6, 20):
            box = b.text_frei(x, y - r - 5, t, 8.6, "SemiBold", 1.0, anker="ms", rand=1.6)
            belegt.append(box)


def karte_zeichnen(b: Blatt, cfg, ac, fokus, box=None, radius_fest=None, extra=None):
    """Lagekarte. box: Kartenfläche (Vorgabe: links, volle Höhe). radius_fest: Ausschnitt erzwingen.
    extra: dict(jets=[Beschriftung, ...], ziel=(icao, lat, lon)) für Verband, Begleitjet und Anflug."""
    box = box or KARTE
    extra = extra or {}
    noetig = cfg.get("map_radius_km", 40)
    if fokus is not None and fokus.get("dist_km"):
        noetig = max(noetig, fokus["dist_km"] * 1.12)
    elif fokus is not None and schaetzung(fokus, cfg):
        o = fokus["_ort"]
        kx = 111.32 * math.cos(math.radians(cfg["lat"]))
        weg = math.hypot((o["lon"] - cfg["lon"]) * kx, (o["lat"] - cfg["lat"]) * 110.57)
        noetig = max(RADIEN[0], (weg + max(8, o["r1"] - o["km"] + 4)) * 1.1)   # Radarzoom: nah ran an den Ausschnitt
    radius = next((r for r in RADIEN if r >= noetig), RADIEN[-1])   # feste Stufen: ruhige Karte, Zwischenspeicher
    if radius_fest:
        radius = radius_fest
    m = Projektion(box, cfg["lat"], cfg["lon"], radius)
    belegt = []

    import relief
    sonne = relief.sonne(cfg["lat"], cfg["lon"])
    g = relief.gelaende(m, sonne, nachtkarte=sonne[1] < -6, hoehenton=cfg.get("hoehenton", 0.0))
    sl = (slice(int(m.y0), int(m.y1)), slice(int(m.x0), int(m.x1)))
    if g is not None:
        b.raster[sl] |= g.relief | g.wasserlinien | g.fluesse
    _gitter(b, m)
    _einbrennen(b)
    if cfg.get("ortsnamen"):
        _oberrhein_flaechen(b, m, sl)
        _oberrhein(b, m, sl)
    _flugplaetze(b, m, belegt)
    _sperrgebiete(b, m, sl, belegt)
    if cfg.get("ortsnamen"):       # wo das Gelände allein nicht reicht (Rheinebene), Orte anschreiben
        _orte(b, m, belegt)

    # Eigener Standort: feines Fadenkreuz mit Punkt
    b.kreis(m.cx, m.cy, 6.5, ebene="frei")
    b.kreis(m.cx, m.cy, 2.2)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.linie([(m.cx + dx * 4.0, m.cy + dy * 4.0), (m.cx + dx * 8.5, m.cy + dy * 8.5)], 1.3)
    belegt.append((m.cx - 9, m.cy - 9, m.cx + 9, m.cy + 9))

    # Reiner Mode-S-Kontakt: Radarausschnitt, in dem er fliegt, beschnitten auf die Sicht der Antenne
    tipp = None
    o = schaetzung(fokus, cfg) if fokus is not None else None
    if o:
        import peilung
        yy, xx = np.mgrid[sl[0], sl[1]]
        la, lo = m.ll(xx + 0.5, yy + 0.5)
        kx = 111.32 * math.cos(math.radians(o["lat0"]))
        dx, dy = (lo - o["lon0"]) * kx, (la - o["lat0"]) * 110.57
        rr = np.hypot(dx, dy)
        wk = np.degrees(np.arctan2(dx, dy)) % 360
        ww = (wk - o["peilung"] + 540) % 360 - 180
        ri = np.clip((rr / peilung.DR).astype(int) - 1, 0, peilung.NR - 1)
        sektor = (rr >= o["r0"]) & (rr <= o["r1"]) & (np.abs(ww) <= o["breite"])
        sektor &= o["sicht"][np.round(wk).astype(int) % 360, ri]
        sektor = ndimage.binary_opening(sektor, iterations=1)
        if sektor.sum() > 40:
            rand = sektor & ~ndimage.binary_erosion(sektor)
            b.raster[sl] &= ~ndimage.binary_dilation(sektor, iterations=1)   # Gelände im Ausschnitt ausblenden
            if sonne[1] < -6 and not cfg.get("_kein_nachtmodus"):
                # Nachtkarte wird am Schluss umgekehrt: Ausschnitt dicht rastern, er leuchtet dann wie ein Radarecho
                b.raster[sl] |= sektor & ((xx + yy) % 3 == 0) & (yy % 2 == 0)
                b.raster[sl] |= rand
            else:
                b.raster[sl] |= sektor & (xx % 4 == 0) & (yy % 4 == 0)        # feines Punktraster
                b.raster[sl] |= rand & (((xx + yy) // 3) % 2 == 0)             # gestrichelte Kante
        tipp = m.xy(o["lat"], o["lon"])
        if not m.innen(*tipp, 14):
            tipp = (min(max(tipp[0], m.x0 + 16), m.x1 - 16), min(max(tipp[1], m.y0 + 16), m.y1 - 16))

    reihen = [a for a in ac if a["lat"] is not None and a["lon"] is not None and (fokus is None or a["hex"] != fokus["hex"])]
    if fokus is not None and fokus["lat"] is not None and fokus["lon"] is not None:
        reihen.append(fokus)
    pos = {}
    for a in reihen:
        x, y = m.xy(a["lat"], a["lon"])
        if not m.innen(x, y, 8):
            continue
        pos[a["hex"]] = (x, y)
        ist_f = fokus is not None and a["hex"] == fokus["hex"]
        if ist_f:
            spur = [m.xy(la, lo) for _, la, lo in list(P._trails.get(a["hex"], []))[:-1]]
            for k, (sx, sy) in enumerate(spur):
                if m.innen(sx, sy, 4) and math.hypot(sx - x, sy - y) > 20:
                    b.kreis(sx, sy, 0.9 + 0.8 * k / max(1, len(spur)), ebene="frei")
                    b.kreis(sx, sy, 0.8 + 0.7 * k / max(1, len(spur)))
        if a.get("gs") and a.get("track") is not None and not a["ground"]:   # Weg in einer Minute
            L = a["gs"] * 1.852 / 60 * m.k
            t = math.radians(a["track"])
            ex, ey = x + L * math.sin(t), y - L * math.cos(t)
            k = 1.0
            for lim, v0, dv in ((m.x0 + 4, x, ex - x), (m.x1 - 4, x, ex - x), (m.y0 + 4, y, ey - y), (m.y1 - 4, y, ey - y)):
                if dv and 0 < (lim - v0) / dv < k:
                    k = (lim - v0) / dv
            b.linie([(x, y), (x + (ex - x) * k, y + (ey - y) * k)], 2.6 if ist_f else 2.2, "frei")
            b.linie([(x, y), (x + (ex - x) * k, y + (ey - y) * k)], 1.6 if ist_f else 1)
        if ist_f:
            _ziel(b, x, y)
        if a["ground"] and not ist_f:
            b.kreis(x, y, 2.4, ebene="frei")
            b.kreis(x, y, 1.5)
            continue
        art = silhouette.bauart(a["type"]) if a["type"] else ""
        if art == "ballon":
            ballon_oben(b, x, y, 8 if ist_f else 5.5)
        elif art == "heli" or a.get("category") == "A7":
            heli_oben(b, x, y, a["track"], 8.5 if ist_f else 5.8)
        else:
            (flugzeug_kampfjet if art == "fighter" else flugzeug_oben)(b, x, y, a["track"], 10 if ist_f else 6.4)
        r = 11 if ist_f else 6.5
        belegt.append((x - r, y - r, x + r, y + r))

    if tipp:
        x, y = tipp
        _ziel(b, x, y, 14, 1.4)
        if fokus.get("military"):
            flugzeug_kampfjet(b, x, y, None, 10.5, voll=True, halo=2.2)
        else:
            flugzeug_oben(b, x, y, None, 10.5, voll=True, halo=2.2)
        belegt.append((x - 15, y - 15, x + 15, y + 15))

    # Anflug: gepunktete Linie vom Flugzeug zum Platz
    basis = tipp or (pos.get(fokus["hex"]) if fokus is not None else None)
    if extra.get("ziel") and basis:
        zx, zy = m.xy(extra["ziel"][1], extra["ziel"][2])
        L = math.hypot(zx - basis[0], zy - basis[1])
        for i in range(int(L / 6)):
            t = (i * 6 + 14) / L
            if t < 0.97:
                b.kreis(basis[0] + (zx - basis[0]) * t, basis[1] + (zy - basis[1]) * t, 1.1)
        b.kreis(zx, zy, 9.5, False, 1.6)
    # Verband oder Begleitjet: weitere Jets in Formation neben dem Fokus
    if extra.get("jets") and basis:
        hdg = (fokus.get("track") if fokus.get("track") is not None else
               (fokus.get("_ort") or {}).get("peilung", 0)) or 0
        a_ = math.radians(hdg)
        ca, sa = math.cos(a_), math.sin(a_)
        for i, lab in enumerate(extra["jets"][:6]):
            k, seite = i // 2 + 1, (1 if i % 2 == 0 else -1)
            ox, oy = (seite * 15 * k, 11 * k) if not extra.get("begleit") else (17, 5)
            x, y = basis[0] + ox * ca - oy * sa, basis[1] + ox * sa + oy * ca
            flugzeug_kampfjet(b, x, y, hdg, 7.5, voll=True, halo=1.8)
            belegt.append((x - 9, y - 9, x + 9, y + 9))
        if extra.get("begleit"):
            x, y = basis[0] + 17 * ca - 5 * sa, basis[1] + 17 * sa + 5 * ca
            _schild(b, x, y, extra["jets"][0], "", belegt, m, militaer=True)

    _gipfel(b, m, belegt)

    def rang(a):
        return (fokus is None or a["hex"] != fokus["hex"], not a["military"], a["dist_km"] or 999)
    for a in sorted(reihen, key=rang):
        ist_f = fokus is not None and a["hex"] == fokus["hex"]
        if a["hex"] not in pos or (a["ground"] and not ist_f):
            continue
        x, y = pos[a["hex"]]
        name = a["flight"] or a["reg"] or a["hex"].upper()
        if ist_f:
            hoehe = "" if a["alt_ft"] is None else ("AM BODEN" if a["ground"] else f"{av.thousands(a['alt_ft'])} FT")
            zweite = "  ·  ".join(t for t in (hoehe, f"{round(a['gs'])} KT" if a.get("gs") else "") if t)
            if not _schild(b, x, y, name, zweite, belegt, m, fokus=True):
                _schild(b, x, y, name, zweite, belegt, m, fokus=True, erzwingen=True)
        else:
            _schild(b, x, y, name, _hoehe_kurz(a), belegt, m, militaer=a["military"])
    if tipp:
        name = fokus.get("_titel") or fokus["flight"] or fokus["reg"] or fokus["hex"].upper()
        teile = []
        if fokus.get("alt_ft"):
            teile.append(f"FL{round(fokus['alt_ft'] / 100):03d}")
        teile.append(f"{fokus['_ort']['km']:.0f} KM" if fokus.get("_ort") else f"{fokus['est_km']:.0f} KM")
        zeile = "  ·  ".join(teile)
        if not _schild(b, *tipp, name, zeile, belegt, m, fokus=True):
            _schild(b, *tipp, name, zeile, belegt, m, fokus=True, erzwingen=True)

    sperre = [_massstab(b, m)]
    ohne = sum(1 for a in ac if a["lat"] is None)
    if ohne:
        sperre.append(b.text_frei(m.x1 - 14, m.y1 - 13, f"+{ohne} OHNE POSITION", 9, "SemiBold", 0.8, anker="rs", rand=2))
    # Sonnenstand dezent unten rechts über dem Hinweis
    az, al = sonne
    txt = f"SONNE {round(az):03d}° / {round(al)}°" if al > 0 else ("DÄMMERUNG" if al > -6 else "NACHT")
    if not cfg.get("_ohne_sonne"):   # fest eingebaute Bilder (einrichtung.py): kein Zeitbezug
        sperre.append(b.text_frei(m.x1 - 14, m.y1 - (27 if ohne else 13), txt, 9, "Regular", 0.8, anker="rs", rand=2))
    _skala(b, m, sperre)
    b.linie([(box[2] - 0.5, box[1]), (box[2] - 0.5, H)], 1.4)


# ================================================================ Steckbrief rechts

def _etikett(b: Blatt, x, y, text, linie_bis=None):
    w = b.text(x, y, text.upper(), 8.6, "SemiBold", 1.4)
    if linie_bis:
        b.linie([(x + w + 6, y - 3), (linie_bis, y - 3)], 1)
    return w


def _wert(b: Blatt, x, y, text, px=18, schnitt="SemiBold", max_w=None, anker="ls"):
    while max_w and px > 10 and b.breite(text, px, schnitt) > max_w:
        px -= 0.5
    return b.text(x, y, text, px, schnitt, anker=anker)


def _gc_km(la1, lo1, la2, lo2):
    p1, p2 = math.radians(la1), math.radians(la2)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(math.radians(lo2 - lo1))
    return 6371 * math.acos(max(-1, min(1, c)))


def _bauart_text(code: str) -> str:
    return {"narrow": "Schmalrumpf, 2 Triebwerke", "wide": "Grossraum, 2 Triebwerke", "quad": "4 Triebwerke",
            "rear": "Heckmotoren", "hiwing_tp": "Hochdecker, Turboprop", "lowwing_tp": "Tiefdecker, Propeller",
            "hiwing_ga": "Hochdecker, Kolbenmotor", "heli": "Hubschrauber", "fighter": "Kampfflugzeug",
            "ballon": "Heissluftballon", "segler": "Segelflugzeug"}.get(
        silhouette.bauart(code), "")


LAENDER = {"HB": "Schweiz", "D": "Deutschland", "F": "Frankreich", "I": "Italien", "OE": "Österreich",
           "G": "Grossbritannien", "N": "USA", "EI": "Irland", "PH": "Niederlande", "OO": "Belgien",
           "LX": "Luxemburg", "EC": "Spanien", "SE": "Schweden", "OY": "Dänemark", "LN": "Norwegen",
           "OH": "Finnland", "SP": "Polen", "OK": "Tschechien", "9H": "Malta", "TC": "Türkei", "CS": "Portugal",
           "HA": "Ungarn", "YR": "Rumänien", "S5": "Slowenien", "9A": "Kroatien", "SX": "Griechenland",
           "A6": "Emirate", "A7": "Katar", "4X": "Israel", "C": "Kanada", "VH": "Australien", "M": "Isle of Man",
           "2": "Guernsey", "T7": "San Marino", "YU": "Serbien", "LZ": "Bulgarien", "ES": "Estland",
           "YL": "Lettland", "LY": "Litauen", "UR": "Ukraine", "VP": "Bermuda/Cayman"}


def _land(reg: str) -> str:
    r = (reg or "").upper()
    if "-" in r:
        return LAENDER.get(r.split("-")[0], "")
    if r.startswith("N") and r[1:2].isdigit():
        return "USA"
    return ""


def _halter(a) -> str:
    o = (a.get("owner") or "").strip()
    return {"private": "Privat", "privat": "Privat"}.get(o.lower(), o)


def _route(b: Blatt, a, y):
    rt = a.get("route")
    if not rt:
        import luftwaffe
        mil_her = "Schweizer Luftwaffe" if a["hex"].lower().startswith("4b") or av.is_swiss_military_reg(a["reg"])             else f"Militär {luftwaffe.land(a['hex']) or 'ohne Herkunft'}"
        her = _halter(a) or (mil_her if a["military"] else "")
        _etikett(b, SP0, y, "Halter" if her else "Route", SP1)
        _wert(b, SP0, y + 26, her or "nicht gemeldet", 17, "SemiBold" if her else "Regular", SP1 - SP0)
        return
    o, z = rt
    rest_txt, anteil = "", None
    if None not in (a.get("lat"), a.get("lon"), o.get("lat"), o.get("lon"), z.get("lat"), z.get("lon")):
        weg = _gc_km(o["lat"], o["lon"], a["lat"], a["lon"])
        rest = _gc_km(a["lat"], a["lon"], z["lat"], z["lon"])
        if weg + rest > 20:
            anteil = weg / (weg + rest)
            rest_txt = f"NOCH {av.thousands(rest)} KM"
    w = _etikett(b, SP0, y, "Route")
    rx = SP1
    if rest_txt:
        rx = SP1 - b.text(SP1, y, rest_txt, 8.6, "Regular", 1.0, anker="rs") - 6
    b.linie([(SP0 + w + 6, y - 3), (rx, y - 3)], 1)
    oc, zc = o["iata"] or o["icao"], z["iata"] or z["icao"]
    wo = _wert(b, SP0, y + 30, oc, 27)
    wz = b.breite(zc, 27, "SemiBold")
    _wert(b, SP1, y + 30, zc, 27, anker="rs")
    lx0, lx1, ly = SP0 + wo + 10, SP1 - wz - 10, y + 20
    px = min(lx1 - 12, max(lx0 + 12, lx0 + (lx1 - lx0) * (anteil if anteil is not None else 0.5)))
    b.linie([(lx0, ly), (px, ly)], 1.6)
    for i in range(max(0, int((lx1 - px - 11) / 4.5))):
        b.kreis(px + 11 + 4.5 * (i + 0.5), ly, 0.8)
    b.kreis(lx0, ly, 2.6)
    b.kreis(lx1, ly, 2.8, False, 1.2)
    flugzeug_oben(b, px, ly, 90, 7.5, True, halo=1.8)
    b.text(SP0, y + 45, (o["city"] or o["name"])[:20], 9.4, "Regular", 0.2)
    b.text(SP1, y + 45, (z["city"] or z["name"])[:20], 9.4, "Regular", 0.2, anker="rs")


def _kompass(b: Blatt, cx, cy, r, kurs):
    b.kreis(cx, cy, r, False, 1)
    for deg in range(0, 360, 30):
        a = math.radians(deg)
        l = 3.6 if deg % 90 == 0 else 2
        b.linie([(cx + r * math.sin(a), cy - r * math.cos(a)), (cx + (r - l) * math.sin(a), cy - (r - l) * math.cos(a))],
                1.4 if deg % 90 == 0 else 1)
    if kurs is not None:
        flugzeug_oben(b, cx, cy, kurs, r * 0.6, True, halo=0)


def _pegel(b: Blatt, x, y, rssi):
    stufe = 0 if rssi is None else max(1, min(5, int((rssi + 35) / 6) + 1))
    for i in range(5):
        h = 4 + i * 2.8
        b.rechteck((x + i * 5.4, y - h, x + i * 5.4 + 3.6, y), fuellen=i < stufe, breite=1)


def _feld(b, x, y, label, wert, zusatz="", px=20, max_w=118):
    _etikett(b, x, y, label)
    if wert:
        _wert(b, x, y + 23, wert, px, max_w=max_w)
    if zusatz:
        b.text(x, y + 36, zusatz, 9.4, "Regular", 0.2)


# ================================================================ Auswahl

BESONDERE_TYPEN = ("A388", "B748", "B744", "A124", "A225", "AN12", "C17", "C130", "C30J", "A400", "A332", "B77W",
                   "B789", "A359", "CONC", "B52", "KC35", "A310", "E3TF", "P8", "GLF", "C750")


def stumm_fliegend(a) -> bool:
    """Stummer Mode-S-Kontakt, der wirklich fliegt: Höhe gemeldet oder selbst als «in der Luft» gekennzeichnet.
    Ohne beides steht er meist am Boden (Hangar, Vorfeld) und soll die Anzeige nicht blockieren."""
    if a.get("squawk") == "7777":
        return False                                  # Prüftransponder am Boden (Radarkontrolle), kein Flugzeug
    if a.get("alt_ft") is None and ereignisse.bodentransponder(a["hex"]):
        return False                                  # hören wir seit Stunden ohne Höhe: steht im Hangar
    return bool(a.get("mode_s_only") and not a["type"] and not a["ground"]
                and (a["alt_ft"] is not None or a.get("ca") == 5))


TIEF_FT = 6000        # tief: unter etwa 6000 ft über Meer (rund 1500 m über Grund im Mittelland)
NAH_KM = 20
HOERBAR_FT = 10000
HOERBAR_KM = 30


def stufe(a) -> int:
    """Rangstufe für die Anzeige, höher zuerst:
    5 Notfall, 4 tief und nah, 3 Militär, 2 Ballon, 1 könnte man hören, 0 Linienflug und Segler."""
    if a.get("squawk") in ("7500", "7600", "7700"):
        return 5
    d = a["dist_km"] if a["dist_km"] is not None else a.get("est_km")
    alt = a["alt_ft"] if not a["ground"] else None
    art = silhouette.bauart(a["type"]) if a["type"] else ""
    if alt is not None and alt < TIEF_FT and d is not None and d <= NAH_KM and art != "segler":
        return 4
    if a["military"] or stumm_fliegend(a):
        return 3
    if art == "ballon":
        return 2
    if art != "segler" and d is not None and d <= HOERBAR_KM and (
            (alt is not None and alt < HOERBAR_FT) or art == "heli" or a.get("category") == "A7"):
        return 1
    return 0


def _punkte(a) -> float:
    """Wie interessant ein Kontakt für die Anzeige ist: zuerst die Stufe, innerhalb der Stufe tiefer und näher."""
    p = stufe(a) * 1000.0
    d = a["dist_km"] if a["dist_km"] is not None else a.get("est_km")
    if d is not None:
        p += max(0.0, 100 - d) * 2                     # je näher, desto besser
    if a["alt_ft"] is not None and not a["ground"]:
        p += max(0.0, 45000 - a["alt_ft"]) / 500       # je tiefer, desto besser (bis 90 Punkte)
    if a["military"] or stumm_fliegend(a):
        p += 60                                        # innerhalb einer Stufe geht Militär vor
    ev = ereignisse.neueste(a["hex"])
    if ev:
        p += 40                                        # eben gestartet oder gelandet
    if a["lat"] is not None and a.get("track") is not None:
        try:
            import lagebild
            if lagebild.anflug(a):
                p += 30                                # gleich in der Landung
        except Exception:
            pass
    if a["type"] and silhouette.bauart(a["type"]) == "segler":
        p -= 200                                       # Segler ganz ans Ende
    return p


def auswahl(cfg, luft) -> list:
    """Welche Kontakte die Anzeige der Reihe nach zeigt.
    - Militärmodus (Schalter): nur Militär.
    - Militär hat Vorrang (Steuerseite): ist Militär da, nur Militär.
    - Sonst die interessantesten Kontakte (höchstens adsb_auswahl, Vorgabe 6), nicht alle 40 Linienflüge."""
    mil = [a for a in luft if a["military"] or stumm_fliegend(a)]
    rang = sorted(luft, key=_punkte, reverse=True)
    try:
        import lagebild
        vb = lagebild.verbaende(luft)
        gezeigt, rest = set(), []
        for a in rang:                                 # ein Verband zählt einmal: sein bester Vertreter
            v = vb.get(a["hex"])
            if v and gezeigt & set(v["hexe"]):
                continue
            gezeigt.add(a["hex"])
            rest.append(a)
        rang = rest
    except Exception:
        pass
    if mil and (cfg.get("_mil_mode") or cfg.get("adsb_military_priority")):
        return [a for a in rang if a in mil]
    return rang[:max(1, int(cfg.get("adsb_auswahl", 6)))]


def _umbrechen(b, text, px, breite, schnitt="SemiBold"):
    zeilen, z = [], ""
    for wort in text.split():
        t = (z + " " + wort).strip()
        if b.breite(t, px, schnitt) > breite and z:
            zeilen.append(z)
            z = wort
        else:
            z = t
    return zeilen + ([z] if z else [])


def _lagebild(a, ac, cfg) -> dict:
    """Alles, was das Lagebild zum Fokus weiss: Verband, Lage-Satz, Marke über der Seitenansicht,
    Zusätze für die Karte (Formation, Begleitjet, Anflugziel)."""
    import lagebild
    out = {"verband": None, "lage": "", "marke": None, "extra": {}}
    try:
        v = lagebild.verbaende(ac).get(a["hex"])
        out["verband"] = v
        t = lagebild.taetigkeit(a, ac, cfg)
        out["lage"] = t[:1].upper() + t[1:]
        if v:
            andere = [x for x in ac if x["hex"] in v["hexe"] and x["hex"] != a["hex"]]
            stumme = [x for x in andere if x["lat"] is None]
            if a["lat"] is None and stumme:
                out["extra"]["jets"] = [lagebild.kurzname(x) for x in stumme]
        ic = lagebild.begleiter(a["hex"], ac)
        if ic and ic["jaeger"] is not None and ic["jaeger"]["lat"] is None:
            out["extra"].update(jets=[lagebild.kurzname(ic["jaeger"]).upper()], begleit=True)
        an = lagebild.anflug(a)
        ev = ereignisse.neueste(a["hex"])
        kr = lagebild.kreist(a["hex"]) if a["lat"] is not None else None
        ue = lagebild.ueberflug(a, cfg["lat"], cfg["lon"])
        if ev:
            wort = {"landung": "GELANDET", "alarmstart": "ALARMSTART"}.get(ev["art"], "GESTARTET")
            out["marke"] = (f"{wort} {ev['ort'].upper()} {time.strftime('%H:%M', time.localtime(ev['t']))}".replace("  ", " "), True)
        elif ic:
            out["marke"] = ("INTERCEPT", True)
        elif an:
            out["marke"] = (f"LANDUNG {an['name'].upper()} IN {max(1, round(an['min']))} MIN", True)
        elif kr:
            out["marke"] = (f"KREIST ÜBER {kr['ort'].upper()}"[:30], False)
        elif ue and ue["km"] < 3 and 0.3 < ue["min"] < 8 and (a.get("alt_ft") or 99999) < 12000:
            out["marke"] = (f"ÜBERFLUG IN {round(ue['min'])} MIN, {ue['km']:.1f} KM".replace(".", ","), False)
        elif a["lat"] is not None and not a["ground"]:
            o = lagebild.ort(a["lat"], a["lon"])
            if o:
                out["marke"] = (f"ÜBER {o.upper()}"[:30], False)
        if an:
            p = next(p for p in ereignisse.PLAETZE if p[0] == an["icao"])
            out["extra"]["ziel"] = (p[0], p[2], p[3])
    except Exception as e:
        print("lagebild:", e)
    return out


# ================================================================ Seite

def page(cfg: dict, slot: int):
    """Seite zeichnen; nach Ende der bürgerlichen Dämmerung (Sonne unter -6°) wird die Karte zur Nachtkarte."""
    return _nachtkarte(cfg, _page(cfg, slot), KARTE)


def _nachtkarte(cfg, img, karte):
    import relief
    if relief.sonne(cfg["lat"], cfg["lon"])[1] < -6 and not cfg.get("_kein_nachtmodus"):
        from PIL import ImageOps
        box = (karte[0], karte[1], karte[2] - 1, karte[3])
        teil = ImageOps.invert(img.crop(box).convert("L")).convert("1")
        img.paste(teil, box[:2])
    return img


def _page(cfg: dict, slot: int):
    data = sources.adsb(cfg)
    ac = data["aircraft"]
    P._mark_military(cfg, ac)
    ac.sort(key=lambda a: (not a["military"], a["lat"] is None, a["dist_km"] if a["dist_km"] is not None else 9e9))
    P._remember(ac)
    import luftwaffe
    luftwaffe.beobachten(ac)
    P.STATS.update(aircraft=len(ac), military=sum(1 for a in ac if a["military"]))
    cfg["_ac"] = ac
    b = Blatt()

    # Kopfleiste
    b.rechteck((0, 0, W, KOPF))
    links = titel(cfg)
    wl = b.text(14, 16.5, links, 9.6, "SemiBold", 1.8, "papier")
    if cfg.get("_mil_mode"):
        b.text(14 + wl + 16, 16.5, "MILITÄRMODUS", 9.6, "SemiBold", 1.8, "papier")
    else:
        try:
            import flugdienst
            fd = flugdienst.lage()
            alarm = next((e for e in ereignisse.letzte(4) if e["art"] == "alarmstart" and time.time() - e["t"] < 3600), None)
            if alarm:
                t, voll = f"LUFTPOLIZEI SEIT {time.strftime('%H:%M', time.localtime(alarm['t']))}", True
            elif fd["jets_aktiv"]:
                t, voll = ("NACHTFLUG JETS" if "Nacht" in fd["status"] else "JET-FLUGDIENST"), True
            else:
                ab = re.search(r"(?:Jets ab|Nachtflug bis) (\d\d:\d\d)", fd["status"])
                t = (f"JETS AB {ab.group(1)}" if "ab" in fd["status"] else "NACHTFLUG HEUTE") if ab else ""
                voll = False
            if t:
                tw = b.breite(t, 9.6, "SemiBold", 1.8)
                if voll:
                    b.rechteck((14 + wl + 12, 5, 14 + wl + 22 + tw, 20), ebene="papier", radius=1.5)
                    b.text(14 + wl + 17, 16.5, t, 9.6, "SemiBold", 1.8)
                else:
                    b.rechteck((14 + wl + 12, 5, 14 + wl + 22 + tw, 20), fuellen=False, breite=1, ebene="papier", radius=1.5)
                    b.text(14 + wl + 17, 16.5, t, 9.6, "SemiBold", 1.8, "papier")
        except Exception:
            pass
    qs = data.get("quellen") or []
    netz = [q for q in qs if q != "Antenne"]
    quelle = ("ANTENNE + NETZ" if netz else "NUR ANTENNE") if "Antenne" in qs else ("NUR NETZ" if netz else "KEINE QUELLE")
    rechts = f"{len(ac)} TRACKS   ·   {quelle}   ·   {datetime.now().strftime('%H:%M')}"
    w = b.text(kopf_rechts(cfg), 16.5, rechts, 9.6, "SemiBold", 1.2, "papier", anker="rs")
    # Statusfeld LIVE / STÖRUNG in einem festen Kasten (x und Breite Vielfache von 8). Das Gerät kennt den Kasten
    # (Kopfzeile X-Live) und schreibt dort selbst OFFLINE hinein, wenn es keine Verbindung mehr hat.
    lx = int((kopf_rechts(cfg) - w - LIVE_B + 6) // 8 * 8)
    live = bool(qs) and not data["error"]
    b.kreis(lx + 6, 12.6, 3, fuellen=live, breite=1.2, ebene="papier")
    b.text(lx + 14, 16.5, "LIVE" if live else "STÖRUNG", 9.6, "SemiBold", 1.8, "papier")
    cfg["_live_kasten"] = (lx, 0, LIVE_B, KOPF)

    if data["error"] or not ac:
        karte_zeichnen(b, cfg, [], None)
        _wert(b, SP0, 70, "Empfänger aus" if data["error"] else "Luftraum leer", 22)
        if data["error"]:
            b.text(SP0, 92, str(data["error"])[:40], 9.4, "Regular")
        return b.fertig()

    mil = [a for a in ac if a["military"]]
    if mil:
        P.LAST_MIL.update(time=time.time(), label=mil[0]["flight"] or mil[0]["reg"] or mil[0]["hex"].upper())
    luft = [x for x in ac if (not x["ground"] or x["military"])
            and (x["lat"] is not None or x["type"] or x.get("est_km") or x["military"])
            and not (x.get("mode_s_only") and not x["type"] and not stumm_fliegend(x))] or ac
    pool = auswahl(cfg, luft)
    takt = cfg.get("adsb_cycle_s")
    idx = int(time.time() // takt) if takt else slot
    a = pool[idx % len(pool)]

    est = luftwaffe.einschaetzen(a, ac)
    if est:
        a["_titel"] = a["flight"] or est["titel"]
        if est["schluessel"] != "GA":
            a["military"] = True
    import lagebild
    lb = _lagebild(a, ac, cfg)
    karte_zeichnen(b, cfg, ac, a, extra=lb["extra"])

    # ---- Kennung
    y = 62
    cs = a["flight"] or a["reg"] or (est["titel"] if est else a["hex"].upper())
    import leitwerk
    heck = leitwerk.kennung(a["flight"], a["reg"], a["military"])
    platz_cs = SP1 - SP0
    if heck and b.breite(cs, 36, "SemiBold") < SP1 - SP0 - 56:
        if leitwerk.zeichnen(b, (SP1 - 46, 32, SP1, 76), heck):
            platz_cs = SP1 - SP0 - 54
    _wert(b, SP0 - 1.5, y, cs, 36, "SemiBold", platz_cs)
    if a["military"]:
        tag = "MILITÄR"
        tw = b.breite(tag, 8.6, "SemiBold", 1.4)
        b.rechteck((SP0, y + 8, SP0 + tw + 10, y + 22), radius=1.5)
        b.text(SP0 + 5, y + 18.5, tag, 8.6, "SemiBold", 1.4, "papier")
        if lb["verband"]:
            sub = lb["verband"]["text"].upper()
        elif est and est.get("land"):
            sub = f"HERKUNFT {est['land'].upper()}"
        elif est and est["schluessel"] in ("F18", "F5PS", "F5F", "JET") and not _flugdienst_aktiv():
            sub = "AUSSERHALB FLUGDIENSTZEIT"
        else:
            sub = "SCHWEIZER LUFTWAFFE" if (av.is_swiss_military_reg(a["reg"]) or est) else (a.get("owner") or "").upper()
        b.text(SP0 + tw + 17, y + 18.5, sub[:24], 8.6, "SemiBold", 1.2)
    else:
        sub = a.get("airline_name") or av.airline(a["flight"])
        if not sub:
            land = _land(a["reg"])
            sub = f"Registriert in {land}" if land else ""
        sub = sub.upper()
        b.text(SP0, y + 18.5, sub[:32], 8.6, "SemiBold", 1.2)

    # ---- Route, bei Militär und Helikoptern die Lage in einem Satz
    if lb["lage"] and (a["military"] or lagebild.ist_heli(a) or not a.get("route")):
        _etikett(b, SP0, 106, "Lage", SP1)
        zeilen = _umbrechen(b, lb["lage"], 17, SP1 - SP0)
        if len(zeilen) > 1:
            zeilen = _umbrechen(b, lb["lage"], 14, SP1 - SP0)
            for i, z in enumerate(zeilen[:2]):
                b.text(SP0, 126 + i * 17, z, 14, "SemiBold")
        else:
            b.text(SP0, 132, zeilen[0], 17, "SemiBold")
    else:
        _route(b, a, 106)

    # ---- Seitenansicht
    vermutet = est is not None and est["sicher"] != "bekannt"
    if a["type"]:
        seitenansicht.zeichnen(b, (SP0, 160, SP1, 228), a["type"], a["military"])
    elif est and est["modell"]:
        seitenansicht.zeichnen(b, (SP0 + 6, 162, SP1 - 6, 228), est["modell"], est["schluessel"] not in ("GA", "FREMD"))
    elif est:
        b.text(MITTE, 198, est["name"], 12, "SemiBold", 0.4, anker="ms")
    else:
        msg = "Nur Mode S, Typ nicht gemeldet" if a.get("mode_s_only") else "Typ wird ermittelt"
        b.text(MITTE, 198, msg, 9.6, "Regular", 0.4, anker="ms")
    if lb["marke"]:
        # «GELANDET ALPNACH 14:02», «LANDUNG EMMEN IN 3 MIN», «KREIST ÜBER SARNEN», «ÜBERFLUG IN 2 MIN»
        t, voll = lb["marke"]
        tw = b.breite(t, 8.6, "SemiBold", 1.2)
        if voll:
            b.rechteck((SP0, 156, SP0 + tw + 10, 169), radius=1.5)
            b.text(SP0 + 5, 166, t, 8.6, "SemiBold", 1.2, "papier")
        else:
            b.rechteck((SP0, 156, SP0 + tw + 10, 169), fuellen=False, breite=1, radius=1.5)
            b.text(SP0 + 5, 166, t, 8.6, "SemiBold", 1.2)
    if est:
        t = "ERKANNT" if est["sicher"] == "bekannt" else "ERFASST"
        tw = b.breite(t, 8.6, "SemiBold", 1.2)
        if est["sicher"] == "bekannt":
            b.rechteck((SP1 - tw - 10, 156, SP1, 169), radius=1.5)
            b.text(SP1 - 5, 166, t, 8.6, "SemiBold", 1.2, "papier", anker="rs")
        else:
            b.rechteck((SP1 - tw - 10, 156, SP1, 169), fuellen=False, breite=1, radius=1.5)
            b.text(SP1 - 5, 166, t, 8.6, "SemiBold", 1.2, anker="rs")

    # ---- Typ und Kennzeichen
    y = 246
    typ = a.get("type_long") or av.type_name(a["type"])
    if a.get("maker") and a.get("type_long") and not typ.lower().startswith(a["maker"].split()[0].lower()):
        typ = f"{a['maker'].split()[0].title()} {typ}"
    _etikett(b, SP0, y, "Flugzeug", SP1)
    if est and not a["type"]:
        _wert(b, SP0, y + 21, est["name"], 16, "SemiBold", SP1 - SP0)
        info = est.get("flotte") or est["grund"][:1].upper() + est["grund"][1:]
        zweite = (a["reg"] + "   ·   " if a["reg"] else "") + info
        b.text(SP0, y + 36, zweite[:52], 9.4, "Regular", 0.2)
    else:
        _wert(b, SP0, y + 21, typ or "Typ unbekannt", 16, "SemiBold", SP1 - SP0)
        bauart = _bauart_text(a["type"]) if a["type"] else ""
        reg = a["reg"] or "ohne Kennzeichen"
        b.text(SP0, y + 36, reg + (f"   ·   {bauart}" if bauart else ""), 9.4, "Regular", 0.2)

    # ---- Messwerte in zwei Spalten
    c0, c1 = SP0, MITTE + 6
    y = 302
    b.linie([(SP0, y - 13), (SP1, y - 13)], 1)
    if a["alt_ft"] is not None and not a["ground"]:
        rate = a.get("baro_rate")
        z = f"{av.thousands(a['alt_ft'] * 0.3048)} m"
        streifen = None
        if a["alt_ft"] >= 20000:
            try:
                import kondensstreifen
                streifen = kondensstreifen.bei_hoehe(cfg, a["alt_ft"])
            except Exception:
                streifen = None
        if streifen:
            # wichtiger als steigt/sinkt, und beides passt nicht in die Zeile
            z += ", langer Streifen" if streifen == "lang" else ", kurzer Streifen"
        elif rate is not None and abs(rate) > 300:
            z += f", {'steigt' if rate > 0 else 'sinkt'}"
        _feld(b, c0, y, "Höhe", f"{av.thousands(a['alt_ft'])} ft", z)
    elif a["ground"]:
        _feld(b, c0, y, "Höhe", "Am Boden")
    elif est:
        _feld(b, c0, y, "Höhe", "verdeckt", "Transponder schweigt dazu")
    else:
        _feld(b, c0, y, "Höhe", "–")
    if a["gs"] is not None:
        _feld(b, c1, y, "Geschwindigkeit", f"{round(a['gs'])} kt", f"{round(a['gs'] * 1.852)} km/h")
    elif est and est.get("tempo"):
        _feld(b, c1, y, "Geschwindigkeit", f"{est['tempo']} kt", f"Einsatztempo {est['titel'].title() if est['schluessel'] != 'GA' else 'Kleinflugzeug'}")
    else:
        _feld(b, c1, y, "Geschwindigkeit", "–")

    y = 356
    tipp = schaetzung(a, cfg)
    _etikett(b, c0, y, "Richtung" if tipp and a.get("track") is None else "Kurs")
    if tipp and a.get("track") is None:
        _kompass(b, c0 + 13, y + 18, 12.5, tipp["peilung"])
        _wert(b, c0 + 32, y + 23, f"{round(tipp['peilung']):03d}°", 20)
        platz = {"LSME": "über Emmen", "LSMA": "über Alpnach", "LSMM": "über Meiringen", "LSMP": "über Payerne"}.get(tipp["platz"])
        b.text(c0 + 32, y + 36, platz or av.compass(tipp["peilung"]).upper(), 9.4, "Regular", 0.8 if not platz else 0.2)
    elif a.get("track") is not None:
        _kompass(b, c0 + 13, y + 18, 12.5, a["track"])
        _wert(b, c0 + 32, y + 23, f"{round(a['track']):03d}°", 20)
        b.text(c0 + 32, y + 36, av.compass(a["track"]).upper(), 9.4, "Regular", 0.8)
    else:
        _wert(b, c0, y + 23, "–", 20)
    if a["dist_km"] is not None:
        _feld(b, c1, y, "Entfernung", f"{a['dist_km']:.0f} km", f"Peilung {round(a['bearing']):03d}° {av.compass(a['bearing'])}")
    elif tipp:
        _feld(b, c1, y, "Entfernung", f"{tipp['km']:.0f} km", f"Peilung {round(tipp['peilung']):03d}° {av.compass(tipp['peilung'])}")
    else:
        _feld(b, c1, y, "Entfernung", "in Hörweite" if a.get("sdr") else "–")

    y = 410
    _etikett(b, c0, y, "Signal")
    if a.get("rssi") is not None:
        _pegel(b, c0, y + 22, a["rssi"])
        _wert(b, c0 + 32, y + 23, f"{a['rssi']:.0f} dB", 20)
        b.text(c0, y + 36, "eigene Antenne", 9.4, "Regular", 0.2)
    else:
        _wert(b, c0, y + 23, "Netz", 20)
        b.text(c0, y + 36, f"über {a.get('quelle', 'Netz')}", 9.4, "Regular", 0.2)
    sq = a["squawk"] or "–"
    _etikett(b, c1, y, "Squawk")
    if sq in ("7500", "7600", "7700"):
        w = b.breite(sq, 20, "SemiBold")
        b.rechteck((c1 - 3, y + 6, c1 + w + 4, y + 28), radius=2)
        b.text(c1 + 0.5, y + 23, sq, 20, "SemiBold", ebene="papier")
        b.text(c1, y + 36, {"7500": "Entführung", "7600": "Funkausfall", "7700": "Notfall"}[sq], 9.4, "SemiBold", 0.2)
    else:
        _wert(b, c1, y + 23, sq, 20)
        if sq == "7777":
            b.text(c1, y + 36, "Prüftransponder", 9.4, "SemiBold", 0.2)
        if sq == "1000":
            b.text(c1, y + 36, "Mode-S-Standard", 9.4, "Regular", 0.2)

    # ---- Fuss: Quelle, Kennung, Zähler
    b.linie([(SP0, 455), (SP1, 455)], 1)
    q = "NUR MODE S" if a.get("mode_s_only") else "EIGENE ANTENNE" if a.get("sdr") else a.get("quelle", "NETZ").upper()
    b.text(SP0, 471, f"{q}  ·  {a['hex'].upper()}", 8.6, "Regular", 0.9)
    nr = f"{(idx % len(pool)) + 1:02d} / {len(pool):02d}"
    b.text(SP1, 471, nr, 10, "SemiBold", 0.8, anker="rs")
    return b.fertig()


# ================================================================ Meldeseite: grosse Ereignisse

BAND = 98
ALARM_KARTE = (0, BAND, 500, H)


def alarm_page(cfg: dict, slot: int):
    """Grosse Meldung über die ganze Breite: Intercept, Alarmstart, Patrouille Suisse, Helikopter ganz nah,
    Jet im Tiefflug, Notfall. Ohne solches Ereignis die normale Luftlage."""
    img = _alarm_page(cfg, slot)
    if img is None:
        return page(cfg, slot)
    return _nachtkarte(cfg, img, ALARM_KARTE)


def _alarm_page(cfg: dict, slot: int):
    import lagebild
    import luftwaffe
    data = sources.adsb(cfg)
    ac = data["aircraft"]
    P._mark_military(cfg, ac)
    P._remember(ac)
    luftwaffe.beobachten(ac)
    cfg["_ac"] = ac
    al = lagebild.alarm(cfg, ac)
    if not al:
        return None
    f = al["fokus"]
    b = Blatt()

    # ---- Band
    b.rechteck((0, 0, W, BAND))
    b.text(14, 16.5, titel(cfg), 9.6, "SemiBold", 1.8, "papier")
    b.text(kopf_rechts(cfg), 16.5, f"MELDUNG   ·   {datetime.now():%H:%M}", 9.6, "SemiBold", 1.2, "papier", anker="rs")
    b.linie([(14, 25.5), (W - 14, 25.5)], 1, "papier")
    tt = al["titel"]
    px = 50
    while b.breite(tt, px, "SemiBold", 0.6) > W - 30 and px > 24:
        px -= 1
    b.text(12, 69, tt, px, "SemiBold", 0.6, "papier")
    b.text(14, 88, al["zeile"], 10.5, "SemiBold", 1.6, "papier")

    # ---- Karte
    extra = {}
    if al["art"] == "intercept" and al.get("jaeger") is not None and al["jaeger"]["lat"] is None:
        extra = {"jets": [lagebild.kurzname(al["jaeger"]).upper()], "begleit": True}
    elif al["art"] == "patrouille":
        extra = {"jets": ["" for x in al["partner"] if x["lat"] is None]} if f is not None and f["lat"] is None else {}
    est = luftwaffe.einschaetzen(f, ac) if f is not None else None
    if est and f is not None:
        f["_titel"] = f["flight"] or est["titel"]
        if est["schluessel"] != "GA":
            f["military"] = True
    if f is not None:
        an = lagebild.anflug(f)
        if an:
            p = next(p for p in ereignisse.PLAETZE if p[0] == an["icao"])
            extra["ziel"] = (p[0], p[2], p[3])
    rad = None
    if f is not None:
        d = f["dist_km"] if f.get("dist_km") is not None else (schaetzung(f, cfg) or {}).get("km")
        if d is not None:
            rad = max(20, min(100, d * 1.25 + 6))
            rad = next((r for r in (20, 35, 45, 60, 80, 100) if r >= rad), 100)
    karte_zeichnen(b, cfg, ac, f, box=ALARM_KARTE, radius_fest=rad, extra=extra)

    # ---- Rechte Spalte: wer, was, Fakten
    if f is None:
        return b.fertig()
    y = 136
    cs = lagebild.name(f) if (f.get("flight") or f.get("reg")) else (est["titel"] if est else f["hex"].upper())
    import leitwerk
    platz = SP1 - SP0
    heck = leitwerk.kennung(f["flight"], f["reg"], f["military"])
    if heck and b.breite(cs, 30, "SemiBold") < SP1 - SP0 - 56 and leitwerk.zeichnen(b, (SP1 - 42, y - 30, SP1, y + 10), heck):
        platz = SP1 - SP0 - 50
    _wert(b, SP0 - 1, y, cs, 30, "SemiBold", platz)
    typ = (est["name"] if est and not f["type"] else (f.get("type_long") or av.type_name(f["type"]) or f["type"] or ""))
    b.text(SP0, y + 17, typ.upper()[:34], 8.6, "SemiBold", 1.2)
    lage = lagebild.taetigkeit(f, ac, cfg)
    lage = lage[:1].upper() + lage[1:]
    _etikett(b, SP0, y + 44, "Lage", SP1)
    zeilen = _umbrechen(b, lage or al["zeile"].capitalize(), 14, SP1 - SP0)
    for i, z in enumerate(zeilen[:2]):
        b.text(SP0, y + 63 + i * 17, z, 14, "SemiBold")

    fakten = _alarm_fakten(al, f, ac, cfg, est)
    c = [SP0, MITTE + 6]
    y0 = 252
    b.linie([(SP0, y0 - 13), (SP1, y0 - 13)], 1)
    for i, (lab, wert, zus) in enumerate(fakten[:6]):
        _feld(b, c[i % 2], y0 + (i // 2) * 66, lab, wert, zus, px=20, max_w=124)
    b.linie([(SP0, 455), (SP1, 455)], 1)
    q = "NUR MODE S" if f.get("mode_s_only") else "EIGENE ANTENNE" if f.get("sdr") else f.get("quelle", "NETZ").upper()
    b.text(SP0, 471, f"{q}  ·  {f['hex'].upper()}", 8.6, "Regular", 0.9)
    return b.fertig()


def _alarm_fakten(al, f, ac, cfg, est) -> list:
    """Bis sechs Felder (Bezeichnung, Wert, Zusatz) passend zur Meldung."""
    import lagebild
    o = schaetzung(f, cfg)
    d = f["dist_km"] if f.get("dist_km") is not None else (o or {}).get("km")
    peil = f.get("bearing") if f.get("dist_km") is not None else (o or {}).get("peilung")
    hoehe = ("Höhe", f"{av.thousands(f['alt_ft'])} ft", f"{av.thousands(f['alt_ft'] * 0.3048)} m") \
        if f.get("alt_ft") is not None and not f["ground"] else ("Höhe", "verdeckt", "")
    tempo = ("Geschwindigkeit", f"{round(f['gs'])} kt", f"{round(f['gs'] * 1.852)} km/h") if f.get("gs") else \
        (("Geschwindigkeit", f"{est['tempo']} kt", "Einsatztempo") if est and est.get("tempo") else ("Geschwindigkeit", "–", ""))
    weg = ("Entfernung", f"{d:.0f} km" if d is not None and d >= 2 else (f"{d:.1f} km".replace(".", ",") if d is not None else "–"),
           f"Peilung {round(peil):03d}° {av.compass(peil)}" if peil is not None else "")
    kurs = ("Kurs", f"{round(f['track']):03d}°", av.compass(f["track"]).upper()) if f.get("track") is not None else ("Kurs", "–", "")
    art = al["art"]
    if art == "intercept":
        j = al.get("jaeger")
        jw = (lagebild.kurzname(j), "ohne ADS-B" if j and j["lat"] is None else "mit ADS-B") if j else ("Luftpolizei", "Transponder aus")
        ziel = (f.get("reg") or lagebild.name(f), av.type_name(f["type"]) or f["type"] or "Typ nicht gemeldet")
        return [("Ziel", ziel[0], ziel[1][:26]), ("Jäger", jw[0], jw[1]), hoehe, tempo, weg, kurs]
    if art == "alarmstart":
        e = al.get("ereignis") or {}
        try:
            import flugdienst
            st = flugdienst.lage()["status"]
        except Exception:
            st = ""
        steig = (f"{av.thousands(e['steigrate'])} ft/min" if e.get("steigrate") else "–")
        return [("Start", time.strftime("%H:%M", time.localtime(e["t"])) if e else "–", e.get("ort") or "ausserhalb Dienstzeit"),
                ("Steigrate", steig, "Alarmstart"), hoehe, weg, ("Flugdienst", "aus", st.split(": ")[-1][:24]), tempo]
    if art == "patrouille":
        v = al.get("verband") or {}
        la, lo = (f["lat"], f["lon"]) if f.get("lat") is not None else ((o["lat"], o["lon"]) if o else (None, None))
        ueber = lagebild.ort_ungefaehr(la, lo) if la is not None else ""
        if f.get("track") is None and o:
            kurs = ("Richtung", f"{round(o['peilung']):03d}°", av.compass(o["peilung"]).upper())
        return [("Maschinen", str(v.get("n", "")), v.get("typ", "")), hoehe, weg, tempo, kurs,
                ("Raum", ueber.split(" von ")[-1][:14] if ueber else "–", ueber[:26] if " von " in ueber else "")]
    if art == "heli":
        u = al.get("ueberflug") or {}
        agl = lagebild.ueber_grund(f)
        return [("Über Grund", f"{av.thousands(max(0, agl * 0.3048))} m" if agl is not None else "–",
                 f"{av.thousands(max(0, agl))} ft" if agl is not None else ""),
                ("Abstand", f"{u.get('jetzt_km', 0):.1f} km".replace(".", ","),
                 (f"nächster {u['km']:.1f} km in {max(1, round(u['min']))} min".replace(".", ",") if u.get("min", 0) > 0.4 else "jetzt am nächsten")),
                tempo, kurs, ("Kennung", f.get("reg") or lagebild.name(f), (f.get("flight") or "")[:20]), hoehe]
    return [hoehe, tempo, weg, kurs, ("Squawk", f.get("squawk") or "–", ""), ("Typ", lagebild.kurzname(f), "")]
