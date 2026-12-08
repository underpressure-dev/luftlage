"""Ortung stummer Kontakte (nur Mode S, keine Position) aus allem, was wir wissen.

Bekannt:
- Entfernung von der eigenen Antenne aus der Signalstärke (ortung.py, mit Streuung).
- Höhe, falls der Transponder sie auf Abfrage meldet (DF4/DF20), sonst eine typische Arbeitshöhe.
- Gelände (Höhenmodell): Die Antenne hört nur, was sie direkt «sieht». Hinter dem Pilatus kann ein tief
  fliegender Jet nicht sein, sonst hörten wir ihn nicht. Gerechnet mit Erdkrümmung (4/3-Erdradius).
- Militärflugplätze: Jets starten, landen und üben meist in ihrem Umfeld.
- Die letzte Peilung desselben Kontakts: ein Jet springt nicht in 20 Sekunden ans andere Ende.
- Die Antenne je Richtung eingemessen (ortung.k_richtung): gleicher Pegel heisst Richtung Pilatus näher
  als Richtung Mittelland.
- Gelernte Flugwege (flugwege.py): wo Militärjets hier tatsächlich schon geflogen sind.

Daraus eine Wahrscheinlichkeit über Richtung und Entfernung. Gezeichnet wird der Ausschnitt mit dem
grössten Gewicht, beschnitten auf das, was die Antenne überhaupt sehen kann.
"""
from __future__ import annotations

import math
import time

import numpy as np

import relief

DR = 0.25                 # km je Entfernungsschritt
RMAX = 160.0
NR = int(RMAX / DR)
RE = 8500.0               # wirksamer Erdradius in km (Funkausbreitung)
_profil: dict = {}        # (lat, lon) -> (Geländehöhe je Richtung/Entfernung, Antennenhöhe)
_sicht: dict = {}
_letzte: dict = {}        # hex -> (zeit, peilung)


def _gelaende(lat0, lon0, ueber_grund):
    key = (round(lat0, 4), round(lon0, 4), ueber_grund)
    if key in _profil:
        return _profil[key]
    dem = relief._dem()
    r = (np.arange(NR) + 1) * DR
    th = np.radians(np.arange(360))
    kx = 111.32 * math.cos(math.radians(lat0))
    lat = lat0 + np.cos(th)[:, None] * r[None, :] / 110.57
    lon = lon0 + np.sin(th)[:, None] * r[None, :] / kx
    if dem:
        e, n, z = dem
        E, N = relief._lv95(lat, lon)
        i = np.round((N - n[0]) / (n[-1] - n[0]) * (len(n) - 1)).astype(int)
        j = np.round((E - e[0]) / (e[-1] - e[0]) * (len(e) - 1)).astype(int)
        drin = (i >= 0) & (i < len(n)) & (j >= 0) & (j < len(e))
        t = np.where(drin, z[np.clip(i, 0, len(n) - 1), np.clip(j, 0, len(e) - 1)], 400.0)
        h0 = relief.hoehe_bei(lat0, lon0) or 450.0
    else:
        t = np.full((360, NR), 400.0)
        h0 = 450.0
    _profil[key] = (t, h0 + ueber_grund)
    return _profil[key]


def sichtbar(lat0, lon0, ueber_grund, hoehe_m) -> np.ndarray:
    """360 x NR: True, wo ein Ziel in hoehe_m (über Meer) von der Antenne aus in direkter Sicht ist."""
    hb = int(round(hoehe_m / 150) * 150)
    key = (round(lat0, 4), round(lon0, 4), ueber_grund, hb)
    if key in _sicht:
        return _sicht[key]
    t, h0 = _gelaende(lat0, lon0, ueber_grund)
    r = (np.arange(NR) + 1) * DR
    kruemm = (r * 1000) ** 2 / (2 * RE * 1000)
    w_gel = (t - h0 - kruemm[None, :]) / (r[None, :] * 1000)
    hindernis = np.maximum.accumulate(w_gel, axis=1)
    hindernis = np.concatenate([np.full((360, 1), -1.0), hindernis[:, :-1]], axis=1)
    w_ziel = (hb - h0 - kruemm) / (r * 1000)
    v = (w_ziel[None, :] > hindernis) & (hb > t + 30)
    if len(_sicht) > 40:
        _sicht.clear()
    _sicht[key] = v
    return v


