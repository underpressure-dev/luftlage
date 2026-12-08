"""Seiten für das Display. Jede Seite bekommt Konfiguration und Daten und
liefert ein 800x480-Bild in Schwarz-Weiss."""
from __future__ import annotations

import math
import time


def _deg(v) -> str:
    n = round(v)
    return f"{0 if n == 0 else n}°"


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]
from collections import defaultdict, deque
from datetime import datetime

from PIL import Image

import aviation as av
import karte
import render as r
import sources
from render import BLACK, WHITE, H, W

# Spuren der Flugzeuge (letzte 10 Minuten), nur im Speicher
_trails: dict[str, deque] = defaultdict(lambda: deque(maxlen=60))
LAST_MIL = {"time": 0.0, "label": ""}  # zuletzt gesehenes Militärflugzeug
STATS = {"aircraft": 0, "military": 0}  # für die Konsole (LED)


def _remember(aircraft: list[dict]) -> None:
    now = time.time()
    for a in aircraft:
        if a["lat"] is None:
            continue
        t = _trails[a["hex"]]
        if not t or (t[-1][1], t[-1][2]) != (a["lat"], a["lon"]):
            t.append((now, a["lat"], a["lon"]))
    for k in list(_trails):
        while _trails[k] and now - _trails[k][0][0] > 600:
            _trails[k].popleft()
        if not _trails[k]:
            del _trails[k]


def _mark_military(cfg: dict, aircraft: list[dict]) -> None:
    for a in aircraft:
        if av.is_swiss_military_reg(a["reg"]):
            a["military"] = True


def _status(a: dict) -> str:
    if a["ground"]:
        return "AM BODEN"
    rate = a.get("baro_rate")
    if rate is None:
        return ""
    if rate > 300:
        return "STEIGT"
    if rate < -300:
        return "SINKT"
    return "REISEFLUG"


# ---------------------------------------------------------------- Karte

class _Map:
    def __init__(self, box, lat0, lon0, radius_km):
        self.x0, self.y0, self.x1, self.y1 = box
        self.cx, self.cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        half = min(self.x1 - self.x0, self.y1 - self.y0) / 2 - 6
        self.k = half / radius_km  # Pixel pro km
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111.32 * math.cos(math.radians(lat0))

    def xy(self, lat, lon):
        return (self.cx + (lon - self.lon0) * self.kx * self.k,
                self.cy - (lat - self.lat0) * 110.57 * self.k)

    def inside(self, x, y):
        return self.x0 + 2 < x < self.x1 - 2 and self.y0 + 2 < y < self.y1 - 2


def _plane(d, x, y, heading, size, filled=True):
    """Flugzeugsymbol als Pfeilspitze in Flugrichtung."""
    h = math.radians(heading or 0)
    pts = []
    for ang, rad in ((0, size), (140, size * 0.8), (180, size * 0.3), (220, size * 0.8)):
        a = h + math.radians(ang)
        pts.append((x + rad * math.sin(a), y - rad * math.cos(a)))
    d.polygon(pts, fill=BLACK if filled else WHITE, outline=BLACK)


