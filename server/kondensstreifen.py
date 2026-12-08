"""Kondensstreifen-Prognose nach dem Schmidt-Appleman-Kriterium (Schumann 1996).

Daten: Temperatur, relative Feuchte und Höhe der Druckflächen 400 bis 150 hPa am Standort (Open-Meteo,
Stundenwerte). Ein Streifen bildet sich, wenn die Luft kälter ist als die kritische Temperatur für die
Abgasfahne eines Strahltriebwerks. Er bleibt lange stehen (und breitet sich aus), wenn die Luft
gegenüber Eis übersättigt ist.

Annahmen für heutige Triebwerke: Wasserdampf-Emissionsindex 1.25 kg/kg, Heizwert 43.2 MJ/kg, Vortriebs-
wirkungsgrad 0.3. Wettermodelle unterschätzen die Eisübersättigung, darum gilt «langlebig» schon ab 95 %
relativer Feuchte über Eis. Es bleibt eine Prognose.
"""
from __future__ import annotations

import math
from datetime import datetime

import sources

STUFEN = (400, 300, 250, 200, 150)   # hPa, etwa FL240 bis FL450
EI, CP, EPS, Q, ETA = 1.25, 1004.0, 0.622, 43.2e6, 0.3


def _e_wasser(t):   # Sättigungsdampfdruck über Wasser in Pa (Sonntag)
    return 611.2 * math.exp(17.62 * t / (243.12 + t))


def _e_eis(t):      # über Eis in Pa
    return 611.2 * math.exp(22.46 * t / (272.62 + t))


def kriterium(p_hpa: float, t: float, rh: float) -> str | None:
    """None (kein Streifen), "kurz" oder "lang" für Druck p in hPa, Temperatur in °C, rel. Feuchte in %."""
    g = EI * CP * p_hpa * 100 / (EPS * Q * (1 - ETA))          # Steigung der Mischungsgeraden, Pa/K
    lg = math.log(g - 0.053)
    t_lm = -46.46 + 9.43 * lg + 0.72 * lg * lg                  # Grenze bei Wassersättigung der Fahne
    u = max(0.0, min(1.0, rh / 100))
    t_lc = t_lm
    for _ in range(8):                                          # kritische Temperatur bei Umgebungsfeuchte u
        t_lc = t_lm - (_e_wasser(t_lm) - u * _e_wasser(t_lc)) / g
    if t > t_lc:
        return None
    rhi = rh * _e_wasser(t) / _e_eis(t)
    return "lang" if rhi >= 95 else "kurz"


def _daten(cfg):
    lat, lon = round(cfg["lat"], 1), round(cfg["lon"], 1)
    werte = ",".join(f"{v}_{p}hPa" for p in STUFEN for v in ("temperature", "relative_humidity", "geopotential_height"))
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&hourly={werte}"
           "&timezone=Europe%2FZurich&forecast_days=2")
    return sources._get_json(url, 1800)


def schichten(cfg: dict, stunde: int = 0) -> list | None:
    """Je Druckfläche (Höhe in m, Flugfläche, Ergebnis) für die aktuelle Stunde (+stunde)."""
    try:
        d = _daten(cfg)["hourly"]
    except Exception:
        return None
    h0 = datetime.now().strftime("%Y-%m-%dT%H")
    i = next((k for k, s in enumerate(d["time"]) if s[:13] >= h0), 0) + stunde
    aus = []
    for p in STUFEN:
        t, rh, z = (d[f"{v}_{p}hPa"][i] for v in ("temperature", "relative_humidity", "geopotential_height"))
        if t is None or rh is None or z is None:
            continue
        aus.append((z, round(z * 3.281 / 1000) * 10, kriterium(p, t, rh)))
    return sorted(aus)


def bei_hoehe(cfg: dict, alt_ft: float) -> str | None:
    """Ergebnis für ein Flugzeug in alt_ft (Druckhöhe), aus der nächsten Druckfläche, sonst None."""
    s = schichten(cfg)
    if not s or alt_ft < 20000:
        return None
    z, fl, k = min(s, key=lambda x: abs(x[0] * 3.281 - alt_ft))
    return k if abs(z * 3.281 - alt_ft) < 3500 else None


def lage(cfg: dict, flieger: bool = False) -> dict | None:
    """Kurzfassung: {"art": None|"kurz"|"lang", "wert", "zusatz", "satz"}."""
    s = schichten(cfg)
    if not s:
        return None
    def hoehe(z, fl):
        return f"FL{fl:03d}" if flieger else f"{round(z / 100) * 100:,} m".replace(",", "'")
    mit = [x for x in s if x[2]]
    lang = [x for x in s if x[2] == "lang"]
    if not mit:
        return {"art": None, "wert": "keine", "zusatz": "zu warm oder zu trocken in Reiseflughöhe",
                "satz": "Heute keine Kondensstreifen"}
    if lang:
        a, b = lang[0], lang[-1]
        band = hoehe(a[0], a[1]) if a == b else f"{hoehe(a[0], a[1])} bis {hoehe(b[0], b[1])}"
        return {"art": "lang", "wert": "langlebig", "zusatz": band + ", breiten sich aus",
                "satz": f"Langlebige Kondensstreifen {band}"}
    a = mit[0]
    return {"art": "kurz", "wert": "kurz", "zusatz": f"ab {hoehe(a[0], a[1])}, lösen sich rasch auf",
            "satz": f"Kurze Kondensstreifen ab {hoehe(a[0], a[1])}"}
