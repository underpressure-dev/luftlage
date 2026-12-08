"""Reliefkarte für 1-Bit-E-Paper im Stil der Schweizer Schräglichtkarten.

- Gelände: Schummerung mit Licht aus Nordwesten aus dem swisstopo-Höhenraster (250 m).
  Sonnenhänge und Ebenen bleiben weiss, nur Schattenhänge tragen Ton. Hohe Lagen bekommen
  mehr Kontrast als das Mittelland (Luftperspektive), so steht das Gebirge plastisch da.
- Ton als Streuraster (Atkinson-Fehlerverteilung), wie ein Kupferstich, nicht als Rastergitter.
- Seen: weiss, mit Uferlinie und zwei gravierten Wasserlinien parallel zum Ufer.
- Flüsse: feine glatte Linien, nach Bedeutung abgestuft.

Ergebnis wird pro Kartenausschnitt zwischengespeichert, weil die Fehlerverteilung in Python
rund eine Sekunde braucht.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HIER = os.path.dirname(os.path.abspath(__file__))
_DEM = None
_CACHE: dict = {}

FLUESSE_1 = {"Aare", "Reuss", "Rhein", "Limmat", "Linth", "Saane", "Sarine"}
# Ausserhalb der Schweiz (OpenStreetMap): grosse Flüsse kräftig, die anderen fein
FLUESSE_1 |= {"Le Rhin", "Donau", "Le Doubs", "Ill"}
FLUESSE_2_AUSSEN = {"Wutach", "Wiese", "Elz", "Dreisam", "Kinzig", "Iller", "Argen", "Schussen", "Alb", "Murg",
                    "Schlücht", "L'Allaine", "La Largue", "Largue", "La Doller", "La Thur", "La Lauch", "La Fecht",
                    "L'Ognon", "La Savoureuse", "L'Allan", "Le Dessoubre", "Bregenzer Ach", "Kander", "Möhlin",
                    "Neumagen", "Ablach", "Lauchert", "Riß"}
FLUESSE_2 = FLUESSE_2_AUSSEN | {"Kleine Emme", "Emme", "Sarner Aa", "Engelberger Aa", "Muota", "Sihl", "Thur", "Kander", "Simme",
             "Lütschine", "Wigger", "Suhre", "Lorze", "Töss", "Glatt", "Wyna", "Lonza", "Gadmerwasser", "Schächen",
             "Grosse Emme", "Lütschine", "Weisse Lütschine", "Schwarze Lütschine", "Zulg", "Ilfis", "Langete"}


def _dem():
    global _DEM
    if _DEM is None:
        for name in ("hoehen_gross.npz", "hoehen.npz"):
            p = os.path.join(HIER, "karte", name)
            if os.path.exists(p):
                with np.load(p) as f:      # Datei nicht offen halten (sonst unter Windows nicht ersetzbar)
                    f = {k: f[k] for k in ("e", "n", "z")}
                z = f["z"].astype(float)
                if np.isnan(z).any():
                    idx = ndimage.distance_transform_edt(np.isnan(z), return_distances=False, return_indices=True)
                    z = z[tuple(idx)]
                _DEM = (f["e"].astype(float), f["n"].astype(float), ndimage.gaussian_filter(z, 0.6))
                break
        else:
            _DEM = False
    return _DEM


def hoehe_bei(lat: float, lon: float) -> float | None:
    """Geländehöhe in m an einem Punkt (nächster Rasterpunkt des Höhenmodells), None ausserhalb."""
    dem = _dem()
    if not dem:
        return None
    e, n, z = dem
    E, N = _lv95(lat, lon)
    if not (min(e[0], e[-1]) <= E <= max(e[0], e[-1]) and min(n[0], n[-1]) <= N <= max(n[0], n[-1])):
        return None
    i = int(round((N - n[0]) / (n[-1] - n[0]) * (len(n) - 1)))
    j = int(round((E - e[0]) / (e[-1] - e[0]) * (len(e) - 1)))
    return float(z[i, j])


def _lv95(lat, lon):
    p = (lat * 3600 - 169028.66) / 10000
    l = (lon * 3600 - 26782.5) / 10000
    E = 2600072.37 + 211455.93 * l - 10938.51 * l * p - 0.36 * l * p ** 2 - 44.54 * l ** 3
    N = 1200147.07 + 308807.95 * p + 3745.25 * l ** 2 + 76.63 * p ** 2 - 194.56 * l ** 2 * p + 119.79 * p ** 3
    return E, N


def _wgs(a):
    y, x = (a[:, 0] - 2600000) / 1e6, (a[:, 1] - 1200000) / 1e6
    lon = (2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3) * 100 / 36
    lat = (16.9023892 + 3.238272 * x - 0.270978 * y * y - 0.002528 * x * x - 0.0447 * y * y * x - 0.0140 * x ** 3) * 100 / 36
    return lat, lon


_VEK: dict = {}
_SEE_DEM = None

# Seen, deren Umriss in VECTOR25 am Datenrand (N 1'290'000) abgeschnitten ist: der Bodensee endete
# sonst oben mit einer geraden Kante. Den Rest liefert das Höhenmodell, die Seefläche ist dort flach.
# (Startpunkt E, N in LV95, höchste Seehöhe in m, ab welcher Nordkoordinate ergänzt wird)
SEEN_AUS_DEM = [(2740000, 1280000, 397.5, 1286000), (2722000, 1284000, 397.5, 1286000)]


def _see_dem():
    """Seefläche aus dem Höhenmodell als Gleitkomma-Maske auf dem Raster, oder None."""
    global _SEE_DEM
    if _SEE_DEM is None:
        dem = _dem()
        _SEE_DEM = False
        if dem:
            e, n, z = dem
            maske = np.zeros(z.shape, bool)
            for E, N, hoch, ab in SEEN_AUS_DEM:
                i, j = int(np.argmin(abs(e - E))), int(np.argmin(abs(n - N)))
                if z[j, i] > hoch:
                    continue
                lab, _ = ndimage.label(z <= hoch)
                maske |= lab == lab[j, i]
            maske &= (n >= min(ab for *_, ab in SEEN_AUS_DEM))[:, None]
            if maske.any():
                jj, ii = np.nonzero(maske)
                _SEE_DEM = (maske.astype(float), (e[ii].min(), e[ii].max(), n[jj].min(), n[jj].max()))
    return _SEE_DEM


def _vektor(name):
    if name not in _VEK:
        out = []
        p = os.path.join(HIER, "karte", f"{name}.json")
        if os.path.exists(p):
            for el in json.load(open(p, encoding="utf-8")):
                pts = el["pts"] if isinstance(el, dict) else el
                a = np.array(pts, float)
                if a.ndim == 2 and len(a) >= 2:
                    name = (el.get("name") or "").strip() if isinstance(el, dict) else ""
                    if isinstance(el, dict) and el.get("wgs"):        # OpenStreetMap: schon [lat, lon]
                        out.append((name, a[:, 0], a[:, 1]))
                    else:
                        out.append((name, *_wgs(a)))
        _VEK[name] = out
    return _VEK[name]


def atkinson(grau: np.ndarray) -> np.ndarray:
    """Grau 0 (weiss) .. 1 (schwarz) -> Punkte (True = schwarz), Atkinson-Fehlerverteilung."""
    h, w = grau.shape
    g = np.zeros((h + 2, w + 3))
    g[:h, 1:w + 1] = grau
    out = np.zeros((h, w), bool)
    for y in range(h):
        zeile, z1, z2 = g[y], g[y + 1], g[y + 2]
        for x in range(1, w + 1):
            v = zeile[x]
            if v < 0.02:
                continue
            if v >= 0.5:
                out[y, x - 1] = True
                e = (v - 1.0) / 8
            else:
                e = v / 8
            zeile[x + 1] += e
            zeile[x + 2] += e
            z1[x - 1] += e
            z1[x] += e
            z1[x + 1] += e
            z2[x] += e
    return out


def sonne(lat: float, lon: float, t=None):
    """Sonnenstand (Azimut ab Nord im Uhrzeigersinn, Höhe), Grad. NOAA-Näherung, auf etwa 0.5° genau."""
    import time as _t
    t = _t.time() if t is None else t
    jd = t / 86400.0 + 2440587.5
    n = jd - 2451545.0
    L = math.radians((280.460 + 0.9856474 * n) % 360)
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = L + math.radians(1.915) * math.sin(g) + math.radians(0.020) * math.sin(2 * g)
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * n) % 24
    ha = math.radians(gmst * 15 + lon) - ra
    phi = math.radians(lat)
    alt = math.asin(math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(phi) - math.sin(phi) * math.cos(ha))
    return math.degrees(az) % 360, math.degrees(alt)


class Gelaende:
    """Fertige Ebenen eines Kartenausschnitts in Zielauflösung (bool-Masken, True = schwarz)."""
    def __init__(self, relief, wasser_flaeche, wasser_linien, fluesse, hoehe=None):
        self.relief, self.see, self.wasserlinien, self.fluesse = relief, wasser_flaeche, wasser_linien, fluesse
        self.hoehe = hoehe          # Geländehöhe in m je Bildpunkt


def gelaende(m, licht=None, nachtkarte=False, hoehenton=0.0) -> Gelaende | None:
    """m: Projektion mit x0, y0, x1, y1, ll(x, y), xy(lat, lon).
    licht: (Azimut, Höhe) der Sonne; None oder Sonne unter dem Horizont: klassisches Licht aus Nordwesten
    ohne Schlagschatten. Der Sonnenstand wird auf 4° gerundet, damit sich die Karte nur alle paar
    Minuten ändert (Teil-Aktualisierung) und der Zwischenspeicher greift."""
    nacht = licht is None or licht[1] < 1.0
    if nacht:
        licht = (315.0, 38.0)
    licht = (round(licht[0] / 4) * 4 % 360, max(1.0, round(licht[1] / 2) * 2))
    if not nacht and licht[1] < 14:
        # Tiefe Sonne (Winternachmittag): lange Schlagschatten körnen die ganze Karte grau.
        # Dann lieber das klassische Licht aus Nordwesten, ohne Schlagschatten.
        licht, nacht = (315.0, 38.0), True
    key = (round(m.x0), round(m.y0), round(m.x1), round(m.y1), round(m.k, 4), round(m.lat0, 4), round(m.lon0, 4),
           licht, nacht, nachtkarte, hoehenton)
    if key in _CACHE:
        return _CACHE[key]
    x0, y0 = int(m.x0), int(m.y0)
    w, h = int(m.x1) - x0, int(m.y1) - y0
    S = 3

    # ---- Seen (dreifach), damit Ufer und Wasserlinien glatt werden
    see3 = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(see3)
    for _, lat, lon in _vektor("seen"):
        px, py = m.xy(lat, lon)
        if px.max() < x0 or px.min() > x0 + w or py.max() < y0 or py.min() > y0 + h:
            continue
        if px.max() - px.min() < 1.2 and py.max() - py.min() < 1.2:
            continue
        d.polygon(list(zip(((px - x0) * S).tolist(), ((py - y0) * S).tolist())), fill=255)
    s3 = np.array(see3) > 127
    sd = _see_dem()
    if sd:
        # Ecken und Mitte des Ausschnitts in LV95: nur rechnen, wenn er den See berührt
        cx, cy = np.meshgrid(np.linspace(x0, x0 + w, 5), np.linspace(y0, y0 + h, 5))
        E, N = _lv95(*m.ll(cx, cy))
        mk, (e0, e1, n0, n1) = sd
        if E.max() > e0 and E.min() < e1 and N.max() > n0 and N.min() < n1:
            e, n, _ = _dem()
            X, Y = np.meshgrid(x0 + (np.arange(w * S) + 0.5) / S, y0 + (np.arange(h * S) + 0.5) / S)
            E, N = _lv95(*m.ll(X, Y))
            fi, fj = (E - e[0]) / (e[1] - e[0]), (N - n[0]) / (n[1] - n[0])
            dazu = ndimage.map_coordinates(mk, [fj, fi], order=1, mode="constant", cval=0.0) > 0.5
            if dazu.any():
                s3 = s3 | dazu
                see3 = Image.fromarray((s3 * 255).astype(np.uint8))
    see = np.array(see3.resize((w, h), Image.BOX)) > 100

    # Wasserlinien: Ufer und zwei Linien im Abstand 2.3 und 5 Punkte, nur in grossen Seen ganz
    dist = ndimage.distance_transform_edt(s3) / S
    aussen = ndimage.distance_transform_edt(~s3) / S
    # Wasserlinie nur in Seen, die breit genug sind (sonst wird ein kleiner See zum schwarzen Fleck)
    lab, k = ndimage.label(s3)
    breit = np.zeros(k + 1)
    if k:
        breit[1:] = ndimage.maximum(dist, lab, range(1, k + 1))
    gross = breit[lab] > 7
    linien3 = ((aussen > 0) & (aussen <= 0.5)) | (gross & (np.abs(dist - 3.2) < 0.34))
    wl = np.array(Image.fromarray((linien3 * 255).astype(np.uint8)).resize((w, h), Image.BOX)) >= 110
    # Seefläche mit feiner waagrechter Strichelung: sonst ist ein See so weiss wie die flache Ebene
    # daneben und verschwindet, sobald das Relief rundherum hell ist (tiefe Sonne, grosse Massstäbe)
    yy, xx = np.mgrid[0:h, 0:w]
    innen = ndimage.distance_transform_edt(see) >= 1.0   # auch schmale Arme (Vierwaldstättersee)
    wl = wl | (innen & (yy % 2 == 0) & ((xx + 2 * (yy // 2 % 2)) % 5 != 4))

    # ---- Flüsse
    fl3 = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(fl3)
    for name, lat, lon in _vektor("fluesse") + _vektor("fluesse_aussen"):
        stufe = 1 if name in FLUESSE_1 else 2 if name in FLUESSE_2 else 0
        if not stufe:
            continue
        px, py = m.xy(lat, lon)
        if px.max() < x0 or px.min() > x0 + w or py.max() < y0 or py.min() > y0 + h:
            continue
        d.line(list(zip(((px - x0) * S).tolist(), ((py - y0) * S).tolist())), fill=255,
               width=4 if stufe == 1 else 3, joint="curve")
    fl = (np.array(fl3.resize((w, h), Image.BOX)) >= 95) & ~see

    # ---- Schummerung und Schlagschatten
    dem = _dem()
    relief = np.zeros((h, w), bool)
    zz = None
    if dem:
        e, n, z = dem
        meter_pro_px = 1000.0 / m.k
        az, al = math.radians(licht[0]), math.radians(licht[1])
        # Rand um den Ausschnitt, damit Berge ausserhalb ihre Schatten hereinwerfen können
        rand = 0 if nacht else int(min(160, 4200 / math.tan(max(al, math.radians(4))) / meter_pro_px))
        X, Y = np.meshgrid(np.arange(x0 - rand, x0 + w + rand) + 0.5, np.arange(y0 - rand, y0 + h + rand) + 0.5)
        lat, lon = m.ll(X, Y)
        E, N = _lv95(lat, lon)
        fi, fj = (E - e[0]) / (e[1] - e[0]), (N - n[0]) / (n[1] - n[0])
        zg = ndimage.map_coordinates(z, [np.clip(fj, 0, len(n) - 1), np.clip(fi, 0, len(e) - 1)], order=3, mode="nearest")
        gy, gx = np.gradient(zg, meter_pro_px)        # gy: nach unten (Süden) positiv
        ueber = 2.3                                    # leichte Überhöhung, damit das Mittelland nicht flach wirkt
        nx, ny = -gx * ueber, gy * ueber
        laenge = np.sqrt(nx * nx + ny * ny + 1)
        al_s = max(al, math.radians(16))               # Schummerung nie mit ganz flachem Licht (sonst alles grau)
        lx, ly, lz = math.sin(az) * math.cos(al_s), math.cos(az) * math.cos(al_s), math.sin(al_s)
        hell = (nx * lx + ny * ly + lz) / laenge
        dunkel = np.clip((lz - hell) / (lz + 0.15), 0, 1) ** 0.85
        if not nacht:
            # Schlagschatten: Schritt für Schritt Richtung Sonne, liegt Gelände über dem Lichtstrahl?
            sx, sy = math.sin(az), -math.cos(az)       # Bildschirmrichtung zur Sonne
            steig = math.tan(max(al, math.radians(3))) * meter_pro_px
            schatten = np.zeros_like(zg, bool)
            H, Wd = zg.shape
            for k in range(1, rand + 1):
                dx, dy = int(round(sx * k)), int(round(sy * k))
                ziel = zg + steig * k
                a0, a1 = max(0, -dy), min(H, H - dy)
                b0, b1 = max(0, -dx), min(Wd, Wd - dx)
                schatten[a0:a1, b0:b1] |= zg[a0 + dy:a1 + dy, b0 + dx:b1 + dx] > ziel[a0:a1, b0:b1] + 25
            schatten = ndimage.binary_opening(schatten, iterations=1)
            dunkel = np.maximum(dunkel, schatten * 0.30)
        zz = zg[rand:rand + h, rand:rand + w]
        dunkel = dunkel[rand:rand + h, rand:rand + w]
        # Ausserhalb des Höhenmodells wiederholt die Interpolation nur die Randzeile (senkrechte Streifen).
        # Dort kein Relief, zum Rand hin sanft ausgeblendet.
        ausser = ((fj < 0) | (fj > len(n) - 1) | (fi < 0) | (fi > len(e) - 1))[rand:rand + h, rand:rand + w]
        blende = np.clip(ndimage.distance_transform_edt(~ausser) / 8.0, 0, 1) if ausser.any() else None
        # Angepasster Kontrast: sanftes Gelände (Schwarzwald, Jura, Voralpen) bekommt mehr Schummerung,
        # damit grosse Massstäbe nicht leer wirken; die Alpen bleiben, wie sie sind
        umgebung = ndimage.gaussian_filter(dunkel, 18)
        dunkel = dunkel * np.clip(0.22 / (umgebung + 0.06), 1.0, 2.6)
        perspektive = 0.72 + 0.28 * np.clip((zz - 500) / 2600, 0, 1)
        # Nachtkarte wird invertiert: Relief nur als feiner Mondschimmer, damit Schwarz dominiert
        dunkel = dunkel * perspektive * (0.62 if nachtkarte else 1.05 if nacht else 0.82)
        dunkel = np.where(zz > 3200, dunkel * 0.8, dunkel)   # Firn und Gletscher heller
        # weiche Sättigung: nichts wird ganz schwarz, Schatten bleiben ein feines Korn
        dunkel = 0.62 * (1 - np.exp(-2.4 * dunkel))
        # Hauch von Rauschen gegen regelmässige Muster der Fehlerverteilung
        dunkel = dunkel + (np.random.default_rng(7).random(dunkel.shape) - 0.5) * 0.10 * (dunkel > 0.03)
        if hoehenton:
            # Höhenton: feines Korn, das mit der Höhe zunimmt. Hebt Mittelgebirge (Schwarzwald, Vogesen)
            # aus der weissen Ebene, wo die Schummerung allein zu zart bleibt.
            dunkel = dunkel + hoehenton * np.clip((ndimage.gaussian_filter(zz, 3) - 300) / 700, 0, 1) ** 0.8
        dunkel[see] = 0
        dunkel[ndimage.binary_dilation(see, iterations=1)] *= 0.3
        dunkel[fl] = 0
        if blende is not None:
            dunkel = dunkel * blende
        relief = atkinson(dunkel)
    g = Gelaende(relief, see, wl, fl, zz)
    if len(_CACHE) > 12:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = g
    return g
