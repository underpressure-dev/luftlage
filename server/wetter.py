"""Wetterseite in der Gestaltung der Tracker-Seite.

Aufbau: Kopfleiste | links Temperatur gross mit Wettersymbol | rechts 24-Stunden-Verlauf
mit Regenwahrscheinlichkeit | Flugwetter (Wind, Böen, Sicht, Wolken, Taupunkt, QNH)
| drei Tage mit Symbolen | Fusszeile. Symbole sind Linienzeichnungen, keine Grafiken.
"""
from __future__ import annotations

import math
from datetime import datetime

import aviation as av
import sources
from kunst import Blatt, W, H

LINKS, RECHTS = 16, W - 16
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _deg(v) -> str:
    n = round(v)
    return f"{0 if n == 0 else n}°"


# ================================================================ Symbole

def _sonne(b, cx, cy, r, mond=False):
    if mond:
        b.kreis(cx, cy, r * 0.62, False, max(1, r * 0.09))
        b.kreis(cx + r * 0.32, cy - r * 0.22, r * 0.52, ebene="frei")
        b.kreis(cx + r * 0.32, cy - r * 0.22, r * 0.52, True, ebene="frei")
        return
    b.kreis(cx, cy, r * 0.42, False, max(1, r * 0.09))
    for k in range(8):
        a = math.radians(k * 45)
        b.linie([(cx + r * 0.60 * math.sin(a), cy - r * 0.60 * math.cos(a)),
                 (cx + r * 0.88 * math.sin(a), cy - r * 0.88 * math.cos(a))], max(1, r * 0.09))


def _wolke(b, cx, cy, r, voll=False):
    """Wolke aus drei Bögen und flacher Unterkante."""
    pts = []
    import numpy as np
    for (ox, oy, rr, a0, a1) in ((-0.55, 0.10, 0.38, 180, 300), (-0.12, -0.18, 0.50, 230, 345), (0.48, 0.02, 0.40, 270, 450)):
        for t in np.linspace(math.radians(a0), math.radians(a1), 14):
            pts.append((cx + (ox + rr * math.cos(t)) * r, cy + (oy + rr * math.sin(t)) * r))
    pts += [(cx + 0.88 * r, cy + 0.42 * r), (cx - 0.93 * r, cy + 0.42 * r)]
    b.vieleck(pts, True, ebene="frei")
    if voll:
        b.vieleck(pts, True)
    else:
        b.vieleck(pts, False, max(1, r * 0.09))


def symbol(b: Blatt, code: int, cx, cy, r, tag=True):
    """Wettersymbol nach WMO-Code."""
    lw = max(1, r * 0.09)
    if code in (0, 1):
        _sonne(b, cx, cy, r, mond=not tag)
        if code == 1:
            _wolke(b, cx + r * 0.45, cy + r * 0.45, r * 0.45)
        return
    if code == 2:
        _sonne(b, cx - r * 0.25, cy - r * 0.25, r * 0.75, mond=not tag)
        _wolke(b, cx + r * 0.18, cy + r * 0.2, r * 0.70)
        return
    if code in (45, 48):
        for k, w in enumerate((0.9, 0.7, 0.9, 0.6)):
            y = cy - r * 0.45 + k * r * 0.3
            b.linie([(cx - r * w, y), (cx + r * w * (0.8 if k % 2 else 1), y)], lw)
        return
    _wolke(b, cx, cy - r * 0.18, r * 0.85, voll=code >= 95)
    unten = cy + r * 0.30
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        n = 2 if code in (51, 61, 80) else 3
        for k in range(n):
            x = cx - r * 0.35 + k * r * (0.7 / max(1, n - 1))
            b.linie([(x, unten), (x - r * 0.12, unten + r * 0.42)], lw)
    elif code in (71, 73, 75, 77, 85, 86):
        for k in range(3):
            x = cx - r * 0.38 + k * r * 0.38
            y = unten + r * 0.25 + (k % 2) * r * 0.15
            for a in (0, 60, 120):
                t = math.radians(a)
                b.linie([(x - r * 0.1 * math.cos(t), y - r * 0.1 * math.sin(t)),
                         (x + r * 0.1 * math.cos(t), y + r * 0.1 * math.sin(t))], max(1, lw * 0.8))
    elif code >= 95:
        b.vieleck([(cx + r * 0.05, unten - r * 0.05), (cx - r * 0.20, unten + r * 0.35), (cx, unten + r * 0.35),
                   (cx - r * 0.12, unten + r * 0.70), (cx + r * 0.22, unten + r * 0.22), (cx + r * 0.02, unten + r * 0.22),
                   (cx + r * 0.18, unten - r * 0.05)])


