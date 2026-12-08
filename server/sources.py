"""Datenquellen: ADS-B (eigener Empfänger und Netzdienste) und Wetter (Open-Meteo).

Netzdienste für ADS-B, alle im selben Format (readsb v2):
- adsb.lol und adsb.fi, frei
- ADS-B Exchange über RapidAPI, nur mit eigenem Schlüssel (kostenpflichtig): in geheim.json
  {"adsbx_key": "..."} oder Umgebungsvariable ADSBX_KEY. Ohne Schlüssel wird ADSBx übersprungen.
Alle verfügbaren Dienste werden abgefragt und je Kennung zusammengeführt (frischeste Position gewinnt).

Alle Abrufe werden kurz zwischengespeichert, damit mehrere Geräte und die
Vorschau die Dienste nicht unnötig oft abfragen.
"""
from __future__ import annotations

import json
import math
import os
import time
import urllib.request

import identify
import ereignisse
import ortung

_UA = "epaper-display/0.1"
_cache: dict[str, tuple[float, object]] = {}


def _get_json(url: str, ttl: float, timeout: float = 8.0, headers: dict | None = None):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": _UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    _cache[url] = (time.time(), data)
    return data


# ---------------------------------------------------------------- Geometrie

def dist_bearing(lat1, lon1, lat2, lon2) -> tuple[float, float]:
    """Distanz in km und Peilung in Grad (0 = Nord) von Punkt 1 nach Punkt 2."""
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    dist = 2 * R * math.asin(math.sqrt(a))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return dist, (math.degrees(math.atan2(y, x)) + 360) % 360


# ---------------------------------------------------------------- ADS-B

def _norm_aircraft(a: dict) -> dict:
    alt = a.get("alt_baro", a.get("altitude"))
    return {
        "hex": (a.get("hex") or "").lower(),
        "flight": (a.get("flight") or "").strip(),
        "reg": a.get("r") or "",
        # Ballone und Segler melden oft keinen Typ, wohl aber ihre Kategorie (B2 Ballon, B1 Segler, A7 Heli)
        "type": a.get("t") or {"B2": "BALL", "B1": "GLID"}.get(a.get("category") or "", ""),
        "alt_ft": alt if isinstance(alt, (int, float)) else (0 if alt == "ground" else None),
        "ground": alt == "ground",
        "gs": a.get("gs"),
        "baro_rate": a.get("baro_rate", a.get("geom_rate")),
        "track": a.get("track"),
        "lat": a.get("lat"),
        "lon": a.get("lon"),
        "squawk": a.get("squawk") or "",
        "seen": a.get("seen", 0),
        "military": bool((a.get("dbFlags") or 0) & 1),
        "mode_ac": False,
        # eigener Decoder: mode_s_only; readsb: type "mode_s" (nur Mode S), "mlat" (Ort aus Laufzeitmessung)
        "mode_s_only": bool(a.get("mode_s_only")) or a.get("type") == "mode_s",
        "mlat": bool(a.get("mlat")) or a.get("type") == "mlat",
        "ca": a.get("ca"),
        "category": a.get("category") or "",
        "rssi": a.get("rssi"),
        "sdr": False,
    }


def _local(cfg: dict) -> list[dict]:
    # Auf dem Pi zeigt ADSB_LOCAL_URL auf die Datei des dortigen Empfängers (config.json bleibt gleich)
    url = os.environ.get("ADSB_LOCAL_URL") or cfg.get("adsb_local_url", "http://127.0.0.1:8080/data/aircraft.json")
    data = _get_json(url, ttl=2)
    if "now" in data and time.time() - data["now"] > 30:
        raise RuntimeError("Empfänger liefert keine neuen Daten")
    return data.get("aircraft", [])


def _adsblol(lat, lon, radius_km) -> list[dict]:
    nm = max(1, round(radius_km / 1.852))
    return _get_json(f"https://api.adsb.lol/v2/point/{lat:.2f}/{lon:.2f}/{nm}", ttl=20).get("ac", [])


_GEHEIM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "geheim.json")
_sperre: dict[str, float] = {}     # Dienst -> gesperrt bis (nach Fehler oder 429 kurz Pause)


def _adsbx_key() -> str:
    k = os.environ.get("ADSBX_KEY", "")
    if not k:
        try:
            with open(_GEHEIM, encoding="utf-8") as f:
                k = json.load(f).get("adsbx_key", "")
        except (OSError, ValueError):
            pass
    return k


def _adsbfi(lat, lon, radius_km) -> list[dict]:
    nm = max(1, min(250, round(radius_km / 1.852)))
    return _get_json(f"https://opendata.adsb.fi/api/v2/lat/{lat:.2f}/lon/{lon:.2f}/dist/{nm}", ttl=20).get("aircraft", [])


def _adsbx(lat, lon, radius_km) -> list[dict]:
    nm = max(1, min(250, round(radius_km / 1.852)))
    host = "adsbexchange-com1.p.rapidapi.com"
    return _get_json(f"https://{host}/v2/lat/{lat:.2f}/lon/{lon:.2f}/dist/{nm}/", ttl=30,
                     headers={"X-RapidAPI-Key": _adsbx_key(), "X-RapidAPI-Host": host}).get("ac", [])


