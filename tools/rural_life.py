"""Make the Springfield countryside look farmed and lived in, July 1993: fields, fences,
livestock, farmyards and roadside life, all from vanilla Build 42 tiles and zone types.

    py -3 -I tools/rural_life.py --write              scan, plan and write SPRINGFIELD_LOTS
    py -3 -I tools/rural_life.py --write --lots DIR   the same on another lots folder (tests)
    py -3 -I tools/rural_life.py --plan               scan and plan only; print the counts
    py -3 -I tools/rural_life.py --check              read the written cells back and check them
    py -3 -I tools/rural_life.py --picture X Y W H    draw world box X,Y,W,H of the lots (and zones)

Runs on the metro lots after the cleanup and the lake resort (BUILD_PLAN.md section 8,
step 11c), so that restamp_city (step 8) has laid the vanilla farmhouses and barns and
clear_orphans (step 11) has run: it would keep fences and props, but this tool's
fields must sit on the final ground. Cells the lake resort wrote are left alone.

What it adds (every tile is a vanilla tile, every zone a vanilla zone type; the
survey that chose them is in the notes at each constant):

* Fields. The open countryside (grass ground with nothing on it, outside every
  TownZone and every mapped non-farm area, clear of roads, yards and water) is cut
  into plots on a fixed world grid (PITCH tiles, split by a hash into one to four
  plots of 96..240 tiles). Each plot gets a use from its hash, weighted toward pasture
  and hay as Greene County was in 1993, and toward crops where the ground is light
  grass (mapped farmland, WorldCover cropland): pasture, hay meadow (round bales),
  row crop (vegetation_farm_01_40..47 in rows over dirt), field crop
  (vegetation_farm_01_32..39 over dirt-grass, full cover, as vanilla's fields), or
  ploughed fallow. Crops keep a two-tile grass headland.
* Fences. Pastures, and some fields, get a wire fence (fencing_01_20 W / 21 N) round
  the plot rectangle, broken where a road, a yard, a building or water is in the way,
  with a double field gate (fixtures_doors_fences_01_122/123 on a N line, 121/120 on a
  W line, the pairs vanilla lays) on the side facing the farm or the road.
* Livestock (B42). A Ranch zone named for a RanchZoneDefinitions entry (cow,
  cowlarge, notchicken, pig, sheep ...) on the pasture nearest each farmstead, with a
  stock tank; a Ranch 'chicken' zone at every chicken coop; a wood-fenced paddock
  (fencing_01_16/17) with a trough and a small herd beside a barn that has no pasture.
* Farmsteads. A farm is a barn (barn, farmstorage, stable, producestorage,
  chickencoop ... rooms, knoxbuild/farms.py and vanilla barns) with the nearest house,
  or a lone house in open country. Each gets: a mailbox at the county road if it has
  none, a 'farm' ParkingStall (pickups and livestock trailers) by the barn, a woodpile,
  a burn barrel, often a garden plot, hay bales, hay on the ground and a trough by the
  barns, sometimes a 'junkyard' stall behind the barn, a Farm zone and a ZombiesType
  Farm zone.
* Roadside. About one farm in nine sells produce at the road: Greene's grocery
  displays, baskets and crates beside the mailbox.
* Towns. Buildings whose rooms name a vanilla zombie type (police, church, school,
  restaurant, bar, gas station ...) get a ZombiesType zone, as vanilla's do; the
  compiled map had none.

Never written: a road, drive, path, curb or rail square, a square in a room or under
a building, water, or any level but the ground. A cell that would need one is refused.

Deterministic: every choice is a hash of world coordinates or ids, never Python's
hash() or a shared random stream, and every plot and farm is a pure function of the
scanned ground within its own box, so the cells can be written in any order, by any
number of processes, and a field or farm crossing a cell edge is the same on both sides.

Idempotent. The first write of a cell copies it to the backup folder; the record
(--state/written.json) holds each written cell's hash. A rerun scans and writes every
cell from its backup, so twice gives the same bytes; a cell changed since this tool
wrote it stops the run (--force to start it from its backup anyway). Zones go into
objects.lua between '-- springfield-rural-life' markers, replaced on every run.

Steps: scan (parallel: read each cell, classify its ground squares, list its buildings,
mailboxes and plot statistics, cache them), plan (one process: plots' uses, farms,
ranches, zones), write (parallel: each cell is edited from its 3x3 neighbourhood of
scans and written by one process), verify (every written cell read back).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402
import zone_block  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "output" / "metro" / "rural_life"
BACKUP = ROOT / "output" / "lot_backups" / "rural_life"
PICTURE = ROOT / "output" / "metro" / "rural_life_plan.png"
RESORT_WRITTEN = ROOT / "output" / "restamp" / "lake_resort_written.json"
CELL = 256
NONE = 0xFFFFFFFF
BEGIN = "  -- springfield-rural-life"
END = "  -- /springfield-rural-life"
VERSION = 1           # bump when a change must invalidate the scan cache

# ---------------------------------------------------------------- square classes

NOSQ, OPEN, LIGHT, TREE, ROAD, BUILT, WATER, FARMED, OBJ, DIRT = range(10)
BASE = 0x0F           # the class bits
EXCL = 0x80           # bit: inside a town TownZone (plus TOWN_MARGIN) or a mapped non-farm area
PUBLIC = 0x40         # bit: a road square on a public road (KnoxMap road hierarchy residential or up)
PUBLIC_CODE = 3       # generator/osm.py ROAD_HIERARCHY_CODES: residential; 2 is service (drives)
CLASS_NAMES = ["none", "open", "light", "tree", "road", "built", "water", "farmed", "obj", "dirt"]

# Rules.txt aliases (KnoxMap vendor/PZMappingTools/config/Rules.txt): darkgrass,
# medgrass, lightgrass, dirt, dirtgrass. Light grass is farmland and cropland
# (generator/rendering/landcover.py) - and also industrial and cemetery ground,
# which the mapped-area mask takes out.
DARK = (16, 21, 22, 23)
MED = (32, 37, 38, 39)
LIGHTG = (48, 53, 54, 55)
DIRT_T = (64, 69, 70, 71)
DIRTGRASS = (80, 85, 86, 87)
NAT = "blends_natural_01_"
OPEN_OVERLAY = ("blends_natural_01", "blends_grassoverlays", "e_newgrass", "vegetation_groundcover",
                "d_plants")
TREE_PREFIX = ("vegetation_trees", "e_", "jumbo_tree", "vegetation_foliage", "vegetation_ornamental",
               "f_bushes", "f_")
ROAD_PREFIX = ("blends_street_01", "floors_exterior_street", "street_curbs", "street_trafficlines",
               "floors_exterior_tilesandstone", "industry_railroad", "d_streetcracks", "overlay_grime_floor")
BUILT_PREFIX = ("walls_", "roofs_", "fixtures_doors", "fixtures_windows", "floors_interior", "floor_carpet",
                "fixtures_stairs", "floors_rugs")
FARMED_PREFIX = ("vegetation_farm", "vegetation_farming")
MAILBOX_TILES = ("street_decoration_01_18", "street_decoration_01_19", "street_decoration_01_20",
                 "street_decoration_01_21")

# ---------------------------------------------------------------- vanilla tiles
# Chosen from the vanilla map (Muldraugh, KY lots) and newtiledefinitions:
# FarmLand zones' plants are vegetation_farm_01_32..39 (full cover over dirt-grass,
# 63% of planted squares) and 40..47 (rows over dirt, every other row); Ranch zones
# hold wire fences fencing_01_20/21, wood rails 16/17, gates fixtures_doors_fences_01
# 120..123, troughs location_farm_accesories_01 and hay vegetation_farm_01_8..23.

CROP_FULL = [f"vegetation_farm_01_{i}" for i in range(32, 40)]
CROP_ROW = [f"vegetation_farm_01_{i}" for i in range(40, 48)]
GARDEN = [f"vegetation_farm_01_{i}" for i in range(0, 6)]
HAY_BALE = ["vegetation_farm_01_8", "vegetation_farm_01_16"]          # 'Single Stacked Hay'
HAY_FLOOR = ["vegetation_farm_01_12", "vegetation_farm_01_13"]        # 'Hay Floor' overlay
WIRE = {"W": "fencing_01_20", "N": "fencing_01_21"}                   # MetalWire field fence
RAIL = {"W": "fencing_01_16", "N": "fencing_01_17"}                   # wood rail, CanAttachAnimal
RAIL_GATE = {"W": "fixtures_doors_fences_01_16", "N": "fixtures_doors_fences_01_17"}
# Double field gate, in the order vanilla lays it: a N line left to right, a W line top to bottom.
GATE = {"N": ("fixtures_doors_fences_01_122", "fixtures_doors_fences_01_123"),
        "W": ("fixtures_doors_fences_01_121", "fixtures_doors_fences_01_120")}
TROUGH_N = ("location_farm_accesories_01_32", "location_farm_accesories_01_33")   # small metal, x then x+1
TROUGH_W = ("location_farm_accesories_01_35", "location_farm_accesories_01_34")   # y then y+1
# 'Huge Metal' trough, a round stock tank: SpriteGridPos (0,0) (1,0) (0,1) (1,1), facing S.
STOCK_TANK = ("location_farm_accesories_01_18", "location_farm_accesories_01_19",
              "location_farm_accesories_01_16", "location_farm_accesories_01_17")
WOODPILE_E = ("camping_01_28", "camping_01_29")      # 'Stack / 5 Log', x then x+1
WOODPILE_S = ("camping_01_33", "camping_01_32")      # y then y+1
BURN_BARREL = "crafted_05_56"
MAILBOX = ("street_decoration_01_18", "street_decoration_01_19")      # Rules.txt 'Mailbox'
STAND_COUNTER = {"S": "location_shop_greenes_01_24", "E": "location_shop_greenes_01_25",
                 "W": "location_shop_greenes_01_26", "N": "location_shop_greenes_01_27"}
STAND_BASKET = {"S": "location_shop_greenes_01_37", "N": "location_shop_greenes_01_37",
                "E": "location_shop_greenes_01_38", "W": "location_shop_greenes_01_38"}
STAND_CRATE = "location_shop_greenes_01_35"

# ---------------------------------------------------------------- plots and uses

PITCH = 240                 # world plot grid block, tiles
PLOT_OFF = (97, 53)         # grid offset, so plot lines do not follow lot cell edges
MIN_SPLIT, MAX_SPLIT = 96, 144
HEADLAND = 2
TOWN_MARGIN = 24
URBAN_HOUSES = 15           # a TownZone holding this many houses is town; KnoxMap's are whole
                            # 300-tile cells, and most rural ones hold one to five farmhouses
ROAD_GAP, BUILT_GAP, WATER_GAP, OBJ_GAP = 3, 12, 2, 2     # field squares keep off these
WORKED_SHARE = 0.45         # of the plot rectangle that must be open field ground
WORKED_MIN = 3000
FENCE_ROAD_GAP, FENCE_BUILT_GAP = 2, 3
USES = ("pasture", "hay", "rowcrop", "fieldcrop", "fallow", "wild")
# 1993 Greene County: beef and dairy country, mostly pasture and hay, some corn, soy, wheat.
USE_WEIGHTS = {"grass": (47, 30, 7, 4, 2, 10), "light": (10, 15, 40, 30, 5, 0)}
FENCED_FIELD_SHARE = 0.4    # crop and hay plots fenced too
BALE_PITCH = (14, 18)

# Ranch types (media/lua/shared/Definitions/animal/RanchZoneDefinitions.lua) with
# their weight here and vanilla's median zone size in Kentucky.
RANCH = {
    "cow": (46, (40, 40)), "cowlarge": (10, (40, 40)), "notchicken": (14, (40, 31)),
    "pig": (10, (24, 27)), "piglarge": (3, (40, 40)), "sheep": (9, (40, 35)),
    "sheeplarge": (3, (36, 40)), "notchickenlarge": (5, (40, 40)),
}
PADDOCK_RANCH = {"pigsmall": 30, "pigonlyone": 10, "sheepsmall": 25, "chickensmall": 35}
RANCH_REACH = 260           # a farm's pasture lies this near
RANCH_SHARE = {"barn": 0.6, "home": 0.15}   # vanilla rural KY: 1.1 Ranch zones per km2

# ---------------------------------------------------------------- farms

FARM_ROOMS = {"barn", "farmstorage", "stable", "horsebox", "chickencoop", "greenhouse", "producestorage",
              "kennels", "haystorage"}
HOUSE_ROOMS = {"bedroom", "kitchen", "livingroom", "kidsbedroom"}
FARM_LINK = 60              # barns this close are one farm (knoxbuild/farms.py LINK_M)
FARMHOUSE_REACH = 150       # knoxbuild/farms.py FARM_REACH_M
LONE_HOUSE = 100            # a house with at most LONE_NEAR others within this is a homestead
LONE_NEAR = 2
FARM_R = 110                # every farm item lies within this of the farm's anchor
YARD = 14                   # no field fence within this of a farm's buildings
STAND_EVERY = 9
MAIL_MIN = 12               # a new mailbox stands at least this far from the farmhouse
JUNK_SHARE = 0.25
GARDEN_SHARE = 0.5
BARREL_SHARE = 0.6

# ---------------------------------------------------------------- zombie types by room
# From the vanilla map: the share of each room's rooms that lie in a ZombiesType zone
# of that name (rooms seen at least 8 times, in-zone share >= 0.5). Offices are only
# given to buildings that are mostly offices and hold no bedroom.
ROOM_ZTYPE = {
    "prisoncells": "Prison", "policeoffice": "Police", "policelocker": "Police",
    "policegunstorage": "Police", "policestorage": "Police",
    "church": "Church", "officechurch": "Church",
    "elementaryclassroom": "School", "secondaryclassroom": "School", "elementaryhall": "School",
    "schoolgymstorage": "School", "classroom": "School", "schoolstorage": "School", "schoollab": "School",
    "universityclassroom": "University", "universityoffice": "University",
    "medclinic": "Doctor", "medicaloffice": "Doctor", "medical": "Doctor", "clinic": "Doctor",
    "pharmacy": "Pharmacist", "pharmacystorage": "Pharmacist",
    "bar": "Bar", "barstorage": "Bar", "mechanic": "CarRepair",
    "gas2go": "Gas2Go", "gasstore": "Gas2Go", "gasstorage": "Gas2Go", "fossoil": "Fossoil",
    "spiffoskitchen": "Spiffo", "spiffo_dining": "Spiffo", "spiffosstorage": "Spiffo",
    "pizzawhirled": "PizzaWhirled", "pizzakitchen": "PizzaWhirled",
    "jayschicken_dining": "Jays", "jayschicken_kitchen": "Jays",
    "bank": "Bank", "bankstorage": "Bank", "gardenstore": "FarmingStore",
    "firestorage": "FireDept", "firegarage": "FireDept", "armytent": "Army", "armystorage": "Army",
    "construction": "ConstructionSite", "warehouse": "Factory", "factorystorage": "Factory",
    "gigamart": "Gigamart", "diner": "Dinner", "dinerkitchen": "Dinner", "burgerdining": "Dinner",
    "restaurantkitchen": "Restaurant", "restaurantdining": "Restaurant", "restaurant": "Restaurant",
    "chinesekitchen": "Restaurant",
}
OFFICE_ROOMS = {"office", "officestorage", "meetingroom", "breakroom"}
ZTYPE_MARGIN = 2
AREA_EXCLUDE = {"residential", "commercial", "industrial", "military", "schoolyard", "hospital_grounds",
                "worship_grounds", "cemetery", "parking", "sports", "park", "playground"}


# ---------------------------------------------------------------- hashing

M64 = (1 << 64) - 1


def mix(*vals: int) -> int:
    """splitmix64 over the values: the same on every machine and run."""
    h = 0x9E3779B97F4A7C15
    for v in vals:
        h = (h ^ (int(v) & M64)) & M64
        h = (h + 0x9E3779B97F4A7C15) & M64
        z = h
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
        h = z ^ (z >> 31)
    return h


def frac(*vals: int) -> float:
    return (mix(*vals) >> 11) / float(1 << 53)


def pick(weights: dict, *vals: int):
    keys = sorted(weights)
    total = sum(weights[k] for k in keys)
    r = frac(*vals) * total
    for k in keys:
        r -= weights[k]
        if r < 0:
            return k
    return keys[-1]


def mix_grid(xs: np.ndarray, ys: np.ndarray, salt: int) -> np.ndarray:
    """A vectorised per-square hash in [0, 1) (numpy uint64 arithmetic)."""
    with np.errstate(over="ignore"):
        z = (xs.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)) ^ (ys.astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F))
        z ^= np.uint64(salt & M64)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        z = z ^ (z >> np.uint64(31))
    return (z >> np.uint64(11)).astype(np.float64) / float(1 << 53)


# ---------------------------------------------------------------- plot grid

def block_plots(bi: int, bj: int) -> list[tuple[tuple[int, int, int], tuple[int, int, int, int]]]:
    """The plots of grid block (bi, bj): [(id, (x0, y0, x1, y1))], world tiles, x1/y1 exclusive."""
    x0, y0 = PLOT_OFF[0] + bi * PITCH, PLOT_OFF[1] + bj * PITCH
    x1, y1 = x0 + PITCH, y0 + PITCH
    mode = mix(bi, bj, 1) % 8
    s = MIN_SPLIT + mix(bi, bj, 2) % (MAX_SPLIT - MIN_SPLIT + 1)
    t = MIN_SPLIT + mix(bi, bj, 3) % (MAX_SPLIT - MIN_SPLIT + 1)
    if mode < 2:
        rects = [(x0, y0, x1, y1)]
    elif mode < 4:
        rects = [(x0, y0, x0 + s, y1), (x0 + s, y0, x1, y1)]
    elif mode < 6:
        rects = [(x0, y0, x1, y0 + t), (x0, y0 + t, x1, y1)]
    else:
        rects = [(x0, y0, x0 + s, y0 + t), (x0 + s, y0, x1, y0 + t),
                 (x0, y0 + t, x0 + s, y1), (x0 + s, y0 + t, x1, y1)]
    return [((bi, bj, k), r) for k, r in enumerate(rects)]


def plots_in(x0: int, y0: int, x1: int, y1: int) -> list:
    """Every plot overlapping the world box [x0, x1) x [y0, y1)."""
    out = []
    bi0 = (x0 - PLOT_OFF[0]) // PITCH
    bi1 = (x1 - 1 - PLOT_OFF[0]) // PITCH
    bj0 = (y0 - PLOT_OFF[1]) // PITCH
    bj1 = (y1 - 1 - PLOT_OFF[1]) // PITCH
    for bi in range(bi0, bi1 + 1):
        for bj in range(bj0, bj1 + 1):
            for pid, (a, b, c, d) in block_plots(bi, bj):
                if a < x1 and c > x0 and b < y1 and d > y0:
                    out.append((pid, (a, b, c, d)))
    return out


def pid_key(pid) -> str:
    return f"{pid[0]},{pid[1]},{pid[2]}"


def key_pid(key: str) -> tuple[int, int, int]:
    a, b, c = key.split(",")
    return int(a), int(b), int(c)


def plot_rect(pid) -> tuple[int, int, int, int]:
    for q, r in block_plots(pid[0], pid[1]):
        if q == tuple(pid):
            return r
    raise KeyError(pid)


def choose_use(pid, light_share: float) -> str:
    w = USE_WEIGHTS["light" if light_share >= 0.5 else "grass"]
    return pick(dict(zip(USES, w)), *pid, 11)


# ---------------------------------------------------------------- lots I/O

def cell_names(ck) -> tuple[str, str]:
    return f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"


def cell_sha(folder: Path, ck) -> str | None:
    hn, pn = cell_names(ck)
    if not (folder / hn).exists() or not (folder / pn).exists():
        return None
    d = hashlib.sha256()
    for n in (hn, pn):
        d.update((folder / n).read_bytes())
    return d.hexdigest()


def list_cells(folder: Path) -> list[tuple[int, int]]:
    out = []
    for hp in folder.glob("*.lotheader"):
        m = re.fullmatch(r"(-?\d+)_(-?\d+)", hp.stem)
        if m and (folder / f"world_{hp.stem}.lotpack").exists():
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(out)


def read_cell(folder: Path, ck):
    hn, pn = cell_names(ck)
    h = p.read_header(Path(folder) / hn)
    sq = p.read_pack(Path(folder) / pn, h["lo"], h["hi"])
    version = sq.pop("__version__")
    return h, sq, version


def backup_first_touch(folder: Path, backup_dir: Path, ck) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    for name in cell_names(ck):
        target = backup_dir / name
        if target.exists() or not (folder / name).exists():
            continue
        tmp = target.with_name(target.name + ".part")
        shutil.copy2(folder / name, tmp)
        tmp.replace(target)


# ---------------------------------------------------------------- classification

def name_kind(name: str) -> int:
    """What one tile name says about its square, before rooms and levels."""
    if name.startswith("blends_natural_02"):
        return WATER
    if name.startswith(ROAD_PREFIX):
        return ROAD
    if name.startswith(BUILT_PREFIX):
        return BUILT
    if name.startswith(FARMED_PREFIX):
        return FARMED
    if name.startswith(OPEN_OVERLAY):
        return OPEN
    if name.startswith(TREE_PREFIX):
        return TREE
    return OBJ


def floor_kind(name: str) -> int:
    if name.startswith(NAT):
        try:
            i = int(name[len(NAT):])
        except ValueError:
            return OBJ
        if i in LIGHTG:
            return LIGHT
        if i in DARK or i in MED or 40 <= i < 48 or 24 <= i < 32 or 56 <= i < 64:
            return OPEN
        if i in DIRT_T or i in DIRTGRASS:
            return DIRT
        return OBJ
    return name_kind(name)


def classify(h: dict, sq: dict) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """The cell's ground squares as classes ([y, x]) and its mailbox squares (cell tiles)."""
    names = h["names"]
    kinds = [name_kind(n) for n in names]
    floors = [floor_kind(n) for n in names]
    mail = {i for i, n in enumerate(names) if n in MAILBOX_TILES}
    cls = np.zeros((CELL, CELL), np.uint8)
    above = set()
    for (x, y, z), v in sq.items():
        if z != 0 and len(v) > 1:
            above.add((x, y))
    boxes = []
    for (x, y, z), v in sq.items():
        if z != 0 or len(v) < 2:
            continue
        if v[0] != NONE or (x, y) in above:
            cls[y, x] = BUILT
            continue
        ids = v[1:]
        c = floors[ids[0]] if ids[0] < len(names) else OBJ
        for i in ids[1:]:
            if i >= len(names):
                continue
            if i in mail:
                boxes.append((x, y))
            k = kinds[i]
            if RANK[k] > RANK[c]:
                c = k
        cls[y, x] = c
    return cls, boxes


