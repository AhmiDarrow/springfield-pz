"""Lay out merchandise in actual retail rooms, preserving the original inventory and access."""

from collections import deque

DEPARTMENTS = {
    "play": "toystore",
    "denim": "clothesstore clothingstore sewingstore",
    "sneaker": "shoestore",
    "sound": "musicstore cdstore",
    "electric": "electronicsstore camerastore",
    "read": "bookstore",
    "sweet": "candystore bakery",
    "fine": "jewelrystore glassesstore optometrist",
    "beauty": "aesthetic",
    "home": "housewarestore furniturestore",
    "outdoor": "sportstore gardenstore",
    "gift": "giftstore generalstore tobaccostore",
    "filmclub": "movierental",
    "work": "toolstore",
    "pet": "petstore",
    "pulp": "comicstore",
}
ROOMS = {room: t for t, names in DEPARTMENTS.items() for room in names.split()}
STOCK = {
    "play": "plush isle racer table plush",
    "denim": "rail folds rail model table",
    "sneaker": "boots isle boots table bagstand",
    "sound": "turntable isle boombox isle towers",
    "electric": "crt boombox isle crt table",
    "read": "isle paperbacks isle towers isle",
    "sweet": "gum isle gum table isle",
    "fine": "display gems table display bagstand",
    "beauty": "table isle bagstand display table",
    "home": "table parcels isle table palm",
    "outdoor": "packs isle boots rods table",
    "gift": "wrapping isle parcels table plush",
    "filmclub": "isle crt isle tapes isle",
    "work": "isle table locker isle trolley",
    "pet": "isle plush table isle table",
    "pulp": "isle paperbacks table towers isle",
}


def adjacent(x, y):
    return ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))


def preserves_paths(open_floor, pos):
    """All current approaches must remain connected without this square."""
    exits = [p for p in adjacent(*pos) if p in open_floor]
    if len(exits) < 2:
        return False
    seen = {pos, exits[0]}
    queue = deque([exits[0]])
    while queue:
        for p in adjacent(*queue.popleft()):
            if p in open_floor and p not in seen:
                seen.add(p)
                if all(k in seen for k in exits):
                    return True
                queue.append(p)
    return False


