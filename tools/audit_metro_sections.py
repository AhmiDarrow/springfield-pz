"""Audit the metro map one section (a box of lot cells) at a time, for section reviewers.

    py -3 -I tools/audit_metro_sections.py --grid 8                       print the 8x8 split of the region
    py -3 -I tools/audit_metro_sections.py --grid 8 --audit --json out.json   audit every section
    py -3 -I tools/audit_metro_sections.py --section 160,239,165,245 --lots DIR --json out.json
    py -3 -I tools/audit_metro_sections.py --vanilla 400                  calibration: the same stats on vanilla KY

Cell boxes are X0,Y0,X1,Y1 in lot cells with X1, Y1 exclusive, like region_cells in
tools/metro_region.json. Only cells whose files exist are read, so a half-built
map audits fine. --lots defaults to SPRINGFIELD_LOTS (tools/lots_target.py); the
tool only reads, so an explicit --lots may point anywhere (the old map in the
main checkout, the vanilla map). It never writes into a lots folder.

Hard defects, per section (each has bitten this map):
  verify       restamp_lots.verify_cell problems (rooms past the table, a room in
               two buildings, roomless buildings, tile index past the name table ...)
  overlap      a square (x, y, z) claimed by two rooms (any cells' headers)
  shell        a building level, walled on SHELL_MIN_LEVEL_COVER of its outline, with a
               straight side >= SHELL_MIN_RUN squares long that has walls/windows/doors
               on under SHELL_MAX_COVER of it. The outline is the union of the
               building's room rects on that level; edges facing another room are
               skipped (shared walls, joined houses), and so are sides of open-fronted
               rooms (OPEN_ROOMS: barns, carports, shelters; vanilla builds them open).
  roomless     a structure (walls, interior floors, roofs; at least ROOMLESS_MIN_SHELL
               wall or roof squares) over ROOMLESS_MIN squares with no room within
               ROOM_REACH of it, merged across cells
  no_floor     a ground or basement room whose squares carry no floor tile at all
               (upper rooms over an atrium are normal in vanilla; counted in stats)
  dup_start    two rooms starting on one square (min x, min y, z), or several
               rect-less rooms in one header: the game logs duplicate RoomDef.metaID
  unknown      tile names in the pack that neither vanilla nor our tilesheets define
               (a zero-padded name such as industry_01_000, which the underground tools
               write, counts as its unpadded sprite; tallied in stats padded_name_squares)
  road_break   road squares on the section's edge with no road across it in the
               neighbouring cell (a seam). An absent neighbour cell is listed, not a defect.
               Road across within ROAD_SLIDE squares along the edge continues it (a path
               crossing at a slant, a kerb's flare); a gap with road across on both sides
               within ROAD_FLANK is a hole in paving (a sand pit in a car park). With
               --bitmap, a break whose landscape bitmap also has no road across is the map's
               own shape (a driveway ending at the line) and is listed under road_end_in_map.
  building_on_road  a ground-floor building standing on a street. In the lots: room squares
               whose ground is a road tile (the road-seam check's set) with the building's
               floor laid over it (later in the square's tile list; vanilla draws road blends
               and grime over its own floors), and walls on such squares: more than
               BUILDING_ROAD_MAX of them. A road tile that is the square's only floor is the
               room's concrete floor (vanilla's workshops, halls, barns) and does not count. Rooms that
               road_ok_room names (forecourts, car parks, garages) are left out. Each case is
               {building, cell, squares_on_road, room_squares_on_road, wall_squares_on_road,
               town, rooms, ...}; town is the metro_warp town key, "springfield" for the city.
               KnoxMap lays a building's floor in place of the ground, so its lots keep no
               road under a building: with --bitmap, footprint squares that are carriageway in
               the landscape bitmap are counted too (bitmap_road_squares) and over
               BITMAP_ROAD_MAX of them is a case as well. found_by says which test fired.

Thresholds come from --vanilla runs (see CALIBRATION below), not guesses.
Readers are reused: polish_house_lots (read_header/read_pack), restamp_lots.verify_cell,
audit_map (load, known_sprites, is_floor, kind_of, tile_props), map_sense.is_road_tile.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_map as am  # noqa: E402
import lots_target  # noqa: E402
import map_sense as ms  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

CELL = 256
NONE = 0xFFFFFFFF
REGION_JSON = Path(__file__).resolve().parent / "metro_region.json"

# ------------------------------------------------------------------ CALIBRATION
# Measured with --vanilla 0 on the 765 vanilla KY cells (B42) that hold rooms:
# 90,867 rooms, 9,545 buildings, 14,355 building levels. Vanilla figures:
#   walls per outline edge (walled share of a building level's outline that faces
#   no other room): z0 0.977, upper floors 0.752, basements 0.996
#   sides >= 6 long, < 25 % walled, on a level >= 50 % walled: 82 at z0, 17 upstairs;
#     nearly all open-fronted by design (barn 28, stable 11, garages, mechanic bays,
#     picnic shelters, beer garden, stage, wood shed) -> OPEN_ROOMS.
#   rooms with no floor at all: 348, 330 of them upstairs (atriums, church naves, lift
#     shafts over a lower floor) -> only ground/basement rooms are judged; elevator and
#     derelict exempt.
#   roomless structures over 400 squares: 3; two are interior floor laid outdoors
#     with no wall or roof (not a building) -> a structure needs ROOMLESS_MIN_SHELL
#     wall or roof squares.
#   room overlaps 0, duplicate room starts 0, unknown tiles 0, verify problems 0
SHELL_MIN_RUN = 6         # shorter open stretches are porches, bays and door nooks in vanilla
SHELL_MAX_COVER = 0.25    # "no wall along most of its length": under a quarter walled
SHELL_MIN_LEVEL_COVER = 0.5   # the level must be walled this much overall: "a building with walls"
ROOMLESS_MIN = 400        # footprint squares (the brief's figure)
HEADER_REACH = 3          # cells round a cell whose headers may hold rooms over it
ROOMLESS_MIN_SHELL = 20   # wall or roof squares that make it a building rather than paving
ROOM_REACH = 3            # a wall/roof this close to a room belongs to that room's building
ROAD_MIN_RUN = 2          # a lone road square at an edge is a road's rounded corner
ROAD_SLIDE = 3            # a footpath at a slant moves 2 squares along the edge as it crosses
ROAD_FLANK = 16           # road across on both sides this close: a hole in paving, not a cut road
# building_on_road. --vanilla 0, 9,102 ground-floor buildings: road under a laid floor on
# 5 (gasstore 9, garagestorage 10, derelict steel factory 6, furniturestorage 11, a
# restaurant's bathroom 4). With ROAD_OK_ROOMS, 7,304 judged and 2 left: 4 squares and 11
# -> over 4 is a case (vanilla: 1, a furniture store's stockroom). Room types in
# ROAD_OK_ROOMS beyond those three are the same kind (forecourts, car parks, bays).
# The old KnoxMap map lays building floors in place of the ground, so its lots show 0;
# its bitmap has carriageway under 4 of the Square section's 17,130 buildings (1..4
# squares on 2, 11..30 on 2) -> over 4 carriageway squares is a case.
BUILDING_ROAD_MAX = 4     # road squares under a building's floor it may have
# open roof (--vanilla 0, 2026-11-22): 458 of 90,867 vanilla rooms (0.50%) have squares with
# nothing on any level above (11,563 squares): a pitched roof's tall pieces cover squares they
# do not stand on, and the game counts a room's squares as indoors whatever is above them.
# So it is a statistic (rooms_open_sky against vanilla's 0.50%), listed, never a gate.
OPEN_ROOF_MAX = 0         # a room with more squares open to the sky is listed (open_roof_rooms)
SKY_LEVELS = 16           # levels above a room searched for its ceiling or roof
BITMAP_ROAD_MAX = 4       # carriageway bitmap squares under a footprint it may have
# Room types vanilla builds on paving: gas station forecourts, parking garages and the like.
ROAD_OK_ROOMS = {"gasstation", "gasstore", "gasstationstorage", "fossoil", "parkinggarage", "parkinglot",
                 "carpark", "garage", "garagestorage", "loadingdock", "mechanic", "emptyoutside", "outside",
                 "empty", "carwash", "busstation", "trainstation", "tollbooth", "drivethru"}
ROAD_OK_PREFIXES = ("derelict", "garage", "railroad", "warehouse", "factory")


def road_ok_room(name: str) -> bool:
    n = name.lower()
    return n in ROAD_OK_ROOMS or n.startswith(ROAD_OK_PREFIXES)


# Landscape bitmap colours of carriageway (KnoxMap generator/pz_colors.py: the asphalts and
# potholes). Pale concrete (120, 120, 120), the pavement colour, is left out: KnoxMap paints
# it under plazas and town-centre lots, and 1,632 of the old map's 17,130 buildings on the
# Square's section stand on it.
ROAD_RGB = {(100, 100, 100), (150, 150, 150), (80, 80, 80), (110, 100, 100), (130, 120, 120)}
# Room names vanilla leaves open on a side (from the calibration above). A side is not
# judged when most of the squares just inside it belong to one of these.
OPEN_ROOMS = {"emptyoutside", "empty", "outside", "porch", "carport", "parkinglot", "deck",
              "patio", "balcony", "garden", "yard", "picnic", "barn", "stable", "garage",
              "garagestorage", "mechanic", "farmstorage", "beergarden", "stage", "musicstage",
              "woodshed", "shed", "derelict", "icecreamstand", "bandmerch", "loadingdock"}
NO_FLOOR_OK = {"elevator", "derelict"} | OPEN_ROOMS

SIDES = (("N", 0, -1), ("S", 0, 1), ("W", -1, 0), ("E", 1, 0))
EDGE_N = {"WallN", "WallNW", "WallNTrans", "WallNWTrans", "windowN", "WindowN", "doorN", "DoorWallN",
          "doorFrN", "CornerNorthWall"}
EDGE_W = {"WallW", "WallNW", "WallWTrans", "WallNWTrans", "windowW", "WindowW", "doorW", "DoorWallW",
          "doorFrW", "CornerWestWall"}
# Low fences and railings. TallHoppable is NOT excluded: log-cabin walls (walls_logs_*)
# carry TallHoppableW with WallW; tall fences are excluded by their fencing_ name.
HOP = {"HoppableN", "HoppableW"}


# ------------------------------------------------------------------ tile classes

_PROPS: dict | None = None
_CLASS: dict[str, tuple[int, bool, bool, bool, bool]] = {}


def classify(name: str) -> tuple[int, bool, bool, bool, bool]:
    """name -> (edge bits 1=N 2=W, floor, road, structure (wall/interior floor), roof)."""
    got = _CLASS.get(name)
    if got is not None:
        return got
    global _PROPS
    if _PROPS is None:
        am.kind_of("walls_exterior_house_01_0")      # loads audit_map's tile props
        _PROPS = am._PROPS
    keys = _PROPS.get(name, set())
    bits = 0
    if not (keys & HOP) and not name.startswith(("fencing_", "fixtures_windows_curtains")):
        if keys & EDGE_N:
            bits |= 1
        if keys & EDGE_W:
            bits |= 2
    kind = am.kind_of(name)
    if kind is None and bits and name.startswith("walls_"):
        kind = "wall"           # walls_logs_* (audit_map.kind_of drops TallHoppable walls)
    floor = am.is_floor(name)
    if name.startswith("cave_sgf_01_"):
        # These custom sheets are outside the vanilla property database.
        slot = name.rsplit("_", 1)[1]
        floor |= slot in {"0", "1", "2", "20", "21"}
        bits |= {"3": 2, "4": 1, "5": 3, "16": 2, "17": 1, "18": 3}.get(slot, 0)
        if bits:
            kind = "wall"
    road = ms.is_road_tile([name])
    struct_ = kind == "wall" or name.startswith("floors_interior")
    roof = kind == "roof"
    got = (bits, floor, road, struct_, roof, kind == "wall")
    _CLASS[name] = got
    return got


def rect_squares(rects):
    """Squares of a room's rectangles (cell frame). No size cap, unlike p.cells_of:
    a warehouse's 100-square rect is still a room."""
    out = set()
    for x, y, w, h in rects:
        if w <= 0 or h <= 0 or w > 1024 or h > 1024:
            continue
        for dx in range(w):
            for dy in range(h):
                out.add((x + dx, y + dy))
    return out


