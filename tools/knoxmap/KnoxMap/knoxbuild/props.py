"""The things that make a piece of land what it is, once the ground is painted.

Some land uses are not buildings and not terrain, so they fell through both:
a cemetery came out as a lawn with flowers on it, and an army base as a patch
of bare dirt. What is missing in each case is the furniture of the place -
the headstones in rows, the supply crates and drums behind the wire - and
that is what this puts there.

Everything here is driven by the land-use polygons the renderer wrote
(<map>_areas.geojson, read through knoxbuild/areas.py), which come from
OpenStreetMap tags used the world over: landuse=cemetery and amenity=grave_yard
anywhere there are graves, landuse=military and the military=* tags anywhere
there is a base. Spacing is worked out in metres, so a map drawn at two metres
a tile gets the same graveyard as one drawn at half a metre.

The props go into tile-only lots, one per map cell, the way the fuel pumps and
the bridges do (knoxbuild/structures.py render_tiles_tbx).
"""
from __future__ import annotations

import math
import os
import random

import numpy as np
from PIL import Image

from generator import pz_colors as C

from . import catalog
from .bitmaps import read_rgb, same_colour
from .structures import CELL, render_tiles_tbx

# location_community_cemetary_01: headstones, wooden crosses and the angel on
# her plinth. Several shapes, because a churchyard where every stone is the
# same reads as a car park.
HEADSTONES = ["location_community_cemetary_01_8", "location_community_cemetary_01_9",
              "location_community_cemetary_01_11", "location_community_cemetary_01_12",
              "location_community_cemetary_01_13", "location_community_cemetary_01_16",
              "location_community_cemetary_01_17"]
CROSSES = ["location_community_cemetary_01_30", "location_community_cemetary_01_31",
           "location_community_cemetary_01_44", "location_community_cemetary_01_46"]
ANGELS = ["location_community_cemetary_01_19", "location_community_cemetary_01_20",
          "location_community_cemetary_01_21", "location_community_cemetary_01_22"]
CROSS_SHARE = 0.12         # of the graves, a wooden cross instead of a stone
ANGEL_SHARE = 0.006        # and once in a while a monument
GRAVE_SPACING_M = 2.0      # along a row
GRAVE_ROW_M = 3.0          # between rows
PATH_EVERY_ROWS = 8        # a way through, so it is not one solid block

# location_military_generic_01: ammunition crates, fuel drums and lockers.
# Nothing with English writing on it - the same base has to read as a base in
# any country the map is of.
CRATES = ["location_military_generic_01_8", "location_military_generic_01_9",
          "location_military_generic_01_16", "location_military_generic_01_17",
          "location_military_generic_01_0", "location_military_generic_01_1"]
DRUMS = ["location_military_generic_01_14", "location_military_generic_01_15",
         "location_military_generic_01_22", "location_military_generic_01_23"]
DUMP_EVERY_M = 26.0        # a stack of stores about this often across the site
DUMP_MIN_M2 = 400          # sites smaller than this get nothing
PICNIC_SPACING_M = 38.0
PICNIC_MIN_M2 = 500
PICNIC_SHARE = 0.72        # of the picnic lattice's slots, the ones that get a table

# How full one polygon gets. The caps used to be whole-map counters (40000
# graves, 600 stacks of stores, 300 picnic tables): the first polygons in the
# file took them all, and on a big map most cemeteries and parks came out
# empty. Each polygon now has its own cap, at the density the Springfield city
# build (SpringfieldMO, 21000 x 21000 at 1 m/tile) reached in the polygons it
# filled completely:
#   graves: 0.117 per m2 over the nine cemeteries it filled, 0.151 the densest
#           (the 2 m x 3 m lattice less every 8th row gives 0.146);
#   stores: 1081 stacks per km2 on its one base (the 26 m lattice gives 1479);
#   tables: 331-479 per km2 in the three parks it filled (the 38 m lattice,
#           72 % taken, gives 499).
# So the caps sit at the lattice: a polygon is filled the way the old build
# filled its first ones, and a cap only binds on an outline that holds more
# lattice points than its area allows.
GRAVES_PER_M2 = 0.16
DUMPS_PER_KM2 = 1500
PICNIC_TABLES_PER_KM2 = 500
# A whole-map safety ceiling, scaled by the map's area and never below the old
# whole-map counter: a small map is held as it always was, a big one by a
# ceiling no real land use reaches (the old city, filled, is about 390 graves
# per km2 of map; the metro about 170). When it does bind, every polygon's cap
# is scaled down by one factor, so none comes out empty.
MAX_GRAVES = 40000
MAX_GRAVES_PER_MAP_KM2 = 500
MAX_DUMPS = 600
MAX_DUMPS_PER_MAP_KM2 = 10
MAX_PICNIC_TABLES = 300
MAX_PICNIC_TABLES_PER_MAP_KM2 = 25

