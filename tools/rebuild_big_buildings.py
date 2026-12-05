"""Big buildings: from a honeycomb of storerooms to a building with a purpose.

The audit of the installed map (2026-12-04, tools/rebuild_big_buildings.py --check
over all 27,693 headers) found that KnoxMap filled almost every large footprint it
had no use for with the same honeycomb: walled 9 x 9 "warehouse" and "storage"
cells, each with shelves and boxes along every wall. 192,000 warehouse rooms
(15 million squares, a quarter of every room square on the map) and 217,000
storage rooms, above ground and in two basement levels, at about 21 containers
per hundred squares. Every big building looked the same and held a town's worth
of loot.

This pass rebuilds the interior of each such building level in place, and of the
"maze" levels too (schools, flats, clinics, churches cut into dozens of tiny rooms
opening into one another: tools/building_sanity.py's maze check):

  * the honeycomb walls, doors, switches and furniture inside the footprint come
    out; the outer walls, outer doors and windows, floors, stairs and anything
    on a cell edge stay;
  * the building gets a purpose (OpenStreetMap tags where the footprint has
    them, tools/big_buildings_osm.json; otherwise a weighted pick that fits
    Springfield in 1993: distribution warehouses, auto-parts, food, the Zenith
    electronics plants, metal and cabinet shops, outdoor goods, self storage,
    and buildings standing empty); upper floors are offices, basements storage;
    a maze level keeps its own kinds of room, in the proportions it had;
  * tools/big_building_plans.py lays the floor plan: a front wing at the main
    entrance (reception, offices, rest rooms, a break room) on a corridor, the floor
    fitted for the purpose (single rows of racking facing aisles, machine lines,
    store aisles and a stockroom, storage units, pews), a dock on the side with the
    most doors; office floors and maze levels as rooms either side of corridors;
    every room has a door, a narrow spur of the footprint is a passage;
  * the old room definitions of that building level are replaced by the new
    ones, and the building lists are renumbered.

Every other building level gets small repairs (tools/building_surgery.py): strip
rooms shared out to the rooms behind them, a door for any room no walk reaches.

Container density falls from about 21 to 3-6 per hundred squares, and the
racking is only partly stocked. Basements keep their stairs and their size.

The choice is deterministic (seeded from the building's position): the same map
gives the same buildings, and a second run finds nothing to do.

    python tools/rebuild_big_buildings.py MAP                              check: counts only
    python tools/rebuild_big_buildings.py MAP --cells 216_172,205_183      only these cells
    python tools/rebuild_big_buildings.py MAP --preview DIR --cells X_Y    before/after PNGs, no writes
    python tools/rebuild_big_buildings.py MAP --write --backup DIR [--jobs 6] [--unlink]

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
RETAIL_ENDS = ("store", "shop")
RETAIL = {"grocery", "pharmacy", "liquorstore", "bakery", "restaurant", "restaurantdining", "bar", "cafe",
          "gasstore", "furniturestore", "carsupply", "bank", "dinerbackroom", "pizzawhirled", "spiffo"}
HONEY_ROOMS = 40          # 40 rooms or more: a honeycomb when they average up to 200 squares
MANY_ROOMS = 20           # 20 to 39 rooms: a honeycomb when they average up to 100 squares
MAX_ROOM_AREA = 40        # 8 to 19 rooms: only when they average up to 40 squares
MIN_ROOMS = 8           # a vanilla warehouse has a hall, an office and a rest room
MIN_AREA = 400          # squares on the level
BAY = 24                # the hall is split into rooms of at most BAY x BAY squares
CAVE_FLOORS = ("cave_sgf_",)
CAVE_FLOOR_TILES = {"cave_sgf_01_0", "cave_sgf_01_1", "cave_sgf_01_2", "cave_sgf_01_20", "cave_sgf_01_21"}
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
# The floor plans themselves come from tools/big_building_plans.py. hall: the open
# floor's room name (a vanilla loot table); dock: the shipping strip, or None; style:
# how the floor is laid out; fill: the share of rack slots stocked; block: the rooms
# of the front wing (None: one of the plan module's office wings); rooms: walled
# rooms on the floor (name, w, h); stock: a store's stockroom.
PURPOSES = {
    "distribution": dict(hall="warehouse", dock="loggingwarehouse", style="racks", fill=0.3, cage=True, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor"),
                         rooms=(("storage", 10, 8),),           # the caged store
                         zones=(("coldstorage", 12), ("toolstorage", 7), ("storage", 10), ("coldstorage", 12))),
    "autoparts": dict(grid=(("carsupply", 4), ("mechanic", 1), ("toolstorage", 1), ("storage", 1)), block_size=(26, 18), hall="carsupply", dock=None, style="racks", fill=0.32, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor"),
                      zones=(("mechanic", 12), ("toolstorage", 7), ("storage", 10))),
    "food": dict(grid=(("producestorage", 3), ("coldstorage", 2), ("groceryfreezer", 2), ("grocerystorage", 2)), block_size=(28, 20), hall="producestorage", dock="grocerystorage", style="racks", fill=0.28, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor"),
                 rooms=(("grocerystorage", 9, 7),),
                 zones=(("coldstorage", 12), ("groceryfreezer", 12), ("coldstorage", 12), ("grocerystorage", 10),
                        ("groceryfreezer", 12))),
    "electronics": dict(grid=(("radiofactory", 5), ("laboratory", 2), ("electronicsstorage", 2), ("workshop", 1), ("factorystorage", 1)), block_size=(22, 16), hall="radiofactory", dock="radioshipping", style="machines", fill=0.5,
                        block=("office", "electronicsstorage", "bathroom", "bathroom", "breakroom"),
                        zones=(("laboratory", 9), ("electronicsstorage", 12), ("workshop", 10), ("toolstorage", 7),
                               ("lockerroom", 8), ("factorystorage", 14))),
    "factory": dict(grid=(("factory", 6), ("metalshop", 2), ("weldingbooth", 1), ("paintershop", 1), ("laboratory", 1), ("factorystorage", 2), ("machinery", 1), ("toolstorage", 1)), block_size=(24, 18), hall="factory", dock="factorystorage", style="machines", fill=0.5, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor"),
                    rooms=(("garagestorage", 8, 6),),
                    zones=(("metalshop", 14), ("weldingbooth", 6), ("weldingbooth", 6), ("paintershop", 10), ("laboratory", 9), ("toolstorage", 7), ("lockerroom", 8), ("factorystorage", 14), ("machinery", 10))),
    "cabinet": dict(grid=(("cabinetfactory", 5), ("workshop", 2), ("paintershop", 1), ("furniturestorage", 2), ("toolstorage", 1)), block_size=(24, 18), hall="cabinetfactory", dock="cabinetshipping", style="machines", fill=0.45, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor"),
                    zones=(("paintershop", 10), ("workshop", 12), ("toolstorage", 7), ("lockerroom", 8),
                           ("furniturestorage", 12))),
    "outdoor": dict(hall="outdoorsupply_storage", dock=None, style="racks", fill=0.3, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor")),
    "clothing": dict(hall="clothingstorage", dock=None, style="racks", fill=0.28, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor")),
    "department": dict(hall="departmentstorage", dock=None, style="racks", fill=0.28, block=("office", "office", "meeting", "breakroom", "bathroom", "bathroom", "janitor")),
    "selfstorage": dict(hall="hall", dock=None, style="units", fill=0.25, block=("office", "bathroom")),
    "vacant": dict(hall="vacated", dock=None, style="vacant", fill=0.0, block=("vacated", "bathroom", "bathroom")),
    "bigbox": dict(hall="generalstore", dock=None, style="aisles", fill=0.55, block=("office", "bathroom"),
                   stock="generalstorestorage", front_band=False,
                   sections=(("grocery", 3), ("clothesstore", 2), ("toolstore", 1), ("electronicsstore", 1),
                             ("housewarestore", 1), ("toystore", 1), ("gardenstore", 1), ("pharmacy", 1),
                             ("shoestore", 1)), zones_front=True, zone_depth=7,
                   # customer service by the doors, rest rooms, the manager's office, a break room
                   zones=(("cornerstorecounter", 5), ("bathroom", 6), ("bathroom", 6), ("office", 8),
                          ("breakroom", 8), ("security", 5), ("office", 6))),
    # the Springfield Underground and its like: a business park dug into the limestone
    # (warehouses, offices, cold storage, truck lanes), as the real one off Kearney
    "mine": dict(grid=(("warehouse", 5), ("coldstorage", 3), ("office", 1), ("garagestorage", 1), ("storage", 1)), block_size=(28, 20), aisle=5, hall="warehouse", dock="loggingwarehouse", style="racks", fill=0.3, rack_fill=0.4,
                 lamps=16, block=None,
                 zones=(("coldstorage", 12), ("coldstorage", 12), ("office", 8), ("storage", 10),
                        ("coldstorage", 12), ("garagestorage", 10), ("toolstorage", 7), ("coldstorage", 12)),
                 zone_depth=9),
    # not picked at random: by level
    "upper": dict(hall="hall", dock=None, style="office_floor", fill=0.2, block=None,
                  seq=("office", "office", "meeting", "office", "officestorage", "bathroom", "bathroom",
                       "office", "breakroom", "office", "janitor", "office", "storage")),
    "basement": dict(hall="hall", dock=None, style="office_floor", fill=0.2, lobby=False, block=None,
                     seq=("storage", "officestorage", "janitor", "laundry", "storage", "garagestorage",
                          "technical", "officestorage", "storage", "security")),
    "offices": dict(hall="hall", dock=None, style="office_floor", fill=0.3, block=None),
    "military": dict(hall="storage", dock=None, style="military", fill=0.25, lobby=False,
                     block=("bedroom", "bedroom", "armystorage", "kitchen", "office", "bathroom")),
    # the maze levels (schools, clinics, flats, churches): their own room names, laid out
    # along corridors (seq is filled in per level)
    "rooms": dict(hall="hall", dock=None, style="office_floor", fill=0.3, block=None),
    "church": dict(hall="church", dock=None, style="church", fill=0.0, block=("office", "bathroom", "storage")),
}
# Springfield, 1993: freight and distribution along the rail and I-44, the
# auto-parts warehouses, Kraft and the food distributors, the Zenith plants, the
# metal shops, the cabinet makers, the outdoor-goods warehouses, and a good few
# buildings that stood empty.
WEIGHTS = (("distribution", 12), ("autoparts", 6), ("food", 7), ("electronics", 9), ("factory", 15),
           ("cabinet", 7), ("outdoor", 4), ("clothing", 3), ("department", 5), ("selfstorage", 6),
           ("vacant", 8), ("bigbox", 10), ("offices", 8))
DOWNTOWN = (51700, 46650, 1400)      # Park Central Square and around: offices, not warehouses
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
        if name.startswith(("floors_", "blends_", "carpentry_02_5")) or name in CAVE_FLOOR_TILES:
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
            if t.startswith("fixtures_stairs") or t in CAVE_FLOOR_TILES:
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


def edge_kind(level: Level, sq, e):
    """'door' / 'wall' / None on the west or north edge of a square."""
    out = None
    for t in level.tiles(*sq):
        if e in edges_of(t, level.props):
            if level.is_door(t):
                return "door"
            out = "wall"
    return out


def rebuild_level(level: Level, purpose: str, seed: int, hall_name: str | None, spec: dict | None = None,
                  landings=()):
    """Clear the honeycomb and lay the new building (tools/big_building_plans.py).
    Returns ([(room name, squares)], pieces of furniture)."""
    import big_building_plans as bp
    spec = dict(spec or PURPOSES[purpose])
    if hall_name:
        spec["hall"] = hall_name
    if not bp.CONTAINER_SPRITES:
        bp.CONTAINER_SPRITES.update(t for t, q in tile_props().items() if "container" in q)
    stairs = level.clear()
    plan = bp.plan_level(level.F, stairs, purpose, spec, seed, level.z, level.free,
                         lambda sq, e: edge_kind(level, sq, e), level.door_near, landings=landings)
    # walls and doors
    want = collections.defaultdict(dict)             # square -> {edge: 'wall'|'door'}
    for (sq, e), k in bp.plan_edges(plan).items():
        if edge_kind(level, sq, e) is None:          # a wall the clear kept (a cell edge) stays
            want[sq][e] = k
    for sq, edges in sorted(want.items()):
        here = level.tiles(*sq)
        if not here:
            continue
        add = []
        if edges.get("W") == "wall" and edges.get("N") == "wall":
            add.append(WALL_NW)
        else:
            for e in ("W", "N"):
                if edges.get(e) == "wall":
                    add.append(WALL_W if e == "W" else WALL_N)
                elif edges.get(e) == "door":
                    add += list(DOOR_W if e == "W" else DOOR_N)
        level.setv(*sq, here + add)
    # a light switch inside each walled room, beside its first door
    edges_now = bp.plan_edges(plan)
    switched = set()
    for a, b in plan.doors:
        for c, o in ((a, b), (b, a)):
            i = plan.room_of.get(c)
            if i is None or i in switched or not plan.rooms[i][2] or plan.rooms[i][0] == "hall":
                continue
            d = {(0, -1): "N", (0, 1): "S", (-1, 0): "W", (1, 0): "E"}[(o[0] - c[0], o[1] - c[1])]
            for step in ((1, 0), (-1, 0)) if d in "NS" else ((0, 1), (0, -1)):
                spot = (c[0] + step[0], c[1] + step[1])
                beyond = (spot[0] + o[0] - c[0], spot[1] + o[1] - c[1])
                if plan.room_of.get(spot) == i and edges_now.get(bp.edge_between(spot, beyond)) == "wall" \
                        and spot not in plan.taken:
                    level.put(*spot, SWITCH[d])
                    switched.add(i)
                    break
    for c, sprite in plan.furniture:
        level.put(c[0], c[1], sprite)
    # Squares without a real floor (a dug face of rock in a basement) get rooms of their
    # own, so a floored room never takes them in: tools/fix_room_floors.py would lay a
    # floor over the rock.
    # every open corridor piece is one hall room (a room may have rects apart): the plan's
    # corridors, its passages and its offcuts, not a scatter of hall rooms
    merged = []
    hall_sqs = set()
    for name, sqs, walled in plan.rooms:
        if name == "hall" and not walled:
            hall_sqs |= sqs
        else:
            merged.append((name, sqs, walled))
    if hall_sqs:
        merged.append(("hall", hall_sqs, False))
    made = []
    for name, sqs, walled in merged:
        if not sqs:
            continue
        bare = {c for c in sqs if not level.has_floor(*c)}
        if bare and not walled and len(bare) < len(sqs):
            made.append((name, sqs - bare))
            made.append((name, bare))
        else:
            made.append((name, sqs))
    return made, len(plan.furniture)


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
    dx, dy, rad = DOWNTOWN
    if (gx0 + gx1) / 2 - dx < rad and abs((gx0 + gx1) / 2 - dx) < rad and abs((gy0 + gy1) / 2 - dy) < rad:
        return weighted((("offices", 6), ("department", 2), ("bigbox", 1)), seed), None, "downtown", seed
    return weighted(WEIGHTS, seed), None, "pick", seed


MAZE_MIN_ROOMS = 12        # a level this busy is checked for a maze (tools/building_sanity.py)
RESIDENTIAL = ("bedroom", "kidsbedroom", "livingroom", "kitchen", "bathroom", "laundry", "closet",
               "diningroom", "motelroom")


def room_sequence(area: collections.Counter, seed: int) -> tuple:
    """The rooms of a maze level, in the proportions it had, for its corridors."""
    import big_building_plans as bp
    skip = ("hall", "corridor", "hallway", "empty", "elevator", "lobby")
    pairs = [(n, a) for n, a in sorted(area.items()) if not n.startswith(skip) and not n.startswith("sgf_")]
    total = sum(a for _n, a in pairs) or 1
    seq = []
    for n, a in sorted(pairs, key=lambda x: (-x[1], x[0])):
        k = round(14 * a / total)
        if k == 0 and a >= 0.03 * total:
            k = 1
        seq += [n] * k
    if not seq:
        return ("office", "bathroom")
    out = []
    dice = bp.Dice(seed)
    pool = list(seq)
    while pool:                                # interleaved: not all the bathrooms in a row
        i = dice.between(0, len(pool) - 1, "seq", len(out))
        out.append(pool.pop(i))
    if any(n in RESIDENTIAL for n in out) and "bathroom" not in out:
        out.append("bathroom")
    return tuple(out)


def level_of(header, b, z):
    rooms = header["rooms"]
    return [i for i in header["buildings"][b] if i < len(rooms) and rooms[i]["z"] == z]


def plan_cell(job):
    """Phase 1 (read only): every level of every building this cell's header holds:
    honeycombs and mazes rebuilt, strip rooms shared out, cut-off rooms given a door.
    Square changes go to a shard file per destination cell; the new rooms come back."""
    import building_sanity as bs
    import building_surgery as surgery
    folder, stem, shard_dir, osm = job
    folder = Path(folder)
    header = p.read_header(folder / f"{stem}.lotheader")
    ox, oy = (int(v) for v in stem.split("_"))
    props = tile_props()
    packs = Packs(folder)
    rooms = header["rooms"]
    replace, added, report = set(), collections.defaultdict(list), []
    touched_levels = []          # (level, owner, names, get, below) for the final door pass
    stats = collections.Counter()
    honey = {(b, z): (rids, area) for b, z, rids, area in candidates(header)}
    for b, ids in enumerate(header["buildings"]):
        zs = sorted({rooms[i]["z"] for i in ids if i < len(rooms)})
        for z in zs:
            rids = level_of(header, b, z)
            owner = {}
            for i in rids:
                for c in cells_of(rooms[i]["rects"]):
                    owner[c] = i
            touched = {packs.where(ox, oy, x, y)[:2] for x, y in owner}
            packs.keep = max(packs.keep, len(touched) + 1)     # never evict a pack this building needs
            if any(packs.cell(*c) is None for c in touched):
                stats["skipped: a neighbour cell is missing"] += 1
                continue
            foot = {c for c in owner if packs.get(ox, oy, c[0], c[1], z)}
            if len(foot) < 12:
                continue
            names_all = [rooms[i]["name"] for i in rids]
            # Dug levels (Springfield's own cave floor: the Springfield Underground, the
            # cheese caves) belong to the underground tools.
            cave = sum(1 for c in foot if (packs.get(ox, oy, c[0], c[1], z) or [""])[0].startswith(CAVE_FLOORS))
            dug = cave > 0.3 * len(foot)
            if any(n.startswith("sgf_") for n in names_all) or (dug and not ((b, z) in honey and len(foot) >= MIN_AREA)):
                continue
            area = collections.Counter()
            for i in rids:
                area[rooms[i]["name"]] += sum(w * h for _x, _y, w, h in rooms[i]["rects"])

            def get(x, y, z=z):
                return packs.get(ox, oy, x, y, z) or []

            def below(x, y, z=z):
                return packs.get(ox, oy, x, y, z - 1) or []
            names = {i: rooms[i]["name"] for i in rids}
            found = None
            purpose = None
            if (b, z) in honey and len(foot) >= MIN_AREA:
                purpose, hall_name, why, seed = choose(ox, oy, z, foot, area, osm)
                spec = None
                if dug:
                    # a honeycomb dug into the rock (the Springfield Underground): the mine's
                    # tenant bays; its cave floor, rubble and work lamps stay as they are
                    purpose, hall_name, why = "mine", None, "dug honeycomb"
            elif len(rids) >= MAZE_MIN_ROOMS and len(foot) >= MIN_AREA:
                found = bs.check_level(get, foot, owner, names, props, below)
                kinds = {k for k, _d in found}
                total_a = sum(area.values()) or 1
                store_share = sum(a for n, a in area.items() if n in STORE_LIKE) / total_a
                retail_share = sum(a for n, a in area.items() if n.endswith(RETAIL_ENDS) or n in RETAIL) / total_a
                hall_pieces = [a for n, a in area.items() if n.startswith(bs.HALLS)]
                hall_rooms = [sum(w * h for _x, _y, w, h in rooms[i]["rects"]) for i in rids
                              if rooms[i]["name"].startswith(bs.HALLS)]
                planned = (hall_rooms and max(hall_rooms) >= 0.8 * sum(hall_rooms)
                           and sum(hall_rooms) >= 0.12 * total_a)
                if not kinds & {"maze", "patchwork"} or any(n.startswith(bs.HAND_BUILT) for n in names_all):
                    pass
                elif planned:
                    stats["skipped: already a corridor plan"] += 1
                elif store_share >= MIN_STORE_SHARE:
                    # a warehouse KnoxMap cut up: racking and a front office, as the honeycombs get
                    purpose, hall_name, why, seed = choose(ox, oy, z, foot, area, osm)
                    spec = None
                    why = "maze warehouse" if "maze" in kinds else "patchwork warehouse"
                elif retail_share >= 0.4:
                    stats["skipped: shops (big sales floors, not a maze of rooms)"] += 1
                else:
                    seed = seed_for("sgf-maze", ox, oy, b, z)
                    church = area.get("church", 0) >= 0.3 * sum(area.values())
                    purpose = "church" if church else "rooms"
                    spec = dict(PURPOSES[purpose])
                    if not church:
                        spec["seq"] = room_sequence(area, seed)
                    hall_name, why = None, ("maze" if "maze" in kinds else "patchwork")
            level = Level(packs, ox, oy, z, foot, props)
            if purpose:
                landings = {c for c in foot if any(kind_of(t, props) == "stairs" for t in below(*c))}
                landings = {(x + a, y + d) for x, y in landings for a in (-1, 0, 1) for d in (-1, 0, 1)}

                def count():
                    return sum(1 for c in foot for t in level.tiles(*c) if "container" in props.get(t, {}))
                before = count()
                made, pieces = rebuild_level(level, purpose, seed, hall_name, spec, landings & foot)
                own2, nm2 = {}, {}
                for k2, (name2, sqs2) in enumerate(made):
                    nm2[k2] = name2
                    for c2 in sqs2:
                        own2[c2] = k2
                touched_levels.append((level, own2, nm2, get, below, foot))
                after = count()
                replace.update(rids)
                for name, sqs in made:
                    added[b].append({"name": name, "z": z, "rects": rects_from(sqs), "objects": []})
                stats["levels rebuilt"] += 1
                stats[f"purpose {purpose}"] += 1
                stats["rooms before"] += len(rids)
                stats["rooms after"] += len(made)
                stats["squares"] += len(foot)
                stats["containers before"] += before
                stats["containers after"] += after
                report.append(dict(cell=stem, building=b, z=z, purpose=purpose, why=why, squares=len(foot),
                                   rooms=[len(rids), len(made)], containers=[before, after],
                                   removed=dict(level.removed)))
                continue
            # the small repairs
            if found is None:
                found = bs.check_level(get, foot, owner, names, props, below)
            kinds = {k for k, _d in found}
            if not kinds & {"aspect", "unreachable", "doorless"}:
                continue
            changed = {}
            snap, owner_snap = dict(packs.changed), dict(owner)
            if "aspect" in kinds:
                changed = surgery.merge_strips(level, owner, names)
            doors = surgery.open_doors(level, owner, names, below) if (changed or kinds & {"unreachable",
                                                                                           "doorless"}) else 0

            def shut(fs):
                return sum(1 for k, _d in fs if k in ("doorless", "unreachable"))
            if changed and shut(bs.check_level(get, foot, owner, names, props, below)) > shut(found):
                # sharing the strip out shut a room in (it was the way in): leave the strip, doors only
                packs.changed = snap
                owner.clear()
                owner.update(owner_snap)
                changed = {}
                stats["strip merges undone (they shut rooms in)"] += 1
                doors = surgery.open_doors(level, owner, names, below) if kinds & {"unreachable",
                                                                                   "doorless"} else 0
            if not changed and not doors:
                continue
            if len(rids) >= MAZE_MIN_ROOMS and len(foot) >= MIN_AREA and any(
                    k == "maze" for k, _d in bs.check_level(get, foot, owner, names, props, below)):
                # the doors join up a maze that was only cut off before: rebuild it too
                seed = seed_for("sgf-maze", ox, oy, b, z)
                spec = dict(PURPOSES["rooms"], seq=room_sequence(area, seed))
                made, _pieces = rebuild_level(level, "rooms", seed, None, spec)
                replace.update(rids)
                for name, sqs in made:
                    added[b].append({"name": name, "z": z, "rects": rects_from(sqs), "objects": []})
                stats["levels rebuilt"] += 1
                stats["purpose rooms"] += 1
                stats["rooms before"] += len(rids)
                stats["rooms after"] += len(made)
                stats["squares"] += len(foot)
                report.append(dict(cell=stem, building=b, z=z, purpose="rooms", why="maze once joined",
                                   squares=len(foot), rooms=[len(rids), len(made)]))
                continue
            stats["levels repaired"] += 1
            touched_levels.append((level, owner, names, get, below, foot))
            stats["strip rooms shared out"] += sum(1 for _i, sqs in changed.items() if not sqs)
            stats["narrow wings made halls"] += sum(1 for i, sqs in changed.items() if sqs and names[i] == "hall")
            stats["doors put in"] += doors
            for i, sqs in changed.items():
                replace.add(i)
            for i in {owner[c] for c in owner if owner[c] in changed}:
                sqs = {c for c in owner if owner[c] == i}
                if sqs:
                    added[b].append({"name": names[i], "z": z, "rects": rects_from(sqs), "objects": []})
            report.append(dict(cell=stem, building=b, z=z, purpose="repair", why=sorted(kinds),
                               squares=len(foot), rooms=[len(rids), len(rids) - sum(1 for s in changed.values()
                                                                                    if not s)],
                               doors=doors))
    # the final door pass: a later level's or building's edit can shut a room an earlier
    # check passed (shared walls between buildings), so every touched level is checked again
    for level, own, nm, get, below, foot in touched_levels:
        fs = bs.check_level(get, foot, own, nm, props, below)
        if any(k in ("doorless", "unreachable") for k, _d in fs):
            stats["doors put in (final pass)"] += surgery.open_doors(level, own, nm, below)
    if not stats["levels rebuilt"] and not stats["levels repaired"]:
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
    folder, stem, shard_dir, plan, write, backup, preview, unlink = job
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
    if unlink:                      # a new file: a hard-linked copy elsewhere keeps the old one
        for f, b in ((pack, data), (head, hdr)):
            tmp = f.with_name(f.name + ".sgf_tmp")
            tmp.write_bytes(b)
            os.replace(tmp, f)
    else:
        pack.write_bytes(data)      # in place: a test server's copy may be a hard link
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
    ap.add_argument("--unlink", action="store_true",
                    help="write new files instead of in place (a work copy hard-linked to the real map)")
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
                     str(a.preview) if a.preview else None, a.unlink) for t in targets
                    if (a.map / f"{t}.lotheader").is_file()]
            for _stem, _n in run(apply_cell, jobs):
                pass
    if a.report:
        a.report.write_text(json.dumps(sorted(report, key=lambda r: (r["cell"], r["building"], r["z"])),
                                       indent=1), encoding="utf-8")
    verb = "" if a.write else "to be "
    print(f"rebuild_big_buildings: {total['levels rebuilt']} building levels {verb}rebuilt and "
          f"{total['levels repaired']} {verb}repaired from {len(work)} cells' headers "
          f"({len(targets)} packs touched); rebuilt: {total['squares']} squares, rooms {total['rooms before']} -> "
          f"{total['rooms after']}, containers {total['containers before']} -> {total['containers after']}; "
          f"repairs: {total['strip rooms shared out']} strip rooms shared out, {total['narrow wings made halls']} "
          f"narrow wings made halls, {total['doors put in']} doors put in")
    skips = sorted((k, v) for k, v in total.items() if k.startswith("skipped"))
    if skips:
        print("  " + ", ".join(f"{k} {v}" for k, v in skips))
    purposes = sorted(((k[8:], v) for k, v in total.items() if k.startswith("purpose ")), key=lambda kv: -kv[1])
    if purposes:
        print("  " + ", ".join(f"{k} {v}" for k, v in purposes))
    if a.write or a.preview:
        return 0
    return 1 if total["levels rebuilt"] or total["levels repaired"] else 0


if __name__ == "__main__":
    sys.exit(main())