# ------------------------------------------------------------------ one cell's view of the world

class World:
    """Lot cells around a home cell, read on demand, in world squares."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.heads: dict = {}
        self.packs: dict = {}

    def header(self, cx, cy):
        if (cx, cy) not in self.heads:
            hp = self.folder / f"{cx}_{cy}.lotheader"
            self.heads[(cx, cy)] = p.read_header(hp) if hp.exists() else None
        return self.heads[(cx, cy)]

    def pack(self, cx, cy):
        if (cx, cy) in self.packs:
            return self.packs[(cx, cy)]
        h = self.header(cx, cy)
        out = None
        pp = self.folder / f"world_{cx}_{cy}.lotpack"
        if h is not None and pp.exists():
            sq = p.read_pack(pp, h["lo"], h["hi"])
            sq.pop("__version__", None)
            cls = [classify(n) for n in h["names"]]
            nn = len(cls)
            ox, oy = cx * CELL, cy * CELL
            edges, floor, road, struct_, roof, wall, used = {}, set(), set(), set(), set(), set(), Counter()
            on_road = set()       # z0 squares with a road tile under another floor tile
            # A floor a building lays: not a road, not grass or hay. Vanilla draws road blends
            # and grime over its own floors (a concrete patch in a laundry), so the road has
            # to lie under the floor, not on it.
            laid = [f and not r and not n.startswith(("blends_natural", "vegetation_"))
                    for n, (_, f, r, _, _, _) in zip(h["names"], cls)]
            roadt = [c[2] for c in cls]
            for (x, y, z), v in sq.items():
                if not v or len(v) < 2:
                    continue
                used.update(v[1:])
                bits = 0
                fl = rd = st = rf = wl = False
                for i in v[1:]:
                    if i >= nn:
                        continue
                    b, f, r, s, o, w = cls[i]
                    wl |= w
                    bits |= b
                    fl |= f
                    rd |= r
                    st |= s
                    rf |= o
                X, Y = ox + x, oy + y
                if bits:
                    edges[(X, Y, z)] = bits
                if fl:
                    floor.add((X, Y, z))
                if z == 0 and rd and not st:
                    road.add((X, Y))
                if z == 0 and rd and under_floor(v[1:], roadt, laid, nn):
                    on_road.add((X, Y))
                if z == 0 and st:
                    struct_.add((X, Y))
                if z == 0 and wl:
                    wall.add((X, Y))
                if z >= 1 and (rf or st):
                    roof.add((X, Y))
            cover = {(ox + x, oy + y, z) for (x, y, z), v in sq.items() if z >= 1 and v and len(v) > 1}
            flags = door_flags()
            doors, water = [], set()
            for (x, y, z), v in sq.items():
                for i in v[1:]:
                    n = h["names"][i] if i < nn else ""
                    if z == 0 and n.startswith("blends_natural_02"):
                        water.add((ox + x, oy + y))
                    if (n.startswith("fixtures_doors_") and "frame" not in n and "fences" not in n
                            and flags.get(n) in ("N", "W")):
                        doors.append((ox + x, oy + y, z, flags[n], n))
            out = {"edges": edges, "floor": floor, "road": road, "struct": struct_, "roof": roof, "wall": wall,
                   "on_road": on_road, "used": used, "names": h["names"], "cover": cover,
                   "doors": doors, "water": water}
        self.packs[(cx, cy)] = out
        return out

    def edge(self, X, Y, z, bit) -> bool:
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and pk["edges"].get((X, Y, z), 0) & bit)

    def road_at(self, X, Y) -> bool:
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and (X, Y) in pk["on_road"])

    def wall_at(self, X, Y) -> bool:
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and (X, Y) in pk["wall"])

    def covered(self, X, Y, z) -> bool:
        """Anything at all on the square (z >= 1): a ceiling, roof, floor or wall."""
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and (X, Y, z) in pk["cover"])

    def water(self, X, Y) -> bool:
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and (X, Y) in pk["water"])

    def floored(self, X, Y, z) -> bool:
        pk = self.pack(X >> 8, Y >> 8)
        return bool(pk and (X, Y, z) in pk["floor"])


_FLAGS: dict = {}


def door_flags() -> dict:
    """Sprite -> 'N'/'W': the edge a door stands on (polish_house_lots.load_flags), once per process."""
    if not _FLAGS:
        _FLAGS.update(p.load_flags())
    return _FLAGS


def _building_of(W, cx, cy, claim: set):
    """(cell, building) holding the first room of a square's claims, or None."""
    for a, b, ri in sorted(claim):
        hh = W.header(cx + a, cy + b)
        if hh is None:
            continue
        for bi, ids in enumerate(hh["buildings"]):
            if ri in ids:
                return (cx + a, cy + b, bi)
    return None