# ================================================================ Bausteine

def _etikett(b: Blatt, x, y, text, linie_bis=None):
    w = b.text(x, y, text.upper(), 8, "SemiBold", 1.5)
    if linie_bis:
        b.linie([(x + w + 6, y - 2.8), (linie_bis, y - 2.8)], 0.34)


def _feld(b, x, y, label, wert, zusatz=""):
    _etikett(b, x, y, label)
    b.text(x, y + 22, wert, 19, "SemiBold")
    if zusatz:
        b.text(x, y + 35, zusatz, 9, "Regular", 0.2)


def _windpfeil(b, cx, cy, r, von_grad):
    """Kompassring, Pfeil zeigt wohin der Wind weht."""
    b.kreis(cx, cy, r, False, 0.6)
    for deg in range(0, 360, 45):
        a = math.radians(deg)
        l = 3 if deg % 90 == 0 else 1.8
        b.linie([(cx + r * math.sin(a), cy - r * math.cos(a)), (cx + (r - l) * math.sin(a), cy - (r - l) * math.cos(a))], 0.6)
    a = math.radians((von_grad + 180) % 360)
    sx, sy = math.sin(a), -math.cos(a)
    kx, ky = cx + sx * (r - 3), cy + sy * (r - 3)
    b.linie([(cx - sx * (r - 4), cy - sy * (r - 4)), (kx, ky)], 1.2)
    b.vieleck([(kx + sx * 2, ky + sy * 2), (kx - sx * 4 - sy * 3, ky - sy * 4 + sx * 3), (kx - sx * 4 + sy * 3, ky - sy * 4 - sx * 3)])


def _sonnenbogen(b, x0, x1, y, auf, unter, jetzt):
    """Tagbogen von Sonnenaufgang bis -untergang, Punkt für die aktuelle Zeit."""
    cx, r = (x0 + x1) / 2, (x1 - x0) / 2
    import numpy as np
    pts = [(cx - r * math.cos(t), y - r * 0.55 * math.sin(t)) for t in np.linspace(0, math.pi, 40)]
    for k in range(0, len(pts) - 1, 2):
        b.linie([pts[k], pts[k + 1]], 0.6)
    b.linie([(x0 - 4, y), (x1 + 4, y)], 0.5)
    if auf < jetzt < unter:
        f = (jetzt - auf) / (unter - auf)
        t = math.pi * f
        sx, sy = cx - r * math.cos(t), y - r * 0.55 * math.sin(t)
        b.kreis(sx, sy, 4.2, ebene="frei")
        b.kreis(sx, sy, 3.0)


# ================================================================ Seite