def _draw_map(d, box, cfg, aircraft, focus=None):
    x0, y0, x1, y1 = box
    radius = cfg.get("map_radius_km", 40)
    if focus is not None and focus.get("dist_km"):
        radius = max(radius, focus["dist_km"] * 1.15)
    elif focus is not None and focus.get("est_km"):
        radius = min(80, max(radius, focus["est_km"] * 1.25))
    m = _Map(box, cfg["lat"], cfg["lon"], radius)
    karte.zeichnen(d, box, m.cx, m.cy, m.k, cfg["lat"], cfg["lon"])
    d.rectangle(box, outline=BLACK, width=2)
    f = r.font(12)
    # Distanzringe
    for km in [k for k in cfg.get("map_rings_km", [10, 25]) if k < radius] + ([50] if radius > 60 else []):
        rad = km * m.k
        r.dashed_circle(d, m.cx, m.cy, rad)
        d.text((m.cx + 3, m.cy - rad - 14), f"{km} km", font=f, fill=BLACK)
    # Kontakt ohne Position: geschätzte Entfernung als Ring (Richtung unbekannt)
    if focus is not None and focus.get("dist_km") is None and focus.get("est_km"):
        for km, w in ((focus["est_min_km"], 1), (focus["est_km"], 3), (focus["est_max_km"], 1)):
            rad = km * m.k
            n = max(24, int(rad / 3))
            for i in range(0, n, 2 if w == 3 else 3):
                a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
                d.line((m.cx + rad * math.sin(a0), m.cy - rad * math.cos(a0),
                        m.cx + rad * math.sin(a1), m.cy - rad * math.cos(a1)), fill=BLACK, width=w)
        lab = f"? ca. {focus['est_km']:.0f} km"
        rad = focus["est_km"] * m.k
        tw = r.text_w(d, lab, r.font(14, "bold"))
        tx, ty = m.cx - tw / 2, max(y0 + 4, m.cy - rad - 22)
        d.rectangle((tx - 3, ty, tx + tw + 3, ty + 18), fill=WHITE)
        d.text((tx, ty), lab, font=r.font(14, "bold"), fill=BLACK)
    # Standort
    d.line((m.cx - 6, m.cy, m.cx + 6, m.cy), fill=BLACK, width=2)
    d.line((m.cx, m.cy - 6, m.cx, m.cy + 6), fill=BLACK, width=2)
    # Flugplätze
    for icao, name, lat, lon in av.AIRFIELDS:
        x, y = m.xy(lat, lon)
        if m.inside(x, y):
            d.rectangle((x - 3, y - 3, x + 3, y + 3), outline=BLACK)
            d.text((x + 6, y - 7), icao, font=f, fill=BLACK)
    # Nordpfeil
    d.text((x1 - 18, y0 + 6), "N", font=r.font(14, "bold"), fill=BLACK)
    d.line((x1 - 13, y0 + 24, x1 - 13, y0 + 38), fill=BLACK, width=2)
    # Flugzeuge
    for a in aircraft:
        if a["lat"] is None:
            continue
        x, y = m.xy(a["lat"], a["lon"])
        if not m.inside(x, y):
            continue
        is_focus = focus is not None and a["hex"] == focus["hex"]
        if is_focus:
            trail = [m.xy(la, lo) for _, la, lo in _trails.get(a["hex"], [])]
            trail = [p for p in trail if m.inside(*p)]
            for p in trail[:-1]:
                d.ellipse((p[0] - 1, p[1] - 1, p[0] + 1, p[1] + 1), fill=BLACK)
            _plane(d, x, y, a["track"], 11)
            d.ellipse((x - 16, y - 16, x + 16, y + 16), outline=BLACK, width=2)
        else:
            _plane(d, x, y, a["track"], 6, filled=a["military"])


# ---------------------------------------------------------------- Seiten

def _adsb_top(d, cfg, data, n):
    left = cfg.get("place_name", "Luftraum").upper()
    if cfg.get("_mil_mode"):
        left += "  ·  MILITÄRMODUS"
    src = {"local": "EIGENE ANTENNE", "adsblol": "NETZ", "mix": "ANTENNE + NETZ"}.get(data["source"], data["source"].upper())
    right = f"LIVE ADS-B  ·  {n} FLUGZEUGE  ·  {src}"
    f = r.font(15)
    d.text((16, 12), left, font=f, fill=BLACK)
    d.text((W - 16 - r.text_w(d, right, f), 12), right, font=f, fill=BLACK)
    d.line((16, 34, W - 16, 34), fill=BLACK, width=1)


def _footer_line(d, left, right):
    f = r.font(15)
    d.line((16, H - 34, W - 16, H - 34), fill=BLACK, width=1)
    d.text((16, H - 26), left, font=f, fill=BLACK)
    d.text((W - 16 - r.text_w(d, right, f), H - 26), right, font=f, fill=BLACK)


def _field(d, x, y, label, value, size=28, max_w=W - 16):
    d.text((x, y), label, font=r.font(13), fill=BLACK)
    while size > 14 and r.text_w(d, value, r.font(size, "bold")) > max_w - x:
        size -= 2
    d.text((x, y + 16), value, font=r.font(size, "bold"), fill=BLACK)


