"""Startet ein Python-Skript mit den Benutzer-Paketen, auch als geplante Aufgabe.

Zwei Stolpersteine unter Windows:
- Der Benutzername enthält einen Umlaut; als geplante Aufgabe kommt APPDATA falsch dekodiert an.
  Darum wird der Ordner direkt bei Windows erfragt.
- Pakete, die aus der Claude-Desktop-App heraus mit "pip install --user" installiert wurden, liegen im
  umgeleiteten Ordner der App (AppData\\Local\\Packages\\Claude_...\\LocalCache\\Roaming). Ausserhalb der
  App sieht Python sie nicht. Beide Orte werden eingebunden.
Aufruf:  python starten.py <skript.py> [argumente]
"""
import ctypes
import glob
import os
import runpy
import site
import sys


def _ordner(csidl):
    puffer = ctypes.create_unicode_buffer(1024)
    return puffer.value if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, puffer) == 0 else None


if os.name == "nt":
    v = f"Python{sys.version_info.major}{sys.version_info.minor}"
    roaming, lokal = _ordner(26), _ordner(28)          # CSIDL_APPDATA, CSIDL_LOCAL_APPDATA
    kandidaten = []
    if roaming:
        os.environ["APPDATA"] = roaming
        kandidaten.append(os.path.join(roaming, "Python", v, "site-packages"))
    if lokal:
        kandidaten += glob.glob(os.path.join(lokal, "Packages", "Claude_*", "LocalCache", "Roaming", "Python", v, "site-packages"))
    for ordner in reversed(kandidaten):
        if os.path.isdir(ordner) and ordner not in sys.path:
            site.addsitedir(ordner)                     # liest auch .pth-Dateien
            sys.path.remove(ordner)
            sys.path.insert(1, ordner)

skript = os.path.abspath(sys.argv[1])
os.chdir(os.path.dirname(skript))
sys.argv = [skript] + sys.argv[2:]
sys.path.insert(0, os.path.dirname(skript))
runpy.run_path(skript, run_name="__main__")