def under_floor(tiles, roadt, laid, nn) -> bool:
    """A road tile with a building's floor tile drawn over it (later in the square's list)."""
    seen_road = False
    for i in tiles:
        if i >= nn:
            continue
        if roadt[i]:
            seen_road = True
        elif seen_road and laid[i]:
            return True
    return False


ROAD_DEPTH = 32


def road_border(pk, cx, cy) -> dict:
    """Road squares on each border of a cell: {side: {position along the border: how
    many road squares run straight inward from it, up to ROAD_DEPTH}}. A road crossing
    the border runs deep inward; one running along the border does not."""
    ox, oy = cx * CELL, cy * CELL
    out = {"W": {}, "E": {}, "N": {}, "S": {}, "walls": {"W": [], "E": [], "N": [], "S": []}}
    if pk is None:
        return out
    road = pk["road"]
    # Wall squares on each border: a road across that meets one ends at a building.
    for X, Y in pk["wall"]:
        x, y = X - ox, Y - oy
        for side, hit, v in (("W", x == 0, Y), ("E", x == CELL - 1, Y),
                             ("N", y == 0, X), ("S", y == CELL - 1, X)):
            if hit:
                out["walls"][side].append(v)

    def depth(X, Y, dx, dy):
        n = 0
        while n < ROAD_DEPTH and (X + dx * n, Y + dy * n) in road:
            n += 1
        return n

    for X, Y in road:
        x, y = X - ox, Y - oy
        if x == 0:
            out["W"][Y] = depth(X, Y, 1, 0)
        if x == CELL - 1:
            out["E"][Y] = depth(X, Y, -1, 0)
        if y == 0:
            out["N"][X] = depth(X, Y, 0, 1)
        if y == CELL - 1:
            out["S"][X] = depth(X, Y, 0, -1)
    return out


def enclosed_holes(U: set) -> set:
    """Squares inside a level's room squares U that the outside cannot reach: an
    atrium or light well (a mall's upper hall round an opening, rehearsal
    2026-11-19). Their edges face the building's own inside, not the street."""
    if not U:
        return set()
    xs = [x for x, _ in U]
    ys = [y for _, y in U]
    x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
    outside = set()
    stack = [(x0, y0)]
    outside.add((x0, y0))
    while stack:
        X, Y = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (X + dx, Y + dy)
            if (x0 <= n[0] <= x1 and y0 <= n[1] <= y1 and n not in U and n not in outside):
                outside.add(n)
                stack.append(n)
    return {(X, Y) for X in range(x0, x1 + 1) for Y in range(y0, y1 + 1)
            if (X, Y) not in U and (X, Y) not in outside}


def runs_of(positions, gap=1):
    """Sorted ints -> [(start, end)] of consecutive runs."""
    out = []
    for v in positions:
        if out and v - out[-1][1] <= gap:
            out[-1][1] = v
        else:
            out.append([v, v])
    return [tuple(r) for r in out]


# ------------------------------------------------------------------ the per-cell audit

CTX: dict = {}


def init(folder: str, known, bitmap=None, origin=(0, 0)):
    CTX["folder"] = Path(folder)
    CTX["known"] = known
    CTX["land"] = Landscape(Path(bitmap), tuple(origin)) if bitmap else None


