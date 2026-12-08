"""Tagesblatt: Datum und Feiertage, Himmel (Mond, Sonne, Sternschnuppen, ISS), Bilanz der Luftwaffe
von heute aus den eigenen Beobachtungen, die letzten Ereignisse und ein Fliegerspruch."""
from __future__ import annotations

import math
import time
from datetime import date, datetime

import aviation as av
import ereignisse
import himmel
import sources
from kunst import Blatt, W, H
from tracker import kopf_rechts, titel

KOPF = 24
L0, L1 = 16, 384
R0, R1 = 416, W - 16
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
TAGE_K = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]


def _etikett(b, x, y, text, bis):
    w = b.text(x, y, text.upper(), 8.6, "SemiBold", 1.4)
    b.linie([(x + w + 6, y - 3), (bis, y - 3)], 1)


def _zeile(b, x, y, label, wert, zusatz="", bis=L1):
    b.text(x, y, label.upper(), 8, "SemiBold", 1.2)
    px = 15
    while b.breite(wert, px, "SemiBold") > bis - x and px > 10:
        px -= 0.5
    b.text(x, y + 17, wert, px, "SemiBold")
    if zusatz:
        b.text(x, y + 30, zusatz, 9.2, "Regular", 0.2)


def _mond(b, cx, cy, r, phase):
    """Mond als Scheibe: beleuchteter Teil weiss mit Kontur, dunkler Teil schwarz."""
    b.kreis(cx, cy, r)                                  # dunkle Scheibe
    k = math.cos(2 * math.pi * phase)                   # 1 Neumond, -1 Vollmond
    rechts = phase < 0.5                                # zunehmend: rechts hell (Nordhalbkugel)
    pts = []
    for i in range(41):
        t = -math.pi / 2 + math.pi * i / 40
        pts.append((cx + (r if rechts else -r) * math.cos(t), cy + r * math.sin(t)))
    for i in range(41):
        t = math.pi / 2 - math.pi * i / 40
        pts.append((cx + (r * k if rechts else -r * k) * math.cos(t), cy + r * math.sin(t)))
    b.vieleck(pts, True, ebene="papier")
    b.kreis(cx, cy, r, fuellen=False, breite=1.2)


def _umbruch(b, text, px, breite, schnitt="Regular"):
    zeilen, z = [], ""
    for wort in text.split():
        t = (z + " " + wort).strip()
        if b.breite(t, px, schnitt) > breite and z:
            zeilen.append(z)
            z = wort
        else:
            z = t
    if z:
        zeilen.append(z)
    return zeilen


def _zeitleiste(b, x0, x1, y, bloecke, heute, jetzt):
    """06 bis 23 Uhr: Jetblöcke schwarz, Nachtflug schraffiert, Propeller und Helis als Linie, darunter die
    erfassten Militärkontakte je Stunde (heute) und gepunktet das gelernte Mittel der letzten Wochen."""
    h0, h1 = 6, 23
    sx = (x1 - x0) / ((h1 - h0) * 60)

    def X(m):
        return x0 + (min(max(m, h0 * 60), h1 * 60) - h0 * 60) * sx
    b.text(x0, y + 8.5, "JETS", 8, "SemiBold", 1.2)
    lx = x0 + 34
    sx = (x1 - lx) / ((h1 - h0) * 60)

    def X(m):  # noqa: F811
        return lx + (min(max(m, h0 * 60), h1 * 60) - h0 * 60) * sx
    for a, e, art in bloecke:
        if art == "jet":
            b.rechteck((X(a), y, X(e), y + 10))
        elif art == "nacht":
            b.rechteck((X(a), y, X(e), y + 10), fuellen=False, breite=1)
            xx = X(a) + 2
            while xx < X(e) - 1:
                b.linie([(xx, y + 9), (min(xx + 8, X(e) - 1), y + 1)], 1)
                xx += 4
    b.text(x0, y + 22.5, "PROP", 8, "SemiBold", 1.2)
    for a, e, art in bloecke:
        if art == "prop":
            b.linie([(X(a), y + 19), (X(e), y + 19)], 2.2)
    # Erfasste Kontakte je Stunde
    basis = y + 50
    b.text(x0, basis - 2, "MIL", 8, "SemiBold", 1.2)
    heute_h = ereignisse.stunden(heute)
    profil = ereignisse.profil(heute.weekday() < 5)
    top = max([1] + heute_h[h0:h1] + ([math.ceil(v) for v in profil[h0:h1]] if profil else []))
    hoch = 20
    bw = 60 * sx
    for h in range(h0, h1):
        xa = X(h * 60) + 1.5
        if heute_h[h]:
            b.rechteck((xa, basis - max(2, hoch * heute_h[h] / top), xa + bw - 3, basis))
        if profil and profil[h] > 0.05:
            yy = basis - hoch * profil[h] / top
            for k in range(int((bw - 3) / 3) + 1):
                b.kreis(xa + k * 3, yy, 0.7)
    b.linie([(lx, basis + 0.5), (x1, basis + 0.5)], 1)
    for h in range(h0, h1 + 1):
        xx = X(h * 60)
        b.linie([(xx, basis), (xx, basis + (4 if h % 3 == 0 else 2))], 1)
        if h % 3 == 0:
            b.text(xx, basis + 13, f"{h:02d}", 9, "SemiBold", 0.4, anker="ms")
    m = jetzt.hour * 60 + jetzt.minute
    if h0 * 60 <= m <= h1 * 60:
        xx = X(m)
        b.vieleck([(xx - 3.5, y - 6), (xx + 3.5, y - 6), (xx, y - 1)], True)
        for k in range(int((basis - y) / 4)):
            b.linie([(xx, y + k * 4), (xx, y + k * 4 + 2)], 1.2, "frei")
            b.linie([(xx, y + k * 4), (xx, y + k * 4 + 2)], 1)


