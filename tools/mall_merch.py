"""Batterfield retail art. Slot numbers persist in map saves and model bindings."""

import random

import sgf_art as art
from PIL import Image, ImageDraw

INK = (31, 35, 49)
MILK = (251, 238, 205)
BRASS = (223, 172, 86)
WOOD = (135, 77, 50)
STEEL = (116, 130, 142)
PAPER = (255, 249, 230)
RED = (193, 49, 56)
BLUE = (43, 93, 164)
MINT = (49, 159, 147)
PINK = (218, 95, 141)
ORANGE = (242, 115, 35)
BERRY = (124, 43, 81)
GRAPE = (92, 65, 151)
SUN = (254, 202, 60)
PALETTE = (RED, BLUE, SUN, MINT, PINK, ORANGE, GRAPE, INK, MILK)
# Department, house colour, accent, campaign and subtitle.
THEMES = {
    "play": (BLUE, SUN, "TOY BOX", "LET'S PLAY!"),
    "denim": ((34, 62, 87), (210, 127, 84), "DENIM", "FALL COLLECTION"),
    "sneaker": ((20, 47, 51), (142, 211, 106), "STRIDE", "RUN THE OZARKS"),
    "sound": ((54, 39, 83), PINK, "STEREO", "NEW RELEASES"),
    "electric": (INK, (40, 201, 197), "HI-FI", "SIGHT AND SOUND"),
    "read": ((25, 84, 76), BRASS, "CHAPTERS", "STAFF PICKS"),
    "sweet": (BERRY, (255, 174, 150), "SUGAR", "BY THE POUND"),
    "fine": ((32, 47, 69), BRASS, "AURELIA", "FINE JEWELRY"),
    "beauty": ((135, 57, 80), (255, 187, 159), "PETAL", "FRAGRANCES"),
    "home": ((92, 102, 59), (236, 188, 106), "AT HOME", "KITCHEN AND BATH"),
    "outdoor": ((19, 81, 68), ORANGE, "TRAIL", "SPORTING GOODS"),
    "gift": ((126, 50, 36), SUN, "OZARKS", "GIFTS AND CARDS"),
    "filmclub": ((36, 62, 118), ORANGE, "MOVIES", "FRIDAY PREMIERES"),
    "work": ((58, 66, 73), SUN, "SUPPLY", "TOOLS AND PARTS"),
    "pet": ((57, 107, 145), SUN, "PAWS", "PET SUPPLIES"),
    "pulp": ((148, 33, 43), SUN, "KAPOW!", "COMICS AND CARDS"),
}
LABELS = {}
for i, t in enumerate(THEMES):
    for j, kind in enumerate(("north", "west", "posterN", "posterW", "isle", "table")):
        LABELS[f"{t}_{kind}"] = (105 + i * 6 + j, THEMES[t][2].title() + " " + kind)
OTHER = (
    "rail",
    "folds",
    "model",
    "plush",
    "racer",
    "boombox",
    "crt",
    "towers",
    "boots",
    "turntable",
    "paperbacks",
    "gum",
    "parcels",
    "bagstand",
    "wrapping",
    "cashwrap",
    "striplight",
    "diffuser",
    "tracklight",
    "pendant",
    "vent",
    "coveN",
    "coveW",
)
LABELS.update({key: (201 + i, key.title()) for i, key in enumerate(OTHER)})
for i, t in enumerate(THEMES):
    for j, part in enumerate(("bandN", "bandW", "adN", "adW")):
        LABELS[t + "_" + part] = (224 + i * 4 + j, THEMES[t][2].title() + " fascia")
UPPER = {k for k in LABELS if "_band" in k or "_ad" in k}
OVERHEAD = set(OTHER[16:])
PASSABLE = OVERHEAD | UPPER | {key for key in LABELS if "_poster" in key}