# Which of a square's tiles decides its class: the strongest.
RANK = {NOSQ: 0, OPEN: 1, LIGHT: 2, DIRT: 3, TREE: 4, OBJ: 5, FARMED: 6, WATER: 7, ROAD: 8, BUILT: 9}


def grow(mask: np.ndarray, r: int) -> np.ndarray:
    """Squares within r (Chebyshev) of a True square."""
    if r <= 0:
        return mask.copy()
    from scipy.ndimage import maximum_filter
    return maximum_filter(mask.astype(np.uint8), size=2 * r + 1, mode="constant", cval=0).astype(bool)


def field_mask(cls: np.ndarray) -> np.ndarray:
    """Open field ground: grass with nothing on it, off town, roads, yards and water."""
    base = cls & BASE
    ok = ((base == OPEN) | (base == LIGHT)) & ((cls & EXCL) == 0)
    ok &= ~grow((base == ROAD), ROAD_GAP)
    ok &= ~grow(base == BUILT, BUILT_GAP)
    ok &= ~grow(base == WATER, WATER_GAP)
    ok &= ~grow((base == OBJ) | (base == FARMED), OBJ_GAP)
    return ok


def fence_ok(cls: np.ndarray) -> np.ndarray:
    base = cls & BASE
    ok = ((base == OPEN) | (base == LIGHT) | (base == TREE) | (base == DIRT)) & ((cls & EXCL) == 0)
    ok &= ~grow(base == ROAD, FENCE_ROAD_GAP)
    ok &= ~grow(base == BUILT, FENCE_BUILT_GAP)
    ok &= ~grow(base == WATER, 1)
    return ok


