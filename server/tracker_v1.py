"""ADS-B-Seite: ein Kontakt gross, alle Tracks auf einer taktischen Karte.

Aufbau (800x480, 1 Bit):
  Kopfleiste schwarz | links Rufzeichen, Betreiber, Karte | rechts Route, Typ,
  Kennzeichen, Seitenansicht, Höhe/Geschwindigkeit/Status | Fusszeile.
Die Karte ist bewusst schlicht: Seen, Distanzringe, Peilungsskala am Rand,
Flugplätze, alle Tracks mit Datenschild (Rufzeichen und Flugfläche).
"""
from __future__ import annotations

import math
import time
from datetime import datetime

import numpy as np
from PIL import Image

import aviation as av
import karte
import render as r
import silhouette
import sources
from render import BLACK, WHITE, H, W

import pages as P   # Spuren, Militär-Markierung, Status

MAP = (16, 104, 376, 440)
_seen_glatt = None


# ---------------------------------------------------------------- Karte

def _plane_top(d, x, y, hdg, s, filled):
    """Flugzeug von oben, Nase in Flugrichtung."""
    shape = [(0, -1), (0.13, -0.55), (0.13, -0.15), (1.0, 0.18), (1.0, 0.32), (0.13, 0.20), (0.10, 0.62),
             (0.42, 0.85), (0.42, 0.98), (0, 0.90)]
    pts = shape + [(-px, py) for px, py in reversed(shape[1:-1])]
    a = math.radians(hdg or 0)
    ca, sa = math.cos(a), math.sin(a)
    poly = [(x + s * (px * ca - py * sa), y + s * (px * sa + py * ca)) for px, py in pts]
    d.polygon(poly, fill=BLACK if filled else WHITE, outline=BLACK)


_SEEN = None


def _seen_laden():
    """Seeumrisse (swisstopo/BAFU VECTOR25) einmal laden und nach WGS84 umrechnen."""
    global _SEEN
    if _SEEN is None:
        import json, os
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "karte", "seen.json")
        _SEEN = []
        if os.path.exists(pfad):
            for ring in json.load(open(pfad)):
                a = np.array(ring, float)
                y, x = (a[:, 0] - 2600000) / 1e6, (a[:, 1] - 1200000) / 1e6   # swisstopo-Näherung LV95 -> WGS84
                lon = (2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3) * 100 / 36
                lat = (16.9023892 + 3.238272 * x - 0.270978 * y * y - 0.002528 * x * x
                       - 0.0447 * y * y * x - 0.0140 * x ** 3) * 100 / 36
                _SEEN.append((lat, lon))
    return _SEEN


def _seen(d, box, m):
    """Seen: Ufer als feine Linie, Wasserfläche fein gepunktet (wirkt auf dem Panel hellgrau)."""
    from PIL import ImageDraw
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = x1 - x0, y1 - y0
    maske = Image.new("1", (w, h), 0)
    md = ImageDraw.Draw(maske)
    ufer = []
    for lat, lon in _seen_laden():
        px = m.cx + (lon - m.lon0) * m.kx * m.k - x0
        py = m.cy - (lat - m.lat0) * 110.57 * m.k - y0
        if px.max() < 0 or px.min() > w or py.max() < 0 or py.min() > h:
            continue
        if (px.max() - px.min()) < 2 and (py.max() - py.min()) < 2:
            continue
        pts = list(zip(px.tolist(), py.tolist()))
        md.polygon(pts, fill=1)
        ufer.append(pts)
    a = np.array(maske, bool)
    yy, xx = np.mgrid[0:h, 0:w]
    linien = Image.new("1", (w, h), 0)     # Ufer auf eigener Ebene, damit nichts über den Kartenrand ragt
    ld = ImageDraw.Draw(linien)
    for pts in ufer:
        ld.line(pts + [pts[0]], fill=1, width=1)
    raster = (a & (xx % 2 == 0) & (yy % 2 == 0)) | np.array(linien, bool)
    d.bitmap((x0, y0), Image.fromarray((raster * 255).astype(np.uint8)).convert("1"), fill=BLACK)


