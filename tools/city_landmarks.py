"""Refresh the metro's retail, visitor and industrial sites on a staged map.

Run with SPRINGFIELD_LOTS pointing at a working copy. The default is a dry run.
Use --write on a fresh build, after the lot repairs and before whole_chunks.
No cell outside the site inventory is rewritten.
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import city_fixtures as art
import district_art
import district_sites
import landmark_fixtures as first
import lots_target
import mall_interiors
import mall_merch
import polish_house_lots as lots
import town_stations as town

LABELS = {**first.LABELS, **art.LABELS, **mall_merch.LABELS, **district_art.LABELS}
PREFIX = "square_sgf_01_"
MALL = "location_shop_mall_01_22"
CHAIR = "location_shop_mall_01_"
GLASS = (
    ("fixtures_doors_frames_01_26", "fixtures_doors_02_41"),
    ("fixtures_doors_frames_01_27", "fixtures_doors_02_45"),
)

# A fixed west-to-east sequence of shops on surveyed road shoulders.
# Each floor plan has one clear two-wide door aisle. A second entrance
# faces the rear yard. Vanilla room names and shelves supply actual loot.
SHOPS = {
    (50182, 47494): ("diner", "restaurantdining", 11, 8, "coffeeurn bread till slice", "lunch"),
    (51878, 45174): ("vinyl", "musicstore", 10, 9, "records records till tapes", "records"),
    (52037, 47702): ("paper", "bookstore", 9, 9, "books till books news", "books"),
    (52509, 48587): ("film", "movierental", 11, 9, "video till tapes video", "tapes"),
    (53793, 48291): ("garden", "florist", 10, 8, "flowershop gifts till baskets", "flowershop"),
    (51473, 51341): ("arcade", "electronicstore", 11, 9, "cabinet cabinet booth popcorn", "cabinet"),
}

# Address, the public area of interest and the furnishings to look for there.
VISITS = [
    (51890, 45253, "commercial coffee bread baskets"),
    (51896, 47496, "stage booth popcorn post"),
    (52582, 48591, "campus books locker"),
    (52624, 47455, "tower pylon palm"),
    (51685, 47509, "heres fashion gems"),
    (51838, 47712, "land booth post"),
    (52267, 47524, "shrine flowers display"),
    (52320, 46330, "dreary books locker"),
    (53954, 45509, "castle display post"),
    (52048, 47638, "science display camera pylon"),
    (51672, 51247, "wildlife trail stag"),
    (53850, 48286, "stroll flowers palm"),
    (54265, 50842, "park flowers trail"),
    (52677, 47518, "route news"),
    (55244, 44064, "route coffee"),
    (50290, 47616, "route baskets"),
    (50496, 37485, "bait rods lures coolers"),
    (50624, 37482, "bait packs baskets"),
    (50620, 37411, "baggage trail"),
    (59628, 35186, "lodge baggage palm pylon"),
    (59485, 35225, "coffeeurn bread tray"),
    (59532, 35226, "coffee soda"),
    (59742, 35277, "packs coolers trail"),
    (59846, 35360, "locker baskets"),
    (59791, 35292, "lemon tray"),
    (59995, 35595, "marina rods lures"),
    (59538, 35395, "marina coolers"),
    (59562, 35388, "marina rods"),
    (60215, 35510, "lemon tray"),
    (60165, 35519, "marina baskets"),
]


def sprite(key):
    return PREFIX + str(LABELS[key][0]) if key in LABELS else key


class Cell:
    def __init__(self, folder, cx, cy):
        self.x, self.y = cx * 256, cy * 256
        self.head = folder / f"{cx}_{cy}.lotheader"
        self.pack = folder / f"world_{cx}_{cy}.lotpack"
        self.h = lots.read_header(self.head)
        self.names = self.h["names"]
        self.ids = {n: i for i, n in enumerate(self.names)}
        self.s = lots.read_pack(self.pack, self.h["lo"], self.h["hi"])
        self.version = self.s.pop("__version__")
        self.count = Counter()
        self.added = set()
        self.reserved = set()

    def tiles(self, x, y, z=0):
        return [self.names[i] for i in self.s.get((x - self.x, y - self.y, z), ())[1:]]

    def empty(self, x, y, z=0, floor=None):
        a = self.tiles(x, y, z)
        if len(a) != 1 or (x, y, z) in self.reserved:
            return False
        if floor:
            return a[0] == floor
        return a[0].startswith(("floors_", "location_shop_", "carpentry_02_", "cave_sgf_01_"))

    def near_door(self, x, y, z):
        return any(
            n.startswith(("fixtures_doors", "stairs_", "roofs_"))
            for i in range(x - 1, x + 2)
            for j in range(y - 1, y + 2)
            for n in self.tiles(i, j, z)
        )

    def add(self, x, y, key, z=0):
        lots._put(
            self.s, self.names, self.ids, x - self.x, y - self.y, z, lots.NONE_ROOM, [sprite(key)], False
        )
        self.added.add((x, y, z))
        self.count[key] += 1

    def group(self, items, floor=MALL, z=0):
        if not all(self.empty(i, j, z, floor) and not self.near_door(i, j, z) for i, j, _ in items):
            return False
        for x, y, k in items:
            self.add(x, y, k, z)
        return True

    def write(self):
        # Parse both temporary files back before installing either one.
        h = self.head.with_suffix(".lotheader.city")
        p = self.pack.with_suffix(".lotpack.city")
        h.write_bytes(lots.write_header(self.h))
        lots.write_pack(p, self.version, self.h["lo"], self.h["hi"], self.s)
        check = lots.read_header(h)
        saved = lots.read_pack(p, check["lo"], check["hi"])
        if (
            saved.pop("__version__") != self.version
            or saved != self.s
            or lots.write_header(check) != h.read_bytes()
        ):
            raise ValueError(f"round trip failed for {self.head}")
        original = self.head.read_bytes()
        os.replace(h, self.head)
        try:
            os.replace(p, self.pack)
        except OSError:
            lots.save_bytes(self.head, original)
            raise


def food(c):
    # Each opening retains clear ends. Menus stand inside the kitchens so
    # their tops do not intersect the existing suspended fascia.
    for i, key in enumerate(art.MENUS):
        west = i < 3
        x, y = (53989, 52613 + 15 * i) if west else (53996 + 13 * (i - 3), 52652)
        unit = (
            "tray",
            "soda",
            key,
            ("slice", "cones", "display")[1 if i == 6 else 0 if i == 3 else 2],
            "till",
        )
        for j, k in enumerate(unit, -2):
            u, v = (x, y + j) if west else (x + j, y)
            if c.empty(u, v):
                c.add(u, v, k)
            elif k == key and west:
                c.group([(u + 2, v, key)])
        for j in (-4, 4):
            u, v = (x + 2, y + j) if west else (x + j, y - 2)
            c.group([(u, v, "palm")])
    for x in (53995, 54006, 54019, 54031):
        for y in (52632, 52646):
            c.group([(x - 1, y, CHAIR + "41"), (x, y, "lunch"), (x + 1, y, CHAIR + "43")])
    for x in (53996, 54029):
        c.group([(x, 52629, "tray"), (x + 1, 52629, "soda"), (x + 2, 52629, "coffeeurn")])
    for x in (53993, 54033):
        c.group([(x, 52607, "palm"), (x + 1, 52607, "foodhall"), (x + 2, 52607, "palm")])
    for dx, dy, k in [
        (-2, 0, "palm"),
        (-1, 0, "lemon"),
        (0, 0, "cones"),
        (1, 0, "pretzel"),
        (2, 0, "palm"),
        (-1, 1, "tray"),
        (0, 1, "till"),
        (1, 1, "display"),
        (4, 2, "pylon"),
    ]:
        c.group([(54014 + dx, 52632 + dy, k)])
    for x in (54009, 54016, 54023):
        c.group([(x, 52644, "flowers"), (x + 1, 52644, "palm"), (x + 2, 52644, "flowers")])


def storefronts(c):
    # Identify contiguous fascia runs, including the occasional cell split.
    # Glazed displays flank the opening; the signed squares stay untouched.
    signs = set()
    rooms = {}
    for r in c.h["rooms"]:
        if r["z"] != 0:
            continue
        for a, b, w, h in r["rects"]:
            for i in range(a, a + w):
                for j in range(b, b + h):
                    rooms[i + c.x, j + c.y] = r["name"]
    for (i, j, z), a in c.s.items():
        if z == 0 and any(c.names[n].startswith("mallsigns_") for n in a[1:]):
            signs.add((i + c.x, j + c.y))
    kinds = {
        "bookstore": "books",
        "clothesstore": "fashion",
        "shoestore": "shoes",
        "jewelrystore": "gems",
        "toyshop": "toys",
        "toystore": "toys",
        "musicstore": "records",
        "electronicsstore": "camera",
        "videostore": "video",
        "optometrist": "gems",
        "aesthetic": "gifts",
        "departmentstore": "fashion",
        "giftstore": "gifts",
        "theatre": "cinema",
        "lobby": "cinema",
        "housewarestore": "display",
    }
    for x, y in sorted(signs):
        if 53988 <= x <= 54041 and 52606 <= y <= 52652:
            continue
        for dx, dy in ((1, 0), (0, 1)):
            if (x - dx, y - dy) in signs:
                continue
            n = 1
            while (x + n * dx, y + n * dy) in signs:
                n += 1
            if n < 3:
                continue
            for side in (1, -1):
                u, v = dy * side, dx * side
                room = rooms.get((x + dx + 2 * u, y + dy + 2 * v))
                if not room or room in ("hall", "foodcourt", "storage"):
                    continue
                theme = kinds.get(room, "gifts")
                before = len(c.added)
                for end in (0, n - 1):
                    px, py = x + dx * end, y + dy * end
                    if c.group([(px + u, py + v, theme)], None):
                        c.group([(px + 2 * u, py + 2 * v, "palm" if end else "display")], None)
                    c.group([(px - u, py - v, "flowers" if end else "baskets")])
                if len(c.added) > before:
                    c.count["storefronts"] += 1
                break


def mall(c):
    # Leave the original directory island and the south entrance clear.
    c.reserved.update((x, y, 0) for x in range(54258, 54271) for y in range(52592, 52599))
    c.reserved.add((54269, 52603, 0))
    if c.x in (53760, 54016) and c.y == 52480:
        food(c)
    storefronts(c)
    carts = [
        ("coffee", "bread"),
        ("photo", "camera"),
        ("pretzel", "soda"),
        ("news", "books"),
        ("candy", "display"),
        ("lemon", "cones"),
        ("popcorn", "tray"),
    ]
    # Keep two uninterrupted paths on either side of every island.
    for x, y, length, axis in [
        (53884, 52604, 81, 0),
        (53980, 52597, 274, 0),
        (54265, 52515, 269, 1),
        (53865, 52629, 110, 1),
        (54055, 52612, 54, 1),
        (54281, 52647, 46, 0),
    ]:
        for num, start in enumerate(range(0, length - 6, 19)):
            cart, side = carts[(num + x + y) % len(carts)]
            for j in range(11):
                i = start + j
                a, b = x + (1 - axis) * i, y + axis * i
                if not (c.x <= a < c.x + 256 and c.y <= b < c.y + 256):
                    continue
                if 54000 <= a <= 54022 and 52590 <= b < 52606:
                    continue
                group = [
                    (a + u, b + v, k)
                    for u, v, k in [(0, 0, cart), (1, 0, side), (0, 1, "till"), (1, 1, "baskets")]
                ]
                if all(
                    c.empty(a + u, b + v, 0, MALL) for u in range(-1, 3) for v in range(-1, 3)
                ) and c.group(group):
                    c.count["kiosks"] += 1
                    break
    for x in (53911, 53922, 53935, 53952, 53963):
        c.group([(x, 52610, "post"), (x + 1, 52610, "cinema"), (x + 2, 52610, "post")])
    for x in range(53930, 53962, 7):
        c.group([(x, 52617, "cabinet"), (x + 1, 52617, "cabinet")], None)
    for x in (53931, 53956):
        c.group([(x, 52620, "popcorn"), (x + 1, 52620, "soda"), (x + 2, 52620, "booth")], None)
    for x, y in [(54040, 52596), (54152, 52598), (54265, 52659), (53852, 52611)]:
        c.group([(x - 1, y, "palm"), (x, y, "fountain"), (x + 1, y, "palm")])


def building(c, x, y, spec):
    sign, room, w, h, goods, center = spec
    ox, oy = x - c.x, y - c.y
    # Do not bulldoze anything if the upstream ground changes.
    ground = ("blends_natural_01_", "blends_grassoverlays_01_")
    if any(
        any(not n.startswith(ground) for n in c.tiles(x + i, y + j))
        or c.tiles(x + i, y + j, 1)
        or c.tiles(x + i, y + j, -1)
        for i in range(-1, w + 2)
        for j in range(-2, h + 2)
    ):
        raise ValueError(f"{sign}: site at {x},{y} is occupied")
    mid = w // 2
    rid = town._new_room(c.h, room, [(ox + 1, oy + 1, w - 1, h - 1)])
    c.h["buildings"].append([rid])
    floor = {}
    town._fill(floor, 1, 1, w - 1, h - 1, rid)
    extras = {(mid, 0): GLASS[0], (mid + 1, 0): GLASS[1], (mid - 1, 0): (lots.WOOD_N, "lighting_indoor_01_0")}
    for xx in (1, 2, w - 2, w - 1):
        extras[xx, 0] = ("walls_commercial_01_65",)
    extras[w - 1, h - 3] = (town.SHELF,)
    for i in range(w + 1):
        for j in range(h + 1):
            if not c.tiles(x + i, y + j):
                lots._put(c.s, c.names, c.ids, ox + i, oy + j, 0, lots.NONE_ROOM, [town.GRASS], True)
    town._paint(c.s, c.names, c.ids, c.h, ox, oy, w, h, floor, extras)
    # Distinct shop finishes, with a tiled apron at the entrance.
    finish = {"diner": 0, "film": 11, "garden": 41, "vinyl": 40, "paper": 42, "arcade": 10}[sign]
    for i in range(w):
        for j in range(h):
            if 0 < j < 3 and i in (mid, mid + 1):
                continue
            tile = f"floors_interior_tilesandwood_01_{finish}"
            c.s[ox + i, oy + j, 0][1] = lots._idx(c.names, c.ids, tile)
    # Settle every ground tile in a roof chunk, including sparse map edges.
    for a in range(ox // 8 * 8, (ox + w) // 8 * 8 + 8):
        for b in range(oy // 8 * 8, (oy + h - 1) // 8 * 8 + 8):
            if not c.s.get((a, b, 0)):
                lots._put(c.s, c.names, c.ids, a, b, 0, lots.NONE_ROOM, [town.GRASS], True)
    for i in range(w):
        for j in (-2, -1):
            lots._put(
                c.s,
                c.names,
                c.ids,
                ox + i,
                oy + j,
                0,
                lots.NONE_ROOM,
                ["floors_exterior_tilesandstone_01_4"],
                True,
            )
    for i in (mid, mid + 1):
        lots._put(c.s, c.names, c.ids, ox + i, oy + h, 0, lots.NONE_ROOM, [town.GRASS, *GLASS[i - mid]], True)
    c.add(x + 1, y - 1, sign)
    c.add(x + w - 1, y - 1, "flowers" if sign == "garden" else "palm")
    for i, key in zip((1, 2, w - 3, w - 2), goods.split(), strict=True):
        c.add(x + i, y + 1, key)
    c.add(x + 1, y + h - 1, "till")
    c.add(x + 2, y + h - 1, sign)
    for j in range(3, h - 1, 3):
        if sign == "diner":
            for i in (2, w - 3):
                for dx, k in [(-1, CHAIR + "41"), (0, "lunch"), (1, CHAIR + "43")]:
                    c.add(x + i + dx, y + j, k)
        elif sign == "arcade":
            for i in (1, 2, 3, w - 3, w - 2):
                c.add(x + i, y + j, center)
        else:
            for i in (1, 2, w - 3):
                c.add(
                    x + i,
                    y + j,
                    center
                    if i != 2
                    else {"film": "video", "garden": "palm", "paper": "coffee", "vinyl": "tapes"}[sign],
                )
    # A working supply shelf remains by the rear, with merchandise along
    # the opposite wall. Keep both lanes of the entrance aisle open.
    wall = {
        "diner": "coffeeurn soda bread tray",
        "film": "video tapes photo video",
        "garden": "palm flowershop flowers palm",
        "vinyl": "records tapes records camera",
        "paper": "books news books coffee",
        "arcade": "cabinet cabinet candy soda",
    }
    for j, item in enumerate(wall[sign].split(), 2):
        c.add(x, y + j, item)
    for i, item in enumerate(("flowers" if sign == "garden" else "baskets", center), 2):
        c.add(x + w - i, y + h - 1, item)
    c.count["buildings"] += 1


def furnish(c, center, goods, area, z=0):
    # Keep wall-side displays away from doors, stairs and narrow passages.
    candidates = []
    for x, y in area:
        if not c.empty(x, y, z) or c.near_door(x, y, z):
            continue
        adjacent = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
        if sum(c.empty(i, j, z) for i, j in adjacent) < 3:
            continue
        edge = any(
            (i, j) not in area or any(n.startswith("walls_") for n in c.tiles(i, j, z)) for i, j in adjacent
        )
        if edge:
            candidates.append((abs(x - center[0]) + abs(y - center[1]), x, y))
    keys = goods.split()
    for _, x, y in sorted(candidates):
        if any((x + i, y + j, z) in c.added for i in range(-1, 2) for j in range(-1, 2)):
            continue
        c.add(x, y, keys.pop(0), z)
        if not keys:
            break
    return len(goods.split()) - len(keys)


def visit(c, x, y, goods):
    avoid = {
        "storage",
        "janitor",
        "bathroom",
        "closet",
        "kitchen",
        "elevator",
        "bedroom",
        "emptyoutside",
        "stairs",
        "stairwell",
        "hall",
        "livingroom",
        "garagestorage",
    }
    options = []
    for r in c.h["rooms"]:
        if r["z"] or r["name"] in avoid:
            continue
        for i, j, w, h in r["rects"]:
            if min(w, h) < 4:
                continue
            i += c.x
            j += c.y
            dist = max(i - x, x - i - w + 1, 0) + max(j - y, y - j - h + 1, 0)
            if dist <= 10:
                options.append((dist, i, j, w, h))
    for _, a, b, w, h in sorted(options):
        area = {(u, v) for u in range(a, a + w) for v in range(b, b + h)}
        if furnish(c, (x, y), goods, area):
            c.count["visits"] += 1
            return
    # Outdoor sites get a trailhead or placard on the verge, never in a road.
    for rad in range(1, 21):
        for i, j in sorted(
            {(x + u, y + v) for u in range(-rad, rad + 1) for v in (rad - abs(u), abs(u) - rad)}
        ):
            a = c.tiles(i, j)
            if (
                len(a) == 1
                and a[0].startswith(("blends_natural_01_", "floors_exterior_"))
                and not c.near_door(i, j, 0)
            ):
                c.add(i, j, goods.split()[0])
                c.count["markers"] += 1
                return
    # A few isolated road signs stand in unpainted chunks. Keep signs on
    # existing grass with overlays instead of synthesizing land on a road.
    for d, i, j in sorted((abs(u) + abs(v), x + u, y + v) for u in range(-24, 25) for v in range(-24, 25)):
        a = c.tiles(i, j)
        if (
            a
            and a[0].startswith("blends_natural_01_")
            and all(t.startswith("blends_grassoverlays_") for t in a[1:])
            and not c.near_door(i, j, 0)
        ):
            c.add(i, j, goods.split()[0])
            c.count["markers"] += 1
            return
    # These road signs stand beside procedurally generated empty ground.
    # Use a small pad beside an existing street tile in the same chunk.
    for _, i, j in sorted((abs(u) + abs(v), x + u, y + v) for u in range(-12, 13) for v in range(-12, 13)):
        if c.tiles(i, j) or c.tiles(i, j, 1) or c.tiles(i, j, -1):
            continue
        if not (c.x <= i < c.x + 256 and c.y <= j < c.y + 256):
            continue
        if any(
            i // 8 == a // 8
            and j // 8 == b // 8
            and any(t.startswith("blends_street_") for t in c.tiles(a, b))
            for a, b in [(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)]
        ):
            lots._put(
                c.s,
                c.names,
                c.ids,
                i - c.x,
                j - c.y,
                0,
                lots.NONE_ROOM,
                ["floors_exterior_tilesandstone_01_4"],
                True,
            )
            c.add(i, j, goods.split()[0])
            c.count["markers"] += 1
            return
    print("No clear display site:", x, y, goods)


UNDERGROUND = {
    "sgf_gatehouse": "freight locker",
    "sgf_warehouse": "freight trolley trolley locker",
    "sgf_cheesecold": "cold cheesewheel trolley",
    "sgf_cheesebunker": "cheese cheesewheel trolley cold",
    "sgf_leaseoffice": "freight coffeeurn",
    "sgf_arms": "restricted locker trolley",
    "sgf_lab": "restricted display locker",
    "sgf_cages": "restricted trolley",
    "sgf_sealed": "restricted locker",
    "sgf_albinolab": "restricted display",
    "sgf_lecompte": "restricted",
    "sgf_cavernmouth": "trail",
}


def facilities(c):
    for r in c.h["rooms"]:
        n, z = r["name"], r["z"]
        if n in UNDERGROUND:
            for a, b, w, h in r["rects"]:
                if w < 4 or h < 4:
                    continue
                x, y = c.x + a, c.y + b
                area = {(i, j) for i in range(x, x + w) for j in range(y, y + h)}
                # The cavern mouth uses the original trail sign, below slot 32.
                if n == "sgf_cavernmouth" and any(sprite("trail") in c.tiles(i, j, z) for i, j in area):
                    continue
                if furnish(c, (x + w // 2, y), UNDERGROUND[n], area, z):
                    c.count["facilities"] += 1
        elif not z and n in ("firegarage", "policeoffice", "gasstore"):
            a, b, w, h = r["rects"][0]
            x, y = c.x + a, c.y + b
            if n == "gasstore" and (w, h) == (8, 3):
                if town.DOOR[-1] in c.tiles(x + 3, y):
                    c.group([(x + 1, y + 1, "coffeeurn"), (x + 6, y + 1, "soda")], town.FLOOR)
            elif n == "policeoffice" and (w, h) == (4, 3):
                if town.DOOR[-1] in c.tiles(x - 2, y):
                    c.group([(x + 2, y + 1, "locker")], town.FLOOR)
            elif n == "firegarage" and (w, h) == (7, 5) and town.GARAGE[0] in c.tiles(x + 1, y):
                c.group([(x + 9, y + 1, "coffeeurn")], town.FLOOR)


def inventory():
    sites = defaultdict(list)
    for i in range(210, 213):
        for j in range(204, 207):
            sites[i, j].append(("mall",))
    for (x, y), spec in SHOPS.items():
        sites[x // 256, y // 256].append(("shop", x, y, spec))
    for x, y, goods in VISITS:
        sites[x // 256, y // 256].append(("visit", x, y, goods))
    for path in TOOLS.glob("lake_*.json"):
        site = json.loads(path.read_text(encoding="utf8"))
        for row in site.get("rows", []):
            for i in range(len(row["entries"])):
                x = site["anchor"][0] + row["x0"] + i * row["pitch"] + row["pitch"] // 2
                y = site["anchor"][1] + row["line"] + (-3 if row["front"] == "S" else 4)
                sites[x // 256, y // 256].append(("cabin", x, y))
    for cell in FACILITY_CELLS:
        sites[cell].append(("facility",))
    sites[district_sites.PRO].append(("outfitter",))
    sites[200, 197].append(("header",))
    sites[178, 152].append(("camp",))
    return sites


def polish(folder, write=False):
    counts = Counter()
    changed = []
    for (cx, cy), jobs in sorted(inventory().items()):
        if not (folder / f"{cx}_{cy}.lotheader").exists():
            continue
        c = Cell(folder, cx, cy)
        # Slots from 32 onwards occur only in this pass. Re-running must
        # neither grow a second room nor move a kiosk down the concourse.
        last_slot = max((int(n[len(PREFIX) :]) for n in c.names if n.startswith(PREFIX)), default=-1)
        district_jobs = jobs
        if last_slot >= 288:
            continue
        if last_slot >= 105:
            continue
        if last_slot >= 32:
            jobs = [("interiors",)] if ("mall",) in jobs else []
        for kind, *args in jobs:
            if kind == "shop":
                building(c, *args)
            elif kind == "mall":
                mall(c)
                mall_interiors.furnish_stores(c)
            elif kind == "interiors":
                mall_interiors.furnish_stores(c)
            elif kind == "visit":
                visit(c, *args)
            elif kind == "facility":
                facilities(c)
            elif kind == "cabin":
                x, y = args
                choices = []
                for r in c.h["rooms"]:
                    if r["z"] or r["name"] not in ("bedroom", "livingroom", "hotelroom", "cabin"):
                        continue
                    for a, b, w, h in r["rects"]:
                        for i in range(c.x + a, c.x + a + w):
                            for j in range(c.y + b, c.y + b + h):
                                if abs(i - x) > 10 or abs(j - y) > 15 or not c.empty(i, j):
                                    continue
                                around = [(i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)]
                                if not any(
                                    any(t.startswith("walls_") for t in c.tiles(u, v)) for u, v in around
                                ):
                                    continue
                                if sum(c.empty(u, v) for u, v in around) >= 2:
                                    choices.append((abs(x - i) + abs(y - j), i, j))
                for _, i, j in sorted(choices):
                    if c.group([(i, j, "baggage" if x % 3 else "coolers")], None):
                        c.count["cabins"] += 1
                        break
                else:
                    visit(c, x, y, "trail")
        if (cx, cy) == district_sites.PRO:
            owner = folder / "200_197.lotheader"
            if owner.exists():
                district_sites.pro_shop(c, lots.read_header(owner))
        district_sites.district(c, district_jobs)
        if c.count:
            if write:
                c.write()
            changed.append(f"{cx}_{cy}")
            counts.update(c.count)
    return {"cells": changed, "counts": dict(counts)}


FACILITY_CELLS = [
    (142, 194),
    (143, 136),
    (150, 141),
    (150, 142),
    (162, 233),
    (173, 228),
    (174, 223),
    (178, 151),
    (187, 183),
    (187, 280),
    (188, 141),
    (189, 207),
    (195, 183),
    (203, 169),
    (206, 158),
    (209, 173),
    (209, 177),
    (211, 182),
    (214, 213),
    (216, 201),
    (216, 239),
    (221, 211),
    (226, 173),
    (226, 191),
    (226, 222),
    (229, 245),
    (243, 166),
    (250, 203),
    (263, 154),
    (265, 160),
    (288, 220),
    (288, 226),
]

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--list-cells", action="store_true", help="Print cell stems for staging")
    args = ap.parse_args()
    if args.list_cells:
        for x, y in sorted(inventory()):
            print(f"{x}_{y}")
        sys.exit(0)
    result = polish(lots_target.lots_dir(), args.write)
    print(json.dumps(result))
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
