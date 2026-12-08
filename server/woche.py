"""Wochenbilanz der Luftwaffe aus den eigenen Beobachtungen.

Am Montag die abgeschlossene Vorwoche (abwechselnd mit dem Tagesblatt), sonst die laufende Woche.
Links: Zahlen, Jets je Tag, Tageszeit. Rechts: Rekorde, Plätze, häufigste Kennungen, Vergleich zur Vorwoche.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import aviation as av
import ereignisse
from kunst import Blatt, W
from tracker import kopf_rechts, titel

KOPF = 24
L0, L1 = 16, 384
R0, R1 = 416, W - 16
TAGE_K = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _etikett(b, x, y, text, bis):
    w = b.text(x, y, text.upper(), 8.6, "SemiBold", 1.4)
    b.linie([(x + w + 6, y - 3), (bis, y - 3)], 1)


def _kw(montag: date) -> int:
    return montag.isocalendar()[1]


def page(cfg: dict, slot: int = 0):
    heute = datetime.now().date()
    montag = heute - timedelta(days=heute.weekday())
    vorwoche = heute.weekday() == 0
    if vorwoche:
        montag -= timedelta(days=7)
    wo = ereignisse.woche(montag)
    vor = ereignisse.woche(montag - timedelta(days=7))
    so = montag + timedelta(days=6)
    b = Blatt()

    b.rechteck((0, 0, W, KOPF))
    b.text(14, 16.5, titel(cfg), 9.6, "SemiBold", 1.8, "papier")
    b.text(kopf_rechts(cfg), 16.5, f"WOCHENBILANZ KW {_kw(montag)}   ·   {montag.day}.{montag.month}. BIS {so.day}.{so.month}.   ·   "
           f"{datetime.now():%H:%M}", 9.6, "SemiBold", 1.2, "papier", anker="rs")

    # ---------------------------------------------------------- links: Zahlen
    _etikett(b, L0, 44, "Luftwaffe letzte Woche" if vorwoche else "Luftwaffe diese Woche", L1)
    felder = [(wo["jets"], "Jets"), (wo["helis"], "Helis"), (wo["starts"], "Starts"), (wo["landungen"], "Landungen")]
    bw = (L1 - L0) / 4
    for i, (z, lab) in enumerate(felder):
        b.text(L0 + i * bw - 1, 94, str(z), 40, "SemiBold")
        b.text(L0 + i * bw, 110, lab.upper(), 8.6, "SemiBold", 1.2)
    teile = []
    if wo["nacht"]:
        teile.append(f"{wo['nacht']} Jets nachts")
    if wo["alarm"]:
        teile.append(f"{wo['alarm']} Alarmstart" + ("s" if wo["alarm"] > 1 else ""))
    b.text(L0, 134, ", ".join(teile) if teile else "Keine Nachtflüge und keine Alarmstarts erfasst", 11, "SemiBold")

    # Jets je Tag
    _etikett(b, L0, 164, "Jets je Tag", L1)
    top = max([1] + [t["jets"] for t in wo["tage"]])
    sw = (L1 - L0) / 7
    basis, hoch = 262, 74
    for i, t in enumerate(wo["tage"]):
        x = L0 + i * sw
        w = sw - 14
        if t["erfasst"]:
            h = max(2, hoch * t["jets"] / top) if t["jets"] else 0
            if h:
                b.rechteck((x + 2, basis - h, x + 2 + w, basis))
            b.text(x + 2 + w / 2, basis - h - 5, str(t["jets"]), 11, "SemiBold", anker="ms")
        else:
            b.text(x + 2 + w / 2, basis - 5, "–", 11, "Regular", anker="ms")
        b.text(x + 2 + w / 2, basis + 14, TAGE_K[i].upper(), 9, "SemiBold", 1.0, anker="ms")
    b.linie([(L0, basis + 0.5), (L1, basis + 0.5)], 1)

    # Tageszeit
    _etikett(b, L0, 300, "Tageszeit", L1)
    h0, h1 = 6, 23
    st = wo["stunden"]
    top = max([1] + st[h0:h1])
    sx = (L1 - L0) / (h1 - h0)
    basis = 362
    for h in range(h0, h1):
        if st[h]:
            b.rechteck((L0 + (h - h0) * sx + 1.5, basis - max(2, 44 * st[h] / top), L0 + (h - h0 + 1) * sx - 1.5, basis))
    b.linie([(L0, basis + 0.5), (L1, basis + 0.5)], 1)
    for h in range(h0, h1 + 1, 3):
        b.text(L0 + (h - h0) * sx, basis + 13, f"{h:02d}", 9, "SemiBold", 0.4, anker="ms")
    spitze = max(range(24), key=lambda h: st[h])
    if st[spitze]:
        b.text(L1, 314, f"meiste Jets {spitze:02d} bis {spitze + 1:02d} Uhr", 9.2, "Regular", 0.1, anker="rs")

    b.linie([(400, KOPF + 12), (400, 392)], 1)

    # ---------------------------------------------------------- rechts: Rekorde
    _etikett(b, R0, 44, "Rekorde", R1)
    rk = wo["rekorde"]
    zeilen = [("Am höchsten", rk.get("hoch"), lambda v: f"{av.thousands(v)} ft"),
              ("Am schnellsten", rk.get("schnell"), lambda v: f"{v} kt"),
              ("Am tiefsten", rk.get("tief"), lambda v: f"{av.thousands(v)} ft")]
    y = 66
    for lab, r, fmt in zeilen:
        b.text(R0, y, lab.upper(), 8, "SemiBold", 1.2)
        if r:
            b.text(R0, y + 18, fmt(r[0]), 16, "SemiBold")
            d = date.fromisoformat(r[2])
            b.text(R1, y + 18, f"{r[1]}, {TAGE_K[d.weekday()]}", 10, "Regular", 0.2, anker="rs")
        else:
            b.text(R0, y + 18, "–", 16, "SemiBold")
        y += 36

    # Plätze
    _etikett(b, R0, 180, "Starts und Landungen", R1)
    y = 200
    pl = wo["plaetze"]
    if pl:
        top = max(n for _, n in pl)
        for name, n in pl:
            b.text(R0, y, name, 11, "SemiBold")
            x0 = R0 + 110
            b.rechteck((x0, y - 9, x0 + max(3, (R1 - x0 - 34) * n / top), y))
            b.text(R1, y, str(n), 11, "SemiBold", anker="rs")
            y += 20
    else:
        b.text(R0, y, "Keine Bewegungen an den Plätzen erfasst", 10, "Regular", 0.2)

    # Häufigste Kennungen
    _etikett(b, R0, 300, "Am häufigsten gesehen", R1)
    y = 320
    if wo["namen"]:
        for name, n in wo["namen"]:
            b.text(R0, y, name, 11, "SemiBold")
            b.text(R1, y, f"{n} Bewegungen" if n > 1 else "1 Bewegung", 10, "Regular", 0.2, anker="rs")
            y += 20
    else:
        b.text(R0, y, "Noch keine Kennungen erfasst", 10, "Regular", 0.2)

    # ---------------------------------------------------------- unten: Vergleich
    y0 = 412
    b.linie([(L0, y0), (R1, y0)], 1.4)
    b.text(L0, y0 + 18, "VERGLEICH", 8.6, "SemiBold", 1.4)
    if vor["jets"] and any(t["erfasst"] for t in vor["tage"]):
        d = (wo["jets"] - vor["jets"]) / vor["jets"] * 100
        satz = (f"{abs(d):.0f} % {'mehr' if d > 0 else 'weniger'} Jets als in der Vorwoche ({vor['jets']})"
                if abs(d) >= 5 else f"Etwa gleich viele Jets wie in der Vorwoche ({vor['jets']})")
    else:
        satz = "Die erste erfasste Woche: der Vergleich folgt nächsten Montag"
    b.text(L0 + 150, y0 + 18, satz, 15, "Regular", 0.1)
    return b.fertig()