def _skala(d, box, m):
    """Peilungsskala am Kartenrand: Striche alle 10°, länger alle 30°, Beschriftung alle 90°."""
    x0, y0, x1, y1 = box
    f = r.font(10)
    for deg in range(0, 360, 10):
        a = math.radians(deg)
        dx, dy = math.sin(a), -math.cos(a)
        tx = ((x1 - 2 - m.cx) / dx) if dx > 1e-9 else ((x0 + 2 - m.cx) / dx) if dx < -1e-9 else 1e9
        ty = ((y1 - 2 - m.cy) / dy) if dy > 1e-9 else ((y0 + 2 - m.cy) / dy) if dy < -1e-9 else 1e9
        t = min(tx, ty)
        ex, ey = m.cx + dx * t, m.cy + dy * t
        ln = 9 if deg % 90 == 0 else 6 if deg % 30 == 0 else 3
        d.line((ex, ey, ex - dx * ln, ey - dy * ln), fill=BLACK, width=2 if deg % 90 == 0 else 1)
        if deg % 90 == 0:
            lab = {0: "N", 90: "E", 180: "S", 270: "W"}[deg]
            tw = r.text_w(d, lab, f)
            lx, ly = ex - dx * 18 - tw / 2, ey - dy * 18 - 6
            d.text((lx, ly), lab, font=f, fill=BLACK)


def _schild(d, x, y, lines, belegt, box, fett=False):
    """Datenschild neben einem Track; sucht eine freie Ecke."""
    f = r.font(11, "bold" if fett else "regular")
    w = max(r.text_w(d, s, f) for s in lines) + 4
    h = 12 * len(lines) + 2
    for ox, oy in ((9, -h - 3), (9, 4), (-w - 9, -h - 3), (-w - 9, 4)):
        rx, ry = x + ox, y + oy
        rect = (rx, ry, rx + w, ry + h)
        if rect[0] < box[0] + 3 or rect[2] > box[2] - 3 or rect[1] < box[1] + 3 or rect[3] > box[3] - 3:
            continue
        if any(not (rect[2] < q[0] or rect[0] > q[2] or rect[3] < q[1] or rect[1] > q[3]) for q in belegt):
            continue
        belegt.append(rect)
        d.rectangle(rect, fill=WHITE)
        d.line((x + (3 if ox > 0 else -3), y + (-3 if oy < 0 else 3), rx + (0 if ox > 0 else w), ry + (h if oy < 0 else 0)), fill=BLACK)
        for k, s in enumerate(lines):
            d.text((rx + 2, ry + 12 * k), s, font=f, fill=BLACK)
        return True
    return False


def _fl(a) -> str:
    if a["ground"]:
        return "GND"
    if a["alt_ft"] is None:
        return ""
    return f"{round(a['alt_ft'] / 100):03d}"