LAYER = "Furniture"
# Ground a prop never stands on: the carriageway, its pavement, and water.
ROAD = {C.DARK_ASPHALT, C.MEDIUM_ASPHALT, C.LIGHT_ASPHALT, C.DARKEST_ASPHALT,
    C.PALE_CONCRETE, C.DARK_POTHOLE, C.LIGHT_POTHOLE}
BLOCKED = ROAD | {C.WATER}


def lattice_on_map(first: int, stop: int, step: int, limit: int) -> range:
    """The values first, first + step, ... below `stop` that are on the map, 0..limit.

    A polygon's whole bounding box used to be walked and what fell off the map
    thrown away afterwards. A military range mapped as one polygon is a hundred
    kilometres across, and a few thousand headstone-sized steps become billions
    of Shapely calls. The values are the same ones on the same lattice; the ones
    below 0 or at `limit` and past are simply never visited."""
    if first < 0:
        first += -(-(-first) // step) * step         # the first value that is 0 or more
    return range(first, min(stop, limit), step)


def map_ceiling(floor: int, per_km2: float, width: int, height: int,
                metres_per_tile: float) -> int:
    """The whole-map safety ceiling: per_km2 of the map's area, never below
    the old whole-map counter `floor`."""
    km2 = width * height * metres_per_tile * metres_per_tile / 1e6
    return max(int(floor), int(per_km2 * km2))


def polygon_cap(poly, per_tile: float, lattice_step: int) -> int:
    """One polygon's cap: `per_tile` (the density, per square tile) over its
    area rounded out by one lattice step all round. A lattice point counts
    when its tile centre is inside, so a small or thin outline holds more
    points than its bare area says (a 600 m2 churchyard, 100 plots against
    the 97 its area gives); the step round the edge keeps those whole, and is
    a few per cent of a large polygon."""
    grown = poly.area + poly.length * lattice_step + lattice_step * lattice_step
    return math.ceil(per_tile * grown)


def fit_ceiling(wanted: list[int], ceiling: int) -> list[int]:
    """Each polygon's cap, all scaled down by one factor when together they
    pass the whole-map ceiling. A polygon's share does not depend on where
    it stands in the file."""
    total = sum(wanted)
    if total <= ceiling:
        return list(wanted)
    return [want * ceiling // total for want in wanted]


def spread(points: list, cap: int) -> list:
    """`cap` of `points`, evenly through them (all of them when they fit).
    The points are in lattice order, so a thinned plot keeps rows across the
    whole polygon instead of filling its top end."""
    n = len(points)
    if cap >= n:
        return points
    if cap <= 0:
        return []
    return [points[(2 * k + 1) * n // (2 * cap)] for k in range(cap)]


def lattice_inside(poly, xs: range, ys) -> list[tuple[int, int]]:
    """The lattice points (x, y) whose tile centre the polygon contains, row
    by row, in the order the old point-by-point loop visited them. The same
    predicate as poly.contains(Point(x + 0.5, y + 0.5)), asked a row at a time."""
    import shapely
    if not len(xs):
        return []
    shapely.prepare(poly)
    cx = np.arange(xs.start, xs.stop, xs.step, dtype=np.float64) + 0.5
    cy = np.empty_like(cx)
    out: list[tuple[int, int]] = []
    for y in ys:
        cy.fill(y + 0.5)
        hit = np.flatnonzero(shapely.contains_xy(poly, cx, cy))
        out.extend((xs[i], y) for i in hit.tolist())
    return out


def _blocked_mask(ground: np.ndarray) -> np.ndarray:
    out = np.zeros(ground.shape[:2], dtype=bool)
    for colour in BLOCKED:
        out |= same_colour(ground, colour)
    return out


def _polygons(areas, category: str) -> list:
    """The land-use polygons of one category, in tiles."""
    return [shape for shape, props in getattr(areas, "_items", [])
            if (props.get("category") or "") == category and not shape.is_empty]


def place_props(out_dir: str, map_name: str, bdir: str, occupied: np.ndarray,
                areas, metres_per_tile: float,
                seed: int = 0x6FADE) -> tuple[list, dict]:
    """Headstones in the cemeteries and stores on the army bases.

    Returns (placements, counts). Tiles already taken by a building, a road or
    water are left alone, and anything put down is cleared of trees so a
    headstone does not grow out of a pine.
    """
    from shapely.geometry import Point

    from .world import Placement

    bmp = os.path.join(out_dir, f"{map_name}.bmp")
    counts = {"graves": 0, "dumps": 0, "picnic_tables": 0}
    if not os.path.exists(bmp) or areas is None:
        return [], counts
    cemeteries = _polygons(areas, "cemetery")
    bases = _polygons(areas, "military")
    parks = _polygons(areas, "park") + _polygons(areas, "playground")
    if not cemeteries and not bases and not parks:
        return [], counts

    veg_path = os.path.join(out_dir, f"{map_name}_veg.bmp")
    # A metro map (knoxbuild/sections.py): the bitmaps a block at a time.
    lazy = getattr(occupied, "lazy", False)
    if lazy:
        from .sections import lazy_rgb
        from .tiles import TileGrid
        height, width = occupied.shape[:2]
        before = lazy_rgb(bmp, height, width)

        def load(y0, x0, y1, x1):
            return _blocked_mask(before[y0:y1, x0:x1]) | occupied[y0:y1, x0:x1]
        blocked = TileGrid(height, width, bool, loader=load)
        veg = lazy_rgb(veg_path, height, width, cache=None) if os.path.exists(veg_path) else None
    else:
        ground = read_rgb(bmp)
        height, width = ground.shape[:2]
        blocked = _blocked_mask(ground)
        blocked |= occupied[:height, :width]
        veg = read_rgb(veg_path) if os.path.exists(veg_path) else None
    rng = random.Random(seed)
    tiles: list[tuple[int, int, int, str, str]] = []

    def put(x: int, y: int, tile: str) -> bool:
        if not (0 <= x < width and 0 <= y < height) or blocked[y, x]:
            return False
        blocked[y, x] = True
        occupied[y, x] = True
        if veg is not None:
            veg[y, x] = C.VEG_NOTHING
        tiles.append((x, y, 0, LAYER, tile))
        return True

    def step(metres: float) -> int:
        return max(1, int(round(metres / max(0.05, metres_per_tile))))

    m2 = metres_per_tile * metres_per_tile

    # Graves. First every cemetery's plots (the lattice points inside it),
    # then each cemetery's cap, then the stones, a cemetery at a time in the
    # file's order. With no cap binding, the stones and the random draws are
    # exactly the ones the old whole-map counter gave.
    across, down = step(GRAVE_SPACING_M), step(GRAVE_ROW_M)
    plots = []
    for poly in cemeteries:
        minx, miny, maxx, maxy = (int(v) for v in poly.bounds)
        first = miny + down
        rows = [y for y in lattice_on_map(first, maxy, down, height)
                if ((y - first) // down + 1) % PATH_EVERY_ROWS]   # a way through the plots
        plots.append(lattice_inside(poly, lattice_on_map(minx + across, maxx, across, width),
                                    rows))
    caps = fit_ceiling([min(len(points), polygon_cap(poly, GRAVES_PER_M2 * m2, max(across, down)))
                        for poly, points in zip(cemeteries, plots)],
                       map_ceiling(MAX_GRAVES, MAX_GRAVES_PER_MAP_KM2, width, height,
                                   metres_per_tile))
    for points, cap in zip(plots, caps):
        for x, y in spread(points, cap):
            roll = rng.random()
            if roll < ANGEL_SHARE:
                tile = rng.choice(ANGELS)
            elif roll < ANGEL_SHARE + CROSS_SHARE:
                tile = rng.choice(CROSSES)
            else:
                tile = rng.choice(HEADSTONES)
            if put(x, y, tile):
                counts["graves"] += 1
    del plots

    # Stores on the bases, the same way: spots, caps, then the stacks.
    gap = step(DUMP_EVERY_M)
    sites = [poly for poly in bases if poly.area * m2 >= DUMP_MIN_M2]
    spots = []
    for poly in sites:
        minx, miny, maxx, maxy = (int(v) for v in poly.bounds)
        spots.append(lattice_inside(poly, lattice_on_map(minx + gap, maxx, gap, width),
                                    lattice_on_map(miny + gap, maxy, gap, height)))
    caps = fit_ceiling([min(len(points), polygon_cap(poly, DUMPS_PER_KM2 * m2 / 1e6, gap))
                        for poly, points in zip(sites, spots)],
                       map_ceiling(MAX_DUMPS, MAX_DUMPS_PER_MAP_KM2, width, height,
                                   metres_per_tile))
    for points, cap in zip(spots, caps):
        for x, y in spread(points, cap):
            # A stack of stores: a short row of crates with a drum or two
            # at the end of it, as they are stacked on a real apron.
            run = rng.randint(2, 5)
            horizontal = rng.random() < 0.5
            placed = 0
            for k in range(run):
                tile = rng.choice(DRUMS if k == run - 1 and rng.random() < 0.4
                                  else CRATES)
                px = x + (k if horizontal else 0)
                py = y + (0 if horizontal else k)
                placed += bool(put(px, py, tile))
            if placed:
                counts["dumps"] += 1
    del spots

    # Picnic tables. Every lattice slot rolls its dice whether or not a table
    # lands there, so a park held below its lattice gets a wider lattice of
    # its own (fewer slots, still over the whole park), and a hard stop at
    # its cap behind that.
    pitch = step(PICNIC_SPACING_M)
    greens = [poly for poly in parks if poly.area * m2 >= PICNIC_MIN_M2]
    area_caps, expected = [], []
    for poly in greens:
        minx, miny, maxx, maxy = poly.bounds
        slots = lattice_inside(poly, range(int(minx) + pitch // 2, int(maxx), pitch),
                               range(int(miny) + pitch // 2, int(maxy), pitch))
        area_caps.append(polygon_cap(poly, PICNIC_TABLES_PER_KM2 * m2 / 1e6, pitch))
        expected.append(math.ceil(PICNIC_SHARE * len(slots)))
    wanted = [min(cap, want) for cap, want in zip(area_caps, expected)]
    caps = fit_ceiling(wanted, map_ceiling(MAX_PICNIC_TABLES, MAX_PICNIC_TABLES_PER_MAP_KM2,
                                           width, height, metres_per_tile))
    for i, poly in enumerate(greens):
        limit = caps[i] if caps[i] < wanted[i] else area_caps[i]
        pitch_here = pitch
        if limit < expected[i]:
            # Open the lattice up by the square root of the shortfall.
            pitch_here = max(pitch, math.ceil(pitch * math.sqrt(expected[i] / max(1, limit))))
        placed_here = 0
        minx, miny, maxx, maxy = poly.bounds
        x_start = int(minx) + pitch_here // 2
        y_start = int(miny) + pitch_here // 2
        jitter = max(1, pitch_here // 5)
        for gy, y in enumerate(range(y_start, int(maxy), pitch_here)):
            if placed_here >= limit:
                break
            for gx, x in enumerate(range(x_start, int(maxx), pitch_here)):
                if placed_here >= limit:
                    break
                if rng.random() >= PICNIC_SHARE:
                    continue
                cx = x + rng.randint(-jitter, jitter)
                cy = y + rng.randint(-jitter, jitter)
                orient = ("W", "N")[(gx + gy + rng.randrange(2)) % 2]
                definition = catalog.FURNITURE["picnic_table"][orient]
                footprint = []
                for offset, tile in definition.items():
                    dx, dy = (int(value) for value in offset.split(","))
                    px, py = cx + dx, cy + dy
                    if (not (0 <= px < width and 0 <= py < height)
                            or blocked[py, px]
                            or not poly.contains(Point(px + 0.5, py + 0.5))):
                        footprint = []
                        break
                    footprint.append((px, py, tile))
                if len(footprint) != len(definition):
                    continue
                for px, py, tile in footprint:
                    put(px, py, tile)
                counts["picnic_tables"] += 1
                placed_here += 1

    if not tiles:
        return [], counts
    if veg is not None and lazy:
        from .bitmaps import write_window
        for by, bx in sorted(veg.dirty):
            write_window(veg_path, bx * veg.block, by * veg.block, veg.blocks[(by, bx)])
    elif veg is not None:
        Image.fromarray(veg).save(veg_path, format="BMP")

    by_cell: dict[tuple[int, int], list] = {}
    for t in tiles:
        by_cell.setdefault((t[0] // CELL, t[1] // CELL), []).append(t)
    placements = []
    for (cx, cy), group in sorted(by_cell.items()):
        gx0 = min(t[0] for t in group)
        gy0 = min(t[1] for t in group)
        gw = max(t[0] for t in group) - gx0 + 1
        gh = max(t[1] for t in group) - gy0 + 1
        fname = f"{map_name}_props_{cx}_{cy}.tbx"
        with open(os.path.join(bdir, fname), "w", encoding="utf-8") as f:
            f.write(render_tiles_tbx(gw, gh, [(x - gx0, y - gy0, z, layer, tile)
                                              for x, y, z, layer, tile in group]))
        placements.append(Placement(f"buildings/{fname}", gx0, gy0, gw, gh))
    return placements, counts
