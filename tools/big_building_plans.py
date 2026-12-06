"""Floor plans for tools/rebuild_big_buildings.py: what a big building level holds.

Geometry only: a plan is rooms (square sets, walled or open), doors (pairs of
neighbouring squares), and furniture (square, sprite). tools/rebuild_big_buildings.py
lays it into the lots; tools/building_sanity.py checks the result.

The yardstick is vanilla: the Louisville and West Point warehouses, factories and
big-box stores. A level gets

  * its shape read first: the body (every square inside an 8 x 8 block of the
    footprint) is planned; a narrow spur of the footprint (no 4 x 4 block, 9 or
    more long) is a passage ("hall"), never racking; other bits join the open
    room beside them;
  * a front: the outer wall with the most doors (the street side); the main
    entrance is the front door nearest the middle;
  * an office wing at that entrance: a lobby on the door, offices, a pair of rest
    rooms, a break room and a janitor's closet either side, and on a big floor a
    corridor behind them; every room has a door, the lobby and the corridor open
    onto the floor;
  * the floor for its purpose: single rows of racking with 3 - 4 square aisles and
    cross aisles, machine lines and a walled parts room, a sales floor with
    checkouts at the entrance and a stockroom across the back, rows of storage
    units off corridors, or a bare floor in a building that stood empty;
  * a shipping dock along the wall with the most loading doors, when the purpose
    ships;
  * upper floors as offices either side of corridors with a spine through the
    stairs; basements as storage; a maze level (a school, flats, a clinic cut into
    tiny rooms) as its own kinds of room off corridors; a church as a nave of pews
    with an office wing; a narrow building (under 20 across) with its rooms across
    the far end, not a wing;
  * every room reachable: a room no walk reaches gets a door to one that is;
  * open floor split into rooms of at most 64 x 64 (the game keeps lights and
    zombies per room), never more than 5 times as long as wide, with no slivers.

Every number that shapes a building (wing length, aisle width, rack period, cross
aisle spacing, room mix, stocked share) is drawn from the building's own seed, so
two warehouses of one purpose are laid out differently.
"""
from __future__ import annotations

import collections
import hashlib

SIDES = ("N", "S", "W", "E")
OPP = {"N": "S", "S": "N", "W": "E", "E": "W"}
BAY = 24                # a vanilla warehouse room is at most ~600 squares
BODY = 8                       # a square of the body lies inside an 8 x 8 block of the footprint

# ------------------------------------------------------------------ sprites
RACK_X = ("furniture_shelving_01_26", "furniture_shelving_01_27")    # along x, facing S
RACK_Y = ("furniture_shelving_01_25", "furniture_shelving_01_24")    # along y, facing E
PALLET = "construction_01_5"
BOX = "furniture_storage_02_16"
BARREL = "industry_01_22"
BENCH_X = ("location_business_machinery_01_16", "location_business_machinery_01_17")
TOOLCAB = "location_business_machinery_01_32"
SHOP_SHELF = "location_shop_generic_01_62"           # facing S
MIL_CRATE = "location_military_generic_01_0"
MIL_LOCKER = "location_military_generic_01_22"
LOCKER = "furniture_storage_02_8"
GENERATOR = "appliances_misc_01_1"
DESK_X = ("location_business_office_generic_01_5", "location_business_office_generic_01_6")
FILING = "location_business_office_generic_01_16"
FRIDGE = "appliances_refrigeration_01_0"
TABLE = "furniture_tables_high_01_8"
COUNTER = {"N": "fixtures_counters_01_13", "S": "fixtures_counters_01_13", "E": "fixtures_counters_01_11",
           "W": "fixtures_counters_01_15"}
REGISTER = "location_shop_accessories_01_1"
CHAIR = {"N": "furniture_seating_indoor_01_51", "S": "furniture_seating_indoor_01_50",
         "E": "furniture_seating_indoor_01_49", "W": "furniture_seating_indoor_01_48"}       # by the way it faces
TOILET = {"S": "fixtures_bathroom_01_0", "E": "fixtures_bathroom_01_1", "W": "fixtures_bathroom_01_2",
          "N": "fixtures_bathroom_01_3"}          # by the way it faces
SINK = {"N": "fixtures_sinks_01_0", "E": "fixtures_sinks_01_1", "S": "fixtures_sinks_01_2",
        "W": "fixtures_sinks_01_3"}
BED_Y = ("furniture_bedding_01_9", "furniture_bedding_01_8")

FACING_AWAY = {"N": "S", "S": "N", "W": "E", "E": "W"}       # standing on the north wall it faces south
# pieces that come in four facings, by the way they face
OVEN = {"E": "appliances_cooking_01_0", "S": "appliances_cooking_01_1", "W": "appliances_cooking_01_2",
        "N": "appliances_cooking_01_3"}
FRIDGE_F = {"S": "appliances_refrigeration_01_0", "E": "appliances_refrigeration_01_1",
            "N": "appliances_refrigeration_01_2", "W": "appliances_refrigeration_01_3"}
KCOUNTER = {"N": "fixtures_counters_01_1", "E": "fixtures_counters_01_3", "S": "fixtures_counters_01_5",
            "W": "fixtures_counters_01_7"}
WALL_SHELF = {"S": "furniture_shelving_01_1", "E": "furniture_shelving_01_2", "W": "furniture_shelving_01_3",
              "N": "furniture_shelving_01_4"}
NIGHTSTAND = {"S": "furniture_storage_01_52", "E": "furniture_storage_01_53", "W": "furniture_storage_01_54",
              "N": "furniture_storage_01_55"}
MEDCAB = {"S": "fixtures_bathroom_01_28", "E": "fixtures_bathroom_01_29", "N": "fixtures_bathroom_01_37",
          "W": "fixtures_bathroom_01_38"}
TV = {"E": "appliances_television_01_0", "S": "appliances_television_01_1", "W": "appliances_television_01_2",
      "N": "appliances_television_01_3"}
LOCKER_F = {"S": "furniture_storage_02_0", "E": "furniture_storage_02_1", "N": "furniture_storage_02_2",
            "W": "furniture_storage_02_3"}
PEW_X = ("location_community_church_small_01_51", "location_community_church_small_01_52",
         "location_community_church_small_01_53")              # three squares along x, facing S
DESKLIKE = ("office", "medical", "clinic", "pharmacy", "bank", "police", "fire", "dentist", "aesthetic",
            "lobby", "reception", "post", "daycare", "spiffo", "cafe", "restaurant")


def seed_for(*parts) -> int:
    return int(hashlib.md5(":".join(map(str, parts)).encode()).hexdigest()[:8], 16)


class Dice:
    def __init__(self, seed):
        self.seed = seed

    def roll(self, *k) -> float:
        return (seed_for(self.seed, *k) % 10000) / 10000.0

    def pick(self, options, *k):
        return options[seed_for(self.seed, "pick", *k) % len(options)]

    def between(self, lo, hi, *k) -> int:
        return lo + seed_for(self.seed, "int", *k) % (hi - lo + 1)


# ------------------------------------------------------------------ shapes
def neighbours(c):
    x, y = c
    return ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))


def core(F: set, k: int) -> set:
    """The squares covered by k x k blocks lying wholly inside F."""
    anchors = [(x, y) for x, y in F
               if all((x + i, y + j) in F for i in range(k) for j in range(k))]
    return {(x + i, y + j) for x, y in anchors for i in range(k) for j in range(k)}


def components(S) -> list:
    S = set(S)
    out = []
    while S:
        seed = S.pop()
        comp, todo = {seed}, [seed]
        while todo:
            for n in neighbours(todo.pop()):
                if n in S:
                    S.discard(n)
                    comp.add(n)
                    todo.append(n)
        out.append(comp)
    return out


def bbox(S):
    xs = [x for x, _ in S]
    ys = [y for _, y in S]
    return min(xs), min(ys), max(xs), max(ys)


def to_xy(side, box, a, d):
    """A square `d` in from the `side` wall of `box`, at `a` along it."""
    x0, y0, x1, y1 = box
    if side == "N":
        return a, y0 + d
    if side == "S":
        return a, y1 - d
    if side == "W":
        return x0 + d, a
    return x1 - d, a


def along_range(side, box):
    x0, y0, x1, y1 = box
    return range(x0, x1 + 1) if side in "NS" else range(y0, y1 + 1)


def depth_of(side, box):
    x0, y0, x1, y1 = box
    return (y1 - y0 + 1) if side in "NS" else (x1 - x0 + 1)


def straight_runs(usable: set, side: str, box, depth: int):
    """[(start, length, at)]: stretches of the `side` wall that stand at one depth `at`
    with `depth` usable squares behind every square of the stretch."""
    runs = []
    run = None
    for a in along_range(side, box):
        at = None
        for d in range(depth_of(side, box)):
            if to_xy(side, box, a, d) in usable:
                at = d
                break
        ok = at is not None and all(to_xy(side, box, a, at + k) in usable for k in range(depth))
        if ok and run and run[2] == at and run[0] + run[1] == a:
            run[1] += 1
        else:
            if run:
                runs.append(tuple(run))
            run = [a, 1, at] if ok else None
    if run:
        runs.append(tuple(run))
    return runs


# ------------------------------------------------------------------ the plan
class Plan:
    def __init__(self, F: set):
        self.F = F
        self.room_of: dict = {}
        self.rooms: list = []           # [name, squares, walled]
        self.doors: list = []           # (a, b)
        self.furniture: list = []       # (square, sprite)
        self.taken: set = set()         # squares with furniture
        self.keep_clear: set = set()    # squares that must stay walkable
        self.door_zone: set = set()     # within 2 of a planned door: no racking
        self.meeting: set = set()

    def add_room(self, name, sqs, walled) -> int:
        sqs = {c for c in sqs if c in self.F and c not in self.room_of}
        if name == "meeting":
            name = "office"             # a meeting room: the game's office loot, a table in the middle
            self.meeting.add(len(self.rooms))
        if not sqs:
            return -1
        i = len(self.rooms)
        self.rooms.append([name, sqs, walled])
        for c in sqs:
            self.room_of[c] = i
        return i

    def door(self, a, b):
        self.doors.append((a, b))
        self.keep_clear |= {a, b}
        for c in (a, b):
            self.door_zone |= {(c[0] + i, c[1] + j) for i in range(-2, 3) for j in range(-2, 3)}

    def put(self, c, sprite):
        self.furniture.append((c, sprite))
        self.taken.add(c)