def karte_zeichnen(d, cfg, ac, focus):
    box = MAP
    radius = cfg.get("map_radius_km", 40)
    if focus is not None and focus.get("dist_km"):
        radius = max(radius, focus["dist_km"] * 1.2)
    elif focus is not None and focus.get("est_km"):
        radius = min(80, max(radius, focus["est_max_km"] * 1.05))
    m = P._Map(box, cfg["lat"], cfg["lon"], radius)
    _seen(d, box, m)
    # Distanzringe, fein gepunktet
    f = r.font(10)
    for km in (10, 25, 50, 75):
        if km * m.k > min(box[2] - box[0], box[3] - box[1]) * 0.72:
            continue
        rad = km * m.k
        n = int(2 * math.pi * rad / 4)
        for i in range(n):
            a = 2 * math.pi * i / n
            px, py = m.cx + rad * math.sin(a), m.cy - rad * math.cos(a)
            if box[0] + 2 < px < box[2] - 2 and box[1] + 2 < py < box[3] - 2:
                d.point((px, py), fill=BLACK)
        lab = f"{km}"
        d.rectangle((m.cx + rad * 0.707 + 1, m.cy - rad * 0.707 - 6, m.cx + rad * 0.707 + 3 + r.text_w(d, lab, f), m.cy - rad * 0.707 + 6), fill=WHITE)
        d.text((m.cx + rad * 0.707 + 2, m.cy - rad * 0.707 - 6), lab, font=f, fill=BLACK)
    _skala(d, box, m)
    # Flugplätze
    belegt = []
    for icao, _, la, lo in av.AIRFIELDS:
        x, y = m.xy(la, lo)
        if m.inside(x, y):
            d.ellipse((x - 3, y - 3, x + 3, y + 3), outline=BLACK, fill=WHITE)
            d.point((x, y), fill=BLACK)
            d.text((x + 5, y + 1), icao, font=f, fill=BLACK)
            belegt.append((x + 4, y, x + 6 + r.text_w(d, icao, f), y + 12))
    # Eigener Standort
    d.line((m.cx - 5, m.cy, m.cx + 5, m.cy), fill=BLACK)
    d.line((m.cx, m.cy - 5, m.cx, m.cy + 5), fill=BLACK)
    # Kontakt ohne Position: Entfernungsring aus der Signalstärke
    if focus is not None and focus.get("dist_km") is None and focus.get("est_km"):
        for km, wd in ((focus["est_min_km"], 1), (focus["est_max_km"], 1)):
            r.dashed_circle(d, m.cx, m.cy, km * m.k, 3, 5)
        rad = focus["est_km"] * m.k
        d.ellipse((m.cx - rad, m.cy - rad, m.cx + rad, m.cy + rad), outline=BLACK, width=2)
    # Tracks: zuerst alle anderen, dann der hervorgehobene obenauf
    order = [a for a in ac if a["lat"] is not None and (focus is None or a["hex"] != focus["hex"])]
    if focus is not None and focus["lat"] is not None:
        order.append(focus)
    pos = {}
    for a in order:
        x, y = m.xy(a["lat"], a["lon"])
        if not m.inside(x, y):
            continue
        pos[a["hex"]] = (x, y)
        if a.get("gs") and a.get("track") is not None:   # Geschwindigkeitsvektor: Weg in 1 Minute
            L = a["gs"] * 1.852 / 60 * m.k
            t = math.radians(a["track"])
            ex, ey = x + L * math.sin(t), y - L * math.cos(t)
            k = 1.0   # am Kartenrand abschneiden
            for lim, v0, dv in ((box[0] + 2, x, ex - x), (box[2] - 2, x, ex - x), (box[1] + 2, y, ey - y), (box[3] - 2, y, ey - y)):
                if dv and 0 < (lim - v0) / dv < k:
                    k = (lim - v0) / dv
            d.line((x, y, x + (ex - x) * k, y + (ey - y) * k), fill=BLACK)
        is_f = focus is not None and a["hex"] == focus["hex"]
        if is_f:
            for _, la, lo in list(P._trails.get(a["hex"], []))[:-1]:
                px, py = m.xy(la, lo)
                if m.inside(px, py):
                    d.ellipse((px - 1, py - 1, px + 1, py + 1), fill=BLACK)
            d.ellipse((x - 13, y - 13, x + 13, y + 13), outline=BLACK, width=2)
        _plane_top(d, x, y, a["track"], 8 if is_f else 5.5, filled=a["military"] or is_f)
    # Datenschilder: hervorgehobener zuerst, dann Militär, dann nach Nähe
    for a in sorted(order, key=lambda a: (focus is None or a["hex"] != focus["hex"], not a["military"], a["dist_km"] or 999)):
        if a["hex"] not in pos or (a["ground"] and a is not focus):
            continue
        x, y = pos[a["hex"]]
        name = a["flight"] or a["reg"] or a["hex"].upper()
        _schild(d, x, y, [f"{name} {_fl(a)}".strip()], belegt, box, fett=focus is not None and a["hex"] == focus["hex"])
    ohne = sum(1 for a in ac if a["lat"] is None)
    if ohne:
        s = f"+{ohne} OHNE POSITION"
        d.rectangle((box[0] + 4, box[3] - 17, box[0] + 10 + r.text_w(d, s, f), box[3] - 4), fill=WHITE)
        d.text((box[0] + 7, box[3] - 16), s, font=f, fill=BLACK)
    d.rounded_rectangle(box, radius=8, outline=BLACK, width=1)


# ---------------------------------------------------------------- Seite

def _label(d, x, y, s):
    d.text((x, y), s.upper(), font=r.font(11), fill=BLACK)


def _wert(d, x, y, s, size=20, max_w=None):
    f = r.font(size, "bold")
    while max_w and size > 12 and r.text_w(d, s, f) > max_w:
        size -= 1
        f = r.font(size, "bold")
    d.text((x, y), s, font=f, fill=BLACK)


