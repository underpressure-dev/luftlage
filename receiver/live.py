"""Dauerempfang mit dem RTL-SDR: schreibt laufend aircraft.json (dump1090-Format).

Aufruf:  python live.py [Zieldatei]
Der Server liest die Datei mit adsb_source "mix" oder "local"
(adsb_local_url = file:///L:/epaper-display/receiver/aircraft.json).
Fällt der Stick aus, versucht es das Skript nach 10 s erneut.
"""
import json, os, sys, time

from modes import Tracker, detect
from rtl import RtlSdr, magnitude

ZIEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "aircraft.json")
INTERVALL = 2.0     # Sekunden zwischen zwei Dateien
MAX_ALTER = 60      # Flugzeuge, die so lange stumm sind, fallen weg


def schreiben(tr: Tracker) -> int:
    data = tr.aircraft_json(max_age=MAX_ALTER)
    tmp = ZIEL + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    for versuch in range(10):   # nie eine halbe Datei für den Server; Windows sperrt kurz, solange er liest
        try:
            os.replace(tmp, ZIEL)
            break
        except PermissionError:
            time.sleep(0.05)
    return len(data["aircraft"])


def lauf(tr: Tracker) -> None:
    sdr = RtlSdr()
    try:
        gain = max(sdr.gains())
        sdr.setup(100_000_000, 2_000_000, gain)   # PLL rastet danach zuverlässig auf 1090 MHz ein
        sdr.read(262144)
        sdr.setup(1_090_000_000, 2_000_000, gain)
        print(f"Empfang läuft, Verstärkung {gain / 10} dB, Datei {ZIEL}", flush=True)
        naechste = 0.0
        while True:
            for m, lv in detect(magnitude(sdr.read(2 * 262144)), with_level=True):
                tr.feed(m, lv)
            if time.time() >= naechste:
                n = schreiben(tr)
                naechste = time.time() + INTERVALL
                print(f"\r{time.strftime('%H:%M:%S')}  {n:3d} Flugzeuge  {tr.msgs} Meldungen", end="", flush=True)
    finally:
        sdr.close()


def main():
    tr = Tracker()
    while True:
        try:
            lauf(tr)
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"\nEmpfänger-Fehler: {e}, neuer Versuch in 10 s", flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
