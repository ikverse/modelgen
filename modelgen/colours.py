"""Colour codes in plain words: name_hex("wears #1f3a8a, should be #c0392b") gives
"wears dark blue, should be red". The page's plain review and checklist use it; what other programs
read (the /v1 API) keeps the codes.
"""

import re

HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

# a short list of everyday names, each at a typical sRGB value; a code takes the nearest one
NAMES = {
    "black": (0, 0, 0), "dark grey": (64, 64, 64), "grey": (128, 128, 128), "light grey": (200, 200, 200),
    "white": (255, 255, 255), "off-white": (240, 234, 214), "cream": (255, 248, 220),
    "red": (200, 30, 30), "dark red": (120, 15, 20), "pink": (240, 150, 180), "rose": (220, 80, 120),
    "orange": (240, 130, 20), "brown": (120, 70, 30), "dark brown": (70, 40, 20), "tan": (200, 160, 110),
    "beige": (220, 200, 160), "yellow": (240, 210, 30), "gold": (200, 160, 50), "olive": (120, 120, 40),
    "green": (40, 150, 60), "dark green": (25, 80, 40), "light green": (150, 220, 130), "lime": (170, 220, 50),
    "teal": (20, 128, 128), "turquoise": (60, 200, 190), "light blue": (140, 190, 240), "sky blue": (90, 170, 230),
    "blue": (30, 80, 200), "dark blue": (20, 40, 110), "navy": (15, 25, 70), "purple": (120, 50, 160),
    "violet": (160, 110, 210), "lilac": (200, 170, 220), "magenta": (200, 40, 160), "silver": (180, 184, 190),
    "steel grey": (110, 118, 128), "charcoal": (45, 48, 52),
}


def _rgb(code):
    code = code.lstrip("#")
    if len(code) == 3:
        code = "".join(c * 2 for c in code)
    return tuple(int(code[i:i + 2], 16) for i in (0, 2, 4))


def colour_name(code):
    """The nearest everyday name for one colour code ('#2f5d3a' → 'dark green')."""
    r, g, b = _rgb(code)
    # weighted distance: closer to how different two colours look than plain RGB distance
    def dist(c):
        mean = (r + c[0]) / 2
        return (2 + mean / 256) * (r - c[0]) ** 2 + 4 * (g - c[1]) ** 2 + (2 + (255 - mean) / 256) * (b - c[2]) ** 2
    return min(NAMES, key=lambda n: dist(NAMES[n]))


def name_hex(text):
    """The text with every colour code in it replaced by a colour name."""
    if not text:
        return text
    text = str(text)
    named = {}  # code → words; two different codes with the same name are told apart ("a redder dark brown")
    for code in dict.fromkeys(c.lower() for c in HEX.findall(text)):
        name = colour_name(code)
        first = next((c for c, n in named.items() if n == name), None)
        named[code] = name if first is None else f"{_compared(code, first)} {name}"
    return HEX.sub(lambda m: named[m.group(0).lower()], text)


def _compared(code, other):
    """How a colour differs from another one with the same name, in one word."""
    (r, g, b), (r2, g2, b2) = _rgb(code), _rgb(other)
    light = (r + g + b - r2 - g2 - b2) / 3
    red = (r - (g + b) / 2) - (r2 - (g2 + b2) / 2)
    blue = (b - (r + g) / 2) - (b2 - (r2 + g2) / 2)
    word, size = max([("lighter" if light > 0 else "darker", abs(light)),
                      ("redder" if red > 0 else "less red", abs(red)),
                      ("bluer" if blue > 0 else "warmer", abs(blue))], key=lambda w: w[1])
    return word if size >= 3 else "almost the same"
