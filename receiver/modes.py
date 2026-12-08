"""Mode-S-Decoder (1090 MHz, 2 MS/s) in reinem Python/NumPy.

Erkennt Präambeln, liest 56- und 112-Bit-Meldungen, prüft die CRC und
dekodiert die wichtigsten ADS-B-Inhalte (DF17/18): Kennung, Rufzeichen,
Höhe, Position (CPR, globale Dekodierung aus Paar gerade/ungerade).
Mode-S-Antworten ohne ADS-B (DF4/5/20/21) liefern Adresse und Höhe.
"""
from __future__ import annotations

import math
import time

import numpy as np

POLY = 0xFFF409
MIN_TREFFER = 8   # Mode-S-Antworten einer unbekannten Adresse, bevor sie als Flugzeug gilt
_CRC_TABLE = []
for i in range(256):
    c = i << 16
    for _ in range(8):
        c = ((c << 1) ^ POLY) if c & 0x800000 else (c << 1)
    _CRC_TABLE.append(c & 0xFFFFFF)


def crc24(data: bytes) -> int:
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFFFF) ^ _CRC_TABLE[((c >> 16) ^ b) & 0xFF]
    return c


def detect(mag: np.ndarray, with_level: bool = False) -> list:
    """Meldungen aus dem Betragssignal (2 Samples pro µs).
    Mit with_level: Liste von (Meldung, Pegel in dBFS), Pegel aus den vier Präambel-Pulsen."""
    m = mag
    n = len(m) - 240
    if n <= 0:
        return []
    # Präambel: Pulse bei 0, 2, 7, 9; Ruhe bei 1, 3-6, 8, 10-15
    p = m[0:n] + m[2:n + 2] + m[7:n + 7] + m[9:n + 9]
    q = (m[1:n + 1] + m[3:n + 3] + m[4:n + 4] + m[5:n + 5] + m[6:n + 6] + m[8:n + 8]
         + m[11:n + 11] + m[12:n + 12] + m[13:n + 13] + m[14:n + 14])
    high = p / 4
    cand = np.nonzero((high > 2.5 * q / 10) & (m[0:n] > m[1:n + 1]) & (m[2:n + 2] > m[1:n + 1])
                      & (m[7:n + 7] > m[6:n + 6]) & (m[9:n + 9] > m[8:n + 8]) & (high > 3 * np.median(m)))[0]
    out, last = [], -1000
    for i in cand:
        if i < last + 112:  # innerhalb einer schon gelesenen Meldung
            continue
        bits_a = m[i + 16:i + 16 + 224:2]
        bits_b = m[i + 17:i + 17 + 224:2]
        bits = (bits_a > bits_b).astype(np.uint8)
        df = int(bits[0] << 4 | bits[1] << 3 | bits[2] << 2 | bits[3] << 1 | bits[4])
        nbits = 112 if df >= 16 else 56
        msg = np.packbits(bits[:nbits]).tobytes()
        if df in (17, 18):
            if crc24(msg) != 0:
                continue
        elif df in (0, 4, 5, 11, 16, 20, 21):
            pass  # Adresse steckt in der CRC (Address/Parity); später mit bekannten Adressen prüfen
        else:
            continue
        if with_level:
            lvl = float(m[i] + m[i + 2] + m[i + 7] + m[i + 9]) / 4 / 127.5
            out.append((msg, 20 * math.log10(max(lvl, 1e-6))))
        else:
            out.append(msg)
        last = i
    return out


# ---------------------------------------------------------------- Dekodierung
_CHARS = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"


def _alt13(code: int) -> int | None:
    """AC13-Feld (DF0/4/16/20) in Fuss; nur Q-Bit-Codierung (25-ft-Schritte)."""
    if code == 0 or code & 0x40:  # M-Bit: metrisch, selten
        return None
    if code & 0x10:  # Q-Bit
        n = ((code & 0x1F80) >> 2) | ((code & 0x20) >> 1) | (code & 0x0F)
        return n * 25 - 1000
    return None


def _alt12(code: int) -> int | None:
    if code & 0x10:
        n = ((code & 0xFE0) >> 1) | (code & 0x0F)
        return n * 25 - 1000
    return None


