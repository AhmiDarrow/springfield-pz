"""Original Ozarks outfitter and local business fittings. Units are map tiles."""

import math

import sgf_art as art
from mall_merch import (
    BERRY,
    BLUE,
    BRASS,
    GRAPE,
    INK,
    MILK,
    MINT,
    ORANGE,
    PAPER,
    RED,
    STEEL,
    SUN,
    WOOD,
)
from PIL import Image, ImageDraw

PINE = (21, 68, 56)
BARK = (79, 43, 31)
COPPER = (186, 85, 41)
LAKE = (26, 83, 111)
MOSS = (104, 122, 64)
FOG = (166, 201, 186)
NAVY = (29, 47, 73)
DEPTS = {
    "angling": ("WHITE RIVER", "FLIES  /  REELS  /  TACKLE", LAKE, FOG),
    "basecamp": ("BASE CAMP", "TENTS  /  BAGS  /  LIGHTS", PINE, ORANGE),
    "river": ("RIVER RUN", "CANOES  /  PADDLES", COPPER, MILK),
    "woods": ("TIMBERLINE", "BOOTS  /  WOOL  /  TRAIL", BARK, BRASS),
    "fly": ("FLY SHOP", "HAND TIED  /  LOCAL", PINE, BRASS),
    "range": ("HIGH RIDGE", "FIELD OPTICS", MOSS, SUN),
    "cafe": ("MILE 66", "COFFEE  /  GRIDDLE", RED, MILK),
    "wax": ("NEEDLE DROP", "NEW AND USED", GRAPE, SUN),
    "library": ("DOG EAR", "READ  /  TRADE  /  REPEAT", PINE, BRASS),
    "rental": ("LAST REWIND", "TWO NIGHTS  $1.99", BLUE, ORANGE),
    "blooms": ("WILD ROSE", "CUT FLOWERS", BERRY, FOG),
    "tokens": ("TILT CITY", "4 TOKENS  /  $1", GRAPE, MINT),
    "resort": ("FELLOWS LAKE", "LODGE  /  BOAT RENTALS", LAKE, BRASS),
    "baitshop": ("McDANIEL", "LIVE BAIT  /  ICE", PINE, SUN),
    "stagehouse": ("HOUSE LIGHTS", "SHOWS AT 6 AND 9", BERRY, BRASS),
    "discovery": ("DISCOVERY", "THE NIGHT SKY", NAVY, MINT),
    "depot": ("FREIGHT", "KEARNEY  /  RECEIVING", INK, ORANGE),
    "coldroom": ("COLD STORAGE", "KEEP DOORS CLOSED", LAKE, PAPER),
    "labroom": ("RESTRICTED", "STAFF BADGES REQUIRED", NAVY, SUN),
    "firehouse": ("FIRE RESCUE", "ENGINE COMPANY", RED, MILK),
    "precinct": ("POLICE", "FRONT DESK", NAVY, BRASS),
    "service": ("ROUTE 66", "FUEL  /  SERVICE", RED, SUN),
    "cavern": ("CAVERNS", "STAY ON THE TRAIL", BARK, FOG),
    "market": ("C-STREET", "MARKET  /  CAFE", MOSS, MILK),
    "campusshop": ("CAMPUS", "STUDENT UNION", BERRY, MILK),
    "heritage": ("OZARKS", "VISITOR INFORMATION", PINE, BRASS),
}
LABELS = {
    f"{name}_{face}": (288 + 2 * i + j, title + " wall panel")
    for i, (name, (title, *_)) in enumerate(DEPTS.items())
    for j, face in enumerate(("n", "w"))
}
OBJECTS = (
    "canoeBow",
    "canoeSeat",
    "canoeStern",
    "paddles",
    "flybench",
    "lanterns",
    "campstove",
    "trailboots",
    "optics",
    "duck",
    "creels",
    "rolls",
    "floatvest",
    "icebin",
    "sodaTap",
    "pieshelf",
    "recordbin",
    "headphones",
    "bookcart",
    "returnbox",
    "bouquets",
    "tokenslot",
    "bell",
    "towels",
    "rescue",
    "hoses",
    "radio",
    "fuelcans",
    "chainhoist",
    "gauge",
    "filmreels",
    "telescope",
    "coretray",
    "dairy",
    "timberbeam",
    "copperlamp",
    "oldvent",
    "cagelamp",
    "railbeam",
    "roofpipe",
    "firstaid",
    "maps",
    "counterbell",
)
LABELS.update({k: (340 + i, k) for i, k in enumerate(OBJECTS)})
CEILING = set(OBJECTS[34:40])
PASSABLE = CEILING | {k for k in LABELS if k.endswith(("_n", "_w"))}


