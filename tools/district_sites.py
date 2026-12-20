"""Dress the custom metro interiors without changing room definitions or their loot."""

from collections import Counter

from mall_interiors import adjacent, preserves_paths

# The showroom and the rooms to its west are recorded in the header north of
# their actual lot. Read that building, rather than selecting by floor alone.
PRO = (200, 198)
GEAR = {
    "angling": "flybench rods creels lures icebin",
    "fly": "flybench creels rods duck lures",
    "river": "paddles floatvest icebin duck coolers",
    "woods": "trailboots rolls rail folds packs",
    "range": "optics maps duck lanterns trailboots",
    "basecamp": "rolls lanterns campstove packs coolers",
}
SHOPS = {
    "diner": ("cafe", "sodaTap pieshelf"),
    "vinyl": ("wax", "recordbin headphones"),
    "paper": ("library", "bookcart maps"),
    "film": ("rental", "returnbox filmreels"),
    "garden": ("blooms", "bouquets wrapping"),
    "arcade": ("tokens", "tokenslot radio"),
}
VISIT = {
    "commercial": ("market", "pieshelf sodaTap"),
    "stage": ("stagehouse", "filmreels tokenslot"),
    "land": ("stagehouse", "filmreels post"),
    "science": ("discovery", "telescope coretray"),
    "castle": ("heritage", "maps bookcart"),
    "tower": ("heritage", "maps bell"),
    "campus": ("campusshop", "bookcart maps"),
    "heres": ("woods", "folds bagstand"),
    "shrine": ("heritage", "bouquets maps"),
    "wildlife": ("basecamp", "duck maps"),
    "park": ("heritage", "maps firstaid"),
    "stroll": ("blooms", "bouquets maps"),
    "bait": ("baitshop", "flybench creels duck"),
    "baggage": ("resort", "maps towels"),
    "lodge": ("resort", "counterbell baggage maps"),
    "coffeeurn": ("market", "pieshelf sodaTap"),
    "coffee": ("market", "sodaTap icebin"),
    "lemon": ("market", "icebin sodaTap"),
    "marina": ("river", "paddles floatvest"),
    "packs": ("basecamp", "lanterns rolls"),
    "locker": ("resort", "towels firstaid"),
}
SERVICE = {
    "gasstore": ("service", "fuelcans radio"),
    "policeoffice": ("precinct", "radio firstaid"),
    "firegarage": ("firehouse", "hoses rescue"),
}
INDUSTRY = {
    "sgf_gatehouse": ("depot", "radio gauge"),
    "sgf_warehouse": ("depot", "chainhoist trolley"),
    "sgf_cheesecold": ("coldroom", "dairy gauge"),
    "sgf_cheesebunker": ("coldroom", "dairy cheesewheel"),
    "sgf_leaseoffice": ("depot", "maps radio"),
    "sgf_arms": ("labroom", "radio firstaid"),
    "sgf_lab": ("labroom", "coretray gauge"),
    "sgf_cages": ("labroom", "gauge radio"),
    "sgf_sealed": ("labroom", "gauge firstaid"),
    "sgf_albinolab": ("labroom", "coretray radio"),
    "sgf_lecompte": ("labroom", "radio maps"),
    "sgf_cavernmouth": ("cavern", "coretray maps"),
}
INDUSTRIAL = {"labroom", "coldroom", "depot", "firehouse", "precinct", "service", "cavern"}


def rect(x, y, w, h):
    return {(u, v) for u in range(x, x + w) for v in range(y, y + h)}


def local_area(c, r):
    return {
        (x, y)
        for i, j, w, h in r["rects"]
        for x, y in rect(c.x + i, c.y + j, w, h)
        if c.x <= x < c.x + 256 and c.y <= y < c.y + 256
    }


def usable(c, x, y, z):
    a = c.tiles(x, y, z)
    return bool(
        a
        and (
            a[0].startswith(("floors_", "carpentry_02_"))
            or a[0]
            in (
                "location_shop_generic_01_4",
                "cave_sgf_01_0",
                "cave_sgf_01_1",
                "cave_sgf_01_2",
                "cave_sgf_01_3",
                "cave_sgf_01_20",
                "cave_sgf_01_21",
            )
        )
        and all(n.startswith(("overlay_grime_floor_", "floors_rugs_")) for n in a[1:])
    )


