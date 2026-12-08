"""Zeichenhilfen für 800x480-Bilder in Schwarz-Weiss (E-Paper).

Gezeichnet wird direkt im 1-Bit-Modus von Pillow: keine Kantenglättung,
damit Schrift und Linien auf dem Display scharf bleiben.
"""
from __future__ import annotations

import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

W, H = 800, 480
BLACK, WHITE = 0, 1

# Windows-Schriften für den Anfang. Für den Betrieb auf NAS oder Pi wird
# eine frei lizenzierte Schrift ins Projekt gelegt (offen, siehe README).
_FONT_DIRS = [os.path.join(os.path.dirname(__file__), "fonts"), r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu"]
_FONTS = {
    "regular": ["Barlow-Regular.ttf", "bahnschrift.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
    "bold": ["Barlow-SemiBold.ttf", "segoeuib.ttf", "bahnschrift.ttf", "DejaVuSans-Bold.ttf"],
    "mono": ["consola.ttf", "DejaVuSansMono.ttf"],
}


@lru_cache(maxsize=64)
def font(size: int, kind: str = "regular") -> ImageFont.FreeTypeFont:
    for name in _FONTS[kind]:
        for d in _FONT_DIRS:
            p = os.path.join(d, name)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("1", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # keine Kantenglättung
    return img, d


def text_w(d: ImageDraw.ImageDraw, s: str, f) -> int:
    l, _, r, _ = d.textbbox((0, 0), s, font=f)
    return r - l


def header(d: ImageDraw.ImageDraw, title: str, right: str = "") -> int:
    """Kopfzeile mit Titel links, Info rechts. Gibt die y-Position darunter zurück."""
    f = font(26, "bold")
    d.text((16, 10), title, font=f, fill=BLACK)
    if right:
        fr = font(20)
        d.text((W - 16 - text_w(d, right, fr), 15), right, font=fr, fill=BLACK)
    d.line((16, 46, W - 16, 46), fill=BLACK, width=2)
    return 54


def footer(d: ImageDraw.ImageDraw, s: str) -> None:
    f = font(14)
    d.text((16, H - 20), s, font=f, fill=BLACK)


def dashed_circle(d, cx, cy, r, dash_deg=4, gap_deg=6):
    a = 0
    while a < 360:
        d.arc((cx - r, cy - r, cx + r, cy + r), a, min(a + dash_deg, 360), fill=BLACK)
        a += dash_deg + gap_deg


def to_1bpp(img: Image.Image, black_is_one: bool = False) -> bytes:
    """Rohdaten für das Display: 800x480, 1 Bit pro Punkt, zeilenweise, MSB zuerst.

    Standard: Bit 1 = weiss, Bit 0 = schwarz. Mit black_is_one umgekehrt.
    Welche Polarität die Firmware braucht, wird beim ersten Test festgelegt.
    """
    data = img.convert("1").tobytes()  # Pillow: 1 = weiss, MSB zuerst
    if black_is_one:
        data = bytes(b ^ 0xFF for b in data)
    return data
