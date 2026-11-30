"""The building step for the metro region: tiled, and its yards in sections.

knoxbuild/build.py builds a metro map (one whose _info.json names a
metro_warp) with these in place of its whole-canvas arrays:

  * the road classes, the road weights and the street finder's ground read
    off the bitmaps a block at a time (knoxbuild/tiles.TileGrid), and
    occupied/lots held as the blocks the buildings touched;
  * the walls shared with the building next door worked out per building from
    its neighbours, not from a whole-canvas owner array;
  * the front paths, drives and back yards (knoxbuild/yards.paint_paths) drawn
    in sections like the generator's (generator/sectioned.py): each section
    process reads its window of the ground, draws every house its window
    holds, in the build's order, with every random choice seeded by the
    house's own tiles, and writes its core back. Drives, porch lights and yard
    fences are kept by the section whose core holds them, and put in one
    canonical order, so any sections give the same lists.

Petrol pumps, graves, fences, zones and the paper map stay single passes in
the build process (their choices run in order over the whole map), reading
and writing the bitmaps a block at a time.

The block pipeline (tools/metro_blocks.py) runs build() in phases, with the
buildings laid out a lot-cell block at a time in processes of their own: see
"the block pipeline" below (plan, prewarm, block, finish).

Sections: KNOXBUILD_SECTION_GRID ("2x2") or KNOXBUILD_SECTION_TILES (default
6000), KNOXBUILD_SECTION_MARGIN (512), KNOXBUILD_SECTION_JOBS at a time (1),
each killed above KNOXBUILD_SECTION_CAP_GB (its whole process tree). With
KNOXBUILD_TREE_CAP_GB (what the build process and its sections may hold
together) fit_yards lowers the jobs and the section size to what fits beside
the build process, and caps each section at its share.
"""
from __future__ import annotations

import json
import math
import os
import pickle
import subprocess
import sys
import time

import numpy as np

from generator import pz_colors as C

from .bitmaps import read_window, same_colour, write_window
from .tiles import TileGrid, bmp_loader

PLAN = "sections_build"


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S") + " build sections: " + msg, flush=True)


# ---- whole-canvas reads, a block at a time -------------------------------------------------

# Blocks a read-only grid keeps by default: a little over five rows of blocks
# of the metro canvas (46200 tiles: 91 blocks a row), 128 MB of a byte grid.
# Enough for every reader that goes over the map in rows (Context, the street
# finder's spatial pass); a reader in build order keeps its whole grid
# instead (cache=None: lazy_road_weight in the plan).
GRAY_BLOCKS = 512


def lazy_gray(path: str, height: int, width: int, cache: int | None = GRAY_BLOCKS) -> TileGrid:
    grid = TileGrid(height, width, np.uint8, loader=bmp_loader(path), cache=cache)
    grid.path = path        # _gray_window reads it straight off the bitmap
    return grid


def lazy_rgb(path: str, height: int, width: int, cache: int | None = 256) -> TileGrid:
    return TileGrid(height, width, np.uint8, channels=3, loader=bmp_loader(path), cache=cache)


def _ground_path(out_dir: str, map_name: str) -> str | None:
    path = os.path.join(out_dir, f"{map_name}_ground_base.bmp")
    if not os.path.exists(path):
        path = os.path.join(out_dir, f"{map_name}.bmp")
    return path if os.path.exists(path) else None


