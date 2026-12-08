"""Carbon-Struktur (2/2-Köper) in die sichtbaren Flächen des Seeed-Ständers gravieren.

Quelle: Triangular Prism 3D Enclosure for TRMNL 7.5" (OG) DIY Kit (Seeed Studio, Printables 1354873).
Graviert, nicht aufgesetzt: Die Kuppen der Fasern liegen auf der Originalfläche, Masse und
Passungen bleiben gleich. Ein glatter Rahmen (RAND) bleibt rund um jede Fläche stehen.

Aufruf:  python carbon.py            -> staender_carbon.stl, bodenplatte.stl, vorschau_carbon.png
"""
import math

import gmsh
import numpy as np
import trimesh
from manifold3d import CrossSection, Manifold, Mesh

STEP = "original.step"

import sys
MUSTER = sys.argv[1] if len(sys.argv) > 1 else "carbon"   # carbon | gebuerstet

FASER = 1.6      # Breite eines Faserbündels (mm), echtes 3K-Gewebe liegt bei etwa 2 mm
TIEFE = 0.15 if MUSTER == "carbon" else 0.07   # maximale Tiefe (mm)
RAND = 1.2       # glatter Rahmen um die Struktur (mm)
RASTER = 0.08    # Auflösung des Höhenfelds (mm), passend für SLA
STRICH = 0.04    # Auflösung quer zu den Bürstenstrichen (mm)

# Sichtbare Flächen am Prisma (Körper 1): Rückseite schräg, zwei Dreiecksseiten
FLAECHEN = {29: "rueckseite", 6: "seite_links", 8: "seite_rechts"}


# ------------------------------------------------------------------ Geometrie aus STEP
def lade():
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.occ.importShapes(STEP)
    gmsh.model.occ.synchronize()
    gmsh.option.setNumber("Mesh.MeshSizeMax", 1.0)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 24)
    gmsh.model.mesh.generate(2)
    koerper, flaechen = {}, {}
    for _, vt in gmsh.model.getEntities(3):
        V, T = {}, []
        for ft in gmsh.model.getAdjacencies(3, vt)[1]:
            nt, nc, _ = gmsh.model.mesh.getNodes(2, ft, includeBoundary=True)
            pts = nc.reshape(-1, 3)
            for t, c in zip(nt, pts):
                V[int(t)] = c
            et, _, en = gmsh.model.mesh.getElements(2, ft)
            tris = np.concatenate([c.reshape(-1, 3) for ty, c in zip(et, en) if ty == 2])
            T.append(tris)
            if ft in FLAECHEN:
                flaechen[ft] = (np.array([V[int(t)] for t in np.unique(tris)]), tris, {int(t): V[int(t)] for t in np.unique(tris)})
        tags = np.array(sorted(V))
        idx = {t: i for i, t in enumerate(tags)}
        verts = np.array([V[t] for t in tags])
        tri = np.vectorize(idx.get)(np.concatenate(T))
        m = trimesh.Trimesh(verts, tri, process=True)
        m.fix_normals()
        koerper[vt] = m
    gmsh.finalize()
    return koerper, flaechen


def zu_manifold(m: trimesh.Trimesh) -> Manifold:
    return Manifold(Mesh(vert_properties=np.asarray(m.vertices, np.float32),
                         tri_verts=np.asarray(m.faces, np.uint32)))


def zu_trimesh(m: Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3]
    f = np.asarray(mesh.tri_verts).copy()
    remap = np.arange(len(v))
    remap[np.asarray(mesh.merge_from_vert, dtype=np.int64)] = np.asarray(mesh.merge_to_vert, dtype=np.int64)
    return trimesh.Trimesh(v, remap[f], process=False)


