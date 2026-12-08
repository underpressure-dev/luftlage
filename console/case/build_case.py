"""Gehäuse der Bedienkonsole: schräges Pult mit Drehknopf, Kippschalter mit
Schutzkappe und verdeckter LED. Erzeugt STL-Dateien und eine Vorschau.

Start:  python build_case.py      (braucht manifold3d, trimesh, matplotlib)

Alle Masse in mm. Werte mit «MESSEN» vor dem Druck an den echten Teilen prüfen.
"""
from __future__ import annotations

import math
import os

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold

OUT = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ Grundform
W = 110.0          # Breite
D = 70.0           # Tiefe
H_FRONT = 16.0     # Höhe vorne
H_BACK = 34.0      # Höhe hinten
R_CORNER = 7.0     # Eckenradius in der Draufsicht
WALL = 2.4         # Seitenwand
TOP = 3.0          # Deckel
SKIN_PANEL = 1.6   # Restdicke an Drehgeber und Schalter (Gewinde muss durchreichen)
SKIN_LED = 0.6     # Restdicke über der LED: Licht scheint durch, LED unsichtbar wenn aus
THETA = math.atan2(H_BACK - H_FRONT, D)  # Neigung der Oberseite

# ------------------------------------------------------------------ Bauteile
ENC = dict(x=34.0, y=36.0, hole=7.4)      # EC11, Gewinde M7x0.75  (MESSEN)
SW = dict(x=80.0, y=34.0, hole=6.3)       # Kippschalter M6, z. B. MTS-102  (MESSEN)
LED = dict(x=57.0, y=58.0, d=5.4)         # 5-mm-LED von unten in Tasche
GUARD = dict(w=24.0, l=28.0, t=2.0)       # Sockel der Schutzkappe
BOSS = dict(d=8.0, insert=4.0, inset=8.0) # Ecken-Dome für M3-Gewindeeinsätze  (MESSEN)
XIAO = dict(x=57.0, w=17.8, l=21.0)       # XIAO ESP32-C3, USB-C an der Rückwand
USB = dict(w=10.0, h=4.5, z=4.6)          # Ausschnitt; z = Mitte über Unterkante  (MESSEN)
BOTTOM_T = 3.0


def z_top(y: float) -> float:
    return H_FRONT + (H_BACK - H_FRONT) * y / D


def rounded_rect(w, d, r) -> CrossSection:
    return CrossSection.square([w - 2 * r, d - 2 * r]).translate([r, r]).offset(r, JoinType.Round, circular_segments=48)


def wedge(x0, x1, y0, y1, z0, drop, r):
    """Keil: Grundriss gerundet, Oberseite schräg wie das Pult, um `drop` abgesenkt."""
    side = CrossSection([[(y0, z0), (y1, z0), (y1, z_top(y1) - drop), (y0, z_top(y0) - drop)]])
    prism = Manifold.extrude(side, x1 - x0).rotate([90, 0, 90]).translate([x0, 0, 0])
    plan = Manifold.extrude(rounded_rect(x1 - x0, y1 - y0, r), H_BACK + 10).translate([x0, y0, z0 - 5])
    return prism ^ plan


def on_top(m: Manifold, x: float, y: float, depth: float = 0.0) -> Manifold:
    """Teil, das um z=0 modelliert ist, auf die schräge Oberseite setzen.
    depth > 0 setzt es senkrecht zur Fläche um diesen Betrag tiefer."""
    nz, ny = math.cos(THETA), -math.sin(THETA)
    return m.rotate([math.degrees(THETA), 0, 0]).translate([x, y - depth * ny, z_top(y) - depth * nz])


def cyl(d, h, z0=0.0, seg=64):
    return Manifold.cylinder(h, d / 2, d / 2, seg).translate([0, 0, z0])


def box(w, l, h, z0=0.0):
    return Manifold.cube([w, l, h]).translate([-w / 2, -l / 2, z0])


# ------------------------------------------------------------------ Gehäuse
EDGE_R = 3.0  # Rundung der oberen Kante


def rounded_wedge(R=R_CORNER, r=EDGE_R, steps=7) -> Manifold:
    """Konvexe Hülle aus Kreisscheiben: senkrechte Ecken mit Radius R, Oberkante mit Radius r."""
    pieces = []
    for cx in (R, W - R):
        for cy in (R, D - R):
            zt = z_top(cy)
            pieces.append(cyl(2 * R, 0.01, 0).translate([cx, cy, 0]))
            for k in range(steps + 1):
                ang = (math.pi / 2) * k / steps
                rad = R - r + r * math.cos(ang)
                z = zt - r + r * math.sin(ang)
                # Höhe der Kante folgt der Neigung: Ecke vorne/hinten liegt auf z_top der Ecke
                pieces.append(cyl(2 * rad, 0.01, z).translate([cx, cy, 0]))
    # Kreise an den Ecken bilden die Oberfläche nur angenähert eben; Schnitt mit dem Keil macht sie exakt
    return Manifold.batch_hull(pieces) ^ wedge(0, W, 0, D, 0, 0, R)


