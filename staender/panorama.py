"""Bergpanorama vom Flugplatz Emmen nach Süden aus dem Höhenmodell (swisstopo)."""
import numpy as np
from scipy import ndimage

STANDORT = (2665778.0, 1216029.0)   # Flugplatz Emmen (LV95)
AUGE = 2.0                          # m über Grund
AZ_LINKS, AZ_RECHTS = 95.0, 228.0   # Blickrichtung Grad (links = Osten/Rigi, rechts = Westen/Pilatus)
REICHWEITE = 38000.0
K_REFR = 0.13                       # Refraktion


def gitter():
    a, b = np.load("hoehen_sued.npz"), np.load("hoehen.npz")
    assert np.allclose(a["e"], b["e"])
    n = np.concatenate([a["n"], b["n"]])
    z = np.concatenate([a["z"], b["z"]])
    o = np.argsort(n)
    return a["e"], n[o], z[o]


def skyline(schritt_az=0.05):
    e, n, z = gitter()
    z = ndimage.gaussian_filter(z, 0.5)
    fi = lambda N: (N - n[0]) / (n[1] - n[0])
    fj = lambda E: (E - e[0]) / (e[1] - e[0])
    h0 = ndimage.map_coordinates(z, [[fi(STANDORT[1])], [fj(STANDORT[0])]], order=1)[0] + AUGE
    az = np.arange(AZ_LINKS, AZ_RECHTS + 1e-9, schritt_az)
    d = np.arange(400.0, REICHWEITE, 40.0)
    A, D = np.meshgrid(np.radians(az), d, indexing="ij")
    E = STANDORT[0] + D * np.sin(A)
    N = STANDORT[1] + D * np.cos(A)
    ok = (E > e[1]) & (E < e[-2]) & (N > n[1]) & (N < n[-2])
    Z = ndimage.map_coordinates(z, [fi(N), fj(E)], order=1, mode="nearest")
    Z = Z - (1 - K_REFR) * D ** 2 / (2 * 6371000.0)
    winkel = np.degrees(np.arctan2(Z - h0, D))
    winkel[~ok] = -90
    return az, winkel.max(1), h0


GIPFEL = {   # Name, (lat, lon), Höhe laut Landeskarte
    "RIGI": (47.0565, 8.4855, 1797),
    "STANSERHORN": (46.9293, 8.3400, 1898),
    "PILATUS": (46.9786, 8.2545, 2128),
    "TITLIS": (46.7720, 8.4370, 3238),
}

if __name__ == "__main__":
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from relief import lv95
    az, w, h0 = skyline()
    print("Standort", h0, "m, Winkel", w.min(), w.max())
    plt.figure(figsize=(16, 3)); plt.plot(az, w, "k"); plt.gca().invert_xaxis()
    for name, (la, lo, h) in GIPFEL.items():
        pe, pn = lv95(la, lo)
        a = np.degrees(np.arctan2(pe - STANDORT[0], pn - STANDORT[1])) % 360
        plt.annotate(name, (a, np.interp(a, az, w)), xytext=(0, 8), textcoords="offset points", ha="center")
    plt.gca().set_aspect(1); plt.savefig("panorama_test.png", dpi=110, bbox_inches="tight")
