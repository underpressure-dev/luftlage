"""Einschätzung von Kontakten der Schweizer Luftwaffe, besonders reiner Mode-S-Kontakte ohne Position und Typ.

Grundsatz: Echte Kennzeichen nur, wenn sie wirklich bekannt sind (adsbdb, adsb.lol oder eigener Speicher,
denn jede Maschine sendet immer dieselbe feste Mode-S-Adresse). Sonst wird die Flotte genannt, nie eine
erfundene Nummer. Der Typ wird aus dem Verhalten geschätzt und mit einer klaren Sicherheitsstufe versehen.

Flottenbereiche (Kennzeichen der Luftwaffe)
- F/A-18C Hornet  J-5001 bis J-5026, F/A-18D (Doppelsitzer) J-5232 bis J-5238
- F-5E Tiger II   J-30xx, fliegt nur noch bei der Patrouille Suisse; F-5F (Doppelsitzer) J-32xx
- PC-21 A-1xx, PC-7 A-9xx, PC-9 C-4xx, PC-6 V-6xx, Helikopter T-3xx
- Drohne ADS 15 (Hermes 900) ab Emmen
"""
from __future__ import annotations

import math
import re
import time
from collections import deque

_HOEHEN: dict = {}          # hex -> deque[(t, alt_ft)]
_ERSTMALS: dict = {}        # hex -> erste Beobachtung


def beobachten(ac: list) -> None:
    """Bei jedem Abruf aufrufen: merkt sich Höhenverläufe aller Militär- und Mode-S-Kontakte."""
    jetzt = time.time()
    for a in ac:
        if not (a.get("military") or a.get("mode_s_only")):
            continue
        h = a["hex"]
        _ERSTMALS.setdefault(h, jetzt)
        if a.get("alt_ft") is not None:
            d = _HOEHEN.setdefault(h, deque(maxlen=120))
            if not d or jetzt - d[-1][0] > 4:
                d.append((jetzt, a["alt_ft"]))
    for h in [h for h, d in _HOEHEN.items() if d and jetzt - d[-1][0] > 1800]:
        _HOEHEN.pop(h, None)
        _ERSTMALS.pop(h, None)


def _rate(h) -> float | None:
    """Grösste Steig-/Sinkrate der letzten 3 Minuten in ft/min."""
    d = _HOEHEN.get(h)
    if not d or len(d) < 3:
        return None
    jetzt = d[-1][0]
    p = [(t, z) for t, z in d if jetzt - t < 180]
    best = 0.0
    for (t0, z0), (t1, z1) in zip(p, p[1:]):
        if t1 - t0 >= 8:
            best = max(best, abs(z1 - z0) / (t1 - t0) * 60)
    return best


def _ruhig_minuten(h) -> float:
    """Wie lange die Höhe schon ruhig ist (Schwankung unter 400 ft), in Minuten."""
    d = _HOEHEN.get(h)
    if not d or len(d) < 3:
        return 0.0
    z_end = d[-1][1]
    t_end = d[-1][0]
    t0 = t_end
    for t, z in reversed(d):
        if abs(z - z_end) > 400:
            break
        t0 = t
    return (t_end - t0) / 60