def outfit(c, r, t):
    z = r.get("z", 0)
    area = {(c.x + i, c.y + j) for x, y, w, h in r["rects"] for i in range(x, x + w) for j in range(y, y + h)}
    if not area:
        return
    x0 = min(x for x, y in area)
    y0 = min(y for x, y in area)
    w = max(x for x, y in area) - x0 + 1
    h = max(y for x, y in area) - y0 + 1
    # A room can span several rectangles. Never cross a boundary to fit a display.
    floor = {p for p in area if c.empty(*p, z)}
    candidates = {p for p in floor if not c.near_door(*p, z)}
    if not candidates:
        return
    seed = (x0 * 13 + y0 * 7) % 97
    stock = STOCK[t].split()

    def place(p, key):
        if p not in candidates or not preserves_paths(floor, p):
            return False
        c.add(*p, t + "_" + key if key in ("table", "isle") else key, z)
        candidates.remove(p)
        floor.remove(p)
        c.count["sales_floor"] += 1
        return True

    poster_used = False
    # Accent cornices over poster frames alternate with fitted stock bays.
    for x, y in sorted(area):
        a = c.tiles(x, y, z)
        if (
            len(a) != 2
            or not a[0].startswith(("floors_", "location_shop_"))
            or not a[1].startswith("walls_interior_")
        ):
            continue
        if c.near_door(x, y, z):
            continue
        for u, v, name in [(0, 1, "north"), (1, 0, "west")]:
            if (x - u, y - v) in area or (x + u, y + v) not in floor:
                continue
            i = (x if v else y) + seed
            key = t + "_" + name
            if i % 5 == 1:
                if not poster_used:
                    key = t + ("_posterN" if v else "_posterW")
                    poster_used = True
                else:
                    # Keep the original shallow, passable wall footprint.
                    case = {
                        "denim": "hatwall",
                        "sneaker": "bootwall",
                        "outdoor": "gearwall",
                        "beauty": "leafwall",
                        "read": "mapwall",
                        "gift": "leafwall",
                        "pet": "leafwall",
                    }.get(t, "sconce")
                    key = ("battens" if i % 10 == 1 else case) + ("_n" if v else "_w")
            c.add(x, y, key, z)
            above = c.tiles(x, y, z + 1)
            if len(above) == 1 and above[0].startswith("walls_interior_"):
                part = "band" + ("N" if v else "W")
                c.add(x, y, t + "_" + part, z + 1)
                c.count["upper_walls"] += 1
            c.count["wall_bays"] += 1
            break
    # Service point away from the main centre lines.
    for dx, dy in [(3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4)]:
        a = x0 + dx
        b = y0 + dy
        if min(dx, dy) < 2 or abs(dx - w // 2) < 2 or abs(dy - h // 2) < 2:
            continue
        if all((a + i, b + j) in candidates for i in range(-1, 3) for j in range(-1, 2)) and place(
            (a, b), "cashwrap"
        ):
            place((a + 1, b), "bagstand" if t in ("denim", "beauty", "fine") else "wrapping")
            break
    # Run gondolas parallel to the long axis, with breaks for cross aisles.
    horizontal = w >= h
    for x, y in sorted(candidates):
        i, j = x - x0, y - y0
        if min(i, j, w - 1 - i, h - 1 - j) < 2 or i in (w // 2 - 1, w // 2) or j in (h // 2 - 1, h // 2):
            continue
        a, b = (i, j) if horizontal else (j, i)
        if b % 4 != 2 or (a - 2) % 6 >= 4:
            continue
        if not all(
            q in floor for q in ([(x, y - 1), (x, y + 1)] if horizontal else [(x - 1, y), (x + 1, y)])
        ):
            continue
        k = stock[(a - 2 + b // 4 + seed) % len(stock)]
        place((x, y), k)
    # Low displays against the two walls normally cut away in isometric view.
    for x, y in sorted(candidates):
        i, j = x - x0, y - y0
        if i in (w // 2 - 1, w // 2) or j in (h // 2 - 1, h // 2):
            continue
        for dx, dy in [(1, 0), (0, 1)]:
            if (x + dx, y + dy) in area or (x - dx, y - dy) not in floor:
                continue
            if not any(n.startswith("walls_interior_") for n in c.tiles(x + dx, y + dy, z)):
                continue
            if (x + y + seed) % 5 in (0, 1, 2):
                place((x, y), "table" if (x + y) % 3 else stock[0])
            break
    # A mix of recessed lighting, track heads, and return grilles. No collision flags.
    lights = (
        ("tracklight", "pendant")
        if t in ("fine", "gift", "read", "beauty", "denim")
        else ("striplight", "diffuser")
    )
    for x, y in sorted(candidates):
        i, j = x - x0, y - y0
        if i % 4 != 1 or j % 4 != 1 or min(w - i, h - j) < 2:
            continue
        idx = i // 4 + j // 4 + seed
        if c.tiles(x, y, z + 1) or not c.tiles(x, y, z + 2):
            continue
        c.add(x, y, "vent" if idx % 7 == 0 else lights[idx % 2], z + 1)
        c.count["overhead"] += 1
    c.count["retail_rooms"] += 1


def furnish_stores(c):
    for r in c.h["rooms"]:
        if r["z"] not in (0, 2) or not r["rects"]:
            continue
        x, y, *_ = r["rects"][0]
        if not (53790 <= x + c.x < 54335 and 52447 <= y + c.y < 52875):
            continue
        t = ROOMS.get(r["name"])
        if r["name"] == "departmentstore":
            t = ("home", "gift", "denim", "electric")[(x + y) % 4]
        if t:
            outfit(c, r, t)
        elif r["name"] in ("hall", "foodcourt"):
            for i, j, w, h in r["rects"]:
                for x in range(c.x + i, c.x + i + w):
                    if x % 5 != 2:
                        continue
                    for y in range(c.y + j, c.y + j + h):
                        if y % 5 != 2 or c.tiles(x, y) != ["location_shop_mall_01_22"]:
                            continue
                        if c.tiles(x, y, 1) or not c.tiles(x, y, 2):
                            continue
                        if c.near_door(x, y, 0):
                            continue
                        c.add(x, y, ("diffuser", "striplight", "tracklight")[(x + y) % 3], 1)
                        c.count["concourse_lighting"] += 1
