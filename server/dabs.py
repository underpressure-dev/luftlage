"""DABS (Daily Airspace Bulletin Switzerland, skyguide): aktive Sperr- und Schiessgebiete, «MIL OFF».

Quelle: das öffentliche DABS-Archiv des Schweizerischen Hängegleiter-Verbands, eine Kopie der
skyguide-PDF (airspace.shv-fsvl.ch/dabs-archive/JJMMTT/<Version>). Je Tag gibt es mehrere Versionen;
genommen wird die neueste. Gespeichert unter server/dabs/, nach dem ersten Abruf wird nur noch alle zwei
Stunden geprüft, ob eine neuere Version da ist (ein kleiner Abruf).

Tabellenzeile: Kennung, Zeit (UTC), Untergrenze, Obergrenze, Mittelpunkt, Radius, NOTAM-Text.
"""
from __future__ import annotations

import io
import json
import os
import re
import time
import urllib.request
from datetime import date, datetime, timezone

import sources

HIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dabs")
URL = "https://airspace.shv-fsvl.ch/dabs-archive/{d}/{v}"
_cache: dict = {}

GRENZE = r"(?:GND|FL\d+|\d+m\s*/\s*\d+ft|UNL)"
ZEILE = re.compile(r"^\s*(\S+)\s+(\d{4})\s*-\s*(\d{4})\s+(" + GRENZE + r")\s+(?:(" + GRENZE + r")\s+)?"
                   r"(\d{6}[NS])\s+(\d{7}[EW])\s+([\d.]+)KM\s*/\s*[\d.]+NM\s*(.*)$")
NUR_GRENZE = re.compile(r"^\s+(" + GRENZE + r")\s*$")
ZEIT2 = re.compile(r"^\s{5,}(\d{4})\s*-\s*(\d{4})\s+(.*)$")


