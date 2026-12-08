"""Leser für AC3D-Dateien (.ac, Textformat, wie sie FlightGear verwendet).

Liefert Flächen als Liste von numpy-Arrays (k, 3) mit Objektname und Materialeigenschaften.
Die Datei wird nur als Zahlen und Namen gelesen, nichts darin wird ausgeführt."""
from __future__ import annotations

import re

import numpy as np


def lesen(pfad: str):
    with open(pfad, encoding="latin-1") as f:
        zeilen = [z for z in f.read().splitlines() if z.strip()]   # manche Dateien haben leere Zeilen mitten in Listen
    mats = []
    i = 0
    n = len(zeilen)
    tris, namen, matid = [], [], []

    def objekt(i, R, T, pfadname):
        # erwartet Zeile "OBJECT ..."
        i += 1
        name, loc, rot, verts = "", np.zeros(3), np.eye(3), None
        kinder = 0
        flaechen = []
        while i < n:
            z = zeilen[i].strip()
            if not z:
                i += 1
                continue
            k = z.split(None, 1)[0]
            if k == "data":                    # Freitext (eine Zeile), nicht als Schlüsselwort lesen
                i += 2 if int(z.split()[1]) > 0 else 1
                continue
            if k == "name":
                name = z[5:].strip().strip('"')
            elif k == "loc":
                loc = np.array([float(v) for v in z.split()[1:4]])
            elif k == "rot":
                rot = np.array([float(v) for v in z.split()[1:10]]).reshape(3, 3)
            elif k == "numvert":
                nv = int(z.split()[1])
                verts = np.array([[float(v) for v in zeilen[i + 1 + j].split()[:3]] for j in range(nv)]) if nv else np.zeros((0, 3))
                i += nv
            elif k == "numsurf":
                ns = int(z.split()[1])
                i += 1
                for _ in range(ns):
                    typ, mat, refs = 0, 0, []
                    while i < n:
                        z2 = zeilen[i].strip()
                        k2 = z2.split(None, 1)[0] if z2 else ""
                        if k2 == "SURF":
                            typ = int(z2.split()[1], 16) & 0xF
                        elif k2 == "mat":
                            mat = int(z2.split()[1])
                        elif k2 == "refs":
                            nr = int(z2.split()[1])
                            refs = [int(zeilen[i + 1 + j].split()[0]) for j in range(nr) if i + 1 + j < n]
                            i += nr + 1
                            break
                        i += 1
                    flaechen.append((typ, mat, refs))
                continue
            elif k == "kids":
                kinder = int(z.split()[1])
                i += 1
                break
            i += 1
        # Weltlage dieses Objekts
        R2 = R @ rot.T if False else rot @ R   # Rotation selten benutzt; Reihenfolge wie AC3D: erst eigene, dann Eltern
        T2 = T + loc @ R
        voll = (pfadname + "/" + name).lower()
        if verts is not None and len(verts):
            W = verts @ R2 + T2
            for typ, mat, refs in flaechen:
                if typ != 0 or len(refs) < 3 or max(refs) >= len(W):
                    continue
                tris.append(W[refs])          # ganze Fläche (auch konkav), nicht in Dreiecke zerlegt
                namen.append(voll)
                matid.append(mat)
        for _ in range(kinder):
            while i < n and not zeilen[i].startswith("OBJECT"):
                i += 1
            i = objekt(i, R2, T2, voll)
        return i

    while i < n:
        z = zeilen[i]
        if z.startswith("MATERIAL"):
            m = re.search(r'rgb\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+([\d.eE+-]+).*trans\s+([\d.eE+-]+)', z)
            nm = re.match(r'MATERIAL\s+"([^"]*)"', z)
            mats.append({"name": nm.group(1) if nm else "", "rgb": tuple(float(v) for v in m.groups()[:3]) if m else (0.8, 0.8, 0.8),
                         "trans": float(m.group(4)) if m else 0.0})
            i += 1
        elif z.startswith("OBJECT"):
            i = objekt(i, np.eye(3), np.zeros(3), "")
        else:
            i += 1
    return tris, namen, np.array(matid, int), mats