def face(key):
    if key in OTHER:
        return None
    t, kind = key.split("_")
    base, accent, title, sub = THEMES[t]
    if kind.startswith("band"):
        return None
    if kind.startswith("ad"):
        img = Image.new("RGBA", (288, 402), base)
        d = ImageDraw.Draw(img)
        d.rectangle((7, 7, 280, 394), outline=accent, width=6)
        for j in range(4):
            y = 23 + j * 14
            d.polygon([(20, y), (268, y + 31), (268, y + 39), (20, y + 8)], accent)
        art.text_block(img, [title], "black", (22, 110, 266, 158), MILK)
        d.rectangle((20, 174, 268, 297), fill=accent)
        art.text_block(img, ["SALE"], "impact", (26, 183, 262, 286), base)
        art.text_block(img, ["25% OFF"], "black", (23, 311, 265, 373), MILK)
        return img
    rng = random.Random(t)
    if kind.startswith("poster"):
        img = Image.new("RGBA", (300, 464), base)
        d = ImageDraw.Draw(img)
        d.rectangle((7, 7, 292, 456), outline=accent, width=5)
        d.rectangle((17, 17, 282, 92), fill=accent)
        art.text_block(img, [title], "black", (23, 23, 276, 86), base)
        # Screen printed geometric campaign posters.
        for i in range(5):
            d.polygon(
                [(18, 233 + i * 24), (282, 108 + i * 24), (282, 119 + i * 24), (18, 244 + i * 24)],
                fill=art.shade(accent, 0.68),
            )
        d.ellipse((49, 139, 251, 341), fill=accent)
        if t in ("sound", "filmclub", "electric"):
            d.ellipse((63, 153, 237, 327), INK)
            for i in range(6):
                d.ellipse((72 + i * 5, 162 + i * 5, 228 - i * 5, 318 - i * 5), outline=STEEL, width=2)
            d.ellipse((120, 210, 180, 270), RED)
            d.ellipse((145, 235, 155, 245), MILK)
        elif t in ("play", "pet", "gift", "sweet"):
            for x in (95, 205):
                d.ellipse((x - 29, 160, x + 29, 218), WOOD)
            d.ellipse((79, 184, 221, 306), WOOD)
            d.ellipse((111, 232, 189, 294), MILK)
            for x in (123, 177):
                d.ellipse((x - 7, 217, x + 7, 232), INK)
            d.ellipse((137, 240, 163, 258), INK)
        elif t in ("denim", "sneaker", "outdoor"):
            d.polygon([(21, 313), (112, 176), (151, 225), (190, 155), (279, 313)], base)
            d.polygon([(77, 229), (112, 176), (140, 211), (112, 201), (108, 218)], MILK)
            d.polygon([(149, 230), (190, 155), (229, 224), (193, 200), (181, 214), (177, 200)], MILK)
            for x in (55, 86, 215, 244):
                d.polygon([(x - 23, 331), (x, 245), (x + 23, 331)], INK)
        elif t in ("read", "pulp"):
            for i, col in enumerate((RED, BLUE, INK, MINT)):
                y = 285 - i * 39
                x = 65 + 10 * (i % 2)
                d.rectangle((x, y, x + 158, y + 36), col)
                d.rectangle((x + 13, y + 6, x + 153, y + 30), MILK)
        else:
            d.polygon([(62, 215), (104, 175), (196, 175), (238, 215), (150, 315)], PAPER)
            for x in (62, 119, 181, 238):
                d.line((x, 215, 150, 315), base, 5)
            d.line((62, 215, 238, 215), base, 5)
            d.line((119, 215, 150, 175, 181, 215), base, 5)
        art.text_block(img, [sub], "black", (18, 359, 282, 404), MILK)
        art.text_block(img, ["BATTERFIELD  /  93"], "sans", (26, 418, 274, 442), accent)
        return img
    # Shelf faces include individual packaging, spines, price tickets and shadow gaps.
    rows = 5 if kind in ("north", "west") else 3 if kind == "isle" else 1
    img = Image.new("RGBA", (320, rows * 112 + 52), base)
    d = ImageDraw.Draw(img)
    art.text_block(img, [title if kind != "table" else "SPECIAL"], "black", (14, 4, 306, 44), MILK)
    for j in range(rows):
        y = 52 + j * 112
        d.rectangle((0, y, 319, y + 111), INK)
        x = 6
        while x < 285:
            w = min(
                314 - x,
                rng.randint(12, 25) if t in ("read", "sound", "filmclub", "pulp") else rng.randint(42, 72),
            )
            col = rng.choice(PALETTE)
            a = y + rng.randint(6, 26)
            if t in ("beauty", "sweet", "home"):
                d.rectangle((x + w * 0.33, a, x + w * 0.67, a + 14), BRASS)
                d.rounded_rectangle((x + 3, a + 13, x + w - 4, y + 92), 6, col)
                d.rectangle((x + 7, a + 31, x + w - 8, a + 49), MILK)
            elif t in ("denim", "sneaker"):
                for n in range(3):
                    v = y + 68 - 29 * n
                    d.rounded_rectangle((x, v, x + w - 3, v + 25), 4, rng.choice((base, accent, col, STEEL)))
                    d.rectangle((x + 5, v + 7, x + 13, v + 14), MILK)
            elif t == "fine":
                d.rectangle((x, a, x + w - 3, y + 90), base)
                d.arc((x + 4, a - 12, x + w - 6, y + 67), 0, 180, BRASS, 3)
                d.ellipse((x + w // 2 - 5, y + 60, x + w // 2 + 5, y + 70), PAPER)
            else:
                d.rectangle((x, a, x + w - 3, y + 93), col)
                d.rectangle((x + 2, a + 6, x + w - 5, a + 11), MILK)
                if w > 32:
                    d.ellipse((x + 6, a + 17, x + w - 9, a + 49), accent)
                    d.rectangle((x + 6, y + 81, x + w - 9, y + 86), base)
                else:
                    d.line((x + 5, a + 19, x + 5, y + 70), INK, 2)
                    d.rectangle((x + 3, y + 77, x + w - 5, y + 86), MILK)
            x += w
        d.rectangle((0, y + 94, 319, y + 110), accent)
        for x in (21, 129, 233):
            d.rectangle((x, y + 96, x + 35, y + 108), PAPER)
            d.line((x + 5, y + 101, x + 27, y + 101), INK, 3)
    return img


def fixture(key, box):
    def block(x, y, z, w, d, h, c, face=None, side="south"):
        box(x - w / 2, y - d / 2, z, x + w / 2, y + d / 2, z + h, c, face, side)

    def slab(z, h, col, w=0.94, d=0.65):
        block(0, 0, z, w, d, h, col)

    if key in UPPER:
        t, k = key.split("_")
        base, accent, _, _ = THEMES[t]

        def strip(y, z, w, d, h, c, f=None):
            if k.endswith("W"):
                block(y, 0, z, d, w, h, c, f, "east")
            else:
                block(0, y, z, w, d, h, c, f)

        strip(-0.395, 0.025, 0.999, 0.168, 0.25, base)
        strip(-0.375, 0.275, 0.999, 0.178, 0.044, accent)
        strip(-0.395, 1.72, 0.999, 0.16, 0.545, base)
        strip(-0.386, 1.68, 0.999, 0.18, 0.05, accent)
        strip(-0.347, 2.24, 0.999, 0.265, 0.22, INK)
        strip(-0.305, 2.203, 0.999, 0.31, 0.045, MILK)
        if k.startswith("ad"):
            strip(-0.265, 0.346, 0.94, 0.092, 1.47, INK)
            strip(-0.203, 0.388, 0.87, 0.042, 1.386, base, key)
        else:
            for z in (1.85, 1.98):
                strip(-0.306, z, 0.991, 0.042, 0.037, accent)
        return
    if key not in OTHER:
        t, k = key.split("_")
        base, accent, _, _ = THEMES[t]
        if k in ("north", "west", "posterN", "posterW"):
            west = k in ("west", "posterW")

            def panel(y, z, w, d, h, c, f=None):
                if west:
                    block(y, 0, z, d, w, h, c, f, "east")
                else:
                    block(0, y, z, w, d, h, c, f)

            panel(-0.442, 0.015, 0.996, 0.08, 2.389, base)
            panel(-0.375, 0.03, 0.998, 0.07, 0.14, INK)
            panel(-0.36, 2.245, 0.999, 0.185, 0.14, base)
            panel(-0.34, 2.206, 0.999, 0.19, 0.039, accent)
            if k.startswith("poster"):
                panel(-0.389, 0.52, 0.94, 0.055, 1.53, INK)
                panel(-0.35, 0.56, 0.89, 0.036, 1.45, base, key)
                for z in (0.24, 0.33):
                    panel(-0.39, z, 0.998, 0.04, 0.035, accent)
            else:
                panel(-0.22, 0.12, 0.94, 0.38, 2.02, base, key)
                for z in (0.12, 0.49, 0.86, 1.23, 1.6, 1.96):
                    panel(-0.011, z, 0.99, 0.12, 0.032, accent)
                panel(-0.23, 0.02, 0.996, 0.51, 0.1, INK)
                panel(-0.22, 2.14, 0.998, 0.53, 0.055, accent)
            return
        h = 1.32 if k == "isle" else 0.66
        slab(0.015, 0.12, INK, 0.90, 0.65)
        box(-0.465, -0.34, 0.135, 0.465, 0.34, h, base, key, "all")
        slab(h, 0.064, base, 0.976, 0.746)
        if k == "isle":
            # Only the front lips protrude. Painting the entire shelf after
            # the stocked face hides the product artwork in isometric view.
            for z in (0.48, 0.82, 1.151):
                for side in (-1, 1):
                    block(0, side * 0.352, z, 0.958, 0.018, 0.017, accent)
                    block(side * 0.476, 0, z, 0.018, 0.70, 0.017, accent)
        else:
            for i in range(4):
                x = -0.32 + i * 0.212
                col = PALETTE[(i + list(THEMES).index(t)) % len(PALETTE)]
                if t in ("denim", "sneaker", "read", "pulp"):
                    for j in range(3):
                        block(x, 0, h + 0.064 + j * 0.06, 0.20, 0.43, 0.052, (col, base, MILK)[j])
                elif t in ("sweet", "beauty", "home"):
                    block(x, 0, h + 0.064, 0.165, 0.19, 0.24, col)
                    block(x, 0, h + 0.304, 0.09, 0.12, 0.07, BRASS)
                    block(x, 0.096, h + 0.14, 0.12, 0.01, 0.087, MILK)
                else:
                    block(x, 0, h + 0.064, 0.19, 0.32, 0.28 + i % 2 * 0.075, col)
                    block(x, 0.164, h + 0.14, 0.135, 0.012, 0.128, accent)
                    block(x, 0.17, h + 0.179, 0.09, 0.013, 0.043, INK)
        return
    if key in OVERHEAD:
        if key in ("coveN", "coveW"):
            w, d = (0.999, 0.27) if key == "coveN" else (0.27, 0.999)
            x, y = (0, -0.34) if key == "coveN" else (-0.34, 0)
            block(x, y, 2.26, w, d, 0.19, INK)
            block(x, y, 2.25, w, d, 0.043, BRASS)
        elif key == "tracklight":
            slab(2.35, 0.116, INK, 0.995, 0.079)
            for x in (-0.33, 0.33):
                block(x, 0, 2.23, 0.08, 0.08, 0.12, STEEL)
                block(x, 0, 2.14, 0.18, 0.18, 0.12, INK)
                block(x, 0, 2.12, 0.14, 0.14, 0.023, PAPER)
        elif key == "pendant":
            slab(2.08, 0.39, INK, 0.032, 0.032)
            slab(2.07, 0.12, BRASS, 0.21, 0.21)
            slab(2.01, 0.09, INK, 0.36, 0.36)
            slab(1.98, 0.04, PAPER, 0.3, 0.3)
        else:
            slab(2.32, 0.15, STEEL, 0.96, 0.54)
            slab(2.304, 0.031, INK, 0.92, 0.49)
            if key == "vent":
                for i in range(9):
                    block(0, -0.2 + i * 0.05, 2.28, 0.84, 0.025, 0.028, STEEL)
            elif key == "striplight":
                for y in (-0.136, 0, 0.136):
                    block(0, y, 2.269, 0.85, 0.092, 0.053, PAPER)
            else:
                slab(2.285, 0.03, PAPER, 0.88, 0.45)
                for x in (-0.22, 0, 0.22):
                    block(x, 0, 2.27, 0.02, 0.46, 0.046, STEEL)
        return
    if key == "rail":
        for x in (-0.43, 0.43):
            block(x, 0, 0.02, 0.08, 0.65, 0.07, INK)
            block(x, 0, 0.09, 0.047, 0.047, 1.51, STEEL)
        slab(1.56, 0.05, STEEL, 0.96, 0.054)
        for i, col in enumerate((RED, BERRY, MILK, BLUE, MINT, GRAPE, PINK)):
            x = -0.342 + i * 0.114
            block(x, 0, 1.40, 0.025, 0.032, 0.174, BRASS)
            block(x, 0, 1.21, 0.08, 0.62, 0.197, col)
            block(x, 0, 0.51, 0.086, 0.45, 0.71, col)
            block(x, 0, 0.56, 0.089, 0.454, 0.048, MILK)
            block(x, 0.315, 1.22, 0.079, 0.02, 0.054, MILK)
        return
    if key == "model":
        slab(0, 0.12, WOOD, 0.68, 0.68)
        for x in (-0.108, 0.108):
            block(x, 0.03, 0.12, 0.155, 0.3, 0.135, INK)
            block(x, 0, 0.255, 0.156, 0.184, 0.65, BLUE)
        block(0, 0, 0.905, 0.396, 0.24, 0.62, RED)
        block(0, 0, 0.94, 0.403, 0.25, 0.05, MILK)
        for x in (-0.255, 0.255):
            block(x, 0, 1.22, 0.11, 0.19, 0.285, RED)
            block(x, 0, 0.896, 0.097, 0.117, 0.324, MILK)
        block(0, 0, 1.525, 0.14, 0.125, 0.093, MILK)
        block(0, 0, 1.618, 0.22, 0.205, 0.273, MILK)
        block(0, 0, 1.895, 0.264, 0.26, 0.054, BLUE)
        return
    if key == "cashwrap":
        slab(0, 0.1, INK)
        slab(0.1, 0.78, WOOD)
        for z in (0.17, 0.74):
            slab(z, 0.037, BRASS)
        slab(0.88, 0.082, MILK, 0.985, 0.804)
        block(-0.18, 0, 0.962, 0.48, 0.41, 0.124, INK)
        block(-0.18, -0.115, 1.086, 0.442, 0.175, 0.20, STEEL)
        block(-0.18, -0.21, 1.128, 0.31, 0.018, 0.083, INK)
        for x in (-0.31, -0.20, -0.09):
            block(x, 0.071, 1.086, 0.086, 0.125, 0.022, MILK)
        block(0.29, 0, 0.962, 0.23, 0.32, 0.046, INK)
        return
    slab(0.012, 0.107, INK, 0.88, 0.57)
    slab(0.119, 0.548, WOOD, 0.89, 0.59)
    slab(0.667, 0.073, BRASS, 0.958, 0.681)
    z = 0.74
    if key == "plush":
        for x, y, col in ((-0.24, -0.14, WOOD), (0.24, -0.14, MILK), (0, 0.16, ORANGE)):
            block(x, y, z, 0.30, 0.246, 0.33, col)
            block(x, y + 0.118, z + 0.05, 0.19, 0.035, 0.20, MILK)
            block(x, y, z + 0.33, 0.359, 0.28, 0.286, col)
            for s in (-1, 1):
                block(x + s * 0.13, y, z + 0.61, 0.109, 0.126, 0.085, col)
                block(x + s * 0.08, y + 0.146, z + 0.478, 0.039, 0.014, 0.047, INK)
                block(x + s * 0.199, y, z + 0.13, 0.104, 0.15, 0.195, col)
            block(x, y + 0.151, z + 0.35, 0.159, 0.038, 0.104, MILK)
            block(x, y + 0.181, z + 0.414, 0.054, 0.023, 0.045, INK)
    elif key == "racer":
        for y, col in ((-0.16, BLUE), (0.16, RED)):
            block(0, y, z + 0.074, 0.81, 0.25, 0.126, col)
            block(-0.04, y, z + 0.2, 0.384, 0.216, 0.113, INK)
            block(-0.04, y, z + 0.313, 0.365, 0.24, 0.031, col)
            for x in (-0.286, 0.286):
                block(x, y, z, 0.14, 0.29, 0.144, INK)
    elif key in ("boombox", "crt"):
        slab(z, 0.04, STEEL, 0.72, 0.48)
        if key == "crt":
            slab(z + 0.04, 0.556, INK, 0.755, 0.518)
            for s in (-1, 1):
                block(0, s * 0.26, z + 0.122, 0.588, 0.019, 0.39, (41, 104, 149))
                for j, col in enumerate((MINT, PINK, SUN)):
                    block(-0.11 + j * 0.08, s * 0.275, z + 0.17 + j * 0.079, 0.31, 0.012, 0.034, col)
                block(0.26, s * 0.266, z + 0.061, 0.04, 0.019, 0.026, RED)
        else:
            slab(z + 0.04, 0.346, STEEL, 0.82, 0.23)
            for x in (-0.255, 0.255):
                block(x, 0, z + 0.076, 0.241, 0.25, 0.242, INK)
                block(x, 0, z + 0.14, 0.105, 0.26, 0.11, STEEL)
                block(x, 0, z + 0.386, 0.041, 0.055, 0.132, INK)
            slab(z + 0.518, 0.03, INK, 0.55, 0.055)
            block(0, 0, z + 0.112, 0.194, 0.26, 0.123, INK)
            block(0, 0, z + 0.285, 0.184, 0.26, 0.033, RED)
    elif key in ("towers", "paperbacks", "folds", "parcels"):
        for i, x in enumerate((-0.218, 0.209)):
            for j in range((5 if key != "parcels" else 2) - i):
                h = 0.08 if key != "parcels" else 0.203
                col = PALETTE[(j + i * 3) % 8]
                block(x, 0, z + j * h, 0.387, 0.483, h - 0.004, col)
                if key == "parcels":
                    block(x, 0, z + j * h, 0.057, 0.490, h, BRASS)
                elif key == "folds":
                    block(x, 0.24, z + j * h + 0.011, 0.067, 0.016, 0.032, MILK)
                else:
                    block(x, 0, z + j * h + 0.014, 0.343, 0.485, 0.05, MILK)
    elif key == "boots":
        for i, x in enumerate((-0.32, 0, 0.32)):
            col = (RED, BLUE, INK)[i]
            block(x, 0, z, 0.197, 0.51, 0.045, MILK)
            block(x, 0, z + 0.045, 0.19, 0.49, 0.129, col)
            block(x, -0.104, z + 0.174, 0.193, 0.23, 0.116, col)
            for j in range(3):
                block(x, 0.046 + j * 0.045, z + 0.173, 0.14, 0.024, 0.017, MILK)
    elif key == "turntable":
        slab(z, 0.128, STEEL, 0.87, 0.56)
        slab(z + 0.128, 0.024, INK, 0.48, 0.48)
        slab(z + 0.152, 0.017, RED, 0.164, 0.164)
        block(0.32, 0, z + 0.13, 0.037, 0.40, 0.052, INK)
    elif key == "gum":
        for x, col in ((-0.27, PINK), (0, MINT), (0.27, SUN)):
            block(x, 0, z, 0.211, 0.248, 0.45, col)
            block(x, 0, z + 0.45, 0.234, 0.27, 0.047, RED)
            block(x, 0, z + 0.177, 0.18, 0.258, 0.105, PAPER)
    elif key in ("wrapping", "bagstand"):
        for i, x in enumerate((-0.254, 0, 0.254)):
            col = (MINT, RED, BLUE)[i]
            block(x, 0, z, 0.225, 0.226, 0.386, col)
            block(x, 0, z + 0.126, 0.14, 0.239, 0.091, MILK)
            for s in (-1, 1):
                block(x + s * 0.064, 0, z + 0.386, 0.022, 0.039, 0.125, INK)
            block(x, 0, z + 0.51, 0.144, 0.042, 0.025, INK)