def door_between(plan: Plan, room: int, other_ok, reserved: set, prefer=None):
    """A door from `room` to a neighbour square in a room `other_ok` accepts: the shared
    edge nearest the middle of the shared stretch (or `prefer`). Returns True if placed."""
    sqs = plan.rooms[room][1]
    pairs = []
    for c in sqs:
        for n in neighbours(c):
            if n in plan.F and n not in sqs and other_ok(plan.room_of.get(n)) \
                    and c not in reserved and n not in reserved and c not in plan.taken and n not in plan.taken:
                pairs.append((c, n))
    if not pairs:
        return False
    if prefer is None:
        xs = [c[0] + n[0] for c, n in pairs]
        ys = [c[1] + n[1] for c, n in pairs]
        prefer = (sum(xs) / len(xs) / 2, sum(ys) / len(ys) / 2)
    # not in a corner: both squares beside the door on each side stay in their rooms
    def score(p):
        c, n = p
        mid = ((c[0] + n[0]) / 2, (c[1] + n[1]) / 2)
        dx, dy = (n[0] - c[0], n[1] - c[1])
        side = [(c[0] + dy, c[1] + dx), (c[0] - dy, c[1] - dx)]
        corner = sum(1 for s in side if s not in sqs)
        return corner * 1000 + abs(mid[0] - prefer[0]) + abs(mid[1] - prefer[1])
    pairs.sort(key=lambda p: (score(p), p))
    plan.door(*pairs[0])
    return True


# ------------------------------------------------------------------ wings
ROOM_POOL = {
    # name, width range
    "office": (5, 8), "bathroom": (4, 5), "breakroom": (6, 8), "janitor": (3, 3), "storage": (4, 6),
    "meeting": (8, 11), "garagestorage": (6, 8), "electronicsstorage": (6, 8),
    "generalstorestorage": (8, 12), "bedroom": (4, 6), "armystorage": (5, 7), "kitchen": (5, 7),
    "classroom": (8, 11), "library": (10, 14), "kidsbedroom": (4, 5), "livingroom": (6, 8),
    "diningroom": (8, 12), "gym": (12, 16), "closet": (2, 3), "laundry": (4, 5), "lockerroom": (6, 8),
    "prisoncells": (3, 4), "policelocker": (5, 7), "policeoutfitstorage": (4, 6), "armory": (4, 5),
    "medicalstorage": (4, 5), "clinic": (4, 6), "medical": (4, 6), "medicaloffice": (4, 6),
}
WING_SETS = (
    ("office", "bathroom", "bathroom", "office", "breakroom", "janitor"),
    ("office", "office", "bathroom", "bathroom", "breakroom", "janitor", "office"),
    ("breakroom", "bathroom", "bathroom", "office", "office", "storage"),
    ("office", "meeting", "bathroom", "bathroom", "office", "breakroom", "janitor"),
)
LOBBY_NAME = "office"            # a reception: desk loot, like a vanilla warehouse's front office


def wing(plan: Plan, dice: Dice, usable: set, box, side: str, entrance_a, names, lobby=True,
         corridor=True, depth=None):
    """Rooms along the `side` wall centred on `entrance_a`. Returns the squares used."""
    want_w = [dice.between(*ROOM_POOL.get(n, (5, 7)), "w", i, n) for i, n in enumerate(names)]
    lobby_w = dice.between(6, 8, "lobby") if lobby else 0
    room_d = depth or dice.between(6, 8, "depth")
    corr = 2 if corridor else 0
    total = lobby_w + sum(want_w)
    runs = [r for r in straight_runs(usable, side, box, room_d + corr) if r[1] >= 12]
    if not runs:
        return set()
    if entrance_a is None:
        entrance_a = sum(r[0] + r[1] / 2 for r in runs) / len(runs)
    # the run nearest the entrance
    run = min(runs, key=lambda r: (0 if r[0] <= entrance_a < r[0] + r[1] else 1,
                                   abs(r[0] + r[1] / 2 - entrance_a)))
    start, n, at = run
    # trim the room list to the run (keep at least lobby + 2 rooms)
    while total > n and len(want_w) > 2:
        total -= want_w.pop()
        names = names[:len(want_w)]
    if total > n:
        return set()
    a0 = int(round(entrance_a - lobby_w / 2)) if lobby else int(round(entrance_a - total / 2))
    a0 = max(start, min(a0, start + n - total))
    # rooms split either side of the lobby: half before, half after
    half = len(want_w) // 2
    left_w, right_w = want_w[:half], want_w[half:]
    left_n, right_n = names[:half], names[half:]
    if lobby:
        a_lobby = max(start + sum(left_w), min(a0, start + n - lobby_w - sum(right_w)))
    else:
        a_lobby = a0 + sum(left_w)
    used = set()
    rooms = []      # (index, a_from, a_to)
    a = a_lobby - sum(left_w)
    for name, w in zip(left_n, left_w):
        rooms.append((name, a, a + w))
        a += w
    if lobby:
        rooms.append(("@lobby", a, a + lobby_w))
        a += lobby_w
    for name, w in zip(right_n, right_w):
        rooms.append((name, a, a + w))
        a += w
    a_first, a_last = rooms[0][1], rooms[-1][2]
    ids = []
    for name, a1, a2 in rooms:
        if name == "@lobby":
            sqs = {to_xy(side, box, a, at + d) for a in range(a1, a2) for d in range(room_d + corr)}
            ids.append(("lobby", plan.add_room(LOBBY_NAME, sqs, True)))
        else:
            sqs = {to_xy(side, box, a, at + d) for a in range(a1, a2) for d in range(room_d)}
            ids.append((name, plan.add_room(name, sqs, True)))
        used |= sqs
    corridor_id = -1
    if corr:
        csqs = {to_xy(side, box, a, at + room_d + d) for a in range(a_first, a_last) for d in range(corr)}
        csqs -= used
        corridor_id = []
        for part in components(csqs):           # the lobby cuts the corridor in two
            corridor_id.append(plan.add_room("hall", part, True))
        used |= csqs
    return dict(used=used, ids=ids, corridor=corridor_id or -1, side=side, at=at, depth=room_d + corr,
                span=(a_first, a_last))


def wing_doors(plan: Plan, w: dict, hall_ok, reserved, dice: Dice):
    """Doors: each room into its corridor (or the floor), the lobby into each corridor and
    onto the floor, each corridor onto the floor at its far end."""
    lobby = next((i for n, i in w["ids"] if n == "lobby"), -1)
    corridors = [c for c in (w["corridor"] if w["corridor"] != -1 else []) if c >= 0]
    for name, i in w["ids"]:
        if i < 0 or i == lobby:
            continue
        if corridors:
            if not door_between(plan, i, lambda r: r in corridors, reserved):
                door_between(plan, i, hall_ok, reserved)
        else:
            if not door_between(plan, i, hall_ok, reserved):
                door_between(plan, i, lambda r: r == lobby, reserved)
    if lobby >= 0:
        door_between(plan, lobby, hall_ok, reserved)
        for c in corridors:
            door_between(plan, lobby, lambda r, c=c: r == c, reserved)
    for k, c in enumerate(corridors):
        sq = plan.rooms[c][1]
        ends = sorted(sq)
        prefer = ends[0] if (len(corridors) > 1 and k == 0) or (len(corridors) == 1 and dice.roll("cend") < 0.5) \
            else ends[-1]
        door_between(plan, c, hall_ok, reserved, prefer=prefer)


# ------------------------------------------------------------------ furnishing rooms
def wall_sides(plan: Plan, sqs: set, c):
    """The sides of square c that face out of the room (a wall stands there)."""
    out = []
    x, y = c
    for s, n in (("N", (x, y - 1)), ("S", (x, y + 1)), ("W", (x - 1, y)), ("E", (x + 1, y))):
        if n not in sqs:
            out.append(s)
    return out


# ------------------------------------------------------------------ vanilla stamps
_STAMPS = None
STAMP_ALIAS = {"meeting": "meetingroom", "clinic": "medclinic", "armory": "policestorage",
               "policeoutfitstorage": "policestorage", "schoolstorage": "storage",
               "electronicsstorage": "storage", "generalstorestorage": "storage",
               "factorystorage": "storage", "sportstorage": "storage", "medicaloffice": "office"}
MAX_STAMP_CONTAINERS = 48      # a vanilla room tops out about here; the game rolls each one


def stamps():
    global _STAMPS
    if _STAMPS is None:
        import gzip
        import json
        from pathlib import Path
        f = Path(__file__).with_name("vanilla_stamps.json.gz")
        _STAMPS = json.loads(gzip.decompress(f.read_bytes())) if f.is_file() else {}
        # a production hall: the shop floors of vanilla's own works (the guitar and wire
        # factories, the workshops, the metal shops, the factory floor)
        _STAMPS["_production"] = [st for k in ("guitarfactory", "workshop", "metalshop", "factory", "wirefactory")
                                  for st in _STAMPS.get(k, []) if st["w"] * st["h"] >= 60]
    return _STAMPS


