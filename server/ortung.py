"""Ortung von Flugzeugen ohne Positionsmeldung (z. B. Militärjets, die nur Mode S senden).

Eine einzelne Antenne kann keine Richtung messen, wohl aber die Signalstärke. Daraus
lässt sich die Entfernung grob schätzen: Das Modell lernt laufend an den Flugzeugen,
deren Position bekannt ist (ADS-B), wie stark ein Signal in welcher Distanz ankommt
(Freiraumdämpfung: Pegel = K - 20 log10(Distanz)). K und die Streuung werden aus
diesen Paaren geschätzt; die Streuung ergibt die Spanne der Schätzung.

Dazu ein Gedächtnis: Kennungen, die adsb.lol einmal mit Kennzeichen und Typ geliefert
hat, bleiben gespeichert. Hört die Antenne die Kennung später allein, ist trotzdem
bekannt, welches Flugzeug es ist.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
GEDAECHTNIS = os.path.join(HERE, "bekannte_flugzeuge.json")
_lock = threading.Lock()
_paare: deque = deque(maxlen=400)   # (Zeit, K) aus Flugzeugen mit bekannter Distanz
_bekannt: dict | None = None


# ---------------------------------------------------------------- Gedächtnis

def _laden() -> dict:
    global _bekannt
    if _bekannt is None:
        try:
            with open(GEDAECHTNIS, encoding="utf-8") as f:
                _bekannt = json.load(f)
        except (OSError, ValueError):
            _bekannt = {}
    return _bekannt


def merken(aircraft: list[dict]) -> None:
    """Kennzeichen/Typ/Militär zu jeder Kennung festhalten."""
    with _lock:
        b, neu = _laden(), False
        for a in aircraft:
            if not (a.get("reg") or a.get("type")):
                continue
            alt = b.get(a["hex"], {})
            e = {"reg": a.get("reg") or alt.get("reg", ""), "type": a.get("type") or alt.get("type", ""),
                 "military": bool(a.get("military") or alt.get("military")), "t": int(time.time())}
            if {k: alt.get(k) for k in ("reg", "type", "military")} != {k: e[k] for k in ("reg", "type", "military")}:
                neu = True
            b[a["hex"]] = e
        if neu:
            tmp = GEDAECHTNIS + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(b, f, ensure_ascii=False, indent=0)
            os.replace(tmp, GEDAECHTNIS)


def ergaenzen(a: dict) -> None:
    """Fehlende Angaben aus dem Gedächtnis ergänzen."""
    e = _laden().get(a["hex"])
    if not e:
        return
    a["reg"] = a["reg"] or e.get("reg", "")
    a["type"] = a["type"] or e.get("type", "")
    if e.get("military"):
        a["military"] = True
    a["aus_gedaechtnis"] = True


# ---------------------------------------------------------------- Distanz aus Signalstärke

def lernen(aircraft: list[dict]) -> None:
    now = time.time()
    for a in aircraft:
        d = a.get("dist_km")
        if a.get("rssi") is not None and d and 2 < d < 250 and a.get("seen", 99) < 10:
            k = a["rssi"] + 20 * math.log10(d)
            _paare.append((now, k))
            if a.get("bearing") is not None:
                _sektor_lernen(a["bearing"], k, now)
    while _paare and now - _paare[0][0] > 3600:
        _paare.popleft()


KDATEI = os.path.join(HERE, "ortung_k.json")
K_STANDARD = (8.0, 7.0)          # Startwert, bis die Antenne selbst gelernt hat
_k_gespeichert = None


def _k_laden():
    global _k_gespeichert
    if _k_gespeichert is None:
        try:
            with open(KDATEI, encoding="utf-8") as f:
                d = json.load(f)
            _k_gespeichert = (float(d["k"]), float(d["s"]))
        except (OSError, ValueError, KeyError):
            _k_gespeichert = K_STANDARD
    return _k_gespeichert


def modell() -> tuple[float, float, int] | None:
    """(K, Streuung in dB, Anzahl Paare). Solange zu wenig gelernt ist, gilt der zuletzt gespeicherte Wert
    (übersteht einen Neustart) oder ein Startwert; dann ist die Anzahl 0."""
    global _k_gespeichert
    ks = sorted(k for _, k in _paare)
    if len(ks) < 8:
        k, s = _k_laden()
        return k, s, 0
    med = ks[len(ks) // 2]
    mad = sorted(abs(k - med) for k in ks)[len(ks) // 2]
    s = max(3.0, 1.4826 * mad)
    if _k_gespeichert is None or abs(_k_gespeichert[0] - med) > 0.5 or abs(_k_gespeichert[1] - s) > 0.5:
        _k_gespeichert = (med, s)
        try:
            with open(KDATEI, "w", encoding="utf-8") as f:
                json.dump({"k": round(med, 2), "s": round(s, 2), "n": len(ks), "t": int(time.time())}, f)
        except OSError:
            pass
    return med, s, len(ks)


def schaetzen(a: dict) -> None:
    """Für Kontakte ohne Position: geschätzte Entfernung und Spanne (etwa 68 %)."""
    m = modell()
    if m is None or a.get("rssi") is None:
        return
    k, s, _ = m
    d = 10 ** ((k - a["rssi"]) / 20)
    a["est_km"] = round(d, 1)
    a["est_min_km"] = round(d * 10 ** (-s / 20), 1)
    a["est_max_km"] = round(d * 10 ** (s / 20), 1)


# ---------------------------------------------------------------- Antenne je Richtung einmessen
# Die Antenne hört nicht in alle Richtungen gleich gut: Hauswand, Dach, Pilatus und Rigi dämpfen. Jede
# Position aus ADS-B oder MLAT liefert ein Paar aus Richtung, Distanz und Pegel. Je 15-Grad-Sektor wird
# daraus ein eigener Wert K gelernt (Median der letzten 400 Paare, über Neustarts gespeichert).

SEKTOREN = 24
SDATEI = os.path.join(HERE, "ortung_sektoren.json")
_sektor: list = [deque(maxlen=400) for _ in range(SEKTOREN)]
_sektor_gespeichert = 0.0
_sektor_alt: dict | None = None


def _sektor_lernen(peilung: float, k: float, now: float) -> None:
    global _sektor_gespeichert
    i = int((peilung % 360) / (360 / SEKTOREN))
    # höchstens ein Paar je 5 s und Sektor, damit ein einzelner Flieger nicht alles bestimmt
    if _sektor[i] and now - _sektor[i][-1][0] < 5:
        return
    _sektor[i].append((now, k))
    if now - _sektor_gespeichert > 600:
        _sektor_gespeichert = now
        try:
            with open(SDATEI, "w", encoding="utf-8") as f:
                json.dump({"k": [_median(s) for s in _sektor], "n": [len(s) for s in _sektor], "t": int(now)}, f)
        except OSError:
            pass


def _median(s):
    ks = sorted(k for _, k in s)
    return round(ks[len(ks) // 2], 2) if len(ks) >= 15 else None


def k_richtung():
    """K für jede ganze Gradzahl (360 Werte). Sektoren mit zu wenig Paaren nehmen den Gesamtwert;
    weich über die Nachbarn geglättet. None, wenn noch kein Sektor genug gelernt hat."""
    global _sektor_alt
    import numpy as np
    ks = [_median(s) for s in _sektor]
    if all(k is None for k in ks):
        if _sektor_alt is None:
            try:
                with open(SDATEI, encoding="utf-8") as f:
                    _sektor_alt = json.load(f)
            except (OSError, ValueError):
                _sektor_alt = {}
        ks = _sektor_alt.get("k") or [None] * SEKTOREN
    if all(k is None for k in ks):
        return None
    k0 = modell()[0]
    v = np.array([k0 if k is None else k for k in ks], float)
    v = 0.5 * v + 0.25 * np.roll(v, 1) + 0.25 * np.roll(v, -1)
    mitte = (np.arange(SEKTOREN) + 0.5) * (360 / SEKTOREN)
    grad = np.arange(360)
    return np.interp(grad, np.r_[mitte - 360, mitte, mitte + 360], np.r_[v, v, v])
