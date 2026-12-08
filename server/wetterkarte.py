"""Wetterseite, Fassung 2: Wetterkarte mit Relief links, Wetter und Flugwetter rechts.

Karte
- Relief mit Licht und Schatten nach dem aktuellen Sonnenstand (wie die Lagekarte), nachts als Nachtkarte.
- Nebelmeer: Liegt Hochnebel in den Tälern und sind die Gipfel frei, wird das Gelände unter der
  Nebelobergrenze weiss geflutet und mit feinen Wellenlinien gezeichnet. Die Obergrenze ergibt sich
  aus den Punkten im Nebel und den freien Punkten darüber.
- Nullgradgrenze als gestrichelte Höhenlinie im Gelände, beschriftet.
- Regen schraffiert, Schnee gepunktet, nach den Werten eines Punktrasters über der Karte.
- Wenige Messpunkte mit Temperatur: Tal und Gipfel, so wird eine Inversion sofort sichtbar.
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

import relief
import sources
import wetter as W1
from kunst import Blatt, W, H
from tracker import kopf_rechts, Projektion, _einbrennen, _kollision, _gitter, _oberrhein, _oberrhein_flaechen

KOPF = 24
KARTE = (0, KOPF, 500, H)
SP0, SP1 = 518, W - 14
MITTE = (SP0 + SP1) // 2 + 4
RADIUS = 42
STATIONEN = [("Luzern", 47.050, 8.307, "ort"), ("Pilatus", 46.979, 8.256, "gipfel"), ("Rigi", 47.057, 8.485, "gipfel"),
             ("Titlis", 46.772, 8.438, "gipfel"), ("Engelberg", 46.820, 8.405, "ort"), ("Napf", 47.004, 7.940, "gipfel"),
             ("Zug", 47.166, 8.515, "ort"),
             ("Freiburg", 47.995, 7.850, "ort"), ("Basel", 47.558, 7.588, "ort"), ("Mulhouse", 47.750, 7.336, "ort"),
             ("Belchen", 47.822, 7.833, "gipfel"), ("Blauen", 47.786, 7.692, "gipfel"), ("Feldberg", 47.874, 8.004, "gipfel")]
TAGE = ["MO", "DI", "MI", "DO", "FR", "SA", "SO"]


def _deg(v) -> str:
    n = round(v)
    return f"{0 if n == 0 else n}°"


def _raster(cfg, m):
    """Punktraster 6 x 6 über der Karte plus Messpunkte."""
    pts = []
    for j in range(6):
        for i in range(6):
            x = m.x0 + (i + 0.5) * (m.x1 - m.x0) / 6
            y = m.y0 + (j + 0.5) * (m.y1 - m.y0) / 6
            pts.append(m.ll(x, y))
    pts += [(la, lo) for _, la, lo, _ in _stationen(m)]
    return pts


def _stationen(m):
    """Messpunkte, die auf dieser Karte liegen (nur diese werden abgefragt)."""
    return [s for s in STATIONEN if m.innen(*m.xy(s[1], s[2]), 30)]


def _feld(werte, m, w, h):
    """6 x 6 Werte weich auf die Kartenfläche interpolieren."""
    a = np.array(werte, float).reshape(6, 6)
    gross = ndimage.zoom(a, (h / 6, w / 6), order=1, mode="nearest")
    return ndimage.gaussian_filter(gross[:h, :w], 6)


RICHTUNG = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]


def fliegerisch(cfg) -> bool:
    """Fliegerische Einheiten (kt, ft, Okta, inHg) nur, wo es so eingestellt ist; sonst metrisch."""
    return cfg.get("einheiten", "metrisch") == "luftfahrt"


def _kmh(text: str) -> str:
    """Knoten in einem Satz in km/h umrechnen."""
    import re
    return re.sub(r"(\d+) kt", lambda mt: f"{round(int(mt.group(1)) * 1.852)} km/h", text)


def _in_schweiz(cfg) -> bool:
    """Grob: Föhn und Schweizer Druckdifferenzen nur für Orte in der Schweiz."""
    la, lo = cfg["lat"], cfg["lon"]
    return 45.8 < la < 47.81 and 5.95 < lo < 10.5 and not (la > 47.56 and lo < 8.4)


def _etikett(b: Blatt, x, y, text, linie_bis=None):
    w = b.text(x, y, text.upper(), 8.6, "SemiBold", 1.4)
    if linie_bis:
        b.linie([(x + w + 6, y - 3), (linie_bis, y - 3)], 1)
    return w


def karte(b: Blatt, cfg, feld, frost_m, sonne):
    m = Projektion(KARTE, cfg["lat"], cfg["lon"], RADIUS)
    x0, y0 = int(m.x0), int(m.y0)
    w, h = int(m.x1) - x0, int(m.y1) - y0
    sl = (slice(y0, y0 + h), slice(x0, x0 + w))
    g = relief.gelaende(m, sonne, nachtkarte=sonne[1] < -6, hoehenton=cfg.get("hoehenton", 0.0))
    yy, xx = np.mgrid[sl[0], sl[1]]
    notizen = []
    belegt = []
    if g is None:
        return m, notizen
    grund = g.relief.copy()
    wetterflaeche = np.zeros_like(grund)   # Regen und Nebel: dort kein Waldraster darüber
    zz = g.hoehe if g.hoehe is not None else np.zeros((h, w))

    # ---- Radar (RainViewer): Stufen nach dBZ, Regen schraffiert, Schnee gepunktet
    try:
        import radar
        rad = radar.bild(m, w, h, x0, y0)
    except Exception as e:
        print("radar:", e)
        rad = None
    if rad is not None:
        dbz = np.nan_to_num(rad["dbz"], nan=0.0)
        nass = dbz >= 12
        nass = ndimage.binary_opening(nass, iterations=1)
        wetterflaeche |= nass
        if nass.any():
            sch = rad["schnee"] & nass
            reg = nass & ~sch
            grund &= ~(nass & ((yy % 2 == 0) | (xx % 2 == 0)))         # Relief darunter aufhellen, bleibt lesbar
            d1 = (xx - yy) % 6 == 0
            d2 = (xx + yy) % 6 == 0
            stark = dbz >= 30
            sehr = dbz >= 42
            grund |= reg & d1
            grund |= reg & stark & (((xx - yy) % 3) == 0)
            grund |= reg & sehr & d2
            grund |= sch & (xx % 4 == 0) & (yy % 4 == 0)
            grund |= sch & stark & ((xx + 2) % 4 == 0) & ((yy + 2) % 4 == 0)
            rand = nass & ~ndimage.binary_erosion(nass)
            grund |= rand & ((xx + yy) % 3 != 0)
            if sehr.sum() > 30:
                lab, k = ndimage.label(sehr)
                gr = ndimage.sum(sehr, lab, range(1, k + 1))
                cy, cx = ndimage.center_of_mass(lab == 1 + int(np.argmax(gr)))
                notizen.append(("zelle", x0 + int(cx), y0 + int(cy), int(dbz[int(cy), int(cx)])))

    if feld:
        raster = feld[:36]
        tief = [p["current"].get("cloud_cover_low") or 0 for p in raster]
        hoehe = [p.get("elevation") or 0 for p in raster]
        regen = [p["current"].get("precipitation") or 0 for p in raster]
        schnee = [p["current"].get("snowfall") or 0 for p in raster]
        # ---- Nebelmeer: Punkte im Nebel und freie Punkte darüber
        alle = list(zip(tief, hoehe)) + [((p["current"].get("cloud_cover_low") or 0), p.get("elevation") or 0) for p in feld[36:]]
        neblig = [z for c, z in alle if c >= 70]
        frei_hoch = [z for c, z in alle if c <= 25 and neblig and z > max(neblig)]
        obergrenze = None
        if neblig and frei_hoch:
            obergrenze = min(max(neblig) + 250, min(frei_hoch) - 100)
        elif neblig and len(neblig) >= len(alle) * 0.5:
            # alles zu: über den Gipfeln wissen wir nichts, Grenze knapp über dem höchsten Nebelpunkt
            obergrenze = None
        if obergrenze:
            nebel = (_feld(tief, m, w, h) >= 45) & (zz < obergrenze)
            nebel = ndimage.binary_opening(nebel, iterations=2)
            nebel = ndimage.binary_closing(nebel, iterations=2)
            if nebel.sum() > 200:
                wetterflaeche |= nebel
                grund &= ~nebel
                welle = ((yy + np.round(1.8 * np.sin(xx / 8.0 + yy / 23.0))).astype(int) % 8 == 0) & (xx % 3 != 2)
                kueste = nebel & ~ndimage.binary_erosion(nebel)
                grund |= (nebel & welle) | (kueste & ((xx + yy) % 2 == 0))
                # Beschriftung auf der grössten Nebelfläche
                lab, k = ndimage.label(nebel)
                if k:
                    gr = ndimage.sum(nebel, lab, range(1, k + 1))
                    gross = 1 + int(np.argmax(gr))
                    innen = ndimage.distance_transform_edt(lab == gross)
                    cy, cx = np.unravel_index(np.argmax(innen), innen.shape)
                    notizen.append(("nebel", x0 + cx, y0 + cy, int(round(obergrenze / 50) * 50)))
        # ---- Niederschlag: Radar, sonst Modellwerte
        if rad is None:
            rf = _feld(regen, m, w, h)
            sf = _feld(schnee, m, w, h)
            grund |= (rf > 0.15) & (sf <= 0.05) & ((xx - 2 * yy) % 7 == 0)
            grund |= (sf > 0.05) & (xx % 5 == 0) & (yy % 5 == 0)
            grund |= (sf > 0.05) & ((xx + 2) % 5 == 0) & ((yy + 2) % 5 == 0)

    # ---- Nullgradgrenze als Höhenlinie
    if frost_m and zz.max() > frost_m > zz.min():
        # Fein und ruhig: geglättetes Gelände, kleine Inseln (Einzelgipfel) und Löcher weg, dünne
        # gestrichelte Linie. Dick gezeichnet wurde sie in den Alpen zu schwarzen Würmern entlang der Grate.
        ueber = ndimage.gaussian_filter(zz, 4.0) >= frost_m
        def _klein(maske):
            lab, k = ndimage.label(maske)
            if not k:
                return np.zeros_like(maske)
            gr = ndimage.sum(maske, lab, range(1, k + 1))
            return np.isin(lab, 1 + np.nonzero(gr < 900)[0])
        ueber = ueber & ~_klein(ueber)
        ueber = ueber | _klein(~ueber)
        linie = ueber & ~ndimage.binary_erosion(ueber)
        strich = ((xx + 2 * yy) // 3) % 3 != 2
        grund &= ~ndimage.binary_dilation(linie, iterations=1)
        grund |= linie & strich
        ys, xs = np.nonzero(linie)
        if len(xs):
            # Beschriftung an einem Punkt der Linie nahe der Kartenmitte unten
            d = (xs - w * 0.45) ** 2 + (ys - h * 0.70) ** 2
            k = int(np.argmin(d))
            notizen.append(("frost", x0 + xs[k], y0 + ys[k], int(round(frost_m / 10) * 10)))

    b.raster[sl] |= grund | g.wasserlinien | g.fluesse
    _gitter(b, m)
    _einbrennen(b)
    if cfg.get("ortsnamen"):
        _oberrhein_flaechen(b, m, sl, ausser=ndimage.binary_dilation(wetterflaeche, iterations=2))
        _oberrhein(b, m, sl)

    # ---- Eigener Standort
    b.kreis(m.cx, m.cy, 6.5, ebene="frei")
    b.kreis(m.cx, m.cy, 2.2)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.linie([(m.cx + dx * 4.0, m.cy + dy * 4.0), (m.cx + dx * 8.5, m.cy + dy * 8.5)], 1.3)
    belegt.append((m.cx - 9, m.cy - 9, m.cx + 9, m.cy + 9))

    # ---- Messpunkte
    if feld:
        for (name, la, lo, art), p in zip(_stationen(m), feld[36:]):
            x, y = m.xy(la, lo)
            if not m.innen(x, y, 30):
                continue
            t = p["current"].get("temperature_2m")
            if t is None:
                continue
            if art == "gipfel":
                b.vieleck([(x, y - 5), (x + 4.8, y + 3.2), (x - 4.8, y + 3.2)], True, ebene="frei")
                b.vieleck([(x, y - 3.4), (x + 3.4, y + 2.3), (x - 3.4, y + 2.3)], True)
            else:
                b.kreis(x, y, 3.4, ebene="frei")
                b.kreis(x, y, 2.0)
            wn = b.breite(name, 9, "Regular", 0.3)
            wt = b.breite(_deg(t), 12.5, "SemiBold")
            for ox, oy in ((7, 4.5), (-wn - wt - 11, 4.5), (-(wn + wt + 4) / 2, 17), (-(wn + wt + 4) / 2, -8)):
                r = (x + ox - 2, y + oy - 11, x + ox + wn + wt + 6, y + oy + 2)
                if not _kollision(r, belegt) and m.innen(r[0], r[1], 4) and m.innen(r[2], r[3], 4):
                    b.rechteck(r, ebene="frei")
                    b.text(x + ox, y + oy, name, 9, "Regular", 0.3)
                    b.text(x + ox + wn + 4, y + oy, _deg(t), 12.5, "SemiBold")
                    belegt.append(r)
                    break

    # ---- Notizen (Nebelmeer, Nullgrad)
    for art, x, y, wert in notizen:
        if art == "nebel":
            t1, t2 = "NEBELMEER", f"OBERGRENZE {wert} M"
            w1, w2 = b.breite(t1, 10, "SemiBold", 1.6), b.breite(t2, 9, "Regular", 0.8)
            ww = max(w1, w2) + 12
            r = (x - ww / 2, y - 14, x + ww / 2, y + 14)
            if _kollision(r, belegt):
                continue
            b.rechteck(r, ebene="frei")
            b.rechteck(r, fuellen=False, breite=1, radius=2)
            b.text(x, y - 2, t1, 10, "SemiBold", 1.6, anker="ms")
            b.text(x, y + 10, t2, 9, "Regular", 0.8, anker="ms")
            belegt.append(r)
        elif art == "zelle":
            t = "GEWITTERZELLE" if wert >= 50 else "STARKER REGEN"
            wt = b.breite(t, 9, "SemiBold", 1.2)
            r = (x - wt / 2 - 4, y - 10, x + wt / 2 + 4, y + 3)
            if _kollision(r, belegt):
                continue
            b.rechteck(r, radius=1.5)
            b.text(x, y, t, 9, "SemiBold", 1.2, "papier", anker="ms")
            belegt.append(r)
        else:
            t = f"0°  {wert} M"
            wt = b.breite(t, 9, "SemiBold", 0.6)
            for ox, oy in ((6, -5), (-wt - 6, -5), (6, 13), (-wt - 6, 13), (-wt / 2, -9), (-wt / 2, 18)):
                r = (x + ox - 2, y + oy - 9, x + ox + wt + 2, y + oy + 2)
                if not _kollision(r, belegt):
                    b.rechteck(r, ebene="frei")
                    b.text(x + ox, y + oy, t, 9, "SemiBold", 0.6)
                    belegt.append(r)
                    break

    # Massstab und Sonnenstand
    km = 10
    seg = km * m.k / 2
    x, y = m.x0 + 16, m.y1 - 15
    b.rechteck((x - 6, y - 14, x + 4 * seg + 36, y + 7), ebene="frei")
    for i in range(4):
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 3.4), fuellen=(i % 2 == 0))
        b.rechteck((x + i * seg, y, x + (i + 1) * seg, y + 3.4), fuellen=False, breite=1)
    b.text(x, y - 4, "0", 9, "Regular", anker="ms")
    b.text(x + 4 * seg - 2, y - 4, f"{2 * km} KM", 9, "Regular", anker="ls")
    if rad is not None:
        zeit = datetime.fromtimestamp(rad["zeit"]).strftime("%H:%M")
        b.text_frei(m.x0 + 14, m.y0 + 18, f"RADAR RAINVIEWER {zeit}", 9, "SemiBold", 1.2, rand=2)
    az, al = sonne
    txt = f"SONNE {round(az):03d}° / {round(al)}°" if al > 0 else ("DÄMMERUNG" if al > -6 else "NACHT")
    b.text_frei(m.x1 - 14, m.y1 - 13, txt, 9, "Regular", 0.8, anker="rs", rand=2)
    b.linie([(KARTE[2] - 0.5, KOPF), (KARTE[2] - 0.5, H)], 1.4)
    return m, notizen


def page(cfg: dict, slot: int = 0):
    b = Blatt()
    now = datetime.now()
    sonne = relief.sonne(cfg["lat"], cfg["lon"])
    w = sources.weather(cfg)

    # Kopfleiste
    b.rechteck((0, 0, W, KOPF))
    b.text(14, 16.5, f"WETTER {cfg.get('place_name', '').upper()}".strip(), 9.6, "SemiBold", 1.8, "papier")
    tage_lang = ["MONTAG", "DIENSTAG", "MITTWOCH", "DONNERSTAG", "FREITAG", "SAMSTAG", "SONNTAG"]
    b.text(kopf_rechts(cfg), 16.5, f"{tage_lang[now.weekday()]}   ·   {now:%d.%m.%Y}   ·   {now:%H:%M}", 9.6, "SemiBold", 1.2, "papier", anker="rs")

    if w["error"]:
        b.text(SP0, 80, "Wetter nicht erreichbar", 18, "SemiBold")
        b.text(SP0, 100, w["error"][:44], 9, "Regular")
        return b.fertig()
    j = w["data"]
    cur, daily, hourly = j["current"], j["daily"], j["hourly"]
    times = hourly["time"]
    start = next((i for i, s in enumerate(times) if s[:13] >= now.strftime("%Y-%m-%dT%H")), 0)
    frost = (hourly.get("freezing_level_height") or [None] * (start + 1))[start]

    # ---- Karte
    m = Projektion(KARTE, cfg["lat"], cfg["lon"], RADIUS)
    f = sources.wetter_feld(_raster(cfg, m))
    karte(b, cfg, f["data"], frost, sonne)

    # ---- Jetzt
    t = cur["temperature_2m"]
    _etikett(b, SP0, 44, "Jetzt", SP1)
    b.text(SP0 - 3, 106, _deg(t), 62, "SemiBold")
    W1.symbol(b, cur["weather_code"], SP1 - 34, 78, 28, bool(cur.get("is_day", 1)))
    txt = sources.WMO.get(cur["weather_code"], "")
    tx = txt[:1].upper() + txt[1:]
    px = 16
    while b.breite(tx, px, "SemiBold") > SP1 - SP0 and px > 11:
        px -= 0.5
    b.text(SP0, 128, tx, px, "SemiBold")
    try:
        import wetterlage
        lg = wetterlage.lage_mit_gewitter(j, cfg, schweiz=_in_schweiz(cfg))
    except Exception as e:
        print("wetterlage:", e)
        lg = None
    flieger = fliegerisch(cfg)
    if lg and flieger:
        # Flugwetter als Marke oben rechts auf der Karte
        t_kat = f"{lg['kat']}   {lg['urteil'].upper()}"
        wt = b.breite(t_kat, 9, "SemiBold", 1.4)
        r = (KARTE[2] - 14 - wt - 12, KOPF + 8, KARTE[2] - 14, KOPF + 23)
        b.rechteck(r, ebene="frei")
        b.rechteck(r, radius=1.5)
        b.text(r[2] - 6, r[3] - 4.5, t_kat, 9, "SemiBold", 1.4, "papier", anker="rs")
    gef = cur.get("apparent_temperature")
    try:
        import kondensstreifen
        ks = kondensstreifen.lage(cfg, flieger)
    except Exception:
        ks = None
    # Lage und Kondensstreifen als Fliesstext: Regular 11 (scharf gerendert), höchstens zwei Zeilen.
    # Passt beides nicht, entfällt zuerst der Kondensstreifen-Satz; die Schrift wird nie kleiner.
    def umbrechen(text, n=2):
        zeilen, z = [], ""
        for wort in text.split():
            probe = (z + " " + wort).strip()
            if b.breite(probe, 11, "Regular") <= SP1 - SP0:
                z = probe
            else:
                zeilen.append(z)
                z = wort
        zeilen.append(z)
        return zeilen if len(zeilen) <= n else None

    teile = []
    if lg and lg["satz"]:
        teile.append(lg["satz"] if flieger else _kmh(lg["satz"]))
    if ks and ks["art"]:
        teile.append(ks["satz"] if flieger else _kmh(ks["satz"]))
    zeilen = None
    while teile and zeilen is None:
        zeilen = umbrechen(". ".join(teile))
        if zeilen is None and len(teile) > 1:
            teile.pop()
        elif zeilen is None:
            zeilen = umbrechen(teile[0], 99)[:2]
            zeilen[-1] = zeilen[-1].rstrip(".,") + " …"
    if not zeilen:
        zeilen = [f"Heute {_deg(daily['temperature_2m_min'][0])} bis {_deg(daily['temperature_2m_max'][0])}"
                  + (f"   ·   gefühlt {_deg(gef)}" if gef is not None else "")]
    for i, z in enumerate(zeilen):
        b.text(SP0, 143 + i * 12, z, 11, "Regular")

    # ---- 24 Stunden
    gx0, gx1, gy0, gy1 = SP0, SP1, 163, 236
    _etikett(b, gx0, gy0 + 6, "24 Stunden", gx1)
    temps = hourly["temperature_2m"][start:start + 25]
    pops = hourly["precipitation_probability"][start:start + 25]
    if temps:
        lo, hi = min(temps), max(temps)
        span = max(hi - lo, 3)
        step = (gx1 - gx0) / (len(temps) - 1)
        top, bot = gy0 + 24, gy1 - 27

        def yv(v):
            return bot - (v - lo) / span * (bot - top)
        for i, p in enumerate(pops):
            if p and p >= 10:
                hh = p / 100 * 14
                x = gx0 + i * step
                b.rechteck((x - 1.8, gy1 - 13 - hh, x + 1.8, gy1 - 13), fuellen=p >= 50, breite=1)
        for i in range(0, len(temps), 6):
            x = gx0 + i * step
            hh = int(times[start + i][11:13])
            b.text(x, gy1, "JETZT" if i == 0 else f"{hh:02d}", 9, "Regular", 0.3, anker="ls" if i == 0 else "ms")
            for yy in range(int(top - 2), int(gy1 - 12), 3):
                b.kreis(x, yy, 0.45)
        xs = np.linspace(0, len(temps) - 1, 120)
        ys = np.interp(xs, range(len(temps)), temps)
        b.linie([(gx0 + x * step, yv(v)) for x, v in zip(xs, ys)], 1.8)
        i_max, i_min = int(np.argmax(temps)), int(np.argmin(temps))
        for i, lab, oben in ((i_max, _deg(hi), True), (i_min, _deg(lo), False)):
            x, y = gx0 + i * step, yv(temps[i])
            b.kreis(x, y, 3.4, ebene="frei")
            b.kreis(x, y, 2.3)
            b.text_frei(min(max(x, gx0 + 12), gx1 - 12), y - 6 if oben else y + 14, lab, 10, "SemiBold", anker="ms", rand=1.2)

    # ---- Flugwetter: drei Zeilen zu zwei Feldern
    c0, c1 = SP0, MITTE + 6

    def feld(x, y, label, wert, zusatz=""):
        _etikett(b, x, y, label)
        px = 18
        while b.breite(wert, px, "SemiBold") > 124 and px > 11:
            px -= 0.5
        b.text(x, y + 21, wert, px, "SemiBold")
        if zusatz:
            b.text(x, y + 34, zusatz, 9.2, "Regular", 0.2)
    y = 262
    b.linie([(SP0, y - 13), (SP1, y - 13)], 1)
    wind, richt, boe = cur["wind_speed_10m"], cur["wind_direction_10m"], cur.get("wind_gusts_10m")
    if flieger:
        feld(c0, y, "Wind", f"{round(richt):03d}° {round(wind / 1.852)} kt", f"Böen {round(boe / 1.852)} kt" if boe else "")
    elif wind < 2:
        feld(c0, y, "Wind", "windstill", f"Böen {round(boe)} km/h" if boe and boe >= 10 else "")
    else:
        feld(c0, y, "Wind", f"{RICHTUNG[round(richt / 45) % 8]} {round(wind)} km/h", f"Böen {round(boe)} km/h" if boe else "")
    sicht = cur.get("visibility")
    piste_txt = ""
    if flieger:
        try:
            import wetterlage
            ps = wetterlage.pisten(cfg)
        except Exception:
            ps = []
        if ps and all(n is None for _, n, _ in ps):
            piste_txt = "Pisten: Wind schwach"
        elif ps:
            piste_txt = "Piste " + " · ".join(f"{k} {n}" if n else f"{k} frei" for k, n, _ in ps)
    feld(c1, y, "Sicht", (f"{sicht / 1000:.0f} km" if sicht >= 10000 else f"{sicht / 1000:.1f} km" if sicht >= 1000 else f"{sicht:.0f} m") if sicht is not None else "–",
         "im Nebel" if sicht is not None and sicht < 1000 else piste_txt)
    y += 48
    tp = cur.get("dew_point_2m")
    if tp is not None:
        spread = t - tp
        basis_ft = max(0, spread) * 400
        if flieger:
            feld(c0, y, "Wolkenbasis", "am Boden" if basis_ft < 200 else f"{round(basis_ft / 100) * 100:,} ft".replace(",", "'"),
                 f"Spread {spread:.0f}°, Taupunkt {_deg(tp)}")
        else:
            basis_m = basis_ft * 0.3048
            feld(c0, y, "Wolkenbasis", "am Boden" if basis_m < 60 else f"{round(basis_m / 50) * 50:,} m".replace(",", "'"),
                 f"über Grund, Taupunkt {_deg(tp)}")
    wolken = cur.get("cloud_cover")
    okta = None if wolken is None else round(wolken / 12.5)
    bez = {0: "SKC", 1: "FEW", 2: "FEW", 3: "SCT", 4: "SCT", 5: "BKN", 6: "BKN", 7: "BKN", 8: "OVC"}.get(okta, "")
    if flieger:
        feld(c1, y, "Bewölkung", f"{okta}/8 {bez}" if okta is not None else "–", f"{wolken:.0f} % bedeckt" if wolken is not None else "")
    else:
        wort = ("–" if okta is None else "wolkenlos" if okta == 0 else "leicht" if okta <= 2 else
                "teils bewölkt" if okta <= 4 else "stark bewölkt" if okta <= 7 else "bedeckt")
        feld(c1, y, "Bewölkung", wort, f"{wolken:.0f} % des Himmels" if wolken is not None else "")
    y += 48
    if flieger:
        feld(c0, y, "QNH", f"{cur['pressure_msl']:.0f} hPa", f"{cur['pressure_msl'] * 0.02953:.2f} inHg")
    else:
        feld(c0, y, "Luftdruck", f"{cur['pressure_msl']:.0f} hPa", "auf Meereshöhe")
    if frost is not None:
        feld(c1, y, "Nullgradgrenze", f"{round(frost / 10) * 10:,} m".replace(",", "'"),
             f"FL{round(frost * 3.281 / 100):03d}" if flieger else "über Meer")

    # ---- Drei Tage
    y = 418
    b.linie([(SP0, y - 12), (SP1, y - 12)], 1)
    bw = (SP1 - SP0) / 3
    for i in range(1, 4):
        x = SP0 + (i - 1) * bw
        dt = datetime.strptime(daily["time"][i], "%Y-%m-%d")
        b.text(x, y, TAGE[dt.weekday()], 8.6, "SemiBold", 1.4)
        W1.symbol(b, daily["weather_code"][i], x + 13, y + 19, 10, True)
        b.text(x + 30, y + 19, _deg(daily["temperature_2m_max"][i]), 14, "SemiBold")
        b.text(x + 30, y + 31, _deg(daily["temperature_2m_min"][i]), 9.2, "Regular", 0.2)
        if i < 3:
            b.linie([(x + bw - 6, y - 8), (x + bw - 6, y + 32)], 1)

    # ---- Fuss
    b.linie([(SP0, 455), (SP1, 455)], 1)
    sr, ss = daily["sunrise"][0][-5:], daily["sunset"][0][-5:]
    b.text(SP0, 471, f"SONNE {sr} BIS {ss}", 8.6, "Regular", 0.9)
    b.text(SP1, 471, "OPEN-METEO", 8.6, "SemiBold", 0.9, anker="rs")

    img = b.fertig()
    if sonne[1] < -6:
        box = (KARTE[0], KARTE[1], KARTE[2] - 1, KARTE[3])
        img.paste(ImageOps.invert(img.crop(box).convert("L")).convert("1"), box[:2])
    return img
