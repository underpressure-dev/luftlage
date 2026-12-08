"""ADS-B mit dem RTL-SDR mitschneiden und als aircraft.json (dump1090-Format) speichern.

Aufruf:  python capture.py [Sekunden]   -> aircraft.json und eine Auswertung
"""
import json, math, sys, time

import numpy as np

from modes import Tracker, detect
from rtl import RtlSdr, magnitude

DAUER = float(sys.argv[1]) if len(sys.argv) > 1 else 60
STANDORT = (47.0, 8.25)        # Region Luzern, auf rund 20 km gerundet


def main():
    sdr = RtlSdr()
    gain = max(sdr.gains())
    sdr.setup(100_000_000, 2_000_000, gain)      # erst tiefer abstimmen: PLL rastet danach zuverlässig auf 1090 MHz ein
    sdr.read(262144)
    sdr.setup(1_090_000_000, 2_000_000, gain)
    tr = Tracker()
    t0, gelesen = time.time(), 0
    try:
        while time.time() - t0 < DAUER:
            mag = magnitude(sdr.read(2 * 262144))
            gelesen += len(mag)
            for m in detect(mag):
                tr.feed(m)
    finally:
        sdr.close()
    data = tr.aircraft_json(max_age=DAUER + 5)
    json.dump(data, open("aircraft.json", "w"), indent=1)

    print(f"{DAUER:.0f} s, {gelesen / (time.time() - t0) / 1e6:.2f} MS/s verarbeitet, {tr.msgs} Meldungen, Verstärkung {gain/10} dB")
    weit = []
    for a in sorted(data["aircraft"], key=lambda a: -a["messages"]):
        dist = ""
        if "lat" in a:
            p1, p2 = math.radians(STANDORT[0]), math.radians(a["lat"])
            d = 6371 * math.acos(min(1, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2)
                                   * math.cos(math.radians(a["lon"] - STANDORT[1]))))
            weit.append(d)
            dist = f"{d:5.1f} km"
        print(f"  {a['hex']} {a.get('flight', ''):8s} {str(a.get('alt_baro', '')):>6s} ft "
              f"{a['messages']:4d} Meld. {dist:>9s} {'nur Mode S' if a['mode_s_only'] else 'ADS-B'}")
    if weit:
        print(f"Weiteste Position: {max(weit):.0f} km, Flugzeuge mit Position: {len(weit)}")


if __name__ == "__main__":
    main()
