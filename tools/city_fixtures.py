"""Batterfield's counters, concession carts, shop windows and city shop signs.

Every name owns a permanent slot on the SpringfieldSquare sheet. Geometry is in
east/south/up tile units. The isometric painter and the OBJ writer share it.
"""

import sgf_art as art
from PIL import Image, ImageDraw

CREAM = (245, 226, 181)
WHITE = (239, 239, 223)
GOLD = (241, 177, 58)
CHERRY = (164, 40, 50)
JADE = (21, 103, 93)
NAVY = (31, 47, 78)
BERRY = (130, 45, 89)
SKY = (53, 127, 155)
BROWN = (95, 54, 39)
OAK = (165, 98, 47)
INK = (32, 32, 38)
METAL = (174, 178, 166)
ORANGE = (212, 88, 31)
LEAF = (93, 132, 65)
VIOLET = (75, 48, 116)

# Counter colours run through to the tiled kick plates and the order boards.
MENUS = {
    "wok": (32, "PANDER EXPRESS", CHERRY, ("Pepper beef", "Fried rice", "Egg rolls")),
    "taco": (33, "TACO BELCH", VIOLET, ("Two tacos", "Burrito", "Nachos")),
    "fish": (34, "LONG JAWN", NAVY, ("Fish basket", "Shrimp", "Chips")),
    "pie": (35, "SORROW'S PIZZA", JADE, ("Slice", "Pepperoni", "Breadsticks")),
    "burger": (36, "SPIFFO'S", ORANGE, ("Double", "Fries", "Milkshake")),
    "chicken": (37, "JAY'S CHICKEN", CHERRY, ("Two pieces", "Biscuits", "Slaw")),
    "scoop": (38, "BASKING ROBBINS", BERRY, ("Sugar cone", "Sundae", "Banana split")),
}
CARTS = {
    "lemon": (39, "LEMON FIZZ", JADE),
    "pretzel": (40, "TWIST & SALT", CHERRY),
    "popcorn": (41, "POPCORN", CHERRY),
    "coffee": (42, "BEAN THERE", BROWN),
    "candy": (43, "PENNY MIX", BERRY),
    "photo": (44, "FOTO FAST", SKY),
    "news": (45, "NEWS & MAGS", NAVY),
}
WINDOWS = {
    "records": (46, "VINYL", VIOLET),
    "shoes": (47, "FOOTWEAR", CHERRY),
    "books": (48, "BOOKS", JADE),
    "toys": (49, "TOYS", SKY),
    "fashion": (50, "NEW STYLES", BERRY),
    "gems": (51, "FINE JEWELRY", NAVY),
    "gifts": (52, "GIFTS", JADE),
    "video": (53, "VIDEO", VIOLET),
    "camera": (54, "CAMERAS", INK),
    "flowershop": (55, "BLOOMS", BERRY),
}
BOARDS = {
    "foodhall": (56, "FOOD COURT", JADE, "BATTERFIELD MALL"),
    "cinema": (57, "SIX SCREENS", CHERRY, "MATINEE   $2.50"),
    "diner": (58, "MILE 66", CHERRY, "PIE  •  COFFEE"),
    "vinyl": (59, "NEEDLE DROP", VIOLET, "RECORDS  •  TAPES"),
    "paper": (60, "DOG EAR", JADE, "USED BOOKS"),
    "film": (61, "LAST REWIND", NAVY, "VIDEO RENTALS"),
    "garden": (62, "WILD ROSE", BERRY, "FLOWERS  •  GIFTS"),
    "lodge": (63, "FELLOWS LAKE", JADE, "LODGE  •  MARINA"),
    "bait": (64, "McDANIEL", BROWN, "LIVE BAIT  •  TACKLE"),
    "cold": (65, "COLD ZONE", NAVY, "REFRIGERATED STORAGE"),
    "restricted": (66, "RESTRICTED", CHERRY, "AUTHORIZED STAFF ONLY"),
    "freight": (67, "FREIGHT", JADE, "KEARNEY GATE"),
    "stage": (68, "GIGGLE OZ", CHERRY, "TONIGHT  7:30"),
    "science": (69, "DISCO VERY", SKY, "SCIENCE CENTER"),
    "campus": (70, "MISS U", CHERRY, "CAMPUS STORE"),
    "castle": (71, "PYTHON", NAVY, "CASTLE TOURS"),
    "wildlife": (72, "WANDERS", JADE, "WILDLIFE"),
    "commercial": (73, "C-STREET", BROWN, "MARKET"),
    "tower": (74, "HAM BONES", NAVY, "TOWER"),
    "heres": (75, "HERE'S", BERRY, "DEPARTMENT STORE"),
    "land": (76, "LAND HERS", JADE, "THEATRE"),
    "shrine": (77, "A-BOO", VIOLET, "SHRINE"),
    "dreary": (78, "DREARY", NAVY, "UNIVERSITY"),
    "route": (79, "ROUTE 66", INK, "SPRINGFIELD"),
    "park": (80, "GREEN PARK", JADE, "TRAILS"),
    "stroll": (81, "HAPPY STROLL", JADE, "GARDEN"),
    "marina": (82, "BOAT RENTAL", SKY, "FELLOWS LAKE"),
    "cheese": (83, "DAIRY", BROWN, "COLD STORAGE"),
    "arcade": (84, "TILT CITY", VIOLET, "ARCADE"),
}
DETAILS = {
    "soda": (85, "FOUNTAIN", CHERRY),
    "tray": (86, "TRAYS", JADE),
    "slice": (87, "HOT SLICES", CHERRY),
    "cones": (88, "ICE CREAM", BERRY),
    "lunch": (89, "Lunch table", JADE),
    "palm": (90, "Palm", JADE),
    "cabinet": (91, "STAR RUN", VIOLET),
    "booth": (92, "Ticket booth", CHERRY),
    "tapes": (93, "Tapes", NAVY),
    "locker": (94, "Lockers", SKY),
    "cheesewheel": (95, "Cheese rack", BROWN),
    "baggage": (96, "Baggage", JADE),
    "trolley": (97, "Freight trolley", ORANGE),
    "coffeeurn": (98, "Urns", BROWN),
    "display": (99, "Glass case", JADE),
    "pylon": (100, "Mall clock", NAVY),
    "post": (101, "Ticket queue", CHERRY),
    "baskets": (102, "Baskets", JADE),
    "bread": (103, "Bakery", BROWN),
    "fountain": (104, "Court fountain", SKY),
}
ALL = {**MENUS, **CARTS, **WINDOWS, **BOARDS, **DETAILS}
LABELS = {key: (row[0], row[1]) for key, row in ALL.items()}


