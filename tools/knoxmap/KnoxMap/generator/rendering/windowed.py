"""The renderer's passes as a window draws them (generator/sectioned.py).

Each function here is the pass of the same name in renderer.py / rendering/*
with the parts that depended on the window taken out (generator/rendering/
window.py): drawing goes through BlockDraw, random rolls are hashes of absolute
positions, strips and blocks sit at absolute positions, and anything the old
pass measured over the whole picture (a quantile, a union of every road) is
handed in, worked out once for the whole canvas. The pixel rules themselves
are the old ones, so a section looks the way the old renderer drew the map.

Only the metro region uses these (a map drawn the ordinary way still goes
through renderer.render's own passes).
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .. import pz_colors as C
from ..osm import ROAD_HIERARCHY_BY_CODE, classify
from . import window as W
from .geometry import _feature_coords_px, _is_polygon
from .vegetation import (BOX_STRIP_ROWS, GARDEN_BIG_TREES, GARDEN_CLEAR_OF_HOUSE,
                         GARDEN_CLEAR_OF_PAVING, GARDEN_REACH_TILES,
                         GARDEN_TREE_CHANCE, GARDEN_TREE_EVERY, GRASS_COLOURS,
                         GROVE_CELL_M, GROVE_LOOSE, GROVE_RAGGED_M, GROVE_SHARE,
                         GROVE_SOLID, LONG_GRASS_SHARE, PARK_BELT_BIG_TREES,
                         PARK_BELT_SAPLINGS, PARK_BIG_TREES, PARK_CHANCE,
                         PARK_CLEAR_OF_PAVING, PARK_EDGE_BUSH_SHARE, PARK_EDGE_CHANCE,
                         PARK_EDGE_M, PARK_EDGE_TREE_EVERY_M, PARK_GROUND,
                         PARK_SAPLINGS, PARK_TREE_EVERY_M, PLANTABLE,
                         SHORT_GRASS_SHARE, SHRUB_CHANCE, WILD_BIG_TREES,
                         WILD_BUSH_SHARE, WILD_CLEAR_OF_PAVING, WILD_CLUMP_M,
                         WILD_GROUND, WILD_SAPLING_SHARE, WILD_TREE_CHANCE,
                         WILD_TREE_EVERY_M, WOOD_BIG_TREES, _box_any, _Canopy,
                         tree_rules_ready)

# One salt per roll, so no two passes share their dice.
S_WEATHER, S_WEATHER_SHADE, S_WEATHER_RADIUS = 0x57EA7001, 0x57EA7002, 0x57EA7003
S_CEMETERY, S_WETLAND = 0xCE3E7001, 0x3E71A001
S_GARDEN_TREE, S_SHRUB, S_TUFT = 0x6A2D3001, 0x6A2D3002, 0x6A2D3003
S_WILD_FIELD, S_WILD_PICK, S_WILD_ROLL = 0x31D00001, 0x31D00002, 0x31D00003
S_GROVE_BIG, S_GROVE_SMALL = 0x6207E001, 0x6207E002
S_PARK, S_PARK_ROLL = 0x9A2C0001, 0x9A2C0002
S_BIG_TREE = 0xB16E0000
S_KERB_ORDER, S_CRACKS = 0xF0E10001, 0xF0E10002
S_SPAWN_CHANCE, S_SPAWN_VALUE = 0x59A30001, 0x59A30002

ASPHALT_COLOURS = (C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT,
                   C.DARK_POTHOLE, C.LIGHT_POTHOLE)


def _same(arr, colour):
    m = arr[:, :, 0] == colour[0]
    m &= arr[:, :, 1] == colour[1]
    m &= arr[:, :, 2] == colour[2]
    return m


def _is_colour(arr, colours):
    mask = np.zeros(arr.shape[:2], dtype=bool)
    for c in colours:
        mask |= _same(arr, c)
    return mask


def to_window(points):
    """Canvas tiles (floats) to the active window's tiles, exactly."""
    ox, oy = W.origin()
    return [(W.q(x) - ox, W.q(y) - oy) for x, y in points]


# ---- the primitives ---------------------------------------------------------------------------

def draw_polygon(image, rings, fill) -> None:
    W.BlockDraw(image).polygons([r for r in rings if len(r) >= 3], fill)


def draw_line(image, rings, fill, width_px) -> None:
    """rendering/geometry._draw_line: a stroke with round joins and a disc on
    every vertex."""
    d = W.BlockDraw(image)
    w = max(1, int(round(width_px)))
    r = w // 2
    for ring in rings:
        if len(ring) >= 2:
            d.line(ring, fill=fill, width=w, joint="curve")
            if r > 0:
                d.ellipses([(x - r, y - r, x + r, y + r) for x, y in ring], fill)


def paint_multipolygon(image, feat, proj, fill) -> None:
    rings = [(role, [proj.to_px(la, lo) for la, lo in ring])
             for role, ring in feat.role_geoms if len(ring) >= 3]
    if not rings:
        return
    W.BlockDraw(image).composite(
        [(ring, 0 if role == "inner" else 255)
         for role, ring in sorted(rings, key=lambda r: r[0] == "inner")], fill)


def draw_tiled(image, tiles: dict, fill) -> None:
    """A surface cut into the drawing blocks (sectioned.tile_surface): each
    block's pieces, in canvas tiles, drawn in the block's own frame."""
    win = W.active()
    B = win.block
    W_, H_ = image.size
    tmp = W._temp(B)
    for (bx, by), pieces in sorted(tiles.items()):
        bx0, by0 = bx * B, by * B
        cx0, cy0 = max(bx0, win.ox), max(by0, win.oy)
        cx1, cy1 = min(bx0 + B, win.ox + W_), min(by0 + B, win.oy + H_)
        if cx1 <= cx0 or cy1 <= cy0:
            continue
        d = ImageDraw.Draw(tmp)
        shift = np.array((bx0, by0), dtype=np.int64)
        for ext, holes in pieces:
            d.polygon((np.asarray(ext, dtype=np.int64) - shift).ravel().tolist(), fill=255)
            for hole in holes:
                d.polygon((np.asarray(hole, dtype=np.int64) - shift).ravel().tolist(), fill=0)
        mask = tmp.crop((cx0 - bx0, cy0 - by0, cx1 - bx0, cy1 - by0))
        image.paste(fill, (cx0 - win.ox, cy0 - win.oy, cx1 - win.ox, cy1 - win.oy), mask)
        tmp.paste(0, (0, 0, B, B))