DIENSTE = {"adsb.lol": _adsblol, "adsb.fi": _adsbfi, "ADSBx": _adsbx}


def _netz(cfg, lat, lon, radius_km, out) -> list[dict]:
    """Alle Netzdienste abfragen und je Kennung zusammenführen. Ein Dienst, der ausfällt oder bremst,
    wird kurz übersprungen; die anderen laufen weiter."""
    namen = [n for n in cfg.get("adsb_netz", ["adsb.lol", "adsb.fi", "ADSBx"]) if n in DIENSTE]
    if not _adsbx_key():
        namen = [n for n in namen if n != "ADSBx"]
    alle, ok, fehler = {}, [], []
    for n in namen:
        if time.time() < _sperre.get(n, 0):
            continue
        try:
            liste = DIENSTE[n](lat, lon, radius_km)
        except Exception as e:
            _sperre[n] = time.time() + (120 if "429" in str(e) else 60)
            fehler.append(f"{n}: {type(e).__name__}")
            continue
        ok.append(n)
        for a in liste:
            h = (a.get("hex") or "").lower()
            if not h:
                continue
            a = dict(a, _quelle=n)
            b = alle.get(h)
            if b is None:
                alle[h] = a
                continue
            neu_besser = a.get("lat") is not None and (b.get("lat") is None or a.get("seen_pos", 99) < b.get("seen_pos", 99))
            basis, rest = (a, b) if neu_besser else (b, a)
            for k, v in rest.items():          # fehlende Angaben (Kennzeichen, Typ, Flags) ergänzen
                if basis.get(k) in (None, "") and v not in (None, ""):
                    basis[k] = v
            basis["dbFlags"] = (a.get("dbFlags") or 0) | (b.get("dbFlags") or 0)
            alle[h] = basis
    out.setdefault("quellen", []).extend(ok)
    if not ok:
        raise RuntimeError(", ".join(fehler) or "kein Netzdienst")
    return list(alle.values())


def _mix(cfg, lat, lon, radius_km, out) -> list[dict]:
    """Eigene Antenne und Netzdienste zusammen. Die Antenne hört auch Flugzeuge ohne ADS-B
    (viele Militärjets senden nur Mode S: Kennung, Höhe, Squawk, aber keine Position).
    Die Netzdienste ergänzen Kennzeichen, Typ und Militär-Kennung. Fällt eine Quelle aus
    (SDR anderweitig belegt, Empfänger aus), läuft die andere."""
    fehler = []
    try:
        eigen = _local(cfg)
        out.setdefault("quellen", []).append("Antenne")
    except Exception as e:
        eigen, _ = [], fehler.append(f"Antenne: {type(e).__name__}")
    try:
        netz = _netz(cfg, lat, lon, radius_km, out)
    except Exception as e:
        netz, _ = [], fehler.append(f"Netz: {e}")
    if len(fehler) == 2:
        raise RuntimeError(", ".join(fehler))
    if fehler:
        out["warn"] = fehler[0]
    alle = {(a.get("hex") or "").lower(): dict(a) for a in netz}
    netz_hex = {h for h, a in alle.items() if a.get("lat") is not None or a.get("t")}
    for e in eigen:
        h = (e.get("hex") or "").lower()
        a = alle.setdefault(h, {})
        for k, v in e.items():   # frische Werte der eigenen Antenne haben Vorrang
            if v is not None and (k not in ("lat", "lon") or "lat" not in a or e.get("seen_pos", 99) < a.get("seen_pos", 99)):
                a[k] = v
        a["_sdr"] = True
        if h in netz_hex:   # das Netz kennt es mit ADS-B: kein stummer Kontakt, nur unsere Antenne hat es verpasst
            a["mode_s_only"] = False
    return list(alle.values())


