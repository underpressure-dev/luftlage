"""Lagebild: Was gerade in der Luft passiert, nicht nur wer fliegt.

- Verbände: Rotte, Schwarm, Patrouille Suisse, PC-7 Team (Position, Höhe, Kurs, Tempo; stumm über Höhe und Pegel).
- Intercept: Militärjet dicht bei einem zivilen Ziel. Jets fliegen dabei meist ohne Transponder; erkannt wird
  dann über einen stummen Kontakt, dessen Höhe und Entfernung über Minuten zum Ziel passen, oder über das
  Verhalten des Ziels (Squawk 7600, scharfe Kurve mit Sinkflug, während die Luftpolizei in der Luft ist).
- Anflug: Kurs zeigt auf einen Flugplatz, tief oder sinkend: «LANDUNG EMMEN IN 4 MIN».
- Überflug: kürzeste Distanz zum Standort in den nächsten Minuten (Hubschrauber über dem Haus).
- Kreisen: Spur dreht sich in fünf Minuten einmal ganz um.
- Tätigkeit: ein Satz, was ein Kontakt gerade tut (Rega-Einsatz, Aussenlandung, Verlegung, Übung ...).
- Alarm: das wichtigste Ereignis des Moments für die grosse Meldeseite.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from collections import deque

import ereignisse
import silhouette

HIER = os.path.dirname(os.path.abspath(__file__))
MIL_PLAETZE = ("LSME", "LSMA", "LSMM", "LSMP")
KURZ = {"F18H": "F/A-18", "F18": "F/A-18", "F5": "F-5 Tiger", "PC21": "PC-21", "PC7": "PC-7", "PC9": "PC-9",
        "PC6T": "PC-6", "AS32": "Super Puma", "AS3B": "Cougar", "EC35": "H135", "EC45": "H145", "EC30": "H130",
        "EC63": "EC635", "A109": "AW109", "A169": "AW169", "C130": "Hercules", "A400": "A400M", "PC24": "PC-24"}
_spitaeler = None
_intercept_spur: dict = {}        # (jäger, ziel) -> deque[(t, ziel_km, est_km, dalt)]
_kurve_spur: dict = {}


# ================================================================ Grundlagen

def _km(la1, lo1, la2, lo2) -> float:
    kx = 111.32 * math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((lo2 - lo1) * kx, (la2 - la1) * 110.57)


def _peil(la1, lo1, la2, lo2) -> float:
    kx = 111.32 * math.cos(math.radians((la1 + la2) / 2))
    return math.degrees(math.atan2((lo2 - lo1) * kx, (la2 - la1) * 110.57)) % 360


def _wd(a, b) -> float:
    return abs((a - b + 540) % 360 - 180)


def _pos(a) -> bool:
    return a.get("lat") is not None and a.get("lon") is not None


def ist_heli(a) -> bool:
    return ereignisse.ist_heli(a.get("type"), a.get("category"))


def ist_rega(a) -> bool:
    """Rettungshelikopter: Rega (Schweiz) oder Christoph (deutsche Luftrettung, ICAO CHX)."""
    cs = (a.get("flight") or "").upper().replace(" ", "")
    return cs.startswith(("REGA", "CHRISTOPH")) or (cs.startswith("CHX") and cs[3:4].isdigit())


def rettung_titel(a) -> str:
    return "REGA IM EINSATZ" if (a.get("flight") or "").upper().startswith("REGA") else "LUFTRETTUNG IM EINSATZ"


def stumm(a) -> bool:
    import tracker
    return tracker.stumm_fliegend(a)


def militaer(a) -> bool:
    return bool(a.get("military")) or stumm(a)


def ist_jet(a) -> bool:
    """Militärjet: Kampfflugzeug nach Typ, oder stummer Kontakt (Helis senden immer ADS-B)."""
    if a.get("type"):
        return silhouette.bauart(a["type"]) == "fighter"
    return stumm(a) or (bool(a.get("military")) and not ist_heli(a))


def name(a) -> str:
    return a.get("flight") or a.get("reg") or a["hex"].upper()


def kurzname(a) -> str:
    """Kurzer Typname für Meldungen: «F/A-18», «Super Puma». Stumme Kontakte nach Einschätzung."""
    import luftwaffe
    t = (a.get("type") or "").upper()
    if t in KURZ:
        return KURZ[t]
    k = luftwaffe.aus_kennzeichen(a.get("reg"))
    if k:
        return {"F18": "F/A-18", "F5PS": "F-5 Tiger", "F5F": "F-5 Tiger", "PC21": "PC-21", "PC7": "PC-7",
                "PC9": "PC-9", "HELI": "Helikopter"}.get(k, "Militärjet")
    if t:
        import aviation as av
        n = av.type_name(t)
        return n.split(" ", 1)[1] if n and " " in n and len(n) > 16 else (n or t)
    return "F/A-18" if stumm(a) else "Militär"


def ort(lat, lon) -> str:
    """Nächster Ort oder Gipfel, nur wenn er wirklich nah ist (sonst leer)."""
    t = ereignisse._ort(lat, lon)
    return "" if " km von " in t else t


def ort_ungefaehr(lat, lon) -> str:
    return ereignisse._ort(lat, lon)


def _spitaeler_laden():
    global _spitaeler
    if _spitaeler is None:
        try:
            with open(os.path.join(HIER, "karte", "spitaeler.json"), encoding="utf-8") as f:
                _spitaeler = json.load(f)["plaetze"]
        except (OSError, ValueError, KeyError):
            _spitaeler = []
    return _spitaeler


def _spital_kurz(n: str) -> str:
    n = n.replace("Luzerner Kantonsspital Wolhusen", "Spital Wolhusen").replace("Luzerner Kantonsspital", "Kantonsspital Luzern")
    return n.split(" / ")[0].split(",")[0]


def spital(lat, lon, r_km=0.8):
    """Spital-Landeplatz (oder Rega-Basis) in der Nähe, sonst None."""
    best = min(_spitaeler_laden(), key=lambda s: _km(lat, lon, s["lat"], s["lon"]), default=None)
    if best and _km(lat, lon, best["lat"], best["lon"]) <= r_km:
        return {**best, "kurz": _spital_kurz(best["name"])}
    return None


def _platzname(p) -> str:
    """Kurzname eines Landeplatzes: Spital mit Namen, sonst der Ort."""
    if p["art"] == "spital":
        return _spital_kurz(p["name"])
    if p["art"] == "rega":
        if re.fullmatch(r"Rega-Basis \S.*|Christoph\w* \d+.*", p["name"]):
            return p["name"]
        ort = _ort_kurz(p["lat"], p["lon"]).removeprefix("Raum ")
        return f"Rega-Basis {ort}" if re.search(r"rega", p["name"], re.I) else f"Luftrettung {ort}"
    if p["art"] == "basis":
        n = re.sub(r"\s*\b(Heliport|Héliport|Eliporto)\b\s*", " ", p["name"]).strip()
        if n and len(n) <= 24:
            return n
    return _ort_kurz(p["lat"], p["lon"])


def _ort_kurz(lat, lon) -> str:
    """Nächste Ortschaft (ohne Gipfel)."""
    ereignisse._ort(lat, lon)                      # lädt die Namen
    d = getattr(ereignisse, "_ortschaften", None)
    if d is None:
        try:
            with open(os.path.join(HIER, "karte", "namen.json"), encoding="utf-8") as f:
                d = [(o["name"], o["lat"], o["lon"]) for o in json.load(f)["orte"]]
        except (OSError, ValueError, KeyError):
            d = []
        d += ereignisse.orte_aussen()
        ereignisse._ortschaften = d
    if not d:
        return ""
    n, la, lo = min(d, key=lambda o: _km(lat, lon, o[1], o[2]))
    return n if _km(lat, lon, la, lo) < 6 else f"Raum {n}"


def herkunft(a) -> str:
    """Wo der Flug begann (letzter Halt oder erster gesehener Punkt), wenn weiter als 8 km weg."""
    hk = ereignisse._herkunft.get(a["hex"])
    if not hk or not _pos(a) or _km(hk[1], hk[2], a["lat"], a["lon"]) < 8:
        return ""
    p = spital(hk[1], hk[2], 1.0)
    return _platzname(p) if p else _ort_kurz(hk[1], hk[2])


def heli_landung(a, agl) -> str:
    """Landung oder Anflug auf einen bekannten Landeplatz (Spital, Basis, Heliport), mit Herkunft."""
    if not _pos(a) or agl is None:
        return ""
    von = herkunft(a)
    zusatz = f", Flug von {von}" if von else ""
    p = spital(a["lat"], a["lon"], 1.2)
    if p and p["art"] != "landeplatz" and agl < 800:
        return f"Landung {_platzname(p)}{zusatz}"
    s = _spur(a["hex"])
    alt = [q[3] for q in s if q[3] is not None and time.time() - q[0] < 90]
    sinkt = len(alt) >= 3 and alt[0] - alt[-1] > 150
    if a.get("track") is None or agl > 2500 or not sinkt:
        return ""
    best = None
    for q in _spitaeler_laden():
        if q["art"] == "landeplatz":
            continue
        d = _km(a["lat"], a["lon"], q["lat"], q["lon"])
        if d < 10 and _wd(_peil(a["lat"], a["lon"], q["lat"], q["lon"]), a["track"]) < 12 and (best is None or d < best[0]):
            best = (d, q)
    return f"Anflug {_platzname(best[1])}{zusatz}" if best else ""


def _spur(hexcode):
    return list(ereignisse._spur.get(hexcode, []))


# ================================================================ Verbände

def verbaende(ac: list) -> dict:
    """hex -> Verband. Verband: dict(n, hexe, art, text, typ). Paare: Positionen unter 2,5 km, Höhe unter
    800 ft, Kurs unter 25° und Tempo unter 50 kt auseinander; stumme Kontakte: Höhe unter 300 ft und Pegel
    unter 5 dB auseinander (zwei Jets im engen Verband antworten gleich laut)."""
    kand = [a for a in ac if not a.get("ground") and militaer(a) and not ist_heli(a)]
    eltern = {a["hex"]: a["hex"] for a in kand}

    def wurzel(h):
        while eltern[h] != h:
            eltern[h] = eltern[eltern[h]]
            h = eltern[h]
        return h

    for i, a in enumerate(kand):
        for b in kand[i + 1:]:
            if _paar(a, b):
                eltern[wurzel(a["hex"])] = wurzel(b["hex"])
    gruppen: dict = {}
    for a in kand:
        gruppen.setdefault(wurzel(a["hex"]), []).append(a)
    out = {}
    for g in gruppen.values():
        if len(g) < 2:
            continue
        v = _verband_info(g)
        for a in g:
            out[a["hex"]] = v
    return out


def _paar(a, b) -> bool:
    za, zb = a.get("alt_ft"), b.get("alt_ft")
    if _pos(a) and _pos(b):
        if _km(a["lat"], a["lon"], b["lat"], b["lon"]) > 2.5:
            return False
        if za is not None and zb is not None and abs(za - zb) > 800:
            return False
        if a.get("track") is not None and b.get("track") is not None and _wd(a["track"], b["track"]) > 25:
            return False
        if a.get("gs") and b.get("gs") and abs(a["gs"] - b["gs"]) > 50:
            return False
        return True
    if za is None or zb is None or abs(za - zb) > 300 or za < 1500:
        return False
    ra, rb = a.get("rssi"), b.get("rssi")
    if ra is None or rb is None or abs(ra - rb) > 5:
        return False
    if _pos(a) or _pos(b):            # einer mit Position, einer stumm: Distanz muss zur Pegelschätzung passen
        p, s = (a, b) if _pos(a) else (b, a)
        if p.get("dist_km") is None or not s.get("est_km"):
            return False
        lo, hi = s.get("est_min_km", s["est_km"] * 0.6) * 0.8, s.get("est_max_km", s["est_km"] * 1.6) * 1.25
        return lo <= p["dist_km"] <= hi
    return True


def _verband_info(g: list) -> dict:
    import luftwaffe
    n = len(g)
    typen = [kurzname(a) for a in g]
    f5 = sum(1 for a in g if (a.get("type") or "").upper().startswith("F5")
             or luftwaffe.aus_kennzeichen(a.get("reg")) in ("F5PS", "F5F"))
    pc7 = sum(1 for a in g if (a.get("type") or "").upper() == "PC7" or luftwaffe.aus_kennzeichen(a.get("reg")) == "PC7")
    alle_stumm = all(stumm(a) for a in g)
    if n >= 4 and (f5 >= 2 or (alle_stumm and max(a.get("alt_ft") or 0 for a in g) < 16000)):
        art, typ = "PATROUILLE SUISSE", "F-5E Tiger II"
    elif n >= 5 and pc7 >= 3:
        art, typ = "PC-7 TEAM", "Pilatus PC-7"
    else:
        art = {2: "ROTTE", 4: "SCHWARM"}.get(n, "VERBAND")
        typ = max(set(typen), key=typen.count)
    return {"n": n, "hexe": [a["hex"] for a in g], "art": art, "typ": typ,
            "text": art if art in ("PATROUILLE SUISSE", "PC-7 TEAM") else f"{art}, {n} × {typ}"}


# ================================================================ Bewegung

def anflug(a) -> dict | None:
    """Landet in den nächsten 12 Minuten: Kurs auf den Platz (±18°), tief über Platzhöhe, sinkend oder schon im
    Endteil. Rückgabe dict(icao, name, min, km)."""
    if not _pos(a) or a.get("ground") or a.get("track") is None or not a.get("gs") or a["gs"] < 60 or ist_heli(a):
        return None
    alt = a.get("alt_ft")
    if alt is None:
        return None
    best = None
    for icao, pname, la, lo, elev in ereignisse.PLAETZE:
        d = _km(a["lat"], a["lon"], la, lo)
        agl = alt - elev
        if not (1.0 < d < 40) or agl > 7000 or agl < -200:
            continue
        if _wd(_peil(a["lat"], a["lon"], la, lo), a["track"]) > 18:
            continue
        sinkt = (a.get("baro_rate") or 0) < -300
        if not sinkt and agl > 2500:
            continue
        if agl > d * 600 + 1500:                      # zu hoch für diesen Platz, fliegt drüber weg
            continue
        eta = d / (a["gs"] * 1.852 / 60)
        if eta <= 12 and (best is None or eta < best["min"]):
            best = {"icao": icao, "name": pname, "min": eta, "km": d}
    return best


def ueberflug(a, lat, lon) -> dict | None:
    """Kürzeste Distanz zum Standort in den nächsten 10 Minuten. dict(min, km, jetzt_km)."""
    if not _pos(a) or a.get("ground"):
        return None
    kx = 111.32 * math.cos(math.radians(lat))
    x, y = (a["lon"] - lon) * kx, (a["lat"] - lat) * 110.57
    jetzt_km = math.hypot(x, y)
    if a.get("track") is None or not a.get("gs"):
        return {"min": 0.0, "km": jetzt_km, "jetzt_km": jetzt_km}
    v = a["gs"] * 1.852 / 60
    vx, vy = v * math.sin(math.radians(a["track"])), v * math.cos(math.radians(a["track"]))
    t = max(0.0, -(x * vx + y * vy) / max(v * v, 1e-6))
    if t > 10:
        return None
    return {"min": t, "km": math.hypot(x + vx * t, y + vy * t), "jetzt_km": jetzt_km}


def kreist(hexcode) -> dict | None:
    """Spur dreht in den letzten fünf Minuten um mindestens 330°: dict(ort, grad, lat, lon)."""
    s = [p for p in _spur(hexcode) if time.time() - p[0] < 320]
    if len(s) < 8:
        return None
    summe, letzte = 0.0, None
    for p, q in zip(s, s[1:]):
        if _km(p[1], p[2], q[1], q[2]) < 0.12:
            continue
        w = _peil(p[1], p[2], q[1], q[2])
        if letzte is not None:
            summe += (w - letzte + 540) % 360 - 180
        letzte = w
    if abs(summe) < 330:
        return None
    la = sum(p[1] for p in s) / len(s)
    lo = sum(p[2] for p in s) / len(s)
    return {"ort": ort_ungefaehr(la, lo), "grad": abs(summe), "lat": la, "lon": lo}


def platzrunden(a) -> str | None:
    """Echte Platzrunden: seit mindestens 8 Minuten nie weiter als 5 km vom selben Militärflugplatz,
    die Spur dreht dabei um mindestens 600° (fast zwei volle Runden) und führt nahe am Platz vorbei. Name des Platzes oder None."""
    s = list(ereignisse._spur_lang.get(a["hex"], []))
    s = [p for p in s if time.time() - p[0] < 20 * 60]
    if len(s) < 25 or s[-1][0] - s[0][0] < 8 * 60:
        return None
    p = ereignisse._platz(s[-1][1], s[-1][2], 5.0)
    if not p or p[0] not in ("LSMA", "LSZC", "LSME"):
        return None
    # nur den zusammenhängenden Teil der Spur am Platz betrachten
    teil = []
    for q in reversed(s):
        if _km(q[1], q[2], p[2], p[3]) > 5.0:
            break
        teil.append(q)
    teil.reverse()
    if len(teil) < 25 or teil[-1][0] - teil[0][0] < 8 * 60:
        return None
    summe, letzte = 0.0, None
    for u, v in zip(teil, teil[1:]):
        if _km(u[1], u[2], v[1], v[2]) < 0.15:
            continue
        w = _peil(u[1], u[2], v[1], v[2])
        if letzte is not None:
            summe += (w - letzte + 540) % 360 - 180
        letzte = w
    if abs(summe) < 600:
        return None
    # die Runden führen nahe am Platz vorbei
    if min(_km(q[1], q[2], p[2], p[3]) for q in teil) > 1.5:
        return None
    return p[1]


def ueber_grund(a) -> float | None:
    if not _pos(a) or a.get("alt_ft") is None:
        return None
    return ereignisse._ueber_grund(a["lat"], a["lon"], a["alt_ft"])


def _scharfe_kurve(a) -> bool:
    """Ziviles Flugzeug dreht in einer Minute um über 70° und sinkt dabei: typisch, wenn es abgedrängt wird."""
    s = [p for p in _spur(a["hex"]) if time.time() - p[0] < 75]
    if len(s) < 5:
        return False
    w0 = _peil(s[0][1], s[0][2], s[2][1], s[2][2])
    w1 = _peil(s[-3][1], s[-3][2], s[-1][1], s[-1][2])
    z0, z1 = s[0][3], s[-1][3]
    return _wd(w0, w1) > 70 and z0 is not None and z1 is not None and z0 - z1 > 800


# ================================================================ Intercept

def intercepts(ac: list) -> list:
    """Liste dict(ziel, jaeger (oder None), art, text). art: 'sicht' (beide mit Position), 'stumm' (Höhe und
    Entfernung passen über mindestens eine Minute), 'verhalten' (Ziel zeigt das typische Verhalten)."""
    jetzt = time.time()
    zivil = [a for a in ac if _pos(a) and not a.get("ground") and not a.get("military") and not ist_heli(a)
             and a.get("alt_ft") is not None and a["alt_ft"] > 1500]
    jets = [a for a in ac if not a.get("ground") and ist_jet(a) and a.get("alt_ft") is not None]
    out, belegt = [], set()
    for j in jets:
        if not _pos(j):
            continue
        for z in zivil:
            if _km(j["lat"], j["lon"], z["lat"], z["lon"]) < 3.0 and abs(j["alt_ft"] - z["alt_ft"]) < 1500:
                out.append({"ziel": z, "jaeger": j, "art": "sicht"})
                belegt |= {j["hex"], z["hex"]}
                break
    for j in jets:
        if _pos(j) or j["hex"] in belegt or not j.get("est_km"):
            continue
        lo, hi = j.get("est_min_km", j["est_km"] * 0.6) * 0.8, j.get("est_max_km", j["est_km"] * 1.6) * 1.25
        best = None
        for z in zivil:
            if z["hex"] in belegt or z.get("dist_km") is None:
                continue
            dz = abs(j["alt_ft"] - z["alt_ft"])
            if dz < 400 and lo <= z["dist_km"] <= hi and (best is None or dz < best[0]):
                best = (dz, z)
        if not best:
            continue
        z = best[1]
        k = (j["hex"], z["hex"])
        sp = _intercept_spur.setdefault(k, deque(maxlen=30))
        if not sp or jetzt - sp[-1][0] > 4:
            sp.append((jetzt, z["dist_km"], j["est_km"], best[0]))
        if _haelt(sp):
            out.append({"ziel": z, "jaeger": j, "art": "stumm"})
            belegt |= {j["hex"], z["hex"]}
    for k in [k for k, v in _intercept_spur.items() if jetzt - v[-1][0] > 300]:
        del _intercept_spur[k]
    # Verhalten: Funkausfall oder scharfe Kurve mit Sinkflug, während die Luftpolizei unterwegs ist
    polizei = any(stumm(a) for a in ac) or any(e["art"] == "alarmstart" and jetzt - e["t"] < 3600
                                               for e in ereignisse.letzte(5, nur_spannend=False))
    for z in zivil:
        if z["hex"] in belegt:
            continue
        if z.get("squawk") == "7600" and polizei:
            out.append({"ziel": z, "jaeger": None, "art": "verhalten"})
        elif polizei and z["alt_ft"] > 6000 and _scharfe_kurve(z):
            out.append({"ziel": z, "jaeger": None, "art": "verhalten"})
    return out


def _haelt(sp) -> bool:
    """Passt über mindestens 60 s: Höhe immer gleich und die Pegelentfernung folgt der Zielentfernung."""
    if len(sp) < 4 or sp[-1][0] - sp[0][0] < 60:
        return False
    if any(d > 400 for *_, d in sp):
        return False
    fehler = sorted(abs(math.log(e / max(z, 0.5))) for _, z, e, _ in sp)
    if fehler[len(fehler) // 2] > 0.45:
        return False
    dz, de = sp[-1][1] - sp[0][1], sp[-1][2] - sp[0][2]
    return abs(dz) < 4 or dz * de > 0                 # bewegt sich das Ziel deutlich, muss der Jet mitgehen


def begleiter(hexcode: str, ac: list) -> dict | None:
    """Für ein ziviles Ziel: der Jet, der es gerade begleitet (für die Anzeige beim Ziel)."""
    for i in intercepts(ac):
        if i["ziel"]["hex"] == hexcode:
            return i
    return None


# ================================================================ Tätigkeit

def taetigkeit(a, ac: list, cfg: dict) -> str:
    """Ein Satz, was der Kontakt gerade tut. Leer, wenn nichts Bestimmtes zu sagen ist."""
    try:
        return _taetigkeit(a, ac, cfg)
    except Exception:
        return ""


def _taetigkeit(a, ac, cfg) -> str:
    if a.get("squawk") == "7700":
        return "Notfall gemeldet, Vorrang bei der Flugsicherung"
    if a.get("squawk") == "7600":
        return "Funkausfall, ein Fall für die Luftpolizei"
    ic = next((i for i in intercepts(ac) if a["hex"] in (i["ziel"]["hex"], (i["jaeger"] or {}).get("hex"))), None)
    if ic:
        z = ic["ziel"]
        if a["hex"] == z["hex"]:
            return f"Luftpolizei am Ziel, {kurzname(ic['jaeger']) if ic['jaeger'] else 'Jet'} dicht dabei"
        return f"Identifikation von {name(z)}"
    ev = ereignisse.neueste(a["hex"], 1200)
    if ev and ev["art"] == "alarmstart":
        return "Alarmstart, Luftpolizei im Einsatz"
    hel = ist_heli(a)
    agl = ueber_grund(a)
    gs = a.get("gs") or 0
    an = anflug(a)
    kr = kreist(a["hex"]) if _pos(a) else None
    if ist_rega(a):
        if _pos(a):
            sp = spital(a["lat"], a["lon"], 1.5)
            if sp and sp["art"] == "rega" and (agl or 9999) < 800:
                return "zurück an der Basis"
            t = heli_landung(a, agl)
            if t:
                return t
            ziel = _ziel_spital(a)
            if ziel:
                return f"Patiententransport, Kurs {ziel}"
        if ev and ev["art"] == "landung" and ev.get("gelaende"):
            return f"Rettungseinsatz bei {ev['ort']}"
        if kr:
            return f"Suchflug über {kr['ort']}"
        return "Rettungseinsatz"
    if hel:
        mil = a.get("military") or a["hex"].startswith("4b7")
        t = heli_landung(a, agl)
        if t:
            return t
        if ev and ev.get("gelaende") and ev["art"] == "landung":
            return f"Aussenlandung bei {ev['ort']}"
        if kr:
            return f"kreist über {kr['ort']}" + (", Suchflug oder Training" if not mil else ", Ausbildung")
        if _pos(a) and agl is not None and agl < 600 and gs < 50:
            p = ereignisse._platz(a["lat"], a["lon"], 3.0)
            if p:
                return f"Schwebeflug über {p[1]}"
            return f"Lastflug oder Aussenlandung bei {ort_ungefaehr(a['lat'], a['lon'])}"
        try:
            import dabs
            if mil and any(dabs._lokal(x) <= time.strftime("%H:%M") <= dabs._lokal(y) for x, y in dabs.lage()["nacht_heli"]):
                return "Nachtflugausbildung mit Nachtsichtbrillen"
        except Exception:
            pass
        if _pos(a) and agl is not None and agl < 2000:
            p = platzrunden(a)
            if p:
                return f"Platzrunden {p}"
        if gs > 100:
            ziel = _vorne(a)
            return f"Verlegung Richtung {ziel}" if ziel else "Verlegungsflug"
        if mil:
            return "Ausbildungsflug Luftwaffe"
        return "Arbeits- oder Rundflug"
    if an:
        return f"im Anflug auf {an['name']}"
    if ev and ev["art"] == "start" and time.time() - ev["t"] < 600:
        return f"eben in {ev['ort']} gestartet"
    v = verbaende(ac).get(a["hex"])
    if militaer(a):
        if v and v["art"] == "PATROUILLE SUISSE":
            return "Training der Patrouille Suisse"
        if v and v["art"] == "PC-7 TEAM":
            return "Training des PC-7 Teams"
        if kr and (a.get("alt_ft") or 0) > 15000:
            return f"Luftkampfübung über {kr['ort']}" if v else f"Warteraum über {kr['ort']}"
        if kr:
            return f"kreist über {kr['ort']}"
        if agl is not None and agl < 3000 and gs > 250:
            return "Tiefflug, Navigationsübung"
        if (a.get("alt_ft") or 0) < 6000 and not _pos(a):
            return "Tiefflug"
        if v:
            return f"{v['art'].title()} im Übungsraum"
        try:
            import dabs
            for g in dabs.lage()["lokal"]:
                if dabs.aktiv(g) and _pos(a) and _km(a["lat"], a["lon"], g["lat"], g["lon"]) < g["radius_km"] + 3:
                    return f"Übung im Gebiet {dabs.name(g)}"
        except Exception:
            pass
        return ""
    return ""


def _vorne(a) -> str:
    """Flugplatz in Flugrichtung (±20°, bis 80 km)."""
    if not _pos(a) or a.get("track") is None:
        return ""
    best = None
    for icao, pname, la, lo, _ in ereignisse.PLAETZE:
        d = _km(a["lat"], a["lon"], la, lo)
        if 3 < d < 80 and _wd(_peil(a["lat"], a["lon"], la, lo), a["track"]) < 20 and (best is None or d < best[0]):
            best = (d, pname)
    return best[1] if best else ""


def _ziel_spital(a) -> str:
    if not _pos(a) or a.get("track") is None:
        return ""
    best = None
    for s in _spitaeler_laden():
        if s["art"] != "spital":
            continue
        d = _km(a["lat"], a["lon"], s["lat"], s["lon"])
        if 2 < d < 60 and _wd(_peil(a["lat"], a["lon"], s["lat"], s["lon"]), a["track"]) < 6 and (best is None or d < best[0]):
            best = (d, s["name"])
    return _spital_kurz(best[1]) if best else ""


# ================================================================ Alarm: das Wichtigste des Moments

def alarm(cfg: dict, ac: list | None = None) -> dict | None:
    """Das grösste Ereignis im Umkreis, für die Meldeseite. dict(art, titel, zeile, fokus, partner, prio).
    Reihenfolge: Notfall, Intercept, Alarmstart, Patrouille Suisse / PC-7 Team, Helikopter ganz nah,
    Jet im Tiefflug nah."""
    if ac is None:
        import sources
        ac = sources.adsb(cfg)["aircraft"]
    lat, lon = cfg["lat"], cfg["lon"]
    r = cfg.get("map_radius_km", 40)
    nah = [a for a in ac if (a.get("dist_km") if a.get("dist_km") is not None else a.get("est_km") or 999) <= r * 1.5]
    kand = []
    for a in nah:
        if a.get("squawk") in ("7500", "7700") and not a.get("ground"):
            kand.append({"prio": 10, "art": "notfall", "fokus": a, "partner": [],
                         "titel": "ENTFÜHRUNG" if a["squawk"] == "7500" else "NOTFALL",
                         "zeile": f"{name(a)} SQUAWK {a['squawk']}"})
    for i in intercepts(nah):
        z, j = i["ziel"], i["jaeger"]
        kand.append({"prio": 9, "art": "intercept", "fokus": z, "partner": [j] if j else [], "jaeger": j,
                     "titel": f"INTERCEPT {z.get('reg') or name(z)}",
                     "zeile": (f"LUFTPOLIZEI, {kurzname(j).upper()} AM ZIEL" if j else "LUFTPOLIZEI IM EINSATZ")})
    jetzt = time.time()
    for e in ereignisse.letzte(6):
        if e["art"] == "alarmstart" and jetzt - e["t"] < 1200:
            a = next((x for x in ac if x["hex"] == e["hex"]), None)
            wo = f"ALARMSTART {e['ort'].upper()}" if e.get("ort") else "ALARMSTART"
            uhr = time.strftime("%H:%M", time.localtime(e["t"]))
            steig = f", STEIGT {e['steigrate']:,.0f}".replace(",", "'") + " FT/MIN" if e.get("steigrate") else ""
            kand.append({"prio": 8, "art": "alarmstart", "fokus": a, "partner": [], "titel": wo,
                         "zeile": f"LUFTPOLIZEI {uhr}{steig}", "ereignis": e})
            break
    for a in nah:
        if a.get("squawk") == "7600" and not a.get("ground") and not any(k["fokus"] is a for k in kand):
            kand.append({"prio": 8, "art": "notfall", "fokus": a, "partner": [], "titel": "FUNKAUSFALL",
                         "zeile": f"{name(a)} SQUAWK 7600"})
    gesehen = set()
    for h, v in verbaende(nah).items():
        if h in gesehen or v["art"] not in ("PATROUILLE SUISSE", "PC-7 TEAM"):
            continue
        gesehen |= set(v["hexe"])
        g = [a for a in nah if a["hex"] in v["hexe"]]
        f = min(g, key=lambda a: a.get("dist_km") or a.get("est_km") or 999)
        kand.append({"prio": 7, "art": "patrouille", "fokus": f, "partner": [a for a in g if a is not f],
                     "titel": v["art"], "zeile": f"{v['n']} × {v['typ'].upper()}", "verband": v})
    for a in nah:
        if not ist_heli(a) or a.get("ground") or not _pos(a):
            continue
        u = ueberflug(a, lat, lon)
        agl = ueber_grund(a)
        if u and (u["jetzt_km"] < 2.0 or (u["km"] < 1.5 and u["min"] < 2.5)) and (agl is None or agl < 3000):
            wann = f"DIREKT ÜBER {cfg.get('place_name', '').upper() or 'DEM STANDORT'}" if u["jetzt_km"] < 0.8 else (
                f"IN {max(1, round(u['min']))} MIN, {u['km']:.1f} KM".replace(".", ",") if u["min"] > 0.4
                else f"{u['jetzt_km']:.1f} KM".replace(".", ","))
            kand.append({"prio": 6 + (0.5 if ist_rega(a) else 0), "art": "heli", "fokus": a, "partner": [],
                         "titel": rettung_titel(a) if ist_rega(a) else "HELIKOPTER GANZ NAH",
                         "zeile": f"{kurzname(a).upper()} {name(a)}  ·  {wann}", "ueberflug": u})
    for a in nah:
        if a.get("ground") or not ist_jet(a):
            continue
        d = a["dist_km"] if a.get("dist_km") is not None else a.get("est_km")
        if a.get("alt_ft") is not None and a["alt_ft"] < 6000 and d is not None and d < 15:
            kand.append({"prio": 5, "art": "tiefflug", "fokus": a, "partner": [], "titel": "JET IM TIEFFLUG",
                         "zeile": f"{kurzname(a).upper()}  ·  {d:.0f} KM  ·  {a['alt_ft']:,.0f} FT".replace(",", "'")})
    if not kand:
        return None
    return max(kand, key=lambda k: (k["prio"], -((k["fokus"] or {}).get("dist_km") or 999)))
