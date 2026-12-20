"""Springfield landmark fixtures. Tile numbers extend the existing Square sheet."""

import math
import random

import sgf_art as art
from PIL import Image, ImageDraw

# Keep the original 0..15 slots intact in existing saves.
LABELS = {
    "outfitters": (16, "Mass Bro Shop"),
    "rods": (17, "Rod Rack"),
    "lures": (18, "Tackle Stand"),
    "packs": (19, "Trail Packs"),
    "tank_left": (20, "Aquarium Left"),
    "tank_mid": (21, "Aquarium Centre"),
    "tank_right": (22, "Aquarium Right"),
    "stag": (23, "Stag Mount"),
    "timber": (24, "Timber Post"),
    "coolers": (25, "Ice Chests"),
    "till": (26, "Register"),
    "flannel": (27, "Plaid Shirts"),
    "trail": (28, "Trail Guide"),
    "mall_map": (29, "Mall Guide"),
    "flowers": (30, "Flower Trough"),
    "outdoor": (31, "Outdoor Sports"),
}
OAK, BARK, PINE = (149, 89, 43), (73, 43, 26), (25, 67, 56)
GOLD, IVORY, RED = (227, 167, 63), (241, 220, 165), (168, 50, 33)
IRON, MOSS, LAKE = (40, 43, 41), (94, 113, 58), (34, 105, 114)
TANK = ("tank_left", "tank_mid", "tank_right")


def aquarium():
    """One continuous Ozarks stream scene across the three glass panels."""
    im = Image.new("RGB", (768, 256))
    d = ImageDraw.Draw(im)
    rng = random.Random(52)
    for y in range(256):
        d.line((0, y, 768, y), art.mix((85, 194, 183), (7, 44, 55), (y / 256) ** 0.6))
    for x in range(0, 768, 4):
        for j in range(4):
            h = rng.randrange(8, 36)
            d.ellipse(
                (x - 15, 231 - h + j * 10, x + 9, 250 + j * 10),
                art.shade((104, 92, 66), rng.uniform(0.45, 1.25)),
            )
    for x in (25, 181, 223, 358, 520, 624, 730):
        for _ in range(10):
            dx = rng.randrange(-43, 44)
            d.polygon(
                [(x, 236), (x + dx, rng.randrange(76, 211)), (x + dx // 2, 182), (x + 9, 235)],
                art.shade((85, 136, 59), rng.uniform(0.45, 1.2)),
            )
    for x, y, r, direction in [
        (110, 104, 53, 1),
        (295, 58, 33, -1),
        (422, 136, 70, -1),
        (585, 86, 49, 1),
        (680, 160, 30, -1),
    ]:

        def point(a, b, x=x, y=y, direction=direction, r=r):
            return x + direction * a * r, y + b * r

        d.polygon([point(-0.65, 0), point(-1.45, -0.46), point(-1.32, 0), point(-1.45, 0.43)], MOSS)
        d.polygon([point(-0.6, -0.2), point(-0.32, -0.64), point(0.36, -0.31)], (42, 81, 55))
        d.ellipse((x - r, y - 0.39 * r, x + r, y + 0.39 * r), (202, 194, 125))
        d.pieslice((x - r, y - 0.4 * r, x + r, y + 0.39 * r), 180, 360, (100, 126, 64))
        for i in range(7):
            a, b = point(-0.8 + i * 0.18, 0)
            d.ellipse((a - 4, b - 3, a + 4, b + 3), (50, 73, 52))
        a, b = point(0.7, -0.08)
        d.ellipse((a - 4, b - 4, a + 4, b + 4), GOLD)
        d.ellipse((a - 2, b - 2, a + 2, b + 2), IRON)
        for i in range(6):
            a, b = point(1.2 + rng.random() * 0.2, -i * 0.22)
            d.ellipse((a - 2, b - 2, a + 2, b + 2), outline=(176, 227, 207))
    for _ in range(125):
        x, y = rng.randrange(768), rng.randrange(22)
        d.line((x, y, x + rng.randrange(5, 57), y), (153, 230, 206), 2)
    return im.convert("RGBA")


def face(key):
    if key in TANK:
        x = TANK.index(key) * 256
        return aquarium().crop((x, 0, x + 256, 256))
    if key in ("trail", "mall_map"):
        mall = key == "mall_map"
        img = art.panel((300, 380), IVORY, 71).convert("RGBA")
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, 300, 70), fill=(111, 40, 61) if mall else PINE)
        art.text_block(img, ["BATTERFIELD" if mall else "OZARK TRAILS"], "serif", (9, 6, 291, 64), IVORY)
        if mall:
            for x, y, w, h in [(35, 170, 165, 45), (190, 94, 47, 215), (64, 205, 44, 69)]:
                d.rectangle((x, y, x + w, y + h), (184, 109, 90))
            for i in range(6):
                d.rectangle((38 + 24 * i, 143, 57 + 24 * i, 166), LAKE)
                d.rectangle((240, 102 + 33 * i, 267, 129 + 33 * i), MOSS)
            d.ellipse((188, 167, 216, 195), fill=GOLD, outline=IRON, width=3)
        else:
            for y in range(110, 310, 22):
                d.line([(x, y + 18 * math.sin(x / 42 + y * 0.01)) for x in range(8, 292)], MOSS, 3)
            d.line([(20, 280), (80, 244), (155, 264), (195, 140), (280, 100)], LAKE, 12)
            d.line([(57, 98), (122, 145), (85, 183), (245, 275)], RED, 6)
        art.text_block(img, ["YOU ARE HERE"], "sans", (18, 318, 282, 366), BARK)
        return img
    text = {
        "outfitters": "MASS BRO",
        "outdoor": "OUTFITTERS",
        "rods": "RODS",
        "packs": "TRAIL",
        "lures": "TACKLE",
        "flannel": "FLANNEL",
    }
    if key in text:
        img = art.panel((384, 128), PINE, 93, grain=True).convert("RGBA")
        d = ImageDraw.Draw(img)
        d.rectangle((4, 4, 379, 123), outline=GOLD, width=5)
        art.text_block(img, [text[key]], "serif", (13, 9, 371, 119), IVORY, shadow=BARK)
        return img