def face(key):
    _, title, color, *extra = ALL[key]
    if key in DETAILS and key not in ("soda", "cabinet", "pylon"):
        return None
    h = 300 if key in MENUS else 205 if key in BOARDS else 112
    if key in ("cabinet", "pylon"):
        h = 384
    img = Image.new("RGBA", (384, h), color)
    d = ImageDraw.Draw(img)
    d.rectangle((5, 5, 378, h - 6), outline=GOLD, width=5)
    if key == "pylon":
        import math

        d.ellipse((20, 20, 364, 364), fill=CREAM, outline=INK, width=9)
        for i in range(12):
            x, y = math.cos(i * math.pi / 6), math.sin(i * math.pi / 6)
            d.line((192 + x * 130, 192 + y * 130, 192 + x * 151, 192 + y * 151), INK, 9)
        d.line((118, 135, 192, 192, 303, 112), INK, 12)
        return img
    if key == "cabinet":
        d.rectangle((14, 14, 370, 370), fill=INK)
        for i in range(80):
            x, y = 20 + (i * 37) % 340, 25 + (i * 71) % 330
            d.rectangle((x, y, x + 3, y + 3), WHITE)
        d.polygon(((192, 182), (125, 295), (192, 261), (259, 295)), fill=SKY, outline=WHITE)
        d.rectangle((181, 270, 202, 311), ORANGE)
    art.text_block(
        img, [title], "black" if key not in BOARDS else "serif", (16, 13, 368, 95), WHITE, shadow=INK
    )
    if key in MENUS:
        d.rectangle((14, 103, 370, 286), fill=CREAM)
        for i, (dish, price) in enumerate(zip(extra[0], ("$2.95", "$1.75", "$0.95"), strict=True)):
            y = 112 + i * 56
            art.text_block(img, [dish], "sans", (22, y, 251, y + 39), INK)
            art.text_block(img, [price], "black", (268, y, 359, y + 39), color)
    elif key in BOARDS:
        d.rectangle((17, 111, 367, 186), fill=CREAM)
        art.text_block(img, [extra[0]], "sans", (23, 117, 361, 178), INK)
    return img


