"""Bring the Springfield city and town streets to vanilla's street life, July 1993: litter,
dumpsters and bins, benches, payphones, post boxes, hydrants, street lights and yard
clutter, all vanilla Build 42 tiles at the densities vanilla Kentucky's towns have.

    py -3 -I tools/street_life.py --write              plan and write SPRINGFIELD_LOTS
    py -3 -I tools/street_life.py --write --lots DIR   the same on another lots folder (tests)
    py -3 -I tools/street_life.py --plan               plan only; print the counts
    py -3 -I tools/street_life.py --check              read the written cells back and check them
    py -3 -I tools/street_life.py --survey DIR         measure a lots folder (vanilla, or ours) by block kind
    py -3 -I tools/street_life.py --picture X Y W H    draw world box X,Y,W,H of the lots

Runs on the metro lots after the cleanup, the lake resort and rural life (BUILD_PLAN.md
section 8, step 11d): restamp_city (step 8) lays the vanilla houses with their own
porch lights and the curbs and walks this tool reads, clear_orphans (step 11) would
keep props but the repairs and the cleanup change the squares round buildings, and
rural_life (11c) owns the countryside. Cells the lake resort or rural_life wrote are
left alone (their records are output/restamp/lake_resort_written.json and
output/metro/rural_life/written.json; writing them would stop their reruns), and so
is every cell the lake sites (tools/lake_*.json) reach.

How much. Every 64 x 64 block of a cell is one of: downtown (built over and mostly
shops and offices), commercial strip (mostly shops, offices or works, more open),
residential (mostly houses and flats) or neither (country, parks, empty). The
densities per km2 of each kind (VANILLA below) were measured with --survey on the
vanilla map's towns (Muldraugh, West Point, Riverside, Rosewood, Louisville ...), the
same code that classifies our blocks. Per cell and kind the tool places
    round(vanilla density x area of the cell's blocks of that kind) - what is there,
so what the KnoxMap build and restamp_city already put down (hydrants, lights,
mailboxes, bins ...) is counted first and never doubled. Yard clutter and porch
lights are measured and placed per house, dumpsters per km2 but only beside shops,
works and flats, as vanilla's stand. Vanilla has no newspaper box tile, so none is
placed (anything else would be invented, not vanilla).

What and where (every tile a vanilla tile; the tiles and their facings are the ones
newtiledefinitions names):
* Litter (trash_01): on walks, car parks and alleys, and the verges and grass
  beside them in the proportions vanilla's lie; never on a road, drive or door.
* Dumpsters (trashcontainers_01, two squares, blue or orange): on paved ground
  (or, where a building has none, the grass beside its car park or drive)
  backed onto the side or rear wall of a shop, works or block of flats, facing out,
  with paved ground in front, away from doors, roads, drives and stalls.
* Bins: public bins on downtown and strip walks by the curb; metal trash cans
  beside houses' side walls.
* Benches (furniture_seating_outdoor_01): two at every bus stop
  (tools/SpringfieldBusStops.lua, read only), on downtown and strip walks facing the
  street, and in parks (KnoxMap's park areas) at vanilla's park density.
* Payphones on shop walls near their doors, public post boxes on the walks and
  verges, fire hydrants and street lights (lighting_outdoor_01_16 with its head on the level above, the
  arm over the street, as vanilla's) on the verges of public streets.
* Yard clutter by houses (kettle grills, plastic and beach chairs, picnic tables,
  dog houses) in the back and side yards, and flamingos, gnomes and bird baths in
  front, at vanilla's rates per house.
* Porch lights (lighting_outdoor_01 wall lamps) beside house doors, only up to
  vanilla's rate per house, after restamp_city's own are counted.

Never: a square in a room, under anything on a level above (save a street light's
own head, as vanilla), a road, drive, curb or parking stall square, a door square
or (for anything solid) a square within DOOR_CLEAR of a door, water, or a square
that already holds anything but its floor and ground overlays. Solid things keep
the square in front of them free. Nothing within EDGE squares of a cell edge, so a
cell is decided from its own squares alone.

Deterministic: every choice is a hash of world coordinates (splitmix64), never
Python's hash() or a shared random stream, so cells can be written in any order by
any number of processes.

Idempotent. The first write of a cell copies it to the backup folder; the record
(--state/written.json) holds each written cell's hash. A rerun reads every cell it
wrote from its backup, so twice gives the same bytes; a cell changed since this tool
wrote it stops the run (--force to start it from its backup anyway). Cells with
nothing left to place go back to their backup.
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
STATE = ROOT / "output" / "metro" / "street_life"
BACKUP = ROOT / "output" / "lot_backups" / "street_life"
PICTURE = ROOT / "output" / "metro" / "street_life_plan.png"
RESORT_WRITTEN = ROOT / "output" / "restamp" / "lake_resort_written.json"
RURAL_WRITTEN = ROOT / "output" / "metro" / "rural_life" / "written.json"
BUS_STOPS = TOOLS / "SpringfieldBusStops.lua"
CELL = 256
NONE = 0xFFFFFFFF
BLOCK = 64                 # a block is 64 x 64 squares; a cell holds 4 x 4
EDGE = 3                   # nothing within this of a cell edge
DOOR_CLEAR = 2             # nothing solid within this (Chebyshev) of a door square
ROAD_CLEAR = 1             # nothing solid on a road square or the square beside one, save hydrants and lights
MAX_WORKERS = 4            # the user's limit on this PC

# ---------------------------------------------------------------- ground classes

NOSQ, NAT, WALK, ROAD, LOT, DRIVE, FLOOR, ROOM, WATER = range(9)
GROUND_NAMES = ["none", "natural", "walk", "road", "lot", "drive", "floor", "room", "water"]
# flags
COVER = 1        # something on a level above
BUSY = 2         # holds a tile beyond its floor and ground overlays
CURB = 4         # a curb tile
DOORZ = 8        # within DOOR_CLEAR of a door
DOOR = 16        # a door (or door frame) square
STALL = 32       # inside a ParkingStall zone
TREE = 64        # a tree, bush or other plant
WALLED = 128     # holds a wall tile (an east or south outer wall stands on the square outside)
WALLONLY = 256   # holds nothing but its floor and wall pieces (a wall on its W or N edge, windows)
EAVES = 512      # only roof pieces above (a roof's edge over the square outside an east or south wall)
WALL_PIECES = ("walls_exterior", "walls_commercial", "walls_house", "walls_detailing", "walls_garage", "walls_burnt",
               "fixtures_windows", "overlay_grime_wall", "walls_decoration")

ASPHALT = ("blends_street_01", "floors_exterior_street")
WALK_FLOORS = ("floors_exterior_tilesandstone",)
# Tiles that are ground, not things: the floor blends and their overlays, road lines and cracks.
OVERLAY = ("blends_natural", "blends_grassoverlays", "blends_street", "floors_exterior", "street_trafficlines",
           "d_streetcracks", "overlay_grime_floor", "e_newgrass", "vegetation_groundcover", "d_plants", "d_floorleaves",
           "floors_overlay", "street_curbs")
PLANTS = ("vegetation_trees", "e_", "jumbo_tree", "vegetation_foliage", "vegetation_ornamental", "f_bushes", "f_",
          "vegetation_indoor")

# ---------------------------------------------------------------- vanilla tiles (newtiledefinitions names)

LITTER = [f"trash_01_{i}" for i in (*range(0, 13), *range(16, 54))]                    # 'Trash'
# Dumpsters: two squares; (first, second) along x for S/N, along y for E/W ('SpriteGridPos').
DUMPSTER = {"S": [("trashcontainers_01_10", "trashcontainers_01_11"), ("trashcontainers_01_14", "trashcontainers_01_15")],
            "E": [("trashcontainers_01_9", "trashcontainers_01_8"), ("trashcontainers_01_13", "trashcontainers_01_12")],
            "N": [("trashcontainers_01_30", "trashcontainers_01_31")],
            "W": [("trashcontainers_01_29", "trashcontainers_01_28")]}
DUMPSTER_TILES = {t for v in DUMPSTER.values() for pair in v for t in pair}
WHEELIE = {"S": "trashcontainers_01_0", "E": "trashcontainers_01_1", "N": "trashcontainers_01_2", "W": "trashcontainers_01_3"}
TRASH_CAN = "trashcontainers_01_16"              # the metal can ('Recycle Bin'), by houses
PUBLIC_BINS = ["trashcontainers_01_21", "trashcontainers_01_20", "trashcontainers_01_17"]   # public, round, barrel
GREY_BIN = {"S": "trashcontainers_01_18", "E": "trashcontainers_01_19"}
BIN_TILES = {*WHEELIE.values(), TRASH_CAN, *PUBLIC_BINS, *GREY_BIN.values()}
# Benches: (first, second) as for dumpsters. Park, Fancy Outdoors, Oakwood, Birchwood.
BENCH = {"S": [("furniture_seating_outdoor_01_0", "furniture_seating_outdoor_01_1"),
               ("furniture_seating_outdoor_01_11", "furniture_seating_outdoor_01_10"),
               ("furniture_seating_outdoor_01_20", "furniture_seating_outdoor_01_21"),
               ("furniture_seating_outdoor_01_32", "furniture_seating_outdoor_01_33")],
         "E": [("furniture_seating_outdoor_01_3", "furniture_seating_outdoor_01_2"),
               ("furniture_seating_outdoor_01_9", "furniture_seating_outdoor_01_8"),
               ("furniture_seating_outdoor_01_23", "furniture_seating_outdoor_01_22"),
               ("furniture_seating_outdoor_01_35", "furniture_seating_outdoor_01_34")],
         "N": [("furniture_seating_outdoor_01_4", "furniture_seating_outdoor_01_5"),
               ("furniture_seating_outdoor_01_12", "furniture_seating_outdoor_01_13")],
         "W": [("furniture_seating_outdoor_01_7", "furniture_seating_outdoor_01_6"),
               ("furniture_seating_outdoor_01_15", "furniture_seating_outdoor_01_14")]}
BENCH_TILES = {t for v in BENCH.values() for pair in v for t in pair}
PAYPHONE = {"E": "street_decoration_01_38", "S": "street_decoration_01_39", "W": "street_decoration_01_46",
            "N": "street_decoration_01_47"}
POSTBOX = {"S": "street_decoration_01_8", "E": "street_decoration_01_9", "N": "street_decoration_01_10",
           "W": "street_decoration_01_11"}                 # 'Public Mail'
MAILBOX_TILES = {f"street_decoration_01_{i}" for i in (18, 19, 20, 21)}   # a house's own
HYDRANT = "street_decoration_01_15"
LIGHT_POLE = "lighting_outdoor_01_16"
# The pole's head on the level above, by the way its arm reaches (vanilla: 8 N, 9 E, 10 S, 11 W).
LIGHT_HEAD = {"N": "lighting_outdoor_01_8", "E": "lighting_outdoor_01_9", "S": "lighting_outdoor_01_10",
              "W": "lighting_outdoor_01_11"}
POLE_HEADS = {f"lighting_outdoor_01_{i}" for i in (*range(8, 16), 18, 19)}   # on the level above a pole
POLES = {f"lighting_outdoor_01_{i}" for i in (0, 1, 2, 3, 4, 5, 16, 17, 52, 53, 54)}
# Wall lamps ('Outdoor Lamp'): Round, Antique, Modern, Fancy, Oval; a S lamp hangs on a N wall, an E lamp on a W wall.
WALL_LAMPS = {f"lighting_outdoor_01_{i}" for i in (*range(24, 42), 44, 45)}
PORCH_LAMP = {"S": ["lighting_outdoor_01_24", "lighting_outdoor_01_32", "lighting_outdoor_01_40"],
              "E": ["lighting_outdoor_01_25", "lighting_outdoor_01_33", "lighting_outdoor_01_41"]}
# Yard clutter.
GRILLS = ["appliances_cooking_01_35", "appliances_cooking_01_36", "appliances_cooking_01_37",
          "appliances_cooking_01_38", "appliances_cooking_01_39"]
LAWN_CHAIRS = {"S": ["furniture_seating_outdoor_01_17"], "E": ["furniture_seating_outdoor_01_16"],
               "N": ["furniture_seating_outdoor_01_18"], "W": ["furniture_seating_outdoor_01_19"]}
BEACH_CHAIR = {"S": ("furniture_seating_outdoor_01_25", "furniture_seating_outdoor_01_24"),   # y then y+1
               "E": ("furniture_seating_outdoor_01_26", "furniture_seating_outdoor_01_27"),   # x then x+1
               "N": ("furniture_seating_outdoor_01_29", "furniture_seating_outdoor_01_28"),
               "W": ("furniture_seating_outdoor_01_30", "furniture_seating_outdoor_01_31")}
CHAIR_TILES = {f"furniture_seating_outdoor_01_{i}" for i in range(16, 20)} | {
    f"furniture_seating_outdoor_01_{i}" for i in range(24, 32)}
# Picnic table, 2 x 2: the tiles at (x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1) ('SpriteGridPos').
PICNIC = {"S": ("camping_01_9", "camping_01_11", "camping_01_8", "camping_01_10"),
          "E": ("camping_01_15", "camping_01_14", "camping_01_12", "camping_01_13")}
DOGHOUSE = {"E": "location_farm_accesories_01_8", "S": "location_farm_accesories_01_9",
            "W": "location_farm_accesories_01_10", "N": "location_farm_accesories_01_11"}
# The charcoal kettle only: the gas grill's 'Jorge Foreguy' brand plays on the Foreman grill of 1994.
GRILL = {"": "appliances_cooking_01_35"}
ORNAMENTS = [{"S": "vegetation_ornamental_01_24", "E": "vegetation_ornamental_01_25",      # flamingo
              "W": "vegetation_ornamental_01_26", "N": "vegetation_ornamental_01_27"},
             {"S": "vegetation_ornamental_01_40", "E": "vegetation_ornamental_01_41",      # pecking flamingo
              "W": "vegetation_ornamental_01_42", "N": "vegetation_ornamental_01_43"},
             {"S": "vegetation_ornamental_01_48", "E": "vegetation_ornamental_01_49",      # gnome
              "W": "vegetation_ornamental_01_56", "N": "vegetation_ornamental_01_57"},
             {"": "vegetation_ornamental_01_50"}, {"": "vegetation_ornamental_01_51"}]     # bird baths

# The families counted and placed, and the tiles that make each one (a square counts once).
FAMILY_TILES = {
    "litter": set(LITTER),
    "dumpster": DUMPSTER_TILES,
    "bin": BIN_TILES,
    "bench": BENCH_TILES,
    "payphone": set(PAYPHONE.values()),
    "postbox": set(POSTBOX.values()),
    "mailbox": MAILBOX_TILES,
    "hydrant": {HYDRANT},
    "light": {LIGHT_POLE, "lighting_outdoor_01_17"},           # street lights: the tall poles with a head above
    "lamppost": POLES - {LIGHT_POLE, "lighting_outdoor_01_17"},  # yard, park and plaza lamp posts
    "porchlight": WALL_LAMPS,
    "grill": {f"appliances_cooking_01_{i}" for i in (35, 36, 37, 38, 39, 44, 45, 46, 47)},
    "chair": CHAIR_TILES,
    "picnic": {f"camping_01_{i}" for i in range(8, 16)},
    "doghouse": {f"location_farm_accesories_01_{i}" for i in (8, 9, 10, 11)},
    "ornament": {f"vegetation_ornamental_01_{i}" for i in (24, 25, 26, 27, 40, 41, 42, 43, 48, 49, 50, 51, 56, 57)},
}
FAMILIES = list(FAMILY_TILES)
# Two-square things count as one.
SQUARES_PER = {"dumpster": 2, "bench": 2, "picnic": 4}
TILE_FAMILY = {t: f for f, ts in FAMILY_TILES.items() for t in ts}

KINDS = ("downtown", "strip", "residential")

# ---------------------------------------------------------------- vanilla's densities (measured, not guessed)
# street_life.py --survey on vanilla's Muldraugh, KY map, every cell with 10 or more buildings
# (215 cells: Louisville, West Point, Muldraugh, Riverside, Rosewood, March Ridge, Echo Creek,
# Irvington, Brandenburg, Ekron ...); the full result is output/metro/street_life/vanilla_survey.json.
# Things per km2 of each block kind, and per house (yard things, porch lights) of houses whose
# footprint centre lies in such blocks. Counted on roomless, uncovered ground squares; porch
# lights on a house and the squares round it; a dumpster, bench or picnic table once.
# Vanilla's downtown sample is small (0.28 km2, Louisville): it has no hydrants or payphones.
VANILLA = {
    "downtown": {  # 68 blocks, 0.279 km2, houses 10
        "per_km2": {"litter": 1971.1, "dumpster": 102.3, "bin": 57.4, "bench": 373.4, "payphone": 0.0,
                    "postbox": 18.0, "hydrant": 0.0, "light": 962.2, "lamppost": 219.0, "mailbox": 0.0},
        "per_house": {"grill": 0.2, "chair": 0.0, "picnic": 0.2, "doghouse": 0.0,
                      "ornament": 0.0, "porchlight": 1.7, "mailbox": 0.0, "bin": 1.6}},
    "strip": {  # 592 blocks, 2.425 km2, houses 298
        "per_km2": {"litter": 1841.4, "dumpster": 141.0, "bin": 253.2, "bench": 335.7, "payphone": 9.5,
                    "postbox": 16.9, "hydrant": 73.0, "light": 624.0, "lamppost": 205.8, "mailbox": 85.4},
        "per_house": {"grill": 0.225, "chair": 2.07, "picnic": 0.389, "doghouse": 0.087,
                      "ornament": 0.188, "porchlight": 1.809, "mailbox": 0.695, "bin": 2.06}},
    "residential": {  # 913 blocks, 3.74 km2, houses 2874
        "per_km2": {"litter": 1075.2, "dumpster": 33.6, "bin": 319.5, "bench": 173.8, "payphone": 1.6,
                    "postbox": 34.2, "hydrant": 41.7, "light": 592.8, "lamppost": 158.3, "mailbox": 430.0},
        "per_house": {"grill": 0.197, "chair": 1.53, "picnic": 0.128, "doghouse": 0.137,
                      "ornament": 0.209, "porchlight": 1.826, "mailbox": 0.559, "bin": 0.416}},
}
# Litter tiles weighted by how often vanilla's town cells lay each on roomless ground.
LITTER_WEIGHTS = [("trash_01_0", 368), ("trash_01_1", 192), ("trash_01_2", 376), ("trash_01_3", 246),
("trash_01_4", 301), ("trash_01_5", 271), ("trash_01_6", 300), ("trash_01_7", 359), ("trash_01_8", 318),
("trash_01_9", 248), ("trash_01_10", 176), ("trash_01_11", 290), ("trash_01_12", 258), ("trash_01_16", 398),
("trash_01_17", 276), ("trash_01_18", 255), ("trash_01_19", 138), ("trash_01_20", 117), ("trash_01_21", 71),
("trash_01_22", 106), ("trash_01_23", 120), ("trash_01_24", 136), ("trash_01_25", 143), ("trash_01_26", 137),
("trash_01_27", 117), ("trash_01_28", 160), ("trash_01_29", 133), ("trash_01_30", 174), ("trash_01_31", 130),
("trash_01_32", 173), ("trash_01_33", 151), ("trash_01_34", 199), ("trash_01_35", 126), ("trash_01_36", 95),
("trash_01_37", 101), ("trash_01_38", 125), ("trash_01_39", 113), ("trash_01_40", 142), ("trash_01_41", 189),
("trash_01_42", 87), ("trash_01_43", 120), ("trash_01_44", 138), ("trash_01_45", 118), ("trash_01_46", 127),
("trash_01_47", 89), ("trash_01_48", 137), ("trash_01_49", 120), ("trash_01_50", 116), ("trash_01_51", 176),
("trash_01_52", 160), ("trash_01_53", 154)]
LITTER_TOTAL = sum(w for _, w in LITTER_WEIGHTS)

# ---------------------------------------------------------------- buildings and blocks

HOUSE_ROOMS = {"bedroom", "livingroom", "kidsbedroom", "kitchen", "diningroom", "laundry"}
FLAT_ROOMS = {"apartment", "apartmentlobby"}
WORKS_HINTS = ("factory", "warehouse", "industrial", "shipping", "storageunit", "metalshop", "sawmill",
               "machinery", "plant", "foundry", "distillery", "brewery", "bottling")
FLAT_FOOTPRINT = 320       # a dwelling with more ground floor than this is a block of flats
FLAT_BEDROOMS = 4          # ... or with this many bedrooms on all its levels
# Block kinds, from the ground-floor rooms within one block of the block (clipped to the cell).
DOWNTOWN_COVER = 0.28      # built-over share for downtown
TOWN_COVER = 0.05          # ... for a strip or a residential block
MAJORITY = 0.5             # the share of the footprint shops/works (or homes) must hold


SHED_ROOMS = {"shed", "garage", "garagestorage", "storage", "closet", "bathroom", "empty", "carport", "toolshed",
              "hall", "laundry", "pool", "poolhouse", "greenhouse", "storageunit"}
SHED_FOOTPRINT = 120       # a building of only such rooms, no bigger than this, is an outbuilding


def building_class(rooms: list[dict]) -> str:
    """house, flats, shed (a yard's outbuilding), shop (shops, offices, civic) or works, by its rooms."""
    names = [r["name"] for r in rooms]
    homes = sum(1 for n in names if n in HOUSE_ROOMS)
    foot = sum(w * h for r in rooms if r["z"] == 0 for _, _, w, h in r["rects"])
    if not homes and foot <= SHED_FOOTPRINT and all(n in SHED_ROOMS for n in names):
        return "shed"
    if any(n in FLAT_ROOMS for n in names):
        return "flats"
    if homes and homes * 2 >= len(names) * 0.5:
        beds = sum(1 for n in names if n in ("bedroom", "kidsbedroom"))
        return "flats" if foot > FLAT_FOOTPRINT or beds >= FLAT_BEDROOMS * 2 else "house"
    works = sum(1 for n in names if any(k in n for k in WORKS_HINTS))
    return "works" if works * 2 >= len(names) else "shop"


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


def mix_grid(xs: np.ndarray, ys: np.ndarray, salt: int) -> np.ndarray:
    """A vectorised per-square hash in [0, 1)."""
    with np.errstate(over="ignore"):
        z = (xs.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)) ^ (ys.astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F))
        z ^= np.uint64(salt & M64)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        z = z ^ (z >> np.uint64(31))
    return (z >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def salt_of(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "little")


def stoch_round(x: float, *key: int) -> int:
    """x rounded up with probability frac(x), by hash: unbiased over many cells."""
    n = int(np.floor(x))
    return n + (1 if frac(*key) < x - n else 0)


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
    for hp in Path(folder).glob("*.lotheader"):
        m = re.fullmatch(r"(-?\d+)_(-?\d+)", hp.stem)
        if m and (Path(folder) / f"world_{hp.stem}.lotpack").exists():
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


def load_zone_rects(objects: Path, kinds=("ParkingStall", "Nav")) -> dict:
    """{type: [(x, y, w, h)]} of the zone types asked, level 0."""
    out = {k: [] for k in kinds}
    if not objects.exists():
        return out
    text = objects.read_text(encoding="utf-8", errors="replace")
    for kind, x, y, w, h in re.findall(
            r'type = "(\w+)", x = (-?\d+), y = (-?\d+), z = 0, width = (\d+), height = (\d+)', text):
        if kind in out:
            out[kind].append((int(x), int(y), int(w), int(h)))
    return out


def index_rects(rects: list) -> dict:
    """{cell: [rect]} for every cell a rect (x, y, w, h) touches."""
    out = defaultdict(list)
    for r in rects:
        x, y, w, h = r
        for cx in range(x // CELL, (x + w - 1) // CELL + 1):
            for cy in range(y // CELL, (y + h - 1) // CELL + 1):
                out[(cx, cy)].append(tuple(r))
    return out


def bus_stops(path: Path = BUS_STOPS) -> list[dict]:
    """The stops of SpringfieldBusStops.lua: id, x, y and the booth (x, y, facing) when given."""
    if not path.exists():
        return []
    out = []
    for m in re.finditer(r'\{\s*"([\w]+)",\s*"[^"]*",\s*(\d+),\s*(\d+),\s*\{[^}]*\},\s*[-\d.]+,\s*[-\d.]+'
                         r'(?:,\s*\{\s*(\d+),\s*(\d+),\s*"([NESW])"\s*\})?', path.read_text(encoding="utf-8")):
        sid, x, y, bx, by, f = m.groups()
        out.append({"id": sid, "x": int(x), "y": int(y),
                    "booth": [int(bx), int(by), f] if bx else None})
    return out


# ---------------------------------------------------------------- one cell's ground

def runs(mask: np.ndarray, axis: int) -> np.ndarray:
    """For each True square the length of its run of True along the axis (1 = x, 0 = y)."""
    m = mask if axis == 1 else mask.T
    out = np.zeros(m.shape, np.int32)
    for i in range(m.shape[0]):
        row = m[i]
        if not row.any():
            continue
        d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
        starts = np.nonzero(d == 1)[0]
        ends = np.nonzero(d == -1)[0]
        for a, b in zip(starts, ends):
            out[i, a:b] = b - a
    return out if axis == 1 else out.T


def grow(mask: np.ndarray, r: int) -> np.ndarray:
    """Squares within r (Chebyshev) of a True square."""
    out = mask.copy()
    if r <= 0:
        return out
    acc = mask.copy()
    for _ in range(r):
        a = acc.copy()
        a[1:, :] |= acc[:-1, :]
        a[:-1, :] |= acc[1:, :]
        a[:, 1:] |= acc[:, :-1]
        a[:, :-1] |= acc[:, 1:]
        a[1:, 1:] |= acc[:-1, :-1]
        a[:-1, :-1] |= acc[1:, 1:]
        a[1:, :-1] |= acc[:-1, 1:]
        a[:-1, 1:] |= acc[1:, :-1]
        acc = a
    return acc


def label(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """4-connected components (no scipy): labels and count."""
    lab = np.zeros(mask.shape, np.int32)
    n = 0
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if lab[y0, x0]:
            continue
        n += 1
        stack = [(y0, x0)]
        lab[y0, x0] = n
        while stack:
            y, x = stack.pop()
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < mask.shape[0] and 0 <= xx < mask.shape[1] and mask[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n
                    stack.append((yy, xx))
    return lab, n


ROAD_RUN = 30       # an asphalt run this long ...
ROAD_WIDTH = 14     # ... no wider than this across is a street
DRIVE_AREA = 160    # off-street asphalt in pieces smaller than this, or ...
DRIVE_WIDTH = 4     # ... no wider than this, is a drive


class Ground:
    """One cell's ground floor, read from its header and pack: classes, flags, things, rooms."""

    def __init__(self, h: dict, sq: dict, ck, zones: dict | None = None):
        self.h, self.sq, self.ck = h, sq, tuple(ck)
        zones = zones or {}
        names = h["names"]
        bx, by = ck[0] * CELL, ck[1] * CELL
        self.bx, self.by = bx, by
        g = np.zeros((CELL, CELL), np.uint8)
        fl = np.zeros((CELL, CELL), np.uint16)
        fam = np.full((CELL, CELL), -1, np.int8)
        trafficline = np.zeros((CELL, CELL), bool)
        doors = []
        walls_w = np.zeros((CELL, CELL), bool)
        walls_n = np.zeros((CELL, CELL), bool)
        win = np.zeros((CELL, CELL), bool)
        # tile name -> (floor class, flags) once per name
        fidx = {f: i for i, f in enumerate(FAMILIES)}
        kind_of = []
        for n in names:
            if n.startswith(ASPHALT):
                c = ROAD
            elif n.startswith(WALK_FLOORS):
                c = WALK
            elif n.startswith("blends_natural_02"):
                c = WATER
            elif n.startswith(("blends_natural", "floors_exterior")):
                c = NAT if n.startswith("blends_natural") else WALK
            else:
                c = FLOOR
            f = 0
            if n.startswith("street_curbs"):
                f |= CURB
            if (n.startswith("fixtures_doors") and not n.startswith("fixtures_doors_fences")) or n in DOOR_TILES:
                f |= DOOR
            if not n.startswith(OVERLAY):
                f |= BUSY
            if n.startswith(PLANTS):
                f |= TREE
            if n.startswith(("walls_", "fencing_", "fixtures_railings")):
                f |= WALLED
            kind_of.append((c, f, fidx.get(TILE_FAMILY.get(n, ""), -1), n.startswith("street_trafficlines")))
        upper, roofed = set(), set()
        heads = {i for i, n in enumerate(names) if n in POLE_HEADS}
        roofs = {i for i, n in enumerate(names) if n.startswith("roofs_")}
        for (x, y, z), v in sq.items():
            if z > 0 and len(v) > 1 and not all(i in heads for i in v[1:]):
                if all(i in roofs for i in v[1:]):
                    roofed.add((x, y))      # eaves: only roof pieces above
                else:
                    upper.add((x, y))       # a street light's own head does not cover its pole
        roofed -= upper
        self.upper = upper
        for (x, y, z), v in sq.items():
            if z != 0 or len(v) < 2:
                continue
            ids = [i for i in v[1:] if i < len(names)]
            if not ids:
                continue
            g[y, x] = kind_of[ids[0]][0]
            flags = 0
            wallish = other = False
            for k, i in enumerate(ids):
                c, f, fi, tl = kind_of[i]
                if k == 0 and (c != FLOOR or names[i].startswith("floors_")):
                    flags |= f & (CURB | TREE)         # the square's own floor
                else:
                    flags |= f
                    if names[i].startswith(WALL_PIECES) and not f & DOOR:
                        wallish = True
                    elif f & BUSY:
                        other = True
                    if c == ROAD and g[y, x] in (NAT, WALK, FLOOR):
                        g[y, x] = ROAD          # an asphalt blend over grass is asphalt
                    if fi >= 0:
                        fam[y, x] = fi
                    if tl:
                        trafficline[y, x] = True
                if f & DOOR:
                    doors.append((x, y))
                name = names[i]
                if name.startswith("fixtures_windows"):
                    win[y, x] = True
                if name.startswith(("walls_", "fixtures_doors", "fixtures_windows")):
                    side = WALL_SIDE.get(name)
                    if side == "W":
                        walls_w[y, x] = True
                    elif side == "N":
                        walls_n[y, x] = True
            if wallish and not other:
                flags |= WALLONLY
            fl[y, x] = flags
            if (x, y) in upper:
                fl[y, x] |= COVER
            elif (x, y) in roofed:
                fl[y, x] |= EAVES
        # rooms (header rects) and buildings
        room = np.zeros((CELL, CELL), bool)
        bidx = np.full((CELL, CELL), -1, np.int32)
        self.buildings = []
        room_b = {}
        for bi, ids in enumerate(h["buildings"]):
            for i in ids:
                room_b[i] = bi
        for bi, ids in enumerate(h["buildings"]):
            rooms = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
            if not rooms:
                continue
            cls = building_class(rooms)
            n0 = 0
            for r in rooms:
                if r["z"] != 0:
                    continue
                for a, b, w, hh in r["rects"]:
                    if w <= 0 or hh <= 0:
                        continue
                    room[b:b + hh, a:a + w] = True
                    bidx[b:b + hh, a:a + w] = len(self.buildings)
                    n0 += w * hh
            if n0:
                self.buildings.append({"bi": bi, "cls": cls, "foot": n0})
        for i, r in enumerate(h["rooms"]):
            if r["z"] == 0 and i not in room_b:
                for a, b, w, hh in r["rects"]:
                    room[b:b + hh, a:a + w] = True
        g[room] = ROOM
        fl[room] |= BUSY
        # zones
        for x, y, w, hh in zones.get("ParkingStall", []):
            a0, b0 = max(x - bx, 0), max(y - by, 0)
            a1, b1 = min(x + w - bx, CELL), min(y + hh - by, CELL)
            if a1 > a0 and b1 > b0:
                fl[b0:b1, a0:a1] |= STALL
        nav = np.zeros((CELL, CELL), bool)
        for x, y, w, hh in zones.get("Nav", []):
            a0, b0 = max(x - bx, 0), max(y - by, 0)
            a1, b1 = min(x + w - bx, CELL), min(y + hh - by, CELL)
            if a1 > a0 and b1 > b0:
                nav[b0:b1, a0:a1] = True
        # asphalt: streets (long and narrow runs, Nav zones, lane lines), drives (small or narrow
        # pieces off the street), the rest lots and alleys
        asph = g == ROAD
        rx, ry = runs(asph, 1), runs(asph, 0)
        street = asph & (((rx >= ROAD_RUN) & (ry <= ROAD_WIDTH)) | ((ry >= ROAD_RUN) & (rx <= ROAD_WIDTH)))
        street |= asph & (nav | trafficline)
        if zones.get("hier") is not None:
            street |= asph & zones["hier"]
        off = asph & ~street
        lab, n = label(off)
        if n:
            sizes = np.bincount(lab.ravel(), minlength=n + 1)
            small = sizes[lab] < DRIVE_AREA
            narrow = (np.minimum(rx, ry) <= DRIVE_WIDTH)
            # a piece is a drive when it is small, or when most of it is narrow
            nar = np.bincount(lab.ravel(), weights=narrow.ravel().astype(float), minlength=n + 1)
            mostly = (nar / np.maximum(sizes, 1))[lab] > 0.6
            g[off & (small | mostly)] = DRIVE
            g[off & ~(small | mostly)] = LOT
        g[street] = ROAD
        self.g, self.fl, self.fam = g, fl, fam
        self.room, self.bidx = room, bidx
        self.walls_w, self.walls_n, self.win = walls_w, walls_n, win
        door = np.zeros((CELL, CELL), bool)
        for x, y in doors:
            door[y, x] = True
        self.door = door
        self.fl[door] |= DOOR
        self.fl[grow(door, DOOR_CLEAR)] |= DOORZ
        houses = np.zeros(len(self.buildings) + 1, bool)
        for k, b in enumerate(self.buildings):
            houses[k] = b["cls"] == "house"
        self.house_mask = houses[self.bidx] & (self.bidx >= 0)
        self.house_ring = grow(self.house_mask, 1)    # a house and the squares round it (its outer walls)

    # -------------------------------------------------------------- blocks

    def blocks(self) -> list[list[str | None]]:
        """The kind of each 64 x 64 block, [bj][bi], from the rooms within one block of it."""
        nb = CELL // BLOCK
        cls_area = np.zeros((4, nb, nb))          # shop, works, house (and sheds), flats
        order = {"shop": 0, "works": 1, "house": 2, "shed": 2, "flats": 3}
        bmap = np.full(len(self.buildings), 0, np.int32)
        for k, b in enumerate(self.buildings):
            bmap[k] = order[b["cls"]]
        for j in range(nb):
            for i in range(nb):
                sub = self.bidx[j * BLOCK:(j + 1) * BLOCK, i * BLOCK:(i + 1) * BLOCK]
                v = sub[sub >= 0]
                if v.size:
                    cls_area[:, j, i] = np.bincount(bmap[v], minlength=4)
        out = []
        for j in range(nb):
            row = []
            for i in range(nb):
                j0, j1, i0, i1 = max(0, j - 1), min(nb, j + 2), max(0, i - 1), min(nb, i + 2)
                a = cls_area[:, j0:j1, i0:i1].sum(axis=(1, 2))
                area = (j1 - j0) * (i1 - i0) * BLOCK * BLOCK
                foot = a.sum()
                cover = foot / area
                com = (a[0] + a[1]) / foot if foot else 0
                res = (a[2] + a[3]) / foot if foot else 0
                if cover >= DOWNTOWN_COVER and com >= MAJORITY:
                    row.append("downtown")
                elif com >= MAJORITY and cover >= TOWN_COVER:
                    row.append("strip")
                elif res >= MAJORITY and cover >= TOWN_COVER:
                    row.append("residential")
                else:
                    row.append(None)
            out.append(row)
        return out


WALL_SIDE: dict[str, str] = {}
DOOR_TILES: set[str] = set()
DOOR_KEYS = {"DoorWallW", "DoorWallN", "doorW", "doorN", "doorFrW", "doorFrN"}


def load_wall_sides() -> None:
    """Which edge each wall, door and window tile stands on (polish_house_lots.load_flags), and
    which tiles are doors or doorways (newtiledefinitions: DoorWall, door or doorFr on an edge)."""
    if WALL_SIDE:
        return
    try:
        WALL_SIDE.update(p.load_flags())
    except OSError:
        return
    file, sizex, depth, xy, got = None, 8, 0, (0, 0), False
    for line in p.TILES.open(encoding="latin-1"):
        raw = line.strip()
        if raw == "{":
            depth += 1
            if depth == 2:
                xy, got = (0, 0), False
            continue
        if raw == "}":
            if depth == 2 and got and file:
                DOOR_TILES.add(f"{file}_{xy[0] + xy[1] * sizex}")
            depth -= 1
            continue
        key, _, value = raw.partition("=")
        key, value = key.strip(), value.strip()
        if depth == 1 and key == "file":
            file = value
        elif depth == 1 and key == "size":
            sizex = int(value.split(",")[0])
        elif depth == 2 and key == "xy":
            a, b = value.split(",")
            xy = (int(a), int(b))
        elif depth == 2 and key in DOOR_KEYS:
            got = True


# ---------------------------------------------------------------- placement (per cell)

DIRS = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
KIND_ID = {None: 0, "downtown": 1, "strip": 2, "residential": 3}
# Least distance (Chebyshev) between two of a family, in squares: the 10th percentile of each
# family's nearest neighbour over the vanilla town blocks (a third of the 215 survey cells).
# Vanilla sets dumpsters, benches, bins and phones in pairs and rows, so theirs are short.
SPACING = {"litter": 1, "dumpster": 3, "bin": 2, "bench": 6, "payphone": 2, "postbox": 50,
           "hydrant": 20, "light": 10, "chair": 1, "picnic": 3, "doghouse": 10, "ornament": 2, "grill": 9,
           "porchlight": 1}
PER_HOUSE = ("grill", "chair", "picnic", "doghouse", "ornament", "porchlight")
PLACED = ("dumpster", "bench", "payphone", "postbox", "hydrant", "light", "bin", "grill", "picnic", "doghouse",
          "chair", "ornament", "porchlight", "litter")
NOT_PLACED = ("mailbox", "lamppost")       # measured; mailboxes are restamp's and KnoxMap's, lamp posts yard decor
YARD_NEAR = 6           # yard things stand within this of their house
BACK_YARD = 6           # ... and at least this far from the street (front yard ornaments: closer)
STOREFRONT = 10         # a street bench stands within this of a shop or a block of flats


def shift(a: np.ndarray, dx: int, dy: int, fill=False) -> np.ndarray:
    """b[y, x] = a[y + dy, x + dx] (outside the cell: fill)."""
    b = np.full(a.shape, fill, a.dtype)
    H, W = a.shape
    ys0, ys1 = max(0, -dy), min(H, H - dy)
    xs0, xs1 = max(0, -dx), min(W, W - dx)
    b[ys0:ys1, xs0:xs1] = a[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx]
    return b


def distance(mask: np.ndarray, cap: int) -> np.ndarray:
    """Chebyshev distance to the nearest True square, capped at cap."""
    d = np.full(mask.shape, cap, np.int16)
    acc = mask.copy()
    d[acc] = 0
    for r in range(1, cap):
        acc = grow(acc, 1)
        d[acc & (d == cap)] = r
    return d


_SQUARE: dict | None = None


def square_mask(ck) -> np.ndarray | None:
    """[y, x] True on Park Central Square's squares in cell ck (build_square.layout(), world
    tiles = cell * 256 + square): street_life leaves the plaza to build_square (full post
    run 2026-11-22: the ledger refused litter and a lamp on two of its squares)."""
    global _SQUARE
    if _SQUARE is None:
        import build_square
        _SQUARE = {}
        for wx, wy in build_square.layout()["area"]:
            m = _SQUARE.setdefault((wx // CELL, wy // CELL), np.zeros((CELL, CELL), bool))
            m[wy % CELL, wx % CELL] = True
    return _SQUARE.get(tuple(ck))


class Placer:
    """Decides what one cell gets. Everything is in cell squares; items are {(x, y, z): [tiles]}."""

    def __init__(self, G: Ground, kinds: list, ck, stops: list | None = None, parks: np.ndarray | None = None):
        self.G, self.ck = G, tuple(ck)
        g, fl = G.g, G.fl
        self.kinds = kinds
        km = np.zeros((CELL, CELL), np.int8)
        for j in range(CELL // BLOCK):
            for i in range(CELL // BLOCK):
                km[j * BLOCK:(j + 1) * BLOCK, i * BLOCK:(i + 1) * BLOCK] = KIND_ID[kinds[j][i]]
        self.km = km
        inner = np.zeros((CELL, CELL), bool)
        inner[EDGE:CELL - EDGE, EDGE:CELL - EDGE] = True
        ground_ok = np.isin(g, (NAT, WALK, LOT, FLOOR))
        hard = (fl & (BUSY | COVER | STALL | CURB | DOOR | TREE)) != 0
        self.road = g == ROAD
        self.road_d = distance(self.road, 16)
        self.drive_near = grow(g == DRIVE, 1)
        self.paved = np.isin(g, (WALK, LOT, FLOOR))
        self.inner = inner
        self.flat = inner & ground_ok & ~hard                            # anything flat (litter)
        self.free = self.flat & ((fl & DOORZ) == 0) & (self.road_d > ROAD_CLEAR) & ~self.drive_near   # solid things
        wall_sq = inner & ground_ok & ((fl & WALLONLY) != 0) & ((fl & (COVER | STALL | CURB | DOOR | TREE | DOORZ)) == 0)
        self.wall_sq = wall_sq & (self.road_d > ROAD_CLEAR) & ~self.drive_near
        self.walkable = np.isin(g, (NAT, WALK, LOT, FLOOR, DRIVE)) & ((fl & BUSY) == 0)
        self.parks = parks if parks is not None else np.zeros((CELL, CELL), bool)
        cls = np.array([b["cls"] for b in G.buildings] + ["none"])
        self.bcls = np.where(G.bidx >= 0, cls[G.bidx], "none")
        self.host = np.isin(self.bcls, ("shop", "works", "flats"))       # dumpsters stand by these
        self.shop = self.bcls == "shop"
        self.house = self.bcls == "house"
        self.taken = np.zeros((CELL, CELL), bool)
        keep = square_mask(self.ck)          # build_square's plaza: its own paving, lamps and props
        if keep is not None:
            self.taken |= keep
            self.flat &= ~keep
            self.free &= ~keep
            self.wall_sq &= ~keep
        self.items: dict = {}
        self.near: dict = {}
        self.placed = Counter()
        self.stops = stops or []
        self.notes = Counter()

    # -------------------------------------------------------------- helpers

    def near_mask(self, fam: str) -> np.ndarray:
        if fam not in self.near:
            fi = FAMILIES.index(fam)
            self.near[fam] = grow(self.G.fam == fi, SPACING.get(fam, 1) - 1) if SPACING.get(fam, 1) > 1 else (self.G.fam == fi)
        return self.near[fam]

    def order(self, cand: np.ndarray, salt: str) -> list[tuple[int, int]]:
        ys, xs = np.nonzero(cand)
        if not ys.size:
            return []
        h = mix_grid(xs + self.G.bx, ys + self.G.by, salt_of(salt))
        k = np.argsort(h, kind="stable")
        return list(zip(xs[k].tolist(), ys[k].tolist()))

    def ok(self, squares, fam: str, spaced: bool = True) -> bool:
        for x, y in squares:
            if not (0 <= x < CELL and 0 <= y < CELL) or self.taken[y, x] or (spaced and self.near_mask(fam)[y, x]):
                return False
        return True

    def put(self, fam: str, tiles: dict, kind: str) -> None:
        """tiles {(x, y, z): tile}; marks the squares taken and the family's spacing."""
        r = SPACING.get(fam, 1) - 1
        nm = self.near_mask(fam)
        for (x, y, z), t in tiles.items():
            self.items.setdefault((x, y, z), []).append(t)
            if z == 0:
                self.taken[y, x] = True
                if r >= 0:
                    nm[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = True
        n = sum(1 for q in tiles if q[2] == 0)
        self.placed[(fam, kind)] += n if fam in ("litter", "chair") else 1

    def facing_road(self, x: int, y: int, reach: int = 3) -> str | None:
        best = None
        for d, (dx, dy) in sorted(DIRS.items()):
            for r in range(1, reach + 1):
                X, Y = x + dx * r, y + dy * r
                if 0 <= X < CELL and 0 <= Y < CELL and self.road[Y, X]:
                    if best is None or r < best[0]:
                        best = (r, d)
                    break
        return best[1] if best else None

    def front_clear(self, squares, d: str) -> bool:
        dx, dy = DIRS[d]
        for x, y in squares:
            X, Y = x + dx, y + dy
            if not (0 <= X < CELL and 0 <= Y < CELL) or (X, Y) in squares:
                continue
            if self.taken[Y, X] or not self.walkable[Y, X] or self.road[Y, X]:
                return False
        return True

    # -------------------------------------------------------------- families

    def dumpsters(self, n: int, kmask: np.ndarray, kind: str) -> int:
        """Backed onto a shop's, works' or flats' wall, on paved ground, behind or beside it."""
        if n <= 0:
            return 0
        G = self.G
        by_paved = self.paved | ((G.g == NAT) & grow(self.paved | (G.g == DRIVE), 3))
        base = kmask & by_paved & (self.road_d >= 3)
        spot = (self.free | self.wall_sq) & base
        cands = []
        for d in ("S", "E", "N", "W"):
            if d in ("S", "N"):
                second = shift(spot, 1, 0)
                back = (0, -1) if d == "S" else (0, 1)
                wall_ok = G.walls_n | ~self.wall_sq if d == "S" else ~self.wall_sq
            else:
                second = shift(spot, 0, 1)
                back = (-1, 0) if d == "E" else (1, 0)
                wall_ok = G.walls_w | ~self.wall_sq if d == "E" else ~self.wall_sq
            host = shift(self.host, *back)
            o = (1, 0) if d in ("S", "N") else (0, 1)
            host2 = shift(host, *o)
            w2 = shift(wall_ok, *o, True)
            c = spot & second & host & host2 & wall_ok & w2
            cands += [(x, y, d) for x, y in self.order(c, f"dumpster{d}")]

        def on_paving(t):
            x, y, d = t
            x2, y2 = (x + 1, y) if d in "SN" else (x, y + 1)
            return bool(self.paved[y, x] and self.paved[y2, x2])

        # on paved ground first, then on the grass beside a car park or a drive
        cands.sort(key=lambda t: (not on_paving(t), frac(t[0] + G.bx, t[1] + G.by, salt_of("dumpster"))))
        done = 0
        for x, y, d in cands:
            if done >= n:
                break
            o = (1, 0) if d in ("S", "N") else (0, 1)
            sqs = [(x, y), (x + o[0], y + o[1])]
            if not self.ok(sqs, "dumpster") or not self.front_clear(sqs, d):
                continue
            pairs = DUMPSTER[d]
            a, b = pairs[mix(x + G.bx, y + G.by, 7) % len(pairs)]
            self.put("dumpster", {(*sqs[0], 0): a, (*sqs[1], 0): b}, kind=kind)
            done += 1
        return done

    def bench_at(self, x: int, y: int, d: str, kind: str | None, style: int | None = None) -> bool:
        o = (1, 0) if d in ("S", "N") else (0, 1)
        sqs = [(x, y), (x + o[0], y + o[1])]
        for X, Y in sqs:
            if not (0 <= X < CELL and 0 <= Y < CELL) or not (self.free[Y, X] or (self.flat[Y, X] and kind == "stop")):
                return False
        if not self.ok(sqs, "bench", spaced=kind != "stop") or not self.front_clear(sqs, d):
            return False
        pairs = BENCH[d]
        a, b = pairs[(style if style is not None else mix(x + self.G.bx, y + self.G.by, 5)) % len(pairs)]
        self.put("bench", {(*sqs[0], 0): a, (*sqs[1], 0): b}, kind=kind)
        return True

    def stop_benches(self) -> int:
        """Two benches beside each bus stop's booth, along the kerb, facing the street."""
        done = 0
        for st in self.stops:
            bxw, byw, f = st["booth"] if st.get("booth") else (st["x"], st["y"], None)
            x, y = bxw - self.G.bx, byw - self.G.by
            if not (EDGE <= x < CELL - EDGE and EDGE <= y < CELL - EDGE):
                continue
            f = f or self.facing_road(x, y, 4) or "S"
            along = (1, 0) if f in ("S", "N") else (0, 1)
            got = 0
            self.taken[y, x] = True                     # the booth's own square
            for r in (2, 3, -3, -4, 4, 5, -5, -6, 6, 7):
                for back in (0, 1):
                    bxx = x + along[0] * r - DIRS[f][0] * back
                    byy = y + along[1] * r - DIRS[f][1] * back
                    if got < 2 and self.bench_at(bxx, byy, f, "stop", style=0):
                        got += 1
                        break
            self.notes["stop_benches"] += got
            if got < 2:
                self.notes["stops_short"] += 1
            done += got
        return done

    def street_benches(self, n: int, kmask: np.ndarray, kind: str) -> int:
        """On walks facing the street, near shop fronts (downtown, strip) or by flats, civic
        buildings and in parks (residential)."""
        if n <= 0:
            return 0
        done = 0
        if kind == "residential":
            nearb = grow(self.host, 5) & ~grow(self.host, 1)
            cand = kmask & self.free & (self.parks | nearb)
            first = self.order(cand & self.parks, "bench_park") + self.order(cand & ~self.parks, "bench_res")
            for x, y in first:
                if done >= n:
                    break
                d = self.facing_road(x, y, 12) or "SENW"[mix(x + self.G.bx, y + self.G.by, 3) % 4]
                if self.bench_at(x, y, d, kind):
                    done += 1
            return done
        cand = kmask & self.free & (self.road_d == 2) & grow(self.host, STOREFRONT)
        for x, y in self.order(cand, "bench_street"):
            if done >= n:
                break
            d = self.facing_road(x, y, 2)
            if d and self.bench_at(x, y, d, kind):
                done += 1
        return done

    def wall_things(self, fam: str, n: int, kmask: np.ndarray, kind: str, host: np.ndarray, tiles: dict) -> int:
        """One-square things against a building's outer wall (payphones), facing out."""
        if n <= 0:
            return 0
        G = self.G
        cands = []
        for d in ("E", "S", "W", "N"):
            back = {"E": (-1, 0), "S": (0, -1), "W": (1, 0), "N": (0, 1)}[d]
            h = shift(host, *back)
            if d == "E":
                spot = (self.wall_sq & G.walls_w & ~G.win) | self.free
            elif d == "S":
                spot = (self.wall_sq & G.walls_n & ~G.win) | self.free
            else:
                spot = self.free
            c = kmask & spot & h & grow(G.door, 8) & (self.road_d <= 12)
            cands += [(x, y, d) for x, y in self.order(c, fam + d)]
        cands.sort(key=lambda t: frac(t[0] + G.bx, t[1] + G.by, salt_of(fam)))
        done = 0
        for x, y, d in cands:
            if done >= n:
                break
            if self.ok([(x, y)], fam) and self.front_clear([(x, y)], d):
                self.put(fam, {(x, y, 0): tiles[d]}, kind=kind)
                done += 1
        return done

    def verge_things(self, fam: str, n: int, kmask: np.ndarray, kind: str, dist: tuple, tiles) -> int:
        """Things on the verge or walk beside a street: post boxes, hydrants, street lights."""
        if n <= 0:
            return 0
        G = self.G
        base = kmask & self.flat & ((G.fl & DOORZ) == 0) & ~grow(G.g == DRIVE, 2)
        cand = base & np.isin(self.road_d, dist)
        if fam == "light":
            hi_ok = G.h["hi"] >= 1
            if not hi_ok:
                self.notes["light_no_level"] += 1
                return 0
        done = 0
        for x, y in self.order(cand, fam):
            if done >= n:
                break
            d = self.facing_road(x, y, max(dist))
            if not d or not self.ok([(x, y)], fam):
                continue
            if fam == "light":
                if (x, y, 1) in G.sq or (x, y) in G.upper:
                    continue
                self.put(fam, {(x, y, 0): LIGHT_POLE, (x, y, 1): LIGHT_HEAD[d]}, kind=kind)
            else:
                t = tiles[d] if isinstance(tiles, dict) else tiles
                self.put(fam, {(x, y, 0): t}, kind=kind)
            done += 1
        return done

    def bins(self, n: int, kmask: np.ndarray, kind: str) -> int:
        if n <= 0:
            return 0
        G = self.G
        done = 0
        if kind == "residential":
            cand = kmask & self.free & grow(self.house, 1) & ~self.house
            for x, y in self.order(cand, "bin_house"):
                if done >= n:
                    break
                if self.ok([(x, y)], "bin"):
                    self.put("bin", {(x, y, 0): TRASH_CAN}, kind=kind)
                    done += 1
            return done
        cand = kmask & self.free & np.isin(self.road_d, (2, 3)) & self.paved
        for x, y in self.order(cand, "bin_public"):
            if done >= n:
                break
            if self.ok([(x, y)], "bin"):
                t = PUBLIC_BINS[mix(x + G.bx, y + G.by, 9) % len(PUBLIC_BINS)]
                self.put("bin", {(x, y, 0): t}, kind=kind)
                done += 1
        return done

    def yard(self, fam: str, n: int, kmask: np.ndarray, kind: str) -> int:
        """Grills, chairs, picnic tables, dog houses in back and side yards; ornaments in front."""
        if n <= 0:
            return 0
        G = self.G
        near_house = grow(self.house, YARD_NEAR) & ~grow(self.house, 1)
        base = kmask & self.free & near_house & np.isin(G.g, (NAT, WALK, FLOOR))
        if fam == "ornament":
            cand = base & (self.road_d >= 3) & (self.road_d < BACK_YARD + 4) & (G.g == NAT)
        else:
            cand = base & (self.road_d >= BACK_YARD)
        done = 0
        for x, y in self.order(cand, fam):
            if done >= n:
                break
            h = mix(x + G.bx, y + G.by, salt_of(fam))
            d = "SENW"[h % 4]
            if fam == "picnic":
                d = "SE"[h % 2]
                sqs = [(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)]
                if all(0 <= a < CELL and 0 <= b < CELL and cand[b, a] for a, b in sqs) and self.ok(sqs, fam) \
                        and self.front_clear(sqs, d):
                    self.put(fam, {(a, b, 0): t for (a, b), t in zip(sqs, PICNIC[d])}, kind=kind)
                    done += 1
            elif fam == "chair":
                if (h >> 8) % 3 == 0:              # a beach chair (two squares)
                    o = (1, 0) if d in ("E", "W") else (0, 1)
                    sqs = [(x, y), (x + o[0], y + o[1])]
                    tiles = BEACH_CHAIR[d]
                else:                              # one or two plastic chairs side by side
                    o = (1, 0) if d in ("S", "N") else (0, 1)
                    sqs = [(x, y)] + ([(x + o[0], y + o[1])] if n - done >= 2 and (h >> 12) % 2 else [])
                    tiles = LAWN_CHAIRS[d] * len(sqs)
                if all(0 <= a < CELL and 0 <= b < CELL and cand[b, a] for a, b in sqs) and self.ok(sqs, fam) \
                        and self.front_clear(sqs, d):
                    self.put(fam, {(a, b, 0): t for (a, b), t in zip(sqs, tiles)}, kind=kind)
                    done += len(sqs)
            else:
                if not self.ok([(x, y)], fam) or not self.front_clear([(x, y)], d):
                    continue
                if fam == "doghouse":
                    t = DOGHOUSE[d]
                elif fam == "grill":
                    t = GRILL[""]
                else:
                    o = ORNAMENTS[(h >> 8) % len(ORNAMENTS)]
                    t = o.get(d) or o[""]
                self.put(fam, {(x, y, 0): t}, kind=kind)
                done += 1
        return done

    def porch_lights(self, n: int, kmask: np.ndarray, kind: str) -> int:
        """A wall lamp beside the door of a house that has none: a S lamp on a south wall, an E
        lamp on an east wall (the outside square holding the wall), never over a window."""
        if n <= 0:
            return 0
        G = self.G
        lit = np.zeros(len(G.buildings) + 1, bool)
        fi = FAMILIES.index("porchlight")
        has = G.fam == fi
        # a house is lit when a wall lamp stands on it or its ring
        for k in np.unique(G.bidx[grow(has, 1) & (G.bidx >= 0)]):
            lit[k] = True
        done = 0
        cands = []
        for d, back, walls in (("S", (0, -1), G.walls_n), ("E", (-1, 0), G.walls_w)):
            host_idx = shift(G.bidx, *back, -1)
            ok = kmask & self.inner & ((G.fl & WALLONLY) != 0) & walls & ~G.win & ((G.fl & DOOR) == 0) \
                & (host_idx >= 0) & np.isin(G.g, (NAT, WALK, LOT, FLOOR, DRIVE))
            along = (1, 0) if d == "S" else (0, 1)
            door_beside = shift(G.door, *along) | shift(G.door, -along[0], -along[1])
            c = ok & door_beside
            for x, y in self.order(c, "porch" + d):
                k = int(host_idx[y, x])
                if G.buildings[k]["cls"] == "house" and not lit[k]:
                    cands.append((x, y, d, k))
        cands.sort(key=lambda t: frac(t[0] + G.bx, t[1] + G.by, salt_of("porch")))
        for x, y, d, k in cands:
            if done >= n:
                break
            if lit[k] or self.taken[y, x]:
                continue
            lamps = PORCH_LAMP[d]
            self.items.setdefault((x, y, 0), []).append(lamps[mix(x + G.bx, y + G.by, 11) % len(lamps)])
            self.taken[y, x] = True
            self.placed[("porchlight", kind)] += 1
            lit[k] = True
            done += 1
        return done

    def litter(self, n: int, kmask: np.ndarray, kind: str) -> int:
        """On walks, car parks, alleys and paved odd corners, and the grass verges beside them."""
        if n <= 0:
            return 0
        G = self.G
        paved_any = self.paved | self.road | (G.g == DRIVE)
        cand = kmask & self.flat & ~self.taken & (self.paved | ((G.g == NAT) & grow(paved_any, 2)))
        done = 0
        for x, y in self.order(cand, "litter"):
            if done >= n:
                break
            if self.taken[y, x] or self.near_mask("litter")[y, x]:
                continue
            k = mix(x + G.bx, y + G.by, 13) % LITTER_TOTAL
            t = LITTER[0]
            for name, w in LITTER_WEIGHTS:
                k -= w
                if k < 0:
                    t = name
                    break
            self.put("litter", {(x, y, 0): t}, kind=kind)
            done += 1
        return done


def cell_plan(G: Ground, ck, stops: list, parks: np.ndarray | None) -> tuple[dict, dict]:
    """What one cell gets: (items {(x, y, z): [tiles]}, report)."""
    kinds = G.blocks()
    P = Placer(G, kinds, ck, stops, parks)
    km2 = BLOCK * BLOCK / 1e6
    # houses by kind (the block of the footprint's centre)
    houses = Counter()
    for k, b in enumerate(G.buildings):
        if b["cls"] != "house":
            continue
        ys, xs = np.nonzero(G.bidx == k)
        if not ys.size:     # no ground footprint in this cell (full post run: 12 cells failed on NaN)
            continue
        kk = kinds[int(ys.mean()) // BLOCK][int(xs.mean()) // BLOCK]
        houses[kk] += 1
    need = {}
    have = {}
    open_ = ~G.room & ((G.fl & COVER) == 0)
    for kind in KINDS:
        kmask = P.km == KIND_ID[kind]
        nblk = int(kmask.sum()) // (BLOCK * BLOCK)
        if not nblk:
            continue
        for f in PLACED:
            fi = FAMILIES.index(f)
            m = (G.fam == fi) & (G.house_ring if f == "porchlight" else open_) & kmask
            cur = int(m.sum()) / SQUARES_PER.get(f, 1)
            if f in PER_HOUSE:
                target = VANILLA[kind]["per_house"].get(f, 0) * houses[kind]
            else:
                target = VANILLA[kind]["per_km2"].get(f, 0) * nblk * km2
            have[(f, kind)] = cur
            need[(f, kind)] = stoch_round(max(0.0, target - cur), G.bx, G.by, KIND_ID[kind], salt_of(f))
    P.stop_benches()
    for f in PLACED:
        for kind in KINDS:
            n = need.get((f, kind), 0)
            if not n:
                continue
            kmask = P.km == KIND_ID[kind]
            if f == "dumpster":
                got = P.dumpsters(n, kmask, kind)
            elif f == "bench":
                got = P.street_benches(n, kmask, kind)
            elif f == "payphone":
                got = P.wall_things("payphone", n, kmask, kind, P.shop, PAYPHONE)
            elif f == "postbox":
                got = P.verge_things("postbox", n, kmask, kind, (2,), POSTBOX)
            elif f == "hydrant":
                got = P.verge_things("hydrant", n, kmask, kind, (1, 2), HYDRANT)
            elif f == "light":
                got = P.verge_things("light", n, kmask, kind, (1, 2), None)
            elif f == "bin":
                got = P.bins(n, kmask, kind)
            elif f == "porchlight":
                got = P.porch_lights(n, kmask, kind)
            elif f == "litter":
                got = P.litter(n, kmask, kind)
            else:
                got = P.yard(f, n, kmask, kind)
            if got < n:
                P.notes[f"short:{f}"] += n - got
    rep = {"kinds": Counter(k for row in kinds for k in row if k),
           "houses": dict(houses),
           "have": Counter({f"{f}:{k}": v for (f, k), v in have.items()}),
           "need": Counter({f"{f}:{k}": v for (f, k), v in need.items()}),
           "placed": Counter({f"{f}:{k}": v for (f, k), v in P.placed.items()}),
           "notes": P.notes}
    return P.items, rep


# ---------------------------------------------------------------- survey

def survey_cell(job: dict) -> dict:
    """One cell's measures, per block kind: area, families by ground class, houses and buildings."""
    load_wall_sides()
    ck = tuple(job["ck"])
    h, sq, _ = read_cell(Path(job["src"]), ck)
    G = Ground(h, sq, ck, job.get("zones"))
    kinds = G.blocks()
    out = {}
    nb = CELL // BLOCK
    road_d = distance(G.g == ROAD, 8)
    hb = {}                                    # building -> block kind of its footprint centre
    for k, b in enumerate(G.buildings):
        ys, xs = np.nonzero(G.bidx == k)
        if ys.size:
            hb[k] = kinds[int(ys.mean()) // BLOCK][int(xs.mean()) // BLOCK]
    for j in range(nb):
        for i in range(nb):
            kind = kinds[j][i]
            if kind is None:
                continue
            d = out.setdefault(kind, {"blocks": 0, "ground": Counter(), "fam": Counter(), "famground": Counter(),
                                      "famroad": Counter()})
            d["blocks"] += 1
            sl = (slice(j * BLOCK, (j + 1) * BLOCK), slice(i * BLOCK, (i + 1) * BLOCK))
            g = G.g[sl]
            for c, v in zip(*np.unique(g, return_counts=True)):
                d["ground"][GROUND_NAMES[c]] += int(v)
            fam = G.fam[sl]
            room = G.room[sl]
            open_ = ~room & ((G.fl[sl] & COVER) == 0)
            near_house = G.house_ring[sl]
            for fi, f in enumerate(FAMILIES):
                m = fam == fi
                m = m & near_house if f == "porchlight" else m & open_
                n = int(m.sum())
                if n:
                    d["fam"][f] += n
                    for c, v in zip(*np.unique(g[m], return_counts=True)):
                        d["famground"][f"{f}:{GROUND_NAMES[c]}"] += int(v)
                    for r, v in zip(*np.unique(np.minimum(road_d[sl][m], 7), return_counts=True)):
                        d["famroad"][f"{f}:{int(r)}"] += int(v)
    for k, kind in hb.items():
        if kind is None:
            continue
        d = out[kind]
        d.setdefault("bclass", Counter())[G.buildings[k]["cls"]] += 1
    return {"ck": list(ck), "kinds": {k: {kk: (dict(vv) if isinstance(vv, Counter) else vv) for kk, vv in v.items()}
                                      for k, v in out.items()}}


def survey(folder: Path, cells: list, workers: int, zones: dict) -> dict:
    zi = {k: index_rects(v) for k, v in zones.items()}
    jobs = [{"ck": list(ck), "src": str(folder), "zones": {k: zi[k].get(ck, []) for k in zi}} for ck in cells]
    res = run_pool(survey_cell, jobs, workers, "survey")
    tot = {}
    for r in res:
        for kind, d in r["kinds"].items():
            t = tot.setdefault(kind, {"blocks": 0, "ground": Counter(), "fam": Counter(), "famground": Counter(),
                                      "famroad": Counter(), "bclass": Counter()})
            t["blocks"] += d["blocks"]
            for key in ("ground", "fam", "famground", "famroad", "bclass"):
                t[key].update(d.get(key, {}))
    out = {}
    for kind, t in tot.items():
        km2 = t["blocks"] * BLOCK * BLOCK / 1e6
        objs = {f: t["fam"][f] / SQUARES_PER.get(f, 1) for f in FAMILIES}
        houses = t["bclass"].get("house", 0)
        out[kind] = {"blocks": t["blocks"], "km2": round(km2, 3),
                     "per_km2": {f: round(objs[f] / km2, 1) for f in FAMILIES},
                     "per_house": {f: round(objs[f] / houses, 3) for f in FAMILIES} if houses else {},
                     "count": {f: round(objs[f], 1) for f in FAMILIES},
                     "buildings": dict(t["bclass"]),
                     "ground_share": {k: round(v / (t["blocks"] * BLOCK * BLOCK), 3) for k, v in t["ground"].items()},
                     "where": {f: {k.split(":")[1]: v for k, v in t["famground"].items() if k.split(":")[0] == f}
                               for f in FAMILIES},
                     "street_distance": {f: {int(k.split(":")[1]): v for k, v in sorted(t["famroad"].items())
                                             if k.split(":")[0] == f} for f in FAMILIES}}
    return out


# ---------------------------------------------------------------- pool

def default_jobs() -> int:
    return max(1, min(MAX_WORKERS, (os.cpu_count() or 4) - 2))


def check_job(job) -> list[str]:
    """One written cell for --check (a pool job): changed since written, or check_cell's problems."""
    lots, backup, key, sha = Path(job[0]), Path(job[1]), job[2], job[3]
    ck = tuple(int(v) for v in key.split("_"))
    if cell_sha(lots, ck) != sha:
        return [f"{key}: changed since written"]
    return check_cell(lots, backup, ck)


def run_pool(fn, jobs: list, workers: int, label_: str) -> list:
    workers = max(1, min(workers, MAX_WORKERS))
    out = []
    t0 = time.time()
    if workers <= 1 or len(jobs) <= 1:
        return [fn(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(fn, jobs, chunksize=max(1, min(16, len(jobs) // (workers * 8) or 1)))):
            out.append(r)
            if (i + 1) % 500 == 0:
                print(f"  {label_}: {i + 1}/{len(jobs)} ({time.time() - t0:.0f} s)", flush=True)
    return out


# ---------------------------------------------------------------- parks (KnoxMap areas)

PARK_AREAS = {"park", "playground"}


def load_parks(project: Path | None) -> list:
    """KnoxMap's park and playground areas (<map>_areas.geojson, lat/lon) as world-tile rings."""
    if project is None:
        return []
    path = Path(project) / f"{Path(project).name}_areas.geojson"
    if not path.exists() or not lots_target.is_metro():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    region = lots_target.metro()
    rings = []
    for f in data.get("features", []):
        if (f.get("properties") or {}).get("category") not in PARK_AREAS:
            continue
        geom = f.get("geometry") or {}
        polys = geom.get("coordinates") or []
        if geom.get("type") == "Polygon":
            polys = [polys]
        for poly in polys:
            if not poly or len(poly[0]) < 3:
                continue
            lon = np.array([q[0] for q in poly[0]], float)
            lat = np.array([q[1] for q in poly[0]], float)
            xs, ys = region.latlon_to_world(lat, lon)
            rings.append([[round(a, 1), round(b, 1)] for a, b in zip(np.atleast_1d(xs).tolist(),
                                                                       np.atleast_1d(ys).tolist())])
    return rings


def park_mask(ck, rings: list) -> np.ndarray | None:
    if not rings:
        return None
    from PIL import Image, ImageDraw
    bx, by = ck[0] * CELL, ck[1] * CELL
    img = Image.new("L", (CELL, CELL), 0)
    d = ImageDraw.Draw(img)
    for ring in rings:
        d.polygon([(a - bx, b - by) for a, b in ring], fill=1, outline=1)
    return np.array(img, dtype=bool)


def index_rings(rings: list) -> dict:
    out = defaultdict(list)
    for r in rings:
        xs = [q[0] for q in r]
        ys = [q[1] for q in r]
        for cx in range(int(min(xs)) // CELL, int(max(xs)) // CELL + 1):
            for cy in range(int(min(ys)) // CELL, int(max(ys)) // CELL + 1):
                out[(cx, cy)].append(r)
    return out


# ---------------------------------------------------------------- cells left alone

def load_written(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def lake_cells(margin: int = 32) -> set:
    """Every cell a lake site (tools/lake_*.json: anchor + bounds) reaches, plus a margin."""
    out = set()
    for f in sorted(TOOLS.glob("lake_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            (ax, ay), (x0, y0, x1, y1) = d["anchor"], d["bounds"]
        except (ValueError, KeyError, TypeError):
            continue
        for cx in range((ax + x0 - margin) // CELL, (ax + x1 + margin) // CELL + 1):
            for cy in range((ay + y0 - margin) // CELL, (ay + y1 + margin) // CELL + 1):
                out.add((cx, cy))
    return out


def others_cells(resort: Path = RESORT_WRITTEN, rural: Path = RURAL_WRITTEN) -> dict:
    """{cell: why} for the cells this tool leaves alone."""
    out = {}
    for ck in lake_cells():
        out[ck] = "lake site"
    for key in load_written(resort):
        out[tuple(int(v) for v in key.split("_"))] = "lake resort"
    for key in load_written(rural):
        out.setdefault(tuple(int(v) for v in key.split("_")), "rural life")
    return out


# ---------------------------------------------------------------- write (per cell)

def apply_items(h: dict, sq: dict, items: dict) -> int:
    """Append each item's tiles to its square (level 0: an existing square; level 1: a new one)."""
    lookup = {n: i for i, n in enumerate(h["names"])}

    def idx(t: str) -> int:
        if t not in lookup:
            lookup[t] = len(h["names"])
            h["names"].append(t)
        return lookup[t]

    n = 0
    for (x, y, z), tiles in sorted(items.items()):
        v = sq.get((x, y, z))
        if z == 0:
            if not v or len(v) < 2:
                continue
            sq[(x, y, 0)] = list(v) + [idx(t) for t in tiles]
        else:
            if v or z > h["hi"]:
                continue
            sq[(x, y, z)] = [NONE] + [idx(t) for t in tiles]
        n += 1
    return n


def town_cell(h: dict) -> bool:
    """Whether any block of the cell can be town: its ground-floor rooms must cover TOWN_COVER
    of the smallest block window (2 x 2 blocks, at a corner of the cell) at least."""
    foot = sum(w * hh for r in h["rooms"] if r["z"] == 0 for _, _, w, hh in r["rects"] if w > 0 and hh > 0)
    return foot >= TOWN_COVER * (2 * BLOCK) ** 2


def plan_cell(job: dict) -> dict:
    """Read one cell (from its backup when this tool wrote it before), plan it, and with
    job['write'] write it. Returns the report."""
    load_wall_sides()
    ck = tuple(job["ck"])
    lots, backup = Path(job["lots"]), Path(job["backup"])
    src = backup if job.get("was_written") and (backup / cell_names(ck)[0]).exists() else lots
    hn, pn = cell_names(ck)
    if not job.get("stops") and not town_cell(p.read_header(src / hn)):
        # no block of this cell can be town: nothing to place (a cell written before goes back)
        out = {"ck": list(ck), "changed": False, "rep": {}, "country": True}
        if job.get("write") and job.get("was_written") and (backup / hn).exists():
            for n in (hn, pn):
                shutil.copy2(backup / n, lots / n)
            out["restored"] = True
        return out
    try:
        h, sq, version = read_cell(src, ck)
        G = Ground(h, sq, ck, job.get("zones"))
        parks = park_mask(ck, job.get("parks") or [])
        items, rep = cell_plan(G, ck, job.get("stops") or [], parks)
    except Exception as e:  # noqa: BLE001 - one bad cell is reported, not fatal to the run
        return {"ck": list(ck), "changed": False, "error": f"{type(e).__name__}: {e}"}
    out = {"ck": list(ck), "changed": False, "rep": json.loads(json.dumps(rep))}
    if not job.get("write"):
        out["items"] = len(items)
        return out
    if not items:
        if job.get("was_written") and (backup / hn).exists():
            for n in (hn, pn):
                shutil.copy2(backup / n, lots / n)
            out["restored"] = True
        return out
    apply_items(h, sq, items)
    backup_first_touch(lots, backup, ck)
    p.save_bytes(lots / hn, p.write_header(h))
    p.write_pack(lots / pn, version, h["lo"], h["hi"], sq)
    out.update({"changed": True, "sha": cell_sha(lots, ck), "problems": check_cell(lots, backup, ck),
                "squares": len(items)})
    return out


def check_cell(lots: Path, backup: Path, ck) -> list[str]:
    """A written cell against its backup: it reads back (restamp_lots.verify_cell), rooms,
    buildings and chunk data are unchanged, every changed square kept its old tiles (ours
    are appended), every changed level-0 square was a roomless, uncovered square off the
    roads, drives, curbs and doors, and every changed level-1 square is a street light's
    head over our new pole."""
    import restamp_lots as rl
    key = f"{ck[0]}_{ck[1]}"
    problems = [f"{key}: {m}" for m in rl.verify_cell(lots, *ck)]
    if not (backup / cell_names(ck)[0]).exists():
        return problems + [f"{key}: no backup"]
    h0, sq0, _ = read_cell(backup, ck)
    h1, sq1, _ = read_cell(lots, ck)
    if h0["rooms"] != h1["rooms"] or h0["buildings"] != h1["buildings"] or h0["chunks"] != h1["chunks"]:
        problems.append(f"{key}: rooms, buildings or zombie density changed")
    load_wall_sides()
    G = Ground(h0, sq0, ck)
    n0, n1 = h0["names"], h1["names"]
    for k in set(sq0) | set(sq1):
        a, b = sq0.get(k), sq1.get(k)
        ta = [n0[i] for i in a[1:]] if a else []
        tb = [n1[i] for i in b[1:]] if b else []
        if ta == tb:
            continue
        x, y, z = k
        if tb[:len(ta)] != ta:
            problems.append(f"{key}: tiles removed or reordered at {x},{y},{z}")
            break
        added = tb[len(ta):]
        if z == 1:
            if ta or len(added) != 1 or added[0] not in LIGHT_HEAD.values():
                problems.append(f"{key}: level 1 changed at {x},{y} ({added})")
                break
            below = [n1[i] for i in sq1.get((x, y, 0), [NONE])[1:]]
            if LIGHT_POLE not in below:
                problems.append(f"{key}: a light head without its pole at {x},{y}")
                break
            continue
        if z != 0:
            problems.append(f"{key}: level {z} changed at {x},{y}")
            break
        c, f = int(G.g[y, x]), int(G.fl[y, x])
        lamp = all(t in WALL_LAMPS for t in added)
        bad_ground = c in (NOSQ, ROAD, DRIVE, ROOM, WATER) or f & (CURB | STALL | DOOR)
        if lamp:
            bad_ground = c in (NOSQ, ROAD, ROOM, WATER) or f & DOOR or not f & WALLONLY
        elif f & COVER:
            bad_ground = True
        if bad_ground:
            problems.append(f"{key}: wrote a {GROUND_NAMES[c]} square at {x},{y} (flags {f}): {added}")
            break
        if not all(t in TILE_FAMILY for t in added):
            problems.append(f"{key}: unknown tiles at {x},{y}: {added}")
            break
    return problems


# ---------------------------------------------------------------- driver

def sources(lots: Path, backup: Path, written: dict, force: bool) -> set:
    """The cells this tool wrote before (read again from their backups)."""
    was = set()
    for key, sha in written.items():
        ck = tuple(int(v) for v in key.split("_"))
        has_backup = (backup / cell_names(ck)[0]).exists()
        if sha == "pending":
            if has_backup:
                was.add(ck)
            continue
        if cell_sha(lots, ck) != sha and not force:
            raise SystemExit(f"cell {key} changed since street_life wrote it; restore it or pass --force")
        if not has_backup:
            raise SystemExit(f"cell {key} was written but has no backup in {backup}")
        was.add(ck)
    return was


def jobs_for(lots: Path, backup: Path, written: dict, force: bool, project: Path | None, write: bool,
             stops_path: Path = BUS_STOPS, skip: dict | None = None) -> tuple[list, dict]:
    cells = list_cells(lots)
    if not cells:
        raise SystemExit(f"no lot cells in {lots}")
    was = sources(lots, backup, written, force)
    skip = others_cells() if skip is None else skip
    zones = load_zone_rects(lots / "objects.lua")
    zi = {k: index_rects(v) for k, v in zones.items()}
    parks = index_rings(load_parks(project))
    stops = defaultdict(list)
    for st in bus_stops(stops_path):
        x, y = (st["booth"][0], st["booth"][1]) if st.get("booth") else (st["x"], st["y"])
        stops[(x // CELL, y // CELL)].append(st)
    jobs, skipped = [], Counter()
    for ck in cells:
        if ck in skip:
            skipped[skip[ck]] += 1
            continue
        jobs.append({"ck": list(ck), "lots": str(lots), "backup": str(backup), "was_written": ck in was,
                     "zones": {k: zi[k].get(ck, []) for k in zi}, "parks": parks.get(ck, []),
                     "stops": stops.get(ck, []), "write": write})
    return jobs, dict(skipped)


def summarize(results: list, skipped: dict) -> dict:
    have, need, placed, notes, kinds = Counter(), Counter(), Counter(), Counter(), Counter()
    houses = Counter()
    for r in results:
        rep = r.get("rep") or {}
        have.update(rep.get("have", {}))
        need.update(rep.get("need", {}))
        placed.update(rep.get("placed", {}))
        notes.update(rep.get("notes", {}))
        kinds.update(rep.get("kinds", {}))
        houses.update({k or "none": v for k, v in rep.get("houses", {}).items()})
    return {"cells": len(results), "skipped": skipped, "blocks": dict(kinds), "houses": dict(houses),
            "placed": dict(sorted(placed.items())), "need": dict(sorted(need.items())),
            "have_before": {k: round(v, 1) for k, v in sorted(have.items())}, "notes": dict(sorted(notes.items()))}


def write_all(lots: Path, state: Path, backup: Path, force: bool, workers: int, project: Path | None,
              write: bool = True, skip: dict | None = None, stops_path: Path = BUS_STOPS) -> dict:
    lots = lots_target.guard(lots, "lots folder")
    state.mkdir(parents=True, exist_ok=True)
    written_path = state / "written.json"
    written = load_written(written_path)
    jobs, skipped = jobs_for(lots, backup, written, force, project, write, stops_path, skip)
    if write:
        journal = dict(written)
        for j in jobs:
            journal.setdefault(f"{j['ck'][0]}_{j['ck'][1]}", "pending")
        written_path.write_text(json.dumps(journal, indent=1, sort_keys=True))
    t0 = time.time()
    results = run_pool(plan_cell, jobs, workers, "cells")
    print(f"{'wrote' if write else 'planned'} {sum(r.get('changed', False) for r in results)} of {len(jobs)} cells "
          f"in {time.time() - t0:.0f} s", flush=True)
    report = summarize(results, skipped)
    problems = [q for r in results for q in r.get("problems", [])]
    errors = [f"{r['ck'][0]}_{r['ck'][1]}: {r['error']}" for r in results if r.get("error")]
    report.update({"problems": problems, "errors": errors})
    if write:
        out = {f"{r['ck'][0]}_{r['ck'][1]}": r["sha"] for r in results if r.get("changed")}
        # a cell that errored keeps its old record, so a rerun still starts it from its backup
        for r in results:
            key = f"{r['ck'][0]}_{r['ck'][1]}"
            if r.get("error") and key in written:
                out[key] = written[key]
        written_path.write_text(json.dumps(out, indent=1, sort_keys=True))
        report["cells_written"] = len(out)
    (state / ("report.json" if write else "plan.json")).write_text(json.dumps(report, indent=1))
    return report


# ---------------------------------------------------------------- picture

FAMILY_COLOUR = {"litter": (250, 250, 250), "dumpster": (255, 120, 0), "bin": (0, 200, 120),
                 "bench": (255, 230, 0), "payphone": (0, 180, 255), "postbox": (40, 80, 255), "hydrant": (255, 0, 0),
                 "light": (255, 255, 160), "grill": (200, 0, 200), "chair": (255, 130, 200), "picnic": (150, 90, 40),
                 "doghouse": (120, 60, 20), "ornament": (255, 80, 160), "porchlight": (255, 200, 120),
                 "mailbox": (90, 90, 160), "lamppost": (200, 200, 120)}
GROUND_COLOUR = {NOSQ: (0, 0, 0), NAT: (70, 95, 50), WALK: (150, 150, 140), ROAD: (60, 60, 64), LOT: (95, 95, 100),
                 DRIVE: (110, 100, 90), FLOOR: (130, 120, 100), ROOM: (190, 165, 135), WATER: (40, 90, 170)}
KIND_TINT = {1: (120, 60, 160), 2: (40, 110, 170), 3: (60, 140, 60)}


def render(lots: Path, box, scale: int = 2, before: Path | None = None):
    """The ground of world box (x, y, w, h) with every street-life thing marked; things that
    are not in `before` (the same box of another lots folder) are drawn larger and outlined."""
    from PIL import Image, ImageDraw
    load_wall_sides()
    x, y, w, h = box
    px = np.zeros((h, w, 3), np.uint8)
    marks = []
    tint = np.zeros((h, w), np.uint8)
    for cx in range(x // CELL, (x + w - 1) // CELL + 1):
        for cy in range(y // CELL, (y + h - 1) // CELL + 1):
            if not (lots / cell_names((cx, cy))[0]).exists():
                continue
            hd, sq, _ = read_cell(lots, (cx, cy))
            G = Ground(hd, sq, (cx, cy))
            old = None
            if before is not None and (before / cell_names((cx, cy))[0]).exists():
                h0, sq0, _ = read_cell(before, (cx, cy))
                old = Ground(h0, sq0, (cx, cy)).fam
            kinds = G.blocks()
            bx, by = cx * CELL, cy * CELL
            a0, b0 = max(x, bx), max(y, by)
            a1, b1 = min(x + w, bx + CELL), min(y + h, by + CELL)
            col = np.zeros((CELL, CELL, 3), np.uint8)
            for k, c in GROUND_COLOUR.items():
                col[G.g == k] = c
            px[b0 - y:b1 - y, a0 - x:a1 - x] = col[b0 - by:b1 - by, a0 - bx:a1 - bx]
            for j in range(4):
                for i in range(4):
                    kid = KIND_ID[kinds[j][i]]
                    if kid:
                        X0, Y0 = bx + i * BLOCK, by + j * BLOCK
                        u0, v0 = max(X0, x), max(Y0, y)
                        u1, v1 = min(X0 + BLOCK, x + w), min(Y0 + BLOCK, y + h)
                        if u1 > u0 and v1 > v0:
                            tint[v0 - y:v1 - y, u0 - x:u1 - x] = kid
            ys, xs = np.nonzero(G.fam >= 0)
            for sy, sx in zip(ys.tolist(), xs.tolist()):
                X, Y = bx + sx, by + sy
                if a0 <= X < a1 and b0 <= Y < b1:
                    new = old is not None and old[sy, sx] != G.fam[sy, sx]
                    marks.append((X, Y, FAMILIES[G.fam[sy, sx]], new))
    img = Image.fromarray(px).resize((w * scale, h * scale), Image.NEAREST)
    d = ImageDraw.Draw(img)
    # block kinds as thin outlines
    for kid, c in KIND_TINT.items():
        m = tint == kid
        edge = m & ~(shift(m, 1, 0) & shift(m, -1, 0) & shift(m, 0, 1) & shift(m, 0, -1))
        for yy, xx in zip(*np.nonzero(edge)):
            d.rectangle([xx * scale, yy * scale, xx * scale + scale - 1, yy * scale + scale - 1], fill=c)
    for X, Y, f, new in marks:
        c = FAMILY_COLOUR.get(f, (255, 255, 255))
        u, v = (X - x) * scale, (Y - y) * scale
        r = max(1, scale // 2) + (1 if new else 0)
        if f == "litter":
            r = max(1, scale // 3)
        d.rectangle([u - r + scale // 2, v - r + scale // 2, u + r + scale // 2, v + r + scale // 2], fill=c,
                    outline=(0, 0, 0) if new else None)
    return img


def draw(lots: Path, box, path: Path, scale: int = 2, before: Path | None = None, insets: list | None = None,
         title: str = "", table: list | None = None) -> None:
    from PIL import Image, ImageDraw
    main_img = render(lots, box, scale, before)
    parts = [render(lots, b, s, before) for b, s in (insets or [])]
    right = max([im.width for im in parts] + [380])
    legend = [(c, f) for f, c in FAMILY_COLOUR.items()] + [
        (KIND_TINT[1], "downtown block"), (KIND_TINT[2], "commercial strip block"), (KIND_TINT[3], "residential block"),
        (GROUND_COLOUR[ROAD], "street"), (GROUND_COLOUR[LOT], "car park, alley"), (GROUND_COLOUR[DRIVE], "drive"),
        (GROUND_COLOUR[WALK], "walk"), (GROUND_COLOUR[ROOM], "rooms")]
    lines = table or []
    H = max(main_img.height, sum(im.height + 24 for im in parts) + 18 * len(legend) + 14 * len(lines) + 60)
    out = Image.new("RGB", (main_img.width + right + 16, H + 24), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((6, 4), title or f"world {box[0]},{box[1]} {box[2]}x{box[3]}, 1 tile = {scale} px; new things outlined",
           fill=(255, 255, 255))
    out.paste(main_img, (0, 20))
    yy = 20
    x0 = main_img.width + 12
    for (b, s), im in zip(insets or [], parts):
        d.text((x0, yy), f"inset {b[0]},{b[1]} {b[2]}x{b[3]}, 1 tile = {s} px", fill=(255, 255, 255))
        out.paste(im, (x0, yy + 14))
        d.rectangle([(b[0] - box[0]) * scale, 20 + (b[1] - box[1]) * scale,
                     (b[0] + b[2] - box[0]) * scale, 20 + (b[1] + b[3] - box[1]) * scale], outline=(255, 255, 255))
        yy += im.height + 24
    for c, lab in legend:
        d.rectangle([x0, yy, x0 + 12, yy + 12], fill=c)
        d.text((x0 + 18, yy), lab, fill=(230, 230, 230))
        yy += 18
    yy += 8
    for line in lines:
        d.text((x0, yy), line, fill=(230, 230, 230))
        yy += 14
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="plan and write the lots")
    mode.add_argument("--plan", action="store_true", help="plan; write nothing to the lots")
    mode.add_argument("--check", action="store_true", help="read the written cells back and check them")
    mode.add_argument("--survey", type=Path, metavar="DIR", help="measure a lots folder by block kind (read only)")
    mode.add_argument("--picture", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                      help="draw the lots over a world box to --out")
    ap.add_argument("--lots", type=Path, help="lots folder (default SPRINGFIELD_LOTS)")
    ap.add_argument("--state", type=Path, default=STATE, help="written.json, report.json, plan.json")
    ap.add_argument("--backup-dir", type=Path, default=BACKUP)
    ap.add_argument("--project", type=Path, default=None,
                    help="KnoxMap project whose _areas.geojson gives the parks (default SpringfieldMetro; 'none')")
    ap.add_argument("--stops", type=Path, default=BUS_STOPS, help="the bus stop list (read only)")
    ap.add_argument("--jobs", type=int, default=default_jobs(), help=f"processes (at most {MAX_WORKERS})")
    ap.add_argument("--force", action="store_true", help="--write: start changed cells from their backup")
    ap.add_argument("--no-skip", action="store_true", help="tests: do not leave the lake and rural cells alone")
    ap.add_argument("--cells", nargs=4, type=int, metavar=("CX0", "CY0", "CX1", "CY1"),
                    help="--survey: only these cells (inclusive)")
    ap.add_argument("--min-buildings", type=int, default=0, help="--survey: only cells with this many buildings")
    ap.add_argument("--out", type=Path, default=None, help="--picture: the PNG; --survey: the json")
    ap.add_argument("--before", type=Path, default=None, help="--picture: outline what is not in this lots folder")
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--inset", nargs=5, type=int, action="append", metavar=("X", "Y", "W", "H", "SCALE"))
    ap.add_argument("--title", default="")
    a = ap.parse_args(argv)
    if a.survey:
        folder = a.survey          # read only: the vanilla map may be surveyed
        cells = list_cells(folder)
        if a.cells:
            x0, y0, x1, y1 = a.cells
            cells = [c for c in cells if x0 <= c[0] <= x1 and y0 <= c[1] <= y1]
        if a.min_buildings:
            cells = [c for c in cells if len(p.read_header(folder / cell_names(c)[0])["buildings"]) >= a.min_buildings]
        res = survey(folder, cells, a.jobs, load_zone_rects(folder / "objects.lua"))
        res["_cells"] = len(cells)
        text = json.dumps(res, indent=1)
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(text)
        print(text)
        return 0
    lots = lots_target.guard(a.lots, "lots folder") if a.lots else lots_target.lots_dir()
    project = None
    if a.project is None or str(a.project).lower() != "none":
        project = a.project or lots_target.knox_project()
    if a.picture:
        insets = [((i[0], i[1], i[2], i[3]), i[4]) for i in (a.inset or [])]
        draw(lots, tuple(a.picture), a.out or PICTURE, scale=a.scale, before=a.before, insets=insets, title=a.title)
        print(f"picture: {a.out or PICTURE}")
        return 0
    if a.check:
        written = load_written(a.state / "written.json")
        jobs = [(str(lots), str(a.backup_dir), key, sha) for key, sha in sorted(written.items())]
        bad = [x for got in run_pool(check_job, jobs, a.jobs, "check") for x in got]
        print(json.dumps({"cells": len(written), "problems": bad}, indent=1))
        return 1 if bad else 0
    skip = {} if a.no_skip else None
    rep = write_all(lots, a.state, a.backup_dir, a.force, a.jobs, project, write=a.write, skip=skip,
                    stops_path=a.stops)
    print(json.dumps(rep, indent=1))
    return 1 if rep["problems"] or rep["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
