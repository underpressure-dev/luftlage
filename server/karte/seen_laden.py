"""Seeumrisse aus swisstopo/BAFU VECTOR25 (Layer ch.bafu.vec25-seen), einmalig.
Ergebnis: karte/seen.json, Liste von Ringen [[lat, lon], ...]."""
import json, os, urllib.parse, urllib.request
HIER = os.path.dirname(os.path.abspath(__file__))
E0, N0, R = 2664500, 1209900, 125000
ringe, offset = [], 0
while True:
    p = {"geometryType": "esriGeometryEnvelope", "geometry": f"{E0-R},{N0-R},{E0+R},{N0+R}",
         "layers": "all:ch.bafu.vec25-seen", "tolerance": 0, "returnGeometry": "true",
         "geometryFormat": "geojson", "sr": 2056, "offset": offset,
         "mapExtent": f"{E0-R},{N0-R},{E0+R},{N0+R}", "imageDisplay": "1000,1000,96"}
    url = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify?" + urllib.parse.urlencode(p)
    res = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "epaper-display/0.1"}), timeout=120))["results"]
    for f in res:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            ringe.append([[round(x), round(y)] for x, y in poly[0]])   # nur Aussenring, LV95
    print(offset, len(res), flush=True)
    if len(res) < 50:
        break
    offset += len(res)
json.dump(ringe, open(os.path.join(HIER, "seen.json"), "w", encoding="utf-8"))
print(len(ringe), "Seen,", sum(len(r) for r in ringe), "Punkte")
