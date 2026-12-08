"""Ereignisse aus dem Verkehr: Starts, Landungen (Flugplatz oder Heli-Landeplatz im Gelände), Formationen,
dazu ein Gedächtnis für Transponder, die dauernd am Boden stehen, und die Tagesbilanz.

Wird bei jedem Datenabruf mit allen Kontakten gefüttert (sources.adsb ruft beobachten auf).
Gespeichert in ereignisse.json (die letzten 60 Tage) und boden.json.

Regeln
- Start: Kontakt taucht innert 4 km um einen Flugplatz auf oder hebt dort ab (Boden -> Luft), steigt
  und ist tiefer als Platzhöhe + 2500 ft.
- Landung: Kontakt war in den letzten 3 Minuten innert 4 km eines Platzes, sank und war tiefer als
  Platzhöhe + 1500 ft; danach meldet er «am Boden», wird sehr langsam oder verstummt (90 s).
- Heli-Landung im Gelände: Helikopter wird langsamer als 15 kt und ist tiefer als Gelände + 300 ft
  (oder meldet «am Boden») abseits der Flugplätze: Ort = nächster bekannter Ort oder Gipfel.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from datetime import datetime, date

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "ereignisse.json")
BODEN = os.path.join(HIER, "boden.json")
AKTIV = os.path.join(HIER, "aktivitaet.json")
JETPLAETZE = ("LSMP", "LSMM", "LSME")

# ICAO, Name, lat, lon, Platzhöhe ft
PLAETZE = [
    ("LSME", "Emmen", 47.092, 8.305, 1400), ("LSMA", "Alpnach", 46.944, 8.284, 1460),
    ("LSMM", "Meiringen", 46.743, 8.110, 1895), ("LSMP", "Payerne", 46.843, 6.915, 1465),
    ("LSZC", "Buochs", 46.974, 8.397, 1475), ("LSZH", "Zürich", 47.465, 8.549, 1416),
    ("LSZB", "Bern", 46.914, 7.499, 1674), ("LSZG", "Grenchen", 47.181, 7.417, 1411),
    ("LSMD", "Dübendorf", 47.398, 8.648, 1470), ("LSZA", "Lugano", 46.004, 8.911, 915),
    ("LSGG", "Genf", 46.238, 6.109, 1411), ("LFSB", "Basel-Mulhouse", 47.590, 7.529, 885),
]
HELI = ("EC", "AS3", "AS5", "H1", "H2", "R22", "R44", "R66", "B06", "B407", "A109", "A139", "A169", "S92", "NH90",
        "AW", "EH10", "SUPU")

_lock = threading.Lock()
_spur: dict[str, deque] = {}       # hex -> deque[(t, lat, lon, alt, gs, boden)]
_herkunft: dict[str, list] = {}    # hex -> [zuletzt gesehen, lat, lon]: Startort oder letzter Halt
_spur_lang: dict[str, deque] = {}  # hex -> deque[(t, lat, lon)], ein Punkt je 15 s, rund 20 Minuten
_info: dict[str, dict] = {}        # hex -> letzte Stammdaten (Name, Typ, Militär)
_gemeldet: dict[str, float] = {}   # (hex, art, platz) -> Zeit, gegen Doppelmeldungen
_zuletzt = 0.0
_liste: list | None = None
_boden: dict | None = None         # hex -> Sekunden, in denen er stumm ohne Höhe gehört wurde
_orte = None
_akt: dict | None = None           # Tag -> {"h": {Stunde: [hex]}, "hel": [hex], "hoch"/"schnell"/"tief": [Wert, Name]}
_stumm_hoehe: dict[str, deque] = {}  # hex -> deque[(t, alt)] für Kontakte ohne Position (Steigflug erkennen)


def _km(la1, lo1, la2, lo2) -> float:
    kx = 111.32 * math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((lo2 - lo1) * kx, (la2 - la1) * 110.57)


def ist_heli(typ: str, kategorie: str | None = None) -> bool:
    t = (typ or "").upper()
    return kategorie == "A7" or (bool(t) and t.startswith(HELI))


def _laden():
    global _liste
    if _liste is None:
        try:
            with open(DATEI, encoding="utf-8") as f:
                _liste = json.load(f)
        except (OSError, ValueError):
            _liste = []
    return _liste


def _speichern():
    grenze = time.time() - 60 * 86400
    _liste[:] = [e for e in _liste if e["t"] > grenze]
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_liste, f, ensure_ascii=False)
    os.replace(tmp, DATEI)


def _boden_laden() -> dict:
    global _boden
    if _boden is None:
        try:
            with open(BODEN, encoding="utf-8") as f:
                _boden = json.load(f)
        except (OSError, ValueError):
            _boden = {}
    return _boden


def bodentransponder(hexcode: str) -> bool:
    """Gehört seit über 20 Minuten stumm ohne Höhe: steht irgendwo (Hangar, Vorfeld, Werkstatt)."""
    return _boden_laden().get(hexcode, 0) > 1200


def orte_aussen() -> list:
    """Ortschaften in Südbaden und im Elsass (nur für Ortsangaben, nicht für die Karte)."""
    try:
        with open(os.path.join(HIER, "karte", "orte_aussen.json"), encoding="utf-8") as f:
            return [(o["name"], o["lat"], o["lon"]) for o in json.load(f)["orte"]]
    except (OSError, ValueError, KeyError):
        return []


def _ort(lat, lon) -> str:
    global _orte
    if _orte is None:
        try:
            with open(os.path.join(HIER, "karte", "namen.json"), encoding="utf-8") as f:
                d = json.load(f)
            _orte = [(o["name"], o["lat"], o["lon"]) for o in d["orte"]] + \
                    [(g["name"], g["lat"], g["lon"]) for g in d["gipfel"]]
        except (OSError, ValueError, KeyError):
            _orte = []
        _orte += orte_aussen()
    if not _orte:
        return ""
    n, la, lo = min(_orte, key=lambda o: _km(lat, lon, o[1], o[2]))
    d = _km(lat, lon, la, lo)
    return n if d < 2.5 else f"{d:.0f} km von {n}"


def _spital(lat, lon) -> str | None:
    """Landeplatz eines Spitals (aus OpenStreetMap) in 600 m Umkreis: dessen Kurzname."""
    try:
        import lagebild
        sp = lagebild.spital(lat, lon, 0.6)
        return sp["kurz"] if sp else None
    except Exception:
        return None


def _platz(lat, lon, r=4.0):
    best = min(PLAETZE, key=lambda p: _km(lat, lon, p[2], p[3]))
    return best if _km(lat, lon, best[2], best[3]) <= r else None


def _dienstfrei() -> bool:
    """Ausserhalb der Flugdienstzeiten der Jets (dann fliegt nur die Luftpolizei)."""
    try:
        import flugdienst
        return not flugdienst.lage()["jets_aktiv"]
    except Exception:
        return False


def _melden(h, art, ort, **zusatz):
    i = _info.get(h, {})
    if (art == "start" and zusatz.get("icao") in JETPLAETZE and i.get("mil") and not i.get("heli")
            and _dienstfrei()):
        art = "alarmstart"                 # Jet startet ausserhalb des Flugdienstes: Luftpolizei
    k = f"{h}|{art}|{ort}"
    jetzt = time.time()
    if jetzt - _gemeldet.get(k, 0) < 900:
        return
    _gemeldet[k] = jetzt
    e = {"t": int(jetzt), "hex": h, "art": art, "ort": ort, "name": i.get("name", h.upper()),
         "typ": i.get("typ", ""), "mil": i.get("mil", False), "heli": i.get("heli", False), **zusatz}
    _laden().append(e)
    _speichern()


def beobachten(ac: list) -> None:
    """Mit allen Kontakten eines Abrufs aufrufen; höchstens alle 5 Sekunden ausgewertet."""
    global _zuletzt
    jetzt = time.time()
    with _lock:
        if jetzt - _zuletzt < 5:
            return
        dt = jetzt - _zuletzt if _zuletzt else 0
        _zuletzt = jetzt
        boden = _boden_laden()
        gesehen = set()
        for a in ac:
            h = a["hex"]
            gesehen.add(h)
            if (a.get("mode_s_only") and a.get("alt_ft") is None and not a.get("type") and a.get("ca") != 5
                    and a.get("squawk") != "7777" and 0 < dt < 120):
                boden[h] = boden.get(h, 0) + dt
            if not a.get("ground"):
                _aktiv_merken(a, jetzt)
                _steigflug(a, jetzt)
            if a.get("lat") is None or a.get("lon") is None:
                continue
            _info[h] = {"name": a.get("flight") or a.get("reg") or h.upper(), "typ": a.get("type") or "",
                        "mil": bool(a.get("military")), "heli": ist_heli(a.get("type"), a.get("category"))}
            d = _spur.setdefault(h, deque(maxlen=60))
            d.append((jetzt, a["lat"], a["lon"], a.get("alt_ft"), a.get("gs"), bool(a.get("ground"))))
            _auswerten(h, d)
            hk = _herkunft.get(h)
            if hk is None or jetzt - hk[0] > 1800:          # neuer Flug: erster Punkt gilt als Herkunft
                _herkunft[h] = [jetzt, a["lat"], a["lon"]]
            else:
                hk[0] = jetzt
                if a.get("ground") or ((a.get("gs") or 0) < 25 and a.get("alt_ft") is not None
                                       and (_ueber_grund(a["lat"], a["lon"], a["alt_ft"]) or 9999) < 200):
                    hk[1], hk[2] = a["lat"], a["lon"]      # steht oder schwebt am Boden: letzter Halt
            dl = _spur_lang.setdefault(h, deque(maxlen=80))
            if not dl or jetzt - dl[-1][0] >= 15:
                dl.append((jetzt, a["lat"], a["lon"]))
        # verstummte Kontakte: Landung, wenn sie zuletzt tief im Anflug waren
        for h in [h for h in _spur if h not in gesehen]:
            d = _spur[h]
            if jetzt - d[-1][0] > 90:
                _verstummt(h, d)
                del _spur[h]
                _spur_lang.pop(h, None)
        for h in [h for h, hk in _herkunft.items() if jetzt - hk[0] > 3600]:
            del _herkunft[h]
        if int(jetzt) % 300 < 6:
            tmp = BODEN + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({k: round(v) for k, v in boden.items() if v > 60}, f)
            os.replace(tmp, BODEN)
            _aktiv_speichern()


def _auswerten(h, d):
    t, la, lo, alt, gs, boden = d[-1]
    p = _platz(la, lo)
    info = _info[h]
    if len(d) >= 2:
        t0, la0, lo0, alt0, gs0, boden0 = d[-2]
        steigt = alt is not None and alt0 is not None and alt - alt0 > 150
        sinkt = alt is not None and alt0 is not None and alt0 - alt > 100
        # Start: am Boden -> in der Luft, oder steigend tief über dem Platz
        if p and ((boden0 and not boden) or (steigt and alt is not None and alt < p[4] + 2500)):
            _melden(h, "start", p[1], icao=p[0])
        # Landung: meldet am Boden oder sehr langsam nach Sinkflug am Platz
        if p and not boden0 and (boden or (gs is not None and gs < 40 and alt is not None and alt < p[4] + 800)):
            _melden(h, "landung", p[1], icao=p[0])
        # Heli im Gelände
        if info["heli"] and not p and gs is not None and gs < 15 and (boden or (alt is not None and _ueber_grund(la, lo, alt) < 300)):
            sp = _spital(la, lo)
            if sp:
                _melden(h, "landung", sp, heli=True, spital=True)
            else:
                _melden(h, "landung", _ort(la, lo), heli=True, gelaende=True)
        if info["heli"] and not p and boden0 and not boden:
            _melden(h, "start", _ort(la, lo), heli=True, gelaende=True)
    elif p and alt is not None and alt < p[4] + 1500 and not boden:
        # neu aufgetaucht, tief über einem Platz: gerade gestartet
        _melden(h, "start", p[1], icao=p[0])


def _verstummt(h, d):
    t, la, lo, alt, gs, boden = d[-1]
    p = _platz(la, lo, 5.0)
    if not p or boden:
        return
    tief = alt is not None and alt < p[4] + 1500
    sank = len(d) >= 2 and d[-2][3] is not None and alt is not None and d[-2][3] > alt
    if tief and sank:
        _melden(h, "landung", p[1], icao=p[0])


def _ueber_grund(lat, lon, alt_ft) -> float:
    """Höhe über Gelände in ft (Geländehöhe aus dem Relief-Höhenmodell)."""
    try:
        import relief
        z = relief.hoehe_bei(lat, lon)
    except Exception:
        z = None
    return alt_ft - (z or 0) * 3.281


def neueste(hexcode: str, max_alter: float = 900) -> dict | None:
    """Jüngstes Ereignis eines Kontakts (z. B. für «GELANDET ALPNACH 14:02»)."""
    grenze = time.time() - max_alter
    for e in reversed(_laden()):
        if e["t"] < grenze:
            break
        if e["hex"] == hexcode:
            return e
    return None


def letzte(n: int = 6, nur_spannend: bool = True) -> list:
    out = []
    for e in reversed(_laden()):
        if nur_spannend and not (e.get("mil") or e.get("heli") or e.get("icao") in ("LSME", "LSMA", "LSMM", "LSMP", "LSZC")):
            continue
        out.append(e)
        if len(out) >= n:
            break
    return out


def bilanz(tag: date) -> dict:
    """Zählt die Ereignisse eines Tages: Jets, Helis, Starts, Landungen, erster und letzter Militärkontakt."""
    t0 = datetime(tag.year, tag.month, tag.day).timestamp()
    es = [e for e in _laden() if t0 <= e["t"] < t0 + 86400]
    mil = [e for e in es if e.get("mil")]
    lw = [e for e in es if e.get("mil") or e.get("heli")]
    v = _akt_laden().get(tag.isoformat(), {})
    gesehen = set().union(*[set(x) for x in v.get("h", {}).values()]) if v.get("h") else set()
    return {
        "starts": sum(e["art"] in ("start", "alarmstart") for e in lw), "landungen": sum(e["art"] == "landung" for e in lw),
        "mil": len({e["hex"] for e in mil} | gesehen), "heli": len({e["hex"] for e in es if e.get("heli")} | set(v.get("hel", []))),
        "alarm": sum(e["art"] == "alarmstart" for e in es),
        "erster": min((e["t"] for e in mil), default=None), "letzter": max((e["t"] for e in mil), default=None),
    }


def flugbetrieb_ab() -> str | None:
    """Aus den letzten 4 Wochen: Uhrzeit, ab der an Werktagen gleichen Typs meist Militär fliegt (Median der
    ersten Militär-Ereignisse). None, solange zu wenig gelernt ist."""
    heute = datetime.now()
    erste = {}
    for e in _laden():
        if not e.get("mil"):
            continue
        d = datetime.fromtimestamp(e["t"])
        if (heute - d).days > 28 or d.date() == heute.date() or (d.weekday() < 5) != (heute.weekday() < 5):
            continue
        m = d.hour * 60 + d.minute
        erste[d.date()] = min(erste.get(d.date(), 9999), m)
    if len(erste) < 4:
        return None
    w = sorted(erste.values())[len(erste) // 2]
    return f"{w // 60:02d}:{(w % 60) // 15 * 15:02d}"


# ---------------------------------------------------------------- Alarmstart ohne Position

def _ist_mil(a) -> bool:
    """Militär laut Datenbank oder stummer Kontakt mit Höhe (in der Schweiz senden Zivile alle ADS-B)."""
    if a.get("squawk") == "7777":
        return False   # Prüftransponder am Boden
    if a.get("military") or a["hex"].startswith("4b7f"):
        return True
    return bool(a.get("mode_s_only") and not a.get("type") and a.get("alt_ft") is not None)


def _steigflug(a, jetzt):
    """Stummer Militärkontakt steigt in zwei Minuten um über 7000 ft von unter 12'000 ft weg:
    ausserhalb des Flugdienstes ist das ein Alarmstart der Luftpolizei."""
    if a.get("lat") is not None or a.get("alt_ft") is None or not _ist_mil(a):
        return
    h = a["hex"]
    d = _stumm_hoehe.setdefault(h, deque(maxlen=40))
    if d and jetzt - d[-1][0] < 4:
        return
    d.append((jetzt, a["alt_ft"]))
    alt = [(t, z) for t, z in d if jetzt - t <= 150]
    if len(alt) < 3:
        return
    z0 = min(z for _, z in alt)
    t0 = next(t for t, z in alt if z == z0)
    if z0 < 12000 and a["alt_ft"] - z0 >= 7000 and jetzt > t0 and _dienstfrei():
        rate = (a["alt_ft"] - z0) / (jetzt - t0) * 60
        _info.setdefault(h, {"name": a.get("flight") or a.get("reg") or h.upper(), "typ": a.get("type") or "",
                             "mil": True, "heli": False})
        _melden(h, "alarmstart", "", steigrate=round(rate, -2))
    for k in [k for k, v in _stumm_hoehe.items() if jetzt - v[-1][0] > 900]:
        del _stumm_hoehe[k]


# ---------------------------------------------------------------- Tätigkeit je Stunde, Rekorde

def _akt_laden() -> dict:
    global _akt
    if _akt is None:
        try:
            with open(AKTIV, encoding="utf-8") as f:
                _akt = json.load(f)
        except (OSError, ValueError):
            _akt = {}
    return _akt


def _aktiv_merken(a, jetzt):
    akt = _akt_laden()
    d = datetime.fromtimestamp(jetzt)
    tag = akt.setdefault(d.date().isoformat(), {"h": {}, "hel": []})
    name = a.get("flight") or a.get("reg") or a["hex"].upper()
    if ist_heli(a.get("type"), a.get("category")) and (a.get("military") or a["hex"].startswith("4b")):
        if a["hex"] not in tag["hel"]:
            tag["hel"].append(a["hex"])
        return
    if not _ist_mil(a):
        return
    st = tag["h"].setdefault(str(d.hour), [])
    if a["hex"] not in st:
        st.append(a["hex"])
    alt, gs = a.get("alt_ft"), a.get("gs")
    if alt:
        if alt > (tag.get("hoch") or [0])[0]:
            tag["hoch"] = [alt, name]
        if alt < (tag.get("tief") or [99999])[0]:
            tag["tief"] = [alt, name]
    if gs and gs > (tag.get("schnell") or [0])[0]:
        tag["schnell"] = [round(gs), name]


def _aktiv_speichern():
    akt = _akt_laden()
    grenze = (datetime.now().date().toordinal() - 70)
    for k in [k for k in akt if date.fromisoformat(k).toordinal() < grenze]:
        del akt[k]
    tmp = AKTIV + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(akt, f)
    os.replace(tmp, AKTIV)


def stunden(tag: date) -> list:
    """Anzahl verschiedener Militärkontakte je Stunde (0 bis 23) an diesem Tag."""
    h = _akt_laden().get(tag.isoformat(), {}).get("h", {})
    return [len(h.get(str(i), [])) for i in range(24)]


def profil(werktag: bool, tage: int = 28) -> list | None:
    """Gelerntes Tagesprofil: mittlere Militärkontakte je Stunde an Werktagen (oder Wochenenden) der letzten
    Wochen. None, solange weniger als drei solche Tage aufgezeichnet sind."""
    heute = datetime.now().date()
    summe, n = [0.0] * 24, 0
    for k, v in _akt_laden().items():
        d = date.fromisoformat(k)
        if d >= heute or (heute - d).days > tage or (d.weekday() < 5) != werktag:
            continue
        n += 1
        for i in range(24):
            summe[i] += len(v.get("h", {}).get(str(i), []))
    return [x / n for x in summe] if n >= 3 else None


def woche(montag: date) -> dict:
    """Bilanz einer Kalenderwoche (Montag bis Sonntag) aus Ereignissen und Stundenaufzeichnung."""
    from collections import Counter
    akt = _akt_laden()
    t0 = datetime(montag.year, montag.month, montag.day).timestamp()
    es = [e for e in _laden() if t0 <= e["t"] < t0 + 7 * 86400]
    tage, jets_alle, hel_alle, stunden_sum = [], set(), set(), [0] * 24
    rek = {}
    nacht = set()
    for i in range(7):
        d = date.fromordinal(montag.toordinal() + i)
        v = akt.get(d.isoformat(), {})
        h = v.get("h", {})
        js = set().union(*[set(x) for x in h.values()]) if h else set()
        jets_alle |= js
        hel_alle |= set(v.get("hel", []))
        for k, x in h.items():
            stunden_sum[int(k)] += len(x)
            if int(k) >= 18 or int(k) < 6:
                nacht |= set(x)
        for r in ("hoch", "schnell"):
            if v.get(r) and v[r][0] > rek.get(r, [0])[0]:
                rek[r] = v[r] + [d.isoformat()]
        if v.get("tief") and v["tief"][0] < rek.get("tief", [99999])[0]:
            rek["tief"] = v["tief"] + [d.isoformat()]
        te = [e for e in es if datetime.fromtimestamp(e["t"]).date() == d]
        tage.append({"tag": d, "jets": len(js), "helis": len(set(v.get("hel", []))),
                     "bewegungen": sum(1 for e in te if e.get("mil") or e.get("heli")), "erfasst": d.isoformat() in akt})
    lw = [e for e in es if e.get("mil") or e.get("heli")]
    plaetze = Counter(e["ort"] for e in lw if e.get("icao"))
    namen = Counter(e["name"] for e in lw if e.get("name") and not e["name"].startswith("4B"))
    return {"tage": tage, "jets": len(jets_alle), "helis": len(hel_alle), "nacht": len(nacht),
            "starts": sum(e["art"] in ("start", "alarmstart") for e in lw),
            "landungen": sum(e["art"] == "landung" for e in lw),
            "alarm": sum(e["art"] == "alarmstart" for e in es), "stunden": stunden_sum, "rekorde": rek,
            "plaetze": plaetze.most_common(4), "namen": namen.most_common(3)}
