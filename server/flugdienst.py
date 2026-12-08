"""Flugdienst der Luftwaffe: Wann und wo geflogen wird, aus öffentlichen Angaben.

1. Flugbetriebszeiten der Schweizer Luftwaffe (vtg.admin.ch, «Flugbetriebszeiten»):
   Kampfflugzeuge Mo-Fr 08:30-12:00 und 13:30-17:00. Nachtflug Jets: Montagabend (Reserve Dienstag),
   Oktober bis Ende März, bis 22:00. Propeller und Helikopter Mo-Fr 07:30-12:00 und 13:15-17:00,
   Nachtflug Oktober bis März 17:00-22:00 (April, Mai, August, September 20:30-23:00);
   Payerne und Locarno Mo/Di, Emmen und Dübendorf Mo-Do, Alpnach Mi/Do.
   Luftpolizei (QRA) und Rettung jederzeit, unangekündigt.
2. Meldungen der Militärflugplätze mit Datum, z. B. «08.12.26: Kein geplanter Jet-Flugbetrieb» (Meiringen).
   Alle sechs Stunden abgefragt, in flugdienst.json gespeichert.
3. DABS des Tages (dabs.py): MIL OFF, Nachtflug Jets und Helis.
4. Feiertage (himmel.py): an allgemeinen Feiertagen kein Ausbildungsflugbetrieb.
"""
from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.request
from datetime import date, datetime, timedelta

import sources

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "flugdienst.json")
SEITEN = {
    "LSMM": "https://www.vtg.admin.ch/de/militaerflugplatz-meiringen",
    "LSMP": "https://www.vtg.admin.ch/de/militaerflugplatz-payerne",
    "LSME": "https://www.vtg.admin.ch/de/militarflugplatz-emmen",
    "LSMA": "https://www.vtg.admin.ch/de/militarflugplatz-alpnach",
}
NAMEN = {"LSMM": "Meiringen", "LSMP": "Payerne", "LSME": "Emmen", "LSMA": "Alpnach"}
JET = [(8 * 60 + 30, 12 * 60), (13 * 60 + 30, 17 * 60)]
PROP = [(7 * 60 + 30, 12 * 60), (13 * 60 + 15, 17 * 60)]
MELDUNG = re.compile(r"(\d{2})\.(\d{2})\.(\d{2})(?:\s*[-–]\s*(\d{2})\.(\d{2})\.(\d{2}))?\s*:\s*([^<\n]{3,120})")
_mem = {"t": 0, "d": None}


def _laden_netz() -> dict:
    meldungen = []
    for icao, url in SEITEN.items():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": sources._UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                s = r.read().decode("utf-8", "replace")
        except Exception:
            continue
        s = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
        t = html.unescape(re.sub(r"<[^>]+>", "\n", s))
        for m in MELDUNG.finditer(t):
            d0 = date(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))
            d1 = date(2000 + int(m.group(6)), int(m.group(5)), int(m.group(4))) if m.group(4) else d0
            meldungen.append({"platz": icao, "von": d0.isoformat(), "bis": d1.isoformat(), "text": m.group(7).strip()})
    return {"zeit": time.time(), "meldungen": meldungen}


