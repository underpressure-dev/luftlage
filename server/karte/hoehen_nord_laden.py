"""Höhenraster nach Norden erweitern (swisstopo-Profildienst, COMB), für die Karte Auggen bis über Colmar.
Gleiches Raster wie hoehen_gross.npz (250 m, LV95), Zeilen N 1'335'150 bis 1'360'150. Fortsetzbar.
Am Schluss werden die Zeilen an hoehen_gross.npz angehängt (das bisherige bleibt als hoehen_gross_vor_nord.npz)."""
import json, os, time, urllib.parse, urllib.request
import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
GROSS = os.path.join(HIER, "hoehen_gross.npz")
TEIL = os.path.join(HIER, "hoehen_nord_teil.npz")
with np.load(GROSS) as alt:        # sonst bleibt die Datei offen und lässt sich am Schluss nicht ersetzen
    e, n_alt, z_alt = alt["e"], alt["n"], alt["z"]
n_alt = n_alt[n_alt <= 1334900]    # bei einem zweiten Lauf nicht doppelt anhängen
z_alt = z_alt[:len(n_alt)]
S = int(n_alt[1] - n_alt[0])
n = np.arange(n_alt[-1] + S, 1360150 + 1, S)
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
np.savez(TEIL, z=z, fertig=fertig)
print("Lücken:", round(float(np.isnan(z).mean()), 3))
os.replace(GROSS, os.path.join(HIER, "hoehen_gross_vor_nord.npz"))
np.savez(GROSS, e=e, n=np.concatenate([n_alt, n]), z=np.vstack([z_alt, z]))
print("fertig", len(n_alt), "+", len(n), "Zeilen")