def shell() -> Manifold:
    outer = rounded_wedge()
    inner = wedge(WALL, W - WALL, WALL, D - WALL, -1, TOP / math.cos(THETA), R_CORNER - WALL)
    s = outer - inner

    # Dome für die Bodenschrauben
    for bx in (BOSS["inset"], W - BOSS["inset"]):
        for by in (BOSS["inset"], D - BOSS["inset"]):
            h = z_top(by) - TOP
            s = s + (cyl(BOSS["d"], h).translate([bx, by, 0]) ^ wedge(0, W, 0, D, 0, 0.5, R_CORNER))
            s = s - cyl(BOSS["insert"], 6.0, -0.01).translate([bx, by, 0])

    # Drehgeber und Schalter: Bohrung + Tasche von unten (Restdicke SKIN_PANEL)
    for p in (ENC, SW):
        s = s - on_top(cyl(p["hole"], 20, -10), p["x"], p["y"])
        s = s - on_top(cyl(16.0, 10, -10), p["x"], p["y"], depth=SKIN_PANEL)

    # Vertiefung für den Sockel der Schutzkappe (0.8 mm, hält ihn gegen Verdrehen)
    s = s - on_top(box(GUARD["w"] + 0.4, GUARD["l"] + 0.4, 2, -0.8), SW["x"], SW["y"])

    # LED: Tasche von unten, oben bleibt eine dünne Haut
    s = s - on_top(cyl(LED["d"], 12, -12), LED["x"], LED["y"], depth=SKIN_LED)
    # feiner Ring auf der Oberseite markiert die Stelle
    ring = cyl(LED["d"] + 3.0, 0.4, -0.4) - cyl(LED["d"] + 2.0, 1, -0.5)
    s = s - on_top(ring, LED["x"], LED["y"])

    # USB-C an der Rückwand
    usb = Manifold.cube([USB["w"], WALL * 3, USB["h"]]).translate([XIAO["x"] - USB["w"] / 2, D - WALL * 2, USB["z"] - USB["h"] / 2])
    s = s - usb
    return s


def bottom() -> Manifold:
    plate = Manifold.extrude(rounded_rect(W, D, R_CORNER), BOTTOM_T)
    for bx in (BOSS["inset"], W - BOSS["inset"]):
        for by in (BOSS["inset"], D - BOSS["inset"]):
            plate = plate - cyl(3.4, 10, -1).translate([bx, by, 0])
            plate = plate - cyl(6.2, 1.8, -0.01).translate([bx, by, 0])  # Senkung Schraubenkopf
    # Mulde für Ballast (Stahlscheiben), macht die Konsole schwer und ruhig
    plate = plate - box(56, 26, 2.0, BOTTOM_T - 2.0).translate([W / 2, 24, 0])
    # Mulden für Gummifüsse
    for fx in (14, W - 14):
        for fy in (14, D - 14):
            plate = plate - cyl(10.4, 1.0, -0.01).translate([fx, fy, 0])
    # Halter für den XIAO: zwei Schienen, USB-Buchse an der Rückwand
    y1 = D - WALL - 0.3
    y0 = y1 - XIAO["l"]
    for sx in (-1, 1):
        rail_x = XIAO["x"] + sx * (XIAO["w"] / 2 + 1.0)
        rail = Manifold.cube([2.0, XIAO["l"] - 2, 4.0]).translate([rail_x - 1.0, y0 + 1, BOTTOM_T])
        slot = Manifold.cube([1.2, XIAO["l"], 1.2]).translate([rail_x - 1.0 - (0.2 if sx > 0 else 1.0) + (0 if sx > 0 else 0.8), y0, BOTTOM_T + 2.0])
        plate = plate + rail - slot
    plate = plate + box(XIAO["w"] - 4, 2.0, 2.0, BOTTOM_T).translate([XIAO["x"], y0 + 1.0, 0])  # Anschlag vorne
    return plate


# ------------------------------------------------------------------ Schutzkappe
PIN_D = 2.1     # Stift 2 mm (Stahl oder ein Stück Filament 1.75 mm)
LID_H = 19.0    # Aussenhöhe; innen frei bis etwa 19 mm über dem Pult  (Hebel MESSEN)