def fixture(key, box):
    color = ALL[key][2]

    def slab(z, h, c, w=0.47, d=0.41):
        box(-w, -d, z, w, d, z + h, c)

    def badge(z, h, depth=0.44):
        # Sign drums read from every approach, including the food court's north-facing counters.
        box(-depth, -depth, z, depth, depth, z + h, color, key, "all")

    def base(c=color):
        slab(0, 0.11, INK)
        slab(0.11, 0.72, c, 0.45, 0.38)
        for z in (0.15, 0.74):
            slab(z, 0.033, CREAM, 0.46, 0.39)
        slab(0.83, 0.08, CREAM, 0.49, 0.44)

    def post(x, y, z, h, c=INK):
        box(x - 0.035, y - 0.035, z, x + 0.035, y + 0.035, z + h, c)

    def drinks(z):
        for i, c in enumerate((CHERRY, SKY, ORANGE)):
            x = -0.27 + i * 0.25
            box(x - 0.074, 0.03, z, x + 0.074, 0.19, z + 0.21, c)
            box(x - 0.08, 0.02, z + 0.21, x + 0.08, 0.2, z + 0.24, WHITE)
            post(x, 0.09, z + 0.24, 0.105, CHERRY)

    if key in BOARDS:
        slab(0.01, 0.1, INK, 0.45, 0.28)
        for x in (-0.34, 0.34):
            post(x, 0, 0.11, 1.47, GOLD)
        badge(1.37, 0.53, 0.46)
        slab(1.90, 0.065, GOLD)
        slab(1.965, 0.045, color, 0.43)
    elif key in MENUS:
        base()
        for x in (-0.42, 0.42):
            post(x, -0.32, 0.91, 0.66, METAL)
        badge(1.52, 0.70)
        slab(2.22, 0.065, GOLD)
        drinks(0.91)
    elif key in CARTS:
        base()
        for x in (-0.38, 0.38):
            for y in (-0.31, 0.31):
                post(x, y, 0.91, 0.93, OAK)
        for i in range(8):
            x = -0.5 + i * 0.125
            box(x, -0.5, 1.77, x + 0.125, 0.5, 1.92, color if i % 2 else CREAM)
        badge(1.92, 0.30, 0.48)
        slab(2.22, 0.05, GOLD)
        if key in ("pretzel", "popcorn", "candy"):
            for i in range(3):
                for j in range(3):
                    x, y = -0.31 + i * 0.22, -0.31 + j * 0.22
                    box(
                        x,
                        y,
                        0.92,
                        x + 0.19,
                        y + 0.19,
                        1.09 + 0.07 * ((i + j) % 3),
                        [GOLD, ORANGE, CREAM][(i + j) % 3],
                    )
        elif key in ("news", "photo"):
            for i in range(5):
                x = -0.34 + i * 0.14
                box(x, -0.2, 0.91, x + 0.12, 0.17, 1.32, (CHERRY, JADE, SKY, GOLD, INK)[i])
                box(x, 0.17, 1.19, x + 0.12, 0.19, 1.26, CREAM)
        else:
            drinks(0.91)
            for x in (-0.25, 0.03):
                box(x, -0.29, 0.91, x + 0.2, -0.05, 1.4, METAL if key == "coffee" else GOLD)
    elif key in WINDOWS:
        slab(0, 0.22, color)
        slab(0.22, 0.04, GOLD)
        for x in (-0.41, 0.41):
            for y in (-0.38, 0.38):
                post(x, y, 0.26, 1.63, color)
        for k in range(3):
            z = 0.26 + 0.48 * k
            slab(z, 0.045, CREAM, 0.43, 0.4)
            for j in range(3):
                x = -0.38 + j * 0.26
                c = (SKY, CHERRY, GOLD, LEAF, VIOLET, ORANGE)[(j + 2 * k + ALL[key][0]) % 6]
                if key == "shoes":
                    box(x, -0.04, z + 0.045, x + 0.19, 0.27, z + 0.16, c)
                    box(x, -0.14, z + 0.045, x + 0.19, 0.04, z + 0.26, c)
                    box(x, -0.14, z + 0.045, x + 0.19, 0.27, z + 0.075, WHITE)
                elif key in ("gems", "camera"):
                    box(x, -0.16, z + 0.045, x + 0.22, 0.16, z + 0.2, INK)
                    box(x + 0.05, 0.16, z + 0.08, x + 0.16, 0.22, z + 0.18, GOLD if key == "gems" else METAL)
                elif key in ("records", "books", "video"):
                    for i in range(3):
                        a = x + i * 0.075
                        box(
                            a,
                            -0.18,
                            z + 0.045,
                            a + 0.062,
                            0.2,
                            z + 0.36 - 0.035 * i,
                            art.shade(c, 1 - 0.24 * i),
                        )
                        box(a, 0.2, z + 0.21, a + 0.062, 0.215, z + 0.24, CREAM)
                elif key == "flowershop":
                    box(x, -0.1, z + 0.045, x + 0.2, 0.12, z + 0.21, OAK)
                    box(x - 0.01, -0.12, z + 0.21, x + 0.21, 0.13, z + 0.32, LEAF)
                    box(x + 0.03, -0.1, z + 0.32, x + 0.16, 0.1, z + 0.39, c)
                else:
                    for i in range(3):
                        box(
                            x,
                            -0.2,
                            z + 0.045 + i * 0.095,
                            x + 0.22,
                            0.2,
                            z + 0.13 + i * 0.095,
                            art.shade(c, 1 - 0.21 * i),
                        )
        badge(1.76, 0.30, 0.47)
        slab(2.06, 0.06, GOLD)
        slab(2.12, 0.12, color, 0.5, 0.5)
    elif key == "palm":
        slab(0, 0.36, OAK, 0.27, 0.27)
        slab(0.36, 0.08, BROWN, 0.31, 0.31)
        post(0, 0, 0.44, 0.95, BROWN)
        for i in range(3):
            w = 0.42 - i * 0.11
            z = 1.16 + 0.13 * i
            slab(z, 0.115, LEAF, w, 0.11)
            slab(z + 0.02, 0.115, JADE, 0.12, w)
    elif key == "lunch":
        slab(0.01, 0.05, INK, 0.24, 0.24)
        post(0, 0, 0.06, 0.67)
        slab(0.73, 0.07, CREAM)
        slab(0.80, 0.025, CHERRY, 0.34, 0.26)
        box(-0.24, -0.19, 0.83, 0.04, 0.02, 0.96, GOLD)
        box(0.12, -0.16, 0.83, 0.25, 0.01, 1.03, WHITE)
        box(0.11, -0.17, 1.03, 0.26, 0.02, 1.06, CHERRY)
    elif key == "cabinet":
        slab(0, 0.88, VIOLET, 0.39, 0.34)
        slab(0.88, 0.10, INK, 0.43, 0.41)
        for i, c in enumerate((CHERRY, GOLD, JADE)):
            x = -0.21 + 0.18 * i
            box(x, 0.27, 0.98, x + 0.09, 0.36, 1.02, c)
        badge(1.04, 0.74, 0.36)
        slab(1.78, 0.15, VIOLET, 0.43, 0.42)
        slab(1.93, 0.04, SKY, 0.44, 0.43)
    elif key == "pylon":
        slab(0, 0.18, NAVY)
        slab(0.18, 1.25, JADE, 0.18, 0.18)
        badge(1.43, 0.8, 0.4)
        slab(2.23, 0.08, GOLD)
    elif key == "post":
        slab(0, 0.07, INK, 0.14, 0.14)
        post(0, 0, 0.07, 0.84, GOLD)
        slab(0.91, 0.12, CHERRY, 0.08, 0.08)
    elif key == "fountain":
        slab(0, 0.28, NAVY, 0.5, 0.5)
        slab(0.28, 0.06, SKY, 0.5, 0.5)
        for i in range(3):
            slab(0.34 + i * 0.28, 0.25, CREAM, 0.35 - 0.11 * i, 0.35 - 0.11 * i)
            slab(0.59 + i * 0.28, 0.03, (101, 197, 220), 0.4 - 0.11 * i, 0.4 - 0.11 * i)
    elif key in ("tapes", "locker", "cheesewheel"):
        for j in range(4):
            z = 0.42 * j
            slab(z, 0.06, BROWN if key == "cheesewheel" else INK)
            count = 2 if key != "tapes" else 9
            for i in range(count):
                x = -0.42 + i * 0.84 / count
                c = (
                    GOLD
                    if key == "cheesewheel"
                    else SKY
                    if key == "locker"
                    else (VIOLET, JADE, CHERRY, INK)[(j + i) % 4]
                )
                box(x, -0.29, z + 0.06, x + 0.8 / count, 0.28, z + 0.42, c)
                box(x, 0.28, z + 0.27, x + 0.75 / count, 0.30, z + 0.32, CREAM)
        slab(1.68, 0.06, INK)
    elif key in ("baggage", "baskets", "trolley"):
        slab(0.1, 0.12, METAL)
        for x in (-0.33, 0.33):
            post(x, -0.33, 0.22, 0.99, GOLD)
        box(-0.36, -0.37, 1.19, 0.36, -0.29, 1.25, INK)
        for j in range(3):
            slab(0.22 + j * 0.26, 0.24, (BROWN, OAK, color)[j], 0.39 - 0.05 * j, 0.32)
            box(-0.09, 0.32, 0.3 + j * 0.26, 0.09, 0.36, 0.37 + j * 0.26, GOLD)
    else:
        base()
        if key == "soda":
            slab(0.91, 0.55, METAL, 0.36, 0.26)
            badge(1.46, 0.25, 0.38)
            drinks(0.91)
        elif key == "tray":
            for i in range(8):
                slab(0.91 + 0.036 * i, 0.026, JADE if i % 2 else INK, 0.34, 0.26)
        elif key == "coffeeurn":
            for x in (-0.32, 0.02):
                box(x, -0.2, 0.91, x + 0.26, 0.2, 1.38, METAL)
                box(x, 0.2, 1.12, x + 0.23, 0.26, 1.25, INK)
        else:
            for z in (0.91, 1.2):
                slab(z, 0.032, METAL)
                for j in range(4):
                    x = -0.40 + j * 0.21
                    c = (GOLD, CHERRY, CREAM, LEAF)[j] if key == "cones" else OAK if key == "bread" else GOLD
                    box(x, -0.27, z + 0.04, x + 0.17, 0.26, z + 0.16, c)
            for x in (-0.43, 0.43):
                post(x, 0.31, 0.91, 0.61)
                post(x, -0.31, 0.91, 0.61)
            slab(1.52, 0.06, color)
