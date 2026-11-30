"""The underground in rock, with lamps: a patch over the cells that hold it.

The underground tools cut everything with a wood plank floor (carpentry_02_56)
and sheet-metal walls (industry_01_0..3), and hung light switches where lamps
were meant (lighting_indoor_01_0 is a switch). This rewrites those squares, by
the kind of place each stands in (the sgf_ room over it):

  mine    the public cold storage: limestone walls, concrete floor, a lamp hung
          every LAMP_GRID squares (tools/make_cave_tiles.py, sheet cave_sgf_01)
  bunker  the hidden floors: vanilla's bunker walls (industry_bunker_01_24..27),
          the same hung lamps; its floor stays
  cave    the legs, caverns and breaches: cave rock walls and clay floor, a work
          lamp in about one open square in LAMP_CAVE, stalagmites, columns and
          rubble in the open

Only squares below ground are touched, and never a square in a room that is not
sgf_ (a house's own basement). Only the cave build's stand-in tiles are rewritten, so a
second run finds nothing: a cell is judged by its squares, not by its name table (a cell
that had only a new flight named the sheet and was skipped, its floor still planks).

    python tools/polish_underground.py <map folder>                    check: exit 1 if any cell is to do
    python tools/polish_underground.py <map folder> --write --backup DIR [--cells 226_173,...]
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

SHEET = "cave_sgf_01"
NONE = 0xFFFFFFFF
MINE_ROOMS = {"sgf_warehouse", "sgf_leaseoffice", "sgf_stairwell", "sgf_cheesecold", "sgf_lecompte"}
BUNKER_ROOMS = {"sgf_cheesebunker", "sgf_arms", "sgf_sealed", "sgf_lab", "sgf_cages", "sgf_albinolab"}
OLD_FLOOR = "carpentry_02_56"
OLD_WALL = {"industry_01_0": "w", "industry_01_1": "n", "industry_01_2": "nw", "industry_01_3": "se"}
WALLS = {
    "cave": {"w": f"{SHEET}_3", "n": f"{SHEET}_4", "nw": f"{SHEET}_5", "se": f"{SHEET}_6"},
    "mine": {"w": f"{SHEET}_16", "n": f"{SHEET}_17", "nw": f"{SHEET}_18", "se": f"{SHEET}_19"},
    # full-height block wall: industry_bunker_01_24..27, first used here, stand half a storey
    # high (seen with tools/iso_view.py: the headhouse roofs hung in the air over them)
    "bunker": {"w": "walls_commercial_01_48", "n": "walls_commercial_01_49",
               "nw": "walls_commercial_01_50", "se": "walls_commercial_01_51"},
}
FLOORS = {"cave": [f"{SHEET}_0", f"{SHEET}_1", f"{SHEET}_2"], "mine": [f"{SHEET}_20", f"{SHEET}_21"]}
HUNG_LAMP, WORK_LAMP = f"{SHEET}_23", f"{SHEET}_11"
DRESSING = [f"{SHEET}_8", f"{SHEET}_9", f"{SHEET}_10"]     # stalagmite, cluster, column
RUBBLE = f"{SHEET}_7"
LAMP_GRID = 8        # hung lamps, mine and bunker: radius 12, so the light overlaps
LAMP_CAVE = 70       # one open cave square in this many holds a work lamp
SIDE = 256


def mix(x: int, y: int) -> int:
    """The same number for the same world square, on any run."""
    return ((x * 73856093) ^ (y * 19349663)) & 0x7FFFFFFF


def kind_of(name: str) -> str | None:
    if not name.startswith("sgf_"):
        return None
    return "mine" if name in MINE_ROOMS else "bunker" if name in BUNKER_ROOMS else "cave"


def place_map(header: dict) -> dict:
    """{(x, y, z): kind or None} for every square in a room rectangle below ground."""
    out = {}
    for room in header["rooms"]:
        if room["z"] >= 0:
            continue
        kind = kind_of(room["name"])
        for rx, ry, rw, rh in room["rects"]:
            for x in range(rx, rx + rw):
                for y in range(ry, ry + rh):
                    out[(x, y, room["z"])] = kind
    return out


def polish(header: dict, squares: dict, cx: int, cy: int) -> dict:
    """Rewrite the squares in place and extend header["names"]. Returns the counts."""
    names = header["names"]
    index = {n: i for i, n in enumerate(names)}

    def tid(n: str) -> int:
        if n not in index:
            index[n] = len(names)
            names.append(n)
        return index[n]

    places = place_map(header)
    # Every index of a name: a table can list one name twice (unpad_names.py folds a padded
    # spelling into the plain one and keeps both slots).
    old_floor = {i for i, n in enumerate(names) if n == OLD_FLOOR}
    old_wall = {i: OLD_WALL[n] for i, n in enumerate(names) if n in OLD_WALL}
    stats = {"floors": 0, "walls": 0, "lamps": 0, "dressing": 0}

    def kind_at(x, y, z):
        """The place a square stands in; a wall's square may lie just outside its room."""
        for dx, dy in ((0, 0), (-1, 0), (0, -1), (-1, -1), (1, 0), (0, 1), (1, 1)):
            if (x + dx, y + dy, z) in places:
                return places[(x + dx, y + dy, z)]
        return "cave"            # cut rock outside any room rectangle: a passage's edge

    floor_kind = {}
    for key, vals in squares.items():
        if not isinstance(key, tuple) or key[2] >= 0 or len(vals) < 2:
            continue
        x, y, z = key
        if not any(t in old_floor or t in old_wall for t in vals[1:]):
            continue
        kind = kind_at(x, y, z)
        if kind is None:         # a house's own basement
            continue
        h = mix(cx * SIDE + x, cy * SIDE + y)
        for i in range(1, len(vals)):
            t = vals[i]
            if t in old_floor and kind in FLOORS:
                vals[i] = tid(FLOORS[kind][h % len(FLOORS[kind])])
                stats["floors"] += 1
                floor_kind[key] = kind
            elif t in old_floor:
                floor_kind[key] = kind
            elif t in old_wall:
                vals[i] = tid(WALLS[kind][old_wall[t]])
                stats["walls"] += 1
    # the bunker's own floor tile is not the old cave floor: find its squares by room
    for key, kind in places.items():
        if kind == "bunker" and key in squares and len(squares[key]) == 2:
            floor_kind.setdefault(key, "bunker")

    for key, kind in floor_kind.items():
        vals = squares[key]
        if len(vals) != 2:       # floor and nothing else: no wall, furniture, stair or mark
            continue
        x, y, z = key
        wx, wy = cx * SIDE + x, cy * SIDE + y
        h = mix(wx, wy)
        if kind in ("mine", "bunker"):
            if wx % LAMP_GRID == LAMP_GRID // 2 and wy % LAMP_GRID == LAMP_GRID // 2:
                vals.append(tid(HUNG_LAMP))
                stats["lamps"] += 1
            continue
        around = sum((x + dx, y + dy, z) in floor_kind for dx in (-1, 0, 1) for dy in (-1, 0, 1)) - 1
        if around >= 7 and h % LAMP_CAVE == 0:
            vals.append(tid(WORK_LAMP))
            stats["lamps"] += 1
        elif around == 8 and h % 40 == 1:
            vals.append(tid(DRESSING[(h // 40) % len(DRESSING)]))
            stats["dressing"] += 1
        elif h % 22 == 2:
            vals.append(tid(RUBBLE))
            stats["dressing"] += 1
    return stats


# A flight is three stair squares on the lower level; it comes up on the level above, one
# square beyond its top piece. The mouths and breach cellars stand on level -1 and their
# caves on -3, and the cave build laid one flight between them, on -3: it came up into
# nothing on -2 (installed map 2026-11-24: 12 of 14 surface stairs reached no cave,
# tools/underground_walk.py). The missing flight goes on the level between, in line with
# the one below it, and the floor over it is opened.
TOPS = {"fixtures_stairs_01_10": (0, 1), "fixtures_stairs_01_2": (1, 0)}   # top piece: the way down the flight
LIGHT_LOAD = (SHEET + "_7", SHEET + "_23")                                 # rubble, a hung lamp: may go with the floor


def under_opening(squares, names, lookup, key, step) -> bool:
    """The breach cellars and the quarry: the floor two levels up is already open over the
    flight, and the square beyond its top is floor. The missing flight goes right under
    that opening; the flight below moves four squares on, down the same line, with a
    passage beside it back to where it used to land."""
    x, y, z = key
    dx, dy = step
    px, py = (1, 0) if dy else (0, 1)

    def at(i):
        return (x + dx * i, y + dy * i)

    exit_ = at(-1) + (z + 2,)
    opened = not any(at(i) + (z + 2,) in squares for i in range(3))
    void = not any(at(i) + (z + 1,) in squares for i in range(7))
    if exit_ not in squares or not opened or not void:
        return False
    wall = WALLS["cave"]["w" if dy else "n"]
    blockers = {lookup.get(n) for n in (WORK_LAMP, *DRESSING)}
    squares[exit_] = [t for i, t in enumerate(squares[exit_]) if i == 0 or t not in blockers]
    flight = [list(squares[at(i) + (z,)]) for i in range(3)]

    def plain(sq):
        room = squares[sq][0] if sq in squares else NONE
        p._put(squares, names, lookup, *sq, room, [FLOORS["cave"][0]], replace=True)

    for i in range(3):                                      # the missing flight, and a landing
        squares[at(i) + (z + 1,)] = [NONE] + flight[i][1:]
        p._put(squares, names, lookup, *at(i), z + 1, NONE, [wall], replace=False)
        plain(at(i) + (z,))
    p._put(squares, names, lookup, *at(3), z + 1, NONE, [FLOORS["cave"][0], wall], replace=True)
    for i in range(3):                                      # the flight below, four squares on
        squares[at(4 + i) + (z,)] = flight[i]
    for i in (3, 7):
        plain(at(i) + (z,))
    for i in range(3, 8):                                   # the passage beside it
        side = (at(i)[0] + px, at(i)[1] + py, z)
        plain(side)
        far = (side[0] + px, side[1] + py, z)
        if far not in squares:
            p._put(squares, names, lookup, *far, NONE, [wall], replace=True)
    return True


def link_flights(header: dict, squares: dict) -> int:
    """Build every missing flight. Returns how many; a flight that cannot be placed is printed."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    built = 0
    for key in sorted(k for k in squares if isinstance(k, tuple) and k[2] < -1):
        x, y, z = key
        step = next((TOPS[names[t]] for t in squares[key][1:] if names[t] in TOPS), None)
        if step is None:
            continue
        dx, dy = step
        if (x - dx, y - dy, z + 1) in squares:               # it comes up on something
            continue
        new = [(x - dx * i, y - dy * i) for i in (4, 3, 2)]  # top, middle, bottom of the flight to add
        landing, exit_ = (x - dx, y - dy), (x - dx * 5, y - dy * 5)
        above = [squares.get((nx, ny, z + 2)) for nx, ny in new]
        clear = all(v is not None and all(names[t] in LIGHT_LOAD or "floor" in names[t] or names[t].startswith(SHEET + "_2")
                                          or names[t].startswith(SHEET + "_0") or names[t].startswith(SHEET + "_1")
                                          for t in v[1:]) for v in above)
        if (exit_ + (z + 2,)) not in squares or not clear or any((nx, ny, z + 1) in squares for nx, ny in new + [landing]):
            if under_opening(squares, names, lookup, key, step):
                built += 1
            else:
                print(f"  cannot link the flight at {key}")
            continue
        wall = WALLS["cave"]["w" if dy else "n"]
        for i, (nx, ny) in enumerate(new):
            src = squares[(x + dx * i, y + dy * i, z)]
            squares[(nx, ny, z + 1)] = [NONE] + list(src[1:])
            p._put(squares, names, lookup, nx, ny, z + 1, NONE, [wall], replace=False)
            del squares[(nx, ny, z + 2)]                     # the opening over the new flight
        p._put(squares, names, lookup, landing[0], landing[1], z + 1, NONE, [FLOORS["cave"][0], wall], replace=True)
        built += 1
    return built


# Every stair that opens on the surface was a bare three-square hole in a lawn. Each gets
# what stands over such a place: the two gates and the lab a concrete headhouse (the door
# on the wall the stair comes up toward; the Kearney gate a fenced, paved yard as well),
# the cave mouths and the quarry a collar of rock on three sides, a clay apron and a work
# lamp. Cell-local squares of each flight's top piece on level -1.
ENTRANCES = {
    "226_173": [("gate", (208, 45)), ("house", (112, 57))],          # Kearney, Le Compte
    "206_158": [("house", (121, 22))],                                 # the lab
    "162_233": [("mouth", (241, 95))],                                 # Wilson's Creek
    "178_151": [("mouth", (139, 227))],                                # Fantastic Caverns
    "203_169": [("mouth", (217, 27))],                                 # the quarry
    "221_211": [("mouth", (208, 209))],                                # Sequiota
    "226_222": [("mouth", (194, 136))],                                # Winoka
}
GATEHOUSE = "sgf_gatehouse"
FENCE = {"w": "fencing_01_58", "n": "fencing_01_57", "nw": "fencing_01_60", "se": "fencing_01_61"}   # chain link (40..43 are concrete panels)
DOORS = {"n": ("walls_commercial_01_59", "fixtures_doors_02_49"),      # the block wall's doorway, and its door
         "w": ("walls_commercial_01_58", "fixtures_doors_02_48")}
# what was laid first, and what takes its place
LOW_WALLS = {"industry_bunker_01_24": "walls_commercial_01_48", "industry_bunker_01_25": "walls_commercial_01_49",
             "industry_bunker_01_26": "walls_commercial_01_50", "industry_bunker_01_27": "walls_commercial_01_51"}
OLD_FRAMES = {"fixtures_doors_frames_01_36": "walls_commercial_01_58",
              "fixtures_doors_frames_01_38": "walls_commercial_01_59"}
TARMAC = "blends_street_01_64"
ROCK = f"{SHEET}_12"
ROCK_TALL, ROCK_MID, ROCK_LOW = f"{SHEET}_13", f"{SHEET}_14", f"{SHEET}_15"
ROCKS = (ROCK, ROCK_TALL, ROCK_MID, ROCK_LOW)
NATURAL = ("blends_natural", "blends_grassoverlays", "vegetation", "e_", "d_", "f_", "t_")


def entrance(header: dict, squares: dict, kind: str, top: tuple) -> int:
    """Build over one stair. Returns the squares written; 0 if it stands or cannot."""
    import town_stations as ts
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    hx, hy = top
    below = {names[t] for t in squares.get((hx, hy, -1), [NONE])[1:]}
    side = "n" if "fixtures_stairs_01_10" in below else "w" if "fixtures_stairs_01_2" in below else None
    if side is None:
        return 0
    dx, dy = (0, 1) if side == "n" else (1, 0)
    hole = {(hx + dx * i, hy + dy * i) for i in range(3)}
    if any((x, y, 0) in squares for x, y in hole):
        return 0

    def natural(x, y):
        vals = squares.get((x, y, 0))
        return vals is None or (vals[0] == NONE and all(names[t].startswith(NATURAL) for t in vals[1:]))

    if kind == "mouth":
        ex, ey = hx - dx, hy - dy
        if any(names[t].startswith(SHEET) for t in squares.get((ex, ey, 0), [NONE])[1:]):
            return 0
        px, py = dy, dx                                      # across the stair
        collar = {(x + px * s, y + py * s) for x, y in hole for s in (-1, 1)}
        collar |= {(hx + dx * 3 + px * s, hy + dy * 3 + py * s) for s in (-1, 0, 1)}
        apron = {(hx + dx * i + px * j, hy + dy * i + py * j) for i in range(-4, 6) for j in range(-3, 4)}
        if not all(natural(x, y) for x, y in collar | {(ex, ey)}):
            return 0
        for x, y in sorted(apron - hole):
            if not natural(x, y):                           # a picnic table, a path: left as it is
                continue
            h = mix(x, y)
            tiles = [FLOORS["cave"][h % 3]]
            if (x, y) in collar:
                tiles.append(ROCK)
            elif (x, y) == (ex + px, ey + py):
                tiles.append(WORK_LAMP)
            elif (x - ex, y - ey) != (0, 0) and (x, y) != (ex - dx, ey - dy) and h % 9 == 0:
                tiles.append(RUBBLE)
            p._put(squares, names, lookup, x, y, 0, NONE, tiles, replace=True)
        mouth_rocks(header, squares, top)
        return len(apron - hole)

    ox, oy, w, h = (hx - 2, hy - 1, 5, 6) if side == "n" else (hx - 1, hy - 2, 6, 5)
    door = (2, 0) if side == "n" else (0, 2)
    if any(r["name"] == GATEHOUSE and tuple(r["rects"][0][:2]) == (ox, oy) for r in header["rooms"]):
        return 0
    yard = (ox - 3, oy, ox + w + 7, oy + h + 8) if kind == "gate" else None
    x0, y0, x1, y1 = yard or (ox, oy, ox + w, oy + h)
    area = [(x, y) for x in range(x0, x1 + 2) for y in range(y0, y1 + 2)]
    if not all(natural(x, y) for x, y in area if (x, y) not in hole):
        return 0                 # something already stands there
    room = len(header["rooms"])
    header["rooms"].append({"name": GATEHOUSE, "z": 0, "rects": [(ox, oy, w, h)], "objects": []})
    header["buildings"].append([room])
    wrote = 0
    if yard:                     # paving in place of the lawn, never over the stair
        for x, y in area:
            if (x, y) not in hole and x <= x1 and y <= y1:
                p._put(squares, names, lookup, x, y, 0, NONE, [TARMAC], replace=True)
    for by in range(h):
        for bx in range(w):
            x, y = ox + bx, oy + by
            if (x, y) in hole:
                continue
            tiles = [FLOORS["mine"][(bx + by) % 2]]
            if (bx, by) == door:
                tiles.extend(DOORS[side])
            elif bx == 0 and by == 0:
                tiles.append(WALLS["bunker"]["nw"])
            elif bx == 0:
                tiles.append(WALLS["bunker"]["w"])
            elif by == 0:
                tiles.append(WALLS["bunker"]["n"])
            if (bx, by) == (w - 2, h - 2):
                tiles.append(HUNG_LAMP)
            p._put(squares, names, lookup, x, y, 0, room, tiles, replace=True)
            wrote += 1
    for by in range(h):
        p._put(squares, names, lookup, ox + w, oy + by, 0, NONE, [WALLS["bunker"]["w"]], replace=False)
    for bx in range(w):
        p._put(squares, names, lookup, ox + bx, oy + h, 0, NONE, [WALLS["bunker"]["n"]], replace=False)
    p._put(squares, names, lookup, ox + w, oy + h, 0, NONE, [WALLS["bunker"]["se"]], replace=False)
    ts._roof(squares, names, lookup, header, ox, oy, w, h, {(bx, by): room for bx in range(w) for by in range(h)})
    if yard:                     # the fence: its north side broken by the headhouse and the truck gate
        g0, g1 = ox + w + 2, ox + w + 4
        for x in range(x0, x1 + 1):
            if not (ox <= x <= ox + w) and not (g0 <= x <= g1):
                p._put(squares, names, lookup, x, y0, 0, NONE, [FENCE["nw" if x == x0 else "n"]], replace=False)
            p._put(squares, names, lookup, x, y1 + 1, 0, NONE, [FENCE["n"]], replace=False)
        for y in range(y0, y1 + 1):
            if y != y0:
                p._put(squares, names, lookup, x0, y, 0, NONE, [FENCE["w"]], replace=False)
            p._put(squares, names, lookup, x1 + 1, y, 0, NONE, [FENCE["w"]], replace=False)
        p._put(squares, names, lookup, x1 + 1, y1 + 1, 0, NONE, [FENCE["se"]], replace=False)
    return wrote


def mouth_rocks(header: dict, squares: dict, top: tuple) -> int:
    """Shape a mouth's collar into an outcrop: low rock at the way in rising to a tall back, a
    broken skirt of boulders behind it, and a ragged edge to the clay. The first collar was one
    block of a sprite eight times over, in a square clay yard. Returns the squares changed."""
    import whole_chunks as wc
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    hx, hy = top
    below = {names[t] for t in squares.get((hx, hy, -1), [NONE])[1:]}
    side = "n" if "fixtures_stairs_01_10" in below else "w" if "fixtures_stairs_01_2" in below else None
    if side is None:
        return 0
    dx, dy = (0, 1) if side == "n" else (1, 0)
    px, py = dy, dx

    def at(i, j):
        return (hx + dx * i + px * j, hy + dy * i + py * j, 0)

    def on(key):
        return [names[t] for t in squares.get(key, [NONE])[1:]]

    if not any(t in ROCKS for t in on(at(0, 1))):
        return 0                                             # no mouth was built here
    # the lawn around the yard, to give the clay's edge back in the same grass (blends_natural_02 is water)
    ring = [on(at(i, j)) for i in range(-5, 7) for j in range(-4, 5) if i in (-5, 6) or abs(j) == 4]
    lawn = [t[0] for t in ring if t and t[0].startswith("blends_natural_01")] or wc.GRASS
    changed = 0
    for i in range(-4, 6):
        for j in range(-3, 4):
            key = at(i, j)
            now = on(key)
            if not now or now[0] not in FLOORS["cave"] or any(t not in ROCKS and t != RUBBLE for t in now[1:]):
                continue                                     # the hole, the lamp, or not our clay
            h = mix(key[0], key[1])
            rock = None
            if abs(j) == 1 and 0 <= i <= 2:
                rock = (ROCK_LOW, ROCK_MID, ROCK)[i]
            elif i == 3 and abs(j) <= 1:
                rock = ROCK_TALL if j == 0 else ROCK
            elif (abs(j) == 2 and 1 <= i <= 3) or (i == 4 and abs(j) <= 1):
                rock = (ROCK_LOW, ROCK_MID, None, ROCK_LOW, None)[h % 5]
            if rock:
                want = [now[0], rock]
            elif ((i - 1) / 5.2) ** 2 + (j / 3.4) ** 2 > 0.82 + (h % 7) * 0.05:
                want = [lawn[h % len(lawn)]]
            else:
                continue
            if want != now:
                p._put(squares, names, lookup, *key, NONE, want, replace=True)
                changed += 1
    return changed


BED = ("furniture_bedding_01_1", "furniture_bedding_01_0")        # head north, foot south
LOCKER, CRATE = "furniture_storage_02_9", "furniture_storage_02_16"
FRIDGE, TABLE = "appliances_refrigeration_01_1", "furniture_tables_low_01_3"
RADIO, CABINET = "appliances_radio_01_0", "location_business_office_generic_01_17"
# What stands along a room's two furnished rows: the pieces of one group, repeated.
THEMES = (("barracks", ((BED,), (LOCKER,))),
          ("command", ((TABLE,), (RADIO,), (CABINET,))),
          ("stores", ((CRATE,), (CRATE,), (LOCKER,))),
          ("mess", ((TABLE,), (TABLE,), (FRIDGE,))))


def bare(squares: dict, key) -> bool:
    v = squares.get(key)
    return v is not None and len(v) == 2


def furnish_bunker(header: dict, squares: dict) -> int:
    """Each room off the bunker's corridors gets one theme in turn: two rows of it, clear
    of the doorways, on bare floor only. Returns the pieces set; 0 on a second run."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    mine = {i for i, n in enumerate(names) if n in (BED[0], RADIO)}
    total, number = 0, 0
    for room in header["rooms"]:
        if room["name"] != "sgf_cheesebunker":
            continue
        z = room["z"]
        for rx, ry, rw, rh in room["rects"]:
            if rw < 24 or rh < 2 * BAND:
                continue
            a0 = rx + rw // 2 - AISLE // 2
            for x0, x1 in ((rx, a0), (a0 + AISLE, rx + rw)):
                for y0 in range(ry, ry + rh, BAND):
                    number += 1
                    if y0 + 14 > ry + rh:
                        continue
                    theme, pieces = THEMES[(number - 1) % len(THEMES)]
                    inside = [(x, y, z) for x in range(x0, x1) for y in range(y0, y0 + 14)]
                    done = {t for k in inside for t in squares.get(k, [NONE])[1:]}
                    if done & mine or (theme in ("stores", "mess") and
                                       any(lookup.get(t) in done for t in (TABLE, FRIDGE))):
                        continue
                    n = 0
                    for row in (y0 + 3, y0 + 11):
                        for x in range(x0 + 3, x1 - 3, 3):
                            piece = pieces[n % len(pieces)][0]
                            tiles = piece if isinstance(piece, tuple) else (piece,)
                            spots = [(x, row + i, z) for i in range(len(tiles))]
                            if all(bare(squares, k) for k in spots):
                                for k, tile in zip(spots, tiles):
                                    p._put(squares, names, lookup, *k, squares[k][0], [tile], replace=False)
                                total += len(tiles)
                                n += 1
    return total


CELLAR = (WORK_LAMP, CRATE, CRATE, RUBBLE, RUBBLE, RUBBLE, RUBBLE)


def dress_cellars(header: dict, squares: dict) -> int:
    """A breach cellar: a work lamp, two crates and rubble, each on bare floor with bare
    floor all round it, so no way through is narrowed. Once per cellar."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    total = 0
    for room in header["rooms"]:
        if room["name"] != "sgf_breach" or room["z"] != -1:
            continue
        z = room["z"]
        floor = sorted((x, y, z) for rx, ry, rw, rh in room["rects"]
                       for x in range(rx, rx + rw) for y in range(ry, ry + rh))
        if any(names[t] in (WORK_LAMP, CRATE) for k in floor for t in squares.get(k, [NONE])[1:]):
            continue
        spots = []
        for x, y, _ in sorted(floor, key=lambda k: mix(k[0], k[1])):
            around = [(x + i, y + j, z) for i in (-1, 0, 1) for j in (-1, 0, 1)]
            if all(bare(squares, k) for k in around) and all(max(abs(x - a), abs(y - b)) > 1 for a, b, _ in spots):
                spots.append((x, y, z))
            if len(spots) == len(CELLAR):
                break
        for k, tile in zip(spots, CELLAR):
            p._put(squares, names, lookup, *k, squares[k][0], [tile], replace=False)
            total += 1
    return total


def furnishings(folder: Path, write: bool, backup, only) -> int:
    todo = 0
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        header = p.read_header(head)
        if not any(r["name"] in ("sgf_cheesebunker", "sgf_breach") for r in header["rooms"]):
            continue
        pack = folder / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        n = furnish_bunker(header, squares) + dress_cellars(header, squares)
        if not n:
            continue
        todo += n
        if write:
            save(head, pack, header, squares, version, backup / "furnishing")
    print(f"polish_underground: {todo} bunker and cellar pieces {'set' if write else 'to set'}")
    return todo


def raise_walls(header: dict, squares: dict) -> int:
    """The half-height walls become full height, and the headhouses' double-door frames
    the block wall's doorway. Rewrites the name table in place of each square; returns
    the squares changed."""
    names = header["names"]
    heads = [(x, y) for r in header["rooms"] if r["name"] == GATEHOUSE
             for x, y in p.cells_of(r["rects"])]
    low = {i: LOW_WALLS[n] for i, n in enumerate(names) if n in LOW_WALLS}
    frames = {i: OLD_FRAMES[n] for i, n in enumerate(names) if n in OLD_FRAMES}
    if not low and not (heads and frames):
        return 0
    lookup: dict = {}
    for i, n in enumerate(names):
        lookup.setdefault(n, i)
    heads = set(heads)
    changed = 0
    for key, v in squares.items():
        if not isinstance(key, tuple):
            continue
        swap = dict(low)
        if key[2] == 0 and (key[0], key[1]) in heads:
            swap.update(frames)                    # a police station's frame elsewhere is left
        if not any(t in swap for t in v[1:]):
            continue
        out = [v[0]]
        for t in v[1:]:
            if t in swap:
                if swap[t] not in lookup:
                    lookup[swap[t]] = len(names)
                    names.append(swap[t])
                out.append(lookup[swap[t]])
            else:
                out.append(t)
        squares[key] = out
        changed += 1
    return changed


def whole_ground(header: dict, squares: dict) -> int:
    """Grass on the empty ground of every chunk that holds another level: the game clears such
    a chunk's other levels (tools/whole_chunks.py). A headhouse's roof is a new level in
    chunks the packing had left part empty (Le Compte: its roof would have gone). Returns
    the squares laid."""
    import whole_chunks as wc
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    laid = 0
    for empty in wc.needs(squares).values():
        for x, y in empty:
            p._put(squares, names, lookup, x, y, 0, NONE, [wc.GRASS[(x * 7 + y * 13) % len(wc.GRASS)]], replace=True)
            laid += 1
    return laid


def entrances(folder: Path, write: bool, backup) -> int:
    todo = 0
    for stem, specs in ENTRANCES.items():
        head, pack = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
        if not head.exists():
            continue
        header = p.read_header(head)
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        n = sum(bool(entrance(header, squares, kind, top)) for kind, top in specs)
        n += sum(bool(mouth_rocks(header, squares, top)) for kind, top in specs if kind == "mouth")
        n += bool(raise_walls(header, squares))      # before the rooms' walls are looked for
        n += bool(bunker_rooms(header, squares))
        n += bool(whole_ground(header, squares))
        if not n:
            continue
        todo += n
        if write:
            (backup / "entrances").mkdir(parents=True, exist_ok=True)
            if not (backup / "entrances" / head.name).exists():
                shutil.copy2(head, backup / "entrances" / head.name)
                shutil.copy2(pack, backup / "entrances" / pack.name)
            with tempfile.TemporaryDirectory() as tmp:
                new = Path(tmp) / pack.name
                p.write_pack(new, version, header["lo"], header["hi"], squares)
                pack.write_bytes(new.read_bytes())
            head.write_bytes(p.write_header(header))
    print(f"polish_underground: {todo} entrances {'built' if write else 'to build'}")
    return todo


BAND = 16         # a bunker room's depth
AISLE = 4         # the corridor down the middle of each hall


def bunker_rooms(header: dict, squares: dict) -> int:
    """The bunker was two open halls (72 by 115 and 42 by 67). Each gets a corridor down its
    middle and rooms BAND deep off both sides, a two-square doorway into each. Walls only:
    the header's rooms stay, so the loot and the Lua that go by room name are as they were.
    Returns the wall pieces set; 0 if the halls are divided already."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    wall = WALLS["bunker"]
    set_ = 0

    def add(x, y, z, tile):
        nonlocal set_
        vals = squares.get((x, y, z))
        if vals is None or len(vals) < 2 or any("stairs" in names[t] for t in vals[1:]):
            return
        p._put(squares, names, lookup, x, y, z, vals[0], [tile], replace=False)
        set_ += 1

    for room in header["rooms"]:
        if room["name"] != "sgf_cheesebunker":
            continue
        z = room["z"]
        for rx, ry, rw, rh in room["rects"]:
            if rw < 24 or rh < 2 * BAND:
                continue
            a0 = rx + rw // 2 - AISLE // 2                    # the corridor's first column
            a1 = a0 + AISLE                                   # the first column east of it
            if lookup.get(wall["w"]) in squares.get((a0, ry + 1, z), [])[1:]:
                return 0
            for y in range(ry, ry + rh):
                off = (y - ry) % BAND
                if off not in (7, 8):                         # the doorways
                    add(a0, y, z, wall["w"])
                    add(a1, y, z, wall["w"])
                if off == 0 and y != ry:
                    for x in range(rx, rx + rw):
                        if not a0 <= x < a1:
                            add(x, y, z, wall["n"])
    return set_


def ceilings(header: dict, squares: dict) -> int:
    """A floor over every cave square that has nothing on the level above, and a wall where
    that new floor meets ground that was walkable. Viewpoint draws a ceiling over a room
    only when the square right above has a floor (viewpoint.world.Ceilings.below): the
    caves had two empty levels over them, so from below the player saw the underside of
    the ground. Run after link_flights, which takes an empty square above as unbuilt.
    Never at level 0, never over a stair. Returns the squares floored."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    places = place_map(header)
    new = set()
    for key, vals in squares.items():
        if not isinstance(key, tuple) or len(vals) < 2:
            continue
        x, y, z = key
        if z > -2 or places.get(key) is None or (x, y, z + 1) in squares:
            continue
        if any(names[t].startswith("fixtures_stairs_") for t in vals[1:]):
            continue                                          # the opening a flight climbs through
        new.add((x, y, z + 1))
    if not new:
        return 0
    old = {k for k, v in squares.items() if isinstance(k, tuple) and len(v) > 1}
    for x, y, z in sorted(new):
        p._put(squares, names, lookup, x, y, z, NONE, [FLOORS["cave"][mix(x, y) % 3]], replace=True)
    for x, y, z in sorted(new):
        for dx, dy in ((-1, 0), (0, -1), (1, 0), (0, 1)):
            if (x + dx, y + dy, z) not in old:
                continue
            wx, wy = (x, y) if (dx, dy) in ((-1, 0), (0, -1)) else (x + dx, y + dy)
            p._put(squares, names, lookup, wx, wy, z, squares[(wx, wy, z)][0],
                   [WALLS["cave"]["w" if dx else "n"]], replace=False)
    return len(new)


def walls_up(folder: Path, write: bool, backup, only) -> int:
    todo = 0
    old = [n.encode() + b"\n" for n in LOW_WALLS]
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        data = head.read_bytes()
        if not any(o in data for o in old):
            continue
        header = p.read_header(head)
        pack = folder / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        n = raise_walls(header, squares)
        if not n:
            continue
        todo += n
        if write:
            save(head, pack, header, squares, version, backup / "walls")
    print(f"polish_underground: {todo} half-height wall squares {'raised' if write else 'to raise'}")
    return todo


def cave_ceilings(folder: Path, write: bool, backup, only) -> int:
    todo = 0
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        header = p.read_header(head)
        if header["lo"] >= -1 or not any(r["z"] < -1 and r["name"].startswith("sgf_") for r in header["rooms"]):
            continue
        pack = folder / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        n = ceilings(header, squares)
        if not n:
            continue
        todo += n
        if write:
            save(head, pack, header, squares, version, backup / "ceilings")
    print(f"polish_underground: {todo} cave squares {'roofed over' if write else 'open to the ground above'}")
    return todo


def save(head: Path, pack: Path, header: dict, squares: dict, version: int, backup: Path) -> None:
    """Back both files up once, then write them in place (the test server's copies are hard links)."""
    backup.mkdir(parents=True, exist_ok=True)
    if not (backup / head.name).exists():
        shutil.copy2(head, backup / head.name)
        shutil.copy2(pack, backup / pack.name)
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / pack.name
        p.write_pack(new, version, header["lo"], header["hi"], squares)
        pack.write_bytes(new.read_bytes())
    head.write_bytes(p.write_header(header))


def links(folder: Path, write: bool, backup, only) -> int:
    todo = 0
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        header = p.read_header(head)
        if header["lo"] >= -1 or not any(r["z"] < -1 and r["name"].startswith("sgf_") for r in header["rooms"]):
            continue
        pack = folder / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        n = link_flights(header, squares)
        if not n:
            continue
        todo += n
        if write:
            (backup / "links").mkdir(parents=True, exist_ok=True)
            shutil.copy2(head, backup / "links" / head.name)
            shutil.copy2(pack, backup / "links" / pack.name)
            with tempfile.TemporaryDirectory() as tmp:
                new = Path(tmp) / pack.name
                p.write_pack(new, version, header["lo"], header["hi"], squares)
                pack.write_bytes(new.read_bytes())
            head.write_bytes(p.write_header(header))
    print(f"polish_underground: {todo} missing flights {'built' if write else 'to build'}")
    return todo


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    only = set(args[args.index("--cells") + 1].split(",")) if "--cells" in args else None
    if write and backup is None:
        print("polish_underground: --write needs --backup DIR")
        return 2
    todo, total = 0, {"floors": 0, "walls": 0, "lamps": 0, "dressing": 0}
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        header = p.read_header(head)
        if header["lo"] >= 0:
            continue
        if not any(r["z"] < 0 and r["name"].startswith("sgf_") for r in header["rooms"]):
            continue
        cx, cy = (int(v) for v in head.stem.split("_"))
        pack = folder / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        stats = polish(header, squares, cx, cy)
        if not any(stats.values()):
            continue
        todo += 1
        for k, v in stats.items():
            total[k] += v
        if not write:
            continue
        save(head, pack, header, squares, version, backup)
    print(f"polish_underground: {todo} cells {'rewritten' if write else 'to do'}: {total}")
    todo += walls_up(folder, write, backup, only)
    todo += links(folder, write, backup, only)
    todo += cave_ceilings(folder, write, backup, only)
    todo += entrances(folder, write, backup)
    todo += furnishings(folder, write, backup, only)      # after the rooms' walls
    return 0 if write or not todo else 1


if __name__ == "__main__":
    sys.exit(main())
