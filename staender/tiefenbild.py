"""Gravur einer ebenen Fläche als Graubild direkt aus der STL (hell = Fläche, dunkel = tief)."""
import sys, numpy as np, trimesh
from PIL import Image
def bild(stl, N, zmax=None, px=0.07, tief=0.3):
    t = trimesh.load(stl)
    N = np.array(N, float); N /= np.linalg.norm(N)
    v = t.vertices
    d = v @ N
    oben = np.array([0, 0, 1.0]) - N[2] * N; oben /= np.linalg.norm(oben)
    rechts = np.cross(-N, oben)
    sel = np.abs(t.face_normals @ N) > 0.5
    idx = np.unique(t.faces[sel]); 
    if zmax is not None: idx = idx[v[idx, 2] < zmax]
    ebene = np.percentile(d[idx], 99.5)
    idx = idx[d[idx] > ebene - tief - 0.05]
    x = v[idx] @ rechts; y = v[idx] @ oben; dd = ebene - d[idx]
    i = ((x - x.min()) / px).astype(int); j = ((y.max() - y) / px).astype(int)
    img = np.full((j.max() + 1, i.max() + 1), np.nan)
    o = np.argsort(-dd)
    img[j[o], i[o]] = dd[o]
    from scipy import ndimage
    m = np.isnan(img); img[m] = 0
    img = ndimage.grey_closing(img, 2)  # Löcher zwischen den Punkten schliessen
    return Image.fromarray((255 * (1 - img / tief * 0.8)).clip(0, 255).astype(np.uint8))
if __name__ == "__main__":
    bild(sys.argv[1], [0, -0.93, 0.37], zmax=19).save("vorschau_vorne.png")
    bild(sys.argv[1], [0, 0.78, 0.62]).save("vorschau_hinten.png")