def rahmen_2d(tris, V, origin, U, W):
    """Umriss der Fläche (Randkanten der Triangulierung) als CrossSection in lokalen 2D-Koordinaten."""
    from collections import Counter, defaultdict
    kanten = Counter()
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            kanten[tuple(sorted(e))] += 1
    nach = defaultdict(list)
    for (a, b), n in kanten.items():
        if n == 1:
            nach[a].append(b)
            nach[b].append(a)
    frei, schleifen = set(nach), []
    while frei:
        start = frei.pop()
        loop, prev, cur = [start], None, start
        while True:
            nxt = [x for x in nach[cur] if x != prev and (x in frei or x == start)]
            if not nxt or nxt[0] == start:
                break
            prev, cur = cur, nxt[0]
            frei.discard(cur)
            loop.append(cur)
        pts = np.array([V[int(t)] for t in loop]) - origin
        schleifen.append(np.stack([pts @ U, pts @ W], 1))
    from manifold3d import FillRule
    return CrossSection([p.astype(np.float64) for p in schleifen], FillRule.EvenOdd)


# ------------------------------------------------------------------ Köper-Höhenfeld
def koeper(u, v):
    """2/2-Köper: Höhe 0..1 (1 = Kuppe eines Bündels)."""
    i, j = np.floor(u / FASER), np.floor(v / FASER)
    du, dv = u / FASER - i, v / FASER - j
    kette_oben = np.mod(j - i, 4) < 2
    s_kette = np.mod(j - i, 4) + dv            # Lage entlang der Flottung 0..2
    s_schuss = np.mod(i - j - 1, 4) + du
    quer = np.where(kette_oben, du, dv)        # quer zum obenliegenden Bündel
    s = np.where(kette_oben, s_kette, s_schuss)
    profil = np.clip(1 - np.abs(2 * quer - 1) ** 6, 0, 1) ** 0.6   # flache Kuppe, schmale Fuge
    def glatt(x):
        x = np.clip(x / 0.38, 0, 1)
        return x * x * (3 - 2 * x)
    abtauchen = glatt(s) * glatt(2 - s)        # Bündel taucht am Ende der Flottung ab
    return profil * (0.7 + 0.3 * abtauchen)


def hoehenfeld_koerper(x0, y0, nx, ny, oben):
    """Geschlossener Körper: unten flach bei -TIEFE-1, oben das Höhenfeld 'oben' (ny x nx)."""
    xs = x0 + np.arange(nx) * RASTER
    ys = y0 + np.arange(ny) * RASTER
    X, Y = np.meshgrid(xs, ys)
    zb = -TIEFE - 1.0
    top = np.stack([X, Y, oben], -1).reshape(-1, 3)
    bot = np.stack([X, Y, np.full_like(X, zb)], -1).reshape(-1, 3)
    n = nx * ny
    verts = np.concatenate([top, bot])
    idx = np.arange(n).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    f_top = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    f_bot = np.concatenate([np.stack([a, c, b], 1), np.stack([a, d, c], 1)]) + n
    def wand(rand):  # rand: Indizes entlang des Umfangs, gegen den Uhrzeigersinn von oben gesehen
        r0, r1 = rand[:-1], rand[1:]
        return np.concatenate([np.stack([r0, r1 + n, r1], 1), np.stack([r0, r0 + n, r1 + n], 1)])
    umfang = np.concatenate([idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2::-1, 0]])
    f = np.concatenate([f_top, f_bot, wand(umfang)])
    return Manifold(Mesh(vert_properties=verts.astype(np.float32), tri_verts=f.astype(np.uint32)))


def buersten_koerper(u0, u1, v0, v1, seed=7):
    """Feine, unregelmässige Längsstriche wie gebürstetes Aluminium (entlang u)."""
    rng = np.random.default_rng(seed)
    v = np.arange(v0, v1 + STRICH, STRICH)
    n = len(v)
    # Rauschen mit kurzer Korrelation (0.1 bis 0.3 mm) plus vereinzelte tiefere Striche
    roh = rng.normal(size=n)
    k = np.exp(-0.5 * (np.arange(-6, 7) * STRICH / 0.06) ** 2)
    glatt = np.convolve(roh, k / k.sum(), "same")
    glatt = (glatt - glatt.min()) / (glatt.max() - glatt.min())
    tief = (rng.random(n) < 0.015).astype(float)
    tief = np.convolve(tief, np.ones(3), "same").clip(0, 1)
    h = np.clip(0.25 + 0.75 * glatt - 0.6 * tief, 0, 1)
    w = -TIEFE * (1 - h)
    poly = np.concatenate([np.stack([v, w], 1), [[v[-1], -TIEFE - 1.0], [v[0], -TIEFE - 1.0]]])
    cs = CrossSection([poly[::-1].astype(np.float64)]) if CrossSection([poly]).area() < 0 else CrossSection([poly.astype(np.float64)])
    ext = cs.extrude(u1 - u0)          # lokale Achsen: x=v, y=w, z=u
    M = [[0, 0, 1, u0], [1, 0, 0, 0], [0, 1, 0, 0]]   # (v, w, u) -> (u, v, w)
    return ext.transform(M)