def yard_ok(cls: np.ndarray) -> np.ndarray:
    """Where a farm prop may stand: bare grass or dirt, a square off any road and building."""
    base = cls & BASE
    ok = (base == OPEN) | (base == LIGHT) | (base == DIRT)
    ok &= ~grow(base == ROAD, 1)
    ok &= ~grow(base == BUILT, 1)
    ok &= ~grow(base == WATER, 1)
    return ok


def verge_ok(cls: np.ndarray) -> np.ndarray:
    """Where a mailbox or a roadside stand may stand: natural ground beside the road."""
    base = cls & BASE
    ok = (base == OPEN) | (base == LIGHT) | (base == DIRT) | (base == TREE)
    ok &= ~grow(base == BUILT, 1)
    ok &= ~grow(base == WATER, 1)
    return ok


# ---------------------------------------------------------------- exclusion masks

def load_objects_zones(objects: Path) -> dict:
    """TownZone and existing ZombiesType rectangles of objects.lua (our own block left out)."""
    out = {"TownZone": [], "ZombiesType": []}
    if not objects.exists():
        return out
    text = objects.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"\n  -- springfield-rural-life\n.*?\n  -- /springfield-rural-life", "", text, flags=re.S)
    for kind, x, y, w, h in re.findall(
            r'type = "(TownZone|ZombiesType)", x = (-?\d+), y = (-?\d+), z = 0, width = (\d+), height = (\d+)', text):
        out[kind].append((int(x), int(y), int(w), int(h)))
    return out


def load_areas(project: Path | None) -> list[list[tuple[float, float]]]:
    """Mapped non-farm areas (KnoxMap <map>_areas.geojson, lat/lon) as world-tile rings."""
    if project is None:
        return []
    path = Path(project) / f"{Path(project).name}_areas.geojson"
    if not path.exists() or not lots_target.is_metro():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    region = lots_target.metro()
    rings = []
    for f in data.get("features", []):
        props = f.get("properties") or {}
        if props.get("category") not in AREA_EXCLUDE:
            continue
        g = f.get("geometry") or {}
        polys = g.get("coordinates") or []
        if g.get("type") == "Polygon":
            polys = [polys]
        for poly in polys:
            if not poly or len(poly[0]) < 3:
                continue
            lon = np.array([q[0] for q in poly[0]], float)
            lat = np.array([q[1] for q in poly[0]], float)
            xs, ys = region.latlon_to_world(lat, lon)
            rings.append(list(zip(np.atleast_1d(xs).tolist(), np.atleast_1d(ys).tolist())))
    return rings


def excl_mask(ck, towns: list, rings: list) -> np.ndarray:
    from PIL import Image, ImageDraw
    bx, by = ck[0] * CELL, ck[1] * CELL
    img = Image.new("L", (CELL, CELL), 0)
    d = ImageDraw.Draw(img)
    for x, y, w, h in towns:
        d.rectangle([x - TOWN_MARGIN - bx, y - TOWN_MARGIN - by,
                     x + w + TOWN_MARGIN - 1 - bx, y + h + TOWN_MARGIN - 1 - by], fill=1)
    for ring in rings:
        d.polygon([(a - bx, b - by) for a, b in ring], fill=1, outline=1)
    return np.array(img, dtype=bool)