def page(cfg: dict, slot: int = 0):
    b = Blatt()
    w = sources.weather(cfg)
    ort = cfg.get("place_name", "")
    now = datetime.now()

    b.rechteck((0, 0, W, 26))
    b.text(LINKS, 17, f"WETTER {ort.upper()}".strip(), 9, "SemiBold", 1.6, "papier")
    b.text(RECHTS, 17, f"{TAGE[now.weekday()].upper()}   ·   {now:%d.%m.%Y}   ·   {now:%H:%M}", 9, "SemiBold", 1.1, "papier", anker="rs")
    if w["error"]:
        b.text(LINKS, 90, "Wetterdaten nicht erreichbar", 24, "SemiBold")
        b.text(LINKS, 112, w["error"][:80], 9, "Regular")
        return b.fertig()
    j = w["data"]
    cur, daily, hourly = j["current"], j["daily"], j["hourly"]
    tag = bool(cur.get("is_day", 1))

    # ---- Jetzt
    t = cur["temperature_2m"]
    b.text(LINKS - 4, 136, _deg(t), 96, "SemiBold")
    symbol(b, cur["weather_code"], 296, 86, 40, tag)
    wetter = sources.WMO.get(cur["weather_code"], "")
    b.text(LINKS, 166, wetter[:1].upper() + wetter[1:], 20, "SemiBold")
    gef = cur.get("apparent_temperature")
    b.text(LINKS, 186, f"Heute {_deg(daily['temperature_2m_min'][0])} bis {_deg(daily['temperature_2m_max'][0])}"
           + (f"   ·   gefühlt {_deg(gef)}" if gef is not None else ""), 10, "Regular", 0.2)

    # ---- 24 Stunden
    gx0, gy0, gx1, gy1 = 396, 52, RECHTS, 172
    _etikett(b, gx0, 44, "Nächste 24 Stunden", RECHTS)
    times = hourly["time"]
    start = next((i for i, s in enumerate(times) if s[:13] >= now.strftime("%Y-%m-%dT%H")), 0)
    temps = hourly["temperature_2m"][start:start + 25]
    pops = hourly["precipitation_probability"][start:start + 25]
    codes = hourly.get("weather_code", [])[start:start + 25]
    if temps:
        lo, hi = min(temps), max(temps)
        span = max(hi - lo, 3)
        step = (gx1 - gx0) / (len(temps) - 1)
        top, bot = gy0 + 26, gy1 - 34
        def yv(v): return bot - (v - lo) / span * (bot - top)
        # Regenwahrscheinlichkeit als feine Säulen am Boden
        for i, p in enumerate(pops):
            if p and p >= 5:
                h = p / 100 * 22
                x = gx0 + i * step
                b.rechteck((x - 2.2, gy1 - 12 - h, x + 2.2, gy1 - 12), fuellen=p >= 50, breite=0.5)
        # Stundenraster
        for i in range(0, len(temps), 3):
            x = gx0 + i * step
            for yy in range(int(top - 6), int(gy1 - 12), 4):
                b.kreis(x, yy, 0.35)
            hh = int(times[start + i][11:13])
            b.text(x, gy1, "JETZT" if i == 0 else f"{hh:02d}", 7.8, "Regular Condensed", 0.4, anker="ms")
        # Kurve, geglättet
        import numpy as np
        xs = np.linspace(0, len(temps) - 1, 120)
        ys = np.interp(xs, range(len(temps)), temps)
        b.linie([(gx0 + x * step, yv(v)) for x, v in zip(xs, ys)], 1.6)
        i_max, i_min = int(np.argmax(temps)), int(np.argmin(temps))
        for i, lab in ((i_max, _deg(hi)), (i_min, _deg(lo))):
            x, y = gx0 + i * step, yv(temps[i])
            b.kreis(x, y, 3.2, ebene="frei")
            b.kreis(x, y, 2.2)
            b.text_frei(min(max(x, gx0 + 12), gx1 - 12), y - 7 if i == i_max else y + 15, lab, 10, "SemiBold", anker="ms", rand=1.2)
        # Symbole alle 6 Stunden
        for i in range(3, len(temps), 6):
            if i < len(codes):
                symbol(b, codes[i], gx0 + i * step, gy0 + 8, 7.5, True)
    b.linie([(LINKS, 204), (RECHTS, 204)], 0.34)

    # ---- Flugwetter
    y = 222
    flieger = cfg.get("einheiten", "metrisch") == "luftfahrt"
    _etikett(b, LINKS, y, "Flugwetter" if flieger else "Wind und Himmel", RECHTS)
    y = 244
    wind, richt, boe = cur["wind_speed_10m"], cur["wind_direction_10m"], cur.get("wind_gusts_10m")
    _windpfeil(b, LINKS + 16, y + 18, 15, richt)
    b.text(LINKS + 40, y + 10, "WIND", 8, "SemiBold", 1.5)
    if flieger:
        b.text(LINKS + 40, y + 32, f"{round(richt):03d}° / {round(wind / 1.852)} kt", 19, "SemiBold")
        b.text(LINKS + 40, y + 45, f"{wind:.0f} km/h" + (f", Böen {boe:.0f} km/h" if boe else ""), 9, "Regular", 0.2)
    else:
        rw = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"][round(richt / 45) % 8]
        b.text(LINKS + 40, y + 32, f"{rw} {wind:.0f} km/h", 19, "SemiBold")
        b.text(LINKS + 40, y + 45, f"Böen {boe:.0f} km/h" if boe else "", 9, "Regular", 0.2)
    sicht = cur.get("visibility")
    _feld(b, 232, y + 10, "Sicht", (f"{sicht / 1000:.0f} km" if sicht and sicht >= 10000 else f"{sicht:.0f} m") if sicht is not None else "–",
          "Modellwert" if sicht is not None else "")
    wolken = cur.get("cloud_cover")
    okta = None if wolken is None else round(wolken / 12.5)
    bez = {0: "SKC", 1: "FEW", 2: "FEW", 3: "SCT", 4: "SCT", 5: "BKN", 6: "BKN", 7: "BKN", 8: "OVC"}.get(okta, "")
    if not flieger and okta is not None:
        bez = ("wolkenlos" if okta == 0 else "leicht" if okta <= 2 else "teils" if okta <= 4 else "stark" if okta <= 7 else "bedeckt")
        _feld(b, 360, y + 10, "Bewölkung", bez, f"{wolken:.0f} % des Himmels")
    else:
        _feld(b, 360, y + 10, "Bewölkung", f"{okta}/8 {bez}" if okta is not None else "–", f"{wolken:.0f} % bedeckt" if wolken is not None else "")
    tp = cur.get("dew_point_2m")
    spread = (t - tp) if tp is not None else None
    _feld(b, 500, y + 10, "Taupunkt", _deg(tp) if tp is not None else "–",
          f"Spread {spread:.0f}°, Feuchte {cur['relative_humidity_2m']:.0f} %" if spread is not None else "")
    _feld(b, 660, y + 10, "QNH" if flieger else "Luftdruck", f"{cur['pressure_msl']:.0f} hPa",
          f"{cur['pressure_msl'] * 0.02953:.2f} inHg" if flieger else "auf Meereshöhe")
    b.linie([(LINKS, 300), (RECHTS, 300)], 0.34)

    # ---- Sonne und drei Tage
    y = 318
    _etikett(b, LINKS, y, "Sonne")
    sr, ss = daily["sunrise"][0][-5:], daily["sunset"][0][-5:]
    def minuten(s): return int(s[:2]) * 60 + int(s[3:])
    _sonnenbogen(b, LINKS + 18, LINKS + 150, y + 64, minuten(sr), minuten(ss), now.hour * 60 + now.minute)
    b.text(LINKS + 6, y + 82, sr, 12, "SemiBold", anker="ls")
    b.text(LINKS + 162, y + 82, ss, 12, "SemiBold", anker="rs")
    dauer = minuten(ss) - minuten(sr)
    b.text(LINKS + 84, y + 100, f"Tageslicht {dauer // 60} h {dauer % 60:02d} min", 9, "Regular", 0.2, anker="ms")
    b.linie([(196, 312), (196, 440)], 0.34)

    for i in range(1, 4):
        x = 212 + (i - 1) * 192
        dt = datetime.strptime(daily["time"][i], "%Y-%m-%d")
        _etikett(b, x, y, TAGE[dt.weekday()])
        symbol(b, daily["weather_code"][i], x + 22, y + 44, 19, True)
        b.text(x + 54, y + 44, f"{_deg(daily['temperature_2m_max'][i])}", 24, "SemiBold")
        b.text(x + 54, y + 60, f"min {_deg(daily['temperature_2m_min'][i])}", 10, "Regular", 0.3)
        txt = sources.WMO.get(daily["weather_code"][i], "")
        b.text(x, y + 88, (txt[:1].upper() + txt[1:])[:28], 10, "Regular", 0.2)
        rain, pmax = daily["precipitation_sum"][i], (daily.get("precipitation_probability_max") or [None] * 4)[i]
        info = []
        if pmax is not None:
            info.append(f"Regen {pmax:.0f} %")
        if rain and rain >= 0.5:
            info.append(f"{rain:.0f} mm")
        if info:
            b.text(x, y + 102, "  ·  ".join(info), 9, "Regular", 0.2)
        if i < 3:
            b.linie([(x + 178, 312), (x + 178, 440)], 0.34)

    b.linie([(LINKS, 456), (RECHTS, 456)], 0.34)
    b.text(LINKS, 470, "DATEN: OPEN-METEO.COM   ·   MODELLWERTE, KEIN AMTLICHER FLUGWETTERBERICHT", 8, "Regular", 1.0)
    b.text(RECHTS, 470, f"STAND {now:%H:%M}", 8, "SemiBold", 1.4, anker="rs")
    return b.fertig()
