"""Seitenansichten aus den FlightGear-3D-Modellen rendern (einmalig, Ergebnis in modelle/fertig/<TYP>.npz).

Stil wie ein technischer Stich:
- Kontur und Paneelkanten (Grenzen zwischen Bauteilen) als Linien,
- Schattierung aus einem Licht von vorne oben als Tonwert (wird beim Einsetzen fein gestreut),
- Verglasung dunkel, Fahrwerk, Innenraum, Lichter und Bodengerät weggelassen (Flug, Fahrwerk eingefahren).

Aufruf:  python -m modelle.bauen [TYP ...]
"""
from __future__ import annotations

import os
import re
import sys
import time

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from modelle import ac3d

HIER = os.path.dirname(os.path.abspath(__file__))
ROH, FERTIG = os.path.join(HIER, "roh"), os.path.join(HIER, "fertig")
B, H = 840, 216          # Arbeitsauflösung (dreifach von 280 x 72)

# Typ -> Dateien (Teile werden zusammengelegt)
MODELLE = {
    "F18": ["F18"], "PC21": ["PC21"], "PC7": ["PC7"], "PC9": ["PC9"], "PC12": ["PC12"], "PC24": ["PC24"],
    "PC6": ["PC6"], "B738": ["B738", "B738_winglet", "B738_LWing", "B738_RWing", "B738_HorzStab", "B738_VertStab"], "A320": ["A320", "A320_cfm"], "A346": ["A346"],
    # Teile mit eigener Lage: (Datei, Versatz x hinten, y oben, z) in AC-Koordinaten, aus den XML-Dateien
    # des Modells (A380/XML/Wings: Flügel 31.496/4.658, Triebwerke über die Pylone)
    "A388": ["A388", ("A388_wings", (31.496, 4.658, 0.0)),
             ("A388_cowl", (39.658, 3.784, 25.7)), ("A388_cowl", (31.345, 2.844, 14.8)),
             ("A388_cowl", (31.345, 2.844, -14.8)), ("A388_cowl", (39.658, 3.784, -25.7))], "B788": ["B788"], "B744": ["B744", "B744_wings", "B744_eng"],
    "DH8D": ["DH8D"], "AT75": ["AT75", "AT75_eng"], "CRJ9": ["CRJ9"], "E145": ["E145"], "SR22": ["SR22"],
    "DA40": ["DA40"], "EC35": ["EC35"], "AS32": ["AS32"], "C750": ["C750"], "C208": ["C208"], "DHC6": ["DHC6"],
    "BE20": ["BE20"], "P28A": ["P28A"], "C130": ["C130"], "EUFI": ["EUFI"], "F16": ["F16"], "F35": ["F35"],
    # Allgemeine Luftfahrt
    "C180": ["C180"], "C172": ["C172"], "C182": ["C182"], "C210": ["C210"], "PA18": ["PA18"], "DA42": ["DA42"],
    "DR40": ["DR40"], "P68": ["P68"], "P06T": ["P06T"], "TBM9": ["TBM9"], "KODI": ["KODI"], "D228": ["D228"],
    # Helikopter
    "R44": ["R44"], "R22": ["R22"], "B06": ["B06"], "GAZL": ["GAZL"], "AS65": ["AS65"], "S76": ["S76"], "B105": ["B105"],
    # Jets
    "B77W": ["B77W"], "A306": ["A306", "A306_eng", "A306_tail", "A306_wings"], "FA50": ["FA50"], "C550": ["C550"],
    "B461": ["B461"], "F100": ["F100"], "B752": ["B752", "B752_eng"],
}
WEG = re.compile(r"(gear|wheel|tyre|tire|strut|scissor|hubcap|gbox|pilot|human|crew|shadow|light|beacon|strobe|"
                 r"lcd|hud|interior|cockpit|panel|seat|instrument|inner|placard|pushback|chock|cone|disc|blur|"
                 r"missile|weapon|bomb|pylon_?store|flightdeck|cabin|yoke|stick|pedal|glareshield|mfd|pfd|"
                 r"refuel|reflect|rain|fog|smoke|contrail|ground|ramp|stairs|gpu|trailer|tow|cover|flag|"
                 r"pitot.?cover|remove.?before|tiedown|reverser|spoiler_up|parachute|dragchute|vapour|afterburner|flame|"
                 r"spot|chok|flotteur|float|roue|^axe|disk)", re.I)