def audit_cell(args):
    cx, cy, mode = args
    t0 = time.time()
    W = World(CTX["folder"])
    if mode == "edges":
        return {"cell": (cx, cy), "mode": "edges", "road_border": road_border(W.pack(cx, cy), cx, cy)}
    h = W.header(cx, cy)
    res = {"cell": (cx, cy), "mode": "full", "defects": defaultdict(list), "stats": Counter()}
    D, S = res["defects"], res["stats"]
    try:
        probs = rl.verify_cell(CTX["folder"], cx, cy)
    except (SystemExit, Exception) as e:  # noqa: BLE001 - a cell that does not read is the defect
        probs = [f"unreadable: {e}"]
    for msg in probs:
        D["verify"].append({"cell": [cx, cy], "problem": msg})
    if probs and any(m.startswith("unreadable") for m in probs):
        res["seconds"] = round(time.time() - t0, 3)
        return res
    pk = W.pack(cx, cy)
    ox, oy = cx * CELL, cy * CELL
    rooms = h["rooms"]
    S["cells"] += 1
    S["rooms"] += len(rooms)
    S["buildings"] += len(h["buildings"])

    # Room claims of the headers round this cell, world squares within reach of it.
    # KnoxMap lists a group of touching buildings' rooms in the header of the
    # group's north-west cell, with rects reaching on into the cells it covers -
    # two or three cells away for a big school or works (rehearsal 2026-11-19:
    # a warehouse's rooms in 36_28 cover squares in 37_30). Headers past the
    # 3x3 count only the rooms whose rects reach this cell's window.
    REACH = 96
    claims: dict = defaultdict(set)
    starts: dict = defaultdict(list)
    near_rooms: set = set()
    wx0, wy0, wx1, wy1 = ox - REACH, oy - REACH, ox + CELL + REACH, oy + CELL + REACH
    for dx in range(-HEADER_REACH, HEADER_REACH + 1):
        for dy in range(-HEADER_REACH, HEADER_REACH + 1):
            hh = W.header(cx + dx, cy + dy)
            if hh is None:
                continue
            nx, ny = (cx + dx) * CELL, (cy + dy) * CELL
            far = max(abs(dx), abs(dy)) > 1
            for ri, r in enumerate(hh["rooms"]):
                if far and not any(nx + q[0] < wx1 and nx + q[0] + q[2] > wx0 and
                                   ny + q[1] < wy1 and ny + q[1] + q[3] > wy0 for q in r["rects"]):
                    continue
                sqs = rect_squares(r["rects"])
                if not sqs:
                    continue
                # The game's RoomDef.metaID comes from where the room starts: its first rect.
                mx, my = r["rects"][0][0] + nx, r["rects"][0][1] + ny
                if ox <= mx < ox + CELL and oy <= my < oy + CELL:
                    starts[(mx, my, r["z"])].append((dx, dy, ri, r["name"]))
                for x, y in sqs:
                    X, Y = nx + x, ny + y
                    if ox - REACH <= X < ox + CELL + REACH and oy - REACH <= Y < oy + CELL + REACH:
                        claims[(X, Y, r["z"])].add((dx, dy, ri))
                        near_rooms.add((X, Y))

    # 2. overlaps (squares inside this cell only, so each is counted once)
    over = [(k, v) for k, v in claims.items() if len(v) > 1 and ox <= k[0] < ox + CELL and oy <= k[1] < oy + CELL]
    if over:
        names_of = lambda v: sorted({(W.header(cx + a, cy + b) or {"rooms": []})["rooms"][ri]["name"] for a, b, ri in v})  # noqa: E731
        by_pair = Counter(tuple(sorted(v)) for _, v in over)
        for pair, n in by_pair.most_common():
            first = next(k for k, v in over if tuple(sorted(v)) == pair)
            D["overlap"].append({"square": list(first), "squares": n, "rooms": names_of(pair),
                                 "room_refs": [[cx + a, cy + b, ri] for a, b, ri in pair]})

    # 6. duplicate starts
    for k, v in starts.items():
        if len(v) > 1:
            D["dup_start"].append({"square": list(k), "rooms": [[cx + a, cy + b, ri, n] for a, b, ri, n in v]})
    empty = [ri for ri, r in enumerate(rooms) if not rect_squares(r["rects"])]
    S["rectless_rooms"] += len(empty)
    if len(empty) > 1:
        D["dup_start"].append({"cell": [cx, cy], "rectless_rooms": len(empty), "first": empty[:10]})

    # 7. unknown tiles
    known = CTX["known"]
    if known is not None:
        unk, padded = Counter(), Counter()
        for i, c in pk["used"].items():
            name = pk["names"][i] if i < len(pk["names"]) else None
            if name is None or name in known:
                continue
            base, _, num = name.rpartition("_")
            if num.isdigit() and f"{base}_{int(num)}" in known:
                padded[name] += c     # add_underground's industry_01_000: the unpadded sprite exists
            else:
                unk[name] += c
        for name, c in unk.most_common():
            D["unknown"].append({"cell": [cx, cy], "tile": name, "squares": c})
        for name, c in padded.items():
            S["padded_name_squares"] += c

    # 5. rooms with no floor, 3. shells
    level_sets: dict = defaultdict(lambda: defaultdict(set))   # building -> z -> squares
    open_sq: set = set()      # (X, Y, z) inside an OPEN_ROOMS room
    room_bld = {}
    for bi, ids in enumerate(h["buildings"]):
        for ri in ids:
            if 0 <= ri < len(rooms):
                room_bld[ri] = bi
    for ri, r in enumerate(rooms):
        sqs = rect_squares(r["rects"])
        if not sqs:
            continue
        world = {(ox + x, oy + y) for x, y in sqs}
        is_open = r["name"].lower() in OPEN_ROOMS
        nfl = sum(1 for X, Y in world if W.floored(X, Y, r["z"]))
        S["room_squares"] += len(world)
        S["room_squares_floored"] += nfl
        if nfl == 0:
            S["no_floor_rooms_" + ("up" if r["z"] > 0 else "ground")] += 1
        if nfl == 0 and r["z"] <= 0 and r["name"].lower() not in NO_FLOOR_OK:
            X, Y = min(world)
            D["no_floor"].append({"room": [cx, cy, ri], "name": r["name"], "z": r["z"], "at": [X, Y],
                                  "squares": len(world)})
        bi = room_bld.get(ri)
        if bi is not None:
            level_sets[bi][r["z"]] |= world
            if is_open:
                open_sq.update((X, Y, r["z"]) for X, Y in world)
    for bi, levels in level_sets.items():
        for z, U in levels.items():
            sides = defaultdict(dict)     # (side, line) -> {pos: walled}
            inner = {}                    # (line, pos) -> the inside square is in an open room
            # An atrium: an opening in an upper floor over the building's own rooms
            # below. A ground courtyard is enclosed too but needs its walls, so only
            # holes above z0 whose squares are mostly room below are skipped.
            holes = set()
            if z > 0:
                below = levels.get(z - 1, set())
                cand = enclosed_holes(U)
                if cand and sum(1 for q in cand if q in below) * 2 >= len(cand):
                    holes = cand
            for X, Y in U:
                for side, dx, dy in SIDES:
                    out = (X + dx, Y + dy)
                    if out in U:
                        continue
                    if out in holes:
                        S["atrium_edges_skipped"] += 1
                        continue
                    if len(claims.get((out[0], out[1], z), ())) > 0:
                        continue      # faces another room: a shared or open inner wall
                    if side == "N":
                        walled, line, pos = W.edge(X, Y, z, 1), ("N", Y), X
                    elif side == "S":
                        walled, line, pos = W.edge(X, Y + 1, z, 1), ("S", Y + 1), X
                    elif side == "W":
                        walled, line, pos = W.edge(X, Y, z, 2), ("W", X), Y
                    else:
                        walled, line, pos = W.edge(X + 1, Y, z, 2), ("E", X + 1), Y
                    sides[line][pos] = walled
                    inner[(line, pos)] = (X, Y, z) in open_sq
            key = "z0" if z == 0 else ("up" if z > 0 else "basement")
            n_out = sum(len(c) for c in sides.values())
            n_wall = sum(sum(c.values()) for c in sides.values())
            S[f"outline_{key}"] += n_out
            S[f"outline_walled_{key}"] += n_wall
            level_cover = n_wall / n_out if n_out else 1.0
            for line, cells in sides.items():
                for a, b in runs_of(sorted(cells)):
                    n = b - a + 1
                    if n < SHELL_MIN_RUN:
                        continue
                    w = sum(cells[v] for v in range(a, b + 1))
                    S[f"sides_{key}"] += 1
                    if w / n < SHELL_MAX_COVER:
                        if sum(inner[(line, v)] for v in range(a, b + 1)) * 2 >= n:
                            S["open_sides_skipped"] += 1    # a barn front, carport, shelter ...
                            continue
                        if level_cover < SHELL_MIN_LEVEL_COVER:
                            S["unwalled_levels_skipped"] += 1   # a shelter, stand or walkway: no walls to miss
                            continue
                        side, coord = line
                        if side in ("N", "S"):
                            frm, to = [a, coord], [b, coord]
                        else:
                            frm, to = [coord, a], [coord, b]
                        names = sorted({rooms[ri]["name"] for ri in h["buildings"][bi]
                                        if 0 <= ri < len(rooms) and rooms[ri]["z"] == z})
                        D["shell"].append({"building": [cx, cy, bi], "z": z, "side": side, "from": frm, "to": to,
                                           "length": n, "walled": w, "level_cover": round(level_cover, 3),
                                           "outline": n_out, "rooms": names[:8]})
            S["building_levels"] += 1

    # 9. open roof (a statistic, see CALIBRATION): a room's squares with nothing on any level above (no ceiling, roof,
    # floor or room up to SKY_LEVELS: an atrium's roof is levels higher): it rains in. Open rooms (porches, carports, yards) are left out.
    room_bld = {ri: bi for bi, ids in enumerate(h["buildings"]) for ri in ids}
    for ri, r in enumerate(rooms):
        if r["z"] < 0 or r["name"].lower() in OPEN_ROOMS:
            continue
        sky = [(ox + x, oy + y) for x, y in rect_squares(r["rects"])
               if not any(W.covered(ox + x, oy + y, zz) or claims.get((ox + x, oy + y, zz))
                          for zz in range(r["z"] + 1, r["z"] + SKY_LEVELS + 1))]
        S["room_squares_open_sky"] += len(sky)
        if sky:
            S["rooms_open_sky"] += 1
        if len(sky) > OPEN_ROOF_MAX:
            D["open_roof_rooms"].append({"room": [cx, cy, ri], "name": r["name"], "z": r["z"], "at": list(min(sky)),
                                   "squares": len(sky), "building": room_bld.get(ri)})

    # 10. blocked doors: a door with a room of this cell on one side and, on the other,
    # another building's room (a door into the house next door) or water.
    for X, Y, z, edge, name in pk["doors"]:
        a, b = ((X, Y), (X - 1, Y)) if edge == "W" else ((X, Y), (X, Y - 1))
        ca, cb = claims.get((a[0], a[1], z), set()), claims.get((b[0], b[1], z), set())
        if not any(d == (0, 0) for d in [(q[0], q[1]) for q in ca | cb]):
            continue
        S["doors"] += 1
        ba, bb = _building_of(W, cx, cy, ca), _building_of(W, cx, cy, cb)
        into_other = ba is not None and bb is not None and ba != bb
        wet = z == 0 and (W.water(*a) or W.water(*b))
        if into_other or wet:
            D["door_blocked"].append({"door": [X, Y, z], "edge": edge, "tile": name,
                                      "why": "water" if wet else "another building's room",
                                      "buildings": [ba, bb]})

    # 8. buildings on road (every building with any square on road; the caller applies
    # BUILDING_ROAD_MAX, so the threshold can move without re-reading the cells)
    res["road_buildings"] = buildings_on_road(W, h, ox, oy, S, CTX.get("land"))

    # 4. roomless structures (this cell's squares; merged across cells by the caller)
    near = set()
    for X, Y in near_rooms:
        for ddx in range(-ROOM_REACH, ROOM_REACH + 1):
            for ddy in range(-ROOM_REACH, ROOM_REACH + 1):
                near.add((X + ddx, Y + ddy))
    mask = (pk["struct"] | pk["roof"]) - near
    comps = []
    seen = set()
    for s0 in mask:
        if s0 in seen:
            continue
        stack, comp = [s0], []
        seen.add(s0)
        while stack:
            X, Y = stack.pop()
            comp.append((X, Y))
            for _, dx, dy in SIDES:
                n = (X + dx, Y + dy)
                if n in mask and n not in seen:
                    seen.add(n)
                    stack.append(n)
        border = [c for c in comp if c[0] in (ox, ox + CELL - 1) or c[1] in (oy, oy + CELL - 1)]
        if len(comp) > ROOMLESS_MIN or border:
            xs = [c[0] for c in comp]
            ys = [c[1] for c in comp]
            shell = sum(1 for c in comp if c in pk["wall"] or c in pk["roof"])
            comps.append({"area": len(comp), "shell": shell, "bbox": [min(xs), min(ys), max(xs), max(ys)],
                          "border": border})
        S["roomless_max_local"] = max(S["roomless_max_local"], len(comp))
    res["roomless"] = comps
    res["road_border"] = road_border(pk, cx, cy)
    res["seconds"] = round(time.time() - t0, 3)
    return res


