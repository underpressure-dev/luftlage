"""Höhenmodell Emmen - Luzern - Pilatus - Alpnach vom swisstopo-Profildienst (swissALTI3D / DHM25).
Raster in LV95 (Meter). Ergebnis: hoehen.npz (e, n, z). Fortsetzbar über hoehen_teil.npz."""
import json, os, time, urllib.parse, urllib.request
import numpy as np

E0, E1 = 2626000, 2700000          # 74 km West-Ost (Karte nutzt 64 km davon)
NM, HOEHE = 1207766, 19800         # Mitte zwischen Emmen und Alpnach, 19.8 km Nord-Süd
SCHRITT = 150                      # m
e = np.arange(E0, E1 + 1, SCHRITT)
import sys
SUED = len(sys.argv) > 1 and sys.argv[1] == "sued"   # Erweiterung nach Süden für das Panorama
if SUED:
    n = np.arange(1178000, NM - HOEHE / 2, SCHRITT)
else:
    n = np.arange(NM - HOEHE / 2, NM + HOEHE / 2 + 1, SCHRITT)
TEIL = "hoehen_sued_teil.npz" if SUED else "hoehen_teil.npz"
ZIEL = "hoehen_sued.npz" if SUED else "hoehen.npz"
z = np.load(TEIL)["z"] if os.path.exists(TEIL) else np.full((len(n), len(e)), np.nan)
for i, nn in enumerate(n):
    if not np.isnan(z[i]).any():
        continue
    g = json.dumps({"type": "LineString", "coordinates": [[float(e[0]), float(nn)], [float(e[-1]), float(nn)]]})
    url = "https://api3.geo.admin.ch/rest/services/profile.json?" + urllib.parse.urlencode(
        {"geom": g, "sr": 2056, "nb_points": len(e), "distinct_points": "true"})
    for versuch in range(6):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "epaper-display/0.1"}), timeout=60))
            pe = np.array([p["easting"] for p in r]); pz = np.array([p["alts"]["COMB"] for p in r], float)
            z[i] = np.interp(e, pe, pz)
            break
        except Exception as ex:
            print("Zeile", i, ex, flush=True)
            time.sleep(10 * (versuch + 1))
    else:
        raise SystemExit("abgebrochen, später erneut starten")
    np.savez(TEIL, z=z)
    time.sleep(0.3)
np.savez(ZIEL, e=e, n=n, z=z)
print(z.shape, np.nanmin(z), np.nanmax(z))
