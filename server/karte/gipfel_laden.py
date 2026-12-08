"""Gipfel und Orte mit genauen Koordinaten (swisstopo SearchServer, Gazetteer). Ergebnis: karte/namen.json.
Jeder Treffer muss Art, Kanton und Entfernung (< 140 km von Kriens) erfüllen, sonst wird er verworfen."""
import json, math, os, re, time, urllib.parse, urllib.request
HIER = os.path.dirname(os.path.abspath(__file__))
LAT0, LON0 = 47.033, 8.283
GIPFEL = [("Tomlishorn", "Pilatus", "LU|OW|NW"), ("Rigi Kulm", "Rigi", "SZ"), ("Titlis", "Titlis", "BE|OW"),
          ("Stanserhorn", "Stanserhorn", "NW|OW"), ("Napf", "Napf", "LU|BE"), ("Uri Rotstock", "Uri Rotstock", "UR|NW"),
          ("Brienzer Rothorn", "Brienzer Rothorn", "BE|LU|OW"), ("Grosser Mythen", "Grosser Mythen", "SZ"),
          ("Vrenelisgärtli", "Glärnisch", "GL"), ("Tödi", "Tödi", "GL|GR"), ("Jungfrau", "Jungfrau", "BE|VS"),
          ("Eiger", "Eiger", "BE"), ("Mönch", "Mönch", "BE|VS"), ("Finsteraarhorn", "Finsteraarhorn", "BE|VS"),
          ("Schreckhorn", "Schreckhorn", "BE"), ("Wetterhorn", "Wetterhorn", "BE"), ("Sustenhorn", "Sustenhorn", "BE|UR"),
          ("Dammastock", "Dammastock", "BE|UR|VS"), ("Oberalpstock", "Oberalpstock", "UR|GR"), ("Clariden", "Clariden", "GL|UR"),
          ("Schibengütsch", "Schrattenfluh", "LU"), ("Hohgant", "Hohgant", "BE"), ("Säntis", "Säntis", "AI|AR|SG"),
          ("Gross Windgällen", "Windgällen", "UR"), ("Bristen", "Bristen", "UR"), ("Fronalpstock", "Fronalpstock", "GL"),
          ("Hochstollen", "Hochstollen", "OW|BE"), ("Blüemlisalphorn", "Blüemlisalp", "BE"), ("Niesen", "Niesen", "BE"),
          ("Stockhorn", "Stockhorn", "BE"), ("Chasseral", "Chasseral", "BE"), ("Hasenmatt", "Weissenstein", "SO"),
          ("Gross Spannort", "Spannort", "UR|OW"), ("Chaiserstock", "Chaiserstock", "SZ|UR"), ("Ortstock", "Ortstock", "GL|UR"),
          ("Wildspitz", "Rossberg", "SZ|ZG"), ("Grosser Aubrig", "Grosser Aubrig", "SZ"), ("Schwarzhorn", "Schwarzhorn", "BE"),
          ("Schwalmis", "Schwalmis", "NW|UR"), ("Huetstock", "Huetstock", "OW|NW"), ("Glärnisch", "Glärnisch", "GL")]
ORTE = [("Luzern", "LU", 1), ("Zürich", "ZH", 1), ("Bern", "BE", 1), ("Zug", "ZG", 2), ("Sursee", "LU", 2),
        ("Sarnen", "OW", 2), ("Stans", "NW", 2), ("Schwyz", "SZ", 2), ("Altdorf", "UR", 2), ("Engelberg", "OW", 3),
        ("Willisau", "LU", 3), ("Aarau", "AG", 2), ("Meiringen", "BE", 3), ("Olten", "SO", 2), ("Baden", "AG", 3),
        ("Langnau im Emmental", "BE", 3), ("Interlaken", "BE", 2), ("Wohlen", "AG", 3), ("Thun", "BE", 2),
        ("Solothurn", "SO", 2), ("Brugg", "AG", 3), ("Lenzburg", "AG", 3), ("Einsiedeln", "SZ", 3), ("Glarus", "GL", 2),
        ("Brienz", "BE", 3), ("Andermatt", "UR", 3), ("Burgdorf", "BE", 3), ("Langenthal", "BE", 3), ("Zofingen", "AG", 3),
        ("Rapperswil", "SG", 3), ("Winterthur", "ZH", 2), ("Basel", "BS", 1), ("Biel/Bienne", "BE", 2), ("Frutigen", "BE", 3),
        ("Wolhusen", "LU", 3), ("Beromünster", "LU", 3), ("Hochdorf", "LU", 3), ("Küssnacht", "SZ", 3), ("Brunnen", "SZ", 3),
        ("Flüelen", "UR", 3), ("Wädenswil", "ZH", 3), ("Schaffhausen", "SH", 2), ("Liestal", "BL", 3), ("Grindelwald", "BE", 3),
        ("Emmen", "LU", 3), ("Alpnach", "OW", 3), ("Buochs", "NW", 3), ("Meggen", "LU", 3), ("Horw", "LU", 3)]
UA = {"User-Agent": "epaper-display/0.1"}


def km(la, lo):
    return math.hypot((la - LAT0) * 111.2, (lo - LON0) * 111.2 * math.cos(math.radians(LAT0)))


def suchen(q, kantone, gipfel):
    url = "https://api3.geo.admin.ch/rest/services/api/SearchServer?" + urllib.parse.urlencode(
        {"searchText": q, "type": "locations", "origins": "gazetteer", "limit": 30})
    r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30))["results"]
    for x in r:
        a = x["attrs"]
        lab = a["label"]
        art = re.sub("<[^>]+>", "", (re.search(r"<i>(.*?)</i>", lab) or [None, ""])[1]).lower()
        name = re.sub("<[^>]+>", "", (re.search(r"<b>(.*?)</b>", lab) or [None, ""])[1])
        kt = re.search(r"\(([A-Z]{2})\)", lab)
        if not kt or not re.fullmatch(kantone, kt.group(1)) or km(a["lat"], a["lon"]) > 140:
            continue
        if gipfel and "gipfel" not in art:
            continue
        if not gipfel and art not in ("", "ort", "stadt", "gemeinde"):
            continue
        if name.split("|")[0].split(" ")[0].lower() != q.split(" ")[0].split("/")[0].lower():
            continue
        return {"lat": round(a["lat"], 5), "lon": round(a["lon"], 5), "quelle": name}
    return None


out = {"gipfel": [], "orte": []}
for q, anzeige, kt in GIPFEL:
    g = suchen(q, kt, True)
    print("G", q, g, flush=True)
    if g:
        out["gipfel"].append({"name": anzeige, **g})
    time.sleep(0.15)
for q, kt, stufe in ORTE:
    g = suchen(q, kt, False)
    print("O", q, g, flush=True)
    if g:
        out["orte"].append({"name": q.split(" im ")[0].split("/")[0], "stufe": stufe, **g})
    time.sleep(0.15)
json.dump(out, open(os.path.join(HIER, "namen.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(out["gipfel"]), "Gipfel,", len(out["orte"]), "Orte")