def meldungen() -> list:
    if _mem["d"] and time.time() - _mem["t"] < 1800:
        return _mem["d"]["meldungen"]
    d = None
    if os.path.exists(DATEI):
        try:
            with open(DATEI, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = None
    if not d or time.time() - d.get("zeit", 0) > 6 * 3600:
        neu = _laden_netz()
        if neu["meldungen"] or not d:
            d = neu
            with open(DATEI, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
    _mem.update(t=time.time(), d=d)
    return d["meldungen"]


def meldungen_fuer(tag: date) -> list:
    iso = tag.isoformat()
    return [m for m in meldungen() if m["von"] <= iso <= m["bis"]]


def _kein_jet(tag: date) -> set:
    """Plätze ohne Jetbetrieb an diesem Tag laut Meldung."""
    return {m["platz"] for m in meldungen_fuer(tag) if re.search(r"kein\w* .*jet", m["text"], re.I)}


NATIONAL = {"Neujahr", "Berchtoldstag", "Karfreitag", "Ostermontag", "Auffahrt", "Pfingstmontag", "Bundesfeier",
            "Weihnachten", "Stephanstag"}


def _feiertag(tag: date) -> str | None:
    """Nur eidgenössische Feiertage zählen für die Luftwaffe, kantonale (z. B. Mariä Empfängnis) nicht."""
    import himmel
    for d, name, frei in himmel.feiertage(tag.year):
        if d == tag and name in NATIONAL:
            return name
    return None


def _minute(t: datetime) -> int:
    return t.hour * 60 + t.minute


def lage(jetzt: datetime | None = None) -> dict:
    """Stand jetzt: fliegen Jets? wo nicht? nächster Block? Nachtflug?"""
    jetzt = jetzt or datetime.now()
    tag = jetzt.date()
    m = _minute(jetzt)
    werktag = tag.weekday() < 5
    winter = tag.month >= 10 or tag.month <= 3
    ft = _feiertag(tag)
    try:
        import dabs
        dl = dabs.lage(tag) if tag != date.today() else dabs.lage()
    except Exception:
        dl = None
    mil_off = bool(dl and not dl["fehler"] and dl["mil_off"])
    nacht_jet_dabs = bool(dl and dl["nacht_jet"])
    ohne = _kein_jet(tag)
    plaetze_jet = [p for p in ("LSMP", "LSMM", "LSME") if p not in ohne]

    tagdienst = werktag and not ft and not mil_off and bool(plaetze_jet)
    block = next((b for b in JET if b[0] <= m < b[1]), None) if tagdienst else None
    nacht = False
    nacht_bis = None
    if nacht_jet_dabs:
        a, b = dl["nacht_jet"][0]
        import dabs as _d
        nacht_bis = _d._lokal(b)
        nacht = True
    elif winter and tag.weekday() == 0 and not ft and not mil_off:
        nacht, nacht_bis = True, "22:00"            # Montagabend laut Plan (Reserve Dienstag)

    if block:
        status = f"Jet-Flugdienst bis {block[1] // 60:02d}:{block[1] % 60:02d}"
        aktiv = True
    elif tagdienst and m < JET[0][0]:
        status, aktiv = "Jets ab 08:30", False
    elif tagdienst and JET[0][1] <= m < JET[1][0]:
        status, aktiv = "Mittagspause, Jets ab 13:30", False
    elif nacht and m >= 17 * 60 and nacht_bis and m < int(nacht_bis[:2]) * 60 + int(nacht_bis[3:]):
        status, aktiv = f"Nachtflug Jets bis {nacht_bis}", True
    elif nacht and m < 17 * 60 and werktag:
        status, aktiv = f"Heute Nachtflug bis {nacht_bis}", False
    elif ft:
        status, aktiv = f"{ft}: kein Flugdienst", False
    elif mil_off:
        status, aktiv = "MIL OFF: Luftwaffe fliegt nicht", False
    elif not werktag:
        status, aktiv = "Wochenende: nur Luftpolizei", False
    else:
        status, aktiv = "Feierabend: nur Luftpolizei", False
    hinweise = [f"{NAMEN.get(x['platz'], x['platz'])}: {x['text']}" for x in meldungen_fuer(tag)]
    # Blöcke des Tages für die Zeitleiste: (von, bis in Minuten, Art)
    bloecke = []
    if werktag and not ft and not mil_off:
        bloecke += [(a, b, "prop") for a, b in PROP]
    if tagdienst:
        bloecke += [(a, b, "jet") for a, b in JET]
    if nacht and nacht_bis:
        von = 17 * 60
        if nacht_jet_dabs:
            import dabs as _d
            v = _d._lokal(dl["nacht_jet"][0][0])
            von = int(v[:2]) * 60 + int(v[3:])
        bloecke.append((von, int(nacht_bis[:2]) * 60 + int(nacht_bis[3:]), "nacht"))
    return {"status": status, "jets_aktiv": aktiv, "plaetze_jet": plaetze_jet, "ohne_jet": sorted(ohne),
            "nacht": nacht, "hinweise": hinweise, "feiertag": ft, "mil_off": mil_off, "bloecke": bloecke}


# Pisten der Jetplätze: Richtung der ersten Zahl, Startrichtung in Worten (gestartet wird gegen den Wind)
PISTEN = {"LSME": (40, "Nordost", "Südwest"), "LSMM": (100, "Ost", "West"), "LSMP": (50, "Nordost", "Südwest")}


def _uhr(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def laerm(cfg: dict, jetzt: datetime | None = None) -> dict:
    """Lärmprognose für heute: Sätze für das Tagesblatt.
    titel: «Jetlärm 08:30 bis 12:00 und 13:30 bis 17:00» oder «Heute kein Jetbetrieb»;
    zusatz: Startrichtung Emmen aus dem Windvorhersage-Mittel der Jetblöcke, sonst die Platzmeldung."""
    jetzt = jetzt or datetime.now()
    l = lage(jetzt)
    jet = [(a, b) for a, b, art in l["bloecke"] if art == "jet"]
    nacht = [(a, b) for a, b, art in l["bloecke"] if art == "nacht"]
    if jet:
        titel = "Jetlärm " + " und ".join(f"{_uhr(a)} bis {_uhr(b)}" for a, b in jet)
        if nacht:
            titel += f", nachts bis {_uhr(nacht[0][1])}"
    elif nacht:
        titel = f"Nachtflug Jets {_uhr(nacht[0][0])} bis {_uhr(nacht[0][1])}"
    elif l["feiertag"]:
        titel = f"{l['feiertag']}: kein Jetbetrieb"
    elif l["mil_off"]:
        titel = "MIL OFF: kein Jetbetrieb"
    else:
        titel = "Heute kein Jetbetrieb, nur Luftpolizei"
    zusatz = ""
    if (jet or nacht) and "LSME" in l["plaetze_jet"]:
        try:
            w = sources.weather(cfg)["data"]["hourly"]
            stunden = {h for a, b in (jet + nacht) for h in range(a // 60, (b + 59) // 60)}
            tag = jetzt.strftime("%Y-%m-%d")
            ws = [(w["wind_speed_10m"][i], w["wind_direction_10m"][i]) for i, t in enumerate(w["time"])
                  if t[:10] == tag and int(t[11:13]) in stunden]
            import math
            u = sum(v * math.sin(math.radians(r)) for v, r in ws)
            n = sum(v * math.cos(math.radians(r)) for v, r in ws)
            staerke = math.hypot(u, n) / max(1, len(ws))
            if ws and staerke >= 7:                                   # unter etwa 4 kt entscheidet der Platz
                von = math.degrees(math.atan2(u, n)) % 360
                hdg, a, b = PISTEN["LSME"]
                richt = a if abs((von - hdg + 540) % 360 - 180) < 90 else b
                zusatz = f"Starts Emmen Richtung {richt}, Wind aus {round(von / 10) * 10:03.0f}°"
        except Exception:
            pass
    if not zusatz and l["hinweise"]:
        zusatz = l["hinweise"][0]
    elif not zusatz and jet:
        zusatz = "Plätze: " + ", ".join(NAMEN[p] for p in l["plaetze_jet"])
    return {"titel": titel, "zusatz": zusatz, "lage": l}


def aktive_jetplaetze(jetzt: datetime | None = None) -> list:
    """Für die Ortung stummer Jets: Plätze, die heute laut Plan Jetbetrieb haben (sonst alle)."""
    l = lage(jetzt)
    return l["plaetze_jet"] or ["LSMP", "LSMM", "LSME"]