def _flug_glyph(d, x, y):
    _plane_top(d, x, y, 90, 6, True)


def page(cfg: dict, slot: int) -> Image.Image:
    data = sources.adsb(cfg)
    ac = data["aircraft"]
    P._mark_military(cfg, ac)
    ac.sort(key=lambda a: (not a["military"], a["lat"] is None, a["dist_km"] if a["dist_km"] is not None else 9e9))
    P._remember(ac)
    P.STATS.update(aircraft=len(ac), military=sum(1 for a in ac if a["military"]))
    img, d = r.canvas()

    # Kopfleiste
    d.rectangle((0, 0, W, 24), fill=BLACK)
    fk = r.font(12)
    left = f"LUFTRAUM {cfg.get('place_name', '').upper()}".strip()
    if cfg.get("_mil_mode"):
        left += "  ·  MILITÄRMODUS"
    src = {"local": "EIGENE ANTENNE", "adsblol": "ADSB.LOL", "mix": "ANTENNE + ADSB.LOL"}.get(data["source"], data["source"].upper())
    right = f"LIVE ADS-B  ·  {len(ac)} TRACKS  ·  {src}"
    d.text((16, 5), left, font=fk, fill=WHITE)
    d.text((W - 16 - r.text_w(d, right, fk), 5), right, font=fk, fill=WHITE)

    if data["error"] or not ac:
        karte_zeichnen(d, cfg, [], None)
        _wert(d, 400, 60, "Empfänger nicht erreichbar" if data["error"] else "Kein Flugzeug in Reichweite", 22)
        if data["error"]:
            d.multiline_text((400, 96), P._wrap(data["error"], 40), font=r.font(13), fill=BLACK)
        return img

    mil = [a for a in ac if a["military"]]
    if mil:
        P.LAST_MIL.update(time=time.time(), label=mil[0]["flight"] or mil[0]["reg"] or mil[0]["hex"].upper())
    luft = [x for x in ac if not x["ground"] or x["military"]] or ac
    pool = mil if (cfg.get("_mil_mode") and mil) else luft
    takt = cfg.get("adsb_cycle_s")
    idx = int(time.time() // takt) if takt else slot
    a = pool[idx % len(pool)]

    # Links: Rufzeichen und Betreiber
    cs = a["flight"] or a["reg"] or a["hex"].upper()
    _wert(d, 16, 28, cs, 44, 360)
    if a["military"]:
        tag = "MILITÄR"
        tf = r.font(12, "bold")
        d.rectangle((16, 80, 28 + r.text_w(d, tag, tf), 96), fill=BLACK)
        d.text((22, 81), tag, font=tf, fill=WHITE)
        sub = "SCHWEIZER LUFTWAFFE" if av.is_swiss_military_reg(a["reg"]) else (a.get("owner") or "").upper()
        d.text((40 + r.text_w(d, tag, tf), 82), sub[:34], font=r.font(12), fill=BLACK)
    else:
        sub = a.get("airline_name") or av.airline(a["flight"]) or a.get("owner") or ""
        d.text((17, 82), sub.upper()[:44], font=r.font(12), fill=BLACK)
    karte_zeichnen(d, cfg, ac, a)

    # Rechts: Route
    x, xr = 400, W - 16
    rt = a.get("route")
    lab = "Route" if rt else "Halter"
    _label(d, x, 30, lab)
    d.line((x + r.text_w(d, lab.upper(), r.font(11)) + 8, 37, xr, 37), fill=BLACK)
    if rt:
        o, z = rt
        oc, zc = o["iata"] or o["icao"], z["iata"] or z["icao"]
        fo = r.font(34, "bold")
        d.text((x, 42), oc, font=fo, fill=BLACK)
        d.text((xr - r.text_w(d, zc, fo), 42), zc, font=fo, fill=BLACK)
        lx0, lx1 = x + r.text_w(d, oc, fo) + 12, xr - r.text_w(d, zc, fo) - 12
        d.line((lx0, 64, lx1, 64), fill=BLACK)
        d.ellipse((lx0 - 2, 62, lx0 + 2, 66), fill=BLACK)
        d.ellipse((lx1 - 2, 62, lx1 + 2, 66), outline=BLACK, fill=WHITE)
        _flug_glyph(d, (lx0 + lx1) / 2, 64)
        fs = r.font(12)
        d.text((x, 84), o["city"][:24], font=fs, fill=BLACK)
        d.text((xr - r.text_w(d, z["city"][:24], fs), 84), z["city"][:24], font=fs, fill=BLACK)
    else:
        her = a.get("owner") or ("Schweizer Luftwaffe" if a["military"] else "keine Route gemeldet")
        _wert(d, x, 46, her, 22, xr - x)
    d.line((x, 106, xr, 106), fill=BLACK)

    # Typ und Kennzeichen
    typ = a.get("type_long") or av.type_name(a["type"])
    if a.get("maker") and a.get("type_long") and not typ.lower().startswith(a["maker"].split()[0].lower()):
        typ = f"{a['maker'].split()[0]} {typ}"
    _label(d, x, 112, "Flugzeug")
    _wert(d, x, 126, typ, 20, 250)
    _label(d, x + 268, 112, "Kennzeichen")
    _wert(d, x + 268, 126, a["reg"] or "unbekannt", 20, xr - x - 268)

    # Seitenansicht
    if a["type"]:
        sil = silhouette.zeichnen(a["type"], 384, 130, a["military"])
        d.bitmap((x, 160), sil.point(lambda v: 255 - v).convert("1"), fill=BLACK)
    else:   # nichts erfinden: ohne Typ keine Seitenansicht
        msg = "Typ wird ermittelt" if not a.get("mode_s_only") else "Nur Mode S, Typ nicht gemeldet"
        fm = r.font(14)
        d.text((x + 192 - r.text_w(d, msg, fm) / 2, 222), msg, font=fm, fill=BLACK)
    d.line((x, 300, xr, 300), fill=BLACK)

    # Höhe, Geschwindigkeit, Status
    y = 306
    _label(d, x, y, "Höhe")
    if a["alt_ft"] is not None and not a["ground"]:
        _wert(d, x, y + 14, f"{av.thousands(a['alt_ft'])} ft", 22)
        d.text((x, y + 42), f"{av.thousands(a['alt_ft'] * 0.3048)} m", font=r.font(12), fill=BLACK)
    _label(d, x + 136, y, "Geschwindigkeit")
    if a["gs"] is not None:
        _wert(d, x + 136, y + 14, f"{round(a['gs'])} kt", 22)
        d.text((x + 136, y + 42), f"{round(a['gs'] * 1.852)} km/h", font=r.font(12), fill=BLACK)
    _label(d, x + 268, y, "Status")
    _wert(d, x + 268, y + 14, P._status(a) or "–", 22, xr - x - 268)
    d.line((x, 370, xr, 370), fill=BLACK)
    y = 376
    _label(d, x, y, "Entfernung")
    if a["dist_km"] is not None:
        _wert(d, x, y + 14, f"{a['dist_km']:.0f} km {av.compass(a['bearing'])}", 22)
    elif a.get("est_km"):
        _wert(d, x, y + 14, f"ca. {a['est_min_km']:.0f}–{a['est_max_km']:.0f} km", 22)
    else:
        _wert(d, x, y + 14, "in Hörweite" if a.get("sdr") else "–", 22)
    _label(d, x + 136 + 132, y, "Squawk")
    _wert(d, x + 268, y + 14, a["squawk"] or "–", 22)
    _label(d, x + 136, y, "Signal")
    if a.get("rssi") is not None:
        _wert(d, x + 136, y + 14, f"{a['rssi']:.0f} dBFS", 22)
    else:
        _wert(d, x + 136, y + 14, "Netz", 22)

    # Fusszeile
    d.line((16, H - 28, W - 16, H - 28), fill=BLACK)
    fz = r.font(12)
    quelle = "EIGENE ANTENNE" if a.get("sdr") else "ADSB.LOL"
    if a.get("mode_s_only"):
        quelle += "  ·  NUR MODE S"
    left = f"{quelle}  ·  SIGNAL VOR {a.get('seen') or 0:.0f} S  ·  ICAO {a['hex'].upper()}  ·  {datetime.now().strftime('%H:%M')}"
    d.text((16, H - 21), left, font=fz, fill=BLACK)
    nr = f"{(idx % len(pool)) + 1:02d} / {len(pool):02d}"
    d.text((W - 16 - r.text_w(d, nr, fz), H - 21), nr, font=fz, fill=BLACK)
    return img
