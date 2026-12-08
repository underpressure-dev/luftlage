"""Grosse Flüsse ausserhalb der Schweiz (OpenStreetMap über Overpass, ODbL), für den Kartenrand.
Ergebnis: karte/fluesse_aussen.json, Linien in WGS84 [[lat, lon], ...] mit Name und "wgs": true.
Schweizer Flüsse kommen weiter aus swisstopo (fluesse.json); hier nur, was ausserhalb liegt."""
import json, os, urllib.parse, urllib.request
HIER = os.path.dirname(os.path.abspath(__file__))
NAMEN = ("Rhein|Rhin|Ill|Doubs|Donau|Wutach|Wiese|Kander|Elz|Dreisam|Kinzig|Iller|Argen|Schussen|Birs|Allaine|"
         "Largue|Thur|Loue|Ognon|Saône|Moselle|Dessoubre|Alb|Schlücht|Murg|Möhlin|Neumagen|Ablach|Lauchert|Riß|Bregenzer Ach|"
         "Le Doubs|La Loue|L'Ognon|La Saône|L'Allaine|La Largue|Le Dessoubre|Le Rhin|La Savoureuse|L'Allan|La Doller|La Thur|La Lauch|La Fecht")
Q = f"""[out:json][timeout:120];
area["ISO3166-1"="CH"][admin_level=2]->.ch;
way["waterway"="river"]["name"~"^({NAMEN})$"](45.9,6.4,48.3,10.2)->.alle;
way(area.ch)["waterway"="river"]->.innen;
(.alle; - .innen;);
out geom;"""
import time
for server in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass-api.de/api/interpreter"):
  try:
    req = urllib.request.Request(server, data=urllib.parse.urlencode({"data": Q}).encode(),
                             headers={"User-Agent": "epaper-display/0.1"})
    els = json.load(urllib.request.urlopen(req, timeout=180))["elements"]
    break
  except Exception as ex:
    print(server, ex); time.sleep(20)
linien = [{"name": e["tags"].get("name", ""), "wgs": True, "pts": [[round(p["lat"], 5), round(p["lon"], 5)] for p in e["geometry"]]}
          for e in els if e.get("geometry")]
json.dump(linien, open(os.path.join(HIER, "fluesse_aussen.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(len(linien), "Linien:", sorted({l["name"] for l in linien}))
