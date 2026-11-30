"""Foraging ground, livestock, and the car-rate script for Springfield.

The compiled city already has TownZone (urban foraging) and ParkingStall.
What it does not have is forest, field, and ranch zones, so the countryside
does not forage and no cows, pigs, or chickens are placed.

This paints those zones into objects.lua from the vegetation and landscape
bitmaps. Chickens go in town yards. Cows and pigs go on open ground outside
town. It also installs SpringfieldCars.lua, which raises the parking-stall
spawn rate only when Springfield is the world's only map.

Open-country herds (cow, pig and their large kinds on any open ground outside
town) are left out on the metro map by default (--open-herds auto): there
tools/rural_life.py puts the farm livestock where vanilla has it, on fenced
pastures and paddocks beside the farms, with a stock tank and a gate. Town
chickens stay here either way. --open-herds on brings the old herds back.

Idempotent: safe to run again on lots it already wrote.

Frames. The bitmaps and footprints are the KnoxMap project's own tiles. On the
metro map (tools/metro_region.json present) the project is SpringfieldMetro,
whose tile 0,0 is live tile region_world x0,y0: TownZones read from objects.lua
(live tiles, --objects-frame live) are moved into the project frame for the
scan, and every zone written goes back out by +x0,+y0 into the live frame. On
the old map the project is SpringfieldMO and zones are written in its own
frame, as before. The map folder is SPRINGFIELD_LOTS (required on the metro
map; tools/lots_target.py refuses game folders and the main checkout).

Usage:
  .\\tools\\knoxmap\\KnoxMap\\.venv\\Scripts\\python.exe tools\\add_life.py
"""
from __future__ import annotations

import argparse
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOX = os.path.join(ROOT, "tools", "knoxmap", "KnoxMap")
sys.path.insert(0, KNOX)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.chdir(KNOX)

import lots_target  # noqa: E402
import zone_block  # noqa: E402

from generator import pz_colors as C  # noqa: E402
from knoxbuild.bitmaps import read_rgb_rows, same_colour  # noqa: E402

STEP = 32
MAX_CELLS = 8  # 256 tiles, one lot cell
# Backyard flocks inside town. Vanilla Kentucky has 93 chicken flocks
# (chicken, chickensmall, poultry Ranch zones) on ~266 km^2, about 0.35 a km^2,
# most of them on farms; at a flock every 250 m town yards came to ~10x that, on
# top of the coop flocks tools/rural_life.py puts on every farm. About 800 m
# apart (pre-flight C5, 2026-11-19), and a cap to match.
CHICKEN_GAP = 25  # cells of STEP, about 800 metres between flocks
CHICKEN_CAP = 600
# Herds outside town, about a kilometre apart.
HERD_GAP = 14
SQUARE = (10740, 7570, 10820, 7645)  # x0, y0, x1, y1 exclusive, city canvas tiles
BEGIN = "  -- springfield-life"
END = "  -- /springfield-life"

TREE = (
    C.TREES, C.TREES_DARK_GRASS, C.LOT_OF_GRASS_AND_TREES,
    C.BUSHES_TREES_DARK_GRASS, C.TREE_BIG, C.TREE_HUGE, C.TREE_GIANT,
    C.TREE_SMALL,
)
GRASS = (
    C.GRASS_ON_DARK, C.SHORT_GRASS, C.BUSHES, C.FLOWERS,
    C.DENSE_BUSHES_GRASS, C.SPARSE_TREES,
)
PAVED = (
    C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT,
    C.DARK_POTHOLE, C.LIGHT_POTHOLE, C.PALE_CONCRETE, C.PAVING,
    C.LIGHT_ASPHALT,
)
# Pasture is a landscape colour. The vegetation bitmap is black there, so a
# field scan that only reads vegetation misses most of the countryside.
GROUND = (C.DARK_GRASS, C.MEDIUM_GRASS, C.LIGHT_GRASS)

DEEP, FOREST, VEG, FARM = 1, 2, 3, 4
KIND_NAME = {DEEP: "DeepForest", FOREST: "Forest", VEG: "Vegitation", FARM: "FarmLand"}

TOWN_RE = re.compile(
    r'type = "TownZone", x = (-?\d+), y = (-?\d+), z = 0, width = (\d+), height = (\d+)'
)


def map_dir(mod_root: str) -> str:
    maps = os.path.join(mod_root, "common", "media", "maps")
    for name in sorted(os.listdir(maps)):
        if name.startswith("Springfield"):
            return os.path.join(maps, name)
    raise SystemExit(f"no Springfield map folder under {maps}")


