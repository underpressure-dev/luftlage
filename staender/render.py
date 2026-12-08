"""Schnelle Vorschau: Punkt-Splatting mit Tiefenpuffer (numpy, vektorisiert)."""
import math, numpy as np
from PIL import Image
def render(meshes, elev, azim, size=(1000, 700), density=0.12):
    a, e = math.radians(azim), math.radians(elev)
    fwd = np.array([math.cos(e)*math.cos(a), math.cos(e)*math.sin(a), math.sin(e)])
    right = np.cross([0, 0, 1], fwd); right /= np.linalg.norm(right); up = np.cross(fwd, right)
    R = np.stack([right, up, fwd])
    pts, nrm, cols = [], [], []
    for m, col in meshes:
        n = max(int(m.area / density**2), 1000)
        p, fi = m.sample(n, return_index=True) if hasattr(m, "sample") else None
        pts.append(p); nrm.append(m.face_normals[fi]); cols.append(np.tile(col, (len(p), 1)))
    P = np.concatenate(pts) @ R.T; N = np.concatenate(nrm) @ R.T; C = np.concatenate(cols)
    keep = N[:, 2] > 0; P, N, C = P[keep], N[keep], C[keep]
    W, H = size
    lo, hi = P[:, :2].min(0), P[:, :2].max(0)
    s = 0.9*min(W/(hi[0]-lo[0]), H/(hi[1]-lo[1]))
    x = ((P[:, 0]-(lo[0]+hi[0])/2)*s + W/2).astype(int); y = (H/2 - (P[:, 1]-(lo[1]+hi[1])/2)*s).astype(int)
    ok = (x >= 0) & (x < W) & (y >= 0) & (y < H); x, y, P, N, C = x[ok], y[ok], P[ok], N[ok], C[ok]
    L = np.array([0.3, 0.6, 0.75]); L /= np.linalg.norm(L)
    Lw = L  # Licht im Kameraraum
    diff = np.clip(N @ Lw, 0, 1)
    hv = (Lw + np.array([0, 0, 1])); hv /= np.linalg.norm(hv)
    spec = np.clip(N @ hv, 0, 1)**40
    shade = C*(0.30 + 0.70*diff[:, None]) + 0.35*spec[:, None]
    order = np.argsort(P[:, 2])  # fern -> nah, später überschreibt
    img = np.full((H, W, 3), 0.97)
    img[y[order], x[order]] = np.clip(shade[order], 0, 1)
    return Image.fromarray((img*255).astype(np.uint8))