def orten(a: dict, antenne: dict, plaetze: list) -> dict | None:
    """Beste Lage eines stummen Kontakts. Rückgabe mit Peilung, Entfernung, Band, Breite, Platz, Sichtmaske."""
    d = a.get("est_km")
    if not d:
        return None
    lat0, lon0, ug = antenne["lat"], antenne["lon"], antenne.get("ueber_grund_m", 10)
    hoehe_ft = a.get("alt_ft") if a.get("alt_ft") and not a.get("ground") else None
    hoehe_m = hoehe_ft * 0.3048 if hoehe_ft else 3600.0     # ohne Meldung: übliche Arbeitshöhe um FL120
    sicht = sichtbar(lat0, lon0, ug, hoehe_m)
    r = (np.arange(NR) + 1) * DR
    # Entfernung: logarithmische Streuung aus dem Signalmodell
    sig = max(0.12, math.log(max(a.get("est_max_km", d * 1.4), d * 1.05) / d))
    logd = np.full(360, math.log(d))
    try:
        import ortung
        kr = ortung.k_richtung()
        if kr is not None and a.get("rssi") is not None:
            logd = (kr - a["rssi"]) / 20 * math.log(10)       # Entfernung je Richtung aus dem eingemessenen K
    except Exception:
        pass
    p_r = np.exp(-0.5 * ((np.log(r)[None, :] - logd[:, None]) / sig) ** 2)
    # Flugplätze: Umfeld bevorzugt (15 km), dazu Grundgewicht überall
    kx = 111.32 * math.cos(math.radians(lat0))
    th = np.radians(np.arange(360))[:, None]
    px, py = np.sin(th) * r[None, :], np.cos(th) * r[None, :]
    prior = np.full((360, NR), 0.25)
    for icao, la, lo in plaetze:
        dx, dy = (lo - lon0) * kx, (la - lat0) * 110.57
        prior += np.exp(-((px - dx) ** 2 + (py - dy) ** 2) / (2 * 15.0 ** 2))
    try:
        import flugwege
        fw = flugwege.vorwissen(hoehe_ft, NR, DR)
        if fw is not None:
            prior += 1.6 * fw                                  # hier fliegen die Jets erfahrungsgemäss
    except Exception:
        pass
    # Vorherige Peilung festhalten (Jets fliegen, sie springen nicht)
    alt = _letzte.get(a["hex"])
    if alt and time.time() - alt[0] < 600:
        dw = (np.arange(360) - alt[1] + 540) % 360 - 180
        prior *= (0.35 + np.exp(-0.5 * (dw / 25.0) ** 2))[:, None]
    p = p_r * prior * sicht
    if p.sum() <= 0:
        p = p_r * prior                          # Gelände lässt nichts zu: Modell vor Gelände
    p_w = p.sum(1)
    p_w = np.convolve(np.r_[p_w[-10:], p_w, p_w[:10]], np.ones(7) / 7, "same")[10:-10]
    peil = int(np.argmax(p_w))
    # Breite: Winkelbereich um die Peilung mit 60 % des Gewichts, zwischen 6 und 24 Grad
    ges, acc, breite = p_w.sum(), p_w[peil], 0
    while acc < 0.6 * ges and breite < 24:
        breite += 1
        acc += p_w[(peil - breite) % 360] + p_w[(peil + breite) % 360]
    zeile = p[peil]
    k = int(np.argmax(zeile)) if zeile.sum() > 0 else min(NR - 1, max(0, int(math.exp(logd[peil]) / DR) - 1))
    est = (k + 1) * DR
    d = math.exp(logd[peil])
    # auf der Karte mindestens gut 5 km quer, sonst verschwindet der Ausschnitt unter dem Symbol
    breite = int(min(40, max(breite, 8, math.degrees(2.6 / max(est, 1)))))
    r0 = max(DR, min(est - 2.5, d * math.exp(-sig * 0.55)))
    r1 = max(est + 2.5, d * math.exp(sig * 0.45))
    platz = None
    for icao, la, lo in plaetze:
        dx, dy = (lo - lon0) * kx, (la - lat0) * 110.57
        if math.hypot(px[peil, k] - dx, py[peil, k] - dy) < 10:
            platz = icao
    _letzte[a["hex"]] = (time.time(), peil)
    return {"peilung": float(peil), "km": est, "r0": r0, "r1": r1, "breite": breite, "platz": platz,
            "sicht": sicht, "hoehe_ft": hoehe_ft, "lat0": lat0, "lon0": lon0,
            "lat": lat0 + math.cos(math.radians(peil)) * est / 110.57,
            "lon": lon0 + math.sin(math.radians(peil)) * est / kx}
