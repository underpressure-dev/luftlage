"""Wälder in der Rheinebene, Autobahnen und die Ill (OpenStreetMap über Overpass, ODbL), einmalig.
Für die Karte Auggen: füllt die flache Rheinebene, wo die Schummerung nichts zeigt.
Ergebnis: karte/oberrhein_flaechen.json mit {"wald": [Ringe], "autobahn": [Linien], "ill": [Linien]},
Punkte als [lat, lon], auf etwa 10 m gerundet."""
import json, os, time, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
EBENE = "47.50,7.05,48.25,7.72"    # Rheinebene und Elsass (im Schwarzwald zeigt das Relief genug)
WEIT = "47.35,7.05,48.25,8.35"
TEILE = {
    "linien": f"""[out:json][timeout:180];
(way["highway"="motorway"]({WEIT}); way["waterway"="river"]["name"~"^(Ill|L'Ill)$"]({WEIT}););
out geom;""",
    "wald_wege": f"""[out:json][timeout:180];
(way["landuse"="forest"]({EBENE}); way["natural"="wood"]({EBENE}););
out geom;""",
    "wald_rel": f"""[out:json][timeout:180];
(relation["landuse"="forest"]({EBENE}); relation["natural"="wood"]({EBENE}););
out geom;""",
}
SERVER = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
          "https://maps.mail.ru/osm/tools/overpass/api/interpreter")


def holen(q):
    for runde in range(3):
        for server in SERVER:
            try:
                req = urllib.request.Request(server, data=urllib.parse.urlencode({"data": q}).encode(),
                                             headers={"User-Agent": "epaper-display/0.1"})
                return json.load(urllib.request.urlopen(req, timeout=300))["elements"]
            except Exception as ex:
                print(server, ex, flush=True)
                time.sleep(10)
    print("aufgegeben")
    return []


els = []
for name, q in TEILE.items():
    e = holen(q)
    print(name, len(e), flush=True)
    els += e


def pts(g):
    return [[round(p["lat"], 4), round(p["lon"], 4)] for p in g]


aus = {"wald": [], "autobahn": [], "ill": []}
for e in els:
    t = e.get("tags", {})
    if e["type"] == "way" and e.get("geometry"):
        if t.get("highway") == "motorway":
            aus["autobahn"].append(pts(e["geometry"]))
        elif t.get("waterway") == "river":
            aus["ill"].append(pts(e["geometry"]))
        elif len(e["geometry"]) >= 4:
            aus["wald"].append(pts(e["geometry"]))
    elif e["type"] == "relation":
        for mb in e.get("members", []):
            if mb.get("role") == "outer" and mb.get("geometry") and len(mb["geometry"]) >= 4:
                aus["wald"].append(pts(mb["geometry"]))
json.dump(aus, open(os.path.join(HIER, "oberrhein_flaechen.json"), "w", encoding="utf-8"), separators=(",", ":"))
print({k: len(v) for k, v in aus.items()})
