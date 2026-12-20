"""Build the visitor district overlay on a copy of the Metro Repairs lots."""

import json
import shutil
import sys
from pathlib import Path

import city_landmarks as city
import polish_house_lots as lots
import restamp_lots
import town_stations as town
import visitor_art as art

# west, north, dimensions, room, floor, sign, back counter, side displays
SITES = {
    "orrery": (
        52330,
        46319,
        16,
        13,
        "library",
        11,
        "dreary",
        "telescope coretray bookcart optics",
        "maps shelf_1 books library_n",
    ),
    "keep": (
        53930,
        45496,
        16,
        13,
        "giftstore",
        42,
        "castle",
        "bell gifts bookcart gems",
        "timber maps bookcart display",
    ),
    "rookery": (
        51663,
        51202,
        12,
        10,
        "clinic",
        41,
        "wildlife",
        "duck optics maps rescue",
        "creels firstaid duck books",
    ),
    "orchids": (
        53830,
        48292,
        14,
        11,
        "gardenstore",
        0,
        "stroll",
        "bouquets flowershop flowers baskets",
        "palm bouquets wrapping flowers",
    ),
    "lookout": (
        54258,
        50845,
        10,
        9,
        "office",
        40,
        "park",
        "optics maps rescue trailboots",
        "radio rolls firstaid packs",
    ),
    "tubeRadio": (
        52711,
        47539,
        10,
        7,
        "office",
        11,
        "route",
        "headphones recordbin radio tapes",
        "filmreels camera records books",
    ),
    "fuelPump": (
        55241,
        44078,
        14,
        11,
        "mechanic",
        42,
        "route",
        "gauge hoses lanterns rescue",
        "icebin trolley firstaid baggage",
    ),
    "jukebox": (
        50286,
        47597,
        12,
        10,
        "restaurantdining",
        17,
        "route",
        "sodaTap pieshelf coffeeurn candy",
        "pie soda records tray",
    ),
    "packFrame": (
        50604,
        37399,
        12,
        10,
        "camping",
        40,
        "trail",
        "trailboots campstove packFrame lanterns",
        "maps rolls creels optics",
    ),
    "espresso": (
        59525,
        35233,
        12,
        10,
        "restaurantdining",
        0,
        "coffee",
        "pieshelf bread coffeeurn tray",
        "sodaTap bread baskets pie",
    ),
    "lifering": (
        59830,
        35351,
        12,
        10,
        "lockerroom",
        5,
        "locker",
        "floatvest towels firstaid locker",
        "towels locker rescue locker",
    ),
    "sailboat": (
        60164,
        35532,
        12,
        10,
        "fishing",
        41,
        "marina",
        "paddles floatvest rods lures",
        "maps creels coolers duck",
    ),
}
GROUND = ("blends_natural_01_", "blends_grassoverlays", "e_", "vegetation_", "d_")


def sprite(k):
    if k in art.LABELS:
        return city.PREFIX + str(art.LABELS[k][0])
    if k == "shelf_1":
        return "furniture_shelving_01_40"
    if k not in city.LABELS and not k.startswith(
        (
            "furniture_",
            "fixtures_",
            "vegetation_",
            "lighting_",
            "walls_",
            "location_",
            "industry_",
            "construction_",
        )
    ):
        raise ValueError(k)
    return city.sprite(k)