def index_boxes(items: list, key) -> dict:
    """{cell: [item]} for every cell an item's world box (x0, y0, x1, y1) touches."""
    out = defaultdict(list)
    for it in items:
        x0, y0, x1, y1 = key(it)
        for cx in range(int(x0) // CELL, int(x1) // CELL + 1):
            for cy in range(int(y0) // CELL, int(y1) // CELL + 1):
                out[(cx, cy)].append(it)
    return out


# ---------------------------------------------------------------- scan (phase A, per cell)

def scan_path(state: Path, ck) -> Path:
    return state / "scan" / f"{ck[0]}_{ck[1]}.npz"


def source_stamp(src: Path, ck) -> list:
    out = []
    for n in cell_names(ck):
        st = (Path(src) / n).stat()
        out.append([st.st_size, st.st_mtime_ns])
    return out


def scan_cell(job: dict) -> dict:
    """Read one cell, classify it, cache the classes, return its features."""
    ck = tuple(job["ck"])
    src = Path(job["src"])
    out = Path(job["out"])
    stamp = source_stamp(src, ck)
    if out.exists() and not job.get("fresh"):
        try:
            with np.load(out, allow_pickle=False) as z:
                meta = json.loads(str(z["meta"]))
                if meta.get("stamp") == stamp and meta.get("version") == VERSION and meta.get("excl") == job["excl_key"]:
                    return meta["features"]
        except Exception:  # noqa: BLE001 - a broken cache is scanned again
            pass
    h, sq, _ = read_cell(src, ck)
    cls, boxes = classify(h, sq)
    ex = excl_mask(ck, job["towns"], job["rings"])
    cls[ex] |= EXCL
    if job.get("hier"):
        ox, oy = job["origin"]
        hier = read_bmp8(Path(job["hier"]), ck[0] * CELL - ox - 1, ck[1] * CELL - oy - 1, CELL + 2, CELL + 2)
        near = grow(hier >= PUBLIC_CODE, 1)[1:-1, 1:-1]
        cls[(cls == ROAD) & near] |= PUBLIC
    bx, by = ck[0] * CELL, ck[1] * CELL
    # buildings, by the header's records
    buildings = []
    for bi, ids in enumerate(h["buildings"]):
        rooms = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
        if not rooms:
            continue
        names = sorted({r["name"] for r in rooms})
        sqs = set()
        area = Counter()
        for r in rooms:
            if r["z"] != 0:
                continue
            for a, b, w, hh in r["rects"]:
                for i in range(w):
                    for j in range(hh):
                        sqs.add((a + i, b + j))
                area[r["name"]] += w * hh
        if not sqs:
            continue
        xs = [q[0] for q in sqs]
        ys = [q[1] for q in sqs]
        buildings.append({"cell": list(ck), "bi": bi, "names": names, "area": dict(area),
                          "box": [bx + min(xs), by + min(ys), bx + max(xs) + 1, by + max(ys) + 1],
                          "n": len(sqs)})
    # plot statistics over this cell's own squares
    fm = field_mask(cls)
    base = cls & BASE
    plots = {}
    for pid, (x0, y0, x1, y1) in plots_in(bx, by, bx + CELL, by + CELL):
        a0, b0 = max(x0, bx) - bx, max(y0, by) - by
        a1, b1 = min(x1, bx + CELL) - bx, min(y1, by + CELL) - by
        sub = fm[b0:b1, a0:a1]
        n = int(sub.sum())
        if not n:
            continue
        light = int((sub & (base[b0:b1, a0:a1] == LIGHT)).sum())
        jj, ii = np.nonzero(sub)
        plots[pid_key(pid)] = [n, light, bx + a0 + int(ii.min()), by + b0 + int(jj.min()),
                               bx + a0 + int(ii.max()) + 1, by + b0 + int(jj.max()) + 1]
    features = {"cell": list(ck), "buildings": buildings, "mail": [[bx + x, by + y] for x, y in boxes],
                "plots": plots, "classes": {CLASS_NAMES[k]: int(v) for k, v in
                                            zip(*np.unique(base, return_counts=True))}}
    meta = {"stamp": stamp, "version": VERSION, "excl": job["excl_key"], "features": features}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.npz")
    np.savez_compressed(tmp, cls=cls, meta=np.array(json.dumps(meta)))
    tmp.replace(out)
    return features


def read_bmp8(path: Path, x0: int, y0: int, w: int, h: int) -> np.ndarray:
    """A window of an 8-bit bottom-up BMP as (h, w) values; outside the picture is 0."""
    import struct
    out = np.zeros((h, w), np.uint8)
    with open(path, "rb") as f:
        head = f.read(64)
        off = struct.unpack_from("<I", head, 10)[0]
        W, H = struct.unpack_from("<ii", head, 18)
        if struct.unpack_from("<H", head, 28)[0] != 8:
            raise SystemExit(f"{path}: expected an 8-bit bitmap")
        stride = (W + 3) & ~3
        a0, a1 = max(0, x0), min(W, x0 + w)
        if a0 >= a1:
            return out
        for y in range(max(0, y0), min(H, y0 + h)):
            f.seek(off + (H - 1 - y) * stride + a0)
            out[y - y0, a0 - x0:a1 - x0] = np.frombuffer(f.read(a1 - a0), np.uint8)
    return out


def load_cls(state: Path, ck) -> np.ndarray | None:
    path = scan_path(state, ck)
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as z:
        return z["cls"]


# ---------------------------------------------------------------- plan (phase B, one process)

def merge_buildings(buildings: list) -> list:
    """Records of one building split by cell edges joined: same kind, touching boxes."""
    def kind(b):
        names = set(b["names"])
        if names & FARM_ROOMS and not names & HOUSE_ROOMS:
            return "farm"
        if names & HOUSE_ROOMS:
            return "house"
        return "other"

    groups = defaultdict(list)
    for b in buildings:
        b["kind"] = kind(b)
        groups[b["kind"]].append(b)
    out = []
    for k, items in groups.items():
        parent = list(range(len(items)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        cells = defaultdict(list)
        for i, b in enumerate(items):
            cells[tuple(b["cell"])].append(i)
        for i, b in enumerate(items):
            x0, y0, x1, y1 = b["box"]
            cx, cy = b["cell"]
            for nb in ((cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1), (cx - 1, cy + 1)):
                for j in cells.get(nb, []):
                    c = items[j]["box"]
                    if c[0] <= x1 and c[2] >= x0 and c[1] <= y1 and c[3] >= y0:
                        parent[find(i)] = find(j)
        joined = defaultdict(list)
        for i in range(len(items)):
            joined[find(i)].append(items[i])
        for parts in joined.values():
            box = [min(q["box"][0] for q in parts), min(q["box"][1] for q in parts),
                   max(q["box"][2] for q in parts), max(q["box"][3] for q in parts)]
            area = Counter()
            for q in parts:
                area.update(q["area"])
            out.append({"kind": k, "names": sorted({n for q in parts for n in q["names"]}),
                        "area": dict(area), "box": box, "n": sum(q["n"] for q in parts),
                        "parts": [[q["cell"][0], q["cell"][1], q["bi"]] for q in parts]})
    out.sort(key=lambda b: (b["box"][1], b["box"][0], b["kind"]))
    return out


def centre(box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def in_rects(x: float, y: float, rects: list, margin: int = 0) -> bool:
    return any(a - margin <= x < a + w + margin and b - margin <= y < b + h + margin for a, b, w, h in rects)


def find_farms(buildings: list, towns: list) -> list:
    """Barn clusters with their farmhouse, and lone houses in open country."""
    # A barn is a farm wherever it stands (KnoxMap's TownZones are whole 300-tile cells and
    # take in the farms at a village's edge); a lone house is a homestead only in open country.
    barns = [b for b in buildings if b["kind"] == "farm"]
    houses = [b for b in buildings if b["kind"] == "house" and b["n"] <= 400]
    # barns within FARM_LINK of each other are one farm
    parent = list(range(len(barns)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def gap(a, b):
        dx = max(0, max(a[0], b[0]) - min(a[2], b[2]))
        dy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
        return math.hypot(dx, dy)

    grid = defaultdict(list)
    for i, b in enumerate(barns):
        cx, cy = centre(b["box"])
        grid[(int(cx) // FARM_LINK, int(cy) // FARM_LINK)].append(i)
    for i, b in enumerate(barns):
        cx, cy = centre(b["box"])
        gx, gy = int(cx) // FARM_LINK, int(cy) // FARM_LINK
        for dx in (-1, 0, 1, 2):
            for dy in (-1, 0, 1, 2):
                for j in grid.get((gx + dx, gy + dy), []):
                    if j > i and gap(b["box"], barns[j]["box"]) <= FARM_LINK:
                        parent[find(i)] = find(j)
    clusters = defaultdict(list)
    for i in range(len(barns)):
        clusters[find(i)].append(barns[i])
    hgrid = defaultdict(list)
    for i, hs in enumerate(houses):
        cx, cy = centre(hs["box"])
        hgrid[(int(cx) // FARMHOUSE_REACH, int(cy) // FARMHOUSE_REACH)].append(i)
    used = set()
    farms = []
    for parts in sorted(clusters.values(), key=lambda q: (min(b["box"][1] for b in q), min(b["box"][0] for b in q))):
        mx = sum(centre(b["box"])[0] for b in parts) / len(parts)
        my = sum(centre(b["box"])[1] for b in parts) / len(parts)
        best, bd = None, FARMHOUSE_REACH
        gx, gy = int(mx) // FARMHOUSE_REACH, int(my) // FARMHOUSE_REACH
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in hgrid.get((gx + dx, gy + dy), []):
                    if i in used:
                        continue
                    hx, hy = centre(houses[i]["box"])
                    d = math.hypot(hx - mx, hy - my)
                    if d < bd or (d == bd and best is not None and i < best):
                        best, bd = i, d
        house = None
        if best is not None:
            used.add(best)
            house = houses[best]
        farms.append({"kind": "barn", "house": house["box"] if house else None,
                      "barns": [b["box"] for b in parts],
                      "coops": [b["box"] for b in parts if "chickencoop" in b["names"]]})
    # homesteads: a lone house in open country
    for i, hs in enumerate(houses):
        if i in used:
            continue
        cx, cy = centre(hs["box"])
        if in_rects(cx, cy, towns, TOWN_MARGIN):
            continue
        gx, gy = int(cx) // FARMHOUSE_REACH, int(cy) // FARMHOUSE_REACH
        near = 0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in hgrid.get((gx + dx, gy + dy), []):
                    if j != i and math.hypot(*(np.subtract(centre(houses[j]["box"]), (cx, cy)))) < LONE_HOUSE:
                        near += 1
        if near <= LONE_NEAR:
            farms.append({"kind": "home", "house": hs["box"], "barns": [], "coops": []})
    for f in farms:
        boxes = ([f["house"]] if f["house"] else []) + f["barns"]
        ax, ay = centre(f["house"]) if f["house"] else centre(f["barns"][0])
        f["anchor"] = [int(ax), int(ay)]
        f["id"] = f"{int(ax)},{int(ay)}"
        f["box"] = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                    max(b[3] for b in boxes)]
    farms.sort(key=lambda f: (f["anchor"][1], f["anchor"][0]))
    return farms


def ztype_of(b: dict) -> str | None:
    area = b["area"]
    total = sum(area.values()) or 1
    votes = Counter()
    for name, a in area.items():
        z = ROOM_ZTYPE.get(name)
        if z:
            votes[z] += a
    if votes:
        z, a = votes.most_common(1)[0]
        if a >= 0.25 * total or z in ("Church", "Police", "Prison", "Bank", "Bar"):
            return z
    if not set(b["names"]) & HOUSE_ROOMS:
        office = sum(a for n, a in area.items() if n in OFFICE_ROOMS)
        if office >= 0.5 * total:
            return "Offices"
    return None


def make_plan(features: list, zones_in: dict, skip_cells: set) -> dict:
    towns = zones_in.get("Urban", zones_in["TownZone"])
    # plots: aggregate the cells' statistics
    agg = {}
    for f in features:
        for key, (n, light, x0, y0, x1, y1) in f["plots"].items():
            a = agg.get(key)
            if a is None:
                agg[key] = [n, light, x0, y0, x1, y1]
            else:
                a[0] += n
                a[1] += light
                a[2], a[3] = min(a[2], x0), min(a[3], y0)
                a[4], a[5] = max(a[4], x1), max(a[5], y1)
    plots = {}
    skip_boxes = [(cx * CELL, cy * CELL, CELL, CELL) for cx, cy in skip_cells]
    for key in sorted(agg):
        n, light, x0, y0, x1, y1 = agg[key]
        pid = key_pid(key)
        r = plot_rect(pid)
        area = (r[2] - r[0]) * (r[3] - r[1])
        if n < WORKED_MIN or n < WORKED_SHARE * area:
            continue
        if skip_boxes and any(not (r[2] <= a or r[0] >= a + w or r[3] <= b or r[1] >= b + h)
                              for a, b, w, h in skip_boxes):
            continue
        use = choose_use(pid, light / n)
        if use == "wild":
            continue
        fenced = use == "pasture" or frac(*pid, 12) < FENCED_FIELD_SHARE
        plots[key] = {"use": use, "rect": list(r), "field": n, "light": light, "open": [x0, y0, x1, y1],
                      "fenced": fenced, "gate": None, "ranch": None, "farm": None}
    buildings = merge_buildings([b for f in features for b in f["buildings"]])
    farms = find_farms(buildings, towns)
    if skip_boxes:
        farms = [f for f in farms if not in_rects(*f["anchor"], skip_boxes)]
    mail = [tuple(m) for f in features for m in f["mail"]]
    mgrid = defaultdict(list)
    for x, y in mail:
        mgrid[(x // FARM_R, y // FARM_R)].append((x, y))
    # pastures by grid, for the nearest-pasture search
    pgrid = defaultdict(list)
    for key, pl in plots.items():
        if pl["use"] == "pasture":
            ox, oy = centre(pl["open"])
            pgrid[(int(ox) // RANCH_REACH, int(oy) // RANCH_REACH)].append(key)
    zones = []
    for f in farms:
        ax, ay = f["anchor"]
        fid = [ax, ay]
        # neighbours for the Voronoi share of the yard
        f["neighbours"] = []
        hx, hy = centre(f["house"]) if f["house"] else (ax, ay)
        have_mail = any(math.hypot(x - hx, y - hy) <= FARM_R
                        for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                        for x, y in mgrid.get((int(hx) // FARM_R + dx, int(hy) // FARM_R + dy), []))
        f["mailbox"] = bool(f["house"]) and not have_mail
        f["stand"] = bool(f["house"]) and mix(*fid, 21) % STAND_EVERY == 0
        f["junk"] = f["kind"] == "barn" and frac(*fid, 22) < JUNK_SHARE
        f["garden"] = bool(f["house"]) and frac(*fid, 23) < GARDEN_SHARE
        f["barrel"] = bool(f["house"]) and frac(*fid, 24) < BARREL_SHARE
        f["pasture"] = None
        f["paddock"] = None
        if frac(*fid, 25) < RANCH_SHARE[f["kind"]]:
            best, bd = None, RANCH_REACH
            gx, gy = ax // RANCH_REACH, ay // RANCH_REACH
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for key in pgrid.get((gx + dx, gy + dy), []):
                        pl = plots[key]
                        if pl["farm"] is not None:
                            continue
                        ox, oy = centre(pl["open"])
                        d = math.hypot(ox - ax, oy - ay)
                        if d < bd or (d == bd and best is not None and key < best):
                            best, bd = key, d
            if best is not None:
                pl = plots[best]
                pl["farm"] = f["id"]
                name = pick({k: v[0] for k, v in RANCH.items()}, *fid, 26)
                w, h = RANCH[name][1]
                ox0, oy0, ox1, oy1 = pl["open"]
                r = pl["rect"]
                ix0, iy0 = max(ox0, r[0] + HEADLAND), max(oy0, r[1] + HEADLAND)
                ix1, iy1 = min(ox1, r[2] - HEADLAND), min(oy1, r[3] - HEADLAND)
                cx, cy = (ix0 + ix1) // 2, (iy0 + iy1) // 2
                zx0, zy0 = max(ix0, cx - w // 2), max(iy0, cy - h // 2)
                zx1, zy1 = min(ix1, zx0 + w), min(iy1, zy0 + h)
                if zx1 - zx0 >= 8 and zy1 - zy0 >= 8:
                    pl["ranch"] = [name, zx0, zy0, zx1 - zx0, zy1 - zy0]
                    zones.append(("Ranch", name, zx0, zy0, zx1 - zx0, zy1 - zy0, None))
                    f["pasture"] = best
            elif f["kind"] == "barn":
                f["paddock"] = pick(PADDOCK_RANCH, *fid, 27)
        # chickens at every coop
        for c in f["coops"]:
            cx, cy = centre(c)
            zones.append(("Ranch", "chicken", int(cx) - 7, int(cy) - 8, 14, 16, None))
        # the farm's own zones: forage (Farm) and zombie outfits (ZombiesType Farm)
        if f["kind"] == "barn":
            x0, y0, x1, y1 = f["box"]
            x0, y0, x1, y1 = x0 - 8, y0 - 8, x1 + 8, y1 + 8
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            w, h = min(x1 - x0, 120), min(y1 - y0, 120)
            zones.append(("Farm", "", cx - w // 2, cy - h // 2, w, h, None))
            zones.append(("ZombiesType", "Farm", cx - w // 2, cy - h // 2, w, h, None))
    # gates: the side of a pasture (or fenced field) nearest its farm, else nearest a road
    farm_at = {f["id"]: f for f in farms}
    for key, pl in plots.items():
        if not pl["fenced"]:
            continue
        r = pl["rect"]
        f = farm_at.get(pl["farm"]) if pl["farm"] else None
        if f:
            tx, ty = f["anchor"]
        else:
            tx = r[0] if mix(*key_pid(key), 31) % 2 else r[2]
            ty = (r[1] + r[3]) // 2
        sides = {"N": abs(ty - r[1]), "S": abs(ty - r[3]), "W": abs(tx - r[0]), "E": abs(tx - r[2])}
        side = min(sorted(sides), key=lambda s: sides[s])
        along = min(max(tx if side in "NS" else ty, (r[0] if side in "NS" else r[1]) + 3),
                    (r[2] if side in "NS" else r[3]) - 4)
        pl["gate"] = [side, int(along)]
    # a fence does not cut across a farmyard: the farm's buildings and YARD tiles round them
    fy = index_boxes(farms, lambda f: (f["box"][0] - YARD, f["box"][1] - YARD, f["box"][2] + YARD, f["box"][3] + YARD))
    for key, pl in plots.items():
        if not pl["fenced"]:
            continue
        r = pl["rect"]
        seen = {}
        for cx in range(r[0] // CELL, (r[2] - 1) // CELL + 2):
            for cy in range(r[1] // CELL, (r[3] - 1) // CELL + 2):
                for f in fy.get((cx, cy), []):
                    b = (f["box"][0] - YARD, f["box"][1] - YARD, f["box"][2] + YARD, f["box"][3] + YARD)
                    if b[0] <= r[2] and b[2] >= r[0] and b[1] <= r[3] and b[3] >= r[1]:
                        seen[f["id"]] = list(b)
        pl["yards"] = [seen[k] for k in sorted(seen)]
    # neighbours (Voronoi): farm anchors within 2 FARM_R
    fgrid = defaultdict(list)
    for f in farms:
        fgrid[(f["anchor"][0] // (2 * FARM_R), f["anchor"][1] // (2 * FARM_R))].append(f)
    for f in farms:
        ax, ay = f["anchor"]
        f["neighbours"] = sorted(
            [g["anchor"] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
             for g in fgrid.get((ax // (2 * FARM_R) + dx, ay // (2 * FARM_R) + dy), [])
             if g is not f and math.hypot(g["anchor"][0] - ax, g["anchor"][1] - ay) < 2 * FARM_R])
    # zombie types for the buildings that name one (towns and country alike)
    have = zones_in["ZombiesType"]
    zt = Counter()
    for b in buildings:
        if b["kind"] == "farm":
            continue
        z = ztype_of(b)
        if not z:
            continue
        cx, cy = centre(b["box"])
        if in_rects(cx, cy, have) or (skip_boxes and in_rects(cx, cy, skip_boxes)):
            continue
        x0, y0, x1, y1 = b["box"]
        zones.append(("ZombiesType", z, x0 - ZTYPE_MARGIN, y0 - ZTYPE_MARGIN,
                      x1 - x0 + 2 * ZTYPE_MARGIN, y1 - y0 + 2 * ZTYPE_MARGIN, None))
        zt[z] += 1
    return {"plots": plots, "farms": farms, "zones": zones, "ztypes": dict(zt),
            "buildings": Counter(b["kind"] for b in buildings)}


# ---------------------------------------------------------------- geometry (phase C, pure per plot / farm)

class Window:
    """The scanned classes of a 3x3 block of cells round (cx, cy), world-addressed."""

    def __init__(self, state: Path, ck):
        self.x0, self.y0 = (ck[0] - 1) * CELL, (ck[1] - 1) * CELL
        self.cls = np.zeros((3 * CELL, 3 * CELL), np.uint8)
        for i in range(3):
            for j in range(3):
                c = load_cls(state, (ck[0] - 1 + i, ck[1] - 1 + j))
                if c is not None:
                    self.cls[j * CELL:(j + 1) * CELL, i * CELL:(i + 1) * CELL] = c
        self.base = self.cls & BASE
        self.field = field_mask(self.cls)
        self.fence = fence_ok(self.cls)
        self.yard = yard_ok(self.cls)
        self.verge = verge_ok(self.cls)
        self.road = self.base == ROAD
        meta = state / "meta.json"
        public = json.loads(meta.read_text()).get("public_roads") if meta.exists() else False
        # the road a farm's mailbox and stand face: the public road where the map's road
        # hierarchy is known, else road three or more squares wide (a drive is three)
        self.wide_road = (self.road & ((self.cls & PUBLIC) != 0)) if public else self._wide(self.road)

    @staticmethod
    def _wide(road: np.ndarray) -> np.ndarray:
        from scipy.ndimage import uniform_filter
        return road & (uniform_filter(road.astype(np.float32), size=7, mode="constant") * 49 >= 21)

    def at(self, arr, X, Y):
        i, j = Y - self.y0, X - self.x0
        if 0 <= i < arr.shape[0] and 0 <= j < arr.shape[1]:
            return bool(arr[i, j])
        return False

    def sub(self, arr, x0, y0, x1, y1):
        """arr over the world box, clipped to the window: (array, x0, y0)."""
        a0, b0 = max(x0, self.x0), max(y0, self.y0)
        a1, b1 = min(x1, self.x0 + 3 * CELL), min(y1, self.y0 + 3 * CELL)
        if a1 <= a0 or b1 <= b0:
            return np.zeros((0, 0), arr.dtype), a0, b0
        return arr[b0 - self.y0:b1 - self.y0, a0 - self.x0:a1 - self.x0], a0, b0


def fence_line(rect) -> list[tuple[int, int, str]]:
    """(X, Y, 'N'|'W') edges of a closed rectangular fence round rect (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = rect
    out = []
    for x in range(x0, x1):
        out.append((x, y0, "N"))
        out.append((x, y1, "N"))
    for y in range(y0, y1):
        out.append((x0, y, "W"))
        out.append((x1, y, "W"))
    return out


def plot_items(key: str, pl: dict, W: Window) -> dict:
    """{(X, Y): {'floor': [tiles] | None, 'add': [tiles]}} for one plot; pure in (plot, window)."""
    pid = key_pid(key)
    x0, y0, x1, y1 = pl["rect"]
    items: dict = {}

    def add(X, Y, tile):
        it = items.setdefault((X, Y), {"floor": None, "add": []})
        if tile not in it["add"]:
            it["add"].append(tile)

    use = pl["use"]
    ix0, iy0, ix1, iy1 = x0 + HEADLAND, y0 + HEADLAND, x1 - HEADLAND, y1 - HEADLAND
    sub, sx, sy = W.sub(W.field, ix0, iy0, ix1, iy1)
    jj, ii = np.nonzero(sub)
    Xs, Ys = ii + sx, jj + sy
    along_x = (x1 - x0) >= (y1 - y0)
    if use in ("rowcrop", "fieldcrop", "fallow") and len(Xs):
        r = mix_grid(Xs, Ys, mix(*pid, 41))
        for X, Y, q in zip(Xs.tolist(), Ys.tolist(), r.tolist()):
            k = int(q * 1e6)
            if use == "fieldcrop":
                floor = [NAT + str(DIRTGRASS[k % 4]), CROP_FULL[(k >> 2) % len(CROP_FULL)]]
            elif use == "rowcrop":
                row = (Y if along_x else X) % 2 == 0
                if row and q < 0.92:
                    floor = [NAT + str(DIRT_T[k % 4]), CROP_ROW[(k >> 2) % len(CROP_ROW)]]
                else:
                    floor = [NAT + str(DIRT_T[k % 4])]
            else:
                row = (Y if along_x else X) % 2 == 0
                floor = [NAT + str((DIRT_T if row else DIRTGRASS)[k % 4])]
            items[(X, Y)] = {"floor": floor, "add": []}
    elif use == "hay" and len(Xs):
        px, py = BALE_PITCH if along_x else BALE_PITCH[::-1]
        field = set(zip(Xs.tolist(), Ys.tolist()))
        for X in range(ix0 + 3, ix1, px):
            for Y in range(iy0 + 5, iy1, py):
                # bales lie along the windrows, a few squares off the lattice
                k = mix(X, Y, *pid, 42)
                q = (X + (k % 5) - 2, Y + ((k >> 3) % 5) - 2) if along_x else (X + ((k >> 3) % 5) - 2, Y + (k % 5) - 2)
                if q in field and (k >> 8) % 10 < 8:
                    add(q[0], q[1], HAY_BALE[(k >> 12) % 2])
    # fence and gate, on the plot's own edges (a neighbour's fence on a shared edge is the same tiles)
    if pl["fenced"]:
        yards = pl.get("yards") or []
        edges = [(X, Y, s) for X, Y, s in fence_line((x0, y0, x1, y1)) if W.at(W.fence, X, Y)
                 and not any(a <= X < c and b <= Y < d for a, b, c, d in yards)]
        gate = set()
        if pl.get("gate"):
            side, along = pl["gate"]
            line = []
            if side in "NS":
                Yg = y0 if side == "N" else y1
                line = sorted(X for X, Y, s in edges if s == "N" and Y == Yg)
                pairs = [(X, X + 1) for X in line if X + 1 in line]
                if pairs:
                    a, b = min(pairs, key=lambda q: (abs(q[0] - along), q[0]))
                    gate = {(a, Yg, "N", 0), (b, Yg, "N", 1)}
            else:
                Xg = x0 if side == "W" else x1
                line = sorted(Y for X, Y, s in edges if s == "W" and X == Xg)
                pairs = [(Y, Y + 1) for Y in line if Y + 1 in line]
                if pairs:
                    a, b = min(pairs, key=lambda q: (abs(q[0] - along), q[0]))
                    gate = {(Xg, a, "W", 0), (Xg, b, "W", 1)}
        gated = {(X, Y, s) for X, Y, s, _ in gate}
        for X, Y, s in edges:
            if (X, Y, s) in gated:
                continue
            add(X, Y, WIRE[s])
        for X, Y, s, k in sorted(gate):
            add(X, Y, GATE[s][k])
        # a stock tank inside a ranch pasture, a few squares in from its gate
        if pl.get("ranch") and gate:
            gx, gy, side, _ = min(gate)
            inward = {"N": (0, 3), "S": (0, -5), "W": (3, 0), "E": (-5, 0)}[pl["gate"][0]]
            tx, ty = gx + inward[0], gy + inward[1]
            spots = [(tx + dx, ty + dy) for dx in range(-6, 7) for dy in range(-6, 7)]
            spots.sort(key=lambda q: (abs(q[0] - tx) + abs(q[1] - ty), q))
            for X, Y in spots:
                quad = [(X, Y), (X + 1, Y), (X, Y + 1), (X + 1, Y + 1)]
                if all(W.at(W.yard, a, b) and x0 + 2 <= a < x1 - 2 and y0 + 2 <= b < y1 - 2
                       and (a, b) not in items for a, b in quad):
                    for (a, b), t in zip(quad, STOCK_TANK):
                        add(a, b, t)
                    break
    return items


def rect_spots(free: np.ndarray, w: int, h: int) -> np.ndarray:
    """Top-left corners (in free's frame) where a w x h rectangle is all free."""
    H, Wd = free.shape
    if H < h or Wd < w:
        return np.zeros((0, 0), bool)
    s = np.zeros((H + 1, Wd + 1), np.int32)
    s[1:, 1:] = free.astype(np.int32).cumsum(0).cumsum(1)
    tot = s[h:, w:] - s[:-h, w:] - s[h:, :-w] + s[:-h, :-w]
    return tot == w * h


def farm_items(f: dict, plots_near: list, W: Window) -> tuple[dict, list]:
    """({(X, Y): {'floor', 'add'}}, zones) for one farm; pure in (farm, nearby plots, window)."""
    ax, ay = f["anchor"]
    bx0, by0, bx1, by1 = ax - FARM_R, ay - FARM_R, ax + FARM_R + 1, ay + FARM_R + 1
    free, ox, oy = W.sub(W.yard, bx0, by0, bx1, by1)
    free = free.copy()
    if free.size == 0:
        return {}, []
    Hh, Ww = free.shape
    gy, gx = np.mgrid[0:Hh, 0:Ww]
    Xg, Yg = gx + ox, gy + oy
    # this farm's share of the ground (nearer its anchor than any neighbour's), its box
    mine = np.ones_like(free)
    d0 = (Xg - ax) ** 2 + (Yg - ay) ** 2
    for nx, ny in f.get("neighbours", []):
        mine &= d0 <= (Xg - nx) ** 2 + (Yg - ny) ** 2
    mine &= d0 <= FARM_R * FARM_R
    free &= mine
    # the fields' squares and fence lines
    for key, pl in plots_near:
        x0, y0, x1, y1 = pl["rect"]
        a0, b0 = max(x0, ox), max(y0, oy)
        a1, b1 = min(x1, ox + Ww), min(y1, oy + Hh)
        if a1 <= a0 or b1 <= b0:
            continue
        if pl["use"] in ("rowcrop", "fieldcrop", "fallow", "hay"):
            fsub, _, _ = W.sub(W.field, a0, b0, a1, b1)
            free[b0 - oy:b1 - oy, a0 - ox:a1 - ox] &= ~fsub
        if pl["fenced"]:
            for X, Y, s in fence_line((x0, y0, x1, y1)):
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        i, j = Y + dy - oy, X + dx - ox
                        if 0 <= i < Hh and 0 <= j < Ww:
                            free[i, j] = False
    items: dict = {}
    zones: list = []
    fid = f["anchor"]

    def claim(cells, ring=1):
        for X, Y in cells:
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    i, j = Y + dy - oy, X + dx - ox
                    if 0 <= i < Hh and 0 <= j < Ww:
                        free[i, j] = False

    def add(X, Y, tile, floor=None):
        it = items.setdefault((X, Y), {"floor": None, "add": []})
        if floor is not None:
            it["floor"] = floor
        if tile and tile not in it["add"]:
            it["add"].append(tile)

    def place_rect(w, h, tx, ty, dmin, dmax, salt, near=None, pad=1):
        """Top-left world corner of a free w x h rect (with a free ring of pad) whose centre lies
        dmin..dmax from (tx, ty), nearest to `near` (else to (tx, ty)), ties by hash."""
        ok = rect_spots(free, w + 2 * pad, h + 2 * pad)
        if ok.size == 0 or not ok.any():
            return None
        jj, ii = np.nonzero(ok)
        ii, jj = ii + pad, jj + pad
        cxs, cys = ii + ox + w / 2, jj + oy + h / 2
        d = np.hypot(cxs - tx, cys - ty)
        sel = (d >= dmin) & (d <= dmax)
        if not sel.any():
            return None
        jj, ii, d = jj[sel], ii[sel], d[sel]
        if near is not None:
            d = np.hypot(ii + ox + w / 2 - near[0], jj + oy + h / 2 - near[1])
        tie = mix_grid(ii + ox, jj + oy, mix(*fid, salt))
        k = int(np.lexsort((tie, np.round(d, 1)))[0])
        return int(ii[k] + ox), int(jj[k] + oy)

    house = f["house"]
    hx, hy = centre(house) if house else (ax, ay)
    barns = f["barns"]
    # 1. mailbox at the county road, nearest the house
    road_sub, _, _ = W.sub(W.wide_road, bx0, by0, bx1, by1)
    mail_at = None
    if f.get("mailbox") or f.get("stand"):
        nb = np.zeros_like(free)
        nb[1:, :] |= road_sub[:-1, :]
        nb[:-1, :] |= road_sub[1:, :]
        nb[:, 1:] |= road_sub[:, :-1]
        nb[:, :-1] |= road_sub[:, 1:]
        cand = nb & mine & W.sub(W.verge, bx0, by0, bx1, by1)[0]
        cand &= (Xg - hx) ** 2 + (Yg - hy) ** 2 >= MAIL_MIN ** 2      # the road, not the drive by the door
        if cand.any():
            jj, ii = np.nonzero(cand)
            d = np.hypot(ii + ox - hx, jj + oy - hy)
            tie = mix_grid(ii + ox, jj + oy, mix(*fid, 51))
            k = int(np.lexsort((tie, np.round(d, 1)))[0])
            mail_at = (int(ii[k] + ox), int(jj[k] + oy))
            if f.get("mailbox"):
                add(*mail_at, MAILBOX[mix(*fid, 52) % 2])
            claim([mail_at], 1)
    # 2. a produce stand by the road, a few squares along from the mailbox
    if f.get("stand") and mail_at:
        mx, my = mail_at
        side = next((s for s, (dx, dy) in (("S", (0, 1)), ("N", (0, -1)), ("E", (1, 0)), ("W", (-1, 0)))
                     if W.at(W.wide_road, mx + dx, my + dy)), None)
        if side:
            step = (1, 0) if side in "NS" else (0, 1)
            for k0 in (2, -4, 3, -5, 4, -6, 5, -7, 6, -8, 8, -10, 10, -12):
                cells = [(mx + step[0] * (k0 + i), my + step[1] * (k0 + i)) for i in range(3)]
                if all(W.at(W.verge, X, Y) and 0 <= Y - oy < Hh and 0 <= X - ox < Ww and mine[Y - oy, X - ox]
                       and (X, Y) not in items for X, Y in cells):
                    roadside = {"S": (0, 1), "N": (0, -1), "E": (1, 0), "W": (-1, 0)}[side]
                    behind_ok = all(W.at(W.road, X + roadside[0], Y + roadside[1])
                                    and W.at(W.verge, X - roadside[0], Y - roadside[1]) for X, Y in cells)
                    if behind_ok and W.at(W.wide_road, cells[1][0] + roadside[0], cells[1][1] + roadside[1]):
                        add(*cells[0], STAND_COUNTER[side])
                        add(*cells[1], STAND_COUNTER[side])
                        add(*cells[1], STAND_BASKET[side])
                        add(*cells[2], STAND_CRATE)
                        claim(cells, 1)
                        f["_stand"] = cells
                        break
    # 3. the farm truck by the barn (or the house), turned toward the nearest road
    tx, ty = centre(barns[0]) if barns else (hx, hy)
    rd = W.sub(W.road, bx0, by0, bx1, by1)[0]
    near_road = None
    if rd.any():
        jj, ii = np.nonzero(rd)
        k = int(np.argmin(np.hypot(ii + ox - tx, jj + oy - ty)))
        near_road = (int(ii[k] + ox), int(jj[k] + oy))
    horiz = near_road is None or abs(near_road[0] - tx) >= abs(near_road[1] - ty)
    w, h = (5, 3) if horiz else (3, 5)
    spot = place_rect(w, h, tx, ty, 6, 40, 61, near=near_road)
    if spot:
        X, Y = spot
        if horiz:
            direction = "E" if (near_road and near_road[0] > X + 2) else "W"
        else:
            direction = "S" if (near_road and near_road[1] > Y + 2) else "N"
        zones.append(("ParkingStall", "farm", X, Y, w, h, {"Direction": direction, "FaceDirection": True}))
        claim([(X + i, Y + j) for i in range(w) for j in range(h)], 1)
    # 4. an old wreck behind the barn
    if f.get("junk") and barns:
        far = (2 * tx - near_road[0], 2 * ty - near_road[1]) if near_road else None
        spot = place_rect(5, 3, tx, ty, 12, 50, 62, near=far)
        if spot:
            X, Y = spot
            zones.append(("ParkingStall", "junkyard", X, Y, 5, 3, {"Direction": "E", "FaceDirection": True}))
            claim([(X + i, Y + j) for i in range(5) for j in range(3)], 1)
    # 5. a paddock beside a barn with no pasture: wood rails, a gate, a trough, a small herd
    if f.get("paddock") and barns:
        bb = barns[0]
        cx, cy = centre(bb)
        for pw, ph in ((16, 12), (12, 16), (12, 10), (10, 12)):
            spot = place_rect(pw + 1, ph + 1, cx, cy, 0, 30 + max(pw, ph), 63)
            if spot:
                X, Y = spot
                rect = (X, Y, X + pw, Y + ph)
                edges = fence_line(rect)
                gate_edge = min(edges, key=lambda e: (abs(e[0] - cx) + abs(e[1] - cy), e))
                for e in edges:
                    add(e[0], e[1], (RAIL_GATE if e == gate_edge else RAIL)[e[2]])
                add(X + 2, Y + 2, TROUGH_N[0])
                add(X + 3, Y + 2, TROUGH_N[1])
                for k in range(3):
                    hx2, hy2 = X + 4 + mix(*fid, 64, k) % max(1, pw - 6), Y + 4 + mix(*fid, 65, k) % max(1, ph - 6)
                    add(hx2, hy2, HAY_FLOOR[k % 2])
                zones.append(("Ranch", f["paddock"], X, Y, pw, ph, None))
                claim([(X + i, Y + j) for i in range(pw + 1) for j in range(ph + 1)], 1)
                break
    # 6. by each barn: hay bales against a wall, hay on the ground, a trough
    for n, bb in enumerate(barns[:3]):
        ring = []
        for X in range(bb[0] - 1, bb[2] + 1):
            ring += [(X, bb[1] - 1), (X, bb[3])]
        for Y in range(bb[1], bb[3]):
            ring += [(bb[0] - 1, Y), (bb[2], Y)]
        ring = [q for q in ring if 0 <= q[1] - oy < Hh and 0 <= q[0] - ox < Ww and free[q[1] - oy, q[0] - ox]]
        ring.sort(key=lambda q: (mix(q[0], q[1], *fid, 66), q))
        for q in ring[:2 + mix(*fid, 67, n) % 2]:
            add(*q, HAY_BALE[mix(*q, 68) % 2])
            claim([q], 0)
        hay = [(X, Y) for X in range(bb[0] - 3, bb[2] + 3) for Y in range(bb[1] - 3, bb[3] + 3)
               if 0 <= Y - oy < Hh and 0 <= X - ox < Ww and free[Y - oy, X - ox]
               and not (bb[0] <= X < bb[2] and bb[1] <= Y < bb[3])]
        hay.sort(key=lambda q: (mix(q[0], q[1], *fid, 69), q))
        for q in hay[:5]:
            add(*q, HAY_FLOOR[mix(*q, 70) % 2])
        spot = place_rect(2, 1, *centre(bb), 2, 10, 71 + n, pad=1)
        if spot:
            add(spot[0], spot[1], TROUGH_N[0])
            add(spot[0] + 1, spot[1], TROUGH_N[1])
            claim([spot, (spot[0] + 1, spot[1])], 1)
    if house:
        # 7. a woodpile near the house
        horiz = mix(*fid, 72) % 2 == 0
        spot = place_rect(2 if horiz else 1, 1 if horiz else 2, hx, hy, 4, 14, 73)
        if spot:
            X, Y = spot
            a, b = WOODPILE_E if horiz else WOODPILE_S
            add(X, Y, a)
            add(X + 1, Y, b) if horiz else add(X, Y + 1, b)
            claim([(X, Y), (X + 1, Y) if horiz else (X, Y + 1)], 1)
        # 8. a burn barrel out back
        if f.get("barrel"):
            spot = place_rect(1, 1, hx, hy, 9, 26, 74)
            if spot:
                add(*spot, BURN_BARREL)
                claim([spot], 2)
        # 9. a kitchen garden: rows of vegetables on dug earth
        if f.get("garden"):
            spot = place_rect(6, 5, hx, hy, 8, 32, 75)
            if spot:
                X, Y = spot
                for i in range(6):
                    for j in range(5):
                        k = mix(X + i, Y + j, 76)
                        floor = [NAT + str(DIRT_T[k % 4])]
                        if j % 2 == 0:
                            floor.append(GARDEN[(k >> 3) % len(GARDEN)])
                        add(X + i, Y + j, None, floor=floor)
                claim([(X + i, Y + j) for i in range(6) for j in range(5)], 1)
    return items, zones


# ---------------------------------------------------------------- write (phase C, per cell)

class CellEdit:
    def __init__(self, h, sq, version, cls: np.ndarray):
        self.h, self.sq, self.version, self.cls = h, sq, version, cls
        self.lookup = {n: i for i, n in enumerate(h["names"])}
        self.stats = Counter()
        self.touched: set = set()

    def idx(self, t: str) -> int:
        if t not in self.lookup:
            self.lookup[t] = len(self.h["names"])
            self.h["names"].append(t)
        return self.lookup[t]

    def apply(self, x: int, y: int, item: dict) -> None:
        c = int(self.cls[y, x]) & BASE
        v = self.sq.get((x, y, 0))
        if c in (NOSQ, ROAD, BUILT, WATER) or not v or v[0] != NONE or any(
                (x, y, z) in self.sq for z in range(1, self.h["hi"] + 1)):
            # never on a road, in or under a building, or on water: the square is refused
            self.stats["refused_squares"] += 1
            return
        names = self.h["names"]
        tiles = [names[i] for i in v[1:] if i < len(names)]
        if item["floor"] is not None:
            tiles = list(item["floor"])
            self.stats["floor"] += 1
        for t in item["add"]:
            if t not in tiles:
                tiles.append(t)
                self.stats["add:" + t.rsplit("_", 1)[0]] += 1
        self.sq[(x, y, 0)] = [NONE] + [self.idx(t) for t in tiles]
        self.touched.add((x, y))


def normalize(item: dict) -> dict:
    """One square's tiles in a fixed order; a gate replaces the wire on its own edge
    (a neighbouring plot's fence line can share the edge a gate stands on)."""
    add = list(item["add"])
    for side in ("N", "W"):
        if any(t in GATE[side] for t in add):
            add = [t for t in add if t != WIRE[side]]
    return {"floor": item["floor"], "add": add}


def write_cell(job: dict) -> dict:
    ck = tuple(job["ck"])
    state, lots, backup = Path(job["state"]), Path(job["lots"]), Path(job["backup"])
    src = backup if (backup / cell_names(ck)[0]).exists() and job["was_written"] else lots
    W = Window(state, ck)
    items: dict = {}
    zones: list = []
    for key, pl in job["plots"]:
        for q, it in plot_items(key, pl, W).items():
            cur = items.setdefault(q, {"floor": None, "add": []})
            if it["floor"] is not None:
                cur["floor"] = it["floor"]
            cur["add"] += [t for t in it["add"] if t not in cur["add"]]
    for f, near in job["farms"]:
        fi, fz = farm_items(f, near, W)
        for q, it in fi.items():
            cur = items.setdefault(q, {"floor": None, "add": []})
            if it["floor"] is not None:
                cur["floor"] = it["floor"]
            cur["add"] += [t for t in it["add"] if t not in cur["add"]]
        if (f["anchor"][0] // CELL, f["anchor"][1] // CELL) == ck:
            zones += fz
    bx, by = ck[0] * CELL, ck[1] * CELL
    mine = {q: normalize(it) for q, it in items.items() if bx <= q[0] < bx + CELL and by <= q[1] < by + CELL}
    hn, pn = cell_names(ck)
    if not mine:
        if job["was_written"] and (backup / hn).exists():
            for n in (hn, pn):
                shutil.copy2(backup / n, lots / n)
        return {"ck": list(ck), "changed": False, "zones": zones, "stats": {}}
    h, sq, version = read_cell(src, ck)
    cls = load_cls(state, ck)
    E = CellEdit(h, sq, version, cls)
    for (X, Y), it in sorted(mine.items()):
        E.apply(X - bx, Y - by, it)
    if not E.touched:
        return {"ck": list(ck), "changed": False, "zones": zones, "stats": dict(E.stats)}
    backup_first_touch(lots, backup, ck)
    p.save_bytes(lots / hn, p.write_header(h))
    p.write_pack(lots / pn, version, h["lo"], h["hi"], sq)
    problems = check_cell(lots, backup, ck)
    return {"ck": list(ck), "changed": True, "zones": zones, "stats": dict(E.stats),
            "sha": cell_sha(lots, ck), "problems": problems, "squares": len(E.touched)}


def check_cell(lots: Path, backup: Path, ck) -> list[str]:
    """A written cell against its backup: it holds together (restamp_lots.verify_cell), its
    rooms, buildings and upper levels are unchanged, and every ground square that differs
    was a roomless natural square (not a road, building or water) before."""
    import restamp_lots as rl
    key = f"{ck[0]}_{ck[1]}"
    problems = [f"{key}: {m}" for m in rl.verify_cell(lots, *ck)]
    if not (backup / cell_names(ck)[0]).exists():
        return problems + [f"{key}: no backup"]
    h0, sq0, _ = read_cell(backup, ck)
    h1, sq1, _ = read_cell(lots, ck)
    if h0["rooms"] != h1["rooms"] or h0["buildings"] != h1["buildings"] or h0["chunks"] != h1["chunks"]:
        problems.append(f"{key}: rooms, buildings or zombie density changed")
    cls0, _ = classify(h0, sq0)
    n0, n1 = h0["names"], h1["names"]
    for k in set(sq0) | set(sq1):
        a = sq0.get(k)
        b = sq1.get(k)
        ta = [n0[i] for i in a[1:]] if a else None
        tb = [n1[i] for i in b[1:]] if b else None
        if ta == tb and (a or [None])[0] == (b or [None])[0]:
            continue
        x, y, z = k
        if z != 0:
            problems.append(f"{key}: level {z} changed at {x},{y}")
            break
        c = int(cls0[y, x])
        if c in (NOSQ, ROAD, BUILT, WATER) or not b or b[0] != NONE:
            problems.append(f"{key}: changed a {CLASS_NAMES[c]} square at {x},{y}")
            break
    return problems


# ---------------------------------------------------------------- zones in objects.lua

def zone_line(kind, name, x, y, w, h, props) -> str:
    s = f'  {{ name = "{name}", type = "{kind}", x = {x}, y = {y}, z = 0, width = {w}, height = {h}'
    if props:
        parts = []
        for k in sorted(props):
            v = props[k]
            parts.append(f'{k} = {"true" if v is True else "false" if v is False else json.dumps(v)}')
        s += ", properties = { " + ", ".join(parts) + " }"
    return s + " }"


def splice(path: Path, lines: list[str]) -> None:
    """Our block in objects.lua, replaced on every run (tools/zone_block.py)."""
    zone_block.splice(path, BEGIN, END, lines)


# ---------------------------------------------------------------- driver

def load_written(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def default_jobs() -> int:
    return max(1, (os.cpu_count() or 4) - 2)


def check_job(job) -> list[str]:
    """One written cell for --check (a pool job): changed since written, or check_cell's problems."""
    lots, backup, key, sha = Path(job[0]), Path(job[1]), job[2], job[3]
    ck = tuple(int(v) for v in key.split("_"))
    if cell_sha(lots, ck) != sha:
        return [f"{key}: changed since written"]
    return check_cell(lots, backup, ck)


def run_pool(fn, jobs: list, workers: int, label: str) -> list:
    out = []
    t0 = time.time()
    if workers <= 1 or len(jobs) <= 1:
        for i, j in enumerate(jobs):
            out.append(fn(j))
        return out
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(fn, jobs, chunksize=max(1, min(32, len(jobs) // (workers * 8) or 1)))):
            out.append(r)
            if (i + 1) % 2000 == 0:
                print(f"  {label}: {i + 1}/{len(jobs)} ({time.time() - t0:.0f} s)", flush=True)
    return out


def sources(lots: Path, backup: Path, written: dict, force: bool) -> tuple[dict, set]:
    """{cell: folder to read it from} for the cells this tool wrote before, and that set."""
    src, was = {}, set()
    for key, sha in written.items():
        ck = tuple(int(v) for v in key.split("_"))
        has_backup = (backup / cell_names(ck)[0]).exists()
        if sha == "pending":
            if has_backup:
                src[ck] = backup
                was.add(ck)
            continue
        if cell_sha(lots, ck) != sha and not force:
            raise SystemExit(f"cell {key} changed since rural_life wrote it; restore it or pass --force")
        if not has_backup:
            raise SystemExit(f"cell {key} was written but has no backup in {backup}")
        src[ck] = backup
        was.add(ck)
    return src, was


def scan_all(lots: Path, state: Path, backup: Path, written: dict, force: bool, workers: int,
             project: Path | None) -> tuple[list, dict, set]:
    cells = list_cells(lots)
    if not cells:
        raise SystemExit(f"no lot cells in {lots}")
    src, was = sources(lots, backup, written, force)
    zones_in = load_objects_zones(lots / "objects.lua")
    houses = [c for r in run_pool(house_centres, [{"ck": list(ck), "src": str(src.get(ck, lots))} for ck in cells],
                                  workers, "headers") for c in r]
    towns = urban_towns(zones_in["TownZone"], houses)
    zones_in["Urban"] = towns
    rings = load_areas(project)
    excl_key = hashlib.sha256(json.dumps([towns, [[round(a, 1), round(b, 1)] for r in rings for a, b in r[:3]],
                                          len(rings)]).encode()).hexdigest()[:16]
    tidx = index_boxes(towns, lambda r: (r[0] - TOWN_MARGIN, r[1] - TOWN_MARGIN,
                                         r[0] + r[2] + TOWN_MARGIN, r[1] + r[3] + TOWN_MARGIN))
    ridx = index_boxes(rings, lambda r: (min(q[0] for q in r), min(q[1] for q in r),
                                         max(q[0] for q in r), max(q[1] for q in r)))
    hier = None
    if project is not None:
        hp = Path(project) / f"{Path(project).name}_road_hierarchy.bmp"
        hier = str(hp) if hp.exists() else None
    origin = list(lots_target.project_origin()) if hier else [0, 0]
    excl_key += "+hier" if hier else ""
    (state / "meta.json").write_text(json.dumps({"public_roads": bool(hier)}))
    jobs = [{"ck": list(ck), "src": str(src.get(ck, lots)), "out": str(scan_path(state, ck)),
             "towns": tidx.get(ck, []), "rings": ridx.get(ck, []), "excl_key": excl_key,
             "hier": hier, "origin": origin} for ck in cells]
    t0 = time.time()
    feats = run_pool(scan_cell, jobs, workers, "scan")
    print(f"scanned {len(cells)} cells in {time.time() - t0:.0f} s", flush=True)
    return feats, zones_in, was


def house_centres(job: dict) -> list:
    """Centres of the cell's buildings with a bedroom, kitchen or living room (header only)."""
    ck = tuple(job["ck"])
    h = p.read_header(Path(job["src"]) / cell_names(ck)[0])
    out = []
    for ids in h["buildings"]:
        rooms = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
        if not any(r["name"] in HOUSE_ROOMS for r in rooms):
            continue
        rects = [q for r in rooms if r["z"] == 0 for q in r["rects"]]
        if rects:
            x = min(a for a, b, w, hh in rects) + max(a + w for a, b, w, hh in rects)
            y = min(b for a, b, w, hh in rects) + max(b + hh for a, b, w, hh in rects)
            out.append((ck[0] * CELL + x / 2, ck[1] * CELL + y / 2))
    return out


def urban_towns(towns: list, houses: list) -> list:
    """The TownZones that are town: URBAN_HOUSES houses or more inside."""
    grid = defaultdict(list)
    for x, y in houses:
        grid[(int(x) // CELL, int(y) // CELL)].append((x, y))
    out = []
    for a, b, w, h in towns:
        n = 0
        for cx in range(a // CELL, (a + w) // CELL + 1):
            for cy in range(b // CELL, (b + h) // CELL + 1):
                n += sum(1 for x, y in grid.get((cx, cy), []) if a <= x < a + w and b <= y < b + h)
        if n >= URBAN_HOUSES:
            out.append((a, b, w, h))
    return out


def resort_cells() -> set:
    if not RESORT_WRITTEN.exists():
        return set()
    return {tuple(int(v) for v in k.split("_")) for k in load_written(RESORT_WRITTEN)}


def write_all(lots: Path, state: Path, backup: Path, written_path: Path, force: bool, workers: int,
              project: Path | None, skip: set | None = None) -> dict:
    lots = lots_target.guard(lots, "lots folder")
    state.mkdir(parents=True, exist_ok=True)
    written = load_written(written_path)
    feats, zones_in, was = scan_all(lots, state, backup, written, force, workers, project)
    skip = set(skip or ()) | resort_cells()
    plan = make_plan(feats, zones_in, skip)
    plots, farms = plan["plots"], plan["farms"]
    have = set(list_cells(lots))
    # what each cell must draw: plots overlapping it, farms whose box overlaps it
    plot_cells = index_boxes(list(plots.items()), lambda kv: (kv[1]["rect"][0], kv[1]["rect"][1],
                                                              kv[1]["rect"][2] - 1, kv[1]["rect"][3] - 1))
    farm_cells = index_boxes(farms, lambda f: (f["anchor"][0] - FARM_R, f["anchor"][1] - FARM_R,
                                               f["anchor"][0] + FARM_R, f["anchor"][1] + FARM_R))
    near_plots = {}
    for f in farms:
        ax, ay = f["anchor"]
        near_plots[f["id"]] = [(pid_key(k), plots[pid_key(k)])
                               for k, _ in plots_in(ax - FARM_R - 2, ay - FARM_R - 2, ax + FARM_R + 3, ay + FARM_R + 3)
                               if pid_key(k) in plots]
    targets = sorted((set(plot_cells) | set(farm_cells) | was) & have - skip)
    # a journal first: every cell about to be written is 'pending' until its hash is known
    journal = dict(written)
    for ck in targets:
        journal.setdefault(f"{ck[0]}_{ck[1]}", "pending")
    written_path.parent.mkdir(parents=True, exist_ok=True)
    written_path.write_text(json.dumps(journal, indent=1, sort_keys=True))
    jobs = []
    for ck in targets:
        jobs.append({"ck": list(ck), "state": str(state), "lots": str(lots), "backup": str(backup),
                     "was_written": ck in was,
                     "plots": sorted(plot_cells.get(ck, []), key=lambda kv: kv[0]),
                     "farms": [(f, near_plots[f["id"]]) for f in farm_cells.get(ck, [])]})
    t0 = time.time()
    results = run_pool(write_cell, jobs, workers, "write")
    print(f"wrote {sum(r['changed'] for r in results)} of {len(targets)} cells in {time.time() - t0:.0f} s",
          flush=True)
    out_written = {}
    stats = Counter()
    problems, errors = [], []
    zones = list(plan["zones"])
    for r in results:
        key = f"{r['ck'][0]}_{r['ck'][1]}"
        if r.get("error"):
            errors.append(f"{key}: {r['error']}")
        if r["changed"]:
            out_written[key] = r["sha"]
            stats.update(r["stats"])
            problems += r.get("problems", [])
        zones += [tuple(z) for z in r["zones"]]
    written_path.write_text(json.dumps(out_written, indent=1, sort_keys=True))
    zones.sort(key=lambda z: (z[0], z[1], z[2], z[3], z[4], z[5]))
    lines = [zone_line(*z) for z in zones]
    objects = lots / "objects.lua"
    if objects.exists():
        splice(objects, lines)
    report = summarize(plan, zones, stats, results)
    report.update({"cells_written": len(out_written), "problems": problems, "refused": errors})
    (state / "plan.json").write_text(json.dumps({"plots": plots, "farms": farms}, default=list))
    (state / "report.json").write_text(json.dumps(report, indent=1, default=list))
    return report


def summarize(plan: dict, zones: list, stats: Counter, results: list | None = None) -> dict:
    uses = Counter(pl["use"] for pl in plan["plots"].values())
    zc = Counter(f"{z[0]}:{z[1]}" for z in zones)
    farms = plan["farms"]
    return {
        "plots": dict(uses), "fenced_plots": sum(pl["fenced"] for pl in plan["plots"].values()),
        "farms": dict(Counter(f["kind"] for f in farms)),
        "farms_with_pasture": sum(1 for f in farms if f.get("pasture")),
        "paddocks": sum(1 for z in zones if z[0] == "Ranch" and z[1] in PADDOCK_RANCH),
        "mailboxes_added": stats.get("add:street_decoration_01", 0),
        "stands": stats.get("add:location_shop_greenes_01", 0) // 4,
        "zones": dict(sorted(zc.items())),
        "ranch_zones": sum(v for k, v in zc.items() if k.startswith("Ranch:")),
        "tiles": {k: v for k, v in sorted(stats.items())},
        "buildings": dict(plan["buildings"]), "ztypes": plan["ztypes"],
    }


# ---------------------------------------------------------------- picture

PIC = {OPEN: (86, 112, 50), LIGHT: (150, 150, 80), TREE: (40, 70, 30), ROAD: (120, 120, 120),
       BUILT: (190, 160, 130), WATER: (40, 110, 210), FARMED: (190, 170, 60), OBJ: (100, 100, 70),
       DIRT: (130, 95, 60), NOSQ: (0, 0, 0)}


def render(lots: Path, box, scale: int = 1):
    """Top-down picture (PIL image) of the lots' ground floor over world box (x, y, w, h):
    ground classes, rooms, crops, fences and gates, props, and our zones in objects.lua."""
    from PIL import Image, ImageDraw
    x, y, w, h = box
    px = np.zeros((h, w, 3), np.uint8)
    marks = []
    for cx in range(x // CELL, (x + w - 1) // CELL + 1):
        for cy in range(y // CELL, (y + h - 1) // CELL + 1):
            if not (lots / cell_names((cx, cy))[0]).exists():
                continue
            hd, sq, _ = read_cell(lots, (cx, cy))
            cls, _ = classify(hd, sq)
            names = hd["names"]
            bx, by = cx * CELL, cy * CELL
            a0, b0 = max(x, bx), max(y, by)
            a1, b1 = min(x + w, bx + CELL), min(y + h, by + CELL)
            col = np.zeros((CELL, CELL, 3), np.uint8)
            for k, c in PIC.items():
                col[cls == k] = c
            # rooms by kind
            for r in hd["rooms"]:
                if r["z"] != 0:
                    continue
                c = (200, 60, 50) if r["name"] in FARM_ROOMS else (215, 190, 150)
                for ra, rb, rw, rh in r["rects"]:
                    col[rb:rb + rh, ra:ra + rw] = c
            for (sx, sy, z), v in sq.items():
                if z or len(v) < 2:
                    continue
                ts = [names[i] for i in v[1:] if i < len(names)]
                if not (a0 <= bx + sx < a1 and b0 <= by + sy < b1):
                    continue
                for t in ts:
                    if t in CROP_ROW:
                        col[sy, sx] = (225, 200, 60)
                    elif t in CROP_FULL:
                        col[sy, sx] = (205, 160, 40)
                    elif t in GARDEN:
                        col[sy, sx] = (120, 200, 60)
                    elif t.startswith(("fencing_01_20", "fencing_01_21")):
                        col[sy, sx] = (20, 20, 20)
                    elif t.startswith(("fencing_01_16", "fencing_01_17")):
                        col[sy, sx] = (110, 60, 20)
                    elif t.startswith("fixtures_doors_fences"):
                        marks.append((bx + sx, by + sy, (0, 230, 230)))
                    elif t in HAY_BALE or t in HAY_FLOOR:
                        marks.append((bx + sx, by + sy, (240, 230, 120)))
                    elif t.startswith(("location_farm_accesories", "camping_01", "crafted_05", "street_decoration_01_1",
                                       "location_shop_greenes")):
                        marks.append((bx + sx, by + sy, (255, 0, 255)))
                if len(ts) == 1 and ts[0] in {NAT + str(i) for i in DIRT_T}:
                    col[sy, sx] = (150, 105, 60)
            px[b0 - y:b1 - y, a0 - x:a1 - x] = col[b0 - by:b1 - by, a0 - bx:a1 - bx]
    img = Image.fromarray(px).resize((w * scale, h * scale), Image.NEAREST)
    d = ImageDraw.Draw(img)
    for X, Y, c in marks:
        d.rectangle([(X - x) * scale - 1, (Y - y) * scale - 1, (X - x) * scale + scale, (Y - y) * scale + scale], fill=c)
    zones = []
    obj = lots / "objects.lua"
    if obj.exists():
        text = obj.read_text(encoding="utf-8")
        m = re.search(r"-- springfield-rural-life\n(.*?)\n  -- /springfield-rural-life", text, re.S)
        if m:
            for name, kind, zx, zy, zw, zh in re.findall(
                    r'name = "([^"]*)", type = "([^"]*)", x = (-?\d+), y = (-?\d+), z = 0, width = (\d+), height = (\d+)',
                    m.group(1)):
                zones.append((kind, name, int(zx), int(zy), int(zw), int(zh)))
    colours = {"Ranch": (255, 40, 40), "Farm": (255, 160, 0), "ParkingStall": (60, 140, 255),
               "ZombiesType": (180, 80, 255)}
    for kind, name, zx, zy, zw, zh in zones:
        if zx + zw < x or zx > x + w or zy + zh < y or zy > y + h:
            continue
        c = colours.get(kind, (255, 255, 255))
        d.rectangle([(zx - x) * scale, (zy - y) * scale, (zx + zw - x) * scale - 1, (zy + zh - y) * scale - 1],
                    outline=c, width=max(1, scale // 2))
        if kind == "Ranch" or (kind == "ParkingStall" and name):
            d.text(((zx - x) * scale + 2, (zy - y) * scale + 1), name, fill=c)
    return img


LEGEND = [((86, 112, 50), "grass (pasture, hay, yards)"), ((40, 70, 30), "trees"), ((120, 120, 120), "road, drive, path"),
          ((215, 190, 150), "house rooms"), ((200, 60, 50), "barn, farm rooms"), ((225, 200, 60), "row crop (farm_01_40-47)"),
          ((205, 160, 40), "field crop (farm_01_32-39)"), ((150, 105, 60), "ploughed / fallow"),
          ((120, 200, 60), "kitchen garden"), ((20, 20, 20), "wire fence"), ((110, 60, 20), "rail paddock"),
          ((0, 230, 230), "gate"), ((240, 230, 120), "hay bale / hay"), ((255, 0, 255), "prop (trough, tank, logs, mailbox ...)"),
          ((255, 40, 40), "Ranch zone"), ((60, 140, 255), "ParkingStall farm / junkyard"), ((255, 160, 0), "Farm zone"),
          ((180, 80, 255), "ZombiesType zone")]


def draw(lots: Path, box, path: Path, scale: int = 1, insets: list | None = None, title: str = "") -> None:
    """The picture of `box`, with zoomed insets [(box, scale)] beside it and a legend."""
    from PIL import Image, ImageDraw
    main_img = render(lots, box, scale)
    parts = [render(lots, b, s) for b, s in (insets or [])]
    right = max([im.width for im in parts] + [260])
    H = max(main_img.height, sum(im.height + 24 for im in parts) + 20 * len(LEGEND) + 40)
    out = Image.new("RGB", (main_img.width + right + 16, H + 24), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((6, 4), title or f"world {box[0]},{box[1]} {box[2]}x{box[3]} tiles, 1 tile = {scale} px", fill=(255, 255, 255))
    out.paste(main_img, (0, 20))
    yy = 20
    for (b, s), im in zip(insets or [], parts):
        x0 = main_img.width + 12
        d.text((x0, yy), f"inset {b[0]},{b[1]} {b[2]}x{b[3]}, 1 tile = {s} px", fill=(255, 255, 255))
        out.paste(im, (x0, yy + 14))
        if b[0] + b[2] > box[0] and b[0] < box[0] + box[2]:
            d.rectangle([(b[0] - box[0]) * scale, 20 + (b[1] - box[1]) * scale,
                         (b[0] + b[2] - box[0]) * scale, 20 + (b[1] + b[3] - box[1]) * scale], outline=(255, 255, 255))
        yy += im.height + 24
    for c, label in LEGEND:
        x0 = main_img.width + 12
        d.rectangle([x0, yy, x0 + 12, yy + 12], fill=c)
        d.text((x0 + 18, yy), label, fill=(230, 230, 230))
        yy += 18
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="scan, plan and write the lots")
    mode.add_argument("--plan", action="store_true", help="scan and plan; write nothing to the lots")
    mode.add_argument("--check", action="store_true", help="read the written cells back and check them")
    mode.add_argument("--picture", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                      help="draw the lots over a world box to --out")
    ap.add_argument("--lots", type=Path, help="lots folder (default SPRINGFIELD_LOTS)")
    ap.add_argument("--state", type=Path, default=STATE, help="scan cache, plan, report and written.json")
    ap.add_argument("--backup-dir", type=Path, default=BACKUP)
    ap.add_argument("--project", type=Path, default=None,
                    help="KnoxMap project whose _areas.geojson masks mapped non-farm areas "
                         "(default: SpringfieldMetro; 'none' for no mask)")
    ap.add_argument("--jobs", type=int, default=default_jobs(), help="processes (default: CPUs - 2)")
    ap.add_argument("--force", action="store_true", help="--write: start changed cells from their backup")
    ap.add_argument("--out", type=Path, default=PICTURE, help="--picture: the PNG")
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--inset", nargs=5, type=int, action="append", metavar=("X", "Y", "W", "H", "SCALE"),
                    help="--picture: a zoomed box drawn beside the picture (repeatable)")
    ap.add_argument("--title", default="")
    a = ap.parse_args(argv)

    lots = lots_target.guard(a.lots, "lots folder") if a.lots else lots_target.lots_dir()
    written_path = a.state / "written.json"
    project = None
    if a.project is None or str(a.project).lower() != "none":
        project = a.project or lots_target.knox_project()
    if a.picture:
        insets = [((i[0], i[1], i[2], i[3]), i[4]) for i in (a.inset or [])]
        draw(lots, tuple(a.picture), a.out, scale=a.scale, insets=insets, title=a.title)
        print(f"picture: {a.out}")
        return 0
    if a.check:
        written = load_written(written_path)
        jobs = [(str(lots), str(a.backup_dir), key, sha) for key, sha in sorted(written.items())]
        bad = [x for got in run_pool(check_job, jobs, a.jobs, "check") for x in got]
        print(json.dumps({"cells": len(written), "problems": bad}, indent=1))
        return 1 if bad else 0
    if a.plan:
        written = load_written(written_path)
        feats, zones_in, _ = scan_all(lots, a.state, a.backup_dir, written, a.force, a.jobs, project)
        plan = make_plan(feats, zones_in, resort_cells())
        rep = summarize(plan, plan["zones"], Counter())
        (a.state / "plan.json").write_text(json.dumps({"plots": plan["plots"], "farms": plan["farms"]}, default=list))
        print(json.dumps(rep, indent=1, default=list))
        return 0
    rep = write_all(lots, a.state, a.backup_dir, written_path, a.force, a.jobs, project)
    print(json.dumps(rep, indent=1, default=list))
    return 1 if rep["problems"] or rep["refused"] else 0


if __name__ == "__main__":
    sys.exit(main())
