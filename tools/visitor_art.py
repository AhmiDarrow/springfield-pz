"""Paired isometric and Viewpoint geometry for the visitor buildings."""

import sgf_art as art
from PIL import Image, ImageDraw

GOLD = (225, 171, 76)
MILK = (247, 234, 195)
WOOD = (123, 76, 46)
DARK = (44, 38, 40)
PINE = (29, 85, 66)
RED = (170, 47, 44)
BLUE = (30, 71, 98)
JADE = (43, 124, 112)
IRON = (86, 101, 111)
WATER = (86, 177, 192)
PLUM = (102, 53, 88)
BRICK = (148, 71, 51)
VENUES = {
    "orrery": ("DREARY U", "OBSERVATORY", PLUM, GOLD),
    "keep": ("PYTHON", "CASTLE TOURS", BLUE, GOLD),
    "rookery": ("WANDERS", "BIRD RESCUE", PINE, MILK),
    "orchids": ("HAPPY STROLL", "GLASSHOUSE", JADE, (255, 170, 174)),
    "lookout": ("GREEN PARK", "RANGER POST", PINE, GOLD),
    "tubeRadio": ("SIGNAL 66", "RADIO HOUR", RED, MILK),
    "fuelPump": ("NORTH 66", "MOTOR WORKS", BLUE, (247, 145, 56)),
    "jukebox": ("WEST 66", "MALT SHOP", RED, WATER),
    "packFrame": ("McDANIEL", "TRAIL LODGE", BRICK, MILK),
    "espresso": ("LAKE BEAN", "COFFEE HOUSE", PLUM, MILK),
    "lifering": ("FELLOWS", "SWIM CLUB", BLUE, MILK),
    "sailboat": ("EAST PIER", "SAILING SCHOOL", JADE, GOLD),
}
LABELS = {}
PASSABLE = set()
for index, (key, (name, subtitle, *_)) in enumerate(VENUES.items()):
    for j, suffix in enumerate(("", "_crest", "_awning")):
        LABELS[key + suffix] = (
            403 + 3 * index + j,
            name + " " + subtitle + (" exhibit", " crest", " awning")[j],
        )
        if j:
            PASSABLE.add(key + suffix)


def face(key):
    if not key.endswith("_crest"):
        return None
    title, subtitle, base, accent = VENUES[key.split("_")[0]]
    im = Image.new("RGBA", (512, 320), base)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, 505, 313), radius=18, outline=accent, width=8)
    d.polygon([(230, 58), (256, 22), (282, 58), (256, 78)], accent)
    for x in [34, 298]:
        d.rectangle((x, 47, x + 176, 52), fill=accent)
    art.text_block(im, [title], "black", (25, 86, 487, 202), MILK)
    art.text_block(im, [subtitle], "sans", (34, 220, 478, 279), accent)
    return im