def _uhr(ts) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


_montag = {"n": 0}


def page(cfg: dict, slot: int = 0):
    jetzt = datetime.now()
    heute = jetzt.date()
    if heute.weekday() == 0 and not cfg.get("_nur_tagesblatt"):
        _montag["n"] += 1                       # Montag: abwechselnd Tagesblatt und Wochenbilanz der Vorwoche
        if _montag["n"] % 2 == 0:
            import woche
            return woche.page(cfg, slot)
    b = Blatt()

    b.rechteck((0, 0, W, KOPF))
    b.text(14, 16.5, titel(cfg), 9.6, "SemiBold", 1.8, "papier")
    b.text(kopf_rechts(cfg), 16.5, f"TAGESBLATT   ·   {jetzt:%H:%M}", 9.6, "SemiBold", 1.2, "papier", anker="rs")

    # ---------------------------------------------------------- links: Tag und Himmel
    _etikett(b, L0, 44, "Heute", L1)
    b.text(L0 - 2, 86, TAGE[heute.weekday()], 38, "SemiBold")
    b.text(L0, 108, f"{heute.day}. {MONATE[heute.month - 1]} {heute.year}", 15, "Regular", 0.2)
    try:
        fd, fname, frei, n = himmel.naechster_feiertag(heute, cfg.get("feiertage", "LU"))
        if n == 0:
            ft = f"Heute: {fname}" + (", frei" if frei else "")
        elif n == 1:
            ft = f"Morgen: {fname}" + (", frei" if frei else "")
        else:
            ft = f"{fname} in {n} Tagen, {TAGE_K[fd.weekday()]} {fd.day}.{fd.month}."
        b.rechteck((L0, 118, L0 + b.breite(ft.upper(), 8.6, "SemiBold", 1.2) + 10, 132), radius=1.5,
                   fuellen=n <= 1, breite=1)
        b.text(L0 + 5, 128.5, ft.upper(), 8.6, "SemiBold", 1.2, "papier" if n <= 1 else "tinte")
    except Exception:
        pass

    # ---------------------------------------------------------- Flugdienst heute: Zeitleiste und Lärm
    _etikett(b, L0, 158, "Flugdienst heute", L1)
    try:
        import flugdienst
        lm = flugdienst.laerm(cfg, jetzt)
    except Exception:
        lm = None
    _zeitleiste(b, L0, L1, 168, lm["lage"]["bloecke"] if lm else [], heute, jetzt)
    if lm:
        px = 13
        while b.breite(lm["titel"], px, "SemiBold") > L1 - L0 and px > 10:
            px -= 0.5
        b.text(L0, 249, lm["titel"], px, "SemiBold")
    try:
        import dabs
        dl = dabs.lage()
    except Exception:
        dl = None
    zus = (lm or {}).get("zusatz", "")
    if dl and not dl["fehler"] and dl["text"]:
        zus = (zus + "  ·  " if zus else "") + "DABS: " + dl["text"]
    if zus:
        px = 9.2
        while b.breite(zus, px, "Regular") > L1 - L0 and px > 7.8:
            px -= 0.2
        b.text(L0, 263, zus, px, "Regular", 0.1)

    # ---------------------------------------------------------- Himmel: vier Felder
    _etikett(b, L0, 288, "Himmel", L1)
    hx = L0 + (L1 - L0) // 2 + 6
    mo = himmel.mond()
    _mond(b, L0 + 12, 310, 11, mo["phase"])
    vm = round(mo["bis_vollmond"])
    b.text(L0 + 30, 314, f"Mond {mo['licht'] * 100:.0f} %", 14, "SemiBold")
    b.text(L0 + 30, 328, "Vollmond heute Nacht" if vm == 0 else f"{mo['name'].capitalize()}, Vollmond in {vm} Tagen", 9.2, "Regular", 0.1)
    w = sources.weather(cfg)
    if not w["error"]:
        d = w["data"]["daily"]
        auf, unter = d["sunrise"][0][11:16], d["sunset"][0][11:16]
        a0 = datetime.strptime(d["sunrise"][0], "%Y-%m-%dT%H:%M")
        u0 = datetime.strptime(d["sunset"][0], "%Y-%m-%dT%H:%M")
        dauer = (u0 - a0).seconds // 60
        _zeile(b, hx, 300, "Sonne", f"{auf} bis {unter}", f"{dauer // 60} h {dauer % 60:02d} min Tageslicht")
    try:
        ue = himmel.ueberfluege(cfg["lat"], cfg["lon"], 120)
    except Exception:
        ue = []
    if ue:
        p = ue[0]
        tag = datetime.fromtimestamp(p["start"]).date()
        wann = "heute" if tag == heute else "morgen" if (tag - heute).days == 1 else TAGE_K[tag.weekday()]
        _zeile(b, L0, 348, "ISS sichtbar", f"{wann} {_uhr(p['start'])}, {p['max_hoehe']:.0f}° hoch",
               f"von {av.compass(p['von'])} nach {av.compass(p['nach'])}, {max(1, round(p['dauer_min']))} min", hx - 10)
    else:
        _zeile(b, L0, 348, "ISS sichtbar", "nicht in den nächsten Tagen", "zu tief oder im Erdschatten", hx - 10)
    st = himmel.sternschnuppen(heute)
    try:
        import kondensstreifen
        ks = kondensstreifen.lage(cfg, cfg.get("einheiten") == "luftfahrt")
    except Exception:
        ks = None
    if ks and not (st and st["aktiv"]):
        # Kondensstreifen gehören zum Himmel des Tages; ein aktiver Sternschnuppenstrom hat Vorrang
        _zeile(b, hx, 348, "Kondensstreifen", ks["wert"], ks["zusatz"])
    elif st:
        hp = st["hoehepunkt"]
        if st["aktiv"]:
            wann = "heute Nacht" if st["in_tagen"] == 0 else f"{TAGE_K[hp.weekday()]} {hp.day}.{hp.month}." if st["in_tagen"] > 0 else "vorbei"
            _zeile(b, hx, 348, "Sternschnuppen", f"{st['name']} aktiv", f"Höhepunkt {wann}, {st['rate']}/h")
        else:
            _zeile(b, hx, 348, "Sternschnuppen", f"{st['name']} in {st['in_tagen']} T.", f"Höhepunkt {hp.day}.{hp.month}., {st['rate']}/h")
    b.linie([(400, KOPF + 12), (400, 392)], 1)

    # ---------------------------------------------------------- rechts: Luftwaffe heute
    _etikett(b, R0, 44, "Luftwaffe heute", R1)
    bi = ereignisse.bilanz(heute)
    felder = [(bi["mil"], "Jets"), (bi["heli"], "Helis"), (bi["starts"], "Starts"), (bi["landungen"], "Landungen")]
    bw = (R1 - R0) / 4
    for i, (zahl, lab) in enumerate(felder):
        x = R0 + i * bw
        b.text(x - 1, 94, str(zahl), 40, "SemiBold")
        b.text(x, 110, lab.upper(), 8.6, "SemiBold", 1.2)
    if bi["erster"]:
        txt = f"Erster Kontakt {_uhr(bi['erster'])}, letzter {_uhr(bi['letzter'])}"
    else:
        txt = "Noch ruhig heute"
    b.text(R0, 134, txt, 11, "SemiBold")
    ab = ereignisse.flugbetrieb_ab()
    try:
        import flugdienst
        fd = flugdienst.lage()
        zeile = fd["status"]
        if fd["hinweise"]:
            zeile += ". " + fd["hinweise"][0]
        elif ab:
            zeile += f". Erfahrungsgemäss ab {ab}"
    except Exception:
        zeile = f"Flugbetrieb erfahrungsgemäss ab {ab}" if ab else "Lernt die Gewohnheiten noch"
    px = 9.4
    while b.breite(zeile, px, "Regular") > R1 - R0 and px > 7.8:
        px -= 0.2
    b.text(R0, 149, zeile, px, "Regular", 0.1)

    _etikett(b, R0, 176, "Zuletzt", R1)
    liste = [e for e in ereignisse.letzte(12) if e.get("mil") or e.get("heli")][:4]
    if not liste:
        b.text(R0, 198, "Noch keine Bewegung der Luftwaffe erfasst", 10, "Regular", 0.2)
    y = 198
    for e in liste:
        tag = datetime.fromtimestamp(e["t"]).date()
        zeit = _uhr(e["t"]) if tag == heute else f"{TAGE_K[tag.weekday()]} {_uhr(e['t'])}"
        b.text(R0, y, zeit, 10, "SemiBold")
        art = {"landung": "GELANDET", "alarmstart": "ALARMSTART"}.get(e["art"], "GESTARTET")
        name = (e.get("name") or "")[:10]
        platz = R1 - b.breite(name, 10, "Regular", 0.2) - 10 - (R0 + 58)
        t, sp = f"{art} {e['ort'].upper()}", 1.0
        while b.breite(t, 9, "SemiBold", sp) > platz and sp > 0.3:
            sp -= 0.1                      # erst enger setzen, dann kürzen
        while b.breite(t, 9, "SemiBold", sp) > platz and len(t) > 12:
            t = t[:-2].rstrip() + "…"
        b.text(R0 + 58, y, t, 9, "SemiBold", sp)
        b.text(R1, y, name, 10, "Regular", 0.2, anker="rs")
        y += 21

    # ---------------------------------------------------------- rechts unten: Luftraum jetzt
    _etikett(b, R0, 282, "Jetzt im Luftraum", R1)
    try:
        ac = sources.adsb(cfg)["aircraft"]
    except Exception:
        ac = []
    luft = [a for a in ac if not a["ground"] and a["alt_ft"]]
    mil = [a for a in ac if a["military"]]
    hoch = max(luft, key=lambda a: a["alt_ft"], default=None)
    schnell = max((a for a in luft if a.get("gs")), key=lambda a: a["gs"], default=None)
    bw2 = (R1 - R0) / 2
    _zeile(b, R0, 300, "Kontakte", f"{len(ac)} Tracks", f"davon {len(mil)} Militär" if mil else "kein Militär in der Luft", R0 + bw2 - 8)
    if hoch:
        _zeile(b, R0 + bw2, 300, "Am höchsten", f"{av.thousands(hoch['alt_ft'])} ft",
               hoch["flight"] or hoch["reg"] or hoch["hex"].upper(), R1)
    if schnell:
        _zeile(b, R0, 348, "Am schnellsten", f"{round(schnell['gs'])} kt",
               (schnell["flight"] or schnell["reg"] or schnell["hex"].upper()) + f", {round(schnell['gs'] * 1.852)} km/h", R0 + bw2 - 8)
    tief = min((a for a in luft if a["alt_ft"] > 0), key=lambda a: a["alt_ft"], default=None)
    if tief:
        _zeile(b, R0 + bw2, 348, "Am tiefsten", f"{av.thousands(tief['alt_ft'])} ft",
               tief["flight"] or tief["reg"] or tief["hex"].upper(), R1)

    # ---------------------------------------------------------- unten: Spruch
    y0 = 412
    b.linie([(L0, y0), (R1, y0)], 1.4)
    art = cfg.get("sprueche", "flieger")
    text = himmel.spruch(heute, art)
    b.text(L0, y0 + 18, himmel.TITEL_SPRUCH.get(art, "FLIEGERWEISHEIT"), 8.6, "SemiBold", 1.4)
    zeilen = _umbruch(b, text, 15, R1 - L0 - 150, "Regular")
    px = 15 if len(zeilen) <= 3 else 12
    zeilen = _umbruch(b, text, px, R1 - L0 - 150, "Regular")
    for i, z in enumerate(zeilen[:3]):
        b.text(L0 + 150, y0 + 18 + i * (px + 4), z, px, "Regular", 0.1)
    return b.fertig()