def guard_base() -> Manifold:
    g = box(GUARD["w"], GUARD["l"], GUARD["t"])
    g = g - cyl(SW["hole"], 10, -1)
    axis_y = GUARD["l"] / 2 - 2.5
    for sx in (-1, 1):
        lug = Manifold.cube([3.0, 5.0, 6.5]).translate([sx * 7.5 - 1.5, axis_y - 2.5, 0])
        g = g + lug
    g = g - Manifold.cylinder(30, PIN_D / 2, PIN_D / 2, 32).rotate([0, 90, 0]).translate([-15, axis_y, GUARD["t"] + 4.5])
    return g


def _hood(w, l, h, r_plan, r_top, steps=8) -> Manifold:
    """Haube mit gerundeten senkrechten Ecken und gerundetem Dach, Unterseite bei z=0."""
    pcs = []
    for cx in (-w / 2 + r_plan, w / 2 - r_plan):
        for cy in (-l / 2 + r_plan, l / 2 - r_plan):
            pcs.append(cyl(2 * r_plan, 0.01, 0).translate([cx, cy, 0]))
            for k in range(steps + 1):
                ang = (math.pi / 2) * k / steps
                rad = max(0.05, r_plan - r_top + r_top * math.cos(ang))
                pcs.append(cyl(2 * rad, 0.01, h - r_top + r_top * math.sin(ang)).translate([cx, cy, 0]))
    return Manifold.batch_hull(pcs)


LID_WALL = 1.8


def guard_lid() -> Manifold:
    """Kappe im geschlossenen Zustand, Koordinaten wie der Sockel."""
    axis_y = GUARD["l"] / 2 - 2.5
    axis_z = GUARD["t"] + 4.5
    w = GUARD["w"]
    y_front = -GUARD["l"] / 2
    y_back = axis_y - 3.6
    l = y_back - y_front
    cy = (y_front + y_back) / 2
    outer = _hood(w, l, LID_H, 4.0, 6.0).translate([0, cy, GUARD["t"]])
    inner = _hood(w - 2 * LID_WALL, l - 2 * LID_WALL, LID_H - LID_WALL, 2.4, 4.4).translate([0, cy, GUARD["t"] - 0.01])
    inner = inner + Manifold.cube([w - 2 * LID_WALL, l - 2 * LID_WALL, 2]).translate([-(w - 2 * LID_WALL) / 2, cy - (l - 2 * LID_WALL) / 2, GUARD["t"] - 1])
    lid = outer - inner
    # Rückseite offen bis über den Gelenklaschen des Sockels, damit die Kappe aufklappen kann
    lid = lid - Manifold.cube([16.2, 8, 9.5]).translate([-8.1, y_back - 4, GUARD["t"] - 0.5])
    # Gelenklaschen aussen
    for sx in (-1, 1):
        x = sx * 10.4 - 1.2
        lug = Manifold.cube([2.4, 6.0, 7.0]).translate([x, axis_y - 3.0, axis_z - 0.5])
        lug = lug + Manifold.cylinder(2.4, 3.0, 3.0, 48).rotate([0, 90, 0]).translate([x, axis_y, axis_z])
        lid = lid + (lug - Manifold.cube([2.4, 6, 20]).translate([x, axis_y + 3.0, 0]))
    lid = lid - Manifold.cylinder(30, PIN_D / 2, PIN_D / 2, 32).rotate([0, 90, 0]).translate([-15, axis_y, axis_z])
    # Griffmulde vorne: flache Lippe, mit dem Daumen gut zu fassen
    lip = _hood(w - 8, 4.0, 1.8, 1.6, 0.8).translate([0, y_front - 1.4, GUARD["t"] + LID_H - 4.0])
    return lid + lip


# ------------------------------------------------------------------ Ausgabe
def to_trimesh(m: Manifold):
    import trimesh
    mesh = m.to_mesh()
    verts = np.asarray(mesh.vert_properties)[:, :3]
    faces = np.asarray(mesh.tri_verts).copy()
    # Manifold führt doppelte Punkte an Nähten getrennt; für die STL zusammenführen
    remap = np.arange(len(verts))
    remap[np.asarray(mesh.merge_from_vert, dtype=np.int64)] = np.asarray(mesh.merge_to_vert, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=remap[faces], process=False)