def decorate(c, area, z, t, items, style="public", reserved=()):
    if not area:
        return
    left = min(x for x, y in area)
    top = min(y for x, y in area)
    w = max(x for x, y in area) - left + 1
    h = max(y for x, y in area) - top + 1
    seed = (left + top) % 19
    pro = style == "pro"
    shop = style == "shop"
    heavy = t in INDUSTRIAL
    before = len(c.added)
    safe = {p for p in area if usable(c, *p, z) and p not in reserved}

    def allowed(p):
        return (
            p in safe
            and not c.near_door(*p, z)
            and not any(
                n.startswith(("fixtures_escalators", "fixtures_stairs", "fixtures_railings"))
                for q in adjacent(*p)
                for n in c.tiles(*q, z)
            )
        )

    def stand(p, key):
        if not allowed(p) or not preserves_paths(safe, p):
            return False
        c.add(*p, key, z)
        safe.remove(p)
        c.count["stock_displays"] += 1
        return True

    # Thin wall graphics mount to the interior face, avoiding windows, switches and doors.
    walls = Counter()
    for x, y in sorted(area):
        a = c.tiles(x, y, z)
        if not pro:
            a = [n for n in a if not n.startswith(("overlay_grime_", "walls_interior_detailing_"))]
        if len(a) < 2 or not a[1].startswith("walls_") or c.near_door(x, y, z):
            continue
        if any(n.startswith(("fixtures_", "lighting_", "square_sgf", "walls_garage")) for n in a[1:]):
            continue
        for dx, dy, side in [(0, 1, "n"), (1, 0, "w")]:
            if (x - dx, y - dy) in area or (x + dx, y + dy) not in area:
                continue
            if pro and (x + y + seed) % 4 not in (0, 1):
                continue
            if not pro and walls[side] >= max(1, (w if dy else h) // 5):
                continue
            if not pro and walls[side] and (x + y + seed) % 3:
                continue
            if len(a) > 2:
                # Replace the decorative waiting chairs in the original pro-shop lobby only.
                if not pro or not all(
                    n.startswith(("furniture_seating_indoor_03_", "furniture_tables_low_01_")) for n in a[2:]
                ):
                    continue
                del c.s[x - c.x, y - c.y, z][3:]
            else:
                if not (
                    a[0].startswith(("floors_", "carpentry_02_"))
                    or a[0] in ("location_shop_generic_01_4", "cave_sgf_01_20", "cave_sgf_01_21")
                ):
                    continue
            # One illustrated sign per room. Use tangible stock to identify
            # the other bays, taking care not to echo the same adjacent pair.
            variant = t
            if sum(walls.values()):
                wallsets = {
                    "river": ("oarwall", "gearwall", "mapwall", "reelwall"),
                    "angling": ("reelwall", "trophywall", "oarwall", "mapwall"),
                    "fly": ("reelwall", "mapwall", "hatwall", "oarwall"),
                    "woods": ("bootwall", "hatwall", "trophywall", "gearwall"),
                    "range": ("trophywall", "gearwall", "mapwall", "hatwall"),
                    "basecamp": ("gearwall", "bootwall", "mapwall", "hatwall"),
                }
                index = walls[side]
                if pro:
                    choices = wallsets[t]
                    variant = (
                        choices[0],
                        "battens",
                        choices[1],
                        "sconce",
                        choices[2],
                        "battens",
                        choices[3],
                        "sconce",
                    )[(index + seed + (3 if side == "w" else 0)) % 8]
                else:
                    accent = (
                        "mapwall"
                        if t in ("resort", "depot", "cavern", "baitshop", "river")
                        else "leafwall"
                        if not heavy
                        else "battens"
                    )
                    variant = ("sconce", accent, "battens")[(index + seed) % 3]
            c.add(x, y, variant + "_" + side, z)
            walls[side] += 1
            c.count["district_panels"] += 1
            break
    goods = items.split()
    if shop:
        # The two middle lanes join the north and south glass entrances.
        for i, key in enumerate(goods):
            for j in (2, h - 2, 4):
                if stand((left + (2 if not i else w - 3), top + j), key):
                    break
    elif pro:
        # A split keel and raised bow and stern make one continuous canoe.
        if t == "river":
            for a, b in [(4, 5), (13, 12), (3, 11)]:
                row = [(left + a + i, top + b) for i in range(3)]
                if all(allowed(p) and all(q in safe for q in adjacent(*p)) for p in row):
                    for p, k in zip(row, ("canoeBow", "canoeSeat", "canoeStern"), strict=True):
                        stand(p, k)
                    c.count["canoes"] += 1
                    break
        for i in range(2, w - 2):
            if i in (w // 2 - 1, w // 2, w // 2 + 1) or i % 6 in (0, 1):
                continue
            for j in range(3, h - 2, 4):
                if abs(j - h // 2) <= 1:
                    continue
                p = (left + i, top + j)
                if (p[0], p[1] - 1) in safe and (p[0], p[1] + 1) in safe:
                    stand(p, goods[(seed + i + j // 4) % len(goods)])
        for i in (1, w - 2):
            for j in range(2, h - 2, 3):
                if abs(j - h // 2) > 1:
                    stand((left + i, top + j), goods[(i + j) % len(goods)])
    else:
        # Fill perimeter niches first. Keep fire engine bays and central paths free.
        for x, y in sorted(safe, key=lambda p: (p[1], p[0])):
            if not goods:
                break
            if (x - left in (w // 2, w // 2 - 1) and w > 4) or (y - top == h // 2 and h > 4):
                continue
            if not any(
                q not in area or any(n.startswith("walls_") for n in c.tiles(*q, z)) for q in adjacent(x, y)
            ):
                continue
            if sum(q in safe for q in adjacent(x, y)) < 3:
                continue
            if any((*q, z) in c.added for q in adjacent(x, y)):
                continue
            if stand((x, y), goods[0]):
                goods.pop(0)
    # Place the beams and lamps under actual roofed squares. The ceiling is
    # one level above the sales floor in these buildings, unlike the mall.
    fittings = []
    for x, y in sorted(safe):
        i = x - left
        j = y - top
        if not c.tiles(x, y, z + 1) or not allowed((x, y)):
            continue
        if (x, y, z) in c.added or i == w // 2:
            continue
        if shop and j in (2, h - 2) and i % 3 == 1:
            fittings.append((x, y, "copperlamp" if i == 4 else "oldvent"))
        elif pro and j in (4, h - 4) and 1 <= i < w - 1:
            fittings.append((x, y, "timberbeam" if i % 5 != 2 else "copperlamp"))
        elif i % 5 == 1 and j % 5 == 1:
            fittings.append(
                (x, y, ("cagelamp" if heavy else "copperlamp") if (i // 5 + j // 5) % 3 != 1 else "oldvent")
            )
        elif heavy and j % 9 == 3 and 1 <= i < w - 1 and i % 10 < 4:
            fittings.append((x, y, "roofpipe"))
    if not fittings and safe:
        for p in sorted(safe):
            if allowed(p) and c.tiles(*p, z + 1):
                fittings.append((*p, "cagelamp" if heavy else "copperlamp"))
                break
    for x, y, k in fittings:
        c.add(x, y, k, z)
        c.count["district_overhead"] += 1
    if len(c.added) > before:
        c.count["rooms_" + style] += 1
        c.count["theme_" + t] += 1


def pro_shop(c, header):
    # Keep authored Lua displays and the usable stock tables intact.
    keep = rect(51397, 50798, 20, 15)
    for r in header["rooms"]:
        if r["z"] != 0 or r["name"] != "lobby":
            continue
        for i, j, w, h in r["rects"]:
            x, y = c.x + i, c.y + j - 256
            if not (51330 <= x <= 51396 and 50728 <= y <= 50835):
                continue
            if c.tiles(x + 2, y + 2)[:1] != ["location_shop_generic_01_4"]:
                continue
            col = (x - 51330) // 22
            row = (y - 50778) // 19
            t = (
                ("river", "fly", "woods", "range"),
                ("basecamp", "woods", "river", "angling"),
                ("range", "angling", "basecamp", "fly"),
                ("woods", "river", "range", "basecamp"),
            )[row % 4][col]
            area = rect(x, y, w, h)
            reserved = keep if (x, y) == (51396, 50797) else set()
            decorate(c, area, 0, t, GEAR[t], "pro", reserved)
            if reserved:
                for a, b, k in [
                    (51399, 50802, "flybench"),
                    (51415, 50806, "lanterns"),
                    (51416, 50807, "creels"),
                    (51403, 50812, "campstove"),
                    (51404, 50812, "icebin"),
                    (51402, 50812, "floatvest"),
                    (51409, 50804, "duck"),
                    (51398, 50806, "paddles"),
                    (51413, 50811, "trailboots"),
                ]:
                    c.group([(a, b, k)], "location_shop_generic_01_4")
                for b in (50800, 50808):
                    for a in range(51397, 51417):
                        if a in (51401, 51407) or not usable(c, a, b, 0):
                            continue
                        c.add(a, b, "copperlamp" if a % 5 == 3 else "timberbeam")
                        c.count["district_overhead"] += 1


def district(c, jobs):
    done = set()
    if (c.x, c.y) == (178 * 256, 152 * 256):
        camp = rect(45701, 38919, 11, 10)
        # Keep the existing bedroll and cold fire from the Lua display set.
        decorate(c, camp, -3, "cavern", "coretray lanterns", "cave", rect(45701, 38921, 5, 5))

    def visit(r, t, stock, style):
        if id(r) in done:
            return
        done.add(id(r))
        decorate(c, local_area(c, r), r["z"], t, stock, style)

    for kind, *args in jobs:
        if kind == "shop":
            x, y, spec = args
            decorate(c, rect(x, y, spec[2], spec[3]), 0, *SHOPS[spec[0]], "shop")
        elif kind in ("visit", "cabin"):
            x, y = args[:2]
            label = args[2].split()[0] if kind == "visit" else "baggage"
            if label not in VISIT:
                continue
            best = []
            for i, r in enumerate(c.h["rooms"]):
                if (
                    r["z"]
                    or not r["rects"]
                    or r["name"] in ("storage", "hall", "closet", "emptyoutside", "stairs", "janitor")
                ):
                    continue
                dist = min(
                    max(c.x + a - x, x - c.x - a - w + 1, 0) + max(c.y + b - y, y - c.y - b - h + 1, 0)
                    for a, b, w, h in r["rects"]
                )
                if dist <= (14 if kind == "cabin" else 8):
                    best.append((dist, i))
            if not best:
                continue
            i = min(best)[1]
            ids = next((b for b in c.h["buildings"] if i in b), [i])
            # A single KnoxMap building record can own an entire city block.
            # Only serve the public rooms of the signed tenant on that block.
            public = {
                "stage": {"lobby", "theatre", "theatrekitchen"},
                "land": {"lobby", "theatre"},
                "commercial": {"restaurantdining", "bar"},
                "campus": {"classroom", "library", "lobby"},
                "heres": {"office", "departmentstore", "clothesstore"},
                "tower": {"office", "lobby"},
                "shrine": {"church"},
                "science": {"office", "lobby", "classroom"},
                "lodge": {"motelroom", "lobby", "restaurantdining", "empty", "reception"},
                "bait": {"fishing", "generalstore", "clothesstore"},
                "marina": {"fishing", "boathouse", "picnic"},
                "lemon": {"bar", "picnic"},
                "coffee": {"bar"},
                "coffeeurn": {"restaurantdining"},
                "locker": {"foyer", "bathroom"},
                "packs": {"camping"},
                "baggage": {"livingroom", "bedroom"},
            }
            for j in ids:
                r = c.h["rooms"][j]
                if r["name"] not in public.get(label, set()):
                    continue
                if label not in ("lodge", "baggage") and r["z"] != 0:
                    continue
                if label in ("heres", "science", "tower", "campus") and j != i:
                    continue
                if r["z"] < 0 or not r["rects"]:
                    continue
                if (
                    kind == "visit"
                    and r["name"] in ("bedroom", "livingroom", "kitchen", "garage")
                    and label not in ("lodge", "marina", "baggage")
                ):
                    continue
                if (
                    r["name"]
                    in ("bathroom", "closet", "kitchen", "storage", "emptyoutside", "stairs", "janitor")
                    and label != "locker"
                ):
                    continue
                if kind == "cabin" and r["name"] not in ("bedroom", "livingroom", "hotelroom"):
                    continue
                if not any(abs(c.x + a - x) < 36 and abs(c.y + b - y) < 36 for a, b, _, _ in r["rects"]):
                    continue
                visit(r, *VISIT[label], kind)
        elif kind == "facility":
            for i, r in enumerate(c.h["rooms"]):
                n = r["name"]
                if n in INDUSTRY:
                    visit(r, *INDUSTRY[n], "underground")
                elif n in SERVICE and not r["z"] and r["rects"]:
                    _a, _b, w, h = r["rects"][0]
                    if (w, h) != {"gasstore": (8, 3), "firegarage": (7, 5), "policeoffice": (4, 3)}[n]:
                        continue
                    for j in next((b for b in c.h["buildings"] if i in b), [i]):
                        room = c.h["rooms"][j]
                        if room["z"] == 0 and room["name"] in (
                            "policeoffice",
                            "firegarage",
                            "gasstore",
                            "lobby",
                            "policelocker",
                            "fireoffice",
                            "firestorage",
                            "breakroom",
                        ):
                            visit(room, *SERVICE[n], "station")