TYPEN = {
    "F18": ("F/A-18 Hornet", "F18", "J-5001 bis J-5026, D: J-5232 bis J-5238"),
    "F5PS": ("F-5E Tiger II", "F5", "Patrouille Suisse, J-30xx"),
    "F5F": ("F-5F Tiger II", "F5", "Doppelsitzer, J-32xx"),
    "PC21": ("Pilatus PC-21", "PC21", "A-101 bis A-108"),
    "PC7": ("Pilatus PC-7", "PC7", "A-9xx"),
    "PC9": ("Pilatus PC-9", "PC9", "C-4xx, Zieldarstellung"),
    "HELI": ("Helikopter", "AS32", "T-3xx, Super Puma, Cougar, H135/H145"),
    "ADS15": ("Drohne ADS 15", "", "Hermes 900 HFE, Basis Emmen"),
    "GA": ("Kleinflugzeug", "DA40", "privat oder Schulung"),
    # Hornets senden im Alltag kein Mode S (Hinweis aus der Truppe). Ein stummer Mode-S-Jet ist darum
    # ein anderer Typ: kein Name, nur was die Daten hergeben.
    "JET": ("Militärjet, Typ offen", "", "sendet Mode S, aber kein ADS-B"),
}
TEMPO = {"JET": 380, "F18": 420, "F5PS": 350, "F5F": 350, "PC21": 270, "PC7": 200, "PC9": 230, "HELI": 120, "ADS15": 100, "GA": 110}
TITEL = {"JET": "MILITÄRJET", "F18": "HORNET", "F5PS": "TIGER", "F5F": "TIGER", "PC21": "PC-21", "PC7": "PC-7", "PC9": "PC-9",
         "HELI": "HELIKOPTER", "ADS15": "ADS 15"}


LAENDER_HEX = [("4b", "Schweiz"), ("3c", "Deutschland"), ("3d", "Deutschland"), ("3e", "Deutschland"), ("3f", "Deutschland"),
               ("38", "Frankreich"), ("39", "Frankreich"), ("3a", "Frankreich"), ("3b", "Frankreich"),
               ("30", "Italien"), ("31", "Italien"), ("32", "Italien"), ("33", "Italien"), ("440", "Österreich"),
               ("441", "Österreich"), ("442", "Österreich"), ("443", "Österreich"), ("444", "Österreich"),
               ("445", "Österreich"), ("446", "Österreich"), ("447", "Österreich"), ("48", "Niederlande"),
               ("44", "Belgien"), ("ad", "USA"), ("ae", "USA"), ("a", "USA"), ("40", "Grossbritannien"),
               ("43", "Grossbritannien"), ("34", "Spanien"), ("4d", "Luxemburg")]


def land(hexcode: str) -> str | None:
    h = hexcode.lower()
    for p, n in LAENDER_HEX:   # längere Präfixe stehen vor kürzeren
        if h.startswith(p):
            return n
    return None


def militaerisch(a: dict) -> bool:
    """Militär nach Datenbank oder Schweizer Militäradresse. Squawk 7777 zählt nicht: das ist in Europa
    auch der Code fester Prüftransponder am Boden."""
    return bool(a.get("military") or a["hex"].lower().startswith("4b7f"))


def aus_kennzeichen(reg: str) -> str | None:
    r = (reg or "").upper()
    m = re.fullmatch(r"([AJTVC])-(\d{3,4})", r)
    if not m:
        return None
    k, n = m.group(1), int(m.group(2))
    if k == "J" and (5001 <= n <= 5026 or 5232 <= n <= 5238):
        return "F18"
    if k == "J" and 3001 <= n <= 3099:
        return "F5PS"
    if k == "J" and 3200 <= n <= 3299:
        return "F5F"
    if k == "A" and 100 <= n <= 199:
        return "PC21"
    if k == "A" and 900 <= n <= 999:
        return "PC7"
    if k == "C" and 400 <= n <= 499:
        return "PC9"
    if k == "T" and 300 <= n <= 399:
        return "HELI"
    return None