def adsb(cfg: dict) -> dict:
    """Flugzeuge um den Standort. Rückgabe: {"source", "aircraft": [...], "error"}."""
    src = cfg.get("adsb_source", "local")
    lat, lon = cfg["lat"], cfg["lon"]
    radius_km = cfg.get("adsb_radius_km", 60)
    out = {"source": src, "aircraft": [], "error": None}
    try:
        if src == "local":
            # dump1090/readsb-Format (aircraft.json)
            raw = _local(cfg)
            for a in raw:
                a["_sdr"] = True
        elif src == "adsblol":     # Name aus der ersten Fassung, heisst heute: nur Netzdienste
            raw = _netz(cfg, lat, lon, radius_km, out)
        elif src == "mix":
            # Netz weiträumig abfragen: Die Antenne hört Flugzeuge weit über den Kartenradius hinaus.
            # Nur so lassen sich ferne Linienflüge erkennen (und danach aussortieren), statt sie für stumme Jets zu halten.
            raw = _mix(cfg, lat, lon, max(radius_km, cfg.get("adsb_netz_radius_km", 250)), out)
        else:
            raise ValueError(f"unbekannte Quelle {src}")
    except Exception as e:  # Quelle aus: Seite zeigt den Fehler statt alter Daten
        out["error"] = f"{type(e).__name__}: {e}"[:120]
        return out

    extra_hex = {h.lower() for h in cfg.get("military_hex", [])}
    extra_types = {t.upper() for t in cfg.get("military_types", [])}
    for a in raw:
        n = _norm_aircraft(a)
        n["sdr"] = bool(a.get("_sdr"))
        n["quelle"] = "Antenne" if n["sdr"] else a.get("_quelle", "Netz")
        if n["mlat"]:
            n["quelle"] = "MLAT"          # Position aus der Laufzeitmessung mehrerer Empfänger, auch ohne ADS-B
        if not n["sdr"]:
            n["rssi"] = None   # Netzdienste liefern den Pegel eines fremden Empfängers
        if n["seen"] and n["seen"] > 60:
            continue
        if n["hex"] in extra_hex or n["type"].upper() in extra_types                 or any(n["hex"].startswith(p) for p in cfg.get("military_hex_prefix", ["4b7f"])):
            n["military"] = True
        identify.ergaenzen(n)
        if not n["reg"]:
            ortung.ergaenzen(n)
        if n.get("owner", "").lower().startswith(("government of switzerland", "swiss air force")) and n["reg"][:2] in ("J-", "T-", "A-", "V-"):
            n["military"] = True
        if n["lat"] is not None and n["lon"] is not None:
            n["dist_km"], n["bearing"] = dist_bearing(lat, lon, n["lat"], n["lon"])
            if n["dist_km"] > radius_km:
                continue
        else:
            n["dist_km"], n["bearing"] = None, None
        out["aircraft"].append(n)
    ac = out["aircraft"]
    ortung.merken([a for a in ac if not a.get("aus_gedaechtnis")])
    ortung.lernen([a for a in ac if a["sdr"]])
    for a in ac:
        if a["dist_km"] is None and a["sdr"]:
            ortung.schaetzen(a)
    out["modell"] = ortung.modell()
    try:
        ereignisse.beobachten(ac)
    except Exception as e:  # Ereignisse sind Zugabe, nie ein Grund für eine leere Seite
        print("ereignisse:", e)
    try:
        import flugwege
        flugwege.beobachten([a for a in ac if a["military"] or (a.get("mlat") and not a["type"])],
                            cfg.get("antenne") or {"lat": cfg["lat"], "lon": cfg["lon"]})
    except Exception as e:
        print("flugwege:", e)
    ac.sort(key=lambda x: (not x["military"], x["dist_km"] if x["dist_km"] is not None else 9e9))
    return out


# ---------------------------------------------------------------- Wetter

# WMO-Wettercodes nach Open-Meteo-Dokumentation
WMO = {
    0: "klar", 1: "überwiegend klar", 2: "teils bewölkt", 3: "bedeckt",
    45: "Nebel", 48: "Nebel mit Reif",
    51: "leichter Niesel", 53: "Niesel", 55: "starker Niesel",
    56: "gefrierender Niesel", 57: "starker gefrierender Niesel",
    61: "leichter Regen", 63: "Regen", 65: "starker Regen",
    66: "gefrierender Regen", 67: "starker gefrierender Regen",
    71: "leichter Schneefall", 73: "Schneefall", 75: "starker Schneefall", 77: "Schneegriesel",
    80: "leichte Schauer", 81: "Schauer", 82: "heftige Schauer",
    85: "Schneeschauer", 86: "starke Schneeschauer",
    95: "Gewitter", 96: "Gewitter mit Hagel", 99: "starkes Gewitter mit Hagel",
}


def wetter_feld(punkte: list) -> dict:
    """Aktuelles Wetter an vielen Punkten in einer Abfrage (Open-Meteo, mehrere Koordinaten).
    punkte: [(lat, lon), ...]. Rückgabe: {"data": [ {elevation, current{...}} ...], "error"}."""
    la = ",".join(f"{p[0]:.3f}" for p in punkte)
    lo = ",".join(f"{p[1]:.3f}" for p in punkte)
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={la}&longitude={lo}"
           "&current=temperature_2m,cloud_cover,cloud_cover_low,precipitation,snowfall,weather_code,"
           "wind_speed_10m,wind_direction_10m&timezone=Europe%2FZurich")
    try:
        d = _get_json(url, ttl=900)
        return {"data": d if isinstance(d, list) else [d], "error": None}
    except Exception as e:
        return {"data": None, "error": f"{type(e).__name__}: {e}"[:120]}


def weather(cfg: dict) -> dict:
    lat, lon = round(cfg["lat"], 2), round(cfg["lon"], 2)  # gerundet, etwa 1 km
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m,pressure_msl,"
        "wind_gusts_10m,visibility,cloud_cover,dew_point_2m,is_day,apparent_temperature"
        "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,freezing_level_height,cloud_cover_low,dew_point_2m,wind_speed_10m,wind_direction_10m"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,sunrise,sunset,precipitation_probability_max"
        "&timezone=Europe%2FZurich&forecast_days=4"
    )
    try:
        return {"data": _get_json(url, ttl=900), "error": None}
    except Exception as e:
        return {"data": None, "error": f"{type(e).__name__}: {e}"[:120]}
