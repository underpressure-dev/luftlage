"""Server für die E-Paper-Anzeigen.

Start:  python app.py            (Port 8090, im ganzen Heimnetz erreichbar)

Wege:
  /                       Steuerseite
  /api/config             Konfiguration lesen (GET) oder speichern (POST, JSON)
  /d/<gerät>.png          aktuelles Bild als PNG (Vorschau)
  /d/<gerät>.bin          aktuelles Bild als Rohdaten für das Display
                          Kopfzeilen: X-Sleep (Sekunden bis zum nächsten Abruf),
                          ETag (gleicher Wert = Bild unverändert, nicht neu zeichnen)
  /api/state/<gerät>      Zustand für Konsole und Display (Version, Seite, Militär)
  /api/control/<gerät>    POST {"action": "next"|"prev"|"page"|"auto"|"mil"|"ping", "value": ...}
  Parameter: ?page=adsb|weather|test erzwingt eine Seite,
             ?usb=0 meldet Akkubetrieb (langes Intervall, keine ADS-B-Seite)

Sicherheit
  Im eigenen Netz (direkte Anfrage von einer privaten Adresse) geht alles ohne Anmeldung.
  Von aussen (Anfrage über einen Tunnel oder Proxy, erkennbar an dessen Kopfzeilen, oder von
  einer öffentlichen Adresse) gilt:
  - Bild, Zustand und Konsole eines Geräts nur mit dessen Schlüssel: Kopfzeile X-Key oder ?k=
  - Steuerseite, Simulator und Konfiguration gar nicht.
  Die Schlüssel stehen in schluessel.json (nicht im Repo). Fehlt einem Gerät ein Schlüssel,
  wird einer erzeugt. Anzeigen:  python app.py --schluessel
"""
from __future__ import annotations

import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(__file__))
import pages  # noqa: E402
import render  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
SCHLUESSEL = os.path.join(HERE, "schluessel.json")
# Kopfzeilen, die ein Tunnel oder Proxy setzt: dann kommt die Anfrage von aussen, auch wenn sie lokal ankommt
PROXY_KOEPFE = ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP", "Forwarded", "Tailscale-User-Login",
                "Tailscale-Funnel-Request")


def schluessel(cfg: dict | None = None) -> dict:
    """Geräteschlüssel lesen; für Geräte ohne Schlüssel einen erzeugen und speichern."""
    try:
        with open(SCHLUESSEL, encoding="utf-8") as f:
            k = json.load(f)
    except (OSError, ValueError):
        k = {}
    neu = False
    for dev in (cfg or load_config())["devices"]:
        if not k.get(dev):
            k[dev] = secrets.token_urlsafe(18)
            neu = True
    if neu:
        tmp = SCHLUESSEL + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(k, f, indent=2)
        os.replace(tmp, SCHLUESSEL)
    return k


def load_config() -> dict:
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: dict) -> None:
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG)


# ---------------------------------------------------------------- SDR freigeben (nur auf dem Pi)
def _sdr_zustand() -> dict:
    """Auf dem Pi: Ist das SDR fürs Netz freigegeben (rtl_tcp läuft, eigener Empfang pausiert)?"""
    import shutil
    import subprocess
    if not (shutil.which("systemctl") and os.path.exists("/etc/systemd/system/luftlage-rtltcp.service")):
        return {"verfuegbar": False, "frei": False}
    r = subprocess.run(["systemctl", "is-active", "luftlage-rtltcp"], capture_output=True, text=True)
    return {"verfuegbar": True, "frei": r.stdout.strip() == "active", "port": 1234}


def _sdr_setzen(frei: bool) -> dict:
    import subprocess
    if _sdr_zustand()["verfuegbar"]:
        subprocess.run(["sudo", "-n", "/bin/systemctl", "start" if frei else "stop", "luftlage-rtltcp"],
                       capture_output=True, timeout=20)
        if not frei:   # eigenen Empfang wieder aufnehmen
            # Empfänger zurück: eigener Decoder oder readsb (mit MLAT), je nach Einrichtung (LUFTLAGE_DECODER)
            subprocess.run(["sudo", "-n", "/bin/systemctl", "start", os.environ.get("LUFTLAGE_DECODER", "luftlage-empfang")],
                           capture_output=True, timeout=20)
    return _sdr_zustand()


