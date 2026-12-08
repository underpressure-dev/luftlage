"""Nachschlagetabellen für die Anzeige.

Nur Einträge, die sicher stimmen. Fehlt ein Eintrag, zeigt die Seite den
ICAO-Code statt eines geratenen Namens. Erweitern nach Bedarf.
"""
import re

# ICAO-Typcode -> Klartext
TYPES = {
    "BALL": "Heissluftballon", "GLID": "Segelflugzeug",
    "A319": "Airbus A319", "A320": "Airbus A320", "A321": "Airbus A321",
    "A19N": "Airbus A319neo", "A20N": "Airbus A320neo", "A21N": "Airbus A321neo",
    "A332": "Airbus A330-200", "A333": "Airbus A330-300", "A339": "Airbus A330-900",
    "A343": "Airbus A340-300", "A359": "Airbus A350-900", "A35K": "Airbus A350-1000",
    "A388": "Airbus A380-800", "BCS1": "Airbus A220-100", "BCS3": "Airbus A220-300",
    "B737": "Boeing 737-700", "B738": "Boeing 737-800", "B739": "Boeing 737-900",
    "B38M": "Boeing 737 MAX 8", "B39M": "Boeing 737 MAX 9",
    "B744": "Boeing 747-400", "B748": "Boeing 747-8", "B752": "Boeing 757-200",
    "B763": "Boeing 767-300", "B772": "Boeing 777-200", "B77W": "Boeing 777-300ER",
    "B788": "Boeing 787-8", "B789": "Boeing 787-9", "B78X": "Boeing 787-10",
    "E190": "Embraer E190", "E195": "Embraer E195", "E290": "Embraer E190-E2", "E295": "Embraer E195-E2",
    "CRJ9": "Bombardier CRJ900", "DH8D": "De Havilland Dash 8-400", "AT76": "ATR 72-600",
    "PC12": "Pilatus PC-12", "PC24": "Pilatus PC-24", "PC21": "Pilatus PC-21",
    "PC7": "Pilatus PC-7", "PC6T": "Pilatus PC-6 Turbo Porter", "DA42": "Diamond DA42",
    "EC45": "Airbus H145", "EC35": "Airbus H135", "EC30": "Airbus H130", "AS32": "Airbus AS332 Super Puma",
    "C172": "Cessna 172", "C182": "Cessna 182", "P28A": "Piper PA-28",
    "F18H": "Boeing F/A-18 Hornet", "F5": "Northrop F-5 Tiger", "F35": "Lockheed Martin F-35",
}

# ICAO-Funkrufzeichen-Präfix -> Fluggesellschaft
AIRLINES = {
    "SWR": "Swiss", "EDW": "Edelweiss Air", "EZS": "easyJet Switzerland", "EZY": "easyJet",
    "EJU": "easyJet Europe", "DLH": "Lufthansa", "AUA": "Austrian Airlines", "OCN": "Discover Airlines",
    "EWG": "Eurowings", "CFG": "Condor", "UAE": "Emirates", "QTR": "Qatar Airways", "ETD": "Etihad",
    "THY": "Turkish Airlines", "PGT": "Pegasus", "BAW": "British Airways", "AFR": "Air France",
    "KLM": "KLM", "IBE": "Iberia", "VLG": "Vueling", "RYR": "Ryanair", "WZZ": "Wizz Air",
    "SAS": "SAS", "FIN": "Finnair", "TAP": "TAP Air Portugal", "ITY": "ITA Airways",
    "LOT": "LOT Polish Airlines", "AEE": "Aegean Airlines", "ELY": "El Al", "SIA": "Singapore Airlines",
    "CPA": "Cathay Pacific", "UAL": "United Airlines", "DAL": "Delta Air Lines", "AAL": "American Airlines",
    "ACA": "Air Canada", "FDX": "FedEx", "UPS": "UPS", "BCS": "European Air Transport (DHL)",
    "REGA": "Rega", "CHX": "Luftrettung Christoph",
}

# Schweizer Militärkennzeichen: Buchstabe, Bindestrich, Zahl (J-5011, A-101, T-312, V-612)
_CH_MIL_REG = re.compile(r"^[AJTV]-\d{3,4}$")


def type_name(code: str) -> str:
    return TYPES.get((code or "").upper(), code or "Typ unbekannt")


def airline(callsign: str) -> str:
    cs = (callsign or "").upper()
    if cs.startswith("REGA"):
        return "Rega"
    if cs.startswith("CHRISTOPH"):
        return "Luftrettung Christoph"
    m = re.match(r"^([A-Z]{3})\d", cs)
    return AIRLINES.get(m.group(1), "") if m else ""


def is_swiss_military_reg(reg: str) -> bool:
    return bool(_CH_MIL_REG.match((reg or "").upper()))


# Flugplätze für die Karte. Koordinaten gerundet (etwa 100 m), aus öffentlichen
# Quellen; vor Verwendung in etwas anderem als dieser Karte im AIP nachprüfen.
AIRFIELDS = [
    ("LSME", "Emmen", 47.092, 8.305),
    ("LSMA", "Alpnach", 46.944, 8.284),
    ("LSZC", "Buochs", 46.974, 8.397),
    ("LSZH", "Zürich", 47.465, 8.549),
]


def compass(bearing: float) -> str:
    return ["N", "NO", "O", "SO", "S", "SW", "W", "NW"][int((bearing + 22.5) % 360 // 45)]


def thousands(n) -> str:
    return f"{int(round(n)):,}".replace(",", "'")
