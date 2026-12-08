"""Helikopter-Landeplätze aus OpenStreetMap (Schweiz und Grenzgebiet) nach karte/spitaeler.json.

art: spital     Landeplatz eines Spitals (Name des Spitals)
     rega       Rega-Basis
     basis      Heliport oder Basis eines Helikopterunternehmens
     landeplatz übrige Landeplätze (Gebirgslandeplätze, Hütten, Firmen)
Quelle: OpenStreetMap-Mitwirkende, ODbL. Aufruf: python karte/landeplaetze_laden.py
"""
import json, math, os, re, time, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
BOX = "45.75,5.90,48.40,10.60"
Q = f"""[out:json][timeout:180];
(nwr["aeroway"~"^(helipad|heliport)$"]({BOX}););
out center tags;
(nwr["amenity"="hospital"]({BOX}););
out center tags;"""

SPITAL = re.compile(r"spital|hospital|h[oô]pital|klinik|clinic|krankenhaus|ospedale|clinique|kantonsspital|luks|inselspital", re.I)
BASIS = re.compile(r"heliport|basis\b|\bbase\b|air glaciers|air zermatt|swiss helicopter|bohag|air grischa|eliticino|heli-linth|heli gotthard|heli bernina|heli rezia|helisuisse", re.I)


def km(a, b, c, d):
    return 6371 * math.hypot(math.radians(c - a), math.radians(d - b) * math.cos(math.radians(a)))


def holen():
    for server in ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
                   "https://maps.mail.ru/osm/tools/overpass/api/interpreter"):
        try:
            req = urllib.request.Request(server, data=urllib.parse.urlencode({"data": Q}).encode(),
                                         headers={"User-Agent": "epaper-display/0.1"})
            return json.load(urllib.request.urlopen(req, timeout=240))["elements"]
        except Exception as e:
            print(server, e)
            time.sleep(5)
    raise SystemExit("keine Antwort")


def lage(e):
    if "lat" in e:
        return e["lat"], e["lon"]
    c = e.get("center")
    return (c["lat"], c["lon"]) if c else (None, None)


els = holen()
spitaeler, plaetze = [], []
for e in els:
    t = e.get("tags", {})
    la, lo = lage(e)
    if la is None:
        continue
    if t.get("amenity") == "hospital" and t.get("aeroway") is None:
        if t.get("name"):
            spitaeler.append((la, lo, t["name"]))
    else:
        plaetze.append((la, lo, t))

aus = []
for la, lo, t in plaetze:
    text = " ".join(t.get(k, "") for k in ("name", "operator", "description", "ref"))
    nah = min(spitaeler, key=lambda s: km(la, lo, s[0], s[1]), default=None)
    nah_km = km(la, lo, nah[0], nah[1]) if nah else 99
    if re.search(r"\brega\b|christoph|luftrettung|\bdrf\b|\badac\b", text, re.I):
        art, name = "rega", t.get("name") or ("Rega-Basis" if re.search(r"rega", text, re.I) else "Luftrettung")
    elif SPITAL.search(text) or nah_km <= 0.35 or t.get("emergency") == "yes" and nah_km <= 0.8:
        art = "spital"
        name = nah[2] if nah and nah_km <= 0.8 else (t.get("name") or "Spital")
    elif t.get("aeroway") == "heliport" or BASIS.search(text):
        art, name = "basis", t.get("name") or t.get("operator") or "Heliport"
    else:
        art, name = "landeplatz", t.get("name") or ""
    aus.append({"name": name, "art": art, "lat": round(la, 5), "lon": round(lo, 5)})

# doppelte Einträge (Knoten und Fläche desselben Platzes) zusammenlegen
aus.sort(key=lambda x: ("spital", "rega", "basis", "landeplatz").index(x["art"]))
fertig = []
for p in aus:
    if any(km(p["lat"], p["lon"], q["lat"], q["lon"]) < 0.12 for q in fertig):
        continue
    fertig.append(p)

ziel = os.path.join(HIER, "spitaeler.json")
with open(ziel, "w", encoding="utf-8") as f:
    json.dump({"quelle": "OpenStreetMap-Mitwirkende, ODbL", "plaetze": fertig}, f, ensure_ascii=False, indent=0)
from collections import Counter
print(len(fertig), Counter(p["art"] for p in fertig), os.path.getsize(ziel) // 1024, "kB")