# Ausrüstungsvarianten, die im Modell alle gleichzeitig vorhanden sind
EXTRA_WEG = {"S76": re.compile(r"(tailfast|fastblade|ai.slipface|shaded)", re.I),
             "EC35": re.compile(r"(emergfloat|highskid|longskid|snowboard|wirecutter_(up|highskid|midskid)|flir|hellas|radom|"
                                r"winch|multifunction|sandfilter|^plane|searchlight|ibf|loudspeaker|mirror|cargohook|buckle|"
                                r"midskid|triangle|roundstep|standardstep|wiper)", re.I)}
GLAS = re.compile(r"(glass|glas|window|windshield|windscreen|canopy_glass|transparen)", re.I)


def laden(typ):
    T, N, M, mats = [], [], [], []
    for teil in MODELLE[typ]:
        datei, versatz = teil if isinstance(teil, tuple) else (teil, None)
        t, n, m, ma = ac3d.lesen(os.path.join(ROH, datei + ".ac"))
        if versatz is not None:
            t = [P + np.array(versatz) for P in t]
        T += t
        N += [datei + ":" + x for x in n]
        M.append(m + len(mats))
        mats += ma
    return T, N, np.concatenate(M), mats


def rendern(typ, von_links=True):
    T, N, M, mats = laden(typ)
    extra = EXTRA_WEG.get(typ)
    kurz = [n.split(":")[-1].split("/")[-1] for n in N]
    trans = np.array([mats[m]["trans"] if 0 <= m < len(mats) else 0.0 for m in M])
    glasname = np.array([bool(GLAS.search(n) or (0 <= m < len(mats) and GLAS.search(mats[m]["name"] or ""))) for n, m in zip(N, M)])
    behalten = np.array([bool(not WEG.search(k) and not (extra and extra.search(k))) for k in kurz], bool)
    behalten &= ~((trans > 0.6) & ~glasname)            # Propellerscheiben, Schatten, Effekte
    glas = glasname | ((trans > 0.15) & (trans <= 0.6))
    idx = np.nonzero(behalten)[0]
    T = [T[i] for i in idx]
    glas = glas[idx]
    objekt = np.array([hash(N[i]) & 0xFFFFFF for i in idx], np.int64)
    alle = np.concatenate(T)
    # Ansicht: Nase rechts (FlightGear: Nase bei -x), oben = +y, Tiefe = z
    xmin, xmax = (-alle[:, 0]).min(), (-alle[:, 0]).max()
    ymin, ymax = alle[:, 1].min(), alle[:, 1].max()
    rand = 10
    s = min((B - 2 * rand) / (xmax - xmin), (H - 2 * rand) / (ymax - ymin))
    ox = rand + ((B - 2 * rand) - (xmax - xmin) * s) / 2 - xmin * s
    oy = H - rand - ((H - 2 * rand) - (ymax - ymin) * s) / 2 + ymin * s
    # Normalen nach Newell (auch für Vielecke), zur Kamera gedreht
    nrm = np.zeros((len(T), 3))
    tiefe = np.zeros(len(T))
    for j, P in enumerate(T):
        Q = np.roll(P, -1, axis=0)
        nrm[j] = [np.sum((P[:, 1] - Q[:, 1]) * (P[:, 2] + Q[:, 2])), np.sum((P[:, 2] - Q[:, 2]) * (P[:, 0] + Q[:, 0])),
                  np.sum((P[:, 0] - Q[:, 0]) * (P[:, 1] + Q[:, 1]))]
        tiefe[j] = P[:, 2].mean() if von_links else -P[:, 2].mean()
    lang = np.linalg.norm(nrm, axis=1)
    ok = lang > 1e-12
    nrm[ok] /= lang[ok, None]
    zkam = nrm[:, 2] if von_links else -nrm[:, 2]
    nrm[zkam < 0] *= -1
    L = np.array([-0.45, 0.75, 0.5 if von_links else -0.5])
    L /= np.linalg.norm(L)
    hell = np.clip(nrm @ L, 0, 1)
    ton = np.clip((0.80 - hell) / 0.80, 0, 1) ** 1.4 * 0.5
    ton[glas] = 0.85
    # Maler-Algorithmus: hinten zuerst
    reihenfolge = np.argsort(tiefe)
    bild = Image.new("L", (B, H), 0)
    idb = Image.new("I", (B, H), 0)
    zb = Image.new("F", (B, H), -1e9)
    d, di, dz = ImageDraw.Draw(bild), ImageDraw.Draw(idb), ImageDraw.Draw(zb)
    for k in reihenfolge:
        if not ok[k]:
            continue
        P = list(zip((ox - T[k][:, 0] * s).tolist(), (oy - T[k][:, 1] * s).tolist()))
        d.polygon(P, fill=int(ton[k] * 255))
        di.polygon(P, fill=int(objekt[k]) + 1)
        dz.polygon(P, fill=float(tiefe[k]))
    ton_a = np.array(bild, float) / 255
    ida = np.array(idb)
    za = np.array(zb)
    maske = ida > 0
    # Linien: Umriss, Bauteilgrenzen, Tiefensprünge
    kante = np.zeros_like(maske)
    for dy, dx in ((0, 1), (1, 0)):
        a1 = ida[: H - dy, : B - dx]
        a2 = ida[dy:, dx:]
        z1 = za[: H - dy, : B - dx]
        z2 = za[dy:, dx:]
        unterschied = (a1 != a2) & ((a1 > 0) | (a2 > 0))
        sprung = (np.abs(z1 - z2) > (ymax - ymin) * 0.04) & (a1 > 0) & (a2 > 0)
        kante[: H - dy, : B - dx] |= unterschied | sprung
    umriss = maske & ~ndimage.binary_erosion(maske)
    umriss = ndimage.binary_dilation(umriss)           # Kontur kräftiger
    kante = kante & ~umriss
    os.makedirs(FERTIG, exist_ok=True)
    np.savez_compressed(os.path.join(FERTIG, typ + ".npz"), ton=(ton_a * 255).astype(np.uint8), maske=maske,
                        umriss=umriss, kante=kante, laenge_m=np.array(xmax - xmin))
    return ton_a, maske, umriss, kante


