"""Hauptflüsse aus swisstopo/BAFU (Layer ch.bafu.vec25-gewaessernetz_2000, generalisiert 1:2 Mio.).
Ergebnis: karte/fluesse.json, Liste von Linien in LV95 [[E, N], ...] mit Name."""
import json, os, urllib.parse, urllib.request
HIER = os.path.dirname(os.path.abspath(__file__))
E0, N0, R = 2664500, 1209900, 125000
linien, offset = [], 0
while True:
    p = {"geometryType": "esriGeometryEnvelope", "geometry": f"{E0-R},{N0-R},{E0+R},{N0+R}",
         "layers": "all:ch.bafu.vec25-gewaessernetz_2000", "tolerance": 0, "returnGeometry": "true",
         "geometryFormat": "geojson", "sr": 2056, "offset": offset,
         "mapExtent": f"{E0-R},{N0-R},{E0+R},{N0+R}", "imageDisplay": "1000,1000,96"}
    url = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify?" + urllib.parse.urlencode(p)
    res = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "epaper-display/0.1"}), timeout=120))["results"]
    for f in res:
        g = f["geometry"]
        name = (f.get("properties") or f.get("attributes") or {})
        name = name.get("name") or name.get("gewaessername") or ""
        teile = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        for t in teile:
            linien.append({"name": name, "pts": [[round(x), round(y)] for x, y in t]})
    print(offset, len(res), flush=True)
    if len(res) == 0:
        break
    offset += len(res)
json.dump(linien, open(os.path.join(HIER, "fluesse.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(len(linien), "Linien")
names = sorted({l["name"] for l in linien if l["name"]}); print(names[:40])
