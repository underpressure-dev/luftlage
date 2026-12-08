"""Wetterlage in Sätzen: Föhn, Nebelprognose, Flugwetter-Urteil.

Föhn: Druckunterschied Lugano minus Zürich auf Meereshöhe (Open-Meteo). Faustregel der Meteorologen:
ab etwa 4 hPa Südföhn in den Alpentälern, ab 8 hPa kräftig. Negativ: Nordföhn im Tessin.
Nebel: tiefe Bewölkung Stunde für Stunde am Standort; wann sie unter 40 % fällt.
Flugwetter: Wolkenbasis aus dem Spread (400 ft je Grad) und Sicht, Kategorien wie in der Fliegerei
(VFR, MVFR, IFR, LIFR), dazu Böen und Föhn.
"""
from __future__ import annotations

from datetime import datetime

import sources

LUGANO = (46.00, 8.96)
ZUERICH = (47.48, 8.54)
ALTDORF = (46.88, 8.64)


def foehn() -> dict | None:
    pts = [LUGANO, ZUERICH, ALTDORF]
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={','.join(str(p[0]) for p in pts)}&longitude={','.join(str(p[1]) for p in pts)}"
           "&current=pressure_msl,wind_gusts_10m,wind_direction_10m&hourly=pressure_msl"
           "&timezone=Europe%2FZurich&forecast_days=2")
    try:
        d = sources._get_json(url, 1800)
    except Exception:
        return None
    lu, zh, alt = d
    jetzt = lu["current"]["pressure_msl"] - zh["current"]["pressure_msl"]
    t = lu["hourly"]["time"]
    h0 = datetime.now().strftime("%Y-%m-%dT%H")
    i0 = next((i for i, s in enumerate(t) if s[:13] >= h0), 0)
    verlauf = [a - b for a, b in zip(lu["hourly"]["pressure_msl"][i0:i0 + 24], zh["hourly"]["pressure_msl"][i0:i0 + 24])]
    spitze = max(range(len(verlauf)), key=lambda i: verlauf[i]) if verlauf else 0
    return {"dp": jetzt, "max": verlauf[spitze] if verlauf else jetzt, "max_um": t[i0 + spitze][11:13] if verlauf else "",
            "boeen_altdorf": (alt["current"].get("wind_gusts_10m") or 0) / 1.852}


def nebel(j: dict) -> str | None:
    """Satz zum Nebel aus den Stundenwerten von sources.weather."""
    cur, h = j["current"], j["hourly"]
    t = h["time"]
    jetzt = datetime.now()
    i0 = next((i for i, s in enumerate(t) if s[:13] >= jetzt.strftime("%Y-%m-%dT%H")), 0)
    tief = h.get("cloud_cover_low") or []
    if not tief:
        return None
    im_nebel = cur.get("weather_code") in (45, 48) or (tief[i0] or 0) >= 80
    if im_nebel:
        for i in range(i0 + 1, min(len(t), i0 + 18)):
            if (tief[i] or 0) < 40:
                uhr = int(t[i][11:13])
                if t[i][:10] == jetzt.strftime("%Y-%m-%d"):
                    return f"Nebel löst sich gegen {uhr} Uhr auf"
                return f"Nebel hält bis morgen {uhr} Uhr"
        return "Nebel bleibt liegen"
    for i in range(i0 + 1, min(len(t), i0 + 14)):
        if (tief[i] or 0) >= 85:
            return f"Nebel kommt gegen {int(t[i][11:13])} Uhr"
    return None


def flugwetter(cur: dict, f: dict | None) -> tuple[str, str]:
    """(Kategorie, Urteil) z. B. ('VFR', 'Jet-Wetter: top')."""
    t, tp = cur.get("temperature_2m"), cur.get("dew_point_2m")
    basis = max(0.0, (t - tp)) * 400 if t is not None and tp is not None else 5000
    wolken = cur.get("cloud_cover") or 0
    decke = basis if wolken >= 60 else 99999          # Decke erst ab BKN
    sicht = (cur.get("visibility") or 20000) / 1000
    if decke < 500 or sicht < 1.5:
        kat = "LIFR"
    elif decke < 1000 or sicht < 5:
        kat = "IFR"
    elif decke < 3000 or sicht < 8:
        kat = "MVFR"
    else:
        kat = "VFR"
    boe = (cur.get("wind_gusts_10m") or 0) / 1.852
    if f and f["dp"] >= 8:
        urteil = "Föhn, Turbulenz"
    elif boe >= 35:
        urteil = f"böig, Böen {boe:.0f} kt"
    elif kat == "VFR" and wolken < 40 and sicht >= 20:
        urteil = "beste Flugbedingungen"
    elif kat == "VFR":
        urteil = "gutes Flugwetter"
    elif kat == "MVFR":
        urteil = "tiefe Decke"
    else:
        urteil = "nur nach Instrumenten"
    return kat, urteil