def fixture(key, box):
    """Shared geometry for the isometric painter and Viewpoint."""

    def board(lo, hi):
        box(-0.48, -0.28, lo, 0.48, -0.18, hi, PINE, key)

    def plinth(h):
        box(-0.48, -0.33, 0, 0.48, 0.31, h, BARK)
        box(-0.49, -0.34, h, 0.49, 0.32, h + 0.06, OAK)

    if key in TANK:
        plinth(0.53)
        for z in (0.55, 1.61):
            box(-0.5, -0.35, z, 0.5, 0.33, z + 0.08, IRON)
            box(-0.5, 0.33, z + 0.02, 0.5, 0.35, z + 0.04, GOLD)
        for x in (-0.45, 0.01):
            box(x, 0.31, 0.07, x + 0.43, 0.34, 0.47, OAK)
            box(x + 0.2, 0.34, 0.36, x + 0.24, 0.37, 0.4, GOLD)
        box(-0.5, -0.32, 0.63, 0.5, 0.30, 1.61, LAKE, key)
    elif key in ("outfitters", "outdoor", "stag"):
        for i in range(12):
            box(-0.5, -0.37, i * 0.18, 0.5, -0.24, i * 0.18 + 0.175, art.shade(OAK, 0.7 + 0.07 * (i % 3)))
        if key != "stag":
            board(1.74, 2.10)
            for i in range(3):
                box(-0.43, -0.23, 0.38 + i * 0.4, 0.43, -0.15, 0.41 + i * 0.4, GOLD)
        else:
            box(-0.28, -0.22, 1.05, 0.28, -0.12, 1.85, BARK)
            box(-0.17, -0.13, 1.13, 0.17, 0.09, 1.72, OAK)
            box(-0.12, 0.06, 1.25, 0.12, 0.31, 1.53, (180, 123, 73))
            box(-0.085, 0.31, 1.35, 0.085, 0.36, 1.44, IRON)
            for side in (-1, 1):
                x = 0.13 * side
                box(x - 0.03, 0.09, 1.55, x + 0.03, 0.13, 1.61, IRON)
                for i in range(4):
                    x = side * (0.13 + 0.08 * i)
                    z = 1.67 + 0.09 * i
                    box(x - 0.055, -0.02, z, x + 0.055, 0.03, z + 0.11, IVORY)
                    if i % 2:
                        box(x - 0.022, -0.02, z, x + 0.022, 0.03, z + 0.24, IVORY)
    elif key == "timber":
        box(-0.17, -0.17, 0, 0.17, 0.17, 2.41, OAK)
        for z in (0.05, 0.35, 2.06, 2.31):
            box(-0.2, -0.2, z, 0.2, 0.2, z + 0.07, IRON)
        box(-0.11, 0.17, 1.62, 0.11, 0.36, 1.92, (255, 202, 105))
        for z in (1.58, 1.92):
            box(-0.15, 0.16, z, 0.15, 0.39, z + 0.05, BARK)
    elif key in ("trail", "mall_map"):
        for x in (-0.44, 0.37):
            box(x, -0.12, 0, x + 0.07, 0.06, 1.86, BARK)
        box(-0.46, -0.11, 0.59, 0.46, 0.08, 1.8, OAK, key)
        box(-0.5, -0.17, 1.82, 0.5, 0.14, 1.92, PINE)
    elif key == "till":
        plinth(0.86)
        box(-0.31, -0.14, 0.92, 0.26, 0.22, 1.08, (185, 175, 146))
        box(-0.31, -0.16, 1.08, 0.26, 0.01, 1.26, IRON)
        box(-0.24, 0.015, 1.14, 0.11, 0.03, 1.21, (108, 190, 140))
        for i in range(6):
            x = -0.24 + i * 0.074
            box(x, 0.06, 1.08, x + 0.05, 0.17, 1.1, IVORY)
    elif key == "coolers":
        for i, c in enumerate((RED, LAKE, PINE)):
            w = 0.46 - i * 0.06
            z = i * 0.4
            box(-w, -0.25, z, w, 0.25, z + 0.32, c)
            box(-w, -0.27, z + 0.32, w, 0.27, z + 0.4, (224, 225, 208))
            box(-0.07, 0.25, z + 0.23, 0.07, 0.29, z + 0.36, IRON)
    elif key == "flowers":
        plinth(0.36)
        for i in range(15):
            x, y, z = (i % 5 - 2) * 0.17, (i // 5 - 1) * 0.18, 0.53 + 0.08 * math.sin(i * 8)
            box(x - 0.09, y - 0.09, 0.41, x + 0.09, y + 0.09, z + 0.08, MOSS if i % 2 else PINE)
            box(x - 0.05, y - 0.05, z + 0.07, x + 0.05, y + 0.05, z + 0.16, (GOLD, RED, IVORY)[i % 3])
    else:
        plinth(0.12)
        box(-0.47, -0.32, 0.17, 0.47, -0.28, 1.78, BARK)
        board(1.7, 1.99)
        palette = (RED, MOSS, LAKE, GOLD, (136, 60, 46))
        if key == "rods":
            for i in range(7):
                x = -0.39 + i * 0.13
                box(x - 0.016, -0.03, 0.18, x + 0.016, 0.01, 1.62 + 0.04 * (i % 3), IRON)
                box(x - 0.027, -0.04, 0.18, x + 0.027, 0.03, 0.55, OAK)
                box(x - 0.045, 0.03, 0.47, x + 0.045, 0.12, 0.58, palette[i % 5])
            for z in (0.29, 1.28):
                box(-0.47, 0.02, z, 0.47, 0.07, z + 0.055, OAK)
        else:
            rows, cols = {"lures": (5, 6), "packs": (2, 2), "flannel": (3, 3)}[key]
            for j in range(rows):
                z = 0.2 + j * 1.48 / rows
                box(-0.48, -0.28, z - 0.03, 0.48, 0.24, z, OAK)
                for i in range(cols):
                    x, w, h = -0.45 + i * 0.9 / cols, 0.82 / cols, 1.22 / rows
                    c = palette[(i + j * 2) % 5]
                    box(x, -0.18, z, x + w, 0.18, z + h, c)
                    if key == "packs":
                        box(x + 0.04, 0.18, z + 0.06, x + w - 0.04, 0.26, z + 0.32, art.shade(c, 0.75))
                    if key == "flannel":
                        for k in range(3):
                            box(x + 0.04 + k * 0.08, 0.18, z, x + 0.06 + k * 0.08, 0.19, z + h, BARK)
                    box(x, 0.19, z + h * 0.75, x + w, 0.20, z + h * 0.86, IVORY)