def _nl(lat: float) -> int:
    if abs(lat) >= 87:
        return 1
    a = 1 - math.cos(math.pi / 30)
    b = math.cos(math.pi / 180 * abs(lat)) ** 2
    return int(math.floor(2 * math.pi / math.acos(1 - a / b)))


def cpr_global(even, odd, latest_odd: bool):
    """Globale CPR-Dekodierung aus einem geraden und einem ungeraden Paket (17-Bit-Werte)."""
    lat0, lon0 = even[0] / 131072, even[1] / 131072
    lat1, lon1 = odd[0] / 131072, odd[1] / 131072
    j = math.floor(59 * lat0 - 60 * lat1 + 0.5)
    rlat0 = 6 * ((j % 60) + lat0)
    rlat1 = 360 / 59 * ((j % 59) + lat1)
    if rlat0 >= 270: rlat0 -= 360
    if rlat1 >= 270: rlat1 -= 360
    if _nl(rlat0) != _nl(rlat1):
        return None
    if latest_odd:
        nl = _nl(rlat1); ni = max(nl - 1, 1)
        m = math.floor(lon0 * (nl - 1) - lon1 * nl + 0.5)
        lon = (360 / ni) * ((m % ni) + lon1); lat = rlat1
    else:
        nl = _nl(rlat0); ni = max(nl, 1)
        m = math.floor(lon0 * (nl - 1) - lon1 * nl + 0.5)
        lon = (360 / ni) * ((m % ni) + lon0); lat = rlat0
    if lon >= 180: lon -= 360
    return lat, lon


