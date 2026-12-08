"""Ortschaften in Südbaden und im Elsass sowie alle Schweizer Städte aus OpenStreetMap nach karte/orte_aussen.json.

Nur für Ortsangaben in Meldungen ("Flug von Müllheim"), nicht für die Kartenbeschriftung.
Quelle: OpenStreetMap-Mitwirkende, ODbL. Aufruf: python karte/orte_aussen_laden.py
"""
import json, os, time, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
BOX = "47.30,6.80,48.45,8.80"
Q = f"""[out:json][timeout:180];
(area["ISO3166-1"="DE"];area["ISO3166-1"="FR"];)->.land;
nwr["place"~"^(city|town|village)$"]["name"](area.land)({BOX});
out center tags;
area["ISO3166-1"="CH"]->.ch;
nwr["place"~"^(city|town)$"]["name"](area.ch);
out center tags;"""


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


aus, gesehen = [], set()
for e in holen():
    t = e.get("tags", {})
    la, lo = (e["lat"], e["lon"]) if "lat" in e else (e.get("center", {}).get("lat"), e.get("center", {}).get("lon"))
    if la is None:
        continue
    name = t["name"]
    schluessel = (name, round(la, 2), round(lo, 2))
    if schluessel in gesehen:
        continue
    gesehen.add(schluessel)
    aus.append({"name": name, "art": t["place"], "lat": round(la, 5), "lon": round(lo, 5)})

ziel = os.path.join(HIER, "orte_aussen.json")
with open(ziel, "w", encoding="utf-8") as f:
    json.dump({"quelle": "OpenStreetMap-Mitwirkende, ODbL", "orte": aus}, f, ensure_ascii=False, indent=0)
from collections import Counter
print(len(aus), Counter(o["art"] for o in aus), os.path.getsize(ziel) // 1024, "kB")