def einschaetzen(a: dict, alle: list) -> dict | None:
    """Für Militär- und Mode-S-Kontakte ohne Typ: wahrscheinlichster Typ mit Begründung.
    Rückgabe: dict(schluessel, name, modell, flotte, sicher ('bekannt'|'sehr wahrscheinlich'|'wahrscheinlich'|'möglich'),
    grund, titel) oder None."""
    if a.get("type") or a.get("ground") or a.get("squawk") == "7777":
        return None   # 7777: Prüftransponder am Boden, kein Flugzeug
    if a.get("mode_s_only") and a.get("alt_ft") is None and a.get("ca") != 5:
        return None   # keine Höhe, keine Radarantworten, nicht als fliegend gemeldet: steht vermutlich irgendwo
    mil = militaerisch(a)
    if not mil and not a.get("mode_s_only"):
        return None
    k = aus_kennzeichen(a.get("reg"))
    if k:
        n, mod, fl = TYPEN[k]
        return dict(schluessel=k, name=n, modell=mod, flotte=fl, sicher="bekannt", grund="aus dem Kennzeichen", tempo=TEMPO[k],
                    titel=a["reg"])
    alt = a.get("alt_ft")
    # In der Schweiz senden praktisch alle Zivilen ADS-B. Wer nur Mode S sendet, ist fast immer Militär.
    herkunft = land(a["hex"])
    if herkunft and herkunft != "Schweiz" and not a.get("reg"):
        # ausländische Adresse: kein Schweizer Typ raten, aber klar sagen, woher er kommt
        return dict(schluessel="FREMD", name=f"Militärjet {herkunft}", modell="", flotte="", sicher="möglich",
                    grund=f"Adresse aus {herkunft}, sendet kein ADS-B", titel=herkunft.upper(), tempo=None,
                    land=herkunft)
    rate = _rate(a["hex"])
    ruhig = _ruhig_minuten(a["hex"])
    # Formation: Verband aus dem Lagebild (Höhe, Pegel, Position), sonst Militär auf gleicher Höhe
    partner = [x for x in alle if x is not a and (x.get("military") or x.get("mode_s_only")) and x.get("alt_ft") is not None
               and alt is not None and abs(x["alt_ft"] - alt) < 300]
    try:
        import lagebild
        v = lagebild.verbaende(alle).get(a["hex"])
    except Exception:
        v = None
    if v and v["art"] == "PATROUILLE SUISSE":
        k, sicher, grund = "F5PS", "sehr wahrscheinlich", f"Verband aus {v['n']} Maschinen, Patrouille Suisse"
    elif v and v["art"] == "PC-7 TEAM":
        k, sicher, grund = "PC7", "sehr wahrscheinlich", f"Verband aus {v['n']} Maschinen, PC-7 Team"
    elif v and alt is not None and alt > 3000:
        k, sicher, grund = "JET", "wahrscheinlich", f"{v['art'].title()}, {v['n']} Jets im Verband"
    elif alt is not None and len(partner) >= 3 and alt < 16000:
        k, sicher, grund = "F5PS", "wahrscheinlich", f"Formation, {len(partner) + 1} Maschinen auf gleicher Höhe"
    elif alt is not None and (alt > 30000 or (rate or 0) > 9000):
        k, sicher, grund = "JET", "sehr wahrscheinlich", "so hoch und so schnell steigt nur ein Jet"
    elif alt is not None and len(partner) >= 1 and alt > 8000:
        k, sicher, grund = "JET", "wahrscheinlich", "Rotte, zwei Jets auf gleicher Höhe"
    elif alt is not None and 10000 <= alt <= 26000 and ruhig >= 8 and (rate or 0) < 600:
        k, sicher, grund = "ADS15", "möglich", f"kreist seit {ruhig:.0f} min stur auf einer Höhe"
    elif alt is not None and alt < 4500:
        # Helis senden ihr ADS-B immer: wer tief und stumm ist, ist ein Jet im Tiefflug
        k, sicher, grund = "JET", "möglich", "Tiefflug, sendet kein ADS-B"
    elif alt is not None and alt < 14000 and (rate or 0) < 4000:
        k, sicher, grund = "PC21", "möglich", "Schulbetrieb, mittlere Höhe"
    else:
        k, sicher, grund = "JET", "möglich", ("Militäradresse, sendet kein ADS-B" if mil
                                             else "kein ADS-B: Zivile haben das hier alle")
    n, mod, fl = TYPEN[k]
    titel = a.get("reg") or TITEL[k]
    return dict(schluessel=k, name=n, modell=mod, flotte=fl, sicher=sicher, grund=grund, titel=titel, tempo=TEMPO[k])