def classify(out_dir: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int]:
    """Return class, grass, paved, town grids and the tile width and height."""
    info_name = next(n for n in os.listdir(out_dir) if n.endswith("_info.json"))
    stem = info_name[: -len("_info.json")]
    veg_path = os.path.join(out_dir, f"{stem}_veg.bmp")
    land_path = os.path.join(out_dir, f"{stem}.bmp")
    from PIL import Image
    with Image.open(veg_path) as img:
        width, height = img.size
    gh, gw = (height + STEP - 1) // STEP, (width + STEP - 1) // STEP
    tree = np.zeros((gh, gw), dtype=np.float32)
    grass = np.zeros((gh, gw), dtype=np.float32)
    paved = np.zeros((gh, gw), dtype=np.float32)
    water = np.zeros((gh, gw), dtype=np.float32)
    for gy in range(gh):
        top = gy * STEP
        bot = min(top + STEP, height)
        veg = read_rgb_rows(veg_path, top, bot, width)
        land = read_rgb_rows(land_path, top, bot, width)
        veg = veg[::4, ::4]
        land = land[::4, ::4]
        tree_m = np.zeros(veg.shape[:2], dtype=bool)
        for colour in TREE:
            tree_m |= same_colour(veg, colour)
        grass_m = np.zeros(veg.shape[:2], dtype=bool)
        for colour in GRASS:
            grass_m |= same_colour(veg, colour)
        paved_m = np.zeros(land.shape[:2], dtype=bool)
        for colour in PAVED:
            paved_m |= same_colour(land, colour)
        ground_m = np.zeros(land.shape[:2], dtype=bool)
        for colour in GROUND:
            ground_m |= same_colour(land, colour)
        water_m = same_colour(land, C.WATER)
        cell = STEP // 4

        def pack(mask: np.ndarray) -> np.ndarray:
            rows, cols = mask.shape
            if rows == 0 or cols == 0:
                return np.zeros(gw, dtype=np.float32)
            usable = min(cols, gw * cell)
            trimmed = np.zeros((rows, gw * cell), dtype=bool)
            trimmed[:, :usable] = mask[:, :usable]
            return trimmed.reshape(rows, gw, cell).mean(axis=(0, 2))

        tree[gy] = pack(tree_m)
        grass[gy] = np.maximum(pack(grass_m), pack(ground_m))
        paved[gy] = pack(paved_m)
        water[gy] = pack(water_m)
        if gy % 80 == 0:
            print(f"  scanned {top} of {height}", flush=True)
    grid = np.zeros((gh, gw), dtype=np.uint8)
    open_ground = (water < 0.25) & (paved < 0.45)
    grid[(tree >= 0.72) & open_ground] = DEEP
    grid[(grid == 0) & (tree >= 0.40) & open_ground] = FOREST
    grid[(grid == 0) & (grass >= 0.40) & open_ground] = VEG
    return grid, grass, paved, water, width, height