def _gray_window(grid, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
    """grid.window(y0, y1, x0, x1) of a lazy_gray grid, read straight off its
    bitmap: the same bytes (what lies off the grid reads 0), without going
    through the grid's block cache. A loader of another grid that reads its
    blocks in build order (lazy_road_weight) would otherwise churn that cache:
    each of its blocks reads up to nine of the grid's, never the same ones
    twice running."""
    path = getattr(grid, "path", None)
    if path is None:
        return grid.window(y0, y1, x0, x1)
    out = read_window(path, x0, y0, x1, y1)
    h, w = grid.shape[:2]
    if y0 < 0:
        out[:min(out.shape[0], -y0)] = 0
    if y1 > h:
        out[max(0, h - y0):] = 0
    if x0 < 0:
        out[:, :min(out.shape[1], -x0)] = 0
    if x1 > w:
        out[:, max(0, w - x0):] = 0
    return out


# Water in the road weights: past ROAD_WEIGHT, so a footprint is nudged off it, what is
# left on it is cut away and one still mostly on it is refused, as on a road. With the
# square round it, where an outside wall or a door's outside square would stand.
# Footprints (Microsoft's and Overture's too) stood in ponds: a house in one, its doors
# opening onto the water (proof run 3, cell 63_56). Two squares wide: the compile lays
# the shore blend (blends_natural_02) on the square next to water, and a door one
# square off still opened onto it (proof run 4, cell 63_56 again).
WATER_WEIGHT = 9
WATER_RING = 2


def mark_water(weight: np.ndarray, ground: np.ndarray) -> None:
    wet = same_colour(ground, C.WATER)
    padded = np.pad(wet, WATER_RING)
    near = wet.copy()
    for dy in range(2 * WATER_RING + 1):
        for dx in range(2 * WATER_RING + 1):
            near |= padded[dy:dy + wet.shape[0], dx:dx + wet.shape[1]]
    weight[near & (weight != 8)] = WATER_WEIGHT     # a rail bridge stays rail (RoadClear)


def lazy_road_weight(out_dir: str, map_name: str, height: int, width: int,
                     road_hierarchy, areas, yard_areas,
                     cache: int | None = None) -> TileGrid | None:
    """build._road_weight a block at a time (the same rules: pavement 1,
    carriageway 2, the road class where one is drawn, yards 0, rails 8 with
    the tile round them).

    `cache`: the blocks kept. The plan places buildings biggest first, so it
    asks for these blocks in no order of place at all, and buildings stand in
    6,081 of the metro's 7,007 blocks: it keeps every block it reads (None,
    at most one byte a tile, 1.5 GB on the metro), each read off the bitmaps
    once. The finish reads them in rows (the yard fences, by position) and
    keeps ROAD_WEIGHT_BLOCKS."""
    from generator.rail_tiles import RAIL_RULES

    path = _ground_path(out_dir, map_name)
    if path is None:
        return None
    rail_colours = {colour for _label, colour, _tile in RAIL_RULES if colour[0] != 206}

    def load(y0, x0, y1, x1):
        m = WATER_RING        # margin: the water ring reaches this far into the block
        ground = read_window(path, x0 - m, y0 - m, x1 + m, y1 + m)
        weight = np.zeros(ground.shape[:2], dtype=np.int8)
        weight[same_colour(ground, C.PALE_CONCRETE)] = 1
        for colour in (C.DARK_ASPHALT, C.MEDIUM_ASPHALT, C.LIGHT_ASPHALT,
                       C.DARKEST_ASPHALT, C.DARK_POTHOLE, C.LIGHT_POTHOLE):
            weight[same_colour(ground, colour)] = 2
        classified = None
        if road_hierarchy is not None:
            classified = _gray_window(road_hierarchy, y0 - m, y1 + m, x0 - m, x1 + m)
            weight[classified > 0] = classified[classified > 0]
        if areas is not None:
            yards = areas.mask_window(yard_areas, x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m)
            if classified is not None:
                yards = yards & (classified == 0)
            weight[yards] = 0
        rail = (ground[:, :, 0] == 206) & np.isin(ground[:, :, 1], (1, 2))
        for colour in rail_colours:
            rail |= same_colour(ground, colour)
        padded = np.pad(rail, 1)
        clear = rail.copy()
        for dy in range(3):
            for dx in range(3):
                clear |= padded[dy:dy + rail.shape[0], dx:dx + rail.shape[1]]
        weight[clear] = 8
        mark_water(weight, ground)
        return weight[m:-m, m:-m]

    # A block is 512 x 512 bytes here (0.25 MB). 256 of them was a ring the
    # metro's ~6,300 blocks went round and round, each read off the bitmaps
    # again (and so was 4096 in the plan, at ~40% misses).
    return TileGrid(height, width, np.int8, loader=load, cache=cache)


# The finish's road weights (blocks_state): about 1 GB at most; the finish
# reads them in rows, so what it drops it does not want again soon.
ROAD_WEIGHT_BLOCKS = 4096


# What the street finder reads of the ground, a byte a tile: paved (the
# pavement, carriageway and darkest asphalt it walks to) and water.
STREET_PAVED, STREET_WATER = 1, 2
# Blocks of it kept: the finder is asked in rows (StreetFinder.sides), and a
# window (the footprint and STREET_LOOK_TILES round it) reaches at most the
# rows of blocks above and below its own: three rows, 273 blocks of the
# metro's 91 a row, and this keeps 5.6 rows.
STREET_BLOCKS = 512


class StreetFinder:
    """build._street_finder over the ground read a block at a time: the same
    walk out from each side of a footprint, on the same tiles.

    Called as finder(x0, y0, w, h) it answers one footprint. The plan asks
    `sides` for every footprint at once, after placing them all (where the
    street is does not depend on what was placed: only the ground and the
    road classes), and answers them in rows of blocks, so each block of the
    ground and of the road classes is read once. Asked one at a time in
    build order (biggest first, all over the map), the blocks went round a
    cache too small to hold them, and the whole ground window was read off
    the bitmap for every footprint: 90% of the plan's time on the metro."""

    def __init__(self, path: str, height: int, width: int, road_hierarchy,
                 cache: int | None = STREET_BLOCKS):
        self.H, self.W = height, width
        self.road_hierarchy = road_hierarchy
        paved_colours = (C.PALE_CONCRETE, C.MEDIUM_ASPHALT, C.DARKEST_ASPHALT)

        def load(y0, x0, y1, x1):
            g = read_window(path, x0, y0, x1, y1)
            code = np.zeros(g.shape[:2], dtype=np.uint8)
            for c in paved_colours:
                code[same_colour(g, c)] |= STREET_PAVED
            code[same_colour(g, C.WATER)] |= STREET_WATER
            return code

        self.ground = TileGrid(height, width, np.uint8, loader=load, cache=cache)

    def __call__(self, x0: int, y0: int, w: int, h: int):
        from .build import SHORE_LOOK_TILES, STREET_LOOK_TILES

        H, W = self.H, self.W
        reach = STREET_LOOK_TILES + 1
        wx0, wy0 = x0 - reach, y0 - reach
        wx1, wy1 = x0 + w + reach, y0 + h + reach
        # Off the canvas reads 0 (neither paved nor water); the walk stops at
        # the canvas edge before it would look there.
        code = self.ground.window(wy0, wy1, wx0, wx1)
        paved = (code & STREET_PAVED) != 0
        water = (code & STREET_WATER) != 0
        ranks = (self.road_hierarchy.window(wy0, wy1, wx0, wx1)
                 if self.road_hierarchy is not None else None)
        best, best_score = None, STREET_LOOK_TILES + 1
        wet = {}
        for name, (dx, dy) in (("N", (0, -1)), ("S", (0, 1)), ("W", (-1, 0)), ("E", (1, 0))):
            if dx == 0:
                starts = [(x0 + w * f // 4, y0 if dy < 0 else y0 + h - 1) for f in (1, 2, 3)]
            else:
                starts = [(x0 if dx < 0 else x0 + w - 1, y0 + h * f // 4) for f in (1, 2, 3)]
            near_water = SHORE_LOOK_TILES + 1
            for sx, sy in starts:
                for d in range(1, STREET_LOOK_TILES + 1):
                    x, y = sx + dx * d, sy + dy * d
                    if not (0 <= x < W and 0 <= y < H):
                        break
                    lx, ly = x - wx0, y - wy0
                    if d <= SHORE_LOOK_TILES and water[ly, lx]:
                        near_water = min(near_water, d)
                    if paved[ly, lx]:
                        rank = int(ranks[ly, lx]) if ranks is not None else 0
                        score = d - min(5.0, rank * 0.6)
                        if score < best_score:
                            best, best_score = name, score
                        break
            wet[name] = near_water
        if best is not None:
            return best
        if min(wet.values()) <= SHORE_LOOK_TILES:
            away = {"N": "S", "S": "N", "W": "E", "E": "W"}[
                min(wet, key=lambda name: (wet[name], name))]
            return max(wet, key=lambda name: (wet[name], name == away, name))
        return None

    def sides(self, boxes: list, progress=None) -> list:
        """finder(*box) for every (x0, y0, w, h) in `boxes`, in their order,
        worked out in rows of blocks. `progress(done, total)` now and then."""
        from .tiles import BLOCK

        out = [None] * len(boxes)
        order = sorted(range(len(boxes)), key=lambda k: (
            boxes[k][1] // BLOCK, boxes[k][0] // BLOCK, boxes[k][1], boxes[k][0], k))
        for n, k in enumerate(order):
            out[k] = self(*boxes[k])
            if progress is not None and (n + 1) % 5000 == 0:
                progress(n + 1, len(boxes))
        return out


def lazy_street_finder(out_dir: str, map_name: str, height: int, width: int,
                       road_hierarchy):
    """build._street_finder for a metro map (StreetFinder), or a finder that
    answers None when the map has no ground bitmap (as before)."""
    path = _ground_path(out_dir, map_name)
    if path is None:
        return _NoStreets()
    return StreetFinder(path, height, width, road_hierarchy)


class _NoStreets:
    def __call__(self, *_a):
        return None

    def sides(self, boxes: list, progress=None) -> list:
        return [None] * len(boxes)


class RoadClear:
    """`fronts | {every rail-clear tile}` for build_fences' keep_clear, without
    listing the rail tiles of the whole canvas: a tile is clear if it is in
    front of a door or the road weights mark it as track (8)."""

    def __init__(self, fronts: set, road_weight):
        self.fronts = fronts
        self.road_weight = road_weight

    def __bool__(self) -> bool:
        return True

    def __contains__(self, xy) -> bool:
        if xy in self.fronts:
            return True
        if self.road_weight is None:
            return False
        x, y = xy
        h, w = self.road_weight.shape[:2]
        return 0 <= x < w and 0 <= y < h and int(self.road_weight[y, x]) == 8


def party_walls_local(decided: list, storeys: list, height: int, width: int,
                      progress=None) -> list[dict]:
    """build.py's owner array and _party_walls, worked out per building over
    the window round it: each building's neighbours painted into the window
    in build order, as they were painted into the whole canvas."""
    from .build import _party_walls

    cell = 64
    grid: dict = {}
    for j, d in enumerate(decided):
        x0, y0, w, h = d[2], d[3], d[4], d[5]
        for gy in range(max(0, y0) // cell, max(0, y0 + h - 1) // cell + 1):
            for gx in range(max(0, x0) // cell, max(0, x0 + w - 1) // cell + 1):
                grid.setdefault((gx, gy), []).append(j)
    out = []
    for j, d in enumerate(decided):
        x0, y0, w, h, fp = d[2], d[3], d[4], d[5], d[6]
        ax0, ay0 = max(0, x0 - 1), max(0, y0 - 1)
        ax1, ay1 = min(width, x0 + w + 1), min(height, y0 + h + 1)
        local = np.full((max(0, ay1 - ay0), max(0, ax1 - ax0)), -1, dtype=np.int32)
        near = set()
        for gy in range(ay0 // cell, max(ay0, ay1 - 1) // cell + 1):
            for gx in range(ax0 // cell, max(ax0, ax1 - 1) // cell + 1):
                near.update(grid.get((gx, gy), ()))
        for k in sorted(near):
            dk = decided[k]
            kx0, ky0, kw, kh, kfp = dk[2], dk[3], dk[4], dk[5], dk[6]
            # The canvas view the whole-canvas painting used, then its part
            # inside this window.
            vy1, vx1 = min(height, ky0 + kh), min(width, kx0 + kw)
            if vy1 <= ky0 or vx1 <= kx0:
                continue
            m = kfp.mask[:vy1 - ky0, :vx1 - kx0]
            iy0, ix0 = max(ky0, ay0), max(kx0, ax0)
            iy1, ix1 = min(vy1, ay1), min(vx1, ax1)
            if iy1 <= iy0 or ix1 <= ix0:
                continue
            sub = m[iy0 - ky0:iy1 - ky0, ix0 - kx0:ix1 - kx0]
            view = local[iy0 - ay0:iy1 - ay0, ix0 - ax0:ix1 - ax0]
            view[sub] = k
        out.append(_party_walls(_Shifted(local, ax0, ay0, height, width), j, x0, y0,
                                fp.mask, storeys))
        if progress is not None:
            progress.tick(j + 1)
    if progress is not None:
        progress.done()
    return out


class _Shifted:
    """A window of the owner array that answers in canvas tiles."""

    def __init__(self, local, ox, oy, height, width):
        self.local, self.ox, self.oy = local, ox, oy
        self.shape = (height, width)

    def __getitem__(self, key):
        ky, kx = key
        if isinstance(ky, slice):
            y0, y1 = ky.start or 0, ky.stop
            x0, x1 = kx.start or 0, kx.stop
            out = np.full((max(0, y1 - y0), max(0, x1 - x0)), -1, dtype=np.int32)
            h, w = self.local.shape
            a0, a1 = max(y0, self.oy), min(y1, self.oy + h)
            b0, b1 = max(x0, self.ox), min(x1, self.ox + w)
            if a1 > a0 and b1 > b0:
                out[a0 - y0:a1 - y0, b0 - x0:b1 - x0] = \
                    self.local[a0 - self.oy:a1 - self.oy, b0 - self.ox:b1 - self.ox]
            return out
        y, x = int(ky) - self.oy, int(kx) - self.ox
        h, w = self.local.shape
        return self.local[y, x] if 0 <= y < h and 0 <= x < w else -1


# ---- the yards, in sections --------------------------------------------------------------

def section_layout(width: int, height: int) -> dict:
    from generator.sectioned import layout

    grid = os.environ.get("KNOXBUILD_SECTION_GRID", "").strip().lower()
    tiles = int(os.environ.get("KNOXBUILD_SECTION_TILES") or 6000)
    margin = int(os.environ.get("KNOXBUILD_SECTION_MARGIN") or 512)
    g = None
    if grid:
        a, _, b = grid.partition("x")
        g = (max(1, int(a)), max(1, int(b or a)))
    return {"grid": list(g) if g else None, "tiles": tiles, "margin": margin,
            "sections": layout(width, height, tiles, g, margin)}


# What a yard section holds: measured 52-55 bytes a window tile (0.23 GB at
# 4.05 M tiles, 0.47 at 9 M, 0.66 at 12.3 M, 1.87 at 36 M), taken with room.
YARD_BYTES_PER_TILE = 64
YARD_BASE_BYTES = 160 * 2**20
# The smallest core side tried while more than one job runs (below it a
# section draws about as much margin as core: one job fewer is tried first),
# and with one job (below that the region needs many hundreds of section
# processes).
YARD_MIN_TILES = 2400
YARD_LAST_TILES = 1500
# Kept free inside the tree cap: the venv launcher and the build process
# growing a little while its sections run.
TREE_SLACK = 384 * 2**20
# Yard sections at once, at most. fit_yards holds them under the tree cap; this
# only keeps two of the twenty logical CPUs for the machine.
MAX_YARD_JOBS = 18


def yard_estimate(sec: dict) -> int:
    """Bytes a yard section of this window is expected to hold at its peak."""
    x0, y0, x1, y1 = sec["window"]
    return YARD_BASE_BYTES + YARD_BYTES_PER_TILE * (x1 - x0) * (y1 - y0)


def fit_yards(cfg: dict, width: int, height: int, own: int | None = None) -> dict:
    """The layout, how many sections run at once ("jobs") and each one's cap
    ("cap_bytes"). With KNOXBUILD_TREE_CAP_GB - what the build process and its
    yard sections may hold together (tools/generate_metro.py sets it to the
    stage's cap) - the room left beside this process (`own`, its working set
    now) is shared between the sections running at once: KNOXBUILD_SECTION_JOBS
    of them, with the sections made smaller (down to YARD_MIN_TILES) until
    their estimate fits their share; then one job fewer, and so on (one job
    down to YARD_LAST_TILES); so the
    stage stays under its cap. The pictures do not depend on the layout (any
    sections draw the same bytes). KNOXBUILD_SECTION_CAP_GB, if set, caps
    each section as well. A grid (KNOXBUILD_SECTION_GRID) is kept as asked:
    only its jobs give way."""
    from generator.memwatch import working_set
    from generator.sectioned import SECTION_ALIGN, layout

    cfg = dict(cfg)
    jobs = max(1, min(MAX_YARD_JOBS, int(os.environ.get("KNOXBUILD_SECTION_JOBS") or 1)))
    cap_gb = float(os.environ.get("KNOXBUILD_SECTION_CAP_GB") or 0) or None
    tree_gb = float(os.environ.get("KNOXBUILD_TREE_CAP_GB") or 0) or None
    cap = int(cap_gb * 2**30) if cap_gb else None
    cfg.update(jobs=jobs, cap_bytes=cap)
    if not tree_gb:
        return cfg
    own = working_set(os.getpid()) if own is None else int(own)
    room = int(tree_gb * 2**30) - own - TREE_SLACK
    cfg.update(tree_cap_bytes=int(tree_gb * 2**30), build_bytes=own)

    def biggest(secs):
        return max(yard_estimate(s) for s in secs)

    smallest = None
    for n in range(jobs, 0, -1):
        each = room // n
        if cap:
            each = min(each, cap)
        if cfg["grid"]:
            # A grid asked for is kept: only the jobs give way.
            if biggest(cfg["sections"]) <= each:
                cfg.update(jobs=n, cap_bytes=each, fitted=True)
                return cfg
            continue
        floor = min(YARD_MIN_TILES if n > 1 else YARD_LAST_TILES,
                    max(SECTION_ALIGN, int(cfg["tiles"])))
        tiles = max(SECTION_ALIGN, int(cfg["tiles"]))
        while True:
            secs = layout(width, height, tiles, None, cfg["margin"])
            if biggest(secs) <= each:
                cfg.update(jobs=n, cap_bytes=each, tiles=tiles, sections=secs, fitted=True)
                return cfg
            smallest = (tiles, secs)
            if tiles - SECTION_ALIGN < floor:
                break
            tiles -= SECTION_ALIGN
    # Nothing fits beside the build process by the estimate (which is taken
    # with room): one at a time, at the smallest size tried, each capped at
    # what is left, so a section that really is too big stops itself before
    # the stage's own cap stops the whole build.
    if smallest and not cfg["grid"]:
        cfg.update(tiles=smallest[0], sections=smallest[1])
    each = room if room > YARD_BASE_BYTES else biggest(cfg["sections"])
    cfg.update(jobs=1, cap_bytes=min(cap, each) if cap else each, fitted=False)
    return cfg


def _done(map_dir: str, i: int) -> str:
    return os.path.join(map_dir, PLAN, f"done_{i}.pkl")


def plan_yards(map_dir: str, map_name: str, rows: list[dict], occupied, fronts: set,
               width: int, height: int, credit: bool) -> dict:
    """A plan per section for paint_paths. Returns the layout (with the jobs
    and the cap per section fit_yards chose)."""
    import shutil

    cfg = fit_yards(section_layout(width, height), width, height)
    if cfg.get("tree_cap_bytes"):
        _log(f"build process holds {cfg['build_bytes'] / 2**30:.2f} GB of the "
             f"{cfg['tree_cap_bytes'] / 2**30:g} GB cap: {len(cfg['sections'])} yard sections "
             f"(core {cfg['tiles'] if not cfg['grid'] else cfg['grid']}), {cfg['jobs']} at a "
             f"time, cap {cfg['cap_bytes'] / 2**30:.2f} GB each"
             + ("" if cfg.get("fitted") else
                " - by the estimate THEY MAY NOT FIT: a section past its cap is stopped"))
    plan_dir = os.path.join(map_dir, PLAN)
    if os.path.isdir(plan_dir):
        shutil.rmtree(plan_dir)
    os.makedirs(plan_dir)
    for i, row in enumerate(rows):
        row["_order"] = i
    # The rows and door fronts each window holds, picked with arrays: a list
    # walked once per section was ~200 x (230k rows + every door front) on
    # the metro. Same items, same order.
    t0 = time.time()
    rx = np.array([r["tile_x"] for r in rows], dtype=np.int64)
    ry = np.array([r["tile_y"] for r in rows], dtype=np.int64)
    rw = np.array([r["width"] for r in rows], dtype=np.int64)
    rh = np.array([r["height"] for r in rows], dtype=np.int64)
    front_list = list(fronts)
    fa = np.array(front_list, dtype=np.int64).reshape(-1, 2)
    for n, sec in enumerate(cfg["sections"]):
        x0, y0, x1, y1 = sec["window"]
        pick = np.nonzero((rx < x1) & (rx + rw > x0) & (ry < y1) & (ry + rh > y0))[0]
        mine = [rows[k] for k in pick.tolist()]
        fpick = np.nonzero((fa[:, 0] >= x0) & (fa[:, 0] < x1)
                           & (fa[:, 1] >= y0) & (fa[:, 1] < y1))[0]
        plan = {"section": sec, "map_name": map_name, "rows": mine,
                "occupied": occupied.window(y0, y1, x0, x1),
                "fronts": [front_list[k] for k in fpick.tolist()],
                "credit": credit}
        with open(os.path.join(plan_dir, f"plan_{sec['index']}.pkl"), "wb") as fh:
            pickle.dump(plan, fh, protocol=pickle.HIGHEST_PROTOCOL)
        if time.time() - t0 >= 60 and n % 10 == 0:
            _log(f"yard plans: {n + 1} of {len(cfg['sections'])} written, {time.time() - t0:.0f}s")
    _log(f"yard plans: {len(cfg['sections'])} written for {len(rows):,} rows and "
         f"{len(front_list):,} door fronts in {time.time() - t0:.0f}s")
    with open(os.path.join(plan_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({**{k: v for k, v in cfg.items()}, "width": width, "height": height,
                   "map_name": map_name}, fh, indent=1)
    return cfg


def clear_road_under(ground: np.ndarray, occupied) -> int:
    """Carriageway under a placed building's footprint becomes yard dirt (user's rule,
    2026-11-22): the building stays, no road runs under it. Returns the squares changed."""
    from generator import pz_colors as C

    road = np.zeros(ground.shape[:2], dtype=bool)
    for c in (C.DARK_ASPHALT, C.MEDIUM_ASPHALT, C.DARKEST_ASPHALT, C.DARK_POTHOLE, C.LIGHT_POTHOLE):
        road |= np.all(ground[:, :, :3] == c, axis=2)
    under = road & np.asarray(occupied, dtype=bool)
    ground[under] = C.DIRT
    return int(under.sum())


def yard_section(map_dir: str, index: int) -> dict:
    """One section of paint_paths (python -m knoxbuild.sections yards <map> <i>)."""
    from generator.memwatch import peak_bytes
    from .yards import paint_paths

    t0 = time.time()
    with open(os.path.join(map_dir, PLAN, f"plan_{index}.pkl"), "rb") as fh:
        plan = pickle.load(fh)
    sec, name = plan["section"], plan["map_name"]
    x0, y0, x1, y1 = sec["window"]
    cx0, cy0, cx1, cy1 = sec["core"]
    base = os.path.join(map_dir, f"{name}_ground_base.bmp")
    veg_base = os.path.join(map_dir, f"{name}_veg_base.bmp")
    ground = read_window(base, x0, y0, x1, y1)
    veg = read_window(veg_base, x0, y0, x1, y1) if os.path.exists(veg_base) else None
    rows = []
    for r in plan["rows"]:
        r = dict(r)
        r["tile_x"] -= x0
        r["tile_y"] -= y0
        rows.append(r)
    drives, lights = [], []
    fronts = {(x - x0, y - y0) for x, y in plan["fronts"]}
    dressed, fences = paint_paths(map_dir, name, rows, plan["occupied"], drives, lights,
                                  fronts=fronts, credit=False,
                                  window={"ground": ground, "veg": veg, "origin": (x0, y0)})

    def mine(x, y):
        return cx0 <= x < cx1 and cy0 <= y < cy1

    out_drives = [(x + x0, y + y0, w, h) for x, y, w, h in drives if mine(x + x0, y + y0)]
    out_lights = [(x + x0, y + y0, z, layer, tile) for x, y, z, layer, tile in lights
                  if mine(x + x0, y + y0)]
    out_fences = []
    for item in fences:
        pts = [(x + x0, y + y0) for x, y in item[0]]
        if not pts or not mine(*pts[0]):
            continue
        gates = [(x + x0, y + y0) for x, y in (item[2] if len(item) > 2 else ())]
        out_fences.append((pts, item[1], gates))
    box = (cx0 - x0, cy0 - y0, cx1 - x0, cy1 - y0)
    clear_road_under(ground, plan["occupied"])
    write_window(os.path.join(map_dir, f"{name}.bmp"), cx0, cy0,
                 ground[box[1]:box[3], box[0]:box[2]])
    if veg is not None:
        write_window(os.path.join(map_dir, f"{name}_veg.bmp"), cx0, cy0,
                     veg[box[1]:box[3], box[0]:box[2]])
    result = {"index": index, "drives": out_drives, "lights": out_lights,
              "fences": out_fences,
              "dressed": [o for o, bx, by in dressed if mine(bx + x0, by + y0)],
              "seconds": round(time.time() - t0, 1), "peak_bytes": peak_bytes(),
              "window_tiles": (x1 - x0) * (y1 - y0)}
    with open(_done(map_dir, index) + ".part", "wb") as fh:
        pickle.dump(result, fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(_done(map_dir, index) + ".part", _done(map_dir, index))
    _log(f"section {index}: {len(out_drives)} drives, {len(out_lights)} lights, "
         f"{len(out_fences)} yard fences in {result['seconds']}s, peak "
         f"{result['peak_bytes'] / 2**30:.2f} GB for {x1 - x0}x{y1 - y0} tiles")
    return result


def run_yards(map_dir: str, cfg: dict, should_stop=None) -> dict:
    """Every yard section (resumable), then the merged lists in canonical order.
    cfg["jobs"] sections at a time, each killed when its process tree's
    working set passes cfg["cap_bytes"] (fit_yards; the environment's
    KNOXBUILD_SECTION_JOBS / _CAP_GB for a layout made without it)."""
    from generator.memwatch import kill_tree, tree_working_set

    knox_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if "jobs" in cfg:
        jobs, cap = cfg["jobs"], cfg.get("cap_bytes") or None
    else:
        # A layout planned without fit_yards: its sections are as planned.
        jobs = int(os.environ.get("KNOXBUILD_SECTION_JOBS") or 1)
        cap = int(float(os.environ.get("KNOXBUILD_SECTION_CAP_GB") or 0) * 2**30) or None
    jobs = max(1, min(MAX_YARD_JOBS, int(jobs)))
    cap_gb = cap / 2**30 if cap else None
    todo = [s["index"] for s in cfg["sections"] if not os.path.exists(_done(map_dir, s["index"]))]
    logs = os.path.join(map_dir, PLAN, "logs")
    os.makedirs(logs, exist_ok=True)
    running: dict = {}
    failed = []
    watched: dict = {}
    _log(f"{len(todo)} yard sections, {jobs} at a time" + (f", cap {cap_gb:.2f} GB each" if cap else ""))
    total, finished_n, t0, said = len(todo), 0, time.time(), time.time()
    while todo or running:
        if time.time() - said >= 60:
            said = time.time()
            rate = finished_n / max(1e-6, said - t0)
            _log(f"progress yard sections: {finished_n} of {total} done, {len(running)} running, "
                 f"{rate * 60:.1f}/min, {said - t0:.0f}s"
                 + (f", ~{(total - finished_n) / rate:.0f}s left" if rate > 0 else "")
                 + (f", tree peak {max(watched.values()) / 2**30:.2f} GB" if watched else ""))
        if should_stop and should_stop():
            for proc, _fh in running.values():
                kill_tree(proc.pid)
            import knoxstop
            raise knoxstop.Stopped("the yards")
        while todo and len(running) < jobs:
            i = todo.pop(0)
            fh = open(os.path.join(logs, f"section_{i}.log"), "w", encoding="utf-8")
            env = dict(os.environ)
            env.setdefault("PYTHONHASHSEED", "0")
            proc = subprocess.Popen([sys.executable, "-u", "-m", "knoxbuild.sections", "yards",
                                     map_dir, str(i)], cwd=knox_root, stdout=fh,
                                    stderr=subprocess.STDOUT, env=env)
            running[i] = (proc, fh)
            watched[i] = 0
        for i, (proc, fh) in list(running.items()):
            code = proc.poll()
            ws = tree_working_set(proc.pid) if code is None else 0
            watched[i] = max(watched[i], ws)
            if cap and ws > cap:
                kill_tree(proc.pid)
                proc.wait()
                fh.close()
                del running[i]
                failed.append((i, f"over the {cap_gb:.2f} GB cap ({ws / 2**30:.2f} GB); killed"))
                _log(f"yard section {i} FAILED: {failed[-1][1]}")
                continue
            if code is None:
                continue
            fh.close()
            del running[i]
            finished_n += 1
            if code != 0 or not os.path.exists(_done(map_dir, i)):
                failed.append((i, f"exit {code}; see {os.path.join(logs, f'section_{i}.log')}"))
        time.sleep(0.3)
    if failed:
        raise RuntimeError("yard sections failed: " + "; ".join(f"{i}: {w}" for i, w in failed))
    drives, lights, fences, dressed, peaks = [], [], [], set(), []
    for sec in cfg["sections"]:
        with open(_done(map_dir, sec["index"]), "rb") as fh:
            res = pickle.load(fh)
        drives += res["drives"]
        lights += res["lights"]
        fences += res["fences"]
        dressed.update(res["dressed"])
        peaks.append((res["peak_bytes"], res["window_tiles"]))
    if watched:
        _log(f"yard sections watched: tree peak {max(watched.values()) / 2**30:.2f} GB")
    # One order whatever the sections were: by position.
    drives.sort()
    lights.sort()
    fences.sort(key=lambda f: (f[0], f[1], f[2]))
    return {"drives": drives, "lights": lights, "fences": fences, "dressed": len(dressed),
            "peaks": peaks}


# ---- the block pipeline (tools/metro_blocks.py) ----------------------------------------
#
# build() run whole lays out every building in one pool. The block pipeline
# cuts that one step into lot-cell blocks, each its own process that can fail
# and be run again alone:
#
#   plan      build(blocks={"phase": "plan"}): every decision, in order, over
#             the whole map (placement, kinds, storeys, styles, party walls,
#             basements: one random stream), then stop. Writes the state the
#             finish needs (state.pkl) and each block's buildings (jobs_<id>.pkl).
#   prewarm   the room solver's cache for every house the blocks will lay out,
#             in one pass (python -m knoxbuild.sections prewarm <map>).
#   block     one block's buildings laid out and written, .tbx and basements
#             (python -m knoxbuild.sections block <map> <id>): results_<id>.pkl.
#   finish    build(blocks={"phase": "finish"}): the plan read back with every
#             block's results; the save-buffer thinning (when it is due the
#             finish stops with THIN_DUE, having written thin_<id>.pkl, and
#             each such block remakes its buildings: block-thin), then the
#             yards, pumps, graves, fences, zones, paper map, spawn map, .pzw.
#
# A building belongs to the block holding the north-west corner of its lot,
# the square whose cell header lists it, so each has exactly one owner and a
# building across a block edge is laid out once, whole. Every building's file
# depends on its own job alone (build._make_one), so the files are the ones a
# whole build writes.

BLOCKS = "blocks_build"


def blocks_dir(map_dir: str) -> str:
    return os.path.join(map_dir, BLOCKS)


def _atomic_pickle(path: str, obj) -> bytes:
    data = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    with open(path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(path + ".part", path)
    return data


def file_hash(path: str) -> str:
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def block_grid(width: int, height: int, origin_tiles: tuple[int, int], block_cells: int) -> list[dict]:
    """The blocks over a map's lot cells: block_cells x block_cells cells each
    (the last row and column shorter), counted from the map's first cell.
    `cells` is [x0, y0, x1, y1), in lot cells (256 tiles) of the compiled map."""
    side = 256
    ox, oy = origin_tiles
    cx0, cy0 = ox // side, oy // side
    cx1, cy1 = (ox + width - 1) // side + 1, (oy + height - 1) // side + 1
    out = []
    for by in range(0, -(-(cy1 - cy0) // block_cells)):
        for bx in range(0, -(-(cx1 - cx0) // block_cells)):
            x0, y0 = cx0 + bx * block_cells, cy0 + by * block_cells
            out.append({"id": f"b{bx:02d}_{by:02d}", "bx": bx, "by": by,
                        "cells": [x0, y0, min(cx1, x0 + block_cells), min(cy1, y0 + block_cells)]})
    return out


def block_of(x0: int, y0: int, origin_tiles: tuple[int, int], block_cells: int) -> str:
    """The block owning a lot whose north-west corner is canvas tile (x0, y0)."""
    side = 256
    ox, oy = origin_tiles
    bx = ((ox + x0) // side - ox // side) // block_cells
    by = ((oy + y0) // side - oy // side) // block_cells
    return f"b{bx:02d}_{by:02d}"


# What blocks_state makes again from the map's files rather than pickling:
# readers over the bitmaps and the geojsons, quick to open and the same
# answers every time.
_REMADE = ("SEC", "areas", "zoning", "proj", "road_hierarchy", "road_weight", "points")


def blocks_plan(st: dict, todo: list[int], keys: list[str], blocks: dict) -> int:
    """build()'s plan phase: the state the finish needs, and each block's jobs."""
    from .world import origin

    if not st.get("metro"):
        raise RuntimeError("the block pipeline is for a metro map (its _info.json names a metro_warp)")
    out_dir = st["out_dir"]
    folder = blocks_dir(out_dir)
    os.makedirs(folder, exist_ok=True)
    B = int(blocks.get("block_cells") or 12)
    cells = origin()
    tiles = (cells[0] * 300, cells[1] * 300)
    proj = st["proj"]
    grid = block_grid(proj.width, proj.height, tiles, B)
    owner: dict = {b["id"]: [] for b in grid}
    decided, jobs = st["decided"], st["jobs"]
    for j in todo:
        owner[block_of(decided[j][2], decided[j][3], tiles, B)].append(j)
    state = {k: v for k, v in st.items() if k not in _REMADE}
    state.update(keys=list(keys), todo=list(todo), origin_cells=list(cells),
                 origin_tiles=list(tiles), block_cells=B)
    t0 = time.time()
    occ = st.get("occupied")
    if occ is not None and hasattr(occ, "nbytes"):
        _log(f"plan grids: occupied {occ.nbytes() / 2**30:.2f} GB in {len(occ.blocks)} blocks"
             + "".join(f", {name} {g.nbytes() / 2**30:.2f} GB in {len(g.blocks)} blocks"
                       for name, g in (("road weights", st.get("road_weight")),
                                       ("road classes", st.get("road_hierarchy")))
                       if g is not None and hasattr(g, "nbytes")))
    size = len(_atomic_pickle(os.path.join(folder, "state.pkl"), state))
    _log(f"plan state: {size / 2**30:.2f} GB written in {time.time() - t0:.0f}s")
    manifest = []
    t0 = time.time()
    for b in grid:
        mine = owner[b["id"]]
        path = os.path.join(folder, f"jobs_{b['id']}.pkl")
        data = pickle.dumps({"block": b["id"],
                             "items": [(j, jobs[j]) for j in mine]},
                            protocol=pickle.HIGHEST_PROTOCOL)
        # Written only when it changed, so its hash (the block's stamp) and
        # its time stay put across a plan that decided the same.
        old = None
        if os.path.exists(path):
            with open(path, "rb") as fh:
                old = fh.read()
        if old != data:
            with open(path + ".part", "wb") as fh:
                fh.write(data)
            os.replace(path + ".part", path)
        manifest.append({**b, "buildings": len(mine), "jobs_hash": file_hash(path)})
    _log(f"plan: {len(grid)} block job files in {time.time() - t0:.0f}s")
    with open(os.path.join(folder, "manifest.json.part"), "w", encoding="utf-8") as fh:
        json.dump({"block_cells": B, "origin_tiles": list(tiles), "width": proj.width,
                   "height": proj.height, "buildings": len(jobs), "todo": len(todo),
                   "reused": len(jobs) - len(todo), "blocks": manifest}, fh, indent=1)
    os.replace(os.path.join(folder, "manifest.json.part"), os.path.join(folder, "manifest.json"))
    print(f"block plan            : {len(jobs):,} buildings, {len(todo):,} to lay out in "
          f"{sum(1 for m in manifest if m['buildings'])} of {len(manifest)} blocks "
          f"({B}x{B} lot cells)", flush=True)
    return 0


def blocks_manifest(map_dir: str) -> dict:
    with open(os.path.join(blocks_dir(map_dir), "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def blocks_state(out_dir: str, blocks: dict) -> dict:
    """The plan's state with its readers made again: what _finish reads."""
    from . import sections as SEC
    from .areas import AreaIndex
    from .build import YARD_AREAS, _points_of_use
    from .world import set_origin
    from .zones import Zoning

    with open(os.path.join(blocks_dir(out_dir), "state.pkl"), "rb") as fh:
        st = pickle.load(fh)
    settings, info, map_name = st["settings"], st["info"], st["map_name"]
    set_origin(st["origin_cells"])
    from generator.warp import projector_for_info
    proj = projector_for_info(info, settings)
    hier_path = st.get("hier_path") or os.path.join(out_dir, f"{map_name}_road_hierarchy.bmp")
    road_hierarchy = (lazy_gray(hier_path, proj.height, proj.width)
                      if os.path.exists(hier_path) else None)
    areas = AreaIndex.load(out_dir, map_name, proj)
    st.update(SEC=SEC, hier_path=hier_path, proj=proj, road_hierarchy=road_hierarchy,
              areas=areas,
              road_weight=lazy_road_weight(out_dir, map_name, proj.height, proj.width,
                                           road_hierarchy, areas, YARD_AREAS,
                                           cache=ROAD_WEIGHT_BLOCKS),
              points=_points_of_use(out_dir, info, map_name, proj),
              zoning=Zoning.load(out_dir, map_name, proj, settings))
    return st


def _block_results(folder: str, block: str, kind: str, want_hash: str) -> dict | None:
    """A block's results, when they were made from the jobs file it has now."""
    path = os.path.join(folder, f"{kind}_{block}.pkl")
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        got = pickle.load(fh)
    if got.get("jobs_hash") != want_hash:
        return None
    return got["results"]


def blocks_results(st: dict, todo: list[int], blocks: dict) -> dict:
    """Every block's laid-out buildings, {build index: _make_one result}."""
    out_dir = st["out_dir"]
    folder = blocks_dir(out_dir)
    if list(todo) != list(st.get("todo", todo)):
        raise RuntimeError("the buildings to lay out are not the plan's: run the plan again")
    man = blocks_manifest(out_dir)
    got, missing = {}, []
    for b in man["blocks"]:
        path = os.path.join(folder, f"jobs_{b['id']}.pkl")
        res = _block_results(folder, b["id"], "results", file_hash(path))
        if res is None:
            missing.append(b["id"])
            continue
        got.update(res)
    lost = [j for j in todo if j not in got]
    if missing or lost:
        raise RuntimeError(f"blocks not laid out: {missing[:20]} ({len(missing)} blocks, "
                           f"{len(lost)} buildings)")
    return got


def blocks_thin(st: dict, thin: dict, blocks: dict) -> dict | None:
    """The buildings the save buffer makes lose rooms, remade per block: their
    results when every such block has them for these limits, else None (the
    thin_<id>.pkl files are written and the blocks are due)."""
    out_dir = st["out_dir"]
    folder = blocks_dir(out_dir)
    B, tiles = st["block_cells"], tuple(st["origin_tiles"])
    decided, jobs = st["decided"], st["jobs"]
    by_block: dict = {}
    for j in sorted(thin):
        by_block.setdefault(block_of(decided[j][2], decided[j][3], tiles, B), []).append(j)
    got, due = {}, []
    for b in blocks_manifest(out_dir)["blocks"]:
        path = os.path.join(folder, f"thin_{b['id']}.pkl")
        mine = by_block.get(b["id"], [])
        data = pickle.dumps({"block": b["id"],
                             "items": [(j, (jobs[j], thin[j])) for j in mine]},
                            protocol=pickle.HIGHEST_PROTOCOL)
        old = None
        if os.path.exists(path):
            with open(path, "rb") as fh:
                old = fh.read()
        if old != data:
            with open(path + ".part", "wb") as fh:
                fh.write(data)
            os.replace(path + ".part", path)
        res = _block_results(folder, b["id"], "thinres", file_hash(path))
        if res is None:
            due.append(b["id"])
        else:
            got.update(res)
    with open(os.path.join(folder, "thin.json"), "w", encoding="utf-8") as fh:
        json.dump({"buildings": len(thin), "due": due}, fh, indent=1)
    if due:
        print(f"thinning due          : {len(thin):,} buildings in {len(due)} blocks", flush=True)
        return None
    return got


def block_layout(map_dir: str, block: str, thin: bool = False) -> dict:
    """One block's buildings laid out and written (block), or remade with
    fewer rooms (block-thin): results_<id>.pkl / thinres_<id>.pkl."""
    from generator.memwatch import peak_bytes
    from . import build as BUILD

    t0 = time.time()
    folder = blocks_dir(map_dir)
    src = os.path.join(folder, f"{'thin' if thin else 'jobs'}_{block}.pkl")
    want = file_hash(src)
    with open(src, "rb") as fh:
        plan = pickle.load(fh)
    items = plan["items"]
    every = BUILD._Every(f"block {block}{' (thin)' if thin else ''} buildings", len(items))

    def tick(done, _total):
        every.tick(done)

    _log(f"block {block}{' (thin)' if thin else ''}: {len(items)} buildings to lay out")
    if thin:
        made = BUILD._make_all([pair for _j, pair in items], tick=tick,
                               make_batch=BUILD._make_thin_batch, prepare_solver=False)
    else:
        made = BUILD._make_all([job for _j, job in items], tick=tick, prepare_solver=False)
    every.n = len(items)
    every.done()
    results = {j: r for (j, _job), r in zip(items, made)}
    failed = sum(1 for r in results.values() if r[3])
    out = {"block": block, "jobs_hash": want, "results": results,
           "seconds": round(time.time() - t0, 1), "peak_bytes": peak_bytes(),
           "buildings": len(results), "failed": failed}
    _atomic_pickle(os.path.join(folder, f"{'thinres' if thin else 'results'}_{block}.pkl"), out)
    _log(f"block {block}{' (thin)' if thin else ''}: {len(results)} buildings, {failed} failed, "
         f"in {out['seconds']}s, peak {out['peak_bytes'] / 2**30:.2f} GB")
    return out


def block_prewarm(map_dir: str) -> dict:
    """The room solver's cache for every house the blocks lay out, solved in one
    pass in build order (build._make_all's room_solver.prepare)."""
    from . import room_solver
    from .build import JOB_FIELDS

    t0 = time.time()
    folder = blocks_dir(map_dir)
    items = []
    for b in blocks_manifest(map_dir)["blocks"]:
        with open(os.path.join(folder, f"jobs_{b['id']}.pkl"), "rb") as fh:
            items += pickle.load(fh)["items"]
    items.sort(key=lambda it: it[0])
    _log(f"prewarm: {len(items)} buildings read from the block files in {time.time() - t0:.0f}s")
    got = room_solver.prepare([job[:JOB_FIELDS] for _j, job in items])
    out = {"houses": len(items), "prepared": bool(os.environ.get(room_solver.PREPARED)),
           "solver": got, "seconds": round(time.time() - t0, 1)}
    with open(os.path.join(folder, "prewarm.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    _log(f"prewarm: {len(items)} buildings, prepared={out['prepared']} in {out['seconds']}s")
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 3 and argv[0] == "yards":
        yard_section(os.path.abspath(argv[1]), int(argv[2]))
        return 0
    if len(argv) == 3 and argv[0] in ("block", "block-thin"):
        block_layout(os.path.abspath(argv[1]), argv[2], thin=argv[0] == "block-thin")
        return 0
    if len(argv) == 2 and argv[0] == "prewarm":
        block_prewarm(os.path.abspath(argv[1]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())


# ---- parking and town zones, read a strip at a time ---------------------------------------

def detect_zones_lazy(landscape_path: str, placements, rng_seed: int = 7, settings=None,
                      areas=None, drives=(), keep_clear=(), hierarchy_path: str | None = None):
    """build._detect_zones without the whole landscape in memory: the car
    parks' corners read through a block cache, the kerbside scan a strip of
    rows at a time. Same rules, same order, one random stream."""
    import random

    from shapely import STRtree
    from shapely.geometry import box

    from .bitmaps import _bmp_header
    from .build import car_park_stalls
    from .settings import Settings
    from .world import Zone

    asphalt_set = {C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT,
                   C.DARK_POTHOLE, C.LIGHT_POTHOLE}
    settings = settings or Settings()
    rng = random.Random(rng_seed)
    zones = []
    hdr = _bmp_header(landscape_path)
    w, h = hdr[0], hdr[1]
    ground = lazy_rgb(landscape_path, h, w, cache=128)
    STALL_W, STALL_H = 3, 5
    step = 14
    taken: set = set()
    for x, y, sw, sh in drives:
        if rng.random() <= min(1.0, 0.6 * settings.parking_density):
            taken.add((x // 8, y // 8))
            zones.append(Zone("ParkingStall", x, y, sw, sh))
    if areas is not None:
        buildings = [box(p.tile_x, p.tile_y, p.tile_x + p.width, p.tile_y + p.height)
                     for p in placements]
        built = STRtree(buildings) if buildings else None
        lots = [shape for shape, props in areas._items if props.get("category") == "parking"]
        hard = asphalt_set | {C.PALE_CONCRETE, C.PAVING}
        for lot in lots:
            bounds = tuple(int(v) for v in lot.bounds)
            for x, y, sw, sh in car_park_stalls(bounds, w, h):
                stall = box(x, y, x + sw, y + sh)
                if not lot.contains(stall):
                    continue
                if any(tuple(int(v) for v in ground[j, i]) not in hard
                       for i in (x, x + sw - 1) for j in (y, y + sh - 1)):
                    continue
                if built is not None and any(buildings[int(i)].intersects(stall)
                                             for i in built.query(stall)):
                    continue
                if rng.random() > min(1.0, 0.55 * settings.parking_density):
                    continue
                taken.add((x // 8, y // 8))
                zones.append(Zone("ParkingStall", x, y, sw, sh))
    rates = {1: 0.0, 2: 0.18, 3: 0.55, 4: 0.38, 5: 0.28, 6: 0.16, 7: 0.08, 8: 0.02}
    xs = list(range(4, w - STALL_W - 4, step))
    for y in range(4, h - STALL_H - 4, step):
        strip = read_window(landscape_path, 0, y - 8, w, y + 9)
        asph = np.zeros(strip.shape[:2], dtype=bool)
        for colour in asphalt_set:
            asph |= same_colour(strip, colour)
        ranks = (read_window(hierarchy_path, 0, y, w, y + 1)[0]
                 if hierarchy_path else None)

        def is_asphalt(x, yy):
            return 0 <= x < w and 0 <= yy < h and bool(asph[yy - y + 8, x])

        for x in xs:
            if not is_asphalt(x, y):
                continue
            kerbside = not (is_asphalt(x - 4, y) and is_asphalt(x + 4, y)
                            and is_asphalt(x, y - 4) and is_asphalt(x, y + 4))
            car_park = (is_asphalt(x - 8, y) and is_asphalt(x + 8, y)
                        and is_asphalt(x, y - 8) and is_asphalt(x, y + 8))
            if not kerbside and not car_park:
                continue
            if car_park:
                rate = 0.75
            elif ranks is None or not ranks[x]:
                rate = 0.45
            else:
                rate = rates.get(int(ranks[x]), 0.45)
            chance = rate * settings.parking_density
            if rng.random() > chance:
                continue
            vertical = is_asphalt(x, y - 2) or is_asphalt(x, y + 2)
            sw, sh = (STALL_W, STALL_H) if vertical else (STALL_H, STALL_W)
            if any(x < fx + fw and fx < x + sw and y < fy + fh and fy < y + sh
                   for fx, fy, fw, fh in keep_clear):
                continue
            key = (x // 8, y // 8)
            if key in taken:
                continue
            taken.add(key)
            zones.append(Zone("ParkingStall", x, y, sw, sh))
    by_cell: dict = {}
    for p in placements:
        by_cell.setdefault((p.cell_x, p.cell_y), []).append(p)
    for (cx, cy), group in by_cell.items():
        x0 = max(0, min(p.tile_x for p in group) - 8)
        y0 = max(0, min(p.tile_y for p in group) - 8)
        x1 = min(w, max(p.tile_x + p.width for p in group) + 8)
        y1 = min(h, max(p.tile_y + p.height for p in group) + 8)
        x0 = max(x0, cx * 300)
        y0 = max(y0, cy * 300)
        x1 = min(x1, (cx + 1) * 300)
        y1 = min(y1, (cy + 1) * 300)
        if x1 - x0 > 4 and y1 - y0 > 4:
            zones.append(Zone("TownZone", x0, y0, x1 - x0, y1 - y0))
    return zones