def build(c, kind):
    x, y, w, h, room, finish, sign, items, side = SITES[kind]
    mid = w // 2
    ox, oy = x - c.x, y - c.y
    assert 1 <= ox and 2 <= oy and ox + w + 1 < 256 and oy + h + 2 < 256

    def read(i, j, z=0):
        return c.tiles(x + i, y + j, z)

    def write(i, j, v, z=0, rid=lots.NONE_ROOM):
        lots._put(c.s, c.names, c.ids, ox + i, oy + j, z, rid, v, True)

    def add(i, j, k):
        c.add(x + i, y + j, sprite(k))

    apron = "floors_exterior_tilesandstone_01_4"
    for i in range(-1, w + 1):
        for j in range(-1, h + 2):
            if (
                any(not n.startswith(GROUND) for n in read(i, j))
                or read(i, j, 1)
                or read(i, j, -1)
            ):
                raise ValueError((kind, x + i, y + j, read(i, j)))
            write(
                i,
                j,
                [apron if j in (-1, h, h + 1) else town.GRASS],
            )
    # Match the compiler's ground coverage for every chunk touched by a roof.
    for i in range(ox // 8 * 8, (ox + w) // 8 * 8 + 8):
        for j in range(oy // 8 * 8, (oy + h - 1) // 8 * 8 + 8):
            if not c.s.get((i, j, 0)):
                write(i - ox, j - oy, [town.GRASS])
    rid = town._new_room(c.h, room, [(ox + 1, oy + 1, w - 1, h - 1)])
    c.h["buildings"].append([rid])
    floor = {}
    town._fill(floor, 1, 1, w - 1, h - 1, rid)
    extras = {
        (mid, 0): city.GLASS[0],
        (mid + 1, 0): city.GLASS[1],
        (mid - 1, 0): (lots.WOOD_N, "lighting_indoor_01_0"),
    }
    for i in [1, 2, w - 2, w - 1]:
        extras[i, 0] = ("walls_commercial_01_65",)
    town._paint(c.s, c.names, c.ids, c.h, ox, oy, w, h, floor, extras)
    for i in range(w):
        for j in range(h):
            v = read(i, j)
            border = i in (0, w - 1) or j in (0, h - 1)
            v[0] = (
                f"floors_interior_tilesandwood_01_{42 if border and finish != 42 else finish}"
            )
            if i == 0 and j in (2, h - 3):
                v[1] = "walls_commercial_01_64"
            if kind == "orchids" and i == 0 and 2 <= j <= h - 3:
                v[1] = "walls_commercial_01_64"
            write(i, j, v, 0, rid)
            if i == 0 and j in (1, h - 2):
                add(i, j, "sconce_w")
            if i == 0 and j == h // 2:
                add(i, j, "lighting_indoor_01_1")
        if i in (mid, mid + 1):
            write(i, h, [apron, *city.GLASS[i - mid]])
        elif i in (1, 2, w - 2, w - 1) or kind == "orchids" and i > 0:
            write(i, h, [apron, "walls_commercial_01_65"])
    for j in range(2, h - 1):
        if j in (2, h - 3) or kind == "orchids":
            write(w, j, [town.GRASS, "walls_commercial_01_64"])
    # Trim and the entrance portico are fixed to the outside of the south wall.
    materials = {
        "orrery": ("exterior_house_02", 48),
        "keep": ("commercial_03", 32),
        "rookery": ("exterior_wooden_01", 64),
        "orchids": ("commercial_01", 48),
        "lookout": ("exterior_wooden_01", 0),
        "tubeRadio": ("commercial_03", 16),
        "fuelPump": ("commercial_03", 48),
        "jukebox": ("exterior_house_01", 16),
        "packFrame": ("exterior_house_02", 80),
        "espresso": ("exterior_house_02", 32),
        "lifering": ("exterior_house_01", 32),
        "sailboat": ("exterior_house_02", 64),
    }
    sheet, start = materials[kind]
    replace = {
        tile: f"walls_{sheet}_{start + index}"
        for index, tile in enumerate(
            (lots.WOOD_W, lots.WOOD_N, lots.WOOD_NW, lots.WOOD_SE)
        )
    }
    for i in range(w + 1):
        for j in range(h + 1):
            if i in (0, w) or j in (0, h):
                v = read(i, j)
                if any(t in replace for t in v):
                    write(
                        i,
                        j,
                        [replace.get(t, t) for t in v],
                        0,
                        rid if i < w and j < h else lots.NONE_ROOM,
                    )
    # Match each parapet to the character of its venue.
    ends = {0, w - 1}
    if kind in ("tubeRadio", "sailboat", "lookout", "lifering", "packFrame", "rookery"):
        ends = {mid - 2}
    elif kind == "keep":
        ends = {0, 1, w - 2, w - 1}
    elif kind in ("espresso", "orchids", "jukebox"):
        ends = {mid, mid + 1}
    for i in range(w):
        if i in ends and i in (0, w - 1):
            add(i, h, kind + "_pier")
        if kind in ("lookout", "packFrame", "sailboat", "rookery") and i not in range(
            mid - 2, mid + 4
        ):
            continue
        c.add(x + i, y + h, sprite(kind + ("_finial" if i in ends else "_cornice")), 1)
    for i in [mid - 1, mid + 2]:
        add(i, h, kind + "_pier")
    if kind == "keep":
        for i in [0, 1, w - 2, w - 1]:
            for j in [0, 1, h - 1]:
                c.add(x + i, y + j, sprite("keep_finial"), 1)
    for i in range(mid - 2, mid + 4):
        add(i, h, kind + "_awning")
    for i in [0, w - 1]:
        add(
            i,
            h + 1,
            "palm" if kind in ("orchids", "lifering", "espresso") else "flowers",
        )
    add(mid - 2, h, kind + "_crest")
    add(mid + 3, h, "sconce_n")
    add(1, -1, sign)
    add(mid - 1, 1, kind)
    add(mid - 2, 0, kind + "_crest")
    add(mid + 2, 0, "sconce_n")
    for i in range(1, w - 1):
        if i not in (mid - 2, mid - 1, mid, mid + 1, mid + 2, 1, 2, w - 2):
            add(i, 0, "battens_n")
    for i, k in zip([1, 2, w - 3, w - 2], items.split(), strict=True):
        add(i, 1, k)
    for j, k in enumerate(side.split(), 2):
        add(w - 1, j, k)
    for j in range(2, h - 1, 3):
        add(0, j, "furniture_shelving_01_2")
    add(w - 2, h - 1, "till")
    add(w - 3, h - 1, town.COUNTER)
    add(1, h - 1, "vegetation_indoor_01_11")
    # Workbenches, seating, displays and classroom rows face the central aisle.
    for j in range(3, h - 2, 3):
        for i in [2, w - 3]:
            if kind in ("espresso", "jukebox"):
                for dx, k in enumerate(
                    (
                        "furniture_seating_indoor_02_6",
                        "lunch",
                        "furniture_seating_indoor_02_4",
                    ),
                    -1,
                ):
                    add(i + dx, j, k)
            elif kind == "orrery":
                add(i, j, "location_community_school_01_32")
                add(i + 1, j, "books" if j == 3 else "location_community_school_01_32")
                add(i, j + 1, "furniture_seating_indoor_02_5")
            elif kind == "keep":
                add(i, j, "timber")
                add(i + 1, j, "gems" if i == 2 else "display")
                add(i, j + 1, "coretray" if j == 3 else "bell")
            elif kind == "orchids":
                for q, k in enumerate(("orchids", "bouquets", "flowershop")):
                    add(i + q - 1, j, k)
            elif kind == "fuelPump":
                if i == 2:
                    add(i, j, "location_business_machinery_01_16")
                    add(i + 1, j, "location_business_machinery_01_17")
                else:
                    add(i, j, "fuelPump" if j == 3 else "industry_01_23")
            elif kind == "lifering":
                for q in range(2):
                    add(i + q, j, "locker" if j == 3 else "towels")
            elif kind == "tubeRadio":
                add(i, j, "headphones" if i == 2 else "radio")
            else:
                k = {
                    "sailboat": ("floatvest", "paddles", "icebin", "rods"),
                    "lookout": ("maps", "optics", "firstaid", "packFrame"),
                    "rookery": ("rookery", "duck", "books", "rescue"),
                    "packFrame": ("campstove", "rolls", "trailboots", "packFrame"),
                }[kind]
                add(i, j, k[(0 if i == 2 else 1) + (2 if j > 3 else 0)])
    for j in range(2, h, 4):
        for i in range(1, w - 1):
            if i in (2, w - 3):
                add(i, j, "copperlamp" if kind != "fuelPump" else "cagelamp")
            elif i == mid:
                add(i, j, "oldvent")
            elif kind not in ("orchids", "lifering"):
                add(
                    i,
                    j,
                    "railbeam" if kind in ("fuelPump", "tubeRadio") else "timberbeam",
                )
    # Keep the path inside the entry doors open, including the north landing.
    assert len(read(mid + 1, 1)) == 1
    for j in range(1, h):
        assert all(
            n.startswith("floors_")
            or n in {sprite(k) for k in city.district_art.CEILING}
            for n in read(mid + 1, j)
        ), (kind, j, read(mid + 1, j))
    assert all(lots.CEILING in read(i, j, 1) for i in range(w) for j in range(h))
    return [x + mid + 1, y + h - 2, 0, x + mid - 1, y + 1]


def run(base, out):
    out.mkdir(exist_ok=True)
    cells = {}

    def cell(x, y):
        a, b = x // 256, y // 256
        if (a, b) not in cells:
            for f in [f"{a}_{b}.lotheader", f"world_{a}_{b}.lotpack"]:
                shutil.copyfile(base / f, out / f)
            cells[a, b] = city.Cell(out, a, b)
        return cells[a, b]

    poses = []
    for k, (x, y, *_) in SITES.items():
        pos = build(cell(x, y), k)
        poses.append([k, *pos])
    # Restore existing boards without disturbing the dock fittings or walls.
    c = cell(59538, 35394)
    count = 0
    for ri, r in enumerate(c.h["rooms"]):
        if r["name"] != "boathouse":
            continue
        for i, j in lots.cells_of(r["rects"]):
            v = c.s[i, j, 0]
            old = [c.names[n] for n in v[1:]]
            if not any(n.startswith("blends_") for n in old):
                continue
            tiles = ["floors_interior_tilesandwood_01_41"] + [
                n
                for n in old
                if not n.startswith(("blends_", "floors_", "vegetation_"))
            ]
            lots._put(c.s, c.names, c.ids, i, j, 0, ri, tiles, True)
            count += 1
    assert count >= 20, count
    # Move the marina signage out of the walking lane. Keep the dock approach open.
    for x, y in [(59538, 35394), (59562, 35386)]:
        v = c.s[x % 256, y % 256, 0]
        v.remove(c.ids[city.sprite("marina")])
    for x, y, k in [
        (59538, 35392, "sailboat_crest"),
        (59539, 35392, "sailboat"),
        (59536, 35396, "lifering"),
        (59538, 35395, "copperlamp"),
        (59560, 35387, "flybench"),
        (59560, 35389, "creels"),
        (59560, 35390, "rods"),
        (59560, 35388, "reelwall_w"),
        (59562, 35387, "copperlamp"),
    ]:
        c.add(x, y, sprite(k))
    c = cell(31309, 35117)
    for x, y in [(31305, 35118), (31306, 35116), (31307, 35122)]:
        v = c.s[x % 256, y % 256, 0]
        assert any(c.names[n].startswith("e_") for n in v[1:])
        v[1:] = [n for n in v[1:] if not c.names[n].startswith("e_")]
    for x in [31307, 31308]:
        for y in range(35115, 35120):
            assert all(n.startswith("blends_") for n in c.tiles(x, y, 0))
            lots._put(
                c.s,
                c.names,
                c.ids,
                x % 256,
                y % 256,
                0,
                lots.NONE_ROOM,
                ["floors_exterior_tilesandstone_01_4"],
                True,
            )
    for (a, b), c in cells.items():
        c.write()
        issues = restamp_lots.verify_cell(out, a, b)
        assert not issues, (a, b, issues)
    report = {"cells": [f"{a}_{b}" for a, b in cells], "boards": count, "poses": poses}
    (out / "sites.json").write_text(json.dumps(report, indent=2))
    print(len(cells), count)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