def raster_rects(rects: list[tuple[int, int, int, int]], gh: int, gw: int) -> np.ndarray:
    out = np.zeros((gh, gw), dtype=bool)
    for x, y, w, h in rects:
        x0 = max(0, x // STEP)
        y0 = max(0, y // STEP)
        x1 = min(gw, (x + w + STEP - 1) // STEP)
        y1 = min(gh, (y + h + STEP - 1) // STEP)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = True
    return out


def load_town(objects_path: str, shift: tuple[int, int] = (0, 0)) -> list[tuple[int, int, int, int]]:
    """TownZone rectangles of objects.lua, moved by -shift (live -> project frame)."""
    text = open(objects_path, encoding="utf-8").read()
    # Ignore a previous life block so town comes from the compiled city only.
    text = re.sub(r"\n  -- springfield-life\n.*?\n  -- /springfield-life", "", text, flags=re.S)
    return [(int(x) - shift[0], int(y) - shift[1], int(w), int(h)) for x, y, w, h in TOWN_RE.findall(text)]


def frames(objects_frame: str) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int, int, int]]:
    """(objects.lua -> project shift, project -> written zones shift, the Square in project tiles)."""
    ox, oy = lots_target.project_origin() if lots_target.is_metro() else (0, 0)
    # The Square is a city canvas box; the city canvas is live (40960, 39936).
    sx = lots_target.CITY_OFFSET[0] - ox if lots_target.is_metro() else 0
    sy = lots_target.CITY_OFFSET[1] - oy if lots_target.is_metro() else 0
    square = (SQUARE[0] + sx, SQUARE[1] + sy, SQUARE[2] + sx, SQUARE[3] + sy)
    read = (ox, oy) if objects_frame == "live" else (0, 0)
    return read, (ox, oy), square


def building_centers(out_dir: str, gh: int, gw: int) -> np.ndarray:
    stem = next(n for n in os.listdir(out_dir) if n.endswith("_info.json"))[: -len("_info.json")]
    path = os.path.join(out_dir, f"{stem}_footprints.npz")
    header = np.load(path)["header"]
    hit = np.zeros((gh, gw), dtype=bool)
    xs = header[:, 0] + header[:, 2] // 2
    ys = header[:, 1] + header[:, 3] // 2
    gx = np.clip(xs // STEP, 0, gw - 1)
    gy = np.clip(ys // STEP, 0, gh - 1)
    hit[gy, gx] = True
    return hit


def near_town(town: np.ndarray) -> np.ndarray:
    near = town.copy()
    for _ in range(2):
        grown = near.copy()
        grown[1:] |= near[:-1]
        grown[:-1] |= near[1:]
        grown[:, 1:] |= near[:, :-1]
        grown[:, :-1] |= near[:, 1:]
        near = grown
    return near


def merge(grid: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """Rectangles (x, y, w, h, class) in tiles."""
    gh, gw = grid.shape
    active: dict[tuple[int, int, int], int] = {}
    rects: list[tuple[int, int, int, int, int]] = []

    def emit(x0: int, x1: int, y0: int, y1: int, kind: int) -> None:
        if y1 <= y0 or x1 <= x0 or kind == 0:
            return
        rects.append((x0 * STEP, y0 * STEP, (x1 - x0) * STEP, (y1 - y0) * STEP, kind))

    for y in range(gh):
        runs: list[tuple[int, int, int]] = []
        x = 0
        row = grid[y]
        while x < gw:
            kind = int(row[x])
            if kind == 0:
                x += 1
                continue
            x1 = x + 1
            while x1 < gw and int(row[x1]) == kind and (x1 - x) < MAX_CELLS:
                x1 += 1
            runs.append((x, x1, kind))
            x = x1
        nxt: dict[tuple[int, int, int], int] = {}
        for x0, x1, kind in runs:
            key = (x0, x1, kind)
            y0 = active.get(key)
            if y0 is not None and (y - y0) < MAX_CELLS:
                nxt[key] = y0
            else:
                if y0 is not None:
                    emit(x0, x1, y0, y, kind)
                nxt[key] = y
        for key, y0 in active.items():
            if key not in nxt:
                emit(key[0], key[1], y0, y, key[2])
        active = nxt
    for key, y0 in active.items():
        emit(key[0], key[1], y0, gh, key[2])
    return rects


def center_mask(rects: list[tuple[int, int, int, int]], gh: int, gw: int) -> np.ndarray:
    """Cells whose middle tile sits inside a rectangle."""
    out = np.zeros((gh, gw), dtype=bool)
    half = STEP // 2
    for x, y, w, h in rects:
        gx0 = max(0, (x - half + STEP - 1) // STEP)
        gy0 = max(0, (y - half + STEP - 1) // STEP)
        gx1 = min(gw - 1, (x + w - 1 - half) // STEP)
        gy1 = min(gh - 1, (y + h - 1 - half) // STEP)
        if gx1 >= gx0 and gy1 >= gy0:
            out[gy0:gy1 + 1, gx0:gx1 + 1] = True
    return out


def place_animals(grid, grass, paved, water, town, towns, centers, width, height, square=SQUARE):
    gh, gw = grid.shape
    # Separate maps. A herd's spacing reaches into town, and a chicken
    # claim there was blocking every pasture along the city edge.
    in_town = center_mask(towns, gh, gw)
    chicken_taken = np.zeros((gh, gw), dtype=bool)
    herd_taken = np.zeros((gh, gw), dtype=bool)
    herds: list[tuple[str, int, int, int, int]] = []

    def free(board: np.ndarray, cy: int, cx: int, gap: int) -> bool:
        y0, y1 = max(0, cy - gap), min(gh, cy + gap + 1)
        x0, x1 = max(0, cx - gap), min(gw, cx + gap + 1)
        return not board[y0:y1, x0:x1].any()

    def claim(board: np.ndarray, cy: int, cx: int, gap: int) -> None:
        y0, y1 = max(0, cy - gap), min(gh, cy + gap + 1)
        x0, x1 = max(0, cx - gap), min(gw, cx + gap + 1)
        board[y0:y1, x0:x1] = True

    def fits(x: int, y: int, w: int, h: int, allow_town: bool, avoid_buildings: bool) -> bool:
        if x < 0 or y < 0 or x + w > width or y + h > height:
            return False
        if not (x + w <= square[0] or x >= square[2] or y + h <= square[1] or y >= square[3]):
            return False
        x0, y0 = max(0, x // STEP), max(0, y // STEP)
        x1, y1 = min(gw, (x + w + STEP - 1) // STEP), min(gh, (y + h + STEP - 1) // STEP)
        # A backyard flock must not sit on a house. A herd may stand beside a barn.
        if avoid_buildings and centers[y0:y1, x0:x1].any():
            return False
        if water[y0:y1, x0:x1].max() > 0.2:
            return False
        if not allow_town and town[y0:y1, x0:x1].any():
            return False
        return True

    def stamp(name: str, cx: int, cy: int, w: int, h: int, allow_town: bool) -> bool:
        x = cx * STEP + STEP // 2 - w // 2
        y = cy * STEP + STEP // 2 - h // 2
        x = max(0, min(x, width - w))
        y = max(0, min(y, height - h))
        if not fits(x, y, w, h, allow_town, allow_town):
            return False
        herds.append((name, x, y, w, h))
        return True

    chickens = 0
    for cy in range(gh):
        for cx in range(gw):
            if chickens >= CHICKEN_CAP:
                break
            if not in_town[cy, cx] or centers[cy, cx]:
                continue
            if grass[cy, cx] < 0.30 or paved[cy, cx] > 0.35 or water[cy, cx] > 0.15:
                continue
            if not free(chicken_taken, cy, cx, CHICKEN_GAP):
                continue
            if stamp("chickensmall", cx, cy, 10, 8, True):
                claim(chicken_taken, cy, cx, CHICKEN_GAP)
                chickens += 1
        if chickens >= CHICKEN_CAP:
            break

    for cy in range(gh):
        for cx in range(gw):
            if town[cy, cx] or centers[cy, cx]:
                continue
            kind = int(grid[cy, cx])
            # Pasture only. Woods forage, they do not hold a herd.
            if kind not in (FARM, VEG):
                continue
            if paved[cy, cx] > 0.35 or water[cy, cx] > 0.15:
                continue
            if not free(herd_taken, cy, cx, HERD_GAP):
                continue
            roll = (cx * 73856093 ^ cy * 19349663) & 0xFFFFFFFF
            cow = (roll & 1) == 0
            big = False
            if cy > 1 and cx > 1 and cy + 2 < gh and cx + 2 < gw:
                patch = town[cy - 2:cy + 3, cx - 2:cx + 3]
                woods = grid[cy - 2:cy + 3, cx - 2:cx + 3]
                if not patch.any() and int((woods == DEEP).sum()) == 0 and float(grass[cy - 2:cy + 3, cx - 2:cx + 3].mean()) > 0.5:
                    big = (roll % 3) == 0
            if cow and big:
                name, w, h = "cowlarge", 36, 30
            elif cow:
                name, w, h = "cow", 22, 18
            elif big:
                name, w, h = "piglarge", 32, 26
            else:
                name, w, h = "pig", 18, 16
            if stamp(name, cx, cy, w, h, False):
                claim(herd_taken, cy, cx, HERD_GAP)
    return herds


def open_herds(choice: str) -> bool:
    """Whether open-country herds are placed: on the metro map rural_life.py owns them."""
    if choice == "auto":
        return not lots_target.is_metro()
    return choice == "on"


def splice(path: str, lines: list[str]) -> None:
    """Our block in objects.lua, replaced on every run (tools/zone_block.py)."""
    zone_block.splice(path, BEGIN, END, lines)


def deploy_cars(mod_root: str) -> str:
    src = os.path.join(ROOT, "tools", "SpringfieldCars.lua")
    dst = os.path.join(mod_root, "common", "media", "lua", "shared", "KnoxMap", "SpringfieldCars.lua")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, encoding="utf-8") as f:
        data = f.read()
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(data)
    return dst


def targets(mod_root: str | None = None) -> tuple[str, str | None]:
    """(map folder whose objects.lua is painted, mod folder for SpringfieldCars.lua
    or None to skip), through tools/lots_target.py: --mod-root, else SPRINGFIELD_LOTS
    and SPRINGFIELD_MOD (the cars copy is skipped when that is unset on the metro map)."""
    if mod_root:
        mod = str(lots_target.guard(mod_root, "mod folder"))
        return map_dir(mod), mod
    side = lots_target.side_mod_dir()
    return str(lots_target.lots_dir()), (str(side) if side else None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mod-root", default=None,
                        help="mod folder: its common/media/maps/Springfield* objects.lua is painted and "
                             "SpringfieldCars.lua copied in (default: SPRINGFIELD_LOTS; "
                             "cars go to SPRINGFIELD_MOD, skipped when unset)")
    parser.add_argument("--project", default=str(lots_target.knox_project()),
                        help="KnoxMap project (default: SpringfieldMetro on the metro map, else SpringfieldMO)")
    parser.add_argument("--objects-frame", choices=("live", "project"), default="live",
                        help="metro map: the frame of objects.lua's TownZones (place_metro.py writes live tiles)")
    parser.add_argument("--cache", action="store_true")
    parser.add_argument("--open-herds", choices=("auto", "on", "off"), default="auto",
                        help="cows and pigs on open ground outside town (auto: off on the metro map, "
                             "where tools/rural_life.py puts livestock on the farms' pastures)")
    args = parser.parse_args()
    folder, car_mod = targets(args.mod_root)
    lots_target.guard(args.project, "KnoxMap project")   # its _life_grid.npz cache is written
    read_shift, out_shift, square = frames(args.objects_frame)
    print(f"project {args.project}; zones written +{out_shift[0]},+{out_shift[1]}", flush=True)
    objects = os.path.join(folder, "objects.lua")
    if not os.path.isfile(objects):
        raise SystemExit(f"missing {objects}")
    cache = os.path.join(args.project, "_life_grid.npz")
    if args.cache and os.path.isfile(cache):
        print("reading cached ground", flush=True)
        saved = np.load(cache)
        grid = saved["grid"]
        grass, paved, water = saved["grass"], saved["paved"], saved["water"]
        width, height = int(saved["width"]), int(saved["height"])
    else:
        print("reading ground", flush=True)
        grid, grass, paved, water, width, height = classify(args.project)
        np.savez(cache, grid=grid, grass=grass, paved=paved, water=water,
                 width=np.int32(width), height=np.int32(height))
    print("town and buildings", flush=True)
    towns = load_town(objects, read_shift)
    gh, gw = grid.shape
    town = raster_rects(towns, gh, gw)
    # Urban cells keep TownZone foraging. Rural grass beside town stays vegetation;
    # open grass away from town is farmland.
    edge = near_town(town)
    farm = (grid == VEG) & ~edge
    grid[farm] = FARM
    grid[town] = 0
    centers = building_centers(args.project, gh, gw)
    print("merging zones", flush=True)
    rects = merge(grid)
    herds = place_animals(grid, grass, paved, water, town, towns, centers, width, height, square)
    if not open_herds(args.open_herds):
        herds = [hd for hd in herds if hd[0] == "chickensmall"]
    lines = []
    counts: dict[str, int] = {}
    for x, y, w, h, kind in rects:
        name = KIND_NAME[kind]
        # The bitmap edge can run past the map. Clamp.
        if x >= width or y >= height:
            continue
        w = min(w, width - x)
        h = min(h, height - y)
        if w < STEP or h < STEP:
            continue
        lines.append(
            f'  {{ name = "", type = "{name}", x = {x + out_shift[0]}, y = {y + out_shift[1]}, z = 0, '
            f'width = {w}, height = {h} }}'
        )
        counts[name] = counts.get(name, 0) + 1
    for name, x, y, w, h in herds:
        lines.append(
            f'  {{ name = "{name}", type = "Ranch", x = {x + out_shift[0]}, y = {y + out_shift[1]}, z = 0, '
            f'width = {w}, height = {h} }}'
        )
        counts[name] = counts.get(name, 0) + 1
    if not lines:
        raise SystemExit("no life zones were placed")
    splice(objects, lines)
    cars = deploy_cars(car_mod) if car_mod else "skipped (sync_mod.py copies SpringfieldCars.lua)"
    print(f"wrote {len(lines)} zones into {objects}")
    for key in sorted(counts):
        print(f"  {key}: {counts[key]}")
    print(f"cars -> {cars}")


if __name__ == "__main__":
    main()