def main():
    parts = {
        "konsole_gehaeuse": shell(),
        "konsole_boden": bottom(),
        "schutzkappe_sockel": guard_base(),
        "schutzkappe_deckel": guard_lid(),
    }
    for name, m in parts.items():
        t = to_trimesh(m)
        t.export(os.path.join(OUT, f"{name}.stl"))
        print(f"{name:22s} {t.is_watertight and 'dicht' or 'NICHT DICHT':12s} "
              f"{t.bounds[1][0]-t.bounds[0][0]:.1f} x {t.bounds[1][1]-t.bounds[0][1]:.1f} x {t.bounds[1][2]-t.bounds[0][2]:.1f} mm")
    render(parts)


def _raster(meshes, elev, azim, size=(900, 640), ss=2):
    """Einfacher Renderer mit Tiefenpuffer (orthografisch, Lambert-Schattierung)."""
    from PIL import Image
    a, e = math.radians(azim), math.radians(elev)
    # Kamera: Blickrichtung aus Azimut/Elevation, z nach oben
    fwd = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    right = np.cross([0, 0, 1], fwd); right /= np.linalg.norm(right)
    up = np.cross(fwd, right)
    R = np.stack([right, up, fwd])
    allv = np.concatenate([t.vertices for t, _ in meshes]) @ R.T
    lo, hi = allv[:, :2].min(0), allv[:, :2].max(0)
    Wp, Hp = size[0] * ss, size[1] * ss
    scale = 0.86 * min(Wp / (hi[0] - lo[0]), Hp / (hi[1] - lo[1]))
    off = np.array([Wp, Hp]) / 2 - scale * (lo + hi) / 2
    zbuf = np.full((Hp, Wp), -np.inf)
    img = np.ones((Hp, Wp, 3))
    light = np.array([0.35, 0.55, 0.75]); light /= np.linalg.norm(light)
    for t, col in meshes:
        v = t.vertices @ R.T
        P = np.empty_like(v); P[:, :2] = v[:, :2] * scale + off; P[:, 1] = Hp - P[:, 1]; P[:, 2] = v[:, 2]
        n = t.face_normals @ R.T
        base = np.array([int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)])
        for fi, f in enumerate(t.faces):
            if n[fi, 2] <= 0:  # Rückseite
                continue
            tri = P[f]
            x0, y0 = np.floor(tri[:, :2].min(0)).astype(int)
            x1, y1 = np.ceil(tri[:, :2].max(0)).astype(int)
            x0, y0 = max(x0, 0), max(y0, 0); x1, y1 = min(x1, Wp - 1), min(y1, Hp - 1)
            if x1 < x0 or y1 < y0:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            (ax_, ay), (bx, by), (cx, cy) = tri[:, :2]
            den = (by - cy) * (ax_ - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-12:
                continue
            w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
            w1 = ((cy - ay) * (xs - cx) + (ax_ - cx) * (ys - cy)) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue
            z = w0 * tri[0, 2] + w1 * tri[1, 2] + w2 * tri[2, 2]
            sub = zbuf[y0:y1 + 1, x0:x1 + 1]
            upd = inside & (z > sub)
            sub[upd] = z[upd]
            shade = 0.42 + 0.58 * max(0.0, float(n[fi] @ light))
            img[y0:y1 + 1, x0:x1 + 1][upd] = np.clip(base * shade, 0, 1)
    im = Image.fromarray((img * 255).astype(np.uint8))
    return im.resize(size, Image.LANCZOS)


def render(parts):
    from PIL import Image
    knob = on_top(cyl(22, 15, 1.6, 96) - cyl(18, 3, 15.2, 96) + cyl(18, 0.8, 14.6, 96), ENC["x"], ENC["y"])
    led_glow = on_top(cyl(LED["d"], 0.05, 0, 48), LED["x"], LED["y"])
    assembled = [
        (to_trimesh(parts["konsole_gehaeuse"]), "#e6e4df"),
        (to_trimesh(on_top(parts["schutzkappe_sockel"], SW["x"], SW["y"], depth=0.8)), "#d4d1ca"),
        (to_trimesh(on_top(parts["schutzkappe_deckel"], SW["x"], SW["y"], depth=0.8)), "#8a2f27"),
        (to_trimesh(knob), "#5d6064"),
        (to_trimesh(led_glow), "#f2c46b"),
    ]
    views = [_raster(assembled, 28, -60), _raster(assembled, 22, -125)]
    out = Image.new("RGB", (views[0].width * 2, views[0].height), "white")
    for i, v in enumerate(views):
        out.paste(v, (i * v.width, 0))
    out.save(os.path.join(OUT, "vorschau.png"))
    print("Vorschau: vorschau.png")


if __name__ == "__main__":
    main()
