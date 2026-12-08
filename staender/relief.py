"""Höhenlinienkarte Emmen - Luzern - Pilatus - Alpnach in den Ständer gravieren.

Daten: hoehen.npz aus hoehen.py (swisstopo Profildienst, swissALTI3D/DHM25, Raster 150 m).
Quelle der Höhendaten: Bundesamt für Landestopografie swisstopo.

Rückseite: ganze Karte, Höhenlinien alle 100 m (500-m-Linien breiter), Seen schraffiert,
           Pisten Emmen und Alpnach mit Beschriftung (Pisten genähert, vor dem Druck prüfen).
Vorderseite: Streifen unter dem Display, Bergpanorama vom Flugplatz Emmen nach Süden
             (Rigi, Stanserhorn, Pilatus) mit drei Bergketten und Gipfelnamen.
Die Dreiecksseiten bleiben glatt.

Aufruf:  python relief.py   -> staender_relief.stl
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from manifold3d import CrossSection, JoinType, Manifold

import carbon as C   # STEP laden, Umriss, Höhenfeld-Körper, Umwandlungen

C.FLAECHEN = {29: "rueckseite", 53: "vorne"}
C.RASTER = 0.07     # Auflösung (mm)
C.TIEFE = 0.30      # Untergrenze für den Höhenfeld-Körper

LINIE = 0.26        # Breite einer Höhenlinie (mm)
LINIE_500 = 0.40    # Breite jeder 500-m-Linie
T_LINIE = 0.16      # Tiefe Höhenlinie (mm)
T_SEE = 0.10        # Schraffur der Seen (mm)
LINIE_UFER = 0.30   # Uferlinie (mm)
SCHRAFFUR = 0.55    # Abstand der Wasserlinien (mm)
SCHRAFFUR_BREITE = 0.18
GLAETTEN = 1.4      # Glättung des Geländes (Rasterzellen à 150 m)
KARTE_EINZUG = 1.6  # Abstand Karte zur Randlinie (mm)
RANDLINIE = 0.30    # Breite der Randlinie (mm)
T_PISTE = 0.28      # Pisten (mm)
T_SCHRIFT = 0.20    # Schrift (mm)
SCHRIFT_MM = 3.0    # Schriftgrösse (Versalhöhe etwa 2.1 mm)
SPERRUNG = 0.45     # zusätzlicher Buchstabenabstand (mm)
HOF = 0.7           # freier Rand um die Schrift (mm)
ABSTAND = 100.0     # Höhenlinien-Abstand (m)

KARTE_KM = 64.0             # Breite der Karte West-Ost (km)
KARTE_E = 2667300.0         # Kartenmitte Ost (LV95), so dass Alpnach links der Aussparung liegt
KARTE_N = 1207766.0         # Kartenmitte Nord: zwischen Emmen und Alpnach
BAND_N = 1203300.0          # Vorderseite (Variante Karte): Band durch den Pilatus
VORNE = "panorama"          # "panorama" oder "karte"
PANO_LINIE = 0.42           # Silhouette (mm)
PANO_UNTEN = 0.5            # Abstand tiefster Punkt der Silhouette zum unteren Rand (mm)
PANO_OBEN = 1.2             # Platz über dem höchsten Gipfel für die Namen (mm)
PANO_SCHRIFT = 2.0          # Schriftgrösse Gipfelnamen (mm)
PANO_NAMEN = ()             # Gipfelnamen weggelassen
KOKARDE = (70.0, 0.4, 2.9)  # Hoheitszeichen: Mitte (mm rechts, mm oben), Radius (mm)
T_KOKARDE = 0.22            # Kreis vertieft (rot spritzen), Kreuz bleibt stehen (weiss)


def lv95(lat, lon):
    """WGS84 -> LV95 (Näherungsformel swisstopo, genau auf etwa 1 m)."""
    p = (lat * 3600 - 169028.66) / 10000
    l = (lon * 3600 - 26782.5) / 10000
    e = 2600072.37 + 211455.93 * l - 10938.51 * l * p - 0.36 * l * p * p - 44.54 * l ** 3
    n = 1200147.07 + 308807.95 * p + 3745.25 * l * l + 76.63 * p * p - 194.56 * l * l * p + 119.79 * p ** 3
    return e, n


# Pisten: Mitte (lat, lon), Richtung (Grad, rechtweisend genähert aus der Pistennummer), Länge (m),
# Beschriftung und deren Lage relativ zur Pistenmitte (mm rechts, mm oben, Ausrichtung)
PISTEN = {
    "Emmen": (47.0920, 8.3050, 40.0, 2500.0, "EMMEN", (3.2, -0.4, "links")),
    "Alpnach": (46.9435, 8.2840, 20.0, 2000.0, "ALPNACH", (-2.6, 1.6, "rechts")),
}


def daten():
    d = np.load("hoehen.npz")
    ee, nn, z = d["e"], d["n"], d["z"].astype(float)
    lokal_std = ndimage.generic_filter(z, np.std, size=3)
    flach = lokal_std < 0.25
    lab, k = ndimage.label(flach)
    groesse = ndimage.sum(flach, lab, range(1, k + 1))
    see = np.isin(lab, 1 + np.nonzero(groesse >= 12)[0])
    see = ndimage.binary_closing(ndimage.binary_dilation(see), iterations=1)
    see[:3, :] = see[-3:, :] = False
    see[:, :3] = see[:, -3:] = False
    return ee, nn, ndimage.gaussian_filter(z, GLAETTEN), ndimage.gaussian_filter(see.astype(float), 0.8)


DATEN = None


def rahmen(N):
    """Richtungen für den Betrachter vor der Fläche: rechts und oben in Weltkoordinaten."""
    oben = np.array([0, 0, 1.0]) - N[2] * N
    oben /= np.linalg.norm(oben)
    return np.cross(-N, oben), oben


def schrift(maske_form, xr, yo, texte, groesse=None, schnitt=None):
    """Text als Graustufenmaske 0..1 im Raster (xr nach rechts, yo nach oben)."""
    ny, nx = maske_form
    xmin, ymax = xr.min(), yo.max()
    bild = Image.new("L", (nx, ny), 0)
    zeich = ImageDraw.Draw(bild)
    px = 1 / C.RASTER
    font = ImageFont.truetype("C:/Windows/Fonts/bahnschrift.ttf", int(round((groesse or SCHRIFT_MM) * px)))
    if schnitt:
        font.set_variation_by_name(schnitt)
    for text, x_mm, y_mm, ausr in texte:
        # Position jedes Buchstabens aus der Länge des Textanfangs: Unterschneidung bleibt erhalten
        pos = [font.getlength(text[:k]) + k * SPERRUNG * px for k in range(len(text))]
        gesamt = font.getlength(text) + (len(text) - 1) * SPERRUNG * px
        cx = (x_mm - xmin) * px - {"rechts": gesamt, "mitte": gesamt / 2}.get(ausr, 0)
        cy = (ymax - y_mm) * px
        for ch, p in zip(text, pos):
            zeich.text((cx + p, cy), ch, font=font, fill=255, anchor="ls")
    return np.asarray(bild, float) / 255


def karte(gebiet, N, U, W, s, nc, pisten=True):
    ee, nn, zg, seef = DATEN
    (x0, y0), (x1, y1) = np.array(gebiet.bounds()[:2]), np.array(gebiet.bounds()[2:])
    bx0, by0 = x0 - 1, y0 - 1
    nx, ny = int((x1 + 1 - bx0) / C.RASTER) + 2, int((y1 + 1 - by0) / C.RASTER) + 2
    X, Y = np.meshgrid(bx0 + np.arange(nx) * C.RASTER, by0 + np.arange(ny) * C.RASTER)
    rechts, oben = rahmen(N)
    su, sw = np.sign(U @ rechts), np.sign(W @ oben)
    xr = su * (X - (x0 + x1) / 2)                # mm nach rechts (Osten)
    yo = sw * (Y - (y0 + y1) / 2)                # mm nach oben (Norden)
    EE = KARTE_E + xr / s * 1000
    NN = nc + yo / s * 1000
    fi = (NN - nn[0]) / (nn[1] - nn[0])
    fj = (EE - ee[0]) / (ee[1] - ee[0])
    m = int(1.2 / C.RASTER)   # Raster reicht 1 mm über die Fläche hinaus
    ok = (fj[m:-m, m:-m].min() > 2 and fj[m:-m, m:-m].max() < len(ee) - 3
          and fi[m:-m, m:-m].min() > 2 and fi[m:-m, m:-m].max() < len(nn) - 3)
    assert ok, "Karte ausserhalb der Daten"
    E = ndimage.map_coordinates(zg, [fi, fj], order=3, mode="nearest")
    Sf = ndimage.map_coordinates(seef, [fi, fj], order=3, mode="nearest")
    S = Sf > 0.5

    gy, gx = np.gradient(E, C.RASTER)
    grad = np.hypot(gx, gy) + 1e-6
    f = E / ABSTAND
    n = np.round(f)
    dist = np.abs(f - n) * ABSTAND / grad
    halb = np.where(np.mod(n, 5) == 0, LINIE_500, LINIE) / 2
    rille = np.clip(1 - (dist / halb) ** 2, 0, 1) ** 0.5
    rille[S] = 0
    tiefe = T_LINIE * rille
    sy, sx = np.gradient(Sf, C.RASTER)
    d_ufer = np.abs(Sf - 0.5) / (np.hypot(sx, sy) + 1e-6)
    tiefe = np.maximum(tiefe, T_LINIE * np.clip(1 - (d_ufer / (LINIE_UFER / 2)) ** 2, 0, 1) ** 0.5)
    phase = np.mod(yo, SCHRAFFUR) / SCHRAFFUR
    strich = np.clip(1 - ((phase - 0.5) / (SCHRAFFUR_BREITE / SCHRAFFUR / 2)) ** 2, 0, 1) ** 0.5
    tiefe = np.maximum(tiefe, T_SEE * strich * np.clip((Sf - 0.5) / 0.15, 0, 1))

    if pisten:
        texte, hof = [], np.zeros_like(tiefe, bool)
        for name, (plat, plon, rw, laenge, text, (dx_t, dy_t, ausr)) in PISTEN.items():
            pe, pn = lv95(plat, plon)
            px, py = (pe - KARTE_E) / 1000 * s, (pn - nc) / 1000 * s
            a = np.radians(rw)
            dx, dy = np.sin(a), np.cos(a)
            rx, ry = xr - px, yo - py
            laengs, quer = rx * dx + ry * dy, -rx * dy + ry * dx
            hl = laenge / 1000 * s / 2
            hof |= (np.abs(laengs) < hl + HOF) & (np.abs(quer) < 0.3 + HOF)
            piste = (np.abs(laengs) < hl) & (np.abs(quer) < 0.30)
            tiefe = np.where(piste, T_PISTE, tiefe)
            texte.append((text, px + dx_t, py + dy_t - SCHRIFT_MM * 0.35, ausr))
            innen = (gebiet ^ CrossSection.square([0.2, 0.2], center=True).translate(
                (su * px + (x0 + x1) / 2, sw * py + (y0 + y1) / 2))).area() > 0
            print(f"  {name}: Piste {2*hl:.1f} mm, Mitte {px:+.1f} mm rechts {py:+.1f} mm oben, "
                  f"{'auf der Karte' if innen else 'AUSSERHALB DER KARTE'}")
        t = schrift(tiefe.shape, xr, yo, texte)
        # Raster (Zeilen = Y, Spalten = X) an Betrachterbild (Zeilen nach unten, Spalten nach rechts) angleichen
        if sw > 0:
            t = t[::-1]
        if su < 0:
            t = t[:, ::-1]
        # freies Feld: Rechteck um jede Beschriftung
        lab, k = ndimage.label(ndimage.binary_dilation(t > 0.3, iterations=int(1.2 / C.RASTER)))
        for sl in ndimage.find_objects(lab):
            r0, r1 = max(sl[0].start - int(0.3 / C.RASTER), 0), sl[0].stop + int(0.3 / C.RASTER)
            hof[r0:r1, sl[1]] = True
        tiefe = np.where(hof & (tiefe < T_PISTE), 0, tiefe)
        tiefe = np.maximum(tiefe, T_SCHRIFT * t)
    print(f"  Massstab 1:{1e6 / s:,.0f}, Fläche {x1-x0:.0f} x {y1-y0:.0f} mm, Höhen {E.min():.0f}-{E.max():.0f} m")
    return bx0, by0, nx, ny, -tiefe


def panorama_band(gebiet, N, U, W):
    """Vorderseite: Bergsilhouette von Emmen nach Süden, mehrere Bergketten, Schraffur, Gipfelnamen."""
    import panorama as P
    (x0, y0), (x1, y1) = np.array(gebiet.bounds()[:2]), np.array(gebiet.bounds()[2:])
    bx0, by0 = x0 - 1, y0 - 1
    nx, ny = int((x1 + 1 - bx0) / C.RASTER) + 2, int((y1 + 1 - by0) / C.RASTER) + 2
    X, Y = np.meshgrid(bx0 + np.arange(nx) * C.RASTER, by0 + np.arange(ny) * C.RASTER)
    rechts, oben = rahmen(N)
    su, sw = np.sign(U @ rechts), np.sign(W @ oben)
    xr = su * (X - (x0 + x1) / 2)
    yo = sw * (Y - (y0 + y1) / 2)
    breite, hoehe = x1 - x0, y1 - y0
    unten = -hoehe / 2
    ketten = []
    for reichweite in (38000.0,):                          # nur die Silhouette, ruhiger
        P.REICHWEITE = reichweite
        az, w, _ = P.skyline()
        ketten.append(ndimage.gaussian_filter1d(w, 0.12 / (az[1] - az[0])))   # Rauschen der Daten glätten
    P.REICHWEITE = 38000.0
    wmin, wmax = ketten[0].min() - 0.25, ketten[0].max()   # Silhouette füllt die Höhe (überhöht)
    h_berg = hoehe - PANO_OBEN
    def y_von(w):
        return unten + PANO_UNTEN + (w - wmin) / (wmax - wmin) * (h_berg - PANO_UNTEN)
    az_x = P.AZ_LINKS + (xr + breite / 2) / breite * (P.AZ_RECHTS - P.AZ_LINKS)
    tiefe = np.zeros_like(xr)
    for i, w in enumerate(ketten):
        yk = y_von(np.interp(az_x, az, w))
        steig = np.gradient(yk, C.RASTER, axis=1)
        d = np.abs(yo - yk) / np.sqrt(1 + steig ** 2)
        d = np.where(yk < unten + PANO_UNTEN * 0.5, 99, d)   # vordere Kette nur, wo sie sichtbar über dem Rand liegt
        breite_l = (PANO_LINIE if i == 0 else LINIE) / 2
        tiefe = np.maximum(tiefe, (T_LINIE if i == 0 else T_LINIE * 0.85)
                           * np.clip(1 - (d / breite_l) ** 2, 0, 1) ** 0.5)
        if i == 0:
            fern = yk
    # Schraffur unter der Silhouette, wie bei den Seen
    phase = np.mod(yo - unten, SCHRAFFUR) / SCHRAFFUR
    strich = np.clip(1 - ((phase - 0.5) / (SCHRAFFUR_BREITE / SCHRAFFUR / 2)) ** 2, 0, 1) ** 0.5
    tiefe = np.maximum(tiefe, T_SEE * strich * ((fern - yo) > PANO_LINIE))
    # Gipfelnamen
    texte = []
    for name, (la, lo, h) in P.GIPFEL.items():
        if name not in PANO_NAMEN:
            continue
        pe, pn = lv95(la, lo)
        a = np.degrees(np.arctan2(pe - P.STANDORT[0], pn - P.STANDORT[1])) % 360
        x = (a - P.AZ_LINKS) / (P.AZ_RECHTS - P.AZ_LINKS) * breite - breite / 2
        yk = y_von(np.interp(a, az, ketten[0]))
        texte.append((f"{name} {h}", x, min(yk + 0.9, hoehe / 2 - PANO_SCHRIFT * 0.75), "mitte"))
    t = schrift(tiefe.shape, xr, yo, texte, PANO_SCHRIFT, "SemiBold")
    if sw > 0:
        t = t[::-1]
    if su < 0:
        t = t[:, ::-1]
    # Jet mit gestrichelter Steigflugbahn über der flachen Strecke zwischen Rigi und Stanserhorn
    xa, xb = -52.0, -16.0
    ya = y_von(np.interp(P.AZ_LINKS + (xa + breite / 2) / breite * (P.AZ_RECHTS - P.AZ_LINKS), az, ketten[0])) + 0.7
    yb = hoehe / 2 - 1.6
    u = np.clip((xr - xa) / (xb - xa), 0, 1)
    yb_kurve = ya + (yb - ya) * u ** 1.8                      # flach abheben, dann steiler
    steig = np.gradient(yb_kurve, C.RASTER, axis=1)
    d = np.abs(yo - yb_kurve) / np.sqrt(1 + steig ** 2)
    laenge = (xr - xa) * np.sqrt(1 + steig ** 2)
    strich = (np.mod(laenge, 1.4) < 0.8) & (xr > xa) & (xr < xb - 2.2)
    tiefe = np.maximum(tiefe, T_LINIE * strich * np.clip(1 - (d / 0.13) ** 2, 0, 1) ** 0.5)
    ny_, nx_ = tiefe.shape
    jet = Image.new("L", (nx_, ny_), 0)
    gl = Image.new("L", (200, 200), 0)
    f = ImageFont.truetype("C:/Windows/Fonts/seguisym.ttf", int(3.6 / C.RASTER))
    ImageDraw.Draw(gl).text((100, 100), "✈", font=f, fill=255, anchor="mm")
    winkel = np.degrees(np.arctan2(yb - ya, (xb - xa) / 1.8))  # Richtung am Ende der Bahn
    gl = gl.rotate(winkel, resample=Image.BICUBIC)
    jx, jy = (xb - xr.min()) / C.RASTER, (yo.max() - yb) / C.RASTER
    jet.paste(gl, (int(jx - 100), int(jy - 100)), gl)
    j = np.asarray(jet, float) / 255
    if sw > 0:
        j = j[::-1]
    if su < 0:
        j = j[:, ::-1]
    t = np.maximum(t, j)
    frei = ndimage.binary_dilation(t > 0.3, iterations=int(0.5 / C.RASTER))
    tiefe = np.where(frei, 0, tiefe)
    tiefe = np.maximum(tiefe, T_SCHRIFT * t)
    # Hoheitszeichen: Kreis mit Schweizerkreuz (Arme 1/6 länger als breit -> Breite = 0.3 x Spannweite)
    kx, ky, kr = KOKARDE
    dx, dy = xr - kx, yo - ky
    r = np.hypot(dx, dy)
    spann = 1.24 * kr
    b = 0.3 * spann
    kreuz = ((np.abs(dx) < b / 2) & (np.abs(dy) < spann / 2)) | ((np.abs(dy) < b / 2) & (np.abs(dx) < spann / 2))
    tiefe = np.where(r < kr + 0.5, 0, tiefe)                 # freier Rand um das Zeichen
    tiefe = np.where((r < kr) & ~kreuz, T_KOKARDE, tiefe)
    print(f"  Panorama {P.AZ_LINKS:.0f}-{P.AZ_RECHTS:.0f} Grad, Höhenwinkel {wmin:.1f}-{wmax:.1f} Grad, Fläche {breite:.0f} x {hoehe:.1f} mm")
    return bx0, by0, nx, ny, -tiefe


def flaeche(prisma, flaechen, ft):
    pts, tris, V = flaechen[ft]
    origin = pts.mean(0)
    _, _, vt = np.linalg.svd(pts - origin)
    N = vt[2]
    probe = Manifold.cube([0.2, 0.2, 0.2], center=True).translate(tuple(origin + 0.5 * N))
    if (prisma ^ probe).volume() > 1e-6:
        N = -N
    U = np.array([1.0, 0, 0]) - N[0] * N
    U /= np.linalg.norm(U)
    W = np.cross(N, U)
    return C.rahmen_2d(tris, V, origin, U, W), origin, U, W, N


def abtrag(gebiet, origin, U, W, N, s, nc, pisten, art="karte"):
    innen = gebiet.offset(-KARTE_EINZUG, join_type=JoinType.Round)
    if art == "panorama":
        bx0, by0, nx, ny, oben = panorama_band(innen, N, U, W)
    else:
        bx0, by0, nx, ny, oben = karte(innen, N, U, W, s, nc, pisten)
    stehen = C.hoehenfeld_koerper(bx0, by0, nx, ny, oben)
    platte = innen.extrude(C.TIEFE + 1.5).translate((0, 0, -C.TIEFE - 0.5))
    ring = gebiet - gebiet.offset(-RANDLINIE, join_type=JoinType.Round)
    rand = ring.extrude(T_LINIE + 1.0).translate((0, 0, -T_LINIE))
    return ((platte - stehen) + rand).transform(np.column_stack([U, W, N, origin]).tolist())


def main():
    global DATEN
    DATEN = daten()
    koerper, flaechen = C.lade()
    prisma = C.zu_manifold(koerper[1])

    print("Rückseite")
    g, o, U, W, N = flaeche(prisma, flaechen, 29)
    g = g.offset(-3.0, join_type=JoinType.Round)
    (x0, _), (x1, _) = np.array(g.bounds()[:2]), np.array(g.bounds()[2:])
    s = (x1 - x0 - 2 * KARTE_EINZUG) / KARTE_KM          # mm pro km, für beide Seiten gleich
    hinten = abtrag(g, o, U, W, N, s, KARTE_N, True)

    print("Vorderseite")
    g, o, U, W, N = flaeche(prisma, flaechen, 53)
    g = g.offset(-2.0, join_type=JoinType.Round)
    vorne = abtrag(g, o, U, W, N, s, BAND_N, False, VORNE)

    neu = prisma - hinten - vorne
    t = C.zu_trimesh(neu)
    t.export("staender_relief.stl")
    print("staender_relief.stl", "dicht" if t.is_watertight else "NICHT DICHT", len(t.faces), "Dreiecke")


if __name__ == "__main__":
    main()