def vorschau(typen, pfad):
    from kunst import Blatt
    import relief
    b = Blatt()
    for i, t in enumerate(typen):
        x, y = 8 + (i % 2) * 400, 6 + (i // 2) * 92
        b.text(x, y + 10, t, 9, "SemiBold")
        einsetzen(b, (x, y + 14, x + 280, y + 14 + 72), t)
    b.fertig().save(pfad)


# ICAO-Typcode -> Modell (Präfixe, längster Treffer gewinnt)
ZUORDNUNG = {
    "F18": "F18", "PC21": "PC21", "PC7": "PC7", "PC9": "PC9", "PC12": "PC12", "PC24": "PC24",
    "B73": "B738", "B37M": "B738", "B38M": "B738", "B39M": "B738", "A318": "A320", "A319": "A320", "A32": "A320",
    "A20N": "A320", "A21N": "A320", "A34": "A346", "A388": "A388", "A38": "A388", "B78": "B788", "B74": "B744",
    "DH8": "DH8D", "AT4": "AT75", "AT7": "AT75", "CRJ": "CRJ9", "E135": "E145", "E145": "E145", "E35L": "E145",
    "SR20": "SR22", "SR22": "SR22", "S22T": "SR22", "DA40": "DA40", "EC35": "EC35", "H135": "EC35", "EC45": "EC35",
    "AS32": "AS32", "AS3B": "AS32", "EC25": "AS32", "AS53": "AS32", "C750": "C750", "C208": "C208", "DHC6": "DHC6",
    "BE20": "BE20", "B350": "BE20", "BE9L": "BE20", "BE30": "BE20", "P28": "P28A", "C130": "C130", "C30J": "C130",
    "EUFI": "EUFI", "F16": "F16", "F35": "F35", "PC6": "PC6",
    "C180": "C180", "C185": "C180", "C170": "C180", "C172": "C172", "C177": "C172", "C150": "C172", "C152": "C172",
    "C182": "C182", "C206": "C182", "T206": "C182", "C207": "C182", "C210": "C210", "P210": "C210", "T210": "C210",
    "PA18": "PA18", "PA22": "PA18", "J3": "PA18", "CUB": "PA18", "DA42": "DA42", "DA62": "DA42",
    "DR40": "DR40", "DR30": "DR40", "DR22": "DR40", "P68": "P68", "P06T": "P06T", "P2006": "P06T",
    "TBM": "TBM9", "KODI": "KODI", "D228": "D228",
    "R44": "R44", "R66": "R44", "R22": "R22", "B06": "B06", "B407": "B06", "B505": "B06", "GAZL": "GAZL",
    "AS65": "AS65", "S76": "S76", "B105": "B105", "BK17": "B105",
    "B77": "B77W", "A306": "A306", "A30B": "A306", "A310": "A306", "FA50": "FA50", "F900": "FA50", "FA7X": "FA50",
    "F2TH": "FA50", "B46": "B461", "RJ": "B461", "F100": "F100", "F70": "F100", "B75": "B752",
}


def modell_fuer(code: str) -> str | None:
    c = (code or "").upper()
    treffer = [k for k in ZUORDNUNG if c.startswith(k)]
    if not treffer:
        return None
    m = ZUORDNUNG[max(treffer, key=len)]
    return m if os.path.exists(os.path.join(FERTIG, m + ".npz")) else None


# Helikopter, deren Hauptrotor im Modell als eigene Datei fehlt: Mast und Blatt dazuzeichnen
# (Anteil der Rumpflänge für das Blatt, Lage des Masts in Rumpflängen ab der Nase)
ROTOR_DAZU = {"R44": (1.05, 0.31), "B06": (0.95, 0.42), "GAZL": (0.95, 0.40), "AS65": (0.95, 0.40)}


def rotor(b, box, typ):
    """Hauptrotor über dem Modell: Mast vom Kabinendach und ein Blatt quer, wie im Flug von der Seite."""
    if typ not in ROTOR_DAZU:
        return
    f = np.load(os.path.join(FERTIG, typ + ".npz"))
    m = f["maske"]
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    sk = min(w / B, h / H)
    ox, oy = x0 + (w - B * sk) / 2, y0 + (h - H * sk) / 2
    spalten = np.nonzero(m.any(0))[0]
    links, rechts = spalten.min(), spalten.max()
    laenge = rechts - links
    blatt, mast_ab_nase = ROTOR_DAZU[typ]
    mx = int(rechts - mast_ab_nase * laenge)
    zeilen = np.nonzero(m[:, max(0, mx - 3):mx + 4].any(1))[0]
    if not len(zeilen):
        return
    dach = zeilen.min()
    X = lambda v: ox + v * sk
    Y = lambda v: oy + v * sk
    top = dach - 0.07 * laenge
    b.linie([(X(mx), Y(dach)), (X(mx), Y(top))], 2.2)
    b.linie([(X(mx - blatt * laenge / 2), Y(top)), (X(mx + blatt * laenge / 2), Y(top))], 1.6)
    b.rechteck((X(mx) - 3, Y(top) - 2.2, X(mx) + 3, Y(top) + 2.2))


def einsetzen(b, box, typ, militaer=False):
    """Fertige Seitenansicht in box eines kunst.Blatt setzen. Rückgabe False, wenn kein Modell da ist."""
    p = os.path.join(FERTIG, typ + ".npz")
    if not os.path.exists(p):
        return False
    import relief
    f = np.load(p)
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    w, h = x1 - x0, y1 - y0
    ton = Image.fromarray(f["ton"]).resize((w * 3, h * 3), Image.BILINEAR)
    # Seitenverhältnis halten: in Arbeitsauflösung ist es B:H, Box ist w:h -> zentriert einpassen
    sk = min(w * 3 / B, h * 3 / H)
    gw, gh = int(B * sk), int(H * sk)
    ox, oy = (w * 3 - gw) // 2, (h * 3 - gh) // 2

    def gross(a, modus=Image.BILINEAR):
        return np.array(Image.fromarray(a).resize((gw, gh), modus))
    t3 = gross(f["ton"]).astype(float) / 255
    m3 = gross((f["maske"] * 255).astype(np.uint8)) > 127
    u3 = gross((f["umriss"] * 255).astype(np.uint8)) > 60
    k3 = gross((f["kante"] * 255).astype(np.uint8)) > 90
    # Fläche: weiss frei, Ton gestreut
    voll = np.zeros((h * 3, w * 3), float)
    voll[oy:oy + gh, ox:ox + gw] = t3
    mm = np.zeros((h * 3, w * 3), bool)
    mm[oy:oy + gh, ox:ox + gw] = m3
    m1 = np.array(Image.fromarray((mm * 255).astype(np.uint8)).resize((w, h), Image.BOX)) > 127
    t1 = np.array(Image.fromarray((voll * 255).astype(np.uint8)).resize((w, h), Image.BOX)).astype(float) / 255
    b.raster[y0:y0 + h, x0:x0 + w] &= ~m1
    b.raster[y0:y0 + h, x0:x0 + w] |= relief.atkinson(t1 * m1) & m1
    # Linien in die Tinte (dreifache Auflösung)
    lin = np.zeros((h * 3, w * 3), np.uint8)
    lin[oy:oy + gh, ox:ox + gw] = np.where(u3, 255, np.where(k3, 150, 0))
    t = np.array(b.tinte)
    sub = t[y0 * 3:(y0 + h) * 3, x0 * 3:(x0 + w) * 3]
    t[y0 * 3:(y0 + h) * 3, x0 * 3:(x0 + w) * 3] = np.maximum(sub, lin[:sub.shape[0], :sub.shape[1]])
    b.tinte = Image.fromarray(t)
    b._d["tinte"] = ImageDraw.Draw(b.tinte)
    if militaer:
        # Hoheitszeichen auf das Seitenleitwerk: hinterstes Fünftel, oberer Teil der Silhouette
        ys, xs = np.nonzero(m1)
        if len(xs):
            xa, xb = xs.min(), xs.max()
            hinten = xs < xa + (xb - xa) * 0.16
            if hinten.any():
                yo = ys[hinten].min()
                ym = int(np.median(ys[hinten]))
                cy = yo + (ym - yo) * 0.55
                spalte = xs[hinten & (ys > cy - 2) & (ys < cy + 2)]
                cx = spalte.mean() if len(spalte) else xa + (xb - xa) * 0.08
                X, Y, hh = x0 + cx, y0 + cy, 4.2
                b.rechteck((X - hh - 1, Y - hh - 1, X + hh + 1, Y + hh + 1), ebene="frei")
                b.rechteck((X - hh, Y - hh, X + hh, Y + hh))
                a, d2 = hh * 0.62, hh * 0.21
                b.rechteck((X - a, Y - d2, X + a, Y + d2), ebene="papier")
                b.rechteck((X - d2, Y - a, X + d2, Y + a), ebene="papier")
    return True


if __name__ == "__main__":
    typen = sys.argv[1:] or list(MODELLE)
    for t in typen:
        t0 = time.time()
        try:
            rendern(t)
            print(t, "ok", round(time.time() - t0, 1), "s", flush=True)
        except Exception as e:
            print(t, "FEHLER", e, flush=True)
    vorschau(typen[:10], os.path.join(HIER, "vorschau.png"))
