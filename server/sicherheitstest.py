"""Sicherheitstest von aussen: greift den Server über seine öffentliche Adresse an und hält fest, was passiert.

Aufruf:  python sicherheitstest.py [https://öffentliche.adresse]
Ohne Adresse wird die server_url aus config.json genommen. Ergebnis: sicherheitsnachweis.md (Datum, jede
Prüfung mit Erwartung und tatsächlicher Antwort). Schlüssel werden nur intern verwendet, nie ausgegeben.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

HIER = os.path.dirname(os.path.abspath(__file__))


def holen(url, kopf=None, methode="GET", daten=None, pruefen=True):
    ctx = ssl.create_default_context() if pruefen else ssl._create_unverified_context()
    req = urllib.request.Request(url, headers={"User-Agent": "sicherheitstest", **(kopf or {})}, method=methode, data=daten)
    try:
        with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return None, str(e).encode()


def main():
    cfg = json.load(open(os.path.join(HIER, "config.json"), encoding="utf-8"))
    basis = sys.argv[1] if len(sys.argv) > 1 else next(
        (d["server_url"] for d in cfg["devices"].values() if d.get("server_url")), None)
    if not basis:
        raise SystemExit("keine öffentliche Adresse")
    basis = basis.rstrip("/")
    with open(os.path.join(HIER, "schluessel.json"), encoding="utf-8") as f:
        schl = json.load(f)
    geraete = sorted(schl)
    a, b = ("michael", "papa") if {"michael", "papa"} <= set(schl) else (geraete[0], geraete[1])   # Kommandant nicht stören
    falsch = "x" * len(schl[a])

    pruef = []   # (Bereich, Prüfung, erwartet, ergebnis, ok)

    def http(bereich, text, pfad, erwartet, **kw):
        code, body = holen(basis + pfad, **kw)
        ok = code in erwartet
        pruef.append((bereich, text, "/".join(map(str, erwartet)), str(code), ok))

    # 1. Nur der Bildabruf mit dem richtigen Schlüssel ist von aussen offen
    for pfad, t in [("/", "Steuerseite"), ("/index.html", "Steuerseite"), ("/live", "Simulator"),
                    ("/api/config", "Konfiguration (enthält Standorte)"), ("/api/geraete", "Gerätestatus"),
                    ("/api/sdr", "Empfänger"), (f"/api/state/{a}", "Gerätezustand ohne Schlüssel")]:
        http("Zugriff", f"{t}: {pfad}", pfad, [403])
    for endung in ("bin", "png", "fw"):
        http("Schlüssel", f"/d/{a}.{endung} ohne Schlüssel", f"/d/{a}.{endung}", [403])
        http("Schlüssel", f"/d/{a}.{endung} mit falschem Schlüssel", f"/d/{a}.{endung}", [403], kopf={"X-Key": falsch})
        http("Schlüssel", f"/d/{a}.{endung} mit Schlüssel eines anderen Geräts", f"/d/{a}.{endung}", [403], kopf={"X-Key": schl[b]})
    http("Schlüssel", "Schlüssel als leerer Wert", f"/d/{a}.bin?k=", [403])
    http("Schlüssel", "Unbekanntes Gerät", "/d/unbekannt.bin", [403])
    http("Schlüssel", f"/d/{a}.bin mit richtigem Schlüssel (Gegenprobe)", f"/d/{a}.bin", [200], kopf={"X-Key": schl[a]})

    # 2. Pfadtricks und Steuerbefehle
    for pfad in ("/d/../config.json", "/d/%2e%2e/config.json", "/d/..%2fconfig.json", "/schluessel.json",
                 "/config.json", "/d/a.bin/../../config.json", "//api/config", "/API/CONFIG", "/api/config?x=/d/a.bin"):
        http("Pfade", f"Pfadtrick {pfad}", pfad, [403, 404, 400])
    http("Steuerung", "Konfiguration überschreiben (POST /api/config)", "/api/config", [403], methode="POST", daten=b"{}")
    http("Steuerung", "Empfänger schalten (POST /api/sdr)", "/api/sdr", [403], methode="POST", daten=b"{}")
    http("Steuerung", f"Tastenbefehl an {a} ohne Schlüssel", f"/api/control/{a}", [403], methode="POST", daten=b'{"action":"next"}')
    http("Steuerung", f"Tastenbefehl an {a} mit fremdem Schlüssel", f"/api/control/{a}", [403], methode="POST",
         daten=b'{"action":"next"}', kopf={"X-Key": schl[b]})

    # 3. Gefälschte Herkunft: Kopfzeilen, die "Heimnetz" vortäuschen sollen
    for k, v in [("X-Forwarded-For", "127.0.0.1"), ("X-Real-IP", "192.168.1.10"), ("Host", "localhost")]:
        http("Herkunft", f"Heimnetz vortäuschen mit {k}: {v}", "/api/config", [403], kopf={k: v})

    # 4. Verschlüsselung
    host = urlparse(basis).hostname
    try:
        with socket.create_connection((host, 443), timeout=15) as s, \
                ssl.create_default_context().wrap_socket(s, server_hostname=host) as t:
            z = t.getpeercert()
            aus = dict(x[0] for x in z["issuer"]).get("organizationName", "?")
            pruef.append(("TLS", f"Zertifikat gültig für {host}, ausgestellt von {aus}, bis {z['notAfter']}", "gültig",
                          t.version(), True))
    except Exception as e:
        pruef.append(("TLS", "Zertifikat", "gültig", str(e)[:60], False))
    for alt, name in [(ssl.TLSVersion.TLSv1, "TLS 1.0"), (ssl.TLSVersion.TLSv1_1, "TLS 1.1")]:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        try:
            ctx.set_ciphers("ALL:@SECLEVEL=0")          # eigene Seite bietet die alte Version wirklich an
            ctx.minimum_version = ctx.maximum_version = alt
            with socket.create_connection((host, 443), timeout=15) as s, ctx.wrap_socket(s, server_hostname=host):
                pruef.append(("TLS", f"Veraltetes {name}", "abgelehnt", "angenommen", False))
        except ssl.SSLError as e:
            vom_server = "ALERT" in str(e).upper()     # Absage kommt als Alarm vom Server
            pruef.append(("TLS", f"Veraltetes {name}", "vom Server abgelehnt",
                          "vom Server abgelehnt" if vom_server else "nicht prüfbar", vom_server))
        except (OSError, ValueError) as e:
            pruef.append(("TLS", f"Veraltetes {name}", "vom Server abgelehnt", "nicht prüfbar", False))
    try:
        socket.create_connection((host, 80), timeout=8).close()
        code, _ = holen(f"http://{host}/api/config")
        pruef.append(("TLS", "Unverschlüsseltes HTTP (Port 80)", "kein Zugriff", str(code), code in (None, 301, 302, 308, 403)))
    except OSError:
        pruef.append(("TLS", "Unverschlüsseltes HTTP (Port 80)", "geschlossen", "geschlossen", True))

    # 5. Grosse oder kaputte Anfragen bringen den Server nicht zu Fall
    http("Robustheit", "Sehr lange Adresse (8 kB)", "/d/" + "a" * 8000 + ".bin", [403, 404, 414, 400, 431])
    http("Robustheit", "Kaputtes JSON mit Schlüssel", f"/api/control/{a}", [400], methode="POST", daten=b"{kaputt",
         kopf={"X-Key": schl[a], "Content-Type": "application/json"})
    http("Robustheit", "Server danach weiter erreichbar (Gegenprobe)", f"/d/{a}.bin", [200, 304], kopf={"X-Key": schl[a]})

    gut = sum(1 for p in pruef if p[4])
    zeilen = [f"# Sicherheitsnachweis Luftlage-Server", "",
              f"Getestet am {time.strftime('%d.%m.%Y um %H:%M')} von aussen über die öffentliche Adresse.",
              f"Ergebnis: **{gut} von {len(pruef)} Prüfungen bestanden.**", "",
              "| Bereich | Prüfung | Erwartet | Antwort | |", "|---|---|---|---|---|"]
    for ber, t, erw, erg, ok in pruef:
        zeilen.append(f"| {ber} | {t} | {erw} | {erg} | {'bestanden' if ok else '**NICHT BESTANDEN**'} |")
    zeilen += ["", "403 = Zugriff verweigert, 404 = nicht vorhanden, 200 = erlaubt (nur mit dem richtigen Schlüssel).",
               "Geräteschlüssel: je Gerät 144 Bit Zufall (secrets.token_urlsafe), Vergleich in konstanter Zeit (hmac)."]
    with open(os.path.join(HIER, "sicherheitsnachweis.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(zeilen) + "\n")
    print(f"{gut}/{len(pruef)} bestanden")
    for p in pruef:
        if not p[4]:
            print("NICHT BESTANDEN:", p[0], p[1], "erwartet", p[2], "bekommen", p[3])


if __name__ == "__main__":
    main()
