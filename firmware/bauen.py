"""Firmware für ein Gerät bauen und auf dem Server zum Update per WLAN bereitstellen.

    python bauen.py kommandant              bauen, Server bietet sie dem Gerät beim nächsten Abruf an
    python bauen.py kommandant --usb COM6   zusätzlich gleich per USB flashen (erstes Mal)

Jedes Gerät bekommt eine eigene Datei, weil Gerätename und Schlüssel als Vorgabe darin stecken.
Die Vorgaben gelten nur für ein frisch eingerichtetes Gerät; was in der Einrichtung gespeichert
wurde (WLAN, Server, Name), bleibt bei einem Update erhalten.
Braucht arduino-cli mit L:/arduino/arduino-cli.yaml (Pfade ohne Umlaute, siehe dort).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
SKETCH = HIER / "epaper_display"
BAU = HIER / "bau"
SERVER = HIER.parent / "server"
CLI = r"C:\Program Files\Arduino CLI\arduino-cli.exe"
CLI_CONFIG = "L:/arduino/arduino-cli.yaml"
FQBN = "esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc"


def _feld(name: str, daten: bytes) -> str:
    zeilen = [", ".join(f"0x{x:02X}" for x in daten[i:i + 24]) for i in range(0, len(daten), 24)]
    return f"static const uint8_t {name}[{len(daten)}] PROGMEM = {{\n  " + ",\n  ".join(zeilen) + "\n};\n"


def bilder_schreiben(geraet: str) -> None:
    """Einrichtungsbild und Hinweis (server/einrichtung.py) als C-Felder nach bilder.h (nicht im Git)."""
    sys.path.insert(0, str(SERVER))
    import app
    import einrichtung
    import render
    cfg = app.device_cfg(app.load_config(), geraet)
    voll = render.to_1bpp(einrichtung.bild(cfg), False)
    assert len(voll) == 48000
    x, y, w, h = einrichtung.HINWEIS_BOX
    klein = render.to_1bpp(einrichtung.hinweis(), False)
    assert x % 8 == 0 and w % 8 == 0 and len(klein) == w // 8 * h
    off = einrichtung.offline()
    ow, oh = off.size
    off_b = render.to_1bpp(off, False)
    assert ow % 8 == 0 and len(off_b) == ow // 8 * oh
    (SKETCH / "bilder.h").write_text(
        "// Von bauen.py aus server/einrichtung.py erzeugt. Bit 1 = weiss, zeilenweise, MSB zuerst.\n#pragma once\n"
        + _feld("EINRICHTUNG_BILD", voll)
        + f"static const int HINWEIS_X = {x}, HINWEIS_Y = {y}, HINWEIS_W = {w}, HINWEIS_H = {h};\n"
        + _feld("HINWEIS_BILD", klein)
        + f"static const int OFFLINE_W = {ow}, OFFLINE_H = {oh};\n"
        + _feld("OFFLINE_BILD", off_b), encoding="utf-8")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    geraet = sys.argv[1]
    port = sys.argv[sys.argv.index("--usb") + 1] if "--usb" in sys.argv else None
    geraete = json.loads((SERVER / "config.json").read_text(encoding="utf-8"))["devices"]
    if geraet not in geraete:
        print(f"Unbekanntes Gerät {geraet}, bekannt: {', '.join(geraete)}")
        return 1
    schluessel = json.loads((SERVER / "schluessel.json").read_text(encoding="utf-8")).get(geraet, "")
    assert re.fullmatch(r"[A-Za-z0-9_\-]*", schluessel)

    bilder_schreiben(geraet)
    cfg = SKETCH / "config.h"
    allgemein = cfg.read_text(encoding="utf-8")
    server = re.search(r'#define\s+SERVER\s+"([^"]*)"', allgemein).group(1)
    version = int(time.time() // 60)
    aus = BAU / geraet
    try:
        cfg.write_text(f'''// Vorgaben für {geraet}, von bauen.py geschrieben. Nicht im Git.
#pragma once
#define WLAN_NAME     ""
#define WLAN_PASSWORT ""
#define SERVER        "{server}"
#define GERAET        "{geraet}"
#define SCHLUESSEL    "{schluessel}"
''', encoding="utf-8")
        r = subprocess.run([CLI, "--config-file", CLI_CONFIG, "compile", "-b", FQBN,
                            "--build-property", f"compiler.cpp.extra_flags=-DFW_VERSION={version}",
                            "--build-path", str(BAU / "tmp"), "--output-dir", str(aus), str(SKETCH)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        cfg.write_text(allgemein, encoding="utf-8")
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:])
        return 1
    print(next((z for z in r.stdout.splitlines() if z.startswith("Sketch uses")), "gebaut"))

    ziel = SERVER / "firmware"
    ziel.mkdir(exist_ok=True)
    shutil.copyfile(aus / "epaper_display.ino.bin", ziel / f"{geraet}.bin")
    (ziel / f"{geraet}.version").write_text(str(version), encoding="utf-8")
    print(f"Version {version} für {geraet} bereitgestellt: Update beim nächsten Abruf per WLAN")

    if port:
        r = subprocess.run([CLI, "--config-file", CLI_CONFIG, "upload", "-p", port, "-b", FQBN + ",UploadSpeed=115200",
                            "--input-dir", str(aus), str(SKETCH)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        ok = r.returncode == 0 and "verified" in (r.stdout + r.stderr)
        print("per USB geflasht" if ok else "USB-Flash fehlgeschlagen:\n" + (r.stdout + r.stderr)[-1500:])
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