def _groups(items):
    """A stamp's pieces: squares joined when they hold the same sheet side by side (a bed,
    a counter run), so a piece goes in whole or not at all."""
    at = {(dx, dy): tiles for dx, dy, tiles in items}
    sheet = {c: {t.rsplit("_", 1)[0] for t in tiles} for c, tiles in at.items()}
    seen, out = set(), []
    for c in sorted(at):
        if c in seen:
            continue
        todo, g = [c], []
        seen.add(c)
        while todo:
            q = todo.pop()
            g.append(q)
            for n in ((q[0] + 1, q[1]), (q[0] - 1, q[1]), (q[0], q[1] + 1), (q[0], q[1] - 1)):
                if n in at and n not in seen and sheet[n] & sheet[q]:
                    seen.add(n)
                    todo.append(n)
        out.append([(q, at[q]) for q in g])
    return out


def furnish_from_stamp(plan: Plan, name: str, sqs: set, dice: Dice, free, tag, blocked, cap=None) -> bool:
    """Lay the room out as vanilla lays out a room of that name: the stamp whose size fits
    best, anchored in the room's north-west corner, repeated across a bigger room (stock
    rooms, open offices) with an aisle between; pieces that would block a door are left out.
    True when a stamp was used."""
    lib = stamps()
    pool = lib.get(name) or lib.get(STAMP_ALIAS.get(name, ""), [])
    if not pool:
        return False
    x0, y0, x1, y1 = bbox(sqs)
    W, H = x1 - x0 + 1, y1 - y0 + 1
    cap = cap or MAX_STAMP_CONTAINERS
    fit = [s for s in pool if s["w"] <= W and s["h"] <= H and s["containers"] <= cap]
    if not fit:
        return False
    best = max(s["w"] * s["h"] for s in fit)
    near = [s for s in fit if s["w"] * s["h"] >= 0.7 * best]
    st = near[dice.between(0, len(near) - 1, tag, "stamp")]
    groups = _groups(st["items"])
    reps_x = max(1, (W + 1) // (st["w"] + 1)) if W >= 2 * st["w"] + 1 else 1
    reps_y = max(1, (H + 1) // (st["h"] + 1)) if H >= 2 * st["h"] + 1 else 1
    containers = 0
    placed = 0
    for ry in range(reps_y):
        for rx in range(reps_x):
            ox, oy = x0 + rx * (st["w"] + 1), y0 + ry * (st["h"] + 1)
            for g in groups:
                if (rx or ry or getattr(plan, "own_lamps", False)) and \
                        all(t.startswith("lighting_") for (_d, tiles) in g for t in tiles):
                    continue                   # one stamp's lamps a room: lights cost the game dear
                cs = [(ox + dx, oy + dy) for (dx, dy), _t in g]
                if any(c not in sqs or c in blocked or c in plan.taken or not free(*c) for c in cs):
                    continue
                n_cont = sum(1 for (_d, tiles) in g for t in tiles if t in CONTAINER_SPRITES)
                if containers + n_cont > cap:
                    continue
                for ((dx, dy), tiles) in g:
                    for t in tiles:
                        plan.furniture.append(((ox + dx, oy + dy), t))
                    plan.taken.add((ox + dx, oy + dy))
                containers += n_cont
                placed += 1
    return placed > 0


CONTAINER_SPRITES: set = set()     # filled by the rebuild from the tile properties


def furnish_room(plan: Plan, name: str, sqs: set, dice: Dice, free, tag, cap=None):
    """A few pieces against the room's walls, clear of its doors and the squares in front of them."""
    door_sqs = set()
    for a, b in plan.doors:
        if a in sqs or b in sqs:
            for c in (a, b):
                door_sqs |= {c, *neighbours(c)}
    near = getattr(plan, "near_opening", None)
    if furnish_from_stamp(plan, name, sqs, dice, free, tag,
                          door_sqs | {c for c in sqs if near and near(c[0], c[1], 1)}, cap):
        return
    spots = sorted(c for c in sqs if wall_sides(plan, sqs, c) and c not in door_sqs and free(*c)
                   and c not in plan.taken and not (near and near(c[0], c[1], 1)))
    if not spots:
        return
    x0, y0, x1, y1 = bbox(sqs)
    if name == "bathroom":
        # toilets in a row along one wall, a sink or two by the door wall
        side = dice.pick(("N", "S", "W", "E"), tag, "bath")
        line = [c for c in spots if side in wall_sides(plan, sqs, c) and len(wall_sides(plan, sqs, c)) == 1]
        for k, c in enumerate(line[::2][:3]):
            plan.put(c, TOILET[FACING_AWAY[side]])
        rest = [c for c in spots if c not in plan.taken and side not in wall_sides(plan, sqs, c)]
        if rest:
            s = wall_sides(plan, sqs, rest[0])[0]
            plan.put(rest[0], SINK[FACING_AWAY[s]])
        return
    if name == "classroom" and (x1 - x0) >= 6 and (y1 - y0) >= 5:
        # rows of desks two squares wide, facing the north wall
        for y in range(y0 + 2, y1, 3):
            for x in range(x0 + 1, x1 - 1, 4):
                pair = ((x, y), (x + 1, y))
                if all(c in sqs and free(*c) and c not in plan.taken and c not in door_sqs for c in pair):
                    plan.put(pair[0], DESK_X[0])
                    plan.put(pair[1], DESK_X[1])
        return
    if name == "library":
        for k, c in enumerate(spots):
            if k % 2 == 0 and c not in plan.taken:
                plan.put(c, WALL_SHELF[FACING_AWAY[wall_sides(plan, sqs, c)[0]]])
        return
    if name in ("clinic", "medical") and (x1 - x0) >= 3:
        kit_m = (BED_Y, MEDCAB, WALL_SHELF)
        step = max(1, len(spots) // 4)
        for k, piece in enumerate(kit_m):
            i = k * step
            if i >= len(spots) or spots[i] in plan.taken:
                continue
            c = spots[i]
            if isinstance(piece, tuple):
                b2 = (c[0], c[1] + 1)
                if b2 in sqs and free(*b2) and b2 not in plan.taken and b2 not in door_sqs:
                    plan.put(c, piece[0])
                    plan.put(b2, piece[1])
            else:
                plan.put(c, piece[FACING_AWAY[wall_sides(plan, sqs, c)[0]]])
        return
    if name.startswith(DESKLIKE) and name != "office":
        name = "office"
    if name == "office":
        # a desk two squares wide along the north wall, a chair in front, a filing cabinet
        north = [c for c in spots if "N" in wall_sides(plan, sqs, c) and (c[0] + 1, c[1]) in sqs
                 and (c[0] + 1, c[1]) in spots and "E" not in wall_sides(plan, sqs, c)]
        if north:
            c = north[len(north) // 2]
            plan.put(c, DESK_X[0])
            plan.put((c[0] + 1, c[1]), DESK_X[1])
            chair = (c[0], c[1] + 1)
            if chair in sqs and free(*chair) and chair not in plan.taken:
                plan.put(chair, CHAIR["N"])
        rest = [c for c in spots if c not in plan.taken and c not in {(x, y + 1) for x, y in plan.taken}]
        if rest:
            plan.put(rest[-1], FILING)
        if tag in plan.meeting and (x1 - x0) >= 5 and (y1 - y0) >= 4:
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            for c in ((cx, cy), (cx + 1, cy)):
                if c in sqs and free(*c) and c not in plan.taken:
                    plan.put(c, TABLE)
        return
    kit = {
        "breakroom": (FRIDGE, TABLE, CHAIR["N"], "counter"),
        "janitor": (LOCKER,),
        "storage": (BOX, BOX, PALLET),
        "garagestorage": (TOOLCAB, BOX, BARREL),
        "electronicsstorage": (BOX, BOX, PALLET, BOX),
        "generalstorestorage": (BOX, PALLET, BOX),
        "factorystorage": (TOOLCAB, BOX, BARREL, BOX),
        "producestorage": (BOX, BOX, PALLET),
        "grocerystorage": (FRIDGE, BOX, PALLET),
        "armystorage": (MIL_LOCKER, MIL_CRATE, MIL_CRATE),
        "kitchen": (FRIDGE_F, OVEN, KCOUNTER, KCOUNTER, KCOUNTER),
        "bedroom": (BED_Y, NIGHTSTAND, WALL_SHELF),
        "kidsbedroom": (BED_Y, NIGHTSTAND),
        "livingroom": (TV, NIGHTSTAND, WALL_SHELF),
        "diningroom": (KCOUNTER, TABLE, TABLE),
        "laundry": (WALL_SHELF, NIGHTSTAND),
        "closet": (WALL_SHELF,),
        "storageunit": (BOX, PALLET),
        "motelroom": (BED_Y, NIGHTSTAND, TV),
        "medicalstorage": (MEDCAB, WALL_SHELF, LOCKER_F),
        "schoolstorage": (WALL_SHELF, BOX, LOCKER_F),
        "sportstorage": (LOCKER_F, BOX, LOCKER_F),
        "lockerroom": (LOCKER_F, LOCKER_F, LOCKER_F, LOCKER_F),
        "prisoncells": (BED_Y, TOILET),
        "policelocker": (LOCKER_F, LOCKER_F, LOCKER_F),
        "policeoutfitstorage": (LOCKER_F, WALL_SHELF, LOCKER_F),
        "policestorage": (WALL_SHELF, BOX, LOCKER_F),
        "armory": (MIL_LOCKER, LOCKER_F),
        "gym": (LOCKER_F, LOCKER_F),
    }.get(name, (WALL_SHELF, BOX))
    if name.endswith("storage") or name in ("lockerroom", "policelocker", "armory", "janitor"):
        # a stock room is lined with shelving and boxes, not three pieces whatever its size:
        # the kit again for every 30 squares of room, as vanilla's back rooms
        kit = kit * max(1, min(4, len(sqs) // 30))
    step = max(1, len(spots) // (len(kit) + 1))
    for k, piece in enumerate(kit):
        i = (k + 1) * step
        if i >= len(spots):
            break
        c = spots[i]
        if c in plan.taken:
            continue
        if piece == "counter":
            plan.put(c, COUNTER[FACING_AWAY[wall_sides(plan, sqs, c)[0]]])
        elif isinstance(piece, dict):
            plan.put(c, piece[FACING_AWAY[wall_sides(plan, sqs, c)[0]]])
        elif isinstance(piece, tuple):
            b = (c[0], c[1] + 1)
            if b in sqs and free(*b) and b not in plan.taken and b not in door_sqs:
                plan.put(c, piece[0])
                plan.put(b, piece[1])
        else:
            plan.put(c, piece)


# ------------------------------------------------------------------ floors
def clear_ok(plan: Plan, c, free, reserved) -> bool:
    return (c in plan.F and c not in reserved and c not in plan.taken and c not in plan.keep_clear
            and c not in plan.door_zone and free(*c))


def rack_rows(plan, dice, area: set, free, reserved, door_near, fill, kind="racks", tag="r"):
    """Single rows of racking facing their aisle, parallel to the long side of `area`,
    with cross aisles. Returns pieces laid."""
    if len(area) < 40:
        return 0
    x0, y0, x1, y1 = bbox(area)
    horizontal = (x1 - x0) >= (y1 - y0)
    aisle = 4
    period = aisle + 1
    cross = 20                                       # the same plan in every bay: rows line up
    margin = 2
    placed = 0
    rows = range(y0 + margin, y1 - margin + 1, period) if horizontal else range(x0 + margin, x1 - margin + 1, period)
    cols = range(x0 + margin, x1 - margin) if horizontal else range(y0 + margin, y1 - margin)
    for ri, row in enumerate(rows):
        for col in cols:
            k = col - (x0 + margin if horizontal else y0 + margin)
            if k % cross >= cross - 3 or k % 2:          # a cross aisle every `cross`, racks two long
                continue
            a = (col, row) if horizontal else (row, col)
            b = (col + 1, row) if horizontal else (row, col + 1)
            front = [(a[0], a[1] + 1), (b[0], b[1] + 1)] if horizontal else [(a[0] + 1, a[1]), (b[0] + 1, b[1])]
            back = [(a[0], a[1] - 1), (b[0], b[1] - 1)] if horizontal else [(a[0] - 1, a[1]), (b[0] - 1, b[1])]
            ring = [(a[0] + dx, a[1] + dy) for dx in range(-margin, 3 + margin) for dy in range(-margin, 1 + margin)] \
                if horizontal else [(a[0] + dx, a[1] + dy) for dx in range(-margin, 1 + margin) for dy in range(-margin, 3 + margin)]
            if not all(c in area for c in ring):
                continue                                   # two squares clear of every wall and room
            if not all(clear_ok(plan, c, free, reserved) for c in (a, b, *front, *back)):
                continue
            if door_near(*a, 3) or door_near(*b, 3):
                continue
            r = dice.roll(tag, a)
            if kind == "racks":
                pieces = (RACK_X if horizontal else RACK_Y) if r < fill else \
                    ((PALLET, PALLET) if r < fill + 0.12 else ((PALLET, BOX) if r < fill + 0.18 else None))
            elif kind == "shop":
                pieces = (SHOP_SHELF, SHOP_SHELF) if r < 0.92 else None
            elif kind == "military":
                pieces = (MIL_CRATE, PALLET) if r < fill else ((PALLET, PALLET) if r < fill + 0.2 else None)
            else:
                pieces = (BOX, PALLET) if r < fill else None
            if pieces:
                plan.put(a, pieces[0])
                plan.put(b, pieces[1])
                placed += 1
    return placed


def machine_lines(plan, dice, area, free, reserved, door_near, fill, tag="m"):
    """Workbench lines with a tool cabinet, pallets of stock between them."""
    if len(area) < 60:
        return 0
    x0, y0, x1, y1 = bbox(area)
    gap_y = dice.between(5, 7, tag, "gy")
    gap_x = dice.between(7, 10, tag, "gx")
    placed = 0
    for y in range(y0 + 3, y1 - 2, gap_y):
        for x in range(x0 + 3, x1 - 4, gap_x):
            island = [(x + i, y + j) for i in range(-1, 4) for j in range(-1, 3)]
            if not all(c in area and clear_ok(plan, c, free, reserved) for c in island) or door_near(x, y, 3):
                continue
            r = dice.roll(tag, x, y)
            if r < fill:
                plan.put((x, y), BENCH_X[0])
                plan.put((x + 1, y), BENCH_X[1])
                plan.put((x + 2, y), TOOLCAB if r < fill * 0.6 else BARREL)
                plan.put((x, y + 1), CHAIR["N"])
                placed += 1
            elif r < fill + 0.25:
                plan.put((x, y), PALLET)
                plan.put((x + 1, y), BOX)
                placed += 1
    return placed


def sparse(plan, dice, area, free, reserved, door_near, share, tag="v"):
    """A pallet or a box here and there: a floor that stood empty or a storeroom."""
    placed = 0
    x0, y0, _x1, _y1 = bbox(area) if area else (0, 0, 0, 0)
    for c in sorted(area):
        x, y = c
        if (x - x0) % 9 == 4 and (y - y0) % 11 == 5 and dice.roll(tag, c) < share and \
                all(clear_ok(plan, (x + i, y + j), free, reserved) for i in (-1, 0, 1) for j in (-1, 0, 1)) \
                and all((x + i, y + j) in area for i in (-2, 0, 2) for j in (-2, 0, 2)) and not door_near(x, y, 2):
            plan.put(c, PALLET if dice.roll(tag, "p", c) < 0.7 else BOX)
            placed += 1
    return placed


def checkouts(plan, dice, area, side, box, entrance_a, free, reserved, door_near):
    """Two to four checkout counters with a register, a few squares in from the entrance wall."""
    n = dice.between(2, 4, "tills")
    placed = 0
    for k in range(n):
        a = int(entrance_a) + (k - n // 2) * 4 + 3
        line = [to_xy(side, box, a, d) for d in range(5, 8)]
        if not all(c in area and clear_ok(plan, c, free, reserved) for c in line) or door_near(*line[0], 2):
            continue
        plan.put(line[0], COUNTER[side])
        plan.put(line[1], REGISTER)
        plan.put(line[2], COUNTER[side])
        placed += 1
    return placed


def walled_room(plan, dice, area, name, w, h, corner_pref, reserved):
    """A walled w x h room in a corner of `area` (keeps 3 squares of aisle round it)."""
    x0, y0, x1, y1 = bbox(area)
    corners = [(x0, y0), (x1 - w + 1, y0), (x0, y1 - h + 1), (x1 - w + 1, y1 - h + 1)]
    order = corners[corner_pref % 4:] + corners[:corner_pref % 4]
    for cx, cy in order:
        sqs = {(cx + i, cy + j) for i in range(w) for j in range(h)}
        if all(c in area and c not in reserved and c not in plan.room_of for c in sqs):
            return plan.add_room(name, sqs, True)
    return -1


def split_bays(F_open: set, name: str, bay: int = 0):
    """Open floor as rooms of at most BAY x BAY, cut on even lines, no slivers."""
    BAY = bay or globals()["BAY"]
    if not F_open:
        return []
    x0, y0, x1, y1 = bbox(F_open)
    W, H = x1 - x0 + 1, y1 - y0 + 1
    nx = max(1, -(-W // BAY), -(-W // (5 * H)))       # never more than 5 times as long as wide
    ny = max(1, -(-H // BAY), -(-H // (5 * W)))
    wx = (x1 - x0 + 1) / nx
    wy = (y1 - y0 + 1) / ny
    bays = collections.defaultdict(set)
    for x, y in F_open:
        bays[(min(nx - 1, int((x - x0) / wx)), min(ny - 1, int((y - y0) / wy)))].add((x, y))
    # pieces of a bay that the footprint cuts apart, and thin or tiny ones, join a neighbour
    parts = []
    for key in sorted(bays):
        parts += components(bays[key])
    parts.sort(key=len, reverse=True)
    owner = {}
    for i, p in enumerate(parts):
        for c in p:
            owner[c] = i

    def thin(p):
        if len(p) < 100:
            return True
        bx0, by0, bx1, by1 = bbox(p)
        return min(bx1 - bx0, by1 - by0) < 7
    changed = True
    while changed:
        changed = False
        for i, p in enumerate(parts):
            if not p or not thin(p):
                continue
            touch = collections.Counter(owner[n] for c in p for n in neighbours(c) if n in owner and owner[n] != i)
            if not touch:
                continue
            j = touch.most_common(1)[0][0]
            for c in p:
                owner[c] = j
            parts[j] |= p
            parts[i] = set()
            changed = True
    return [(name, p) for p in parts if p]


# ------------------------------------------------------------------ the level
def exterior_doors(F, edge_kind):
    """{side: [(square, along)]}: the doors on the footprint's outer edges."""
    out = {s: [] for s in SIDES}
    for x, y in F:
        for s, n, edge_sq, e in (("N", (x, y - 1), (x, y), "N"), ("S", (x, y + 1), (x, y + 1), "N"),
                                 ("W", (x - 1, y), (x, y), "W"), ("E", (x + 1, y), (x + 1, y), "W")):
            if n in F:
                continue
            if edge_kind(edge_sq, e) == "door":
                out[s].append(((x, y), x if s in "NS" else y))
    return out


FRONT_SEQ = ("office", "office", "breakroom", "bathroom", "bathroom", "lockerroom", "meeting", "office",
             "janitor", "security", "office", "storage", "office", "breakroom")


def front_office_band(plan, body, box, front, usable):
    """The squares of the body within the front office depth of the front wall: a fifth
    of the building's depth, 14 to 24 squares. Empty for a building too shallow."""
    x0, y0, x1, y1 = box
    depth = (y1 - y0 + 1) if front in "NS" else (x1 - x0 + 1)
    if depth < 40:
        return set()
    d = max(14, min(24, depth // 5))
    def dist(c):
        return {"N": c[1] - y0, "S": y1 - c[1], "W": c[0] - x0, "E": x1 - c[0]}[front]
    band = {c for c in body if dist(c) < d and c in usable}
    return band if len(band) >= 300 else set()

GIANT = 20000          # a level this big laid out as offices would hold thousands of rooms
LAMP = "cave_sgf_01_23"      # the hung lamp of tools/polish_underground.py


def departments(plan, dice, usable, box, sides, zones, depth, reserved, avoid=frozenset()):
    """Vanilla's walled rooms along the walls of a big floor (the metal shop, welding
    booths, paint shop, QC lab, cold rooms, tool crib, stock cage of a vanilla factory or
    warehouse): `zones` [(room name, width)] laid side by side in strips `depth` deep
    against the `sides` walls, in turn, until the zones run out. Returns the room ids."""
    made = []
    queue = list(zones)
    for side in sides:
        if not queue:
            break
        free_sqs = usable - set(plan.room_of) - reserved - set(avoid)
        for start, n, at in sorted(straight_runs(free_sqs, side, box, depth), key=lambda r: -r[1]):
            a = start + 3                                # an aisle at each end of the strip
            while queue and a + queue[0][1] <= start + n - 3:
                name, w = queue[0]
                sqs = {to_xy(side, box, aa, at + k) for aa in range(a, a + w) for k in range(depth)}
                if all(c in free_sqs and c not in plan.room_of for c in sqs):
                    made.append(plan.add_room(name, sqs, True))
                    queue.pop(0)
                a += w
            if not queue:
                break
    return [i for i in made if i >= 0]

MACHINE_ROOMS = ("factory", "radiofactory", "cabinetfactory")        # production lines
RACK_ROOMS = ("warehouse", "storage", "factorystorage", "grocerystorage", "producestorage", "carsupply",
              "electronicsstorage", "furniturestorage", "loggingwarehouse", "clothingstorage",
              "departmentstorage", "outdoorsupply_storage", "officestorage", "coldstorage", "groceryfreezer")


def department_grid(plan, dice, area, mix, size, aisle, reserved, walled=True):
    """The floor as vanilla's factories and business parks are: walled departments
    (production halls, the metal shop, the paint shop, the QC lab, cold rooms, tenant
    warehouses) in blocks of `size`, `aisle` squares of open floor between them (the
    walkways and truck lanes). `mix` [(room name, weight)]. Returns the room ids."""
    if not area:
        return []
    x0, y0, x1, y1 = bbox(area)
    bw, bh = size
    if (x1 - x0) < (y1 - y0):
        bw, bh = bh, bw                        # blocks run with the floor's long side
    names = [n for n, w in mix for _k in range(w)]
    made = []
    # a walkway round the rooms already planned (the front offices, the cold rooms on the
    # walls), so their doors open onto floor, not onto a department's wall
    a2 = max(3, aisle)
    near_rooms = {(c[0] + dx, c[1] + dy) for c, i in plan.room_of.items() if plan.rooms[i][2]
                  for dx in range(-a2, a2 + 1) for dy in range(-a2, a2 + 1)}
    area = area - near_rooms
    ys, gy = [], y0
    while gy <= y1:
        h_ = int(bh * (0.7 + 0.6 * dice.roll("gh", gy)))
        ys.append((gy, h_))
        gy += h_ + aisle
    for gy, bh_ in ys:
        gx = x0
        while gx <= x1:
            bw_ = int(bw * (0.6 + 0.8 * dice.roll("gw", gx, gy)))
            rect = {(x, y) for x in range(gx, min(gx + bw_, x1 + 1)) for y in range(gy, min(gy + bh_, y1 + 1))}
            gx += bw_ + aisle
            if len(rect) < 0.45 * bw_ * bh_:
                continue                       # an offcut by the far wall: floor, not a room
            sqs = {c for c in rect if c in area and c not in plan.room_of and c not in reserved}
            if len(sqs) < 0.75 * len(rect):
                continue
            sqs = max(components(sqs), key=len)
            if len(sqs) < 60 or not core(sqs, 4):
                continue
            name = names[dice.between(0, len(names) - 1, "dept", gx, gy)]
            made.append(plan.add_room(name, sqs, walled))
    return [i for i in made if i >= 0]


def fit_department(plan, dice, i, free, reserved, door_near, fill):
    """Fit out one department: production lines, racking, or vanilla's own room."""
    name, sqs, walled = plan.rooms[i]
    if not walled:
        # a store's department on the open sales floor: vanilla's own shop laid out across it
        # (its stock about as thick as a vanilla shop's), shop shelving where vanilla has none
        before = len(plan.furniture)
        furnish_from_stamp(plan, name, sqs, dice, free, i,
                           {c for c in sqs if any(n not in sqs for n in neighbours(c))}, cap=max(48, len(sqs) // 9))
        if len(plan.furniture) == before:
            rack_rows(plan, dice, sqs, free, reserved, door_near, 1.0, kind="shop", tag=f"s{i}")
        return
    inner = {c for c in sqs if all(n in sqs for n in neighbours(c))}
    if name in MACHINE_ROOMS:
        before = len(plan.furniture)
        furnish_room(plan, "_production", sqs, dice, free, i)
        if len(plan.furniture) == before:
            machine_lines(plan, dice, inner, free, reserved, door_near, max(fill, 0.45), tag=f"d{i}")
        return
    before = len(plan.furniture)
    furnish_room(plan, name, sqs, dice, free, i)
    if len(plan.furniture) == before and name in RACK_ROOMS:
        rack_rows(plan, dice, inner, free, reserved, door_near, fill, tag=f"d{i}")

STORE_FRONT_ROW = (("clothesstore", 5), ("shoestore", 2), ("electronicsstore", 3), ("toystore", 2))
STORE_BACK_ROW = (("grocery", 7), ("housewarestore", 3), ("toolstore", 3), ("gardenstore", 2))


def store_floor(plan, dice, main, box, front, reserved):
    """A big-box store's sales floor as one layout: a racetrack aisle inside the front (the
    checkouts and customer service stand between it and the doors), departments of their
    own sizes in a front and a back row with cross aisles between them, the grocery block
    across the back with its coolers on the back wall. Each department once. Returns the
    department room ids (open rooms, not walled)."""
    if not main:
        return []
    x0, y0, x1, y1 = box

    def ad(c):
        a = c[0] if front in "NS" else c[1]
        d = {"N": c[1] - y0, "S": y1 - c[1], "W": c[0] - x0, "E": x1 - c[0]}[front]
        return a, d
    pts = {c: ad(c) for c in main}
    a_lo, a_hi = min(a for a, _d in pts.values()), max(a for a, _d in pts.values())
    d_lo, d_hi = min(d for _a, d in pts.values()), max(d for _a, d in pts.values())
    front_aisle = d_lo + 12                   # checkouts and the front of the store before it
    lo, hi = front_aisle + 3, d_hi - 3        # a back aisle along the stockroom
    if hi - lo < 16:
        return []
    rows = [(lo, hi, STORE_BACK_ROW)] if hi - lo < 44 else \
        [(lo, (lo + hi) // 2 - 2, STORE_FRONT_ROW), ((lo + hi) // 2 + 2, hi, STORE_BACK_ROW)]
    made = []
    for r_lo, r_hi, depts in rows:
        total = sum(w for _n, w in depts)
        span = a_hi - a_lo + 1 - 3 * (len(depts) - 1)
        at = a_lo
        for k, (name, w) in enumerate(depts):
            width = span * w // total if k < len(depts) - 1 else a_hi - at + 1
            sqs = {c for c, (a, d) in pts.items() if at <= a < at + width and r_lo <= d <= r_hi
                   and c not in plan.room_of and c not in reserved}
            at += width + 3                    # a cross aisle
            if len(sqs) < 80:
                continue
            sqs = max(components(sqs), key=len)
            i = plan.add_room(name, sqs, False)
            if i < 0:
                continue
            made.append(i)
            if name == "grocery":
                # the coolers: a run of fridges on the back wall of the grocery block
                face = front
                for c in sorted(sqs):
                    if pts[c][1] == r_hi and pts[c][0] % 6 != 5 and clear_ok(plan, c, lambda x, y: True, reserved):
                        plan.put(c, FRIDGE_F[face])
    return made


def plan_level(F, stairs, purpose, spec, seed, z, free, edge_kind, door_near, street=None, landings=()):
    """The whole plan for one level. `free(x, y)` bare floor; `edge_kind(square, 'W'|'N')`
    'wall' / 'door' / None; `door_near(x, y, r)` a door or window within r."""
    plan = Plan(set(F))
    plan.near_opening = door_near      # furniture keeps clear of outer doors and windows
    plan.own_lamps = bool(spec.get("lamps"))     # a dug level hangs its own lamps: none from stamps
    dice = Dice(seed)
    reserved = set()
    for x, y in stairs:
        for a in range(x - 1, x + 2):
            for b in range(y - 1, y + 2):
                reserved.add((a, b))
    reserved |= set(landings)
    body = core(plan.F, BODY)
    if len(body) < 0.5 * len(plan.F):
        body = core(plan.F, 5)
    box = bbox(body or plan.F)
    usable = {c for c in body if c not in reserved and free(*c)}
    doors_out = exterior_doors(plan.F, edge_kind)
    # the front: most doors (the street breaks ties); the dock: most doors of the rest
    def side_score(s):
        return len(doors_out[s]) * 10 + (street.get(s, 0) if street else 0)
    front = max(SIDES, key=lambda s: (side_score(s), -SIDES.index(s)))
    entrance = None
    if doors_out[front]:
        mid = sum(a for _c, a in doors_out[front]) / len(doors_out[front])
        entrance = min((a for _c, a in doors_out[front]), key=lambda a: abs(a - mid))
    others = [s for s in SIDES if s != front]
    dock_side = max(others, key=lambda s: (len(doors_out[s]), s == OPP[front]))
    big = len(body) >= 2500
    style = spec["style"]
    if style == "office_floor" and len(body) >= GIANT:
        # a giant floor (a KnoxMap block 300 squares across): offices along the front, the
        # rest records and mezzanine storage in racked bays, not thousands of little rooms
        style = "racks"
        spec = dict(spec, hall=spec.get("giant_hall", "officestorage"), rack_fill=0.35, dock=None,
                    front_seq=spec.get("seq") or FRONT_SEQ,
                    grid=(("officestorage", 3), ("office", 2), ("meetingroom", 1), ("storage", 1), ("policearchive", 1)),
                    block_size=(26, 20),
                    zones=(("meetingroom", 10), ("officestorage", 10), ("breakroom", 8), ("bathroom", 6),
                           ("bathroom", 6), ("janitor", 4), ("office", 9), ("security", 6)), zone_depth=8)

    def hall_ok(r):
        return r is None or r < 0 or not plan.rooms[r][2]

    wing_info = None
    thin = min(box[2] - box[0], box[3] - box[1]) + 1 < 20
    if style == "office_floor":
        office_floor(plan, dice, body, usable, box, reserved, free, door_near, spec.get("seq"),
                     front if doors_out[front] else None, entrance)
    elif thin:
        names = list(spec.get("block") or ("office", "bathroom"))[:2]
        wing_info = end_rooms(plan, dice, usable, box, names, entrance, front)
    elif style == "units":
        wing_info = wing(plan, dice, usable, box, front, entrance, list(spec["block"]), lobby=True,
                         corridor=False, depth=6)
        storage_units(plan, dice, body, usable, box, front, reserved)
    elif big and style in ("racks", "machines", "aisles") and spec.get("front_band", True) \
            and front_office_band(plan, body, box, front, usable):
        # front of house as vanilla builds it: a block of walled rooms along the front wall
        # (reception, offices, shipping office, break room, rest rooms, locker room) on
        # corridors that open onto the floor behind
        band = front_office_band(plan, body, box, front, usable)
        office_floor(plan, dice, band, band & usable, bbox(band), reserved, free, door_near,
                     spec.get("front_seq") or FRONT_SEQ, front if doors_out[front] else None, entrance)
        usable = usable - band
    else:
        names = list(spec.get("block") or dice.pick(WING_SETS, "wingset"))
        if spec.get("block") is None and not big:
            names = names[:4]
        wing_info = None
        for side in [front] + [s2 for s2 in SIDES if s2 != front]:
            # the front offices, on the front wall, else the first wall long enough
            got = wing(plan, dice, usable, box, side, entrance if side == front else None, names,
                       lobby=spec.get("lobby", True) and style != "military",
                       corridor=big and style != "military")
            if got:
                wing_info = got
                break
        wing_info = wing_info or set()
    # rooms the purpose walls off on its floor
    extra = []
    if spec.get("zones") and big:
        # the walled rooms vanilla puts along a big floor's walls: back wall first, then the
        # sides; never the dock wall; the front of a store only clear of its entrance
        sides = [OPP[front]] + [s2 for s2 in SIDES if s2 not in (front, OPP[front])]
        if spec.get("dock"):
            sides = [s2 for s2 in sides if s2 != dock_side]
        avoid = set()
        if spec.get("zones_front"):
            sides = [front] if spec.get("zones_front") == "only" else sides + [front]
            if entrance is not None:
                avoid = {c for c in usable if abs((c[0] if front in "NS" else c[1]) - entrance) < 12}
        extra += departments(plan, dice, usable, box, sides, spec["zones"], spec.get("zone_depth", 10),
                             reserved, avoid)
    for k, (name, w, h) in enumerate(spec.get("rooms", ())):
        if len(body) < (w + 6) * (h + 6) * 3:
            continue
        i = walled_room(plan, dice, usable - set(plan.room_of), name, w, h,
                        dice.between(0, 3, "corner", k), reserved)
        if i >= 0:
            extra.append(i)
    # a stockroom across the back of a store
    if style == "aisles":
        back = OPP[front]
        runs = [r for r in straight_runs(usable - set(plan.room_of), back, box, 10) if r[1] >= 16]
        if runs:
            start, n, at = max(runs, key=lambda r: r[1])
            d = dice.between(9, 12, "stockd")
            if n > 6 * d:                       # never a long thin stockroom: the middle stretch
                start, n = start + (n - 6 * d) // 2, 6 * d
            sqs = {to_xy(back, box, a, at + k) for a in range(start, start + n) for k in range(d)}
            if all(c in usable and c not in plan.room_of for c in sqs):
                extra.append(plan.add_room(spec.get("stock", "generalstorestorage"), sqs, True))
    # the dock
    dock = set()
    if spec.get("dock") and len(body) >= 1500:
        runs = [r for r in straight_runs(usable - set(plan.room_of), dock_side, box, 8) if r[1] >= 14]
        if runs:
            start, n, at = max(runs, key=lambda r: r[1])
            d = dice.between(7, 9, "dockd")
            if n > 6 * d:                       # a dock along part of the wall, by the doors
                start, n = start + (n - 6 * d) // 2, 6 * d
            dock = {to_xy(dock_side, box, a, at + k) for a in range(start, start + n) for k in range(d)}
            dock = {c for c in dock if c in plan.F and c not in plan.room_of}
            if len(dock) < 60:
                dock = set()
    # narrow wings of the footprint (a covered way, a 2-wide spur): passages, not floor bays
    arms = set()
    for comp in components(plan.F - core(plan.F, 5)):
        bx0, by0, bx1, by1 = bbox(comp)
        if not core(comp, 4) and max(bx1 - bx0, by1 - by0) >= 9:
            arms |= comp
    open_floor = plan.F - set(plan.room_of) - dock - arms
    # doors for every walled room
    if wing_info:
        wing_doors(plan, wing_info, hall_ok, reserved, dice)
    for i in extra:
        door_between(plan, i, hall_ok, reserved)
        if plan.rooms[i][0] in ("generalstorestorage", "departmentstorage", "clothingstorage"):
            # a second door at the other end of a long stockroom
            sqs = plan.rooms[i][1]
            far = max(sqs) if dice.roll("sd") < 0.5 else min(sqs)
            door_between(plan, i, hall_ok, reserved, prefer=far)
    # fit out the floor
    main = (open_floor & body) - reserved
    depts = []
    if spec.get("grid") and big:
        depts = department_grid(plan, dice, main, spec["grid"], spec.get("block_size", (26, 20)),
                                spec.get("aisle", 4), reserved)
        for i in depts:
            door_between(plan, i, hall_ok, reserved)
            if len(plan.rooms[i][1]) >= 300:   # a big department: a second door at its far end
                sqs = plan.rooms[i][1]
                door_between(plan, i, hall_ok, reserved, prefer=max(sqs) if dice.roll("dd", i) < 0.5 else min(sqs))
        open_floor = open_floor - set(plan.room_of)
        main = (open_floor & body) - reserved
        style = "grid"                         # the walkways between stay clear
    sections = []
    if spec.get("store_floor") and big and style == "aisles":
        sections = store_floor(plan, dice, main, box, front, reserved)
        depts += sections
        main = (open_floor & body) - reserved - set(plan.room_of)
    fill = spec["fill"] * (0.85 + 0.3 * dice.roll("fill"))
    if spec.get("lanes") and main:
        # truck lanes: a drive five squares wide down the long axis and across it, kept clear
        x0, y0, x1, y1 = bbox(main)
        mx, my = (x0 + x1) // 2, (y0 + y1) // 2
        lane = {c for c in main if abs(c[1] - my) <= 2} if (x1 - x0) >= (y1 - y0) else \
            {c for c in main if abs(c[0] - mx) <= 2}
        step = 48
        for c in main:
            k = (c[0] - x0) if (x1 - x0) >= (y1 - y0) else (c[1] - y0)
            if k % step in (step // 2 - 2, step // 2 - 1, step // 2, step // 2 + 1, step // 2 + 2):
                lane.add(c)
        plan.keep_clear |= lane
    if style == "racks":
        rack_fill = spec.get("rack_fill", 1.0 if len(body) < GIANT else 0.5)     # whole rows, as vanilla
        rack_rows(plan, dice, main, free, reserved, door_near, rack_fill)
    elif style == "machines":
        # the production hall: vanilla's own factory floors laid across it, machine lines
        # where none fit
        before = len(plan.furniture)
        furnish_from_stamp(plan, "_production", main, dice, free, "hall",
                           {c for c in main if door_near(c[0], c[1], 2) or any(n in plan.room_of and plan.rooms[plan.room_of[n]][2] for n in neighbours(c))},
                           cap=max(48, len(main) // 25))
        if len(plan.furniture) == before:
            machine_lines(plan, dice, main, free, reserved, door_near, fill)
    elif style == "aisles":
        checkouts(plan, dice, main, front, box, entrance if entrance is not None else
                  (along_range(front, box).start + along_range(front, box).stop) / 2, free, reserved, door_near)
        shop_floor = {c for c in main if not any(n in plan.taken for n in neighbours(c))}
        x0, y0, x1, y1 = bbox(main) if main else (0, 0, 0, 0)
        front_band = {c for c in shop_floor if (c[1] - y0 if front == "N" else y1 - c[1] if front == "S" else
                                                c[0] - x0 if front == "W" else x1 - c[0]) < 10}
        if not sections:
            rack_rows(plan, dice, shop_floor - front_band, free, reserved, door_near, 1.0, kind="shop", tag="shop")
    elif style == "military":
        rack_rows(plan, dice, main, free, reserved, door_near, fill, kind="military", tag="mil")
    elif style in ("sparse", "vacant", "units"):
        sparse(plan, dice, main, free, reserved, door_near, 0.5 if style == "sparse" else 0.3)
    elif style == "church":
        pews(plan, dice, main, free, reserved, front)
    for i in extra:
        name, sqs, _w = plan.rooms[i]
        if name in ("generalstorestorage", "departmentstorage", "clothingstorage", "producestorage"):
            rack_rows(plan, dice, sqs, free, reserved, door_near, spec["fill"], tag=f"x{i}")
    if dock:
        for c in sorted(dock):
            x, y = c
            # staging lanes: loaded pallets two by two, a lane between, as on a vanilla dock
            if (x % 4 in (1, 2) and y % 3 == 1 and dice.roll("dock", (x // 4, y)) < 0.55
                    and clear_ok(plan, c, free, reserved) and not door_near(x, y, 2)):
                plan.put(c, BOX if dice.roll("dockb", c) < 0.25 else PALLET)
    for i in depts:
        fit_department(plan, dice, i, free, reserved, door_near, spec.get("rack_fill", fill))
    for i, (name, sqs, walled) in enumerate(plan.rooms):
        if walled and name != "hall" and i not in depts:
            furnish_room(plan, name, sqs, dice, free, i)
    if spec.get("lamps"):
        # a dug floor has no windows: a hung lamp every `lamps` squares over the open floor
        g = spec["lamps"]
        for c in sorted(open_floor):
            if c[0] % g == g // 2 and c[1] % g == g // 2 and clear_ok(plan, c, free, reserved):
                plan.put(c, LAMP)
    # open floor, the dock and the arms as rooms
    open_floor -= set(plan.room_of)
    for name, sqs in split_bays(open_floor, spec["hall"], spec.get("bay", 80 if style in ("aisles", "machines") else 40)):
        plan.add_room(name, sqs, False)
    if dock:
        plan.add_room(spec["dock"], dock, False)
    rest = plan.F - set(plan.room_of)
    for comp in components(rest):
        if not core(comp, 4) and max(bbox(comp)[2] - bbox(comp)[0], bbox(comp)[3] - bbox(comp)[1]) >= 9:
            plan.add_room("hall", comp, False)       # a narrow wing of the footprint: a passage
            continue
        touch = collections.Counter(plan.room_of[n] for c in comp for n in neighbours(c) if n in plan.room_of
                                    and not plan.rooms[plan.room_of[n]][2])
        if touch:
            j = touch.most_common(1)[0][0]
            for c in comp:
                plan.rooms[j][1].add(c)
                plan.room_of[c] = j
        else:
            plan.add_room(spec["hall"], comp, False)
    # a square or two of open floor walled in among rooms (rubble, a column of rock, a
    # stair post in a dug level) joins the room round it, never a room of its own
    for i, (name, sqs, walled) in enumerate(plan.rooms):
        if walled or not sqs:
            continue
        bx0, by0, bx1, by1 = bbox(sqs)
        strip = name != "hall" and min(bx1 - bx0, by1 - by0) < 3 and max(bx1 - bx0, by1 - by0) >= 8
        if len(sqs) >= 6 and not strip:
            continue
        # an aisle left between two store departments joins one of them (open to open)
        touch = collections.Counter(plan.room_of[n] for c in sqs for n in neighbours(c)
                                    if n in plan.room_of and plan.room_of[n] != i and plan.rooms[plan.room_of[n]][1]
                                    and (len(sqs) < 6 or not plan.rooms[plan.room_of[n]][2]))
        if not touch:
            continue
        j = touch.most_common(1)[0][0]
        for c in sqs:
            plan.rooms[j][1].add(c)
            plan.room_of[c] = j
        plan.rooms[i][1] = set()
    entries = {c for s in SIDES for c, _a in doors_out[s]} | (reserved & plan.F)
    connect(plan, entries, reserved)
    return plan


def connect(plan: Plan, entries: set, reserved: set):
    """Every room reachable: a room no walk reaches gets a door to a neighbour that is reached."""
    for _round in range(len(plan.rooms) + 1):
        doorset = {frozenset(d) for d in plan.doors}
        reach = set()
        todo = [plan.room_of[c] for c in entries if c in plan.room_of]
        if not todo:
            todo = [max(range(len(plan.rooms)), key=lambda i: (not plan.rooms[i][2], len(plan.rooms[i][1])))]
        links = collections.defaultdict(set)
        for c, i in plan.room_of.items():
            for n in ((c[0] + 1, c[1]), (c[0], c[1] + 1)):
                j = plan.room_of.get(n)
                if j is None or j == i:
                    continue
                if (not plan.rooms[i][2] and not plan.rooms[j][2]) or frozenset((c, n)) in doorset:
                    links[i].add(j)
                    links[j].add(i)
        while todo:
            i = todo.pop()
            if i in reach:
                continue
            reach.add(i)
            todo += list(links[i] - reach)
        lost = [i for i in range(len(plan.rooms)) if i not in reach and plan.rooms[i][1]]
        if not lost:
            return
        fixed = False
        for i in sorted(lost, key=lambda i: -len(plan.rooms[i][1])):
            if door_between(plan, i, lambda r: r in reach, reserved) or \
                    door_between(plan, i, lambda r: r in reach, set()):
                fixed = True
                break
        if not fixed:
            return


def blocks_of(body: set, least=120) -> list:
    """The body as rectangles, biggest first (greedy): each wing of an L or a T, the main
    block apart from an annex. Scraps under `least` squares are left out."""
    left = set(body)
    out = []
    while left:
        best = None
        rows = collections.defaultdict(set)
        for x, y in left:
            rows[y].add(x)
        ys = sorted(rows)
        allx = sorted({x for x, _y in left})
        xmin, xmax = allx[0], allx[-1]
        height = [0] * (xmax - xmin + 2)
        for y in range(ys[0], ys[-1] + 1):
            xs = rows.get(y, set())
            for i in range(xmax - xmin + 1):
                height[i] = height[i] + 1 if (xmin + i) in xs else 0
            stack = []                       # largest rectangle in a histogram
            for i in range(xmax - xmin + 2):
                h = height[i] if i <= xmax - xmin else 0
                start = i
                while stack and stack[-1][1] >= h:
                    j, hj = stack.pop()
                    area = hj * (i - j)
                    if hj and (best is None or area > best[0]):
                        best = (area, xmin + j, y - hj + 1, xmin + i - 1, y)
                    start = j
                stack.append((start, h))
        if best is None or best[0] < least:
            break
        _a, bx0, by0, bx1, by1 = best
        out.append((bx0, by0, bx1, by1))
        left -= {(x, y) for x in range(bx0, bx1 + 1) for y in range(by0, by1 + 1)}
    return out


def office_floor(plan, dice, body, usable, box, reserved, free, door_near, seq=None, front=None, entrance=None):
    """Rooms either side of corridors: in each block of the building (its main block, each
    wing) corridors run along the long side with a room depth either side, a cross
    corridor through the stairs or the main entrance, a lobby inside the main entrance."""
    room_d = dice.between(6, 8, "od")
    corridors = set()
    lobby = set()
    st = [c for c in reserved if c in body]
    # the lobby: inside the front door, 6 - 8 deep and 8 - 10 wide, open to the corridors
    if front is not None and entrance is not None:
        bx0, by0, bx1, by1 = box
        lw, ld = dice.between(8, 10, "lw"), dice.between(6, 8, "ld")
        for d in range(ld):
            for k in range(-(lw // 2), lw - lw // 2):
                if front == "N":
                    c = (entrance + k, by0 + d)
                elif front == "S":
                    c = (entrance + k, by1 - d)
                elif front == "W":
                    c = (bx0 + d, entrance + k)
                else:
                    c = (bx1 - d, entrance + k)
                if c in body:
                    lobby.add(c)
    for bx0, by0, bx1, by1 in blocks_of(body):
        horizontal = (bx1 - bx0) >= (by1 - by0)
        short = (by1 - by0 + 1) if horizontal else (bx1 - bx0 + 1)
        long_lo, long_hi = (bx0, bx1) if horizontal else (by0, by1)
        lo = by0 if horizontal else bx0
        if short < 2 * 4 + 2:
            continue                                 # too narrow for a corridor: rooms end to end
        width = 3 if short >= 3 * room_d + 6 else 2
        band = 2 * room_d + width
        k = max(1, -(-(short - 2) // band))           # rooms no deeper than vanilla's (6 - 8)
        for i in range(k):
            centre = lo + int((i + 0.5) * short / k)
            for d in range(-(width // 2), width - width // 2):
                line = centre + d
                for a in range(long_lo, long_hi + 1):
                    c = (a, line) if horizontal else (line, a)
                    if c in body:
                        corridors.add(c)
        # cross corridors: through the stairs, else the entrance, else the middle; one
        # more every 40 squares along a long block
        length = long_hi - long_lo + 1
        here = [(c[0] if horizontal else c[1]) for c in st
                if bx0 <= c[0] <= bx1 and by0 <= c[1] <= by1]
        if here:
            at = sum(here) // len(here)
        elif entrance is not None and front is not None and ((front in "NS") == horizontal) \
                and long_lo <= entrance <= long_hi:
            at = entrance
        else:
            at = (long_lo + long_hi) // 2
        cross = [at]
        n_extra = length // 40
        for j in range(1, n_extra + 1):
            cross.append(long_lo + j * length // (n_extra + 1))
        if length < 24:
            cross = cross[:1] if k > 1 or here else []
        for at in cross:
            for d in (0, 1):
                for b2 in (range(by0, by1 + 1) if horizontal else range(bx0, bx1 + 1)):
                    c = (at + d, b2) if horizontal else (b2, at + d)
                    if c in body:
                        corridors.add(c)
    corridors |= {c for c in reserved if c in plan.F}       # the stair landings are corridor
    if not corridors:
        # a narrow building: one corridor down the middle of its long side
        x0, y0, x1, y1 = box
        horizontal = (x1 - x0) >= (y1 - y0)
        mid = (y0 + y1) // 2 if horizontal else (x0 + x1) // 2
        for c in body:
            if (c[1] if horizontal else c[0]) in (mid, mid + 1):
                corridors.add(c)
    corridors -= lobby
    if lobby:
        # the lobby opens onto the corridors: a corridor straight in from it if none touches
        if not any(n in corridors for c in lobby for n in neighbours(c)):
            step = {"N": (0, 1), "S": (0, -1), "W": (1, 0), "E": (-1, 0)}[front]
            mid = sorted(lobby)[len(lobby) // 2]
            for _ in range(80):
                mid = (mid[0] + step[0], mid[1] + step[1])
                if mid not in body or mid in corridors:
                    break
                corridors |= {mid, (mid[0] + step[1], mid[1] + step[0])} & body
        corridors |= lobby
    join_corridors(corridors, body)
    corridors -= lobby
    if lobby:
        plan.add_room("lobby", lobby, False)
    hall = plan.add_room("hall", corridors, False)
    # cut what is left into rooms along each corridor; strips under 4 deep are corridor too
    left = {c for c in body if c not in plan.room_of}
    for comp in components(left):
        cx0, cy0, cx1, cy1 = bbox(comp)
        if min(cx1 - cx0, cy1 - cy0) < 3:
            for c in comp:
                plan.rooms[hall][1].add(c)
                plan.room_of[c] = hall
    left = {c for c in body if c not in plan.room_of}
    seq = seq or ("office", "office", "office", "meeting", "office", "bathroom", "bathroom", "office",
                  "breakroom", "office", "storage", "office", "office", "janitor")
    j = dice.between(0, len(seq) - 1, "oseq")
    strips = []
    for comp in components(left):
        # a block deeper than a vanilla room (8) is rows of rooms back to back: the rows by
        # the corridors open onto them, the rooms behind open into the room in front
        cx0, cy0, cx1, cy1 = bbox(comp)
        along_h = (cx1 - cx0) >= (cy1 - cy0)
        d_lo, d_hi = (cy0, cy1) if along_h else (cx0, cx1)
        depth = d_hi - d_lo + 1
        n = max(1, -(-depth // 8))
        for k in range(n):
            lo_k, hi_k = d_lo + k * depth // n, d_lo + (k + 1) * depth // n
            part = {c for c in comp if lo_k <= (c[1] if along_h else c[0]) < hi_k}
            strips += components(part) if part else []
    for comp in strips:
        cx0, cy0, cx1, cy1 = bbox(comp)
        along_h = (cx1 - cx0) >= (cy1 - cy0)
        a_lo, a_hi = (cx0, cx1) if along_h else (cy0, cy1)
        a = a_lo
        while a <= a_hi:
            name = seq[j % len(seq)]
            j += 1
            w = dice.between(*ROOM_POOL.get(name, (5, 7)), "ow", a, cx0, cy0)
            depth = (cy1 - cy0 + 1) if along_h else (cx1 - cx0 + 1)
            w = max(w, -(-depth // 4))          # never more than four times as deep as wide
            if a_hi - (a + w) + 1 < 4:
                w = a_hi - a + 1
            sqs = {c for c in comp if a <= (c[0] if along_h else c[1]) < a + w}
            depth = (cy1 - cy0 + 1) if along_h else (cx1 - cx0 + 1)
            if depth > 12 and name == "office":
                name = "officestorage"         # a deep open-plan room: files and supplies
            plan.add_room(name, sqs, True)
            a += w
    for i, (name, sqs, walled) in enumerate(plan.rooms):
        if i == hall or not walled:
            continue
        if not door_between(plan, i, lambda r: r == hall, reserved):
            door_between(plan, i, lambda r: r is not None and r != i, reserved)


def end_rooms(plan, dice, usable, box, names, entrance, front):
    """A narrow building: its rooms across the full width at one end (the end away from
    the front door), not a wing that would leave a sliver of floor."""
    x0, y0, x1, y1 = box
    along_x = (x1 - x0) >= (y1 - y0)
    lo, hi = (x0, x1) if along_x else (y0, y1)
    at_hi = dice.roll("endside") < 0.5
    if entrance is not None and ((front in "NS") == along_x):
        at_hi = entrance < (lo + hi) / 2           # the end away from the door
    ids = []
    a = hi if at_hi else lo
    for k, name in enumerate(names):
        w = dice.between(*ROOM_POOL.get(name, (4, 6)), "endw", k)
        span = range(a - w + 1, a + 1) if at_hi else range(a, a + w)
        sqs = {c for c in usable if (c[0] if along_x else c[1]) in span and c not in plan.room_of}
        if len(sqs) < 12:
            break
        ids.append((name, plan.add_room(name, sqs, True)))
        a = a - w if at_hi else a + w
    return dict(used=set(), ids=ids, corridor=-1)


def pews(plan, dice, area, free, reserved, front):
    """Rows of pews facing the altar end (away from the front door), an aisle down the middle."""
    if len(area) < 60:
        return
    x0, y0, x1, y1 = bbox(area)
    mid = (x0 + x1) // 2
    for y in range(y0 + 4, y1 - 2, 2):
        for x in list(range(x0 + 1, mid - 2, 4)) + list(range(mid + 2, x1 - 3, 4)):
            row = [(x + i, y) for i in range(3)]
            if all(clear_ok(plan, c, free, reserved) for c in row):
                for c, sp in zip(row, PEW_X):
                    plan.put(c, sp)


def join_corridors(corridors: set, body: set):
    """Corridor pieces cut off from the main one (the legs of an L, say) get a 3-wide link:
    the shortest walk through the body, widened."""
    for _ in range(20):
        parts = sorted(components(corridors), key=len, reverse=True)
        if len(parts) < 2:
            return
        main, part = parts[0], parts[1]
        prev = {c: None for c in part}
        todo = collections.deque(sorted(part))
        hit = None
        while todo and hit is None:
            c = todo.popleft()
            for n in neighbours(c):
                if n in body and n not in prev:
                    prev[n] = c
                    if n in main:
                        hit = n
                        break
                    todo.append(n)
        if hit is None:
            return
        c = hit
        while c is not None:
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    if (c[0] + i, c[1] + j) in body:
                        corridors.add((c[0] + i, c[1] + j))
            c = prev[c]


def storage_units(plan, dice, body, usable, box, front, reserved):
    """Rows of storage units back to back off 3-square corridors."""
    x0, y0, x1, y1 = box
    horizontal = front in "NS"
    unit_w = dice.between(4, 5, "uw")
    unit_d = dice.between(5, 6, "ud")
    band = 2 * unit_d + 3
    free_sqs = {c for c in usable if c not in plan.room_of}
    corridors = set()
    lo, hi = (y0, y1) if horizontal else (x0, x1)
    pos = lo + 2
    lines = []
    while pos + band <= hi - 1:
        lines.append(pos)
        pos += band
    # corridors: between the two rows of each band, plus one along the front and one along the back
    for p0 in lines:
        mid = p0 + unit_d
        for d in range(3):
            for a in (range(x0, x1 + 1) if horizontal else range(y0, y1 + 1)):
                c = (a, mid + d) if horizontal else (mid + d, a)
                if c in free_sqs:
                    corridors.add(c)
    for c in free_sqs:
        v = c[1] if horizontal else c[0]
        if v < lo + 2 or (lines and v >= lines[-1] + band) or not lines:
            corridors.add(c)
        a = c[0] if horizontal else c[1]
        a_lo, a_hi = (x0, x1) if horizontal else (y0, y1)
        if a < a_lo + 3 or a > a_hi - 3:
            corridors.add(c)                           # side corridors join the rows
    hall = plan.add_room("hall", corridors, False)
    for p0 in lines:
        for row, (r0, r1) in enumerate(((p0, p0 + unit_d), (p0 + unit_d + 3, p0 + band))):
            a_lo, a_hi = (x0 + 3, x1 - 3) if horizontal else (y0 + 3, y1 - 3)
            a = a_lo
            while a + unit_w <= a_hi + 1:
                sqs = {((aa, v) if horizontal else (v, aa)) for aa in range(a, a + unit_w) for v in range(r0, r1)}
                if all(c in free_sqs and c not in plan.room_of for c in sqs):
                    i = plan.add_room("storageunit", sqs, True)
                    door_between(plan, i, lambda r: r == hall, reserved)
                a += unit_w


def edge_between(a, b):
    """(square, 'W'|'N') of the edge between two neighbouring squares."""
    (ax, ay), (bx, by) = a, b
    if ax == bx:
        return ((ax, max(ay, by)), "N")
    return ((max(ax, bx), ay), "W")


def plan_edges(plan: Plan) -> dict:
    """{(square, 'W'|'N'): 'wall'|'door'} for the plan's inside edges: a wall wherever a
    walled room meets another room, a door where the plan put one."""
    doorset = {frozenset(d) for d in plan.doors}
    out = {}
    for c, i in plan.room_of.items():
        for n in ((c[0] + 1, c[1]), (c[0], c[1] + 1)):
            j = plan.room_of.get(n)
            if j is None or j == i:
                continue
            if not (plan.rooms[i][2] or plan.rooms[j][2]) and frozenset((c, n)) not in doorset:
                continue
            out[edge_between(c, n)] = "door" if frozenset((c, n)) in doorset else "wall"
    return out


def ascii_plan(plan: Plan) -> str:
    """A text picture: letters per room, # walls between, + doors, * furniture."""
    edges = plan_edges(plan)
    xs = [x for x, _ in plan.F]
    ys = [y for _, y in plan.F]
    furn = {c for c, _s in plan.furniture}
    rows = []
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for y in range(min(ys), max(ys) + 1):
        top, mid = [], []
        for x in range(min(xs), max(xs) + 1):
            n = edges.get(((x, y), "N"))
            w = edges.get(((x, y), "W"))
            top.append("+" if n is None and w is None else "#")
            top.append({"wall": "#", "door": "+"}.get(n, " "))
            mid.append({"wall": "#", "door": "+"}.get(w, " "))
            c = (x, y)
            if c not in plan.F:
                mid.append(" ")
            elif c in furn:
                mid.append("*")
            else:
                i = plan.room_of.get(c)
                mid.append("?" if i is None else letters[i % len(letters)])
        rows.append("".join(top))
        rows.append("".join(mid))
    return "\n".join(rows)