for j, k in enumerate(("sconce_n", "sconce_w", "battens_n", "battens_w")):
    LABELS[k] = (383 + j, "Timber wall")
    PASSABLE.add(k)


WALL_CASES = ("oarwall", "reelwall", "hatwall", "mapwall", "bootwall", "trophywall", "gearwall", "leafwall")
for i, case in enumerate(WALL_CASES):
    for j, direction in enumerate(("n", "w")):
        key = case + "_" + direction
        LABELS[key] = (387 + i * 2 + j, case.removesuffix("wall").title() + " display")
        PASSABLE.add(key)


def face(key):
    if key.split("_")[0] in WALL_CASES:
        return None
    if key in OBJECTS or key.startswith(("sconce_", "battens_")):
        return None
    t = key.split("_")[0]
    title, sub, c, a = DEPTS[t]
    im = Image.new("RGBA", (384, 402), c)
    d = ImageDraw.Draw(im)
    d.rectangle((6, 6, 377, 395), outline=a, width=5)
    d.rectangle((16, 16, 367, 95), fill=c)
    art.text_block(im, [title], "black", (20, 20, 364, 88), MILK)
    d.rectangle((16, 103, 367, 323), a)
    if t in ("angling", "fly", "baitshop", "river"):
        for j in range(9):
            y = 140 + j * 21
            for i in range(4):
                d.arc((11 + i * 92, y - 8, 103 + i * 92, y + 9), 5, 165, c, width=2)
        d.polygon([(20, 149), (116, 203), (22, 275), (42, 211)], c)
        d.polygon([(109, 174), (189, 120), (230, 159), (292, 176)], c)
        d.ellipse((65, 160, 354, 269), c)
        d.polygon([(192, 255), (236, 295), (243, 251)], c)
        d.arc((72, 172, 345, 252), 10, 165, MILK, 8)
        d.ellipse((304, 186, 321, 203), MILK)
        d.ellipse((310, 190, 318, 199), INK)
        for i in range(9):
            d.line((127 + 17 * i, 182, 115 + 17 * i, 209), a, width=5)
    elif t in ("wax", "rental", "tokens", "stagehouse", "discovery"):
        d.ellipse((97, 117, 287, 307), INK)
        for j in range(6):
            q = j * 6
            d.ellipse((104 + q, 124 + q, 280 - q, 300 - q), outline=STEEL, width=2)
        d.ellipse((151, 171, 233, 253), RED)
        d.ellipse((184, 204, 200, 220), MILK)
        for x, y in ((53, 153), (323, 245), (58, 282), (314, 146)):
            d.polygon(
                [
                    (x - 24, y),
                    (x - 5, y - 6),
                    (x, y - 26),
                    (x + 5, y - 6),
                    (x + 24, y),
                    (x + 5, y + 6),
                    (x, y + 26),
                    (x - 5, y + 6),
                ],
                MILK,
            )
    elif t in ("service", "precinct", "firehouse", "labroom", "depot", "coldroom"):
        d.polygon(
            [(97, 151), (142, 129), (192, 146), (242, 129), (287, 151), (269, 259), (192, 302), (115, 259)], c
        )
        art.text_block(
            im,
            [
                {
                    "service": "66",
                    "precinct": "PD",
                    "firehouse": "FD",
                    "labroom": "ID",
                    "depot": "A1",
                    "coldroom": "34 F",
                }[t]
            ],
            "black",
            (125, 160, 259, 263),
            MILK,
        )
    elif t in ("cafe", "market"):
        d.ellipse((213, 199, 309, 263), outline=c, width=15)
        d.rounded_rectangle((90, 188, 250, 280), 24, c)
        d.ellipse((64, 271, 306, 297), c)
        for x in (130, 174, 218):
            d.arc((x - 25, 119, x + 16, 183), 95, 266, c, 7)
    elif t == "blooms":
        for x, y, col in ((98, 212, RED), (184, 173, BERRY), (267, 210, COPPER)):
            d.line((x, y, 192, 316), PINE, 8)
            for i in range(6):
                u = x + 30 * math.cos(i * math.pi / 3)
                v = y + 30 * math.sin(i * math.pi / 3)
                d.ellipse((u - 21, v - 21, u + 21, v + 21), col)
            d.ellipse((x - 17, y - 17, x + 17, y + 17), SUN)
    else:
        d.ellipse((213, 119, 314, 220), MILK)
        d.polygon([(17, 278), (109, 143), (179, 215), (223, 166), (366, 275), (366, 322), (17, 322)], c)
        d.polygon([(75, 193), (109, 143), (147, 181), (114, 170), (104, 185)], MILK)
        for i, x in enumerate((50, 83, 171, 301, 335)):
            y = 175 + 35 * (i % 3)
            d.polygon([(x - 29, 309), (x, y), (x + 29, 309)], INK)
    art.text_block(im, [sub], "black", (23, 339, 360, 379), MILK)
    return im


