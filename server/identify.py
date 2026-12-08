"""Identifikation aller Tracks über adsbdb.com (frei, ohne Schlüssel).

- Kennung (ICAO-Hex) -> Typ, Hersteller, Kennzeichen, Halter
- Rufzeichen -> Fluggesellschaft, Start- und Zielflughafen

Abfragen laufen in einem Hintergrund-Thread, damit das Bild nie wartet. Ergebnisse
(auch "nicht gefunden") landen in einer Datei und werden nicht erneut abgefragt;
Routen verfallen nach 12 Stunden, weil Rufzeichen je nach Tag andere Strecken fliegen.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HERE, "identifikation.json")
_UA = "epaper-display/0.1"
_lock = threading.Lock()
_q: "queue.Queue[tuple[str, str]]" = queue.Queue()
_offen: set = set()
_db: dict | None = None
_dirty = False


def _laden() -> dict:
    global _db
    if _db is None:
        try:
            with open(DATEI, encoding="utf-8") as f:
                _db = json.load(f)
        except (OSError, ValueError):
            _db = {}
        _db.setdefault("hex", {})
        _db.setdefault("cs", {})
    return _db


def _speichern() -> None:
    global _dirty
    with _lock:
        if not _dirty:
            return
        tmp = DATEI + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_db, f, ensure_ascii=False)
        os.replace(tmp, DATEI)
        _dirty = False


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8")).get("response")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _arbeiter():
    global _dirty
    while True:
        art, key = _q.get()
        try:
            if art == "hex":
                r = _get(f"https://api.adsbdb.com/v0/aircraft/{key}")
                a = r.get("aircraft") if isinstance(r, dict) else None
                e = {"t": time.time()}
                if a:
                    e.update(type=a.get("type") or "", icao_type=a.get("icao_type") or "",
                             maker=a.get("manufacturer") or "", reg=a.get("registration") or "",
                             owner=a.get("registered_owner") or "")
            else:
                r = _get(f"https://api.adsbdb.com/v0/callsign/{key}")
                fr = r.get("flightroute") if isinstance(r, dict) else None
                e = {"t": time.time()}
                if fr:
                    def ap(x):
                        return {"iata": x.get("iata_code") or "", "icao": x.get("icao_code") or "",
                                "city": x.get("municipality") or "", "name": x.get("name") or "",
                                "lat": x.get("latitude"), "lon": x.get("longitude"),
                                "land": x.get("country_name") or ""}
                    e.update(airline=(fr.get("airline") or {}).get("name", ""),
                             orig=ap(fr.get("origin") or {}), dest=ap(fr.get("destination") or {}))
            with _lock:
                _laden()[art][key] = e
                _dirty = True
        except Exception:
            pass   # Netz weg: beim nächsten Mal erneut versuchen
        finally:
            _offen.discard((art, key))
            time.sleep(0.5)   # schonend abfragen
            if _q.empty():
                _speichern()


threading.Thread(target=_arbeiter, daemon=True).start()


def _anfragen(art, key):
    if (art, key) not in _offen:
        _offen.add((art, key))
        _q.put((art, key))


def ergaenzen(a: dict) -> None:
    """Track mit allem anreichern, was bekannt ist; Unbekanntes im Hintergrund nachfragen."""
    db = _laden()
    h = a["hex"]
    e = db["hex"].get(h)
    if e is None:
        _anfragen("hex", h)
    elif e.get("reg") or e.get("icao_type"):
        a["reg"] = a["reg"] or e.get("reg", "")
        a["type"] = a["type"] or e.get("icao_type", "")
        a["type_long"] = e.get("type", "")
        a["maker"] = e.get("maker", "")
        a["owner"] = e.get("owner", "")
    cs = a.get("flight") or ""
    if cs:
        r = db["cs"].get(cs)
        if r is None or time.time() - r.get("t", 0) > 12 * 3600 or (r.get("orig") and "lat" not in r["orig"]):
            _anfragen("cs", cs)
        if r and r.get("orig"):
            a["route"] = (r["orig"], r["dest"])
            a["airline_name"] = r.get("airline", "")