def struktur_abtrag(korpus: Manifold, pts, tris, V):
    """Abtragskörper für eine ebene Fläche in Weltkoordinaten."""
    origin = pts.mean(0)
    # Ebene aus Hauptachsen der Punkte
    _, _, vt = np.linalg.svd(pts - origin)
    N = vt[2]
    # Normale nach aussen: kleiner Würfel knapp ausserhalb darf den Körper nicht schneiden
    probe = Manifold.cube([0.2, 0.2, 0.2], center=True).translate(tuple(origin + 0.5 * N))
    if (korpus ^ probe).volume() > 1e-6:
        N = -N
    # Achsen: U waagrecht (entlang x, falls möglich), W in der Fläche
    ref = np.array([1.0, 0, 0]) if abs(N[0]) < 0.9 else np.array([0, 0, 1.0])
    U = ref - (ref @ N) * N
    U /= np.linalg.norm(U)
    W = np.cross(N, U)
    gebiet = rahmen_2d(tris, V, origin, U, W).offset(-RAND, join_type=__import__("manifold3d").JoinType.Round)
    (x0, y0), (x1, y1) = np.array(gebiet.bounds()[:2]), np.array(gebiet.bounds()[2:])
    x0, y0 = x0 - 1, y0 - 1
    nx, ny = int((x1 + 1 - x0) / RASTER) + 2, int((y1 + 1 - y0) / RASTER) + 2
    if MUSTER == "gebuerstet":
        stehen = buersten_koerper(x0, x1 + 1, y0, y1 + 1)
    else:
        X, Y = np.meshgrid(x0 + np.arange(nx) * RASTER, y0 + np.arange(ny) * RASTER)
        # Muster am Rahmen ausrichten: Start bei einer ganzen Faserbreite ab Gebietsecke
        h = koeper(X - x0 - 1, Y - y0 - 1)
        oben = -TIEFE * (1 - h)
        stehen = hoehenfeld_koerper(x0, y0, nx, ny, oben)
    platte = gebiet.extrude(TIEFE + 1.5).translate((0, 0, -TIEFE - 0.5))
    abtrag = platte - stehen
    # lokale -> Weltkoordinaten
    M = np.column_stack([U, W, N, origin])
    return abtrag.transform(M.tolist()), (origin, U, W, N)


def main():
    koerper, flaechen = lade()
    prisma = zu_manifold(koerper[1])
    platte = zu_manifold(koerper[2])
    abtraege = []
    for ft, name in FLAECHEN.items():
        pts, tris, V = flaechen[ft]
        a, _ = struktur_abtrag(prisma, pts, tris, V)
        print(f"{name:14s} Abtrag {a.volume():8.1f} mm3")
        abtraege.append(a)
    neu = prisma - Manifold.batch_boolean(abtraege, __import__("manifold3d").OpType.Add)
    t = zu_trimesh(neu)
    t.export(f"staender_{MUSTER}.stl")
    b = zu_trimesh(platte)
    b.export("bodenplatte.stl")
    print(f"staender_{MUSTER}.stl", "dicht" if t.is_watertight else "NICHT DICHT", len(t.faces), "Dreiecke",
          f"Volumen {prisma.volume():.0f} -> {neu.volume():.0f} mm3")
    print("bodenplatte.stl", "dicht" if b.is_watertight else "NICHT DICHT")


if __name__ == "__main__":
    main()
