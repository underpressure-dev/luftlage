"""Himmel und Kalender für das Tagesblatt: ISS-Überflüge, Mondphase, Sternschnuppen, Feiertage.

ISS: Bahnelemente (TLE) von CelesTrak, eigene Bahnrechnung: Kepler-Bahn mit den säkularen Störungen
durch die Erdabplattung (J2) und dem Bahnzerfall aus der TLE (n-Punkt). Für die nächsten zwei Tage
genau auf etwa eine Minute, für «ISS heute 17:42» reicht das. Sichtbar ist ein Überflug, wenn die ISS
von der Sonne beschienen wird, der Beobachter aber schon im Dunkeln steht (Sonne unter -6°).
"""
from __future__ import annotations

import calendar
import math
import os
import time
import urllib.request
from datetime import date, datetime, timedelta

import numpy as np

import sources

TLE_DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iss_tle.txt")
TLE_URL = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"
MU = 398600.4418
RE = 6378.137
J2 = 1.08262668e-3
_tle = {"t": 0, "z": None}


# ---------------------------------------------------------------- ISS

def _tle_holen():
    """TLE der ISS, auf Platte zwischengespeichert (CelesTrak sperrt häufige Abrufe). Bei Fehler die alte Datei."""
    if _tle["z"] and time.time() - _tle["t"] < 12 * 3600:
        return _tle["z"]
    alt = None
    if os.path.exists(TLE_DATEI):
        with open(TLE_DATEI, encoding="ascii") as f:
            z = f.read().splitlines()
        alt = (z[0].strip(), z[1].strip())
        if time.time() - os.path.getmtime(TLE_DATEI) < 12 * 3600:
            _tle.update(t=os.path.getmtime(TLE_DATEI), z=alt)
            return alt
    try:
        req = urllib.request.Request(TLE_URL, headers={"User-Agent": sources._UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            zeilen = [z.strip() for z in r.read().decode().splitlines() if z.strip()]
        neu = (zeilen[-2], zeilen[-1])
        if not (neu[0].startswith("1 25544") and neu[1].startswith("2 25544")):
            raise ValueError("keine ISS-Bahnelemente")
        with open(TLE_DATEI, "w", encoding="ascii") as f:
            f.write(f"{neu[0]}\n{neu[1]}\n")
    except Exception:
        if not alt:
            raise
        neu = alt
    _tle.update(t=time.time(), z=neu)
    return neu


def _elemente(l1, l2):
    jahr = int(l1[18:20])
    jahr += 2000 if jahr < 57 else 1900
    tag = float(l1[20:32])
    epoche = calendar.timegm((jahr, 1, 1, 0, 0, 0)) + (tag - 1) * 86400
    ndot2 = float(l1[33:43])                  # halbe erste Ableitung, Umläufe/Tag²
    i = math.radians(float(l2[8:16]))
    raan = math.radians(float(l2[17:25]))
    e = float("0." + l2[26:33])
    w = math.radians(float(l2[34:42]))
    m0 = math.radians(float(l2[43:51]))
    n = float(l2[52:63])                      # Umläufe/Tag
    return epoche, ndot2, i, raan, e, w, m0, n


def _bahn(el, t: np.ndarray):
    """ECI-Positionen (km) zu Unix-Zeiten t."""
    epoche, ndot2, i, raan0, e, w0, m0, n = el
    dt_tag = (t - epoche) / 86400
    n_rad = n * 2 * math.pi / 86400
    a = (MU / n_rad ** 2) ** (1 / 3)
    p = a * (1 - e * e)
    fak = 1.5 * J2 * (RE / p) ** 2 * n_rad
    raan = raan0 - fak * math.cos(i) * dt_tag * 86400
    w = w0 + fak * (2 - 2.5 * math.sin(i) ** 2) * dt_tag * 86400
    m = m0 + n_rad * dt_tag * 86400 + 2 * math.pi * ndot2 * dt_tag ** 2
    E = m.copy()
    for _ in range(6):
        E = E - (E - e * np.sin(E) - m) / (1 - e * np.cos(E))
    nu = 2 * np.arctan2(np.sqrt(1 + e) * np.sin(E / 2), np.sqrt(1 - e) * np.cos(E / 2))
    r = a * (1 - e * np.cos(E))
    u = w + nu
    x = r * (np.cos(raan) * np.cos(u) - np.sin(raan) * np.sin(u) * math.cos(i))
    y = r * (np.sin(raan) * np.cos(u) + np.cos(raan) * np.sin(u) * math.cos(i))
    z = r * np.sin(u) * math.sin(i)
    return np.stack([x, y, z], -1)


def _gmst(t):
    jd = t / 86400 + 2440587.5
    d = jd - 2451545.0
    return np.radians((280.46061837 + 360.98564736629 * d) % 360)


def _sonne_eci(t):
    jd = t / 86400 + 2440587.5
    n = jd - 2451545.0
    L = np.radians((280.460 + 0.9856474 * n) % 360)
    g = np.radians((357.528 + 0.9856003 * n) % 360)
    lam = L + np.radians(1.915) * np.sin(g) + np.radians(0.020) * np.sin(2 * g)
    eps = np.radians(23.439 - 0.0000004 * n)
    return np.stack([np.cos(lam), np.cos(eps) * np.sin(lam), np.sin(eps) * np.sin(lam)], -1)


def ueberfluege(lat, lon, stunden=48, nur_sichtbar=True) -> list:
    el = _elemente(*_tle_holen())
    t = time.time() + np.arange(0, stunden * 3600, 20.0)
    r = _bahn(el, t)
    th = _gmst(t) + math.radians(lon)
    la = math.radians(lat)
    # Beobachter in ECI
    o = np.stack([RE * math.cos(la) * np.cos(th), RE * math.cos(la) * np.sin(th), np.full_like(th, RE * math.sin(la))], -1)
    d = r - o
    up = o / RE
    ost = np.stack([-np.sin(th), np.cos(th), np.zeros_like(th)], -1)
    nord = np.cross(up, ost)
    dn = np.linalg.norm(d, axis=1)
    hoehe = np.degrees(np.arcsin((d * up).sum(1) / dn))
    az = np.degrees(np.arctan2((d * ost).sum(1), (d * nord).sum(1))) % 360
    s = _sonne_eci(t)
    sonne_hoch = np.degrees(np.arcsin((s * up).sum(1)))
    # ISS im Erdschatten? (Zylindermodell)
    proj = (r * s).sum(1)
    abst = np.linalg.norm(r - proj[:, None] * s, axis=1)
    beschienen = (proj > 0) | (abst > RE)
    ueber = hoehe > 10
    out = []
    i = 0
    while i < len(t):
        if not ueber[i]:
            i += 1
            continue
        j = i
        while j < len(t) and ueber[j]:
            j += 1
        k = i + int(np.argmax(hoehe[i:j]))
        sicht = beschienen[i:j] & (sonne_hoch[i:j] < -6)
        if sicht.any() or not nur_sichtbar:
            vs = np.nonzero(sicht)[0] if sicht.any() else np.arange(j - i)
            a0, a1 = i + vs[0], i + vs[-1]
            out.append({"start": float(t[a0]), "ende": float(t[a1]), "max_hoehe": float(hoehe[k]), "max_um": float(t[k]),
                        "von": float(az[a0]), "nach": float(az[a1]), "sichtbar": bool(sicht.any()),
                        "dauer_min": (t[a1] - t[a0]) / 60})
        i = j
    return out


# ---------------------------------------------------------------- Mond

def mond(t: datetime | None = None) -> dict:
    """Mondphase aus dem mittleren synodischen Monat, Bezug Neumond 6.1.2000 18:14 UTC."""
    t = t or datetime.now()
    tage = (t.timestamp() - 947182440) / 86400
    phase = (tage % 29.530588853) / 29.530588853           # 0 Neumond, 0.5 Vollmond
    licht = (1 - math.cos(2 * math.pi * phase)) / 2
    if phase < 0.03 or phase > 0.97:
        name = "Neumond"
    elif abs(phase - 0.5) < 0.03:
        name = "Vollmond"
    elif abs(phase - 0.25) < 0.03:
        name = "erstes Viertel"
    elif abs(phase - 0.75) < 0.03:
        name = "letztes Viertel"
    else:
        name = "zunehmend" if phase < 0.5 else "abnehmend"
    bis_voll = ((0.5 - phase) % 1) * 29.530588853
    return {"phase": phase, "licht": licht, "name": name, "bis_vollmond": bis_voll}


# ---------------------------------------------------------------- Sternschnuppen (Ströme nach IMO-Kalender)

STROEME = [  # Name, Beginn (M, T), Ende (M, T), Höhepunkt (M, T), Fallrate je Stunde im Maximum
    ("Quadrantiden", (12, 28), (1, 12), (1, 3), 110),
    ("Lyriden", (4, 14), (4, 30), (4, 22), 18),
    ("Eta-Aquariiden", (4, 19), (5, 28), (5, 6), 50),
    ("Perseiden", (7, 17), (8, 24), (8, 12), 100),
    ("Orioniden", (10, 2), (11, 7), (10, 21), 20),
    ("Leoniden", (11, 6), (11, 30), (11, 17), 15),
    ("Geminiden", (12, 4), (12, 20), (12, 14), 150),
    ("Ursiden", (12, 17), (12, 26), (12, 22), 10),
]


def _im_bereich(d: date, a, b):
    x = (d.month, d.day)
    return a <= x <= b if a <= b else (x >= a or x <= b)


def sternschnuppen(d: date | None = None) -> dict | None:
    """Aktiver Strom mit dem grössten Maximum, sonst der nächste."""
    d = d or date.today()
    aktiv = [s for s in STROEME if _im_bereich(d, s[1], s[2])]
    if aktiv:
        s = max(aktiv, key=lambda s: s[4])
        hp = date(d.year + (1 if s[3][0] < d.month - 6 else 0), *s[3])
        return {"name": s[0], "aktiv": True, "hoehepunkt": hp, "rate": s[4], "in_tagen": (hp - d).days}
    kommend = []
    for s in STROEME:
        hp = date(d.year, *s[3])
        if hp < d:
            hp = date(d.year + 1, *s[3])
        kommend.append((hp, s))
    hp, s = min(kommend)
    return {"name": s[0], "aktiv": False, "hoehepunkt": hp, "rate": s[4], "in_tagen": (hp - d).days}


# ---------------------------------------------------------------- Feiertage Kanton Luzern

def ostern(j: int) -> date:
    a, b, c = j % 19, j // 100, j % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31
    ta = (h + l - 7 * m + 114) % 31 + 1
    return date(j, mo, ta)


def feiertage(j: int, region: str = "LU") -> list:
    o = ostern(j)
    if region == "BW":   # Baden-Württemberg
        return sorted([
            (date(j, 1, 1), "Neujahr", True), (date(j, 1, 6), "Heilige Drei Könige", True),
            (o - timedelta(days=52), "Schmutziger Donnerstag, Fasnet", False),
            (o - timedelta(days=2), "Karfreitag", True), (o, "Ostersonntag", True), (o + timedelta(days=1), "Ostermontag", True),
            (date(j, 5, 1), "Tag der Arbeit", True), (o + timedelta(days=39), "Christi Himmelfahrt", True),
            (o + timedelta(days=50), "Pfingstmontag", True), (o + timedelta(days=60), "Fronleichnam", True),
            (date(j, 10, 3), "Tag der Deutschen Einheit", True), (date(j, 11, 1), "Allerheiligen", True),
            (date(j, 12, 24), "Heiligabend", False), (date(j, 12, 25), "Weihnachten", True),
            (date(j, 12, 26), "Zweiter Weihnachtstag", True), (date(j, 12, 31), "Silvester", False),
        ])
    liste = [
        (date(j, 1, 1), "Neujahr", True), (date(j, 1, 2), "Berchtoldstag", True),
        (o - timedelta(days=52), "Schmutziger Donnerstag, Fasnacht", False),
        (o - timedelta(days=2), "Karfreitag", True), (o, "Ostersonntag", True), (o + timedelta(days=1), "Ostermontag", True),
        (o + timedelta(days=39), "Auffahrt", True), (o + timedelta(days=50), "Pfingstmontag", True),
        (o + timedelta(days=60), "Fronleichnam", True), (date(j, 8, 1), "Bundesfeier", True),
        (date(j, 8, 15), "Mariä Himmelfahrt", True), (date(j, 11, 1), "Allerheiligen", True),
        (date(j, 12, 8), "Mariä Empfängnis", True), (date(j, 12, 24), "Heiligabend", False),
        (date(j, 12, 25), "Weihnachten", True), (date(j, 12, 26), "Stephanstag", True),
        (date(j, 12, 31), "Silvester", False),
    ]
    return sorted(liste)


def naechster_feiertag(d: date | None = None, region: str = "LU") -> tuple[date, str, bool, int]:
    d = d or date.today()
    for x, name, frei in feiertage(d.year, region) + feiertage(d.year + 1, region):
        if x >= d:
            return x, name, frei, (x - d).days
    raise RuntimeError


# ---------------------------------------------------------------- Fliegerweisheit des Tages

SPRUECHE = [
    "Plane den Flug und fliege den Plan.",
    "Aviate, navigate, communicate. In dieser Reihenfolge.",
    "Geschwindigkeit ist Leben. Höhe ist die Lebensversicherung.",
    "Die Piste hinter dir und die Höhe über dir nützen dir nichts.",
    "Es gibt alte Piloten und kühne Piloten, aber kaum alte, kühne Piloten.",
    "Eine gute Landung ist eine, nach der alle aussteigen. Eine sehr gute, nach der man wieder starten kann.",
    "Das Wetter ist immer stärker als das Flugzeug.",
    "Wer im Zweifel ist, kehrt um. Die Berge stehen morgen auch noch.",
    "Die Checkliste enthält die Erfahrung derer, die vor dir geflogen sind.",
    "Ein gutes Briefing ist der halbe Einsatz.",
    "Fliege das Flugzeug, bis die letzte Rolle auf dem Boden vorbei ist.",
    "Vertraue den Instrumenten, nicht dem Gefühl im Bauch.",
    "Im Gebirge fliegt man mit Respekt oder gar nicht.",
    "Sei dem Flugzeug immer einen Gedanken voraus.",
    "Die beste Notlage ist die, in die man gar nicht erst gerät.",
    "Disziplin am Boden ist Sicherheit in der Luft.",
    "Höhe lässt sich in Geschwindigkeit tauschen. Zeit lässt sich gegen nichts tauschen.",
    "Lieber am Boden wünschen, man wäre in der Luft, als umgekehrt.",
    "Die Lufthoheit wird nicht an einem Tag gewonnen, sondern jeden Tag gehalten.",
    "Präzision ist keine Frage des Talents, sondern des Trainings.",
    "Wer den Luftraum schützt, schützt alles darunter.",
    "Ein Verband ist so stark wie sein schwächster Flügelmann. Darum wird trainiert.",
    "Ruhe im Cockpit ist die halbe Miete.",
    "Kein Einsatz ist so dringend, dass man die Sicherheit vergessen dürfte.",
]


# Mit einem Augenzwinkern aus der Fliegerei
SPRUECHE_LUSTIG = [
    "Jede Landung, nach der man zu Fuss weggeht, ist eine gute Landung.",
    "Ein Helikopter sind tausende Teile, die gemeinsam um einen Ölfleck kreisen.",
    "Wie erkennt man einen Piloten an einem Fest? Keine Sorge, er sagt es dir.",
    "Mit genug Schub fliegt auch ein Ziegelstein. Schön ist es nicht.",
    "Der Flugplan ist die Theorie. Das Wetter ist die Praxis.",
    "Gegenwind auf dem Hinweg ist normal. Gegenwind auf dem Rückweg ist Fliegerschicksal.",
    "Ein Fluglotse hat zwanzig Flugzeuge im Kopf und sucht trotzdem den Autoschlüssel.",
    "Die Checkliste: das einzige Buch, das jeder auswendig kann und trotzdem jedes Mal liest.",
    "Der Autopilot fliegt genauer. Der Pilot fliegt mit mehr Stil.",
    "Nachbrenner: der schnellste Weg, Kerosin in Gesprächsstoff zu verwandeln.",
    "Kaffee ist das eigentliche Betriebsmittel jeder Staffel.",
    "Ein Jet ist pünktlich: Er ist schon vorbei, bevor man ihn hört.",
    "Das Wetter hält sich nie an die Prognose, aber immer an die Physik.",
    "Der Mechaniker schaut zweimal hin, der Pilot dreimal. Der Kommandant fragt, warum es so lange dauert.",
    "Fliegen ist einfach. Man muss nur zuverlässig den Boden verfehlen.",
    "Ein gutes Briefing dauert zehn Minuten. Ein gutes Debriefing bis zum Feierabend.",
    "Im Simulator ist noch nie jemandem schlecht geworden. Ausser dem Instruktor beim Zuschauen.",
    "Ein Pilot ohne Uhr ist wie ein Fluglotse ohne Kaffee: theoretisch möglich.",
]

# Für den Ruhestand: Schmunzeln statt Fliegerlatein
SPRUECHE_RENTNER = [
    "Rentner haben keine Zeit. Sie haben Termine.",
    "Im Ruhestand ist jeder Tag ein Samstag. Ausser dem Sonntag.",
    "Früher hatte ich einen Chef. Heute habe ich einen Garten. Der ist strenger.",
    "Der Wecker ist in Pension gegangen. Ich auch.",
    "Ich bin nicht alt. Ich bin ein Klassiker.",
    "Die Brille ist immer dort, wo man zuletzt sucht. Meistens auf der Stirn.",
    "Heute steht nichts an. Morgen auch nicht. Herrlich.",
    "Ein Mittagsschläfchen ist kein Luxus, sondern Pflege der Substanz.",
    "Man ist so alt, wie man sich fühlt. Vor dem ersten Kaffee also eher älter.",
    "Das Schönste am Ruhestand: Der Montag hat seinen Schrecken verloren.",
    "Ein Garten ist nie fertig. Genau darum passt er so gut zum Ruhestand.",
    "Wer jeden Tag spazieren geht, kennt bald jeden Hund im Dorf beim Namen.",
    "Die Enkel fragen, wie man früher ohne Handy gelebt hat. Ruhiger.",
    "Das Gedächtnis ist gut. Es braucht nur etwas länger beim Abrufen.",
    "Stress im Ruhestand: zwei Termine am selben Tag.",
    "Ein Viertele Gutedel am Abend ist kein Laster, sondern Heimatpflege.",
    "Der Schwarzwald läuft nicht weg. Man selbst inzwischen auch nicht mehr so schnell.",
    "Pünktlichkeit im Ruhestand heisst: eine halbe Stunde zu früh da sein.",
    "Man steht nicht mehr früh auf. Man wacht nur früh auf.",
    "Das Beste am Älterwerden: Man darf endlich sagen, was man denkt.",
    "Im Alter sieht man vieles klarer. Mit der richtigen Brille sogar alles.",
    "Erfahrung heisst: Man erkennt den Fehler, bevor man ihn macht. Meistens.",
    "Im Ruhestand hat das Wochenende sieben Tage und ist trotzdem zu kurz.",
    "Treppensteigen ist das Fitnessstudio für Leute mit Verstand.",
    "Ein guter Tag beginnt mit Kaffee und endet mit dem Wetterbericht.",
]

SAMMLUNGEN = {"flieger": SPRUECHE + SPRUECHE_LUSTIG, "rentner": SPRUECHE_RENTNER}
TITEL_SPRUCH = {"flieger": "FLIEGERWEISHEIT", "rentner": "ZUM SCHMUNZELN"}


def spruch(d: date | None = None, art: str = "flieger", stunde: int | None = None) -> str:
    """Alle drei Stunden ein neuer Spruch. Die Reihenfolge wird jedes Jahr neu gemischt, damit keiner
    wiederkommt, bevor alle einmal dran waren."""
    import random
    from datetime import datetime
    d = d or date.today()
    stunde = datetime.now().hour if stunde is None else stunde
    liste = list(SAMMLUNGEN.get(art, SAMMLUNGEN["flieger"]))
    random.Random(d.year * 31 + len(liste)).shuffle(liste)
    i = d.timetuple().tm_yday * 8 + stunde // 3
    return liste[i % len(liste)]
