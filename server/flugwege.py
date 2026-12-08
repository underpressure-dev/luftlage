"""Gelernte Flugwege der Luftwaffe.

Jede echte Position eines Militärflugzeugs (ADS-B oder MLAT) wird in ein Polarraster um die Antenne
eingetragen: 360 Richtungen mal 80 Ringe zu 2 km, getrennt nach tief (unter 10'000 ft) und hoch. Mit der
Zeit entsteht so die Karte, wo die Jets hier wirklich fliegen: Anflüge Emmen, Trainingsräume, Transitwege.
Die Ortung stummer Kontakte (peilung.py) nimmt diese Karte als Vorwissen dazu.

Alte Beobachtungen verblassen langsam (Halbwertszeit 60 Tage). Gespeichert in flugwege.npz.
"""
from __future__ import annotations

import math
import os
import threading
import time

import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "flugwege.npz")
RING_KM = 2.0
NRING = 80
HALBWERT_S = 60 * 86400
_lock = threading.Lock()
_feld: np.ndarray | None = None          # 2 x 360 x NRING
_letzt: dict = {}                        # hex -> Zeit der letzten Eintragung
_gespeichert = 0.0


def _laden() -> np.ndarray:
    global _feld
    if _feld is None:
        try:
            _feld = np.load(DATEI)["feld"].astype(np.float32)
        except (OSError, KeyError, ValueError):
            _feld = np.zeros((2, 360, NRING), np.float32)
    return _feld


def beobachten(ac: list, antenne: dict) -> None:
    """Militärische Positionen eintragen, je Flugzeug höchstens alle 15 Sekunden."""
    global _gespeichert
    jetzt = time.time()
    lat0, lon0 = antenne["lat"], antenne["lon"]
    kx = 111.32 * math.cos(math.radians(lat0))
    with _lock:
        f = _laden()
        for a in ac:
            if not a.get("military") or a.get("lat") is None or a.get("ground") or a.get("alt_ft") is None:
                continue
            import silhouette
            if a.get("type") and silhouette.bauart(a["type"]) in ("heli", "ballon"):
                continue
            if jetzt - _letzt.get(a["hex"], 0) < 15:
                continue
            _letzt[a["hex"]] = jetzt
            dx, dy = (a["lon"] - lon0) * kx, (a["lat"] - lat0) * 110.57
            r = math.hypot(dx, dy)
            if r >= NRING * RING_KM:
                continue
            w = int(round(math.degrees(math.atan2(dx, dy)))) % 360
            f[0 if a["alt_ft"] < 10000 else 1, w, int(r / RING_KM)] += 1.0
        if jetzt - _gespeichert > 600:
            if _gespeichert:
                f *= 0.5 ** ((jetzt - _gespeichert) / HALBWERT_S)
            _gespeichert = jetzt
            tmp = DATEI + ".tmp.npz"
            np.savez_compressed(tmp, feld=f)
            os.replace(tmp, DATEI)
        for h in [h for h, t in _letzt.items() if jetzt - t > 3600]:
            del _letzt[h]


def vorwissen(hoehe_ft: float | None, nr: int, dr: float) -> np.ndarray | None:
    """Gelernte Dichte als 360 x nr (Ringbreite dr km), 0 bis 1. None, solange zu wenig gelernt ist."""
    from scipy import ndimage
    f = _laden()
    band = f.sum(0) if hoehe_ft is None else f[0 if hoehe_ft < 10000 else 1] + 0.3 * f[1 if hoehe_ft < 10000 else 0]
    if band.sum() < 150:
        return None
    g = ndimage.gaussian_filter(band, (4, 1.2), mode=("wrap", "nearest"))
    g = g / max(g.max(), 1e-9)
    ri = np.minimum(((np.arange(nr) + 0.5) * dr / RING_KM).astype(int), NRING - 1)
    return g[:, ri]