def _hole(d: str, v: int) -> bytes | None:
    req = urllib.request.Request(URL.format(d=d, v=v), headers={"User-Agent": sources._UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            daten = r.read()
    except Exception:
        return None
    return daten if daten[:5] == b"%PDF-" else None


def _pdf(tag: date) -> tuple[bytes | None, int]:
    os.makedirs(HIER, exist_ok=True)
    d = tag.strftime("%y%m%d")
    meta_p = os.path.join(HIER, f"{d}.json")
    meta = {}
    if os.path.exists(meta_p):
        with open(meta_p, encoding="utf-8") as f:
            meta = json.load(f)
    v = meta.get("version", 0)
    pfad = os.path.join(HIER, f"{d}_{v}.pdf")
    if v and time.time() - meta.get("geprueft", 0) < 7200 and os.path.exists(pfad):
        with open(pfad, "rb") as f:
            return f.read(), v
    neu = None
    probe = v + 1
    while probe <= 9:
        daten = _hole(d, probe)
        if not daten:
            break
        neu, v = daten, probe
        probe += 1
    if neu:
        with open(os.path.join(HIER, f"{d}_{v}.pdf"), "wb") as f:
            f.write(neu)
        for alt in os.listdir(HIER):                      # ältere Tage und Versionen aufräumen
            heute = datetime.now(timezone.utc).strftime("%y%m%d")
            if alt.endswith(".pdf") and (alt[:6] < heute or (alt[:6] == d and alt != f"{d}_{v}.pdf")):
                try:
                    os.remove(os.path.join(HIER, alt))
                except OSError:
                    pass
    with open(meta_p, "w", encoding="utf-8") as f:
        json.dump({"version": v, "geprueft": time.time()}, f)
    pfad = os.path.join(HIER, f"{d}_{v}.pdf")
    if v and os.path.exists(pfad):
        with open(pfad, "rb") as f:
            return f.read(), v
    return None, 0


def _text(daten: bytes) -> str:
    """PDF als Text mit erhaltenen Spalten: pypdf (ab Version 4), sonst pdftotext (poppler-utils)."""
    try:
        import pypdf
        r = pypdf.PdfReader(io.BytesIO(daten))
        return "\n".join(p.extract_text(extraction_mode="layout") for p in r.pages)
    except (ImportError, TypeError):
        import subprocess
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(daten)
        try:
            return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, check=True,
                                  timeout=30).stdout.decode("utf-8", "replace")
        finally:
            os.remove(f.name)


def _grad(s: str) -> float:
    if s[-1] in "NS":
        g, m, sek = int(s[0:2]), int(s[2:4]), int(s[4:6])
    else:
        g, m, sek = int(s[0:3]), int(s[3:5]), int(s[5:7])
    w = g + m / 60 + sek / 3600
    return -w if s[-1] in "SW" else w


def _hoehe_ft(s: str) -> int | None:
    if s == "GND":
        return 0
    if s.startswith("FL"):
        return int(s[2:]) * 100
    m = re.search(r"(\d+)ft", s)
    return int(m.group(1)) if m else None


def gebiete(tag: date | None = None) -> dict:
    """{'version', 'gebiete': [...], 'mil_off': [(von, bis)], 'fehler'}; Zeiten als Minuten UTC."""
    tag = tag or datetime.now(timezone.utc).date()
    k = tag.isoformat()
    hit = _cache.get(k)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    out = {"version": 0, "gebiete": [], "mil_off": [], "fehler": None}
    try:
        daten, v = _pdf(tag)
        if not daten:
            out["fehler"] = "kein DABS"
        else:
            text = _text(daten)
            out["version"] = v
            letzt = None
            zeilen = text.splitlines()
            for nr, z in enumerate(zeilen):
                m = ZEILE.match(z)
                if m:
                    kenn, t0, t1, unten, oben, la, lo, km, txt = m.groups()
                    if not oben:   # pdftotext setzt die Obergrenze manchmal eine Zeile höher
                        for vor in zeilen[max(0, nr - 2):nr][::-1]:
                            g = NUR_GRENZE.match(vor)
                            if g:
                                oben = g.group(1)
                                break
                        oben = oben or "UNL"
                    letzt = {"kennung": kenn, "zeiten": [(int(t0[:2]) * 60 + int(t0[2:]), int(t1[:2]) * 60 + int(t1[2:]))],
                             "unten_ft": _hoehe_ft(unten.replace(" ", "")), "oben_ft": _hoehe_ft(oben.replace(" ", "")),
                             "lat": _grad(la), "lon": _grad(lo), "radius_km": float(km), "text": txt.strip()}
                    out["gebiete"].append(letzt)
                    continue
                m = ZEIT2.match(z)
                if m and letzt:
                    t0, t1, rest = m.groups()
                    letzt["zeiten"].append((int(t0[:2]) * 60 + int(t0[2:]), int(t1[:2]) * 60 + int(t1[2:])))
                    letzt["text"] += " " + rest.strip()
                elif letzt and z.strip() and len(z) - len(z.lstrip()) > 60:
                    letzt["text"] += " " + z.strip()          # Fortsetzung der NOTAM-Spalte
            for g in out["gebiete"]:
                g["text"] = re.sub(r"\s+", " ", g["text"])
                if "MIL OFF" in g["text"]:
                    out["mil_off"] += g["zeiten"]
            out["gebiete"] = [g for g in out["gebiete"] if "MIL OFF" not in g["text"]]
    except Exception as e:
        out["fehler"] = f"{type(e).__name__}: {e}"[:100]
    _cache[k] = (time.time(), out)
    return out


def _jetzt_utc_min() -> int:
    t = datetime.now(timezone.utc)
    return t.hour * 60 + t.minute


def aktiv(g: dict, minute: int | None = None) -> bool:
    m = _jetzt_utc_min() if minute is None else minute
    return any(a <= m <= b for a, b in g["zeiten"])


def name(g: dict) -> str:
    """Kurzname aus dem NOTAM-Text, z. B. «Hinterrhein», «Isone 1», «Eriswil»."""
    t = g["text"]
    m = re.search(r"R-AREA (?:LS\w+ )?([A-ZÄÖÜ][A-ZÄÖÜ\- ]+?)(?: \d)? (?:ACT|ESTABLISHED)", t)
    if m:
        return m.group(1).strip().title()
    return g["kennung"]


def grund(g: dict) -> str:
    t = g["text"]
    for k, v in (("FRNG", "Schiessen"), ("MIL UAV", "Militärdrohne"), ("UAV", "Drohne"), ("UNMANNED", "Drohne"),
                 ("HELIKITE", "Fesselballon"), ("PJE", "Fallschirm"), ("PARA", "Fallschirm"), ("AEROBATIC", "Kunstflug"),
                 ("AIR SHOW", "Flugshow"), ("FLYING DISPLAY", "Flugshow"), ("BLASTING", "Sprengung"), ("WX", "Wettermessung")):
        if k in t:
            return v
    return "Sperrgebiet"


def mil_off_jetzt() -> bool | None:
    """True: Militärflugbetrieb laut DABS jetzt aus. None: unbekannt."""
    d = gebiete()
    if d["fehler"]:
        return None
    m = _jetzt_utc_min()
    return any(a <= m <= b for a, b in d["mil_off"])


def _lokal(minute_utc: int) -> str:
    t = datetime.now(timezone.utc).replace(hour=minute_utc // 60, minute=minute_utc % 60, second=0, microsecond=0)
    return t.astimezone().strftime("%H:%M")


def lage(tag: date | None = None) -> dict:
    """Militärische Lage des Tages aus dem DABS, für Anzeige aufbereitet (Ortszeit)."""
    d = gebiete(tag)
    out = {"fehler": d["fehler"], "mil_off": d["mil_off"], "nacht_jet": [], "nacht_heli": [], "heli_gebiete": [],
           "lokal": [], "text": None}
    if d["fehler"]:
        return out
    for g in d["gebiete"]:
        t = g["text"]
        if "MIL NGT FLT" in t and "JET" in t:
            out["nacht_jet"] += g["zeiten"]
        elif "MIL NGT FLT" in t and "HEL" in t:
            out["nacht_heli"] += g["zeiten"]
            m = re.search(r"TRG AREAS:(.*?)(?:REF|$)", t)
            if m:
                out["heli_gebiete"] = [x.strip().title() for x in re.split(r"[ !]+(?=[A-Z])", m.group(1).replace("!", " "))
                                       if x.strip()]
        elif g["radius_km"] < 60:
            out["lokal"].append(g)
    m = _jetzt_utc_min()
    if out["nacht_jet"]:
        a, b = out["nacht_jet"][0]
        out["text"] = f"Nachtflug Jets {_lokal(a)} bis {_lokal(b)}"
    elif out["mil_off"] and any(a <= m <= b or a > m for a, b in out["mil_off"]):
        out["text"] = "MIL OFF, Luftwaffe fliegt nicht"
    elif out["lokal"]:
        g = out["lokal"][0]
        out["text"] = f"{grund(g)} {name(g)} {_lokal(g['zeiten'][0][0])} bis {_lokal(g['zeiten'][-1][1])}"
    return out


def nachtflug_jet_jetzt() -> bool:
    l = lage()
    m = _jetzt_utc_min()
    return any(a <= m <= b for a, b in l["nacht_jet"])