def lage(j: dict, schweiz: bool = True) -> dict:
    f = foehn() if schweiz else None
    satz = None
    if f and f["dp"] >= 4:
        satz = f"Südföhn: {f['dp']:.0f} hPa Lugano–Zürich" + (f", Altdorf {f['boeen_altdorf']:.0f} kt" if f["boeen_altdorf"] >= 25 else "")
    elif f and f["dp"] <= -4:
        satz = f"Nordföhn: {-f['dp']:.0f} hPa Zürich–Lugano"
    elif f and f["max"] >= 5:
        satz = f"Föhn kommt, gegen {int(f['max_um'])} Uhr {f['max']:.0f} hPa"
    neb = nebel(j)
    if neb and not satz:
        satz = neb
    elif neb:
        satz = f"{satz}. {neb}"
    kat, urteil = flugwetter(j["current"], f)
    return {"satz": satz, "kat": kat, "urteil": urteil, "foehn": f}


def lage_mit_gewitter(j: dict, cfg: dict, schweiz: bool = True) -> dict:
    """Wie lage(), dazu die Gewitterwarnung vorne im Satz (sie ist das Wichtigste)."""
    lg = lage(j, schweiz)
    gw = gewitter(cfg)
    if gw:
        lg["satz"] = f"{gw}. {lg['satz']}" if lg["satz"] else gw
    return lg


# Pisten in der Nähe: Richtung der Piste (Grad) und Lage. Der Wind am Platz (Open-Meteo, 10 m) sagt,
# welche Richtung Gegenwind hat. Nur ein Hinweis: der Platz kann aus anderen Gründen anders betreiben.
PLAETZE = {"LSME": (40, 47.092, 8.305), "LSZC": (60, 46.975, 8.397)}


def pisten(cfg: dict, r_km: float = 40) -> list:
    """[(ICAO, Pistennummer oder None bei Windstille, Wind kt)] für Plätze im Umkreis r_km."""
    import math
    nah = [(k, v) for k, v in PLAETZE.items()
           if math.hypot((v[1] - cfg["lat"]) * 111, (v[2] - cfg["lon"]) * 76) <= r_km]
    if not nah:
        return []
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={','.join(str(v[1]) for _, v in nah)}&longitude={','.join(str(v[2]) for _, v in nah)}"
           "&current=wind_speed_10m,wind_direction_10m&wind_speed_unit=kn&timezone=Europe%2FZurich")
    try:
        d = sources._get_json(url, 900)
    except Exception:
        return []
    d = d if isinstance(d, list) else [d]
    aus = []
    for (k, (kurs, _, _)), w in zip(nah, d):
        v, r = w["current"]["wind_speed_10m"], w["current"]["wind_direction_10m"]
        if v is None or r is None or v < 3:
            aus.append((k, None, v or 0))
            continue
        gegen = kurs if abs((r - kurs + 180) % 360 - 180) <= 90 else (kurs + 180) % 360
        aus.append((k, f"{round(gegen / 10) % 36 or 36:02d}", v))
    return aus


def gewitter(cfg: dict, j: dict | None = None) -> str | None:
    """Gewitterwarnung für die nächsten 12 Stunden: Wettercode 95 bis 99 der Prognose oder Blitzpotenzial
    (LPI, ICON-D2 über Open-Meteo) ab 2 J/kg. Eine Prognose, keine gemessenen Einschläge."""
    lat, lon = round(cfg["lat"], 2), round(cfg["lon"], 2)
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&hourly=lightning_potential,weather_code&models=icon_d2&forecast_days=2&timezone=Europe%2FZurich")
    try:
        h = sources._get_json(url, 1800)["hourly"]
    except Exception:
        return None
    jetzt = datetime.now()
    i0 = next((i for i, s in enumerate(h["time"]) if s[:13] >= jetzt.strftime("%Y-%m-%dT%H")), 0)
    for i in range(i0, min(len(h["time"]), i0 + 12)):
        lpi = h["lightning_potential"][i] or 0
        wc = h["weather_code"][i] or 0
        if wc >= 95 or lpi >= 2:
            if i == i0:
                return "Gewittergefahr jetzt"
            uhr = int(h["time"][i][11:13])
            heute = h["time"][i][:10] == jetzt.strftime("%Y-%m-%d")
            return f"Gewitter möglich {'gegen' if heute else 'morgen gegen'} {uhr} Uhr"
    return None