def draw_surfaces(image, items, fill) -> None:
    """The output of sectioned.road_surfaces: hairlines and tiled surfaces."""
    for kind, payload in items:
        if kind == "lines1":
            d = W.BlockDraw(image)
            for ring in payload:
                d.line(to_window(ring), fill=fill, width=1, joint="curve")
        else:
            draw_tiled(image, payload, fill)


def polygon_mask_window(size, feats, proj):
    """vegetation._polygon_mask: a bool array, or None if nothing drew."""
    mask = Image.new("1", size, 0)
    rings = [ring for feat in feats for ring in _feature_coords_px(feat, proj)
             if len(ring) >= 3]
    if not rings:
        return None
    W.BlockDraw(mask).polygons(rings, 1)
    return np.array(mask, dtype=bool)


# ---- ground ------------------------------------------------------------------------------

def pave_dense(landscape, paved_parts, keep_rings) -> None:
    """roads._pave_dense_ground, the blocks to pave worked out for the whole
    canvas (sectioned.dense_blocks)."""
    if not paved_parts:
        return
    w, h = landscape.size
    paved = Image.new("L", (w, h), 0)
    pd = W.BlockDraw(paved)
    for ext, holes in paved_parts:
        pd.polygon(to_window(ext), fill=255)
        for hole in holes:
            pd.polygon(to_window(hole), fill=0)
    keep = Image.new("L", (w, h), 0)
    W.BlockDraw(keep).polygons([to_window(r) for r in keep_rings], 255)
    for y0, y1 in W.strips(h, 1024):
        mask = np.asarray(paved.crop((0, y0, w, y1))) > 0
        mask &= np.asarray(keep.crop((0, y0, w, y1))) == 0
        if not mask.any():
            continue
        ground = np.asarray(landscape.crop((0, y0, w, y1)))
        grass = np.zeros(mask.shape, dtype=bool)
        for colour in (C.DARK_GRASS, C.MEDIUM_GRASS):
            grass |= _same(ground, colour)
        mask &= grass
        if mask.any():
            paint = Image.new("RGB", (w, y1 - y0), C.PALE_CONCRETE)
            landscape.paste(paint, (0, y0), Image.fromarray(mask.astype(np.uint8) * 255))