def page_adsb(cfg: dict, slot: int) -> Image.Image:
    data = sources.adsb(cfg)
    ac = data["aircraft"]
    _mark_military(cfg, ac)
    ac.sort(key=lambda a: (not a["military"], a["dist_km"] if a["dist_km"] is not None else 9e9))
    _remember(ac)
    STATS.update(aircraft=len(ac), military=sum(1 for a in ac if a["military"]))
    img, d = r.canvas()
    _adsb_top(d, cfg, data, len(ac))

    if data["error"] or not ac:
        msg = "Empfänger nicht erreichbar" if data["error"] else "Kein Flugzeug in Reichweite"
        _draw_map(d, (16, 48, 476, H - 46), cfg, [])
        d.text((496, 80), msg, font=r.font(26, "bold"), fill=BLACK)
        if data["error"]:
            d.multiline_text((496, 124), _wrap(data["error"], 32), font=r.font(14), fill=BLACK)
        _footer_line(d, "LIVE ADS-B", datetime.now().strftime("%H:%M"))
        return img

    # Militär immer zuerst; ist eines da, bleibt die Anzeige darauf, wenn so eingestellt
    mil = [a for a in ac if a["military"]]
    if mil:
        LAST_MIL.update(time=time.time(), label=mil[0]["flight"] or mil[0]["reg"] or mil[0]["hex"].upper())
    if cfg.get("_mil_mode"):
        if not mil:
            _draw_map(d, (16, 48, 476, H - 46), cfg, ac)
            d.text((496, 70), "Kein Militär", font=r.font(30, "bold"), fill=BLACK)
            d.text((496, 108), "in Reichweite", font=r.font(30, "bold"), fill=BLACK)
            if LAST_MIL["time"]:
                ago = int((time.time() - LAST_MIL["time"]) // 60)
                d.text((496, 160), "ZULETZT", font=r.font(13), fill=BLACK)
                d.text((496, 176), f"{LAST_MIL['label']}, vor {ago} min", font=r.font(22, "bold"), fill=BLACK)
            d.text((496, 230), f"{len(ac)} zivile Flugzeuge auf der Karte", font=r.font(16), fill=BLACK)
            _footer_line(d, "MILITÄRMODUS  ·  LIVE ADS-B", datetime.now().strftime("%H:%M"))
            return img
        pool = mil
    else:
        pool = mil if (mil and cfg.get("adsb_military_priority")) else ac
    a = pool[slot % len(pool)]

    # Linke Seite: Rufzeichen, Gesellschaft, Karte
    cs = a["flight"] or a["reg"] or a["hex"].upper()
    d.text((16, 44), cs, font=r.font(52, "bold"), fill=BLACK)
    if a["military"]:
        tag = "MILITÄR"
        tf = r.font(15, "bold")
        d.rectangle((16, 104, 16 + r.text_w(d, tag, tf) + 12, 124), fill=BLACK)
        d.text((22, 105), tag, font=tf, fill=WHITE)
    else:
        sub = av.airline(a["flight"])
        if sub:
            d.text((18, 104), sub.upper(), font=r.font(15), fill=BLACK)
    _draw_map(d, (16, 128, 376, H - 46), cfg, ac, focus=a)

    # Rechte Seite: Details
    x = 400
    y = 52
    _field(d, x, y, "FLUGZEUG", av.type_name(a["type"]), 26)
    _field(d, x, y + 62, "KENNZEICHEN", a["reg"] or "unbekannt", 26)
    if a["squawk"]:
        _field(d, x + 220, y + 62, "SQUAWK", a["squawk"], 26)
    d.line((x, y + 120, W - 16, y + 120), fill=BLACK)

    y2 = y + 134
    if a["alt_ft"] is not None and not a["ground"]:
        _field(d, x, y2, "HÖHE", f"{av.thousands(a['alt_ft'])} ft", 30)
        d.text((x, y2 + 52), f"{av.thousands(a['alt_ft'] * 0.3048)} m", font=r.font(15), fill=BLACK)
    if a["gs"] is not None:
        _field(d, x + 200, y2, "GESCHWINDIGKEIT", f"{round(a['gs'])} kt", 30)
        d.text((x + 200, y2 + 52), f"{round(a['gs'] * 1.852)} km/h", font=r.font(15), fill=BLACK)
    d.line((x, y2 + 84, W - 16, y2 + 84), fill=BLACK)

    y3 = y2 + 98
    if a["dist_km"] is not None:
        _field(d, x, y3, "ENTFERNUNG", f"{a['dist_km']:.0f} km {av.compass(a['bearing'])}", 26)
    elif a.get("est_km"):   # nur Mode S: Entfernung aus der Signalstärke geschätzt
        _field(d, x, y3, "ENTFERNUNG GESCHÄTZT", f"{a['est_min_km']:.0f} bis {a['est_max_km']:.0f} km", 26)
    elif a.get("sdr"):
        _field(d, x, y3, "ENTFERNUNG", "in Hörweite", 26)
    st = _status(a)
    if st:
        _field(d, x + 200, y3, "STATUS", st, 26)

    seen = a.get("seen") or 0
    _footer_line(
        d,
        f"{'EIGENE ANTENNE' if a.get('sdr') else 'LIVE ADS-B'}{'  ·  NUR MODE S' if a.get('mode_s_only') else ''}"
        f"  ·  SIGNAL VOR {seen:.0f} S  ·  ICAO {a['hex'].upper()}",
        f"{(slot % len(pool)) + 1:02d} / {len(pool):02d}",
    )
    return img


def page_weather(cfg: dict, slot: int = 0) -> Image.Image:
    img, d = r.canvas()
    w = sources.weather(cfg)
    place = cfg.get("place_name", "Wetter")
    if w["error"]:
        r.header(d, place, datetime.now().strftime("%H:%M"))
        d.text((16, 80), "Wetterdaten nicht erreichbar", font=r.font(26, "bold"), fill=BLACK)
        d.multiline_text((16, 120), _wrap(w["error"], 60), font=r.font(14), fill=BLACK)
        return img
    j = w["data"]
    cur, daily, hourly = j["current"], j["daily"], j["hourly"]
    now = datetime.now()
    days = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    r.header(d, place.upper(), f"{days[now.weekday()]}, {now:%d.%m.%Y}  ·  {now:%H:%M}")

    # Jetzt
    t = cur["temperature_2m"]
    d.text((16, 62), f"{_deg(t)}", font=r.font(110, "bold"), fill=BLACK)
    d.text((20, 196), _cap(sources.WMO.get(cur["weather_code"], "")), font=r.font(26), fill=BLACK)
    d.text((20, 232), f"Heute {_deg(daily['temperature_2m_min'][0])} bis {_deg(daily['temperature_2m_max'][0])}",
           font=r.font(20), fill=BLACK)
    info = [
        ("WIND", f"{cur['wind_speed_10m']:.0f} km/h {av.compass(cur['wind_direction_10m'])}"),
        ("FEUCHTE", f"{cur['relative_humidity_2m']:.0f} %"),
        ("DRUCK", f"{cur['pressure_msl']:.0f} hPa"),
    ]
    for i, (k, v) in enumerate(info):
        _field(d, 420 + (i % 2) * 190, 62 + (i // 2) * 66, k, v, 22)
    sr, ss = daily["sunrise"][0][-5:], daily["sunset"][0][-5:]
    _field(d, 610, 128, "SONNE", f"{sr} / {ss}", 22)

    # Temperaturverlauf 24 h
    times = hourly["time"]
    start = next((i for i, s in enumerate(times) if s[:13] >= now.strftime("%Y-%m-%dT%H")), 0)
    temps = hourly["temperature_2m"][start:start + 25]
    pops = hourly["precipitation_probability"][start:start + 25]
    gx0, gy0, gx1, gy1 = 420, 210, W - 24, 330
    d.text((gx0, gy0 - 18), "NÄCHSTE 24 STUNDEN", font=r.font(13), fill=BLACK)
    if temps:
        lo, hi = min(temps), max(temps)
        span = max(hi - lo, 2)
        step = (gx1 - gx0) / max(len(temps) - 1, 1)
        for i, p in enumerate(pops):  # Regenwahrscheinlichkeit als Balken unten
            if p:
                bh = (p / 100) * 30
                d.rectangle((gx0 + i * step - 2, gy1 - bh, gx0 + i * step + 2, gy1), fill=BLACK)
        pts = [(gx0 + i * step, gy1 - 38 - (v - lo) / span * (gy1 - gy0 - 48)) for i, v in enumerate(temps)]
        d.line(pts, fill=BLACK, width=3)
        f = r.font(13)
        d.text((gx0, gy1 + 4), "jetzt", font=f, fill=BLACK)
        d.text((gx0 + 12 * step - 12, gy1 + 4), "+12 h", font=f, fill=BLACK)
        d.text((gx1 - 34, gy1 + 4), "+24 h", font=f, fill=BLACK)
        d.text((gx1 - 60, gy0 - 18), f"{_deg(lo)} bis {_deg(hi)}", font=f, fill=BLACK)
    d.line((16, 356, W - 16, 356), fill=BLACK)

    # Nächste Tage
    for i in range(1, 4):
        x = 16 + (i - 1) * 260
        dt = datetime.strptime(daily["time"][i], "%Y-%m-%d")
        d.text((x, 366), days[dt.weekday()].upper(), font=r.font(15, "bold"), fill=BLACK)
        d.text((x, 388), f"{_deg(daily['temperature_2m_min'][i])} / {_deg(daily['temperature_2m_max'][i])}",
               font=r.font(30, "bold"), fill=BLACK)
        txt = sources.WMO.get(daily["weather_code"][i], "")
        rain = daily["precipitation_sum"][i]
        if rain and rain >= 0.5:
            txt += f", {rain:.0f} mm"
        d.text((x, 428), txt, font=r.font(16), fill=BLACK)
    r.footer(d, "Daten: Open-Meteo.com")
    return img


def page_test(cfg: dict, slot: int = 0) -> Image.Image:
    """Testbild für die Inbetriebnahme: Ränder, Raster, Schrift."""
    img, d = r.canvas()
    d.rectangle((0, 0, W - 1, H - 1), outline=BLACK)
    for x in range(0, W, 50):
        d.line((x, 0, x, 10), fill=BLACK)
    for y in range(0, H, 50):
        d.line((0, y, 10, y), fill=BLACK)
    d.text((40, 40), "Testbild 800 × 480", font=r.font(40, "bold"), fill=BLACK)
    d.text((40, 100), "Oben links ist hier. Umlaute: ÄÖÜ äöü ß", font=r.font(24), fill=BLACK)
    for i in range(8):
        d.rectangle((40 + i * 90, 160, 120 + i * 90, 240), fill=BLACK if i % 2 == 0 else WHITE, outline=BLACK)
    d.text((40, 420), datetime.now().strftime("%d.%m.%Y %H:%M:%S"), font=r.font(20), fill=BLACK)
    return img


def page_tracker(cfg: dict, slot: int):
    import tracker   # neue ADS-B-Seite (Karte, Route, Seitenansicht)
    return tracker.page(cfg, slot)


def page_wetter(cfg: dict, slot: int):
    import wetter, wetterkarte   # Wetterkarte, bei einem Fehler die einfachere Wetterseite
    try:
        return wetterkarte.page(cfg, slot)
    except Exception as e:
        print("wetterkarte:", e)
        return wetter.page(cfg, slot)


def page_wetter_v1(cfg: dict, slot: int):
    import wetter
    return wetter.page(cfg, slot)


def page_tag(cfg: dict, slot: int):
    import tagesblatt
    return tagesblatt.page(cfg, slot)



def page_alarm(cfg, slot=0):
    import tracker
    return tracker.alarm_page(cfg, slot)


def page_woche(cfg, slot=0):
    import woche
    return woche.page(cfg, slot)


def page_uebergabe(cfg, slot=0):
    import uebergabe
    return uebergabe.page(cfg, slot)


PAGES = {"uebergabe": page_uebergabe, "adsb": page_tracker, "alarm": page_alarm, "woche": page_woche, "tag": page_tag, "adsb_alt": page_adsb, "weather": page_wetter, "weather_alt": page_weather, "weather_v1": page_wetter_v1, "test": page_test}


def _wrap(s: str, n: int) -> str:
    out, line = [], ""
    for word in s.split():
        if len(line) + len(word) + 1 > n:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    out.append(line)
    return "\n".join(out)