def buildings_on_road(W: World, h, ox, oy, S: Counter, land=None) -> list:
    """Each z0 building with road under it: {building, cell, squares_on_road,
    room_squares_on_road, wall_squares_on_road, footprint, at, rooms, road_rooms,
    bitmap_road_squares (with a bitmap)}. road_rooms maps a room name to its squares on
    road. Rooms that road_ok_room names are left out. Walls are those on the footprint (its
    north and west walls); a south or east wall stands on the square outside, which vanilla
    puts on the pavement all the time, so those are not judged."""
    rooms = h["rooms"]
    out = []
    for bi, ids in enumerate(h["buildings"]):
        sq, names, skipped, by_room = set(), set(), 0, Counter()
        for ri in ids:
            if not (0 <= ri < len(rooms)) or rooms[ri]["z"] != 0:
                continue
            r = rooms[ri]
            pts = {(ox + x, oy + y) for x, y in rect_squares(r["rects"])}
            if road_ok_room(r["name"]):
                skipped += len(pts)
                continue
            names.add(r["name"])
            by_room[r["name"]] += sum(1 for p_ in pts - sq if W.road_at(*p_))
            sq |= pts
        if not sq:
            continue
        S["road_check_buildings"] += 1
        S["road_check_squares_skipped"] += skipped
        hit = {p_ for p_ in sq if W.road_at(*p_)}
        bmp = sum(1 for p_ in sq if land.rgb(*p_) in ROAD_RGB) if land is not None else 0
        if not hit and not bmp:
            continue
        n = len(hit)
        if n:
            S["road_buildings_" + ("1-2" if n <= 2 else "3-5" if n <= 5 else "6-10" if n <= 10
                                   else "11-20" if n <= 20 else "21+")] += 1
        rec = {"building": [ox >> 8, oy >> 8, bi], "cell": [ox >> 8, oy >> 8], "squares_on_road": n,
               "room_squares_on_road": n, "wall_squares_on_road": sum(1 for p_ in hit if W.wall_at(*p_)),
               "footprint": len(sq), "at": list(min(hit or sq)), "rooms": sorted(names)[:8],
               "road_rooms": {k: v for k, v in by_room.most_common(6) if v}}
        if land is not None:
            S["bitmap_road_buildings"] += bmp > 0
            rec["bitmap_road_squares"] = bmp
        out.append(rec)
    return out