def fixture(key, box):
    def b(x, y, z, w, d, h, c, face=None, side="south"):
        box(x - w / 2, y - d / 2, z, x + w / 2, y + d / 2, z + h, c, face, side)

    if key not in OBJECTS:
        t, side = key.split("_")
        _, _, color, accent = DEPTS.get(t, DEPTS["basecamp"])

        def panel(y, z, w, d, h, col, f=None):
            if side == "w":
                b(y, 0, z, d, w, h, col, f, "east")
            else:
                b(0, y, z, w, d, h, col, f)

        panel(-0.443, 0.02, 0.996, 0.06, 2.36, BARK)
        for i in range(11):
            panel(-0.403, 0.04 + i * 0.202, 0.994, 0.043, 0.182, WOOD if i % 2 else (153, 92, 54))
        panel(-0.356, 0.09, 0.998, 0.115, 0.17, color)
        if t in WALL_CASES:
            # Wall-mounted equipment stays within the first quarter of the tile.
            def item(u, y, z, w, d, h, c):
                if side == "w":
                    b(y, -u, z, d, w, h, c)
                else:
                    b(u, y, z, w, d, h, c)

            panel(-0.323, 2.15, 0.998, 0.164, 0.165, BARK)
            panel(-0.307, 0.59, 0.992, 0.199, 0.058, BRASS)
            if t == "oarwall":
                for i, u in enumerate((-0.275, 0, 0.275)):
                    item(u, -0.295, 0.64, 0.044, 0.067, 1.36, BRASS)
                    item(u, -0.295, 1.96, 0.145, 0.065, 0.061, MILK)
                    item(u, -0.285, 0.7, 0.195, 0.085, 0.52, (RED, LAKE, MOSS)[i])
                    item(u, -0.274, 0.86, 0.199, 0.091, 0.055, MILK)
            elif t == "reelwall":
                for j in range(3):
                    for i in range(4):
                        u = -0.315 + i * 0.21
                        z = 0.76 + j * 0.44
                        item(u, -0.312, z, 0.161, 0.056, 0.318, MILK)
                        item(u, -0.27, z + 0.218, 0.157, 0.047, 0.088, (PINE, RED, LAKE)[(i + j) % 3])
                        item(u, -0.255, z + 0.073, 0.116, 0.079, 0.063, (SUN, ORANGE, MINT)[j])
            elif t in ("hatwall", "bootwall"):
                for j in range(3):
                    z = 0.659 + j * 0.466
                    panel(-0.273, z, 0.923, 0.247, 0.055, BARK)
                    for i, u in enumerate((-0.285, 0, 0.285)):
                        c = (PINE, COPPER, LAKE, BRASS)[(i + j) % 4]
                        item(u, -0.274, z + 0.06, 0.209, 0.183, 0.153, c)
                        if t == "bootwall":
                            item(u, -0.318, z + 0.195, 0.196, 0.124, 0.178, c)
                            item(u, -0.245, z + 0.057, 0.217, 0.245, 0.057, INK)
                        else:
                            item(u, -0.173, z + 0.066, 0.21, 0.119, 0.032, c)
                            item(u, -0.171, z + 0.124, 0.082, 0.029, 0.053, MILK)
            elif t == "trophywall":
                panel(-0.325, 1.0, 0.577, 0.083, 0.68, PINE)
                for sign in (-1, 1):
                    for i in range(4):
                        item(sign * (0.12 + 0.076 * i), -0.242, 1.53 + i * 0.085, 0.105, 0.072, 0.109, BRASS)
                        if i > 0:
                            item(
                                sign * (0.12 + 0.076 * i),
                                -0.242,
                                1.56 + i * 0.085,
                                0.042,
                                0.058,
                                0.235,
                                BRASS,
                            )
                    item(sign * 0.183, -0.223, 1.44, 0.161, 0.09, 0.087, WOOD)
                panel(-0.206, 1.151, 0.271, 0.197, 0.461, WOOD)
                panel(-0.114, 1.043, 0.204, 0.121, 0.238, BRASS)
                panel(-0.058, 1.047, 0.143, 0.062, 0.083, INK)
            elif t == "gearwall":
                for i, u in enumerate((-0.226, 0.226)):
                    item(u, -0.31, 1.12, 0.35, 0.095, 0.754, (MOSS, LAKE)[i])
                    item(u, -0.247, 1.18, 0.26, 0.061, 0.292, BARK)
                    item(u, -0.294, 1.81, 0.386, 0.148, 0.124, BRASS)
                    for v in (-0.105, 0.105):
                        item(u + v, -0.187, 1.179, 0.035, 0.039, 0.682, MILK)
            elif t == "leafwall":
                for j in range(2):
                    z = 0.687 + j * 0.702
                    panel(-0.258, z, 0.966, 0.269, 0.064, BARK)
                    for i, u in enumerate((-0.297, 0, 0.297)):
                        item(u, -0.244, z + 0.064, 0.207, 0.196, 0.198, COPPER)
                        item(u, -0.238, z + 0.262, 0.118, 0.111, 0.229, MOSS)
                        for sign in (-1, 1):
                            item(u + 0.082 * sign, -0.227, z + 0.316, 0.105, 0.114, 0.101, PINE)
            else:
                panel(-0.32, 0.838, 0.831, 0.066, 1.119, MILK)
                for j in range(8):
                    item(-0.214 + 0.058 * j, -0.267, 0.908 + j * 0.108, 0.093, 0.046, 0.135, LAKE)
                    item(0.199 if j % 2 else -0.224, -0.263, 0.97 + j * 0.096, 0.15, 0.043, 0.074, MOSS)
                for u, z in ((-0.179, 1.14), (0.176, 1.68)):
                    item(u, -0.223, z, 0.069, 0.038, 0.079, RED)
            return
        if t in ("sconce", "battens"):
            panel(-0.34, 2.14, 0.998, 0.169, 0.204, BARK)
            panel(-0.34, 0.85, 0.998, 0.15, 0.065, BRASS)
            for x in (-0.36, 0.36):
                if side == "w":
                    b(-0.354, x, 0.16, 0.121, 0.083, 2.05, BARK)
                else:
                    b(x, -0.354, 0.16, 0.083, 0.121, 2.05, BARK)
            if t == "sconce":
                panel(-0.291, 1.35, 0.324, 0.223, 0.438, INK)
                panel(-0.218, 1.39, 0.245, 0.178, 0.331, PAPER)
                panel(-0.26, 1.78, 0.416, 0.326, 0.095, COPPER)
                panel(-0.259, 1.28, 0.387, 0.308, 0.075, BRASS)
            return
        panel(-0.36, 0.817, 0.966, 0.095, 1.194, BARK)
        panel(-0.29, 0.879, 0.877, 0.053, 1.059, color, key)
        for z in (0.79, 2.006):
            panel(-0.319, z, 0.997, 0.119, 0.04, accent)
        panel(-0.342, 2.179, 0.999, 0.16, 0.18, color)
        panel(-0.306, 2.14, 0.999, 0.203, 0.042, BRASS)
        return
    if key in CEILING:
        if key in ("timberbeam", "railbeam"):
            b(0, 0, 2.287, 0.999, 0.185, 0.195, BARK if key == "timberbeam" else INK)
            b(0, 0, 2.271, 0.99, 0.207, 0.033, WOOD if key == "timberbeam" else STEEL)
            for x in (-0.399, 0.399):
                b(x, 0, 2.245, 0.086, 0.218, 0.241, INK)
        elif key == "roofpipe":
            for y in (-0.11, 0.11):
                b(0, y, 2.31, 1, 0.141, 0.146, STEEL)
                b(-0.25, y, 2.287, 0.072, 0.177, 0.187, RED)
        elif key == "oldvent":
            b(0, 0, 2.35, 0.69, 0.456, 0.14, INK)
            for j in range(6):
                b(0, -0.18 + j * 0.07, 2.319, 0.641, 0.033, 0.045, STEEL)
        else:
            b(0, 0, 2.257, 0.035, 0.035, 0.23, INK)
            for j in range(4):
                w = 0.126 + 0.052 * j
                b(0, 0, 2.23 - 0.045 * j, w, w, 0.046, COPPER if key == "copperlamp" else STEEL)
            b(0, 0, 2.01, 0.171, 0.171, 0.095, PAPER)
            if key == "cagelamp":
                for x in (-0.09, 0.09):
                    b(x, 0, 1.999, 0.015, 0.206, 0.126, INK)
                b(0, 0, 1.984, 0.21, 0.212, 0.02, INK)
        return
    if key.startswith("canoe"):
        end = {"canoeBow": -1, "canoeSeat": 0, "canoeStern": 1}[key]
        if end:
            b(-end * 0.245, 0, 0, 0.115, 0.918, 0.48, BARK)
            b(-end * 0.245, 0, 0.355, 0.185, 0.937, 0.085, BRASS)
        for i in range(6):
            x = (i - 2.5) / 6
            v = abs(end + x) / 1.5
            d = 0.87 * (1 - v * v) + 0.035
            z = 0.42 + 0.29 * v**3
            b(x, 0, z, 0.167, d, 0.088, COPPER)
            for sign in (-1, 1):
                b(x, sign * d * 0.45, z + 0.08, 0.167, 0.072, 0.205, RED)
                b(x, sign * d * 0.45, z + 0.284, 0.167, 0.082, 0.044, MILK)
        if end:
            b(-end * 0.13, 0, 0.696, 0.177, 0.663, 0.052, WOOD)
        return
    if key in ("paddles", "floatvest", "rolls"):
        b(0, 0, 0.006, 0.915, 0.62, 0.16, BARK)
        if key == "paddles":
            for i, x in enumerate((-0.33, 0, 0.33)):
                b(x, 0, 0.16, 0.05, 0.077, 1.72, WOOD)
                b(x, 0, 1.86, 0.162, 0.084, 0.075, BRASS)
                b(x, 0, 0.21, 0.25, 0.086, 0.59, (ORANGE, PINE, RED)[i])
                b(x, 0, 0.318, 0.26, 0.093, 0.074, MILK)
            b(0, 0, 1.18, 0.94, 0.101, 0.064, BARK)
        elif key == "floatvest":
            for x in (-0.4, 0.4):
                b(x, 0, 0.16, 0.049, 0.044, 1.48, STEEL)
            b(0, 0, 1.62, 0.89, 0.077, 0.053, INK)
            for x in (-0.22, 0.22):
                b(x, 0, 0.64, 0.363, 0.18, 0.772, ORANGE)
                for dx in (-0.115, 0.115):
                    b(x + dx, 0, 1.41, 0.104, 0.18, 0.21, ORANGE)
                for z in (0.78, 1.13):
                    b(x, 0, z, 0.372, 0.209, 0.071, INK)
                b(x, 0, 0.64, 0.026, 0.213, 0.772, MILK)
        else:
            for i in range(3):
                for x in (-0.202, 0.202):
                    z = 0.16 + i * 0.36
                    b(x, 0, z, 0.383, 0.477, 0.348, (PINE, COPPER, LAKE)[i])
                    for y in (-0.14, 0.14):
                        b(x, y, z, 0.39, 0.059, 0.355, BRASS)
        return
    b(0, 0, 0, 0.867, 0.64, 0.095, INK)
    b(0, 0, 0.095, 0.84, 0.622, 0.627, BARK)
    for z in (0.127, 0.361, 0.592):
        b(0, 0, z, 0.855, 0.642, 0.19, WOOD)
    b(0, 0, 0.782, 0.96, 0.716, 0.065, BRASS)
    z = 0.847
    if key in ("flybench", "creels", "coretray", "dairy"):
        for i in range(3):
            for j in range(3):
                x = -0.28 + i * 0.28
                y = -0.221 + j * 0.214
                col = (RED, ORANGE, MINT)[(i + j) % 3]
                if key == "dairy":
                    col = SUN
                if key == "coretray":
                    col = (127, 119, 115)
                b(x, y, z, 0.258, 0.193, 0.13 if key == "flybench" else 0.23, col)
                b(x, y + 0.098, z + 0.039, 0.118, 0.012, 0.068, MILK)
        if key == "flybench":
            b(0, -0.264, z + 0.13, 0.846, 0.05, 0.619, PINE)
            for i in range(5):
                for j in range(2):
                    x = -0.32 + i * 0.16
                    b(x, -0.221, z + 0.208 + j * 0.24, 0.113, 0.05, 0.168, MILK)
                    b(x, -0.185, z + 0.249 + j * 0.24, 0.065, 0.038, 0.073, (RED, ORANGE, MINT)[i % 3])
    elif key in ("lanterns", "fuelcans", "rescue", "radio", "optics"):
        for i, x in enumerate((-0.3, 0, 0.3)):
            col = (
                (PINE, RED, LAKE)[i]
                if key == "lanterns"
                else {"fuelcans": RED, "rescue": ORANGE, "radio": INK, "optics": MOSS}[key]
            )
            b(x, 0, z, 0.248, 0.278, 0.41, col)
            if key == "lanterns":
                b(x, 0, z + 0.088, 0.259, 0.282, 0.217, PAPER)
            elif key == "radio":
                b(x, 0, z + 0.177, 0.257, 0.29, 0.087, STEEL)
                b(x + 0.06, 0, z + 0.41, 0.02, 0.02, 0.211, INK)
            elif key == "optics":
                for dx in (-0.066, 0.066):
                    b(x + dx, 0, z + 0.34, 0.118, 0.433, 0.119, INK)
            else:
                b(x, 0, z + 0.108, 0.154, 0.284, 0.13, MILK)
            for dx in (-0.079, 0.079):
                b(x + dx, 0, z + 0.41, 0.024, 0.036, 0.135, INK)
            b(x, 0, z + 0.545, 0.183, 0.037, 0.026, INK)
    elif key in ("campstove", "icebin", "returnbox", "firstaid", "tokenslot", "gauge", "chainhoist"):
        col = {
            "campstove": PINE,
            "icebin": LAKE,
            "returnbox": BLUE,
            "firstaid": PAPER,
            "tokenslot": GRAPE,
            "gauge": STEEL,
            "chainhoist": SUN,
        }[key]
        b(0, 0, z, 0.741, 0.523, 0.41, col)
        b(0, 0, z + 0.41, 0.767, 0.533, 0.051, INK)
        if key == "campstove":
            b(0, -0.25, z + 0.46, 0.769, 0.064, 0.362, col)
            for x in (-0.202, 0.202):
                b(x, 0, z + 0.46, 0.26, 0.249, 0.045, STEEL)
        if key == "firstaid":
            b(0, 0.264, z + 0.07, 0.084, 0.02, 0.276, RED)
            b(0, 0.264, z + 0.16, 0.273, 0.02, 0.088, RED)
        else:
            b(0, 0.265, z + 0.204, 0.48, 0.022, 0.083, INK)
            for x in (-0.24, 0.24):
                b(x, 0.278, z + 0.074, 0.08, 0.04, 0.086, BRASS)
    elif key in ("recordbin", "bookcart", "filmreels", "maps"):
        for i in range(7):
            x = -0.363 + i * 0.12
            col = (PINE, BRASS, RED, LAKE, MINT, GRAPE, INK)[i]
            h = 0.329 + 0.044 * (i % 3)
            b(x, 0, z, 0.11, 0.377, h, col)
            b(x, 0, z + 0.033, 0.11, 0.38, 0.047, PAPER)
        if key in ("recordbin", "filmreels"):
            b(0, -0.17, z + 0.418, 0.47, 0.12, 0.441, INK)
            b(0, -0.103, z + 0.53, 0.216, 0.026, 0.219, RED)
            b(0, -0.078, z + 0.601, 0.057, 0.027, 0.055, MILK)
    elif key == "bouquets":
        for i, x in enumerate((-0.3, 0, 0.3)):
            b(x, 0, z, 0.236, 0.236, 0.254, LAKE)
            for j in range(5):
                u = x + 0.09 * math.cos(1.27 * j)
                v = 0.099 * math.sin(1.27 * j)
                b(u, v, z + 0.254, 0.025, 0.026, 0.21 + j * 0.037, PINE)
                b(u, v, z + 0.455 + j * 0.037, 0.128, 0.12, 0.097, (RED, MILK, BERRY, SUN, COPPER)[j])
    elif key == "trailboots":
        for i, x in enumerate((-0.3, 0, 0.3)):
            b(x, 0, z, 0.249, 0.517, 0.073, INK)
            b(x, 0, z + 0.073, 0.246, 0.5, 0.176, (WOOD, PINE, COPPER)[i])
            b(x, -0.104, z + 0.249, 0.241, 0.255, 0.193, WOOD)
            for j in range(4):
                b(x, 0.025, z + 0.269 + j * 0.043, 0.176, 0.021, 0.017, BRASS)
    elif key == "duck":
        b(0, 0, z, 0.63, 0.344, 0.26, MOSS)
        b(0.196, 0, z + 0.22, 0.21, 0.215, 0.213, PINE)
        b(0.22, 0, z + 0.43, 0.296, 0.229, 0.229, PINE)
        b(0.405, 0, z + 0.447, 0.157, 0.158, 0.072, ORANGE)
        b(0.279, 0, z + 0.559, 0.053, 0.238, 0.061, MILK)
        b(-0.113, 0, z + 0.097, 0.439, 0.397, 0.113, BARK)
    elif key in ("pieshelf", "sodaTap"):
        b(0, -0.181, z, 0.787, 0.237, 0.672, RED)
        for i, x in enumerate((-0.256, 0, 0.256)):
            b(x, 0.073, z, 0.195, 0.211, 0.219, (RED, BLUE, MINT)[i] if key == "sodaTap" else COPPER)
            b(x, 0.073, z + 0.219, 0.203, 0.219, 0.053, MILK)
            b(x, 0.015, z + 0.439, 0.131, 0.155, 0.109, INK)
        b(0, 0, z + 0.55, 0.819, 0.529, 0.12, MILK)
    elif key in ("headphones", "hoses", "towels"):
        for j, x in enumerate((-0.244, 0.244)):
            for i in range(4):
                col = (MILK, FOG, LAKE, PAPER)[i] if key == "towels" else (COPPER if key == "hoses" else INK)
                b(x, 0, z + 0.088 * i, 0.428, 0.398, 0.079, col)
                b(x, 0, z + 0.088 * i + 0.012, 0.062, 0.41, 0.044, BRASS)
            if key == "headphones":
                for dx in (-0.15, 0.15):
                    b(x + dx, 0, z + 0.352, 0.083, 0.191, 0.176, INK)
                b(x, 0, z + 0.520, 0.35, 0.106, 0.041, STEEL)
    elif key == "telescope":
        b(0, 0, z, 0.095, 0.095, 0.58, BRASS)
        for i in range(7):
            b(-0.306 + i * 0.099, 0, z + 0.362 + i * 0.059, 0.129, 0.236, 0.22, NAVY)
        b(0.39, 0, z + 0.706, 0.09, 0.249, 0.265, BRASS)
    else:
        for i in range(5):
            b(0, 0, z + 0.047 * i, 0.419 - i * 0.064, 0.419 - i * 0.064, 0.047, BRASS if i else INK)
        b(0, 0, z + 0.234, 0.071, 0.071, 0.077, INK)
