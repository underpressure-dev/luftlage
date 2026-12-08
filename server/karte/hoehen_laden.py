"""Höhenraster für den Kartenhintergrund (swisstopo-Profildienst), 250 m, ±125 km um Kriens.
Fortsetzbar. Ergebnis: karte/hoehen.npz (e, n, z in LV95)."""
import json, os, sys, time, urllib.parse, urllib.request
import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
E0, N0, R, S = 2664500, 1209900, 125000, 250
e = np.arange(E0 - R, E0 + R + 1, S)
n = np.arange(N0 - R, N0 + R + 1, S)
TEIL, ZIEL = os.path.join(HIER, "hoehen_gross_teil.npz"), os.path.join(HIER, "hoehen_gross.npz")
z = np.load(TEIL)["z"] if os.path.exists(TEIL) else np.full((len(n), len(e)), np.nan)
fertig = np.load(TEIL)["fertig"] if os.path.exists(TEIL) else np.zeros(len(n), bool)
for i, nn in enumerate(n):
    if fertig[i]:
        continue
    g = json.dumps({"type": "LineString", "coordinates": [[float(e[0]), float(nn)], [float(e[-1]), float(nn)]]})
    url = "https://api3.geo.admin.ch/rest/services/profile.json?" + urllib.parse.urlencode(
        {"geom": g, "sr": 2056, "nb_points": len(e), "distinct_points": "true"})
    for versuch in range(6):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "epaper-display/0.1"}), timeout=60))
            pe = np.array([p["easting"] for p in r])
            pz = np.array([np.nan if p["alts"].get("COMB") is None else p["alts"]["COMB"] for p in r], float)
            ok = ~np.isnan(pz)
            z[i] = np.interp(e, pe[ok], pz[ok], left=np.nan, right=np.nan) if ok.sum() > 2 else np.nan
            break
        except Exception as ex:
            print("Zeile", i, ex, flush=True)
            time.sleep(10 * (versuch + 1))
    else:
        raise SystemExit("abgebrochen, später erneut starten")
    fertig[i] = True
    if i % 10 == 0:
        np.savez(TEIL, z=z, fertig=fertig); print(i, "/", len(n), flush=True)
    time.sleep(0.2)
np.savez(ZIEL, e=e, n=n, z=z)
print("fertig", z.shape, np.nanmin(z), np.nanmax(z))