FIRMWARE = os.path.join(HERE, "firmware")   # <gerät>.bin und <gerät>.version, nicht im Repo (enthalten den Schlüssel)


def firmware_version(dev: str) -> int:
    try:
        with open(os.path.join(FIRMWARE, dev + ".version"), encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 0


def _alias(path: str) -> str:
    """Gerätename aus der Einrichtung auf einen bekannten Namen abbilden (config.json: "aliase")."""
    al = load_config().get("aliase") or {}
    return re.sub(r"(/(?:api/state|api/control|d)/)([a-z0-9_-]+)",
                  lambda m: m.group(1) + al.get(m.group(2), m.group(2)), path, count=1)


def device_cfg(cfg: dict, dev: str) -> dict | None:
    d = cfg["devices"].get(dev)
    if d is None:
        return None
    return {**cfg.get("defaults", {}), **d}


# ---------------------------------------------------------------- Laufzustand
# Was die Konsole eingestellt hat. Nur im Speicher: Die Konsole meldet die
# Schalterstellung regelmässig, nach einem Neustart stimmt alles wieder.
STATE: dict[str, dict] = {}

# Übergabemodus ("uebergabe": true in der Gerätekonfiguration): das Gerät zeigt das Übergabebild, bis es
# von einer anderen Adresse abruft als bei der ersten Anzeige (neuer Ort).
# Dann wird der Schalter in config.json entfernt und das Gerät läuft normal. Die Adresse liegt nur in
# uebergabe.json (nicht im Repo).
UEBERGABE_DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uebergabe.json")


def _uebergabe_laeuft(dev: str, ip: str) -> bool:
    try:
        with open(UEBERGABE_DATEI, encoding="utf-8") as f:
            alle = json.load(f)
    except (OSError, ValueError):
        alle = {}
    jetzt = time.time()
    e = alle.get(dev)
    if e is None or e.get("ip") is None:
        alle[dev] = {"ip": ip, "zuletzt": jetzt}
    elif e["ip"] != ip:
        cfg = load_config()
        cfg.get("devices", {}).get(dev, {}).pop("uebergabe", None)
        save_config(cfg)
        alle.pop(dev, None)
        print(f"Übergabe {dev} beendet: neuer Ort")
        with open(UEBERGABE_DATEI, "w", encoding="utf-8") as f:
            json.dump(alle, f, indent=1)
        return False
    else:
        e["zuletzt"] = jetzt
    with open(UEBERGABE_DATEI, "w", encoding="utf-8") as f:
        json.dump(alle, f, indent=1)
    return True


def state(dev: str) -> dict:
    return STATE.setdefault(dev, {"manual_page": None, "offset": 0, "mil_mode": False,
                                  "last_action": 0.0, "version": 1})


def manual_active(dc: dict, st: dict) -> bool:
    return st["manual_page"] is not None and time.time() - st["last_action"] < dc.get("manual_timeout_s", 300)


def control(dev: str, dc: dict, action: str, value=None) -> dict:
    """Befehle der Konsole. Drehen: next/prev, Drücken: page, lang drücken: auto,
    Schalter: mil (value true/false)."""
    st = state(dev)
    plist = [p for p in dc["pages"] if p in pages.PAGES] or ["adsb"]
    cur = st["manual_page"] if manual_active(dc, st) else None
    before = (st["manual_page"], st["offset"], st["mil_mode"])
    if action in ("next", "prev"):
        steps = max(1, min(int(value or 1), 50))
        if cur is None:  # erstes Drehen: auf der aktuellen Seite einfrieren
            cur = choose(dc, True, None, dev)[0]
            st["offset"] = 0
        st["manual_page"] = cur
        st["offset"] += steps if action == "next" else -steps
    elif action == "page":
        if cur is None:
            cur = choose(dc, True, None, dev)[0]
        nxt = plist[(plist.index(cur) + 1) % len(plist)] if cur in plist else plist[0]
        st["manual_page"], st["offset"] = nxt, 0
    elif action == "auto":
        st["manual_page"], st["offset"] = None, 0
    elif action == "mil":
        if bool(value) == st["mil_mode"]:  # Meldung ohne Änderung (Herzschlag der Konsole)
            return st
        st["mil_mode"] = bool(value)
        st["manual_page"], st["offset"] = None, 0
    elif action == "ping":
        pass
    else:
        raise ValueError("unbekannter Befehl")
    if action != "ping":
        st["last_action"] = time.time()
    if (st["manual_page"], st["offset"], st["mil_mode"]) != before:
        st["version"] += 1
    return st


def choose(dc: dict, usb: bool, forced: str | None, dev: str = "") -> tuple[str, int, int]:
    """Welche Seite jetzt, welcher Platz in der Rotation, wie lange schlafen."""
    interval = dc["interval_usb_s"] if usb else dc["interval_battery_s"]
    if forced in pages.PAGES:
        return forced, int(time.time() // interval), interval
    st = state(dev) if dev else None
    if st and usb and manual_active(dc, st):
        return st["manual_page"], st["offset"], interval
    if usb and dc.get("meldungen", True) and _meldung(dc):
        # Intercept, Alarmstart, Patrouille Suisse, Helikopter ganz nah ...: die grosse Meldeseite
        return "alarm", int(time.time() // interval), interval
    if st and usb:
        if st["mil_mode"]:  # Schalter an: ohne Eingriff immer ADS-B, nur Militär
            return "adsb", int(time.time() // dc.get("rotate_s", interval)), interval
    plist = [p for p in dc["pages"] if p in pages.PAGES]
    if not usb:
        plist = [p for p in plist if p != "adsb"] or ["weather"]
    k = int(time.time() // dc.get("rotate_s", interval))
    if usb and "adsb" in plist:
        if _spannend(dc):
            return "adsb", k, interval   # Militär oder Notfall in der Luft: Luftlage bleibt stehen
        andere = [p for p in plist if p != "adsb"]
        if andere:
            # Takt: jeder n-te Schritt eine andere Seite (Wetter), dazwischen die Flieger der Reihe nach.
            # Der Platz für die Luftlage zählt nur ihre eigenen Schritte, damit kein Flieger übersprungen wird.
            n = max(2, int(dc.get("wetter_jedes", 4)))
            if k % n == 0:
                return andere[(k // n) % len(andere)], k // n, interval
            return "adsb", k - k // n - 1, interval
        return "adsb", k, interval
    return plist[k % len(plist)], k, interval


def _meldung(dc: dict) -> bool:
    try:
        import lagebild
        return lagebild.alarm(dc) is not None
    except Exception as e:
        print("meldung:", e)
        return False


def _spannend(dc: dict) -> bool:
    """Ohne Schalter: Ist gerade etwas in der Luft, das die Wetterseite verdrängt?
    Militär (auch stumme Mode-S-Kontakte) oder ein Notfall-Squawk im Kartenradius."""
    try:
        import sources
        ac = sources.adsb(dc)["aircraft"]   # zwischengespeichert, kostet kaum etwas
    except Exception:
        return False
    r = dc.get("map_radius_km", 40)
    for a in ac:
        d = a["dist_km"] if a["dist_km"] is not None else a.get("est_km")
        if d is not None and d > r:
            continue
        if a.get("squawk") in ("7500", "7600", "7700"):
            return True
        if a["ground"]:
            continue
        import tracker
        if a["military"] or tracker.stumm_fliegend(a):
            return True
    return False


_LAST_RAW: dict[str, dict[str, bytes]] = {}
_SEITE_VON: dict[str, str] = {}   # ETag -> Seite, damit ein Seitenwechsel voll neu aufgebaut wird
_VOLL_TAG: dict[str, str] = {}    # Gerät -> Tag des letzten nächtlichen Neuaufbaus
_GEPUTZT: dict[str, float] = {}   # Gerät -> Zeit des letzten vollen Neuaufbaus (gegen sandige Reste)
_BATTERIE: dict[str, tuple[float, str]] = {}   # zuletzt gemeldete Akkuspannung je Gerät
GERAETE_STATUS = os.path.join(HERE, "geraete_status.json")   # letzter Abruf je Gerät (Firmware, Akku)


def _status_merken(dev: str, q: dict) -> None:
    """Letzten Abruf eines Geräts festhalten: für die Wartung (läuft die neue Firmware, wie voll ist der Akku)."""
    try:
        with open(GERAETE_STATUS, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    st[dev] = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "fw": q.get("fw", ""), "akku": q.get("bat", ""),
               "usb": q.get("usb", "")}
    tmp = GERAETE_STATUS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, GERAETE_STATUS)


def _diff_rect(a: bytes, b: bytes) -> tuple[int, int, int, int]:
    """Kleinstes Rechteck (Byte-Spalten x0..x1, Zeilen y0..y1), das alle Unterschiede enthält."""
    import numpy as np
    A = np.frombuffer(a, np.uint8).reshape(480, 100)
    B = np.frombuffer(b, np.uint8).reshape(480, 100)
    ys, xs = np.nonzero(A != B)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


class Handler(BaseHTTPRequestHandler):
    server_version = "epaper/0.1"

    def log_message(self, fmt, *args):
        zeile = re.sub(r"([?&]k=)[^& ]+", r"\1***", fmt % args)   # Geräteschlüssel nicht ins Protokoll
        try:
            wo = " [aussen]" if self._von_aussen() else ""
        except Exception:
            wo = ""
        sys.stderr.write("%s %s%s\n" % (time.strftime("%H:%M:%S"), zeile, wo))

    def _send(self, code, body: bytes, ctype: str, headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _von_aussen(self) -> bool:
        if any(self.headers.get(h) for h in PROXY_KOEPFE):
            return True
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return True
        return not (ip.is_private or ip.is_loopback)

    def _oeffentliche_ip(self) -> str:
        for h in ("CF-Connecting-IP", "X-Real-IP", "X-Forwarded-For"):
            v = self.headers.get(h)
            if v:
                return v.split(",")[0].strip()
        return self.client_address[0]

    def _darf(self, dev: str, q: dict) -> bool:
        """Gerätezugriff: im Heimnetz frei, von aussen nur mit dem Schlüssel des Geräts."""
        if not self._von_aussen():
            return True
        k = schluessel().get(dev, "")
        gegeben = self.headers.get("X-Key") or q.get("k") or ""
        return bool(k) and hmac.compare_digest(k.encode(), gegeben.encode())

    def _verweigert(self):
        self._send(403, b"kein Zugriff", "text/plain; charset=utf-8")

    def do_GET(self):
        self.path = _alias(self.path)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            m = re.fullmatch(r"/(?:api/state|d)/([a-z0-9_-]+)(?:\.(?:png|bin|fw))?", u.path)
            if m and not self._darf(m.group(1), q):
                return self._verweigert()
            if not m and self._von_aussen():
                return self._verweigert()
            if u.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "control.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            m = re.fullmatch(r"/live(?:/([a-z0-9_-]+))?", u.path)
            if m:  # Display-Simulator im Browser
                with open(os.path.join(HERE, "live.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/config":
                return self._send(200, json.dumps(load_config(), ensure_ascii=False).encode(), "application/json")
            if u.path == "/api/geraete":
                try:
                    with open(GERAETE_STATUS, "rb") as f:
                        return self._send(200, f.read(), "application/json")
                except OSError:
                    return self._send(200, b"{}", "application/json")
            if u.path == "/api/sdr":
                return self._send(200, json.dumps(_sdr_zustand()).encode(), "application/json")
            m = re.fullmatch(r"/api/state/([a-z0-9_-]+)", u.path)
            if m:
                return self._state(m.group(1))
            m = re.fullmatch(r"/d/([a-z0-9_-]+)\.(png|bin)", u.path)
            if m:
                return self._image(m.group(1), m.group(2), q)
            m = re.fullmatch(r"/d/([a-z0-9_-]+)\.fw", u.path)
            if m and firmware_version(m.group(1)):
                with open(os.path.join(FIRMWARE, m.group(1) + ".bin"), "rb") as f:
                    sys.stderr.write(f"{time.strftime('%H:%M:%S')} Firmware an {m.group(1)}\n")
                    return self._send(200, f.read(), "application/octet-stream")
            self._send(404, b"nicht gefunden", "text/plain; charset=utf-8")
        except ConnectionError:   # Gegenstelle hat abgebrochen (z. B. Seitenwechsel im Browser)
            return
        except Exception:
            traceback.print_exc()
            self._send(500, b"Fehler im Server, siehe Konsole", "text/plain; charset=utf-8")

    def _state(self, dev):
        cfg = load_config()
        dc = device_cfg(cfg, dev)
        if dc is None:
            return self._send(404, b"unbekanntes Geraet", "text/plain")
        st = state(dev)
        page = choose(dc, True, None, dev)[0]
        body = {
            "version": st["version"], "page": page, "mil_mode": st["mil_mode"],
            "manual": manual_active(dc, st), "aircraft": pages.STATS["aircraft"],
            "military": pages.STATS["military"],
        }
        self._send(200, json.dumps(body).encode(), "application/json")

    def do_POST(self):
        self.path = _alias(self.path)
        u = urlparse(self.path)
        path = u.path
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        m = re.fullmatch(r"/api/control/([a-z0-9_-]+)", path)
        if m:
            if not self._darf(m.group(1), q):
                return self._verweigert()
            return self._control(m.group(1))
        if self._von_aussen():
            return self._verweigert()
        if path == "/api/sdr":
            n = max(0, int(self.headers.get("Content-Length", 0) or 0))
            try:
                frei = bool(json.loads(self.rfile.read(min(n, 200)).decode("utf-8") or "{}").get("frei"))
            except ValueError:
                return self._send(400, b"", "text/plain")
            return self._send(200, json.dumps(_sdr_setzen(frei)).encode(), "application/json")
        if path != "/api/config":
            return self._send(404, b"", "text/plain")
        n = max(0, int(self.headers.get("Content-Length", 0) or 0))
        if n > 100_000:
            return self._send(413, b"zu gross", "text/plain")
        try:
            new = json.loads(self.rfile.read(n).decode("utf-8"))
            assert isinstance(new.get("devices"), dict)
        except Exception:
            return self._send(400, b"ungueltige Konfiguration", "text/plain")
        save_config(new)
        self._send(200, b'{"ok":true}', "application/json")

    def _control(self, dev):
        cfg = load_config()
        dc = device_cfg(cfg, dev)
        if dc is None:
            return self._send(404, b"unbekanntes Geraet", "text/plain")
        n = max(0, int(self.headers.get("Content-Length", 0) or 0))
        try:
            req = json.loads(self.rfile.read(min(n, 1000)).decode("utf-8") or "{}")
            st = control(dev, dc, str(req.get("action")), req.get("value"))
        except (ValueError, json.JSONDecodeError):
            return self._send(400, b'{"ok":false}', "application/json")
        self._send(200, json.dumps({"ok": True, "version": st["version"], "mil_mode": st["mil_mode"],
                                    "military": pages.STATS["military"]}).encode(), "application/json")

    def _image(self, dev, fmt, q):
        cfg = load_config()
        dc = device_cfg(cfg, dev)
        if dc is None:
            return self._send(404, b"unbekanntes Geraet", "text/plain")
        # Betrieb laut Steuerseite: "netz" oder "akku" fest, sonst wie vom Gerät gemessen
        betrieb = dc.get("betrieb", "auto")
        usb = betrieb == "netz" or (betrieb != "akku" and q.get("usb", "1") != "0")
        forced = q.get("page") or dc.get("pinned_page") or None
        if dc.get("uebergabe") and not q.get("page"):
            # nur echte Abrufe des Geräts (mit Firmware-Kennung) zählen für den Ort; Vorschauen nicht
            if not q.get("fw") or _uebergabe_laeuft(dev, self._oeffentliche_ip()):
                forced = "uebergabe"
        page, slot, sleep = choose(dc, usb, forced, dev)
        if page == "uebergabe" and not q.get("page"):
            sleep = 1800          # Übergabebild steht: selten aufwachen, schont den Akku
        dc = {**dc, "_mil_mode": state(dev)["mil_mode"] and not forced}
        if q.get("cycle", "").isdigit():   # Simulator: Kontakte in eigenem Takt durchschalten
            dc["adsb_cycle_s"] = max(5, int(q["cycle"]))
        import akku
        ak = akku.status(q) if page in akku.SEITEN and dc.get("akkuanzeige", True) else None
        if ak:
            dc["_akku"] = ak
        img = pages.PAGES[page](dc, slot)
        live_kasten = dc.get("_live_kasten")
        if ak and img.mode == "1":
            akku.zeichnen(img, ak)
        if dc.get("rotate_180"):
            img = img.rotate(180)
        if fmt == "png":
            buf = io.BytesIO()
            if q.get("epd") == "1":  # genau die Bits, die das Gerät bekommt
                from PIL import Image
                img = Image.frombytes("1", img.size, render.to_1bpp(img, False))
            img.convert("L").save(buf, "PNG")
            return self._send(200, buf.getvalue(), "image/png", {"X-Page": page})
        fw = firmware_version(dev)
        fw_kopf = {"X-Firmware": str(fw)} if fw and q.get("fw", "").isdigit() and fw > int(q["fw"]) else {}
        # Einmal pro Nacht (03 bis 05 Uhr) voll neu aufbauen: hält das Panel sauber, blinkt, während niemand schaut
        heute = time.strftime("%Y-%m-%d")
        if 3 <= time.localtime().tm_hour < 5 and _VOLL_TAG.get(dev) != heute:
            fw_kopf["X-Voll"] = "1"
        # Tagsüber alle paar Minuten einmal putzen: Teil-Aktualisierungen hinterlassen dort, wo ein
        # schwarzes Namensschild war, mit der Zeit einen grauen Rest (sandig). Nur am Netz, kostet Strom.
        putzen_s = 60 * float(dc.get("auffrischen_min", 30) or 0)
        if usb and putzen_s and time.time() - _GEPUTZT.setdefault(dev, time.time()) > putzen_s:
            fw_kopf["X-Voll"] = "1"
        # Neue Serveradresse ans Gerät (z. B. Zugang von aussen); es behält die bisherige als Rückfall
        if dc.get("server_url"):
            fw_kopf["X-Server"] = dc["server_url"].rstrip("/")
        raw =render.to_1bpp(img, dc.get("black_is_one", False))
        etag = hashlib.sha1(raw).hexdigest()[:16]
        have = q.get("have")
        verlauf = _LAST_RAW.setdefault(dev, {})
        alt = (have, verlauf[have]) if have in verlauf else None
        verlauf[etag] = raw
        _SEITE_VON[etag] = page
        while len(verlauf) > 6:            # die letzten Bilder je Gerät behalten
            _SEITE_VON.pop(next(iter(verlauf)), None)
            verlauf.pop(next(iter(verlauf)))
        if q.get("bat"):
            _BATTERIE[dev] = (time.time(), q["bat"])
        if fmt == "bin":
            try:
                _status_merken(dev, q)
            except OSError:
                pass
        if have and alt:
            # Teil-Aktualisierung: nur das Rechteck, das sich geändert hat (x auf ganze Bytes)
            if have == etag:
                return self._send(304, b"", "application/octet-stream", {"X-Sleep": str(sleep), "ETag": etag, **fw_kopf})
            rect = _diff_rect(alt[1], raw)
            bx0, y0, bx1, y1 = rect
            # Seitenwechsel: ganzes Bild, das Gerät baut voll neu auf (keine Geisterbilder).
            # Innerhalb der Seite (anderer Flieger) bleibt es eine ruhige Teil-Aktualisierung.
            if _SEITE_VON.get(have) != page:
                have = None
        if "X-Voll" in fw_kopf:
            if 3 <= time.localtime().tm_hour < 5:
                _VOLL_TAG[dev] = heute
            _GEPUTZT[dev] = time.time()
        if live_kasten and not dc.get("rotate_180"):
            fw_kopf["X-Live"] = ",".join(str(int(v)) for v in live_kasten)   # Gerät: dort OFFLINE zeigen, wenn es keine Verbindung hat
        if have and alt:
            part = b"".join(raw[y * 100 + bx0:y * 100 + bx1] for y in range(y0, y1))
            return self._send(200, part, "application/octet-stream",
                              {"X-Sleep": str(sleep), "ETag": etag, "X-Page": page,
                               "X-Rect": f"{bx0 * 8},{y0},{(bx1 - bx0) * 8},{y1 - y0}", **fw_kopf})
        self._send(200, raw, "application/octet-stream",
                   {"X-Sleep": str(sleep), "ETag": etag, "X-Page": page,
                    "X-Version": str(state(dev)["version"]), **fw_kopf})


def main():
    if "--schluessel" in sys.argv:
        for dev, k in schluessel().items():
            print(f"{dev:12s} {k}")
        return
    schluessel()
    port = int(os.environ.get("PORT", "8090"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"E-Paper-Server läuft: http://localhost:{port}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