def fixture(key, box):
    kind = key.split("_")[0]
    _, _, base, accent = VENUES[kind]

    def b(x, y, z, w, d, h, c, f=None):
        box(x - w / 2, y - d / 2, z, x + w / 2, y + d / 2, z + h, c, f, "south")

    if key.endswith(("_pier", "_cornice", "_finial")):
        return architecture(kind, key.split("_")[1], b)
    if key.endswith("_crest"):
        b(0, -0.41, 0.09, 0.94, 0.12, 2.22, WOOD)
        for i in range(8):
            b(i * 0.12 - 0.42, -0.33, 0.17, 0.106, 0.06, 2.07, base if i % 2 else DARK)
        b(0, -0.26, 1.06, 0.98, 0.13, 0.66, accent)
        b(0, -0.18, 1.08, 0.95, 0.04, 0.62, base, key)
        for z in [0.1, 0.84, 2.15]:
            b(0, -0.29, z, 0.99, 0.16, 0.068, accent)
        return
    if key.endswith("_awning"):
        if kind in ("keep", "orrery", "lookout", "rookery", "packFrame", "sailboat"):
            b(0, 0, 2.33, 1, 0.98, 0.14, base)
            b(0, 0.44, 2.15, 1, 0.11, 0.19, IRON if kind == "keep" else WOOD)
            b(0, 0.44, 2.11, 1, 0.12, 0.045, accent)
            return
        for i in range(6):
            c = base if i % 3 else accent
            for j in range(3):
                b(
                    (i - 2.5) / 6,
                    -0.32 + 0.31 * j,
                    2.37 - 0.095 * j,
                    0.167,
                    0.32,
                    0.085,
                    c,
                )
            b((i - 2.5) / 6, 0.45, 2.04, 0.167, 0.06, 0.2, c)
        return

    def plinth():
        b(0, 0, 0, 0.91, 0.72, 0.12, DARK)
        b(0, 0, 0.12, 0.83, 0.64, 0.58, base)
        b(0, 0, 0.7, 0.94, 0.75, 0.09, WOOD)
        b(0, 0.33, 0.38, 0.53, 0.04, 0.17, accent)

    if kind == "orrery":
        plinth()
        b(0, 0, 0.79, 0.09, 0.09, 1.04, GOLD)
        for i, (x, y, c) in enumerate(
            [
                (-0.36, 0, WATER),
                (0.32, 0.18, RED),
                (-0.24, -0.23, MILK),
                (0.28, -0.16, BLUE),
            ]
        ):
            z = 0.94 + i * 0.21
            b(x / 2, 0, z, abs(x), 0.038, 0.038, GOLD)
            if y:
                b(x, y / 2, z, 0.038, abs(y), 0.038, GOLD)
            b(x, y, z - 0.06, 0.14, 0.14, 0.14, c)
        b(0, 0, 1.74, 0.27, 0.27, 0.27, GOLD)
        b(0, 0, 1.8, 0.32, 0.32, 0.15, MILK)
    elif kind == "keep":
        plinth()
        b(0, 0, 0.79, 0.75, 0.58, 0.36, IRON)
        b(0, 0.3, 0.79, 0.17, 0.04, 0.27, DARK)
        for x in [-0.33, 0.33]:
            for y in [-0.25, 0.25]:
                b(x, y, 0.8, 0.2, 0.2, 0.59, (163, 158, 143))
                for u in [-0.07, 0.07]:
                    for v in [-0.07, 0.07]:
                        b(x + u, y + v, 1.39, 0.06, 0.06, 0.09, IRON)
        b(0, -0.08, 1.13, 0.32, 0.29, 0.44, MILK)
        for i in range(4):
            b(0, -0.08, 1.57 + i * 0.065, 0.41 - i * 0.09, 0.39 - i * 0.09, 0.07, RED)
        b(0, -0.08, 1.8, 0.025, 0.025, 0.34, WOOD)
        b(0.105, -0.08, 1.99, 0.2, 0.03, 0.14, GOLD)
    elif kind == "rookery":
        b(0, 0, 0, 0.82, 0.62, 0.16, WOOD)
        for x, z in [(-0.21, 1.28), (0.2, 0.85)]:
            b(x, 0, 0.15, 0.12, 0.12, z - 0.15, WOOD)
            b(x, 0, z, 0.37, 0.38, 0.43, GOLD)
            b(x, 0.2, z + 0.17, 0.13, 0.03, 0.14, DARK)
            b(x, 0.26, z + 0.09, 0.06, 0.2, 0.04, WOOD)
            for i in range(3):
                b(x, 0, z + 0.43 + 0.065 * i, 0.44 - 0.13 * i, 0.5, 0.076, RED)
            b(x + 0.07, 0.29, z + 0.14, 0.13, 0.12, 0.15, BLUE)
            b(x - 0.02, 0.29, z + 0.23, 0.065, 0.07, 0.04, GOLD)
    elif kind == "orchids":
        for j in range(2):
            z = 0.45 + j * 0.55
            y = 0.21 - j * 0.42
            for x in [-0.37, 0.37]:
                b(x, y, 0, 0.07, 0.32, z, WOOD)
            b(0, y, z, 0.94, 0.38, 0.08, WOOD)
            for i in range(3):
                x = (i - 1) * 0.31
                b(x, y, z + 0.08, 0.24, 0.22, 0.23, BRICK)
                b(x, y, z + 0.32, 0.03, 0.03, 0.4, PINE)
                for a in [-1, 1]:
                    b(x + a * 0.064, y, z + 0.4, 0.13, 0.1, 0.07, JADE)
                    b(
                        x + a * 0.06,
                        y,
                        z + 0.67,
                        0.1,
                        0.14,
                        0.17,
                        [accent, PLUM, MILK][(i + j) % 3],
                    )
                b(x, y + 0.06, z + 0.68, 0.08, 0.08, 0.1, GOLD)
    elif kind == "lookout":
        plinth()
        for x in [-0.24, 0.24]:
            for y in [-0.22, 0.22]:
                b(x, y, 0.78, 0.06, 0.06, 0.8, WOOD)
        for z in [1.04, 1.47]:
            b(0, 0, z, 0.64, 0.62, 0.05, WOOD)
        b(0, 0, 1.52, 0.56, 0.54, 0.32, MILK)
        b(0, 0, 1.64, 0.58, 0.56, 0.13, BLUE)
        for i in range(3):
            b(0, 0, 1.84 + i * 0.07, 0.77 - i * 0.24, 0.72 - i * 0.21, 0.08, PINE)
    elif kind == "tubeRadio":
        plinth()
        b(0, 0, 0.79, 0.83, 0.49, 0.66, WOOD)
        b(-0.17, 0.255, 1, 0.39, 0.035, 0.36, DARK)
        for i in range(5):
            b(-0.33 + i * 0.08, 0.28, 1, 0.025, 0.044, 0.36, GOLD)
        b(0.21, 0.26, 1.17, 0.29, 0.035, 0.16, MILK)
        b(0.16, 0.28, 1.17, 0.022, 0.02, 0.16, RED)
        for x in [0.13, 0.3]:
            b(x, 0.28, 0.92, 0.09, 0.09, 0.09, DARK)
        b(0.28, -0.16, 1.45, 0.025, 0.025, 0.65, IRON)
    elif kind == "fuelPump":
        b(0, 0, 0, 0.8, 0.7, 0.14, DARK)
        b(0, 0, 0.14, 0.58, 0.47, 1.53, RED)
        b(0, 0, 1.09, 0.67, 0.54, 0.52, MILK)
        b(0, 0.29, 1.24, 0.49, 0.05, 0.2, DARK)
        for i in range(4):
            b(-0.15 + i * 0.1, 0.32, 1.29, 0.06, 0.02, 0.11, MILK)
        b(0, 0, 1.67, 0.16, 0.16, 0.12, IRON)
        b(0, 0, 1.79, 0.4, 0.22, 0.34, GOLD)
        for x in [0.32, 0.45]:
            b(x, 0, 0.39, 0.045, 0.05, 0.88, DARK)
        b(0.385, 0, 0.35, 0.175, 0.05, 0.07, DARK)
        b(0.4, 0, 1.22, 0.14, 0.13, 0.21, IRON)
    elif kind == "jukebox":
        b(0, 0, 0, 0.83, 0.59, 1.39, WOOD)
        for i in range(3):
            b(0, 0, 1.39 + i * 0.08, 0.79 - i * 0.17, 0.58, 0.08, RED)
        for x in [-0.34, 0.34]:
            b(x, 0.32, 0.1, 0.12, 0.08, 1.31, GOLD)
            b(x, 0.37, 0.24, 0.05, 0.04, 1.06, WATER)
        b(0, 0.31, 0.85, 0.52, 0.08, 0.42, DARK)
        for i in range(5):
            b(0, 0.36, 0.91 + i * 0.064, 0.43, 0.02, 0.038, MILK)
            b((i - 2) * 0.102, 0.315, 0.17, 0.042, 0.05, 0.53, GOLD)
    elif kind == "packFrame":
        for x in [-0.38, 0.38]:
            b(x, 0, 0, 0.07, 0.43, 1.94, IRON)
        for z, c in [(0.08, RED), (0.96, PINE)]:
            b(0, 0, z, 0.8, 0.54, 0.08, WOOD)
            b(0, 0, z + 0.08, 0.53, 0.37, 0.58, c)
            b(0, 0.19, z + 0.12, 0.42, 0.12, 0.26, WOOD)
            b(0, 0, z + 0.66, 0.69, 0.38, 0.2, MILK)
            for x in [-0.18, 0.18]:
                b(x, 0, z + 0.42, 0.045, 0.42, 0.46, DARK)
    elif kind == "espresso":
        plinth()
        b(0, -0.13, 0.79, 0.8, 0.29, 0.65, IRON)
        b(0, 0, 1.22, 0.84, 0.57, 0.25, RED)
        for x in [-0.22, 0.22]:
            b(x, 0.19, 1.13, 0.16, 0.16, 0.1, DARK)
            b(x, 0.17, 0.8, 0.16, 0.16, 0.19, MILK)
            b(x, 0.3, 1.3, 0.09, 0.045, 0.085, GOLD)
        for i in range(4):
            b(i * 0.18 - 0.27, 0, 1.47, 0.14, 0.14, 0.14, MILK)
    elif kind == "lifering":
        for x in [-0.33, 0.33]:
            b(x, 0, 0, 0.08, 0.38, 1.89, WOOD)
        for z in [0.37, 1.54]:
            b(0, 0, z, 0.91, 0.17, 0.12, BLUE)
        for z in [0.68, 1.34]:
            b(0, 0.2, z, 0.68, 0.18, 0.16, RED)
            b(0, 0.2, z, 0.21, 0.19, 0.17, MILK)
        for x in [-0.32, 0.32]:
            b(x, 0.2, 0.79, 0.16, 0.18, 0.62, RED)
            b(x, 0.2, 0.99, 0.17, 0.19, 0.17, MILK)
    else:
        plinth()
        for i in range(3):
            b(
                0,
                0,
                0.79 + i * 0.074,
                0.59 + i * 0.16,
                0.33,
                0.08,
                BLUE if i < 2 else RED,
            )
        b(0, 0, 1, 0.04, 0.05, 1.15, WOOD)
        for i in range(9):
            w = 0.36 - 0.036 * i
            for side in [-1, 1]:
                b(
                    side * (0.04 + w / 2),
                    0,
                    1.09 + i * 0.1,
                    w,
                    0.04,
                    0.101,
                    MILK if side == 1 else WATER,
                )
        b(0.095, 0, 2, 0.19, 0.05, 0.12, RED)