class Tracker:
    """Sammelt dekodierte Meldungen zu Flugzeugen (wie aircraft.json von dump1090)."""

    def __init__(self):
        self.ac: dict[str, dict] = {}
        self.msgs = 0

    def _get(self, icao: str) -> dict:
        a = self.ac.get(icao)
        if a is None:
            a = self.ac[icao] = {"hex": icao, "messages": 0, "adsb": False, "cpr": {}}
        a["seen_t"] = time.time()
        a["messages"] += 1
        lv = getattr(self, "_level", None)
        if lv is not None:   # Signalstärke: gleitender Median der letzten 25 Meldungen
            a.setdefault("_lv", []).append(lv)
            del a["_lv"][:-25]
        return a

    def feed(self, msg: bytes, level: float | None = None) -> None:
        self.msgs += 1
        self._level = level
        df = msg[0] >> 3
        if df in (17, 18):
            icao = msg[1:4].hex()
            a = self._get(icao)
            a["adsb"] = True
            me = msg[4:11]
            tc = me[0] >> 3
            bits = int.from_bytes(me, "big")
            if 1 <= tc <= 4:
                cs = "".join(_CHARS[(bits >> (42 - 6 * k)) & 0x3F] for k in range(8))
                a["flight"] = cs.replace("#", "").strip()
            elif 9 <= tc <= 18:
                alt = _alt12((bits >> 36) & 0xFFF)
                if alt is not None:
                    a["alt_baro"] = alt
                odd = (bits >> 34) & 1
                a["cpr"][odd] = ((bits >> 17) & 0x1FFFF, bits & 0x1FFFF, time.time())
                if 0 in a["cpr"] and 1 in a["cpr"] and abs(a["cpr"][0][2] - a["cpr"][1][2]) < 10:
                    pos = cpr_global(a["cpr"][0], a["cpr"][1], latest_odd=bool(odd))
                    if pos:
                        a["lat"], a["lon"] = round(pos[0], 5), round(pos[1], 5)
                        a["seen_pos_t"] = time.time()
            elif tc == 19:
                st = (bits >> 48) & 0x7
                if st in (1, 2):
                    ew = ((bits >> 32) & 0x3FF) - 1; ns = ((bits >> 21) & 0x3FF) - 1
                    if (bits >> 42) & 1: ew = -ew
                    if (bits >> 31) & 1: ns = -ns
                    a["gs"] = round(math.hypot(ew, ns), 1)
                    a["track"] = round((math.degrees(math.atan2(ew, ns)) + 360) % 360, 1)
                    vr = ((bits >> 10) & 0x1FF) - 1
                    if vr >= 0:
                        a["baro_rate"] = (-1 if (bits >> 19) & 1 else 1) * vr * 64
        elif df == 11:
            # All-Call-Antwort und Akquisitions-Squitter: Adresse im Klartext, Prüfsumme nur mit der
            # Abfrager-Kennung (II/SI, unter 0x80) überlagert. Jedes Mode-S-Flugzeug sendet das,
            # auch Jets ohne ADS-B. Bestätigt die Adresse.
            if len(msg) == 7 and crc24(msg) < 0x80:
                key = msg[1:4].hex()
                if key in self.ac:
                    # Capability: 4 = am Boden, 5 = in der Luft (6/7: eines von beiden)
                    self._get(key)["ca"] = msg[0] & 7
                else:   # zweimal innert 60 s, damit ein zufällig passendes Rauschtelegramm nicht zählt
                    now = time.time()
                    self._df11 = getattr(self, "_df11", {})
                    if now - self._df11.get(key, -999) < 60:
                        self._get(key)
                    self._df11[key] = now
                    if len(self._df11) > 5000:
                        self._df11 = {k: t for k, t in self._df11.items() if now - t < 60}
        elif df in (4, 20, 0, 16, 5, 21):
            # Adresse aus der Parität: CRC über die ersten Bits XOR letzte 24 Bits
            n = len(msg)
            icao = (crc24(msg[:n - 3] + b"\0\0\0") ^ int.from_bytes(msg[n - 3:], "big")) & 0xFFFFFF
            key = f"{icao:06x}"
            if key not in self.ac:
                # Unbekannte Adresse: Diese Antworten haben keine eigene Prüfsumme, die Adresse ist aus der
                # Parität errechnet. Bitfehler oder die in Europa übliche Data-Parity (Adresse mit dem
                # BDS-Register überlagert) erzeugen so Geisteradressen mit echten Höhen fremder Flugzeuge.
                # Darum nur Adressen annehmen, die ein DF11-, DF17- oder DF18-Telegramm bestätigt hat.
                self.verworfen = getattr(self, "verworfen", 0) + 1
                return
            a = self._get(key)
            if df in (0, 4, 16, 20):
                alt = _alt13(int.from_bytes(msg[1:4], "big") & 0x1FFF)
                if alt is not None:
                    a["alt_baro"] = alt
            if df in (5, 21):
                ident = int.from_bytes(msg[1:4], "big") & 0x1FFF
                a["squawk"] = _squawk(ident)

    def aircraft_json(self, max_age=60) -> dict:
        now = time.time()
        out = []
        for a in list(self.ac.values()):
            age = now - a["seen_t"]
            if age > 300:
                del self.ac[a["hex"]]
                continue
            if age > max_age:
                continue
            d = {k: v for k, v in a.items() if k not in ("cpr", "seen_t", "seen_pos_t", "_lv")}
            if a.get("_lv"):
                d["rssi"] = round(float(np.median(a["_lv"])), 1)
            d["seen"] = round(age, 1)
            if "seen_pos_t" in a:
                d["seen_pos"] = round(now - a["seen_pos_t"], 1)
            d["mode_s_only"] = not a["adsb"]
            if not a["adsb"] and a.get("ca") == 4:
                d["alt_baro"] = "ground"   # meldet sich selbst als am Boden (Hangar, Vorfeld)
            out.append(d)
        return {"now": now, "messages": self.msgs, "aircraft": out}


def _squawk(ident: int) -> str:
    """13-Bit-Identity (Gillham-Reihenfolge) in vierstelligen Code."""
    c1, a1, c2, a2, c4, a4, _, b1, d1, b2, d2, b4, d4 = [(ident >> (12 - i)) & 1 for i in range(13)]
    a = a4 * 4 + a2 * 2 + a1
    b = b4 * 4 + b2 * 2 + b1
    c = c4 * 4 + c2 * 2 + c1
    d = d4 * 4 + d2 * 2 + d1
    return f"{a}{b}{c}{d}"