def weather_roads(landscape) -> None:
    """roads._weather_roads: a worn patch about every 1500 tiles, at hashed
    positions, laid in canvas row order."""
    asphalt = {C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT}
    px = landscape.load()
    w, h = landscape.size
    ox, oy = W.origin()
    centres = []
    for top in range(0, h, 512):
        bottom = min(h, top + 512)
        u = W.pixel_uniform(S_WEATHER, bottom - top, w, ox, oy + top)
        ys, xs = np.nonzero(u < 1.0 / 1500.0)
        centres.extend(zip((ys + top).tolist(), xs.tolist()))
    for cy, cx in centres:
        if px[cx, cy] not in asphalt:
            continue
        shade = (C.DARK_POTHOLE if W.uniform_int(S_WEATHER_SHADE, cx + ox, cy + oy) < 0.5
                 else C.LIGHT_POTHOLE)
        radius = 1 + min(2, int(W.uniform_int(S_WEATHER_RADIUS, cx + ox, cy + oy) * 3))
        for y in range(max(0, cy - radius), min(h, cy + radius + 1)):
            for x in range(max(0, cx - radius), min(w, cx + radius + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 > radius * radius:
                    continue
                if px[x, y] in asphalt:
                    px[x, y] = shade


# ---- vegetation ---------------------------------------------------------------------------

def vegetation_extras(veg, landscape, feats, proj) -> None:
    """vegetation._paint_vegetation_extras."""
    win = W.active()
    vdraw = W.BlockDraw(veg)
    w, h = veg.size
    for feat in feats:
        cat = classify(feat.tags, _is_polygon(feat))
        if feat.tags.get("barrier") == "hedge":
            width = max(1, int(round(1.5 / proj.meters_per_tile)))
            for ring in _feature_coords_px(feat, proj):
                if len(ring) >= 2:
                    vdraw.line(ring, fill=C.BUSHES, width=width)
        elif cat in {"orchard", "cemetery", "wetland"} and _is_polygon(feat):
            rings = [r for r in _feature_coords_px(feat, proj) if len(r) >= 3]
            if not rings:
                continue
            xs = [x for r in rings for x, _y in r]
            ys = [y for r in rings for _x, y in r]
            x0, y0 = max(0, int(math.floor(min(xs))) - 2), max(0, int(math.floor(min(ys))) - 2)
            x1, y1 = min(w, int(math.ceil(max(xs))) + 3), min(h, int(math.ceil(max(ys))) + 3)
            if x1 <= x0 or y1 <= y0:
                continue
            mask = Image.new("1", (x1 - x0, y1 - y0), 0)
            W.BlockDraw(mask, origin_abs=(win.ox + x0, win.oy + y0)).polygons(rings, 1)
            m = np.array(mask, dtype=bool)
            if not m.any():
                continue
            land = np.array(landscape.crop((x0, y0, x1, y1)))
            vg = np.array(veg.crop((x0, y0, x1, y1)))
            m &= ~_same(land, C.WATER)
            ry, rx = np.nonzero(m)
            ax = rx + x0 + win.ox
            ay = ry + y0 + win.oy
            if cat == "orchard":
                spacing = max(2, int(round(4 / proj.meters_per_tile)))
                hit = (ax % spacing == 0) & (ay % spacing == 0)
                vg[ry[hit], rx[hit]] = C.TREES
                land[ry[hit], rx[hit]] = C.DARK_GRASS
            elif cat == "cemetery":
                roll = W.uniform(S_CEMETERY, ax, ay)
                tree = roll < 0.012
                flower = (roll >= 0.012) & (roll < 0.04)
                vg[ry[tree], rx[tree]] = C.TREES
                land[ry[tree], rx[tree]] = C.DARK_GRASS
                vg[ry[flower], rx[flower]] = C.FLOWERS
            else:
                roll = W.uniform(S_WETLAND, ax, ay)
                bush = roll < 0.35
                vg[ry[bush], rx[bush]] = C.DENSE_BUSHES_GRASS
                land[ry[bush], rx[bush]] = C.DARK_GRASS
            veg.paste(Image.fromarray(vg), (x0, y0))
            landscape.paste(Image.fromarray(land), (x0, y0))


def woodland(veg, landscape, feats, proj, density: float = 1.0) -> None:
    """vegetation._paint_woodland, its per-tile rule done for every tile at once."""
    mask = Image.new("L", veg.size, 0)
    scrub_mask = Image.new("L", veg.size, 0)
    forest_rings, scrub_rings, dots = [], [], []
    for feat in feats:
        cat = classify(feat.tags, _is_polygon(feat))
        rings = _feature_coords_px(feat, proj)
        if cat == "forest":
            if _is_polygon(feat):
                forest_rings += [r for r in rings if len(r) >= 3]
        elif cat == "scrub":
            if _is_polygon(feat):
                scrub_rings += [r for r in rings if len(r) >= 3]
        elif cat == "tree_single":
            if rings and rings[0]:
                x, y = rings[0][0]
                r = max(1, int(2 / proj.meters_per_tile))
                dots.append((x - r, y - r, x + r, y + r))
    md = W.BlockDraw(mask)
    md.polygons(forest_rings, 255)
    md.ellipses(dots, 255)
    W.BlockDraw(scrub_mask).polygons(scrub_rings, 255)
    eroded = mask.filter(ImageFilter.MinFilter(5))
    grades = [C.VEG_NOTHING, C.SPARSE_TREES, C.TREES_DARK_GRASS, C.TREES]

    def graded(colour):
        if density == 1.0:
            return colour
        i = grades.index(colour)
        shift = round((density - 1.0) * 2)
        return grades[min(max(i + shift, 0), len(grades) - 1)]

    w, h = veg.size
    for top in range(0, h, BOX_STRIP_ROWS):
        bottom = min(h, top + BOX_STRIP_ROWS)
        box = (0, top, w, bottom)
        m = np.asarray(mask.crop(box)) > 0
        s = np.asarray(scrub_mask.crop(box)) > 0
        if not m.any() and not s.any():
            continue
        e = np.asarray(eroded.crop(box)) > 0
        v = np.array(veg.crop(box))
        land = np.array(landscape.crop(box))
        v[s] = C.BUSHES_TREES_DARK_GRASS
        sel = m & ~_same(land, C.WATER)
        grass = _same(land, C.MEDIUM_GRASS) | _same(land, C.LIGHT_GRASS)
        for shade, where in ((graded(C.TREES), sel & e), (graded(C.TREES_DARK_GRASS), sel & ~e)):
            if shade == C.VEG_NOTHING:
                continue
            v[where] = shade
            land[where & grass] = C.DARK_GRASS
        veg.paste(Image.fromarray(v), (0, top))
        landscape.paste(Image.fromarray(land), (0, top))


def gardens(veg, landscape, building_feats, proj, density: float = 1.0) -> int:
    """vegetation._paint_gardens."""
    if not building_feats or density <= 0:
        return 0
    houses = Image.new("1", veg.size, 0)
    W.BlockDraw(houses).polygons(
        [ring for feat in building_feats for ring in _feature_coords_px(feat, proj)
         if len(ring) >= 3], 1)
    house = np.array(houses, dtype=bool)
    del houses
    ground = np.array(landscape.convert("RGB"))
    grass = np.zeros(house.shape, dtype=bool)
    for colour in GRASS_COLOURS:
        grass |= _same(ground, colour)
    del ground
    vegp = np.array(veg.convert("RGB"))
    empty = ~vegp.any(axis=2)
    del vegp
    lawn = grass & empty & ~house
    del empty
    paved_near = _box_any(~grass & ~house, GARDEN_CLEAR_OF_PAVING)
    yard = (lawn & _box_any(house, GARDEN_REACH_TILES)
            & ~_box_any(house, GARDEN_CLEAR_OF_HOUSE) & ~paved_near)
    chance = min(1.0, GARDEN_TREE_CHANCE * density)
    px = veg.load()
    planted = 0
    for x, y in W.block_picks(yard, GARDEN_TREE_EVERY, S_GARDEN_TREE, chance):
        px[int(x), int(y)] = C.TREES
        planted += 1
    del yard
    beside = lawn & _box_any(house, 1) & ~house & ~paved_near
    ys, xs = np.nonzero(beside)
    keep = W.uniform_at(S_SHRUB, xs, ys) < SHRUB_CHANCE * density
    for x, y in zip(xs[keep].tolist(), ys[keep].tolist()):
        px[x, y] = C.BUSHES
    open_grass = lawn & ~beside & ~_box_any(house, 0)
    ys, xs = np.nonzero(open_grass)
    roll = W.uniform_at(S_TUFT, xs, ys)
    for colour, share, lo in ((C.SHORT_GRASS, SHORT_GRASS_SHARE, 0.0),
                              (C.GRASS_ON_DARK, LONG_GRASS_SHARE, SHORT_GRASS_SHARE)):
        pick = (roll >= lo) & (roll < lo + share)
        for x, y in zip(xs[pick].tolist(), ys[pick].tolist()):
            if px[x, y] == C.VEG_NOTHING:
                px[x, y] = colour
    return planted


def _open_free(veg, landscape):
    ground = np.array(landscape.convert("RGB"))
    open_ground = np.zeros(ground.shape[:2], dtype=bool)
    for colour in WILD_GROUND:
        open_ground |= _same(ground, colour)
    del ground
    vegp = np.array(veg.convert("RGB"))
    free = open_ground & ~vegp.any(axis=2)
    del vegp
    free &= ~_box_any(~open_ground, WILD_CLEAR_OF_PAVING)
    return free


def wild_growth(veg, landscape, proj, density: float = 1.0) -> int:
    """vegetation._paint_wild_growth: the thickness field is one roll per
    absolute clump cell."""
    if density <= 0:
        return 0
    free = _open_free(veg, landscape)
    step = max(2, int(round(WILD_TREE_EVERY_M / proj.meters_per_tile)))
    clump = max(step * 2, int(round(WILD_CLUMP_M / proj.meters_per_tile)))

    def chance(bx, by):
        thick = W.uniform(S_WILD_FIELD, (bx * step) // clump, (by * step) // clump) ** 1.6
        return np.minimum(1.0, WILD_TREE_CHANCE * thick * density)

    px = veg.load()
    young = C.TREE_SMALL if tree_rules_ready() else C.TREES
    ox, oy = W.origin()
    planted = 0
    for x, y in W.block_picks(free, step, S_WILD_PICK, chance):
        roll = W.uniform_int(S_WILD_ROLL, x + ox, y + oy)
        px[int(x), int(y)] = (C.BUSHES if roll < WILD_BUSH_SHARE
                              else young if roll < WILD_BUSH_SHARE + WILD_SAPLING_SHARE
                              else C.TREES)
        planted += 1
    return planted


def grove_noise(ys, xs, meters_per_tile: float):
    """vegetation._paint_groves' noise at absolute rows ys and columns xs
    (float32), from lattices hashed at absolute lattice points."""
    big = max(8, int(round(GROVE_CELL_M / meters_per_tile)))
    small = max(4, int(round(GROVE_RAGGED_M / meters_per_tile)))

    def lattice(salt, cell):
        fy, fx = ys / np.float32(cell), xs / np.float32(cell)
        y0, x0 = fy.astype(int), fx.astype(int)
        ty, tx = fy - y0, fx - x0
        ty, tx = ty * ty * (3 - 2 * ty), tx * tx * (3 - 2 * tx)
        ly0, lx0 = int(y0.min()), int(x0.min())
        ly1, lx1 = int(y0.max()) + 2, int(x0.max()) + 2
        gy = np.arange(ly0, ly1, dtype=np.int64)[:, None]
        gx = np.arange(lx0, lx1, dtype=np.int64)[None, :]
        lat = W.uniform(salt, gx, gy).astype(np.float32)
        a, b = y0 - ly0, x0 - lx0
        top = lat[np.ix_(a, b)] * (1 - tx) + lat[np.ix_(a, b + 1)] * tx
        bot = lat[np.ix_(a + 1, b)] * (1 - tx) + lat[np.ix_(a + 1, b + 1)] * tx
        return top * (1 - ty[:, None]) + bot * ty[:, None]

    return 0.85 * lattice(S_GROVE_BIG, big) + 0.15 * lattice(S_GROVE_SMALL, small)


def grove_edge(width: int, height: int, meters_per_tile: float, density: float) -> float | None:
    """The noise level groves start at, over the whole canvas: the quantile
    leaving GROVE_SHARE * density of it above (sampled every 6th tile, as the
    old pass did; it sampled open ground only, which needs the finished
    picture - this is the same share of all ground)."""
    share = min(0.6, GROVE_SHARE * density)
    if share <= 0:
        return None
    xs = np.arange(0, width, 6, dtype=np.float32)
    parts = []
    for top in range(0, height, 6 * 512):
        ys = np.arange(top, min(height, top + 6 * 512), 6, dtype=np.float32)
        parts.append(grove_noise(ys, xs, meters_per_tile).ravel())
    sample = np.concatenate(parts)
    return float(np.quantile(sample, 1.0 - share))


def groves(veg, landscape, proj, density: float, edge: float | None) -> int:
    """vegetation._paint_groves with the edge handed in."""
    if density <= 0 or edge is None:
        return 0
    free = _open_free(veg, landscape)
    h, w = free.shape
    if not free.any():
        return 0
    ox, oy = W.origin()
    planted = 0
    xs = np.arange(ox, ox + w, dtype=np.float32)
    for top in range(0, h, BOX_STRIP_ROWS):
        bottom = min(h, top + BOX_STRIP_ROWS)
        n = grove_noise(np.arange(oy + top, oy + bottom, dtype=np.float32), xs,
                        proj.meters_per_tile)
        inside = free[top:bottom] & (n > edge)
        if not inside.any():
            continue
        strip = np.array(veg.crop((0, top, w, bottom)).convert("RGB"))
        strip[inside] = C.SPARSE_TREES
        strip[inside & (n > edge + GROVE_LOOSE)] = C.TREES_DARK_GRASS
        strip[inside & (n > edge + GROVE_SOLID)] = C.TREES
        veg.paste(Image.fromarray(strip), (0, top))
        land = np.array(landscape.crop((0, top, w, bottom)).convert("RGB"))
        lawn = inside & (_same(land, C.MEDIUM_GRASS) | _same(land, C.LIGHT_GRASS))
        if lawn.any():
            land[lawn] = C.DARK_GRASS
            landscape.paste(Image.fromarray(land), (0, top))
        planted += int(inside.sum())
    return planted


def parks(veg, landscape, park_feats, proj, density: float = 1.0) -> int:
    """vegetation._paint_parks."""
    if not park_feats or density <= 0:
        return 0
    park = polygon_mask_window(veg.size, park_feats, proj)
    if park is None:
        return 0
    ground = np.array(landscape.convert("RGB"))
    grass = np.zeros(park.shape, dtype=bool)
    for colour in PARK_GROUND:
        grass |= _same(ground, colour)
    del ground
    vegp = np.array(veg.convert("RGB"))
    free = park & grass & ~vegp.any(axis=2)
    del vegp
    free &= ~_box_any(~grass, PARK_CLEAR_OF_PAVING)
    del grass
    deep = max(1, int(round(PARK_EDGE_M / proj.meters_per_tile)))
    belt = free & _box_any(~park, deep)
    middle = free & ~belt
    del free, park
    px = veg.load()
    young = C.TREE_SMALL if tree_rules_ready() else C.TREES
    ox, oy = W.origin()
    planted = 0
    for n, (where, every_m, chance, bushes, saplings) in enumerate((
            (belt, PARK_EDGE_TREE_EVERY_M, PARK_EDGE_CHANCE,
             PARK_EDGE_BUSH_SHARE, PARK_BELT_SAPLINGS),
            (middle, PARK_TREE_EVERY_M, PARK_CHANCE, 0.0, PARK_SAPLINGS))):
        step = max(2, int(round(every_m / proj.meters_per_tile)))
        for x, y in W.block_picks(where, step, S_PARK + n, min(1.0, chance * density)):
            roll = W.uniform_int(S_PARK_ROLL + n, x + ox, y + oy)
            px[x, y] = (C.BUSHES if roll < bushes
                        else young if roll < bushes + saplings else C.TREES)
            planted += 1
    return planted


def big_trees(veg, landscape, wood_feats, park_feats, building_feats, proj,
              density: float = 1.0) -> dict:
    """vegetation._plant_big_trees."""
    counts: dict[str, int] = {}
    if density <= 0 or not tree_rules_ready():
        return counts
    vegp = np.array(veg.convert("RGB"))
    tree = np.zeros(vegp.shape[:2], dtype=bool)
    for colour in PLANTABLE:
        tree |= _same(vegp, colour)
    if not tree.any():
        return counts
    canopy = _Canopy(tree.shape)
    blocked = np.zeros(tree.shape, dtype=bool)
    for colour in (C.BUSHES, C.DENSE_BUSHES_GRASS, C.FLOWERS):
        blocked |= _same(vegp, colour)
    del vegp
    ground = np.array(landscape.convert("RGB"))
    blocked |= _same(ground, C.WATER)
    del ground
    canopy.blocked = blocked
    woods = polygon_mask_window(veg.size, [f for f in wood_feats if _is_polygon(f)
                                           and classify(f.tags, True) == "forest"], proj)
    parks_m = polygon_mask_window(veg.size, park_feats, proj)
    gardens_m = polygon_mask_window(veg.size, building_feats, proj)
    if gardens_m is not None:
        gardens_m = _box_any(gardens_m, GARDEN_REACH_TILES)
    rest = np.ones(tree.shape, dtype=bool)
    # Each round has its own dice whatever other rounds this window has: the
    # salt is the kind of ground, not the round's place in the list.
    rounds = []
    if parks_m is not None:
        deep = max(1, int(round(PARK_EDGE_M / proj.meters_per_tile)))
        belt = parks_m & _box_any(~parks_m, deep)
        rounds.append((0, belt, PARK_BELT_BIG_TREES))
        rounds.append((1, parks_m & ~belt, PARK_BIG_TREES))
        rest &= ~parks_m
    if woods is not None:
        rounds.append((2, woods & rest, WOOD_BIG_TREES))
        rest &= ~woods
    if gardens_m is not None:
        rounds.append((3, gardens_m & rest, GARDEN_BIG_TREES))
        rest &= ~gardens_m
    rounds.append((4, rest, WILD_BIG_TREES))
    px = veg.load()
    for r, where, mix in rounds:
        here = tree & where
        if not here.any():
            continue
        for k, (colour, every, chance) in enumerate(mix):
            side = C.BIG_TREE_ROOM[colour]
            salt = S_BIG_TREE + 16 * r + k
            for x, y in W.block_picks(here, every, salt, min(1.0, chance * density)):
                box = canopy.room(x, y, side)
                if box is None:
                    continue
                canopy.taken[box] = True
                rows, cols = box
                for fy in range(rows.start, rows.stop):
                    for fx in range(cols.start, cols.stop):
                        px[fx, fy] = C.VEG_NOTHING
                px[x, y] = colour
                counts[str(colour)] = counts.get(str(colour), 0) + 1
    return counts


def clear_building_vegetation(veg, feats, proj) -> None:
    mask = Image.new("1", veg.size, 0)
    W.BlockDraw(mask).polygons(
        [ring for feat in feats for ring in _feature_coords_px(feat, proj) if len(ring) >= 3], 1)
    veg.paste(Image.new("RGB", veg.size, C.VEG_NOTHING), (0, 0), mask)


# ---- road details -------------------------------------------------------------------------

def smooth_road_edges(landscape, asphalt) -> None:
    """roads._smooth_road_edges, strips at absolute rows."""
    w, h = landscape.size
    for y0, y1 in W.strips(h, 1024):
        top, bottom = max(0, y0 - 1), min(h, y1 + 1)
        ground = np.asarray(landscape.crop((0, top, w, bottom))).copy()
        for _ in range(2):
            road = _is_colour(ground, asphalt)
            pave = _is_colour(ground, (C.PALE_CONCRETE,))
            verge = _is_colour(ground, (C.DARK_GRASS, C.MEDIUM_GRASS, C.LIGHT_GRASS))
            road_border = pave | verge
            notch = np.zeros_like(road)
            notch[1:-1, :] |= road[:-2, :] & road[2:, :]
            notch[:, 1:-1] |= road[:, :-2] & road[:, 2:]
            notch &= road_border
            bump = np.zeros_like(road)
            bump[1:-1, :] |= road_border[:-2, :] & road_border[2:, :]
            bump[:, 1:-1] |= road_border[:, :-2] & road_border[:, 2:]
            bump &= road
            ortho_count = np.zeros(pave.shape, dtype=np.uint8)
            ortho_count[:, 1:] += pave[:, :-1]
            ortho_count[:, :-1] += pave[:, 1:]
            ortho_count[1:, :] += pave[:-1, :]
            ortho_count[:-1, :] += pave[1:, :]
            near = ortho_count > 0
            diag_pave = np.zeros_like(pave)
            diag_pave[1:, 1:] |= pave[:-1, :-1]
            diag_pave[1:, :-1] |= pave[:-1, 1:]
            diag_pave[:-1, 1:] |= pave[1:, :-1]
            diag_pave[:-1, :-1] |= pave[1:, 1:]
            near_road = np.zeros_like(road)
            near_road[:, 1:] |= road[:, :-1]
            near_road[:, :-1] |= road[:, 1:]
            near_road[1:, :] |= road[:-1, :]
            near_road[:-1, :] |= road[1:, :]
            lonep = pave & (~near | ((ortho_count == 1) & diag_pave & ~near_road))
            if not notch.any() and not bump.any() and not lonep.any():
                break
            ys, xs = np.nonzero(notch)
            for y, x in zip(ys, xs):
                if y > 0 and road[y - 1, x]:
                    ground[y, x] = ground[y - 1, x]
                elif x > 0 and road[y, x - 1]:
                    ground[y, x] = ground[y, x - 1]
                elif y + 1 < road.shape[0] and road[y + 1, x]:
                    ground[y, x] = ground[y + 1, x]
                else:
                    ground[y, x] = ground[y, x + 1]
            bys, bxs = np.nonzero(bump)
            for y, x in zip(bys, bxs):
                ground[y, x] = C.PALE_CONCRETE
                for dy, dx in ((0, -1), (-1, 0), (0, 1), (1, 0)):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < ground.shape[0] and 0 <= xx < ground.shape[1]:
                        if pave[yy, xx]:
                            ground[y, x] = C.PALE_CONCRETE
                            break
                        if verge[yy, xx]:
                            ground[y, x] = ground[yy, xx]
            if lonep.any():
                paved = {C.PALE_CONCRETE} | set(asphalt)
                lys, lxs = np.nonzero(lonep)
                for y, x in zip(lys, lxs):
                    ground[y, x] = C.MEDIUM_GRASS
                    for dy, dx in ((0, -1), (-1, 0), (0, 1), (1, 0)):
                        yy, xx = y + dy, x + dx
                        if 0 <= yy < ground.shape[0] and 0 <= xx < ground.shape[1]:
                            beside = tuple(ground[yy, xx])
                            if beside not in paved:
                                ground[y, x] = beside
                                break
        rows = slice(y0 - top, y0 - top + (y1 - y0))
        landscape.paste(Image.fromarray(ground[rows]), (0, y0))


def road_details(veg, landscape, marks) -> None:
    """roads._paint_road_details; `marks` are the lane-marking squares for the
    canvas (sectioned.lane_marks), moved into this window: (x, y, colour,
    north edge?, width) in canvas order."""
    from .roads import _real_kerbs

    w, h = landscape.size
    asphalt = ASPHALT_COLOURS
    smooth_road_edges(landscape, asphalt)
    kerb_for = {1: C.KERB_W, 2: C.KERB_N, 4: C.KERB_S, 8: C.KERB_E,
                3: C.KERB_NW, 5: C.KERB_SW, 10: C.KERB_NE, 12: C.KERB_SE}
    for y0, y1 in W.strips(h, 1024):
        top, bottom = max(0, y0 - 1), min(h, y1 + 1)
        ground = np.asarray(landscape.crop((0, top, w, bottom)))
        road = _is_colour(ground, asphalt)
        pave = _is_colour(ground, (C.PALE_CONCRETE,))
        sides = np.zeros(road.shape, dtype=np.uint8)
        sides[:, 1:] |= road[:, :-1] * np.uint8(1)
        sides[1:, :] |= road[:-1, :] * np.uint8(2)
        sides[:-1, :] |= road[1:, :] * np.uint8(4)
        sides[:, :-1] |= road[:, 1:] * np.uint8(8)
        sides[~pave] = 0
        sides = _real_kerbs(sides)
        rows = slice(y0 - top, y0 - top + (y1 - y0))
        sides = sides[rows]
        existing = np.asarray(veg.crop((0, y0, w, y1)))
        free = (existing.reshape(-1, 3).max(axis=1) == 0).reshape(sides.shape)
        out = existing.copy()
        for bits, colour in kerb_for.items():
            out[(sides == bits) & free] = colour
        veg.paste(Image.fromarray(out), (0, y0))
    if marks is None or not len(marks[0]):
        return
    ground_px = landscape.load()
    veg_px = veg.load()
    asph = set(asphalt)

    def road_at(x, y):
        return 0 <= x < w and 0 <= y < h and ground_px[x, y] in asph

    xs, ys, colours, north, widths = marks
    for x, y, c, n, width in zip(xs.tolist(), ys.tolist(), colours.tolist(),
                                 north.tolist(), widths.tolist()):
        if not (road_at(x, y) and (road_at(x, y - 1) if n else road_at(x - 1, y))):
            continue
        run = 0
        for k in range(1, int(width) + 4):
            if n:
                run += road_at(x, y - k) + road_at(x, y + k - 1)
            else:
                run += road_at(x - k, y) + road_at(x + k - 1, y)
        if run > width + 3:
            continue
        if veg_px[x, y] == C.VEG_NOTHING:
            veg_px[x, y] = LANE_COLOURS[c]


LANE_COLOURS = {0: C.LINE_YELLOW_N, 1: C.LINE_YELLOW_W, 2: C.LINE_WHITE_N, 3: C.LINE_WHITE_W}


def street_furniture(veg, landscape, road_hierarchy=None, buildings=None) -> dict:
    """furniture._paint_street_furniture: kerb squares taken in the order of a
    hash of their position, spacing cells on absolute tiles, rolls hashed."""
    from .furniture import (BIN_EVERY, CRACK_SHARE, EDGE_LINE_MIN_WIDTH, GRIME_SHARE,
                            HYDRANT_EVERY, LAMP_EVERY, LITTER_SHARE, MAILBOX_EVERY,
                            NEAR_BUILDING_TILES, ROAD_FURNITURE_INTERVALS)

    ox, oy = W.origin()
    ground = np.asarray(landscape.convert("RGB"))
    vp = np.array(veg.convert("RGB"))
    h, w = ground.shape[:2]
    road_classes = (np.asarray(road_hierarchy.convert("L"))
                    if road_hierarchy is not None else None)
    empty = ~vp.any(axis=2)
    asphalt = _is_colour(ground, (C.MEDIUM_ASPHALT, C.DARKEST_ASPHALT))
    driveable = _is_colour(ground, (C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT))
    pavement = _is_colour(ground, (C.PALE_CONCRETE,))
    roadside = pavement | _is_colour(
        ground, (C.DARK_GRASS, C.MEDIUM_GRASS, C.LIGHT_GRASS, C.PAVING))
    verge = _is_colour(ground, (C.DARK_GRASS, C.MEDIUM_GRASS, C.LIGHT_GRASS, C.PAVING))
    near_buildings = None
    if buildings is not None:
        mask = buildings if buildings.mode == "L" else buildings.convert("L")
        reach = ImageFilter.MaxFilter(2 * NEAR_BUILDING_TILES + 1)
        near_buildings = np.asarray(mask.filter(reach)) > 0
    counts = {}
    k = EDGE_LINE_MIN_WIDTH
    edge_lines = 0
    diag_kerbs = {}
    for colour, (dx, dy) in ((C.EDGE_LINE_W, (-1, 0)), (C.EDGE_LINE_E, (1, 0)),
                             (C.EDGE_LINE_N, (0, -1)), (C.EDGE_LINE_S, (0, 1))):
        outside = np.zeros_like(asphalt)
        across = np.ones_like(asphalt)
        if dx:
            if dx < 0:
                outside[:, 1:] = ~asphalt[:, :-1]
                for i in range(1, k):
                    across[:, :-i] &= asphalt[:, i:]
                    across[:, -i:] = False
            else:
                outside[:, :-1] = ~asphalt[:, 1:]
                for i in range(1, k):
                    across[:, i:] &= asphalt[:, :-i]
                    across[:, :i] = False
            side_a = np.zeros_like(asphalt)
            side_b = np.zeros_like(asphalt)
            side_a[1:, :] = asphalt[:-1, :]
            side_b[:-1, :] = asphalt[1:, :]
        else:
            if dy < 0:
                outside[1:, :] = ~asphalt[:-1, :]
                for i in range(1, k):
                    across[:-i, :] &= asphalt[i:, :]
                    across[-i:, :] = False
            else:
                outside[:-1, :] = ~asphalt[1:, :]
                for i in range(1, k):
                    across[i:, :] &= asphalt[:-i, :]
                    across[:i, :] = False
            side_a = np.zeros_like(asphalt)
            side_b = np.zeros_like(asphalt)
            side_a[:, 1:] = asphalt[:, :-1]
            side_b[:, :-1] = asphalt[:, 1:]
        pick = asphalt & outside & across & side_a & side_b & empty
        diag_kerbs[colour] = asphalt & outside & across & (side_a | side_b) & ~pick
        vp[pick] = colour
        empty &= ~pick
        edge_lines += int(pick.sum())
    counts["edge lines"] = edge_lines
    straight = [(C.EDGE_LINE_W, (-1, 0), C.LAMP_E), (C.EDGE_LINE_E, (1, 0), C.LAMP_W),
                (C.EDGE_LINE_N, (0, -1), C.LAMP_S), (C.EDGE_LINE_S, (0, 1), C.LAMP_N)]
    taken: dict[str, set] = {"lamp": set(), "hydrant": set(), "drain": set(),
                             "bin": set(), "mailbox": set()}
    out = vp.copy()

    def hierarchy_at(gx, gy, sx, sy):
        if road_classes is None:
            return None
        for n in range(24):
            x, y = gx - n * sx, gy - n * sy
            if not (0 <= x < w and 0 <= y < h):
                break
            if asphalt[y, x] and road_classes[y, x]:
                return ROAD_HIERARCHY_BY_CODE.get(int(road_classes[y, x]))
        return None

    def beside_the_pavement(gx, gy, sx, sy):
        for n in range(2, 6):
            x, y = gx + n * sx, gy + n * sy
            if not (0 <= x < w and 0 <= y < h):
                return None
            if not (empty[y, x] and not driveable[y, x] and verge[y, x]):
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and pavement[ny, nx]:
                    return x, y
        return None

    for e, (edge, (sx, sy), lamp) in enumerate(straight):
        kerb_mask = _same(vp, edge) | diag_kerbs[edge]
        ys, xs = np.nonzero(kerb_mask)
        if len(xs) == 0:
            continue
        key = W.hash64(S_KERB_ORDER + e, xs.astype(np.int64) + ox, ys.astype(np.int64) + oy)
        order = np.lexsort((xs + ox, ys + oy, key))
        for i in order.tolist():
            gx, gy = int(xs[i]), int(ys[i])
            bx, by = gx + 2 * sx, gy + 2 * sy
            if not (0 <= bx < w and 0 <= by < h):
                continue
            hierarchy = hierarchy_at(gx, gy, sx, sy)
            spacing = ROAD_FURNITURE_INTERVALS.get(hierarchy, {})
            for what, every, colour, at in (
                    ("lamp", spacing.get("lamp", LAMP_EVERY), lamp, (bx, by)),
                    ("hydrant", spacing.get("hydrant", HYDRANT_EVERY), C.HYDRANT, (bx, by)),
                    ("bin", spacing.get("bin", BIN_EVERY), C.BIN, (bx, by)),
                    ("mailbox", spacing.get("mailbox", MAILBOX_EVERY), C.MAILBOX, (bx, by)),
                    ("drain", spacing.get("drain", 24), C.STORM_DRAIN, (gx, gy))):
                if every >= (1 << 29):
                    continue
                px_, py_ = at
                if what in ("hydrant", "bin", "mailbox"):
                    spot = beside_the_pavement(gx, gy, sx, sy)
                    if spot is None:
                        continue
                    px_, py_ = spot
                    if near_buildings is not None and not near_buildings[py_, px_]:
                        continue
                if colour is None or not (0 <= px_ < w and 0 <= py_ < h):
                    continue
                # The spacing cell, on absolute tiles, and named with its size:
                # the old key (x // every, y // every) let a lamp on a motorway
                # (every 55) take the cell of a street lamp (every 14) at a
                # quarter of its coordinates, wherever on the map that was.
                cell = (every, (px_ + ox) // every, (py_ + oy) // every)
                if cell in taken[what]:
                    continue
                if what == "drain" and not np.array_equal(vp[py_, px_], edge):
                    continue
                if what != "drain" and (not empty[py_, px_] or driveable[py_, px_]
                                         or not roadside[py_, px_]):
                    continue
                taken[what].add(cell)
                out[py_, px_] = colour
                empty[py_, px_] = False
                counts[what] = counts.get(what, 0) + 1
                break
    if GRIME_SHARE > 0:
        raise NotImplementedError("street grime is off (GRIME_SHARE 0) and has no "
                                  "sectioned version")
    counts["grime"] = 0
    lo = 0.0
    for mask, share, colour, name in (
            (asphalt, CRACK_SHARE, C.ASPHALT_CRACKS, "cracks"),
            (pavement, LITTER_SHARE, C.LITTER, "litter")):
        ys, xs = np.nonzero(mask & empty)
        roll = W.uniform_at(S_CRACKS, xs, ys)
        hit = (roll >= lo) & (roll < lo + share)
        lo += share
        out[ys[hit], xs[hit]] = colour
        empty[ys[hit], xs[hit]] = False
        counts[name] = int(hit.sum())
    veg.paste(Image.fromarray(out), (0, 0))
    return counts


# ---- the zombie map and the preview ------------------------------------------------------

def spawn_block(landscape_arr, ox: int, oy: int, max_density: int) -> np.ndarray:
    """outputs._build_spawn_map for the 10 x 10 blocks of a landscape array
    whose corner (ox, oy) is on the 10-tile grid: each block's mean colour
    takes the old rules, and the dice are hashes of the block's position."""
    s = C.SPAWN_MAP_SCALE
    h, w = landscape_arr.shape[:2]
    bh, bw = h // s, w // s
    a = landscape_arr[:bh * s, :bw * s].reshape(bh, s, bw, s, 3).astype(np.float32)
    mean = np.floor(a.mean(axis=(1, 3)) + 0.5).astype(np.int32)
    r, g, b = mean[..., 0], mean[..., 1], mean[..., 2]
    water = (r == C.WATER[0]) & (g == C.WATER[1]) & (b == C.WATER[2])
    paving = (r == C.PAVING[0]) & (g == C.PAVING[1]) & (b == C.PAVING[2])
    street = ((r >= 75) & (r <= 175) & (np.abs(r - g) < 30) & (np.abs(g - b) < 30)) | paving
    dirt = (r > g) & (r > 90) & (g < 110)
    grassy = (g > r) & (g > 80)
    chance = np.where(street, 0.40, np.where(dirt, 0.15, np.where(grassy, 0.03, 0.08)))
    lo = np.where(street, 0.4, np.where(dirt, 0.2, np.where(grassy, 0.1, 0.1)))
    hi = np.where(street, 1.0, np.where(dirt, 0.5, np.where(grassy, 0.2, 0.3)))
    gy = (oy // s + np.arange(bh, dtype=np.int64))[:, None]
    gx = (ox // s + np.arange(bw, dtype=np.int64))[None, :]
    u1 = W.uniform(S_SPAWN_CHANCE, gx, gy)
    u2 = W.uniform(S_SPAWN_VALUE, gx, gy)
    value = np.floor(max_density * (lo + (hi - lo) * u2) + 0.5)
    v = np.where(water | (u1 > chance), 0, value).astype(np.uint8)
    return np.repeat(v[..., None], 3, axis=2)


def preview_strip(land: np.ndarray, veg: np.ndarray) -> np.ndarray:
    """outputs._build_preview for a strip (the caller gives it two rows of
    context above and below and keeps the middle)."""
    arr = land.copy()
    h, w = arr.shape[:2]
    key = ((veg[:, :, 0].astype(np.uint32) << 16)
           | (veg[:, :, 1].astype(np.uint32) << 8) | veg[:, :, 2])

    def code(c):
        return (c[0] << 16) | (c[1] << 8) | c[2]

    other = [code(c) for c in (C.TREES_DARK_GRASS, C.SPARSE_TREES,
                               C.BUSHES_TREES_DARK_GRASS, C.TREE_SMALL)]
    arr[np.isin(key, other)] = (65, 95, 45)
    arr[key == code(C.TREES)] = (40, 75, 35)
    for c, side in C.BIG_TREE_ROOM.items():
        ys, xs = np.nonzero(key == code(c))
        reach = side // 2 if side % 2 else 0
        for y, x in zip(ys.tolist(), xs.tolist()):
            arr[max(0, y - reach):min(h, y - reach + side),
                max(0, x - reach):min(w, x - reach + side)] = (25, 60, 25)
    return arr
