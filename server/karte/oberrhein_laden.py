"""Rhein, Rheinseitenkanal und Landesgrenzen am Oberrhein (OpenStreetMap über Overpass, ODbL), einmalig.
Für die Karte Auggen: dort fehlen sonst Rhein und Grenzen (swisstopo deckt nur die Schweiz ab).
Ergebnis: karte/oberrhein.json, Linien in WGS84 [[lat, lon], ...] mit Name, Art und "wgs": true.
Grösse der Antwort etwa 1 bis 3 MB."""
import json, os, time, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
BOX = "47.35,7.05,48.25,8.35"   # Süd, West, Nord, Ost: Basel bis Breisach, Vogesenrand bis Feldberg
Q = f"""[out:json][timeout:180];
(
  way["waterway"="river"]["name"~"^(Rhein|Rhin|Le Rhin|Vieux Rhin|Altrhein)$"]({BOX});
  way["waterway"="canal"]["name"~"Grand Canal d'Alsace"]({BOX});
  relation["boundary"="administrative"]["admin_level"="2"]({BOX});
);
out geom;"""

for server in ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
               "https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter"):
    try:
        req = urllib.request.Request(server, data=urllib.parse.urlencode({"data": Q}).encode(),
                                     headers={"User-Agent": "epaper-display/0.1"})
        els = json.load(urllib.request.urlopen(req, timeout=240))["elements"]
        break
    except Exception as ex:
        print(server, ex)
        time.sleep(20)
else:
    raise SystemExit("Overpass nicht erreichbar")

S, W, N, O = map(float, BOX.split(","))
linien = []
for e in els:
    if e["type"] == "way" and e.get("geometry"):
        art = "kanal" if e["tags"].get("waterway") == "canal" else "rhein"
        linien.append({"name": e["tags"].get("name", ""), "art": art, "wgs": True,
                       "pts": [[round(p["lat"], 5), round(p["lon"], 5)] for p in e["geometry"]]})
    elif e["type"] == "relation":
        for mb in e.get("members", []):
            g = mb.get("geometry")
            if mb.get("role") != "outer" or not g:
                continue
            pts = [[round(p["lat"], 5), round(p["lon"], 5)] for p in g]
            if any(S <= la <= N and W <= lo <= O for la, lo in pts):
                linien.append({"name": e["tags"].get("name", ""), "art": "grenze", "wgs": True, "pts": pts})
json.dump(linien, open(os.path.join(HIER, "oberrhein.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(len(linien), "Linien:", sorted({(l["art"], l["name"]) for l in linien}))