for index, key in enumerate(VENUES):
    for j, style in enumerate(("_pier", "_cornice", "_finial")):
        LABELS[key + style] = (439 + 3 * index + j, VENUES[key][0] + " " + style[1:])
        if style != "_pier":
            PASSABLE.add(key + style)


def architecture(kind, style, b):
    _, _, base, accent = VENUES[kind]
    stone = (136, 136, 137)
    if style == "pier":
        if kind == "keep":
            for i in range(10):
                b(0, 0, i * 0.25, 0.87, 0.84, 0.24, stone if i % 2 else IRON)
            for z in [0.06, 1.97, 2.38]:
                b(0, 0, z, 0.98, 0.94, 0.12, DARK)
            b(0, 0.44, 1.24, 0.14, 0.05, 0.54, DARK)
        elif kind in ("fuelPump", "jukebox", "tubeRadio"):
            for z, h, c in [(0, 0.45, base), (0.45, 1.47, IRON), (1.92, 0.56, base)]:
                b(0, 0, z, 0.36, 0.37, h, c)
            for z in [0.3, 0.52, 1.82, 2.18]:
                b(0, 0, z, 0.41, 0.42, 0.08, accent)
            b(0, 0.2, 0.62, 0.09, 0.06, 1.08, MILK)
        elif kind == "orrery":
            for z in [0, 2.12]:
                b(0, 0, z, 0.78, 0.75, 0.31, MILK)
                b(0, 0, z + 0.14, 0.87, 0.82, 0.095, GOLD)
            b(0, 0, 0.3, 0.49, 0.49, 1.84, MILK)
            for x in [-0.19, 0, 0.19]:
                b(x, 0.26, 0.3, 0.07, 0.06, 1.8, (197, 169, 130))
        else:
            b(0, 0, 0, 0.47, 0.47, 0.51, stone)
            b(
                0,
                0,
                0.51,
                0.24,
                0.24,
                1.96,
                base if kind in ("lifering", "sailboat", "orchids") else WOOD,
            )
            for z in [0.5, 1.89, 2.29]:
                b(0, 0, z, 0.35, 0.35, 0.1, accent)
            b(0, 0.21, 1.51, 0.23, 0.22, 0.35, MILK)
            b(0, 0.21, 1.87, 0.3, 0.28, 0.07, DARK)
    elif style == "cornice":
        if kind == "keep":
            b(0, 0, 0, 1, 0.88, 0.56, stone)
            b(0, 0, 0.54, 1, 0.92, 0.09, DARK)
            b(0, 0, 0.63, 0.52, 0.88, 0.46, stone)
        elif kind == "orrery":
            b(0, 0, 0, 1, 0.65, 0.42, MILK)
            for i in [-0.34, 0, 0.34]:
                b(i, 0.34, 0.12, 0.15, 0.08, 0.22, GOLD)
            b(0, 0, 0.42, 1, 0.76, 0.12, base)
        elif kind in ("jukebox", "tubeRadio", "fuelPump"):
            b(0, 0, 0, 1, 0.61, 0.54, base)
            for z in [0.07, 0.41]:
                b(0, 0.32, z, 1, 0.055, 0.062, accent)
            for x in [-0.32, 0, 0.32]:
                b(x, 0.32, 0.23, 0.078, 0.066, 0.078, MILK)
        else:
            b(0, 0, 0, 1, 0.5, 0.28, base)
            b(0, 0, 0.28, 1, 0.59, 0.08, accent)
    elif kind == "keep":
        for i in range(6):
            b(0, 0, 0.26 * i, 0.89, 0.89, 0.25, stone if i % 2 else IRON)
        b(0, 0, 1.54, 0.99, 0.99, 0.11, DARK)
        for x in [-0.31, 0.31]:
            for y in [-0.31, 0.31]:
                b(x, y, 1.65, 0.34, 0.34, 0.43, stone)
        b(0, 0.46, 0.61, 0.16, 0.03, 0.63, DARK)
    elif kind in (
        "tubeRadio",
        "sailboat",
        "lookout",
        "lifering",
        "packFrame",
        "rookery",
    ):
        b(0, 0, 0, 0.46, 0.46, 0.49, base)
        b(0, 0, 0.47, 0.072, 0.072, 1.92, IRON)
        if kind == "tubeRadio":
            for i in range(5):
                b(0, 0, 0.84 + i * 0.31, 0.87 - i * 0.12, 0.065, 0.052, IRON)
            b(0, 0, 2.38, 0.105, 0.105, 0.105, RED)
        else:
            for i in range(4):
                b(0.22, 0, 1.69 + 0.15 * i, 0.44, 0.06, 0.15, accent if i % 2 else base)
    elif kind == "orrery":
        b(0, 0, 0, 0.8, 0.8, 0.57, MILK)
        for i in range(6):
            b(0, 0, 0.57 + i * 0.08, 0.92 - i * 0.12, 0.92 - i * 0.12, 0.081, JADE)
        b(0, 0, 1.04, 0.09, 0.09, 0.64, GOLD)
        b(0, 0, 1.68, 0.18, 0.18, 0.18, GOLD)
    else:
        b(0, 0, 0, 0.82, 0.6, 0.74, base)
        for z in [0.35, 0.74]:
            b(0, 0, z, 0.91, 0.65, 0.08, accent)
        b(0, 0, 0.82, 0.57, 0.47, 0.38, base)
        b(0, 0, 1.2, 0.68, 0.58, 0.08, accent)