_REGION = None


def town_of(X, Y):
    """metro_warp town key of a world square, "springfield" for the city; None if the
    region file does not load."""
    global _REGION
    if _REGION is None:
        try:
            import metro_warp
            _REGION = metro_warp.load()
        except Exception:  # noqa: BLE001 - the town is a label; the check stands without it
            _REGION = False
    return _REGION.town_at_world(X, Y) if _REGION else None


def road_defects(rs, towns=True):
    """The building_on_road defects of a section's cell results."""
    out = []
    for r in rs:
        for b in r.get("road_buildings", []):
            by = [k for k, hit in (("lots", b["squares_on_road"] > BUILDING_ROAD_MAX),
                                   ("bitmap", b.get("bitmap_road_squares", 0) > BITMAP_ROAD_MAX)) if hit]
            if not by:
                continue
            rec = dict(b, found_by=by)
            rec["town"] = town_of(*b["at"]) if towns else None
            out.append(rec)
    return sorted(out, key=lambda d: (-d["squares_on_road"], -d.get("bitmap_road_squares", 0)))


# ------------------------------------------------------------------ sections

def region_cells():
    d = json.loads(REGION_JSON.read_text(encoding="utf-8"))
    return tuple(d["region_cells"])


def grid(n: int, box=None):
    x0, y0, x1, y1 = box or region_cells()
    xs = [x0 + (x1 - x0) * i // n for i in range(n + 1)]
    ys = [y0 + (y1 - y0) * i // n for i in range(n + 1)]
    return [(f"r{j}c{i}", (xs[i], ys[j], xs[i + 1], ys[j + 1])) for j in range(n) for i in range(n)]


def present(folder: Path, box):
    x0, y0, x1, y1 = box
    return [(x, y) for x in range(x0, x1) for y in range(y0, y1) if (folder / f"{x}_{y}.lotheader").exists()]


def merge_roomless(results):
    """Union cell-local roomless pieces that touch across cell edges."""
    pieces = []
    owner = {}
    for r in results:
        for c in r.get("roomless", []):
            idx = len(pieces)
            pieces.append(c)
            for s in c["border"]:
                owner[tuple(s)] = idx
    parent = list(range(len(pieces)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (X, Y), i in owner.items():
        for _, dx, dy in SIDES:
            j = owner.get((X + dx, Y + dy))
            if j is not None and (X >> 8, Y >> 8) != ((X + dx) >> 8, (Y + dy) >> 8):
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b
    groups = defaultdict(list)
    for i in range(len(pieces)):
        groups[find(i)].append(pieces[i])
    out = []
    for g in groups.values():
        area = sum(c["area"] for c in g)
        shell = sum(c["shell"] for c in g)
        if area > ROOMLESS_MIN and shell >= ROOMLESS_MIN_SHELL:
            bx = [min(c["bbox"][0] for c in g), min(c["bbox"][1] for c in g),
                  max(c["bbox"][2] for c in g), max(c["bbox"][3] for c in g)]
            out.append({"area": area, "wall_or_roof_squares": shell, "bbox": bx, "cells": len(g)})
    return sorted(out, key=lambda c: -c["area"]), max([sum(c["area"] for c in g) for g in groups.values()] or [0])


class Landscape:
    """The landscape bitmap (24-bit BMP) the lots were compiled from, read a pixel at a
    time. `origin` is the world square of pixel 0,0 (the project origin, plus any later
    shift of the lots: rebase_origin.py, shift_world.py)."""

    def __init__(self, path: Path, origin):
        import struct
        self.path = Path(path)
        self.f = open(path, "rb")
        head = self.f.read(54)
        self.offset = struct.unpack_from("<I", head, 10)[0]
        self.w, h = struct.unpack_from("<ii", head, 18)
        bits = struct.unpack_from("<H", head, 28)[0]
        if head[:2] != b"BM" or bits != 24:
            raise SystemExit(f"{path}: want a 24-bit BMP")
        self.h, self.bottom_up = abs(h), h > 0
        self.stride = (self.w * 3 + 3) // 4 * 4
        self.ox, self.oy = origin

    def rgb(self, X, Y):
        x, y = X - self.ox, Y - self.oy
        if not (0 <= x < self.w and 0 <= y < self.h):
            return None
        row = self.h - 1 - y if self.bottom_up else y
        self.f.seek(self.offset + row * self.stride + x * 3)
        b, g, r = self.f.read(3)
        return (r, g, b)


def road_seams(box, results, ring, land: Landscape | None = None):
    """Road squares on the section's outer edge that do not continue into the neighbour.
    Returns (breaks, absent neighbours, breaks the landscape bitmap has too)."""
    x0, y0, x1, y1 = box
    rb = {r["cell"]: r["road_border"] for r in results if "road_border" in r}
    rb.update({r["cell"]: r["road_border"] for r in ring})
    breaks, absent, in_map = [], [], []
    # (cells on this side, border of ours, neighbour offset, neighbour border)
    plan = [("W", [(x0, y) for y in range(y0, y1)], (-1, 0), "E"),
            ("E", [(x1 - 1, y) for y in range(y0, y1)], (1, 0), "W"),
            ("N", [(x, y0) for x in range(x0, x1)], (0, -1), "S"),
            ("S", [(x, y1 - 1) for x in range(x0, x1)], (0, 1), "N")]
    for side, cells, (dx, dy), nside in plan:
        for c in cells:
            if c not in rb:
                continue
            depth = rb[c][side]
            ours = sorted(depth)
            if not ours:
                continue

            def crossing(a, b):
                # Road heading into the edge: it runs inward at least as far as the run is
                # wide (capped). A road running along the edge is wide here and shallow.
                ds = sorted(depth[v] for v in range(a, b + 1) if v in depth)
                return b - a + 1 >= ROAD_MIN_RUN and ds[len(ds) // 2] >= min(b - a + 1, ROAD_DEPTH // 2)

            nb = (c[0] + dx, c[1] + dy)
            if nb not in rb:
                for a, b in runs_of(ours):
                    if crossing(a, b):
                        absent.append({"cell": list(c), "side": side, "span": [a, b]})
                continue
            theirs = set(rb[nb][nside])
            lost = [v for v in ours if not any(v + k in theirs for k in range(-ROAD_SLIDE, ROAD_SLIDE + 1))]
            for a, b in runs_of(lost):
                if crossing(a, b):
                    if (any(a - k in theirs for k in range(1, ROAD_FLANK + 1))
                            and any(b + k in theirs for k in range(1, ROAD_FLANK + 1))):
                        continue      # road across on both sides: a hole in paving
                    at = [(c[0] + (side == "E")) * CELL - (side == "W") * 0, a] if side in ("W", "E") else [a, (c[1] + (side == "S")) * CELL]
                    rec = {"cell": list(c), "side": side, "span": [a, b], "length": b - a + 1,
                           "edge_at": at, "neighbour": list(nb)}
                    walls = set((rb[nb].get("walls") or {}).get(nside, ()))
                    if all(v in walls for v in range(a, b + 1)):
                        # The road meets a building's wall across the line: a drive to a
                        # garage door, or road paint a building took (D3). Inside a cell
                        # the same is no break either (full run 2026-11-22: 4, all such).
                        rec["at_building"] = True
                        in_map.append(rec)
                    elif land is not None and map_ends(land, side, at, a, b):
                        in_map.append(rec)
                    else:
                        breaks.append(rec)
    return breaks, absent, in_map


def map_ends(land: Landscape, side, at, a, b) -> bool:
    """The bitmap has the break too: across the edge, most of the run's squares are a
    different colour from the road square just inside. A seam would cut a road the
    bitmap still draws."""
    edge = at[0] if side in ("W", "E") else at[1]    # first square of the cell on the east/south
    inside, across = (edge, edge - 1) if side in ("W", "N") else (edge - 1, edge)
    ends = 0
    for v in range(a, b + 1):
        p_in, p_out = ((land.rgb(inside, v), land.rgb(across, v)) if side in ("W", "E")
                       else (land.rgb(v, inside), land.rgb(v, across)))
        if p_in is None or p_out is None:
            return False      # off the bitmap: cannot tell
        ends += p_in != p_out
    return ends * 2 > b - a + 1


PROGRESS_S = 60.0


def run_sections(folder: Path, sections, procs: int, known, vanilla=False, land=None):
    bitmap = (str(land.path), (land.ox, land.oy)) if land is not None else (None, (0, 0))
    jobs, ring_jobs = [], []
    by_sec = {}
    for name, box in sections:
        cells = present(folder, box)
        by_sec[name] = (box, cells)
        jobs += [(x, y, "full") for x, y in cells]
        if not vanilla:
            x0, y0, x1, y1 = box
            ring = [(x0 - 1, y) for y in range(y0, y1)] + [(x1, y) for y in range(y0, y1)] + \
                   [(x, y0 - 1) for x in range(x0, x1)] + [(x, y1) for x in range(x0, x1)]
            ring_jobs += [(x, y, "edges") for x, y in ring if (folder / f"{x}_{y}.lotheader").exists()]
    allc = {(x, y) for x, y, _ in jobs}
    ring_jobs = sorted({j for j in ring_jobs if (j[0], j[1]) not in allc})
    t0 = time.time()
    todo = jobs + ring_jobs
    out = []
    said = t0
    with Pool(max(1, procs), initializer=init, initargs=(str(folder), known) + bitmap) as pool:
        for r in pool.imap_unordered(audit_cell, todo, chunksize=1):
            out.append(r)
            # A line at least every PROGRESS_S: a stall or a slow rate shows.
            if time.time() - said >= PROGRESS_S:
                said = time.time()
                rate = len(out) / max(1e-6, said - t0)
                print(f"{time.strftime('%H:%M:%S')} progress audit: {len(out)} of {len(todo)} cells, "
                      f"{rate:.2f}/s, {said - t0:.0f}s, ~{(len(todo) - len(out)) / max(rate, 1e-6):.0f}s left",
                      flush=True)
    wall = time.time() - t0
    full = {r["cell"]: r for r in out if r["mode"] == "full"}
    edges = [r for r in out if r["mode"] == "edges"] + list(full.values())
    reports = []
    for name, (box, cells) in by_sec.items():
        rs = [full[c] for c in cells if c in full]
        defects = defaultdict(list)
        stats = Counter()
        for r in rs:
            for k, v in r["defects"].items():
                defects[k] += v
            for k, v in r["stats"].items():
                if k == "roomless_max_local":
                    continue
                stats[k] += v
        roomless, biggest = merge_roomless(rs)
        defects["roomless"] = roomless
        stats["roomless_largest"] = biggest
        if vanilla:
            breaks, absent, in_map = [], [], []
        else:
            breaks, absent, in_map = road_seams(box, rs, edges, land)
        defects["road_break"] = breaks
        defects["building_on_road"] = road_defects(rs, towns=not vanilla)
        cpu = sum(r.get("seconds", 0) for r in rs)
        reports.append({"section": name, "box": list(box), "cells_present": len(cells),
                        "cells_in_box": (box[2] - box[0]) * (box[3] - box[1]),
                        "cpu_seconds": round(cpu, 1), "defects": {k: v for k, v in defects.items()},
                        "counts": {k: len(defects.get(k, [])) for k in
                                   ("verify", "overlap", "shell", "roomless", "no_floor", "dup_start", "unknown",
                                    "road_break", "building_on_road", "door_blocked")},
                        "road_absent_neighbour": absent, "road_end_in_map": in_map,
                        "stats": derived(stats)})
    return reports, wall


def derived(stats: Counter) -> dict:
    s = dict(stats)
    for key in ("z0", "up", "basement"):
        n = stats.get(f"outline_{key}", 0)
        if n:
            s[f"walls_per_outline_{key}"] = round(stats[f"outline_walled_{key}"] / n, 4)
    if stats.get("room_squares"):
        s["floored_share"] = round(stats["room_squares_floored"] / stats["room_squares"], 4)
    return s


# ------------------------------------------------------------------ known tiles

def known_tiles(lots: Path, extra) -> set:
    """Vanilla sprite names plus every .tiles file beside the map or in --tiles dirs.
    Reuses audit_map.known_sprites (its vanilla-name cache goes to the temp dir)."""
    am.OUT = Path(tempfile.gettempdir()) / "springfield_audit_cache"
    names = set()
    for base in [lots] + [Path(d) / "_" / "_" for d in extra]:
        am._KNOWN = None
        am.TILE_LOTS = base
        names |= am.known_sprites()
    am._KNOWN = None
    return names


def default_tile_dirs(lots: Path):
    out = []
    mod_media = lots_target.LEGACY_MOD / "common" / "media"    # read only: the shipped tilesheets
    if mod_media.exists():
        out.append(str(mod_media))
    return out


# ------------------------------------------------------------------ printing

def summary(reports, wall, procs):
    tot = Counter()
    for r in reports:
        tot.update(r["counts"])
        c = r["counts"]
        bad = {k: v for k, v in c.items() if v}
        st = r["stats"]
        print(f"{r['section']} {r['box']} cells {r['cells_present']}/{r['cells_in_box']} "
              f"cpu {r['cpu_seconds']}s  walls/outline z0 {st.get('walls_per_outline_z0', '-')} "
              f"up {st.get('walls_per_outline_up', '-')}  {'OK' if not bad else bad}")
        for k in ("shell", "roomless", "no_floor", "overlap", "dup_start", "verify", "unknown", "road_break",
                  "building_on_road"):
            for d in r["defects"].get(k, [])[:5]:
                print(f"    {k}: {json.dumps(d)}")
            more = len(r["defects"].get(k, [])) - 5
            if more > 0:
                print(f"    {k}: ... {more} more")
    print(f"total {dict(tot)}  wall {wall:.1f}s on {procs} processes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--section", help="X0,Y0,X1,Y1 lot cells, X1/Y1 exclusive")
    ap.add_argument("--grid", type=int, help="split the region into N x N sections (prints them; add --audit to run)")
    ap.add_argument("--audit", action="store_true", help="with --grid: audit every section")
    ap.add_argument("--only", help="with --grid --audit: comma list of section names (r0c3,...)")
    ap.add_argument("--lots", help="lots folder (default SPRINGFIELD_LOTS); read only")
    ap.add_argument("--tiles", action="append", default=[], help="extra folder of shipped .tiles files")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--bitmap", help="landscape BMP the lots were compiled from: road breaks it has too "
                                     "are the map's own (road_end_in_map), not seams; buildings on road "
                                     "get bitmap_road_squares (road under them in the bitmap too)")
    ap.add_argument("--bitmap-origin", default="0,0",
                    help="X,Y world square of the bitmap's pixel 0,0 (default 0,0)")
    ap.add_argument("--procs", type=int, default=os.cpu_count() or 4, help="worker processes (default: all cores)")
    ap.add_argument("--vanilla", type=int, nargs="?", const=0,
                    help="calibrate: the same audit on vanilla KY cells (N densest cells; 0 = all with rooms)")
    a = ap.parse_args(argv)

    if a.grid and not a.audit:
        for name, box in grid(a.grid):
            print(f"{name} --section {','.join(map(str, box))}")
        return 0

    if a.vanilla is not None:
        folder = p.VANILLA
        cells = []
        for hp in folder.glob("*.lotheader"):
            x, y = map(int, hp.stem.split("_"))
            n = len(p.read_header(hp)["rooms"])
            if n:
                cells.append((n, x, y))
        cells.sort(reverse=True)
        if a.vanilla:
            cells = cells[:a.vanilla]
        sections = [(f"v{x}_{y}", (x, y, x + 1, y + 1)) for _, x, y in cells]
        known = known_tiles(folder, [])
        reports, wall = run_sections(folder, sections, a.procs, known, vanilla=True)
        calib(reports, wall, a.procs, a.json)
        return 0

    folder = Path(a.lots) if a.lots else lots_target.lots_dir()
    if not folder.is_dir():
        raise SystemExit(f"no lots folder: {folder}")
    if a.section:
        box = tuple(int(v) for v in a.section.split(","))
        if len(box) != 4 or box[0] >= box[2] or box[1] >= box[3]:
            raise SystemExit("--section wants X0,Y0,X1,Y1 with X0<X1, Y0<Y1")
        sections = [(f"s{box[0]}_{box[1]}", box)]
    elif a.grid:
        sections = grid(a.grid)
        if a.only:
            want = set(a.only.split(","))
            sections = [s for s in sections if s[0] in want]
    else:
        raise SystemExit("give --section or --grid (with --audit), or --vanilla")
    known = known_tiles(folder, a.tiles or default_tile_dirs(folder))
    land = None
    if a.bitmap:
        land = Landscape(Path(a.bitmap), tuple(int(v) for v in a.bitmap_origin.split(",")))
    reports, wall = run_sections(folder, sections, a.procs, known, land=land)
    summary(reports, wall, a.procs)
    if a.json:
        Path(a.json).write_text(json.dumps({"lots": str(folder), "procs": a.procs, "wall_seconds": round(wall, 1),
                                            "thresholds": thresholds(), "sections": reports}, indent=1),
                                encoding="utf-8")
    return 1 if any(any(r["counts"].values()) for r in reports) else 0


def thresholds():
    return {"SHELL_MIN_RUN": SHELL_MIN_RUN, "SHELL_MAX_COVER": SHELL_MAX_COVER, "ROOMLESS_MIN": ROOMLESS_MIN,
            "ROOMLESS_MIN_SHELL": ROOMLESS_MIN_SHELL, "SHELL_MIN_LEVEL_COVER": SHELL_MIN_LEVEL_COVER,
            "ROOM_REACH": ROOM_REACH, "ROAD_MIN_RUN": ROAD_MIN_RUN, "ROAD_SLIDE": ROAD_SLIDE,
            "ROAD_FLANK": ROAD_FLANK, "OPEN_ROOMS": sorted(OPEN_ROOMS),
            "BUILDING_ROAD_MAX": BUILDING_ROAD_MAX, "BITMAP_ROAD_MAX": BITMAP_ROAD_MAX,
            "ROAD_OK_ROOMS": sorted(ROAD_OK_ROOMS), "ROAD_OK_PREFIXES": list(ROAD_OK_PREFIXES)}


def calib(reports, wall, procs, out):
    tot, stats = Counter(), Counter()
    examples = defaultdict(list)
    shell_names = Counter()
    for r in reports:
        tot.update(r["counts"])
        for k, v in r["stats"].items():
            if isinstance(v, int):
                stats[k] += v
        stats["roomless_largest"] = max(stats["roomless_largest"], r["stats"].get("roomless_largest", 0))
        for k, v in r["defects"].items():
            examples[k] += v
        for d in r["defects"].get("shell", []):
            shell_names.update(d["rooms"])
    d = derived(stats)
    print("vanilla cells", len(reports), "wall", round(wall, 1), "s on", procs)
    print("defect counts", dict(tot))
    print("stats", json.dumps(d))
    print("shell room names", shell_names.most_common(30))
    for k, v in examples.items():
        for e in v[:6]:
            print("  ", k, json.dumps(e))
    if out:
        Path(out).write_text(json.dumps({"counts": dict(tot), "stats": d, "shell_rooms": shell_names.most_common(),
                                         "defects": dict(examples)}, indent=1),
                             encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
