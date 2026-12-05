"""Big buildings: from a honeycomb of storerooms to a building with a purpose.

The audit of the installed map (2026-12-04, tools/rebuild_big_buildings.py --check
over all 27,693 headers) found that KnoxMap filled almost every large footprint it
had no use for with the same honeycomb: walled 9 x 9 "warehouse" and "storage"
cells, each with shelves and boxes along every wall. 192,000 warehouse rooms
(15 million squares, a quarter of every room square on the map) and 217,000
storage rooms, above ground and in two basement levels, at about 21 containers
per hundred squares. Every big building looked the same and held a town's worth
of loot.

This pass rebuilds the interior of each such building level in place:

  * the honeycomb walls, doors, switches and furniture inside the footprint come
    out; the outer walls, outer doors and windows, floors, stairs and anything
    on a cell edge stay;
  * the building gets a purpose (OpenStreetMap tags where the footprint has
    them, tools/big_buildings_osm.json; otherwise a weighted pick that fits
    Springfield in 1993: distribution warehouses, auto-parts, food, the Zenith
    electronics plants, metal and cabinet shops, outdoor goods, self storage,
    and buildings standing empty);
  * the floor becomes one open hall named for that purpose, so the game's own
    loot table for it fills the containers, with rows of racking (or machine
    islands, or nothing much) on a world-aligned grid so a building that runs
    over a cell edge lines up;
  * a block of rooms along one outer wall: offices, a break room and a rest
    room above ground; a plant room and a store below; barracks, a mess and one
    small armoury on a military level;
  * the old room definitions of that building level are replaced by the new
    ones (a handful instead of hundreds), and the building lists are renumbered.

Container density falls from about 21 to 3-6 per hundred squares, and the
racking is only partly stocked. Basements keep their stairs and their size.

The choice is deterministic: the same map gives the same buildings, and a second
run finds nothing to do (a rebuilt level has too few rooms to be a honeycomb).

    python tools/rebuild_big_buildings.py MAP                              check: counts only
    python tools/rebuild_big_buildings.py MAP --cells 216_172,205_183      only these cells
    python tools/rebuild_big_buildings.py MAP --preview DIR --cells X_Y    before/after PNGs, no writes
    python tools/rebuild_big_buildings.py MAP --write --backup DIR [--jobs 6]

MAP is the map folder (X_Y.lotheader, world_X_Y.lotpack). The game's tile
definitions are read from SPRINGFIELD_TILEDEFS, or the Steam folder
polish_house_lots.TILES names. Any change to map data needs a new world.

Exit codes: 0 done (or nothing to do), 1 --check found buildings to rebuild,
2 bad arguments.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

TOOLS = Path(__file__).resolve().parent
OSM_JSON = TOOLS / "big_buildings_osm.json"
CELL = 256
SKIP = 0xFFFFFFFF

# ---------------------------------------------------------------- detection
HONEY = {"warehouse", "storage", "armystorage", "laundry", "janitor", "garage", "office", "bathroom",
         "hall", "bedroom", "kitchen", "livingroom"}
STORE_LIKE = {"warehouse", "storage", "armystorage"}
HONEY_ROOMS = 40          # 40 rooms or more: a honeycomb when they average up to 200 squares
MANY_ROOMS = 20           # 20 to 39 rooms: a honeycomb when they average up to 100 squares
MAX_ROOM_AREA = 40        # 8 to 19 rooms: only when they average up to 40 squares
MIN_ROOMS = 8           # a vanilla warehouse has a hall, an office and a rest room
MIN_AREA = 400          # squares on the level
BAY = 64                # the hall is split into rooms of at most BAY x BAY squares
CAVE_FLOORS = ("cave_sgf_",)
MIN_STORE_SHARE = 0.55  # of the level's room squares
NEVER = ("sgf_", "elevator", "foodcourt", "departmentstore", "church", "classroom", "hospital",
         "medical", "prisoncells", "policestorage", "gunstore")

# ---------------------------------------------------------------- sprites
WALL_W, WALL_N, WALL_NW = "walls_interior_house_02_32", "walls_interior_house_02_33", "walls_interior_house_02_34"
DOOR_W = ("walls_interior_house_02_42", "fixtures_doors_frames_01_0", "fixtures_doors_01_0")
DOOR_N = ("walls_interior_house_02_43", "fixtures_doors_frames_01_1", "fixtures_doors_01_1")
SWITCH = {"N": "lighting_indoor_01_0", "W": "lighting_indoor_01_1", "E": "lighting_indoor_01_2",
          "S": "lighting_indoor_01_3"}

RACK_X = ("furniture_shelving_01_26", "furniture_shelving_01_27")    # two squares along x
RACK_Y = ("furniture_shelving_01_25", "furniture_shelving_01_24")    # two squares along y
PALLET = ("construction_01_5",)
BRICKS = ("construction_01_4",)
BOX = ("furniture_storage_02_16",)
BARREL = ("industry_01_22",)
BENCH_X = ("location_business_machinery_01_16", "location_business_machinery_01_17")
TOOLCAB = ("location_business_machinery_01_32",)
SHOP_SHELF = ("location_shop_generic_01_62",)
MIL_CRATE = ("location_military_generic_01_0",)
MIL_LOCKER = ("location_military_generic_01_22",)
LOCKER = ("furniture_storage_02_8",)
GENERATOR = ("appliances_misc_01_1",)
DESK_X = ("location_business_office_generic_01_5", "location_business_office_generic_01_6")
CHAIR = ("furniture_seating_indoor_01_51",)
FILING = ("location_business_office_generic_01_16",)
FRIDGE = ("appliances_refrigeration_01_0",)
TABLE = ("furniture_tables_high_01_8",)
TOILET = ("fixtures_bathroom_01_0",)
SINK = ("fixtures_sinks_01_17",)
BED_Y = ("furniture_bedding_01_9", "furniture_bedding_01_8")       # two squares along y

# ---------------------------------------------------------------- purposes
# hall: the open floor's room name (a vanilla loot table); dock: the shipping
# strip by the block, or None; style: how the hall is fitted; fill: the share of
# rack slots stocked; block: the rooms along one outer wall, in turn.
OFFICES = (("office", 8), ("office", 7), ("breakroom", 6), ("bathroom", 4))
PURPOSES = {
    "distribution": dict(hall="warehouse", dock="loggingwarehouse", style="racks", fill=0.3, block=OFFICES),
    "autoparts": dict(hall="carsupply", dock=None, style="racks", fill=0.32, block=OFFICES),
    "food": dict(hall="producestorage", dock="grocerystorage", style="racks", fill=0.28, block=OFFICES),
    "electronics": dict(hall="radiofactory", dock="radioshipping", style="machines", fill=0.5,
                        block=(("office", 8), ("electronicsstorage", 7), ("breakroom", 6), ("bathroom", 4))),
    "factory": dict(hall="factory", dock="factorystorage", style="machines", fill=0.5, block=OFFICES),
    "cabinet": dict(hall="cabinetfactory", dock="cabinetshipping", style="machines", fill=0.45, block=OFFICES),
    "outdoor": dict(hall="outdoorsupply_storage", dock=None, style="racks", fill=0.3, block=OFFICES),
    "clothing": dict(hall="clothingstorage", dock=None, style="racks", fill=0.28, block=OFFICES),
    "department": dict(hall="departmentstorage", dock=None, style="racks", fill=0.28, block=OFFICES),
    "selfstorage": dict(hall="storageunit", dock=None, style="units", fill=0.25,
                        block=(("office", 6), ("bathroom", 4))),
    "vacant": dict(hall="vacated", dock=None, style="vacant", fill=0.0,
                   block=(("vacated", 8), ("bathroom", 4))),
    "bigbox": dict(hall="generalstore", dock=None, style="aisles", fill=0.55,
                   block=(("generalstorestorage", 10), ("office", 6), ("bathroom", 4))),
    # not picked at random: by level
    "upper": dict(hall="officestorage", dock=None, style="sparse", fill=0.2,
                  block=(("office", 8), ("office", 8), ("office", 7), ("breakroom", 6), ("bathroom", 4))),
    "basement": dict(hall="storage", dock=None, style="sparse", fill=0.18,
                     block=(("garagestorage", 8), ("janitor", 5), ("storage", 6))),
    "military": dict(hall="storage", dock=None, style="military", fill=0.25,
                     block=(("bedroom", 8), ("bedroom", 8), ("armystorage", 6), ("kitchen", 8), ("office", 6),
                            ("bathroom", 4))),
}
# Springfield, 1993: freight and distribution along the rail and I-44, the
# auto-parts warehouses, Kraft and the food distributors, the Zenith plants, the
# metal shops, the cabinet makers, the outdoor-goods warehouses, and a good few
# buildings that stood empty.
WEIGHTS = (("distribution", 22), ("autoparts", 9), ("food", 9), ("electronics", 7), ("factory", 12),
           ("cabinet", 6), ("outdoor", 6), ("clothing", 4), ("department", 4), ("selfstorage", 7),
           ("vacant", 14))
BASEMENT_HALLS = (("storage", 30), ("garagestorage", 25), ("officestorage", 25), ("vacated", 20))

# OpenStreetMap tags -> purpose (the first rule that matches)
OSM_RULES = (
    (("shop", "storage_rental"), "selfstorage"), (("building", "storage"), "selfstorage"),
    (("shop", "car_parts"), "autoparts"), (("shop", "car_repair"), "autoparts"),
    (("shop", "supermarket"), "bigbox"), (("shop", "department_store"), "bigbox"),
    (("shop", "doityourself"), "bigbox"), (("shop", "hardware"), "bigbox"), (("shop", "wholesale"), "bigbox"),
    (("shop", "furniture"), "cabinet"), (("shop", "outdoor"), "outdoor"), (("shop", "sports"), "outdoor"),
    (("shop", "clothes"), "clothing"),
    (("building", "retail"), "bigbox"), (("building", "supermarket"), "bigbox"),
    (("building", "warehouse"), "distribution"), (("building", "industrial"), "factory"),
    (("building", "manufacture"), "factory"), (("landuse", "military"), "military"),
)
NAME_RULES = (
    (("kraft", "food", "dairy", "grocer", "produce", "meat", "foods", "bakery", "cheese"), "food"),
    (("zenith", "electr", "radio", "3m"), "electronics"),
    (("o'reilly", "oreilly", "auto parts", "parts", "tire"), "autoparts"),
    (("bass pro", "outdoor", "sporting"), "outdoor"),
    (("mueller", "steel", "metal", "machine", "fabricat", "manufactur", "plant", "industr"), "factory"),
    (("cabinet", "furniture", "wood", "lumber", "mill"), "cabinet"),
    (("storage", "mini stor", "self stor"), "selfstorage"),
    (("distribution", "warehouse", "freight", "logistic", "transfer", "shipping"), "distribution"),
)

# ---------------------------------------------------------------- tiles
_PROPS: dict | None = None


def tiledefs_path() -> Path:
    env = os.environ.get("SPRINGFIELD_TILEDEFS")
    return Path(env) if env else p.TILES


def tile_props() -> dict:
    """Sprite -> its property names (the game's tile definitions), once per process."""
    global _PROPS
    if _PROPS is not None:
        return _PROPS
    props: dict = {}
    cur = None
    file = None
    for line in tiledefs_path().open(encoding="latin-1"):
        s = line.strip()
        if s.startswith("file ="):
            file, cur = s.split("=", 1)[1].strip(), None
        elif s.startswith("// ") and file and s[3:].startswith(file + "_"):
            cur = props.setdefault(s[3:], {})
        elif cur is not None and "=" in s:
            k, _, v = s.partition("=")
            cur[k.strip()] = v.strip()
    _PROPS = props
    return props


def edges_of(name: str, props: dict) -> set:
    """The square edges a wall-like sprite stands on: 'W', 'N', or both."""
    q = props.get(name, {})
    out = set()
    if any(k in q for k in ("WallW", "DoorWallW", "WindowW", "WallWTrans", "doorW", "doorFrW", "windowW")):
        out.add("W")
    if any(k in q for k in ("WallN", "DoorWallN", "WindowN", "WallNTrans", "doorN", "doorFrN", "windowN")):
        out.add("N")
    if "WallNW" in q or "WallNWTrans" in q:
        out |= {"W", "N"}
    return out


def attached_edge(name: str, props: dict):
    """(dx, dy, edge) of the wall an attached sprite (switch, overlay) hangs on."""
    q = props.get(name, {})
    if "attachedW" in q:
        return 0, 0, "W"
    if "attachedN" in q:
        return 0, 0, "N"
    if "attachedE" in q:
        return 1, 0, "W"
    if "attachedS" in q:
        return 0, 1, "N"
    return None


def kind_of(name: str, props: dict) -> str:
    """floor / wall / stairs / attached / furniture / keep"""
    q = props.get(name)
    if name.startswith("fixtures_stairs") or (q and any(k.startswith("stairs") for k in q)):
        return "stairs"
    if q is None:
        if name.startswith(("floors_", "blends_", "carpentry_02_5")):
            return "floor"
        return "keep"                  # Springfield's own sheets, roofs: never touched
    if "solidfloor" in q or "floor" in q or name.startswith(("floors_", "blends_")):
        return "floor"
    if edges_of(name, props) or "WallSE" in q or "wall" in q:
        return "wall"
    if attached_edge(name, props):
        return "attached"
    if "container" in q or any(k in q for k in ("solid", "solidtrans", "BlocksPlacement", "IsMoveAble")):
        return "furniture"
    return "keep"


# ---------------------------------------------------------------- helpers
def seed_for(*parts) -> int:
    return int(hashlib.md5(":".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def weighted(pairs, seed: int) -> str:
    total = sum(w for _n, w in pairs)
    r = seed % total
    for name, w in pairs:
        if r < w:
            return name
        r -= w
    return pairs[-1][0]


def cells_of(rects) -> set:
    out = set()
    for x, y, w, h in rects:
        for a in range(x, x + w):
            for b in range(y, y + h):
                out.add((a, b))
    return out


def rects_from(cells: set) -> list:
    """Rectangles that tile `cells`, each at most 80 squares a side (tools/map_sense.py)."""
    by_y: dict = collections.defaultdict(list)
    for x, y in cells:
        by_y[y].append(x)
    runs = []
    for y, xs in by_y.items():
        xs = sorted(set(xs))
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            runs.append((start, y, prev - start + 1))
            start = prev = x
        runs.append((start, y, prev - start + 1))
    runs.sort(key=lambda r: (r[0], r[2], r[1]))
    index = {r: i for i, r in enumerate(runs)}
    used = set()
    rects = []
    for i, (x, y, w) in enumerate(runs):
        if i in used:
            continue
        used.add(i)
        h = 1
        while (x, y + h, w) in index and index[(x, y + h, w)] not in used:
            used.add(index[(x, y + h, w)])
            h += 1
        rects.append((x, y, w, h))
    boxed = []
    for x, y, w, h in rects:
        for x0 in range(x, x + w, 80):
            for y0 in range(y, y + h, 80):
                boxed.append((x0, y0, min(80, x + w - x0), min(80, y + h - y0)))
    return sorted(boxed, key=lambda r: (r[1], r[0]))


def load_osm() -> list:
    if not OSM_JSON.is_file():
        return []
    data = json.loads(OSM_JSON.read_text(encoding="utf-8"))
    return data.get("features", [])


def osm_purpose(tags: dict) -> str | None:
    for (k, v), purpose in OSM_RULES:
        if tags.get(k) == v:
            return purpose
    name = (tags.get("name") or tags.get("operator") or "").lower()
    if name:
        for words, purpose in NAME_RULES:
            if any(w in name for w in words):
                return purpose
    return None


# ---------------------------------------------------------------- the map
class Packs:
    """Read-only lot packs, a few at a time, plus the changes this run makes.

    Positions are building positions: relative to the cell whose header holds the
    building, so a building that runs into the next cell has x or y past 255."""

    def __init__(self, folder: Path, keep: int = 6):
        self.folder = Path(folder)
        self.keep = keep
        self.cache: collections.OrderedDict = collections.OrderedDict()
        self.changed: dict = {}            # (cx, cy, x, y, z) -> [tile names]

    def cell(self, cx, cy):
        key = (cx, cy)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        head = self.folder / f"{cx}_{cy}.lotheader"
        pack = self.folder / f"world_{cx}_{cy}.lotpack"
        if not head.is_file() or not pack.is_file():
            got = None
        else:
            h = p.read_header(head)
            sq = p.read_pack(pack, h["lo"], h["hi"])
            sq.pop("__version__", None)
            got = (h["names"], sq)
        self.cache[key] = got
        while len(self.cache) > self.keep:
            self.cache.popitem(last=False)
        return got

    @staticmethod
    def where(ox, oy, x, y):
        return ox + x // CELL, oy + y // CELL, x % CELL, y % CELL

    def get(self, ox, oy, x, y, z):
        """Tile names on a square, or None when the square has no record."""
        cx, cy, lx, ly = self.where(ox, oy, x, y)
        k = (cx, cy, lx, ly, z)
        if k in self.changed:
            return self.changed[k]
        c = self.cell(cx, cy)
        if c is None:
            return None
        names, sq = c
        v = sq.get((lx, ly, z))
        if not v:
            return None
        return [names[t] for t in v[1:]]

    def set(self, ox, oy, x, y, z, tiles):
        cx, cy, lx, ly = self.where(ox, oy, x, y)
        self.changed[(cx, cy, lx, ly, z)] = list(tiles)


# ---------------------------------------------------------------- one level
class Level:
    """One level of one building being rebuilt, in building positions."""

    def __init__(self, packs: Packs, ox, oy, z, footprint, props):
        self.packs, self.ox, self.oy, self.z = packs, ox, oy, z
        self.F = footprint
        self.props = props
        self.removed = collections.Counter()
        self.placed = collections.Counter()

    def tiles(self, x, y):
        return self.packs.get(self.ox, self.oy, x, y, self.z) or []

    def setv(self, x, y, tiles):
        self.packs.set(self.ox, self.oy, x, y, self.z, tiles)

    def interior_edge(self, x, y, edge) -> bool:
        """The edge between (x, y) and its west / north neighbour lies inside the footprint."""
        if (x, y) not in self.F:
            return False
        return ((x - 1, y) if edge == "W" else (x, y - 1)) in self.F

    def clear(self) -> set:
        """Take out the honeycomb. Returns the squares that hold stairs (kept)."""
        props = self.props
        stairs = {c for c in self.F if any(kind_of(t, props) == "stairs" for t in self.tiles(*c))}
        for x, y in sorted(self.F):
            here = self.tiles(x, y)
            if not here:
                continue
            keep = []
            for name in here:
                k = kind_of(name, props)
                drop = False
                if k == "wall":
                    sides = edges_of(name, props)
                    q = props.get(name, {})
                    if "WallSE" in q:
                        drop = (x - 1, y) in self.F and (x, y - 1) in self.F and (x - 1, y - 1) in self.F
                    elif "WallNW" in q:
                        inner = {e for e in ("W", "N") if self.interior_edge(x, y, e)}
                        if inner == {"W", "N"}:
                            drop = True
                        elif inner:
                            other = q.get("CornerNorthWall") if "W" in inner else q.get("CornerWestWall")
                            if other:
                                keep.append(other)
                            self.removed["wall"] += 1
                            continue
                    elif sides and all(self.interior_edge(x, y, e) for e in sides):
                        drop = True
                elif k == "attached":
                    dx, dy, e = attached_edge(name, props)
                    drop = self.interior_edge(x + dx, y + dy, e)
                elif k == "furniture" and (x, y) not in stairs:
                    drop = True
                if drop:
                    self.removed[k] += 1
                else:
                    keep.append(name)
            if keep != here:
                self.setv(x, y, keep)
        return stairs

    def has_floor(self, x, y) -> bool:
        """A floor as tools/fix_room_floors.py sees one (solidfloor), or stairs."""
        for t in self.tiles(x, y):
            if t.startswith("fixtures_stairs"):
                return True
            base, _, index = t.rpartition("_")
            plain = f"{base}_{int(index)}" if base and index.isdigit() else t
            if "solidfloor" in self.props.get(t, {}) or "solidfloor" in self.props.get(plain, {}):
                return True
        return False

    def is_door(self, t) -> bool:
        q = self.props.get(t, {})
        return t.startswith("fixtures_doors") or any(
            d in q for d in ("DoorWallW", "DoorWallN", "doorW", "doorN", "doorFrW", "doorFrN"))

    def free(self, x, y) -> bool:
        """Bare floor: a floor and nothing standing on it; walls on its edges allowed."""
        if (x, y) not in self.F:
            return False
        here = self.tiles(x, y)
        if not here:
            return False
        for t in here:
            k = kind_of(t, self.props)
            if k in ("furniture", "stairs") or self.is_door(t):
                return False
            if k == "keep" and not t.startswith(("roofs_", "lighting_", "overlay_", "d_", "f_", "walls_",
                                                  "floors_", "blends_", "trash_")):
                return False
        return True

    def door_near(self, x, y, r=1) -> bool:
        for a in range(x - r, x + r + 1):
            for b in range(y - r, y + r + 1):
                for t in self.tiles(a, b):
                    q = self.props.get(t, {})
                    if self.is_door(t) or "WindowW" in q or "WindowN" in q:
                        return True
        return False

    def put(self, x, y, tile):
        here = self.tiles(x, y)
        if not here:
            return
        self.setv(x, y, here + [tile])
        self.placed[tile] += 1

    def wall(self, x, y, edge, door=False):
        """A wall (or a door) on the west or north edge of (x, y)."""
        here = self.tiles(x, y)
        if not here:
            return
        if door:
            self.setv(x, y, here + list(DOOR_W if edge == "W" else DOOR_N))
            return
        if edge == "W" and WALL_N in here:
            here = [t for t in here if t != WALL_N] + [WALL_NW]
        elif edge == "N" and WALL_W in here:
            here = [t for t in here if t != WALL_W] + [WALL_NW]
        elif not any(edge in edges_of(t, self.props) for t in here):
            here = here + [WALL_W if edge == "W" else WALL_N]
        self.setv(x, y, here)


def edge_between(a, b):
    """The (square, edge) that holds the wall between neighbouring squares a and b."""
    (ax, ay), (bx, by) = a, b
    if bx == ax + 1:
        return (bx, by), "W"
    if bx == ax - 1:
        return (ax, ay), "W"
    if by == ay + 1:
        return (bx, by), "N"
    return (ax, ay), "N"


def plan_block(level: Level, usable: set, spec_rooms, side_pref: int):
    """Rooms along one outer wall: (side, depth, [(name, squares, start, width)]) or None."""
    F = level.F
    if not usable:
        return None
    xs = [x for x, _ in usable]
    ys = [y for _, y in usable]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    depth = 6 if level.z >= 0 else 5
    want = sum(w for _n, w in spec_rooms)
    best = None
    for side in ("N", "S", "W", "E"):
        good = []
        along = range(x0, x1 + 1) if side in "NS" else range(y0, y1 + 1)
        for a in along:
            # the first usable square from this side, in this row / column
            if side == "N":
                line = [(a, b) for b in range(y0, y1 + 1)]
            elif side == "S":
                line = [(a, b) for b in range(y1, y0 - 1, -1)]
            elif side == "W":
                line = [(b, a) for b in range(x0, x1 + 1)]
            else:
                line = [(b, a) for b in range(x1, x0 - 1, -1)]
            first = next((i for i, c in enumerate(line) if c in F), None)
            if first is None or first + depth > len(line):
                good.append(None)
                continue
            col = line[first:first + depth]
            good.append((a, first) if all(c in usable for c in col) else None)
        # longest run with the outer wall at the same depth (a straight wall)
        best_here = (0, None, None)
        run, start, at = 0, None, None
        for g in good:
            if g is None or (run and g[1] != at):
                run = 0
            if g is None:
                continue
            if run == 0:
                start, at = g[0], g[1]
            run += 1
            if run > best_here[0]:
                best_here = (run, start, at)
        n, s, at = best_here
        if n >= 12:
            score = n + (10000 if "NSWE".index(side) == side_pref % 4 else 0)
            if best is None or score > best[0]:
                best = (score, side, s, n, at)
    if best is None:
        return None
    _score, side, start, n, at = best
    length = min(n, max(12, min(want + 4, int(n * 0.6))))
    start += (n - length) // 2
    widths, names = [], []
    left, i = length, 0
    while left > 0 and i < 40:
        name, w = spec_rooms[i % len(spec_rooms)]
        if left - w < 3:
            w = left
        widths.append(w)
        names.append(name)
        left -= w
        i += 1
    rooms = []
    pos = start
    for name, w in zip(names, widths):
        sqs = set()
        for a in range(pos, pos + w):
            for d in range(depth):
                if side == "N":
                    sqs.add((a, y0 + at + d))
                elif side == "S":
                    sqs.add((a, y1 - at - d))
                elif side == "W":
                    sqs.add((x0 + at + d, a))
                else:
                    sqs.add((x1 - at - d, a))
        rooms.append((name, sqs, pos, w))
        pos += w
    return side, depth, rooms


def furnish_hall(level: Level, hall: set, spec: dict, seed: int) -> int:
    """Fit out the open floor on a world-aligned grid. Returns the pieces laid."""
    wx, wy = level.ox * CELL, level.oy * CELL
    style, fill = spec["style"], spec["fill"]

    def roll(*k) -> float:
        return (seed_for(seed, *k) % 1000) / 1000.0

    def ok(c):
        return c in hall and level.free(*c)

    xs = [x for x, _ in hall] or [0]
    ys = [y for _, y in hall] or [0]
    horizontal = (max(xs) - min(xs)) >= (max(ys) - min(ys))
    placed = 0
    if style in ("racks", "units", "aisles", "sparse", "military"):
        period = {"racks": 7, "units": 5, "aisles": 5, "sparse": 8, "military": 7}[style]
        cross = {"racks": 18, "units": 12, "aisles": 14, "sparse": 18, "military": 14}[style]
        for x, y in sorted(hall, key=lambda c: (c[1], c[0])):
            gx, gy = wx + x, wy + y
            row, col = (gy, gx) if horizontal else (gx, gy)
            r_in = row % period
            if r_in not in (1, 2) or col % 2 or col % cross < 3:
                continue
            a = (x, y)
            b = (x + 1, y) if horizontal else (x, y + 1)
            # the aisle side of this row (the other side is the back-to-back row)
            if horizontal:
                aisle = [(x, y - 1), (x + 1, y - 1)] if r_in == 1 else [(x, y + 1), (x + 1, y + 1)]
                ends = [(x - 1, y), (x + 2, y)]
            else:
                aisle = [(x - 1, y), (x - 1, y + 1)] if r_in == 1 else [(x + 1, y), (x + 1, y + 1)]
                ends = [(x, y - 1), (x, y + 2)]
            if not (ok(a) and ok(b) and all(ok(c) for c in aisle)):
                continue
            # an end of a row needs its own clear square, so a row never seals a wall off
            if not all(c in hall for c in ends):
                continue
            if level.door_near(*a, 2) or level.door_near(*b, 2):
                continue
            r = roll(gx, gy)
            rack = RACK_X if horizontal else RACK_Y
            if style == "racks":
                tiles = rack if r < fill else (PALLET + PALLET if r < fill + 0.15 else
                                               (PALLET + BOX if r < fill + 0.22 else None))
            elif style == "aisles":
                tiles = SHOP_SHELF * 2 if r < fill else None
            elif style == "units":
                tiles = (TOOLCAB + LOCKER) if r < fill else (BOX + PALLET if r < fill + 0.1 else None)
            elif style == "military":
                tiles = (MIL_CRATE + PALLET) if r < fill else (PALLET + PALLET if r < fill + 0.2 else None)
            else:
                tiles = rack if r < fill else (BOX + PALLET if r < fill + 0.1 else None)
            if tiles:
                level.put(*a, tiles[0])
                level.put(*b, tiles[1])
                placed += 1
    elif style == "machines":
        for x, y in sorted(hall, key=lambda c: (c[1], c[0])):
            gx, gy = wx + x, wy + y
            if gy % 7 != 3 or gx % 8 != 3:
                continue
            island = [(x + i, y + j) for i in range(-1, 4) for j in range(-1, 3)]
            if not all(ok(c) for c in island) or level.door_near(x, y, 2):
                continue
            r = roll(gx, gy)
            if r < fill:
                level.put(x, y, BENCH_X[0])
                level.put(x + 1, y, BENCH_X[1])
                level.put(x + 2, y, TOOLCAB[0] if r < fill * 0.6 else BARREL[0])
                if r < fill * 0.35:
                    level.put(x, y + 1, CHAIR[0])
                placed += 1
            elif r < fill + 0.2:
                level.put(x, y, PALLET[0])
                level.put(x + 1, y, BRICKS[0] if r < fill + 0.1 else BOX[0])
                placed += 1
    elif style == "vacant":
        for x, y in sorted(hall):
            gx, gy = wx + x, wy + y
            if gy % 9 == 4 and gx % 11 == 5 and roll(gx, gy) < 0.35 and all(
                    ok((x + i, y + j)) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                level.put(x, y, PALLET[0])
                placed += 1
    return placed


KIT = {
    "office": (DESK_X[0], CHAIR[0], FILING[0], FILING[0]),
    "breakroom": (FRIDGE[0], TABLE[0], CHAIR[0]),
    "bathroom": (TOILET[0], SINK[0]),
    "bedroom": (BED_Y[0], LOCKER[0], BED_Y[0], LOCKER[0], BED_Y[0]),
    "armystorage": (MIL_LOCKER[0], MIL_CRATE[0]),
    "kitchen": (FRIDGE[0], TABLE[0], TABLE[0]),
    "janitor": (LOCKER[0],),
    "garagestorage": (TOOLCAB[0], BOX[0], BARREL[0]),
    "electronicsstorage": (BOX[0], BOX[0], PALLET[0]),
    "generalstorestorage": (BOX[0], BOX[0], PALLET[0]),
    "storage": (BOX[0], GENERATOR[0]),
    "vacated": (),
}


def furnish_block_room(level: Level, name: str, sqs: set, side: str):
    """A few pieces along a block room's outer wall, clear of the door."""
    if side == "N":
        edge = min(y for _, y in sqs)
        line = sorted(c for c in sqs if c[1] == edge)
    elif side == "S":
        edge = max(y for _, y in sqs)
        line = sorted(c for c in sqs if c[1] == edge)
    elif side == "W":
        edge = min(x for x, _ in sqs)
        line = sorted((c for c in sqs if c[0] == edge), key=lambda c: c[1])
    else:
        edge = max(x for x, _ in sqs)
        line = sorted((c for c in sqs if c[0] == edge), key=lambda c: c[1])
    kit = KIT.get(name, (BOX[0],))
    if not kit or len(line) < 3:
        return
    spots = line[1:-1]
    step = max(1, len(spots) // len(kit))
    for i, piece in enumerate(kit):
        k = i * step
        if k >= len(spots):
            break
        x, y = spots[k]
        if level.free(x, y) and not level.door_near(x, y, 1):
            level.put(x, y, piece)


def rebuild_level(level: Level, purpose: str, seed: int, hall_name: str | None):
    """Clear the honeycomb and lay the new building. Returns ([(room name, squares)], pieces)."""
    spec = PURPOSES[purpose]
    stairs = level.clear()
    reserved = set()
    for x, y in stairs:
        for a in range(x - 1, x + 2):
            for b in range(y - 1, y + 2):
                reserved.add((a, b))
    usable = {c for c in level.F if c not in reserved and level.free(*c)}
    new_rooms = []
    block_sqs = set()
    planned = plan_block(level, usable, spec["block"], seed)
    if planned:
        side, depth, brooms = planned
        for _n, sqs, _pos, _w in brooms:
            block_sqs |= sqs
        walls, doors = [], []
        for name, sqs, pos, w in brooms:
            new_rooms.append((name, sqs))
            mid = pos + w // 2
            door_done = False
            for (x, y) in sorted(sqs):
                for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if nb in sqs or nb not in level.F:
                        continue
                    sq, e = edge_between((x, y), nb)
                    into_hall = nb not in block_sqs
                    on_mid = (x == mid) if side in "NS" else (y == mid)
                    if into_hall and on_mid and not door_done and nb not in reserved:
                        doors.append((sq, e, (x, y)))
                        door_done = True
                    else:
                        walls.append((sq, e))
        for sq, e in dict.fromkeys(walls):
            level.wall(sq[0], sq[1], e)
        for sq, e, inside in doors:
            level.wall(sq[0], sq[1], e, door=True)
            # the light switch: on the room's side of its door wall, one square along
            x, y = inside
            if side in "NS":
                spot = (x + 1, y)
            else:
                spot = (x, y + 1)
            if spot in block_sqs and level.free(*spot):
                face = {"N": "S", "S": "N", "W": "E", "E": "W"}[side]
                level.put(*spot, SWITCH[face])
        for name, sqs, _pos, _w in brooms:
            furnish_block_room(level, name, sqs, side)
    hall = set(level.F) - block_sqs
    dock = set()
    if spec.get("dock") and planned:
        side, depth, _b = planned
        bx = [x for x, _ in block_sqs]
        by = [y for _, y in block_sqs]
        for x, y in hall:
            if side == "N":
                hit = max(by) < y <= max(by) + 6 and min(bx) - 6 <= x <= max(bx) + 6
            elif side == "S":
                hit = min(by) - 6 <= y < min(by) and min(bx) - 6 <= x <= max(bx) + 6
            elif side == "W":
                hit = max(bx) < x <= max(bx) + 6 and min(by) - 6 <= y <= max(by) + 6
            else:
                hit = min(bx) - 6 <= x < min(bx) and min(by) - 6 <= y <= max(by) + 6
            if hit:
                dock.add((x, y))
        if len(dock) < 30 or len(hall - dock) < 60:
            dock = set()
    main = hall - dock
    pieces = furnish_hall(level, main, spec, seed)
    if dock:
        for x, y in sorted(dock):
            gx, gy = level.ox * CELL + x, level.oy * CELL + y
            if gx % 4 == 1 and gy % 3 == 1 and seed_for(seed, gx, gy) % 100 < 30 and level.free(x, y) \
                    and not level.door_near(x, y, 1):
                level.put(x, y, PALLET[0] if (gx + gy) % 2 else BOX[0])
        new_rooms.append((spec["dock"], dock))
    # A hall bigger than a bay is split into rooms on a world-aligned grid (no walls):
    # the game keeps a room's squares, lights and zombie budget per room, and a
    # 400 x 400 single room is far past anything vanilla ships.
    # Squares without a real floor (a dug face of rock floor in a basement) get rooms
    # of their own, so a floored room never takes them in: tools/fix_room_floors.py
    # would lay a floor over the rock.
    bays = collections.defaultdict(set)
    for x, y in main:
        bare = not level.has_floor(x, y)
        bays[(bare, (level.ox * CELL + x) // BAY, (level.oy * CELL + y) // BAY)].add((x, y))
    for key in sorted(bays):
        new_rooms.append((hall_name or spec["hall"], bays[key]))
    return [(n, s) for n, s in new_rooms if s], pieces


# ---------------------------------------------------------------- one cell
def candidates(header: dict):
    """[(building index, z, [room ids], area by room name)]: the honeycomb levels."""
    out = []
    rooms = header["rooms"]
    for b, ids in enumerate(header["buildings"]):
        byz = collections.defaultdict(list)
        for i in ids:
            if i < len(rooms):
                byz[rooms[i]["z"]].append(i)
        names_all = {rooms[i]["name"] for i in ids if i < len(rooms)}
        if any(n.startswith(NEVER) for n in names_all):
            continue
        for z, rids in sorted(byz.items()):
            if len(rids) < MIN_ROOMS:
                continue
            area = collections.Counter()
            for i in rids:
                area[rooms[i]["name"]] += sum(w * h for _x, _y, w, h in rooms[i]["rects"])
            total = sum(area.values())
            store = sum(a for n, a in area.items() if n in STORE_LIKE)
            if total < MIN_AREA or store < MIN_STORE_SHARE * total:
                continue
            if len(rids) >= HONEY_ROOMS:
                limit = 200           # a rebuilt hall's bays average thousands: never twice
            elif len(rids) >= MANY_ROOMS:
                limit = 100
            else:
                limit = MAX_ROOM_AREA
            if total > limit * len(rids):
                continue              # a few real rooms, not a honeycomb
            if any(n not in HONEY for n in area):
                continue
            out.append((b, z, rids, area))
    return out


def choose(ox, oy, z, foot: set, area: collections.Counter, osm: list):
    """(purpose, hall name or None, why, seed)"""
    xs = [x for x, _ in foot]
    ys = [y for _, y in foot]
    gx0, gy0 = ox * CELL + min(xs), oy * CELL + min(ys)
    gx1, gy1 = ox * CELL + max(xs), oy * CELL + max(ys)
    seed = seed_for("sgf-big", gx0 // 16, gy0 // 16, gx1 // 16, gy1 // 16)
    if area.get("armystorage", 0) > 0.15 * sum(area.values()):
        return "military", None, "armystorage", seed
    tagged = None
    for f in osm:
        fx, fy = f["x"], f["y"]
        if gx0 <= fx <= gx1 and gy0 <= fy <= gy1 and (fx - ox * CELL, fy - oy * CELL) in foot:
            tagged = osm_purpose(f.get("tags", {}))
            if tagged:
                break
    if z < 0:
        if tagged == "military":
            return "military", None, "osm", seed
        return "basement", weighted(BASEMENT_HALLS, seed_for(seed, z)), "level", seed
    if z >= 1:
        return "upper", None, "level", seed
    if tagged:
        return tagged, None, "osm", seed
    return weighted(WEIGHTS, seed), None, "pick", seed


def plan_cell(job):
    """Phase 1 (read only): plan every honeycomb level whose building this cell's header
    holds. Square changes go to a shard file per destination cell; the new rooms come back."""
    folder, stem, shard_dir, osm = job
    folder = Path(folder)
    header = p.read_header(folder / f"{stem}.lotheader")
    cands = candidates(header)
    if not cands:
        return stem, None, [], collections.Counter()
    ox, oy = (int(v) for v in stem.split("_"))
    props = tile_props()
    packs = Packs(folder)
    rooms = header["rooms"]
    replace, added, report = set(), collections.defaultdict(list), []
    stats = collections.Counter()
    for b, z, rids, area in cands:
        foot = set()
        for i in rids:
            foot |= cells_of(rooms[i]["rects"])
        touched = {packs.where(ox, oy, x, y)[:2] for x, y in foot}
        packs.keep = max(packs.keep, len(touched) + 1)     # never evict a pack this building needs
        if any(packs.cell(*c) is None for c in touched):
            stats["skipped: a neighbour cell is missing"] += 1
            continue
        foot = {c for c in foot if packs.get(ox, oy, c[0], c[1], z)}
        # Dug levels (Springfield's own cave floor: the Springfield Underground, the
        # cheese caves) belong to the underground tools; their honeycomb is left alone.
        cave = sum(1 for c in foot if (packs.get(ox, oy, c[0], c[1], z) or [""])[0].startswith(CAVE_FLOORS))
        if foot and cave > 0.3 * len(foot):
            stats["skipped: dug level (underground tools)"] += 1
            continue
        if len(foot) < MIN_AREA:
            continue
        purpose, hall_name, why, seed = choose(ox, oy, z, foot, area, osm)
        level = Level(packs, ox, oy, z, foot, props)

        def count():
            return sum(1 for c in foot for t in level.tiles(*c) if "container" in props.get(t, {}))

        before = count()
        made, pieces = rebuild_level(level, purpose, seed, hall_name)
        after = count()
        replace.update(rids)
        for name, sqs in made:
            added[b].append({"name": name, "z": z, "rects": rects_from(sqs), "objects": []})
        stats["levels"] += 1
        stats[f"purpose {purpose}"] += 1
        stats["rooms before"] += len(rids)
        stats["rooms after"] += len(made)
        stats["squares"] += len(foot)
        stats["containers before"] += before
        stats["containers after"] += after
        report.append(dict(cell=stem, building=b, z=z, purpose=purpose, why=why, squares=len(foot),
                           rooms=[len(rids), len(made)], containers=[before, after],
                           removed=dict(level.removed)))
    if not stats["levels"]:
        return stem, None, report, stats
    shards = collections.defaultdict(dict)
    for (cx, cy, lx, ly, z), tiles in packs.changed.items():
        shards[(cx, cy)][(lx, ly, z)] = tiles
    import pickle
    for (cx, cy), changes in shards.items():
        path = Path(shard_dir) / f"{cx}_{cy}" / f"from_{stem}.pkl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(changes, protocol=4))
    rooms_plan = {"replace": sorted(replace), "added": {str(b): v for b, v in added.items()}}
    return stem, rooms_plan, report, stats


def apply_rooms(header: dict, plan: dict) -> None:
    replace = set(plan["replace"])
    added = {int(b): v for b, v in plan["added"].items()}
    rooms = header["rooms"]
    keep_ids = [i for i in range(len(rooms)) if i not in replace]
    remap = {old: new for new, old in enumerate(keep_ids)}
    new_rooms = [rooms[i] for i in keep_ids]
    new_buildings = []
    for b, ids in enumerate(header["buildings"]):
        nids = [remap[i] for i in ids if i in remap]
        for r in added.get(b, []):
            nids.append(len(new_rooms))
            new_rooms.append({"name": r["name"], "z": r["z"], "rects": [tuple(x) for x in r["rects"]],
                              "objects": []})
        new_buildings.append(nids)
    for r in new_rooms:
        if not r["rects"]:
            raise SystemExit(f"empty room {r['name']}")
    header["rooms"] = new_rooms
    header["buildings"] = new_buildings


def apply_cell(job):
    """Phase 2: one cell's header and pack, written once with every change aimed at it."""
    folder, stem, shard_dir, plan, write, backup, preview = job
    import pickle
    folder = Path(folder)
    head, pack = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    header = p.read_header(head)
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    names = header["names"]
    lookup = {}
    for i, n in enumerate(names):
        lookup.setdefault(n, i)
    props = tile_props() if preview else None
    zs = set()
    before_img = {}
    changes = {}
    for f in sorted((Path(shard_dir) / stem).glob("*.pkl")) if (Path(shard_dir) / stem).is_dir() else []:
        changes.update(pickle.loads(f.read_bytes()))
    zs = {k[2] for k in changes}
    if preview:
        before_img = {z: render(squares, names, props, z, header) for z in sorted(zs)}
    for (x, y, z), tiles in changes.items():
        v = squares.get((x, y, z))
        if v is None:
            continue
        idx = []
        for t in tiles:
            i = lookup.get(t)
            if i is None:
                i = len(names)
                names.append(t)
                lookup[t] = i
            idx.append(i)
        squares[(x, y, z)] = [v[0]] + idx
    if plan:
        apply_rooms(header, plan)
    if preview:
        Path(preview).mkdir(parents=True, exist_ok=True)
        for z, img in before_img.items():
            save_pair(img, render(squares, names, props, z, header), Path(preview) / f"{stem}_z{z}.png")
    if not write:
        return stem, len(changes)
    out = Path(backup)
    out.mkdir(parents=True, exist_ok=True)
    for f in (head, pack):
        if not (out / f.name).exists():
            shutil.copy2(f, out / f.name)
    with tempfile.TemporaryDirectory() as tmp:
        new_pack = Path(tmp) / pack.name
        p.write_pack(new_pack, version, header["lo"], header["hi"], squares)
        new_head = Path(tmp) / head.name
        new_head.write_bytes(p.write_header(header))
        again = p.read_header(new_head)                   # read both back first
        p.read_pack(new_pack, again["lo"], again["hi"])
        data, hdr = new_pack.read_bytes(), new_head.read_bytes()
    pack.write_bytes(data)          # in place: a test server's copy may be a hard link
    head.write_bytes(hdr)
    return stem, len(changes)


# ---------------------------------------------------------------- preview
def render(squares, names, props, z, header):
    from PIL import Image
    img = Image.new("RGB", (CELL, CELL), (0, 30, 0))
    px = img.load()
    inroom = set()
    for r in header["rooms"]:
        if r["z"] == z:
            inroom |= cells_of(r["rects"])
    for (x, y, zz), v in squares.items():
        if zz != z or not v or not (0 <= x < CELL and 0 <= y < CELL):
            continue
        tiles = [names[t] for t in v[1:]]
        c = (110, 110, 110) if (x, y) in inroom else (50, 50, 35)
        if any(kind_of(t, props) == "wall" for t in tiles):
            c = (0, 0, 0)
        if any(t.startswith("fixtures_doors") for t in tiles):
            c = (40, 120, 255)
        if any("container" in props.get(t, {}) for t in tiles):
            c = (230, 40, 40)
        elif any(kind_of(t, props) == "furniture" for t in tiles):
            c = (230, 200, 60)
        px[x, y] = c
    return img


def save_pair(a, b, path: Path):
    from PIL import Image
    out = Image.new("RGB", (a.width * 2 + 8, a.height), (255, 255, 255))
    out.paste(a, (0, 0))
    out.paste(b, (a.width + 8, 0))
    out.resize((out.width * 3, out.height * 3), Image.NEAREST).save(path)


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("map", type=Path)
    ap.add_argument("--cells", default="", help="plan only the buildings these cells' headers hold")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path)
    ap.add_argument("--preview", type=Path, help="before/after PNGs per changed cell and level; no writes")
    ap.add_argument("--report", type=Path, help="write the per-level report (JSON) here")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args(argv)
    if a.write and a.backup is None:
        print("rebuild_big_buildings: --write needs --backup DIR")
        return 2
    if a.write and a.preview:
        print("rebuild_big_buildings: --preview never writes; drop --write")
        return 2
    if not tiledefs_path().is_file():
        print(f"tile definitions not found: {tiledefs_path()} (set SPRINGFIELD_TILEDEFS)")
        return 2
    stems = sorted(f.stem for f in a.map.glob("*.lotheader"))
    if a.cells:
        want = set(a.cells.split(","))
        stems = [s for s in stems if s in want]
    osm = load_osm()
    total = collections.Counter()
    report, plans = [], {}
    with tempfile.TemporaryDirectory(prefix="sgf_big_") as shard_dir:
        work = [(str(a.map), s, shard_dir, osm) for s in stems if (a.map / f"world_{s}.lotpack").is_file()]

        def run(fn, jobs):
            if a.jobs > 1 and len(jobs) > 1:
                with Pool(a.jobs) as pool:
                    yield from pool.imap_unordered(fn, jobs, chunksize=4)
            else:
                yield from map(fn, jobs)

        for stem, plan, rep, st in run(plan_cell, work):
            total.update(st)
            report += rep
            if plan:
                plans[stem] = plan
        targets = sorted({d.name for d in Path(shard_dir).iterdir() if d.is_dir()} | set(plans))
        if a.write or a.preview:
            jobs = [(str(a.map), t, shard_dir, plans.get(t), a.write, str(a.backup) if a.backup else None,
                     str(a.preview) if a.preview else None) for t in targets
                    if (a.map / f"{t}.lotheader").is_file()]
            for _stem, _n in run(apply_cell, jobs):
                pass
    if a.report:
        a.report.write_text(json.dumps(sorted(report, key=lambda r: (r["cell"], r["building"], r["z"])),
                                       indent=1), encoding="utf-8")
    verb = "rebuilt" if a.write else "to rebuild"
    print(f"rebuild_big_buildings: {total['levels']} building levels {verb} from {len(work)} cells' headers "
          f"({len(targets)} packs touched), {total['squares']} squares; rooms {total['rooms before']} -> "
          f"{total['rooms after']}; containers {total['containers before']} -> {total['containers after']}")
    skips = sorted((k, v) for k, v in total.items() if k.startswith("skipped"))
    if skips:
        print("  " + ", ".join(f"{k} {v}" for k, v in skips))
    purposes = sorted(((k[8:], v) for k, v in total.items() if k.startswith("purpose ")), key=lambda kv: -kv[1])
    if purposes:
        print("  " + ", ".join(f"{k} {v}" for k, v in purposes))
    if a.write or a.preview:
        return 0
    return 1 if total["levels"] else 0


if __name__ == "__main__":
    sys.exit(main())
