"""The metro region generated in sections (docs/METRO_REBUILD.md, step 2).

The region's canvas (about 35700 x 33300 tiles) is far too big for the
renderer's whole-canvas pictures. renderer.render hands an anchored metro map
to prepare() here, which splits the work in two:

  1. One global pass (this process) makes every decision that is about
     vectors: the OSM features as warped, the roads straightened, addresses,
     infill houses and sheds, bridges and monuments, the road surfaces (the
     union of every road of a width, buffered - worked out for the whole map
     and cut into the 1024-tile drawing blocks), the railway track, the blocks
     to pave, the lane markings, the grove noise level, and every output that
     is not a picture (buildings, areas, fences, places). It writes a plan for
     each section: the window it draws and the part of all that it can see.
  2. Each section (python -m generator.sectioned window <map> <i>, one
     process each, any order, any number at once) draws its window - its core
     plus a margin of SECTION_MARGIN tiles, so a pass that looks at the
     neighbours of a tile sees the same neighbours as a whole-map drawing -
     and writes its core into the full bitmaps on disk.
  3. finalize: the preview picture (streamed from the bitmaps), the bridges'
     tiles the sections added, and <map>_info.json, last, as the renderer does.

Every pass a section draws is the old pass with what depended on the window
taken out (generator/rendering/window.py, generator/rendering/windowed.py), so
the stitched bitmaps are the same, byte for byte, whatever the sections are:
one section the size of the canvas included.

Section size: KNOXMAP_SECTION_TILES (core side, default 6000, rounded to whole
300-tile cells) or KNOXMAP_SECTION_GRID ("2x2"); KNOXMAP_SECTION_MARGIN
(default 512). With KNOXMAP_SECTIONS_EXTERNAL=1 render returns after the plan
and whoever called it runs the sections and finalize (tools/generate_metro.py);
otherwise they run here, KNOXMAP_SECTION_JOBS at a time (default 1) under
KNOXMAP_SECTION_CAP_GB each and KNOXMAP_SECTION_BUDGET_GB together (see
run_sections). Memory is always measured over a section's process tree.
"""
from __future__ import annotations

import json
import math
import os
import pickle
import shutil
import struct
import subprocess
import sys
import time
import zlib

import numpy as np
from PIL import Image

import knoxfiles

from . import pz_colors as C
from . import structures
from .osm import FENCE_BARRIERS, GATE_BARRIERS, classify

SECTION_TILES = 6000
SECTION_MARGIN = 512
SECTION_ALIGN = 300
PLAN = "sections"
FEATURE_PAD = 128          # a feature is in a section when its box comes this close


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S") + " sections: " + msg, flush=True)


# ---- layout -----------------------------------------------------------------------------

def _cuts(length: int, n: int, align: int) -> list[int]:
    cuts = [0]
    for i in range(1, n):
        c = int(round(length * i / n / align)) * align
        if cuts[-1] < c < length:
            cuts.append(c)
    cuts.append(length)
    return cuts


def layout(width: int, height: int, tiles: int | None = None, grid=None,
           margin: int = SECTION_MARGIN, align: int = SECTION_ALIGN) -> list[dict]:
    """Sections covering a width x height canvas: cores on whole `align`-tile
    cells, windows = cores grown by `margin` and kept on the canvas."""
    if grid:
        nx, ny = grid
    else:
        side = max(align, int(tiles or SECTION_TILES))
        nx, ny = max(1, math.ceil(width / side)), max(1, math.ceil(height / side))
    xs, ys = _cuts(width, nx, align), _cuts(height, ny, align)
    out = []
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            core = [xs[i], ys[j], xs[i + 1], ys[j + 1]]
            win = [max(0, core[0] - margin), max(0, core[1] - margin),
                   min(width, core[2] + margin), min(height, core[3] + margin)]
            out.append({"index": len(out), "core": core, "window": win})
    return out


def section_config(width: int, height: int) -> dict:
    grid = os.environ.get("KNOXMAP_SECTION_GRID", "").strip().lower()
    tiles = int(os.environ.get("KNOXMAP_SECTION_TILES") or SECTION_TILES)
    margin = int(os.environ.get("KNOXMAP_SECTION_MARGIN") or SECTION_MARGIN)
    g = None
    if grid:
        a, _, b = grid.partition("x")
        g = (max(1, int(a)), max(1, int(b or a)))
    return {"grid": list(g) if g else None, "tiles": tiles, "margin": margin,
            "sections": layout(width, height, tiles, g, margin)}


# ---- feature boxes ------------------------------------------------------------------------

def _rings_of(f):
    if f.kind == "node":
        return [f.geometry[:1]] if f.geometry else []
    if f.kind == "relation":
        if getattr(f, "role_geoms", None):
            return [ring for _role, ring in f.role_geoms]
        return [ring for ring in (f.geometry or []) if ring and isinstance(ring[0], (list, tuple))]
    return [f.geometry] if f.geometry else []


def feature_boxes(feats: list, proj) -> np.ndarray:
    """(n, 4) canvas-tile boxes of the features (vectorised warp, so to
    within 1e-8 of proj.to_px; boxes are only compared with a pad). NaN for
    a feature with no points."""
    from array import array

    counts = np.zeros(len(feats), dtype=np.int64)
    lat, lon = array("d"), array("d")
    for i, f in enumerate(feats):
        for ring in _rings_of(f):
            lat.extend(p[0] for p in ring)
            lon.extend(p[1] for p in ring)
            counts[i] += len(ring)
    out = np.full((len(feats), 4), np.nan)
    if not len(lat):
        return out
    owner = np.repeat(np.arange(len(feats)), counts)
    x, y = proj.region.city_px(np.frombuffer(lat, dtype=np.float64),
                               np.frombuffer(lon, dtype=np.float64))
    outside = ~((x >= 0) & (x <= proj.cw) & (y >= 0) & (y <= proj.ch))
    if outside.any():
        fx, fy = proj.region.forward(x[outside], y[outside])
        x, y = x.copy(), y.copy()
        x[outside], y[outside] = fx, fy
    x = x + proj.ox
    y = y + proj.oy
    starts = np.flatnonzero(np.r_[True, owner[1:] != owner[:-1]])
    ids = owner[starts]
    out[ids, 0] = np.minimum.reduceat(x, starts)
    out[ids, 1] = np.minimum.reduceat(y, starts)
    out[ids, 2] = np.maximum.reduceat(x, starts)
    out[ids, 3] = np.maximum.reduceat(y, starts)
    return out


def _hits(boxes: np.ndarray, win, pad: float = FEATURE_PAD) -> np.ndarray:
    x0, y0, x1, y1 = win
    with np.errstate(invalid="ignore"):
        return ((boxes[:, 2] >= x0 - pad) & (boxes[:, 0] <= x1 + pad)
                & (boxes[:, 3] >= y0 - pad) & (boxes[:, 1] <= y1 + pad))


# ---- global products ----------------------------------------------------------------------

def tile_surface(surface, block: int, pad: int = 4) -> dict:
    """A shapely surface cut into the drawing blocks: {(bx, by): [(exterior,
    [holes])]}, vertices rounded to whole tiles the way _draw_roads rounded
    them (half to even, on canvas tiles). Each block's pieces reach `pad`
    tiles past it, so the cut edges never show. Cut by halving the area
    along block lines, so a surface the size of the region is read a few
    times over rather than once per block."""
    import shapely

    out: dict = {}
    if surface is None or surface.is_empty:
        return out

    def emit(piece, bx, by):
        polys = []
        for poly in getattr(piece, "geoms", None) or [piece]:
            if poly.geom_type != "Polygon" or poly.is_empty:
                continue
            # Whole tiles, half to even (Python's round, as _draw_roads did),
            # held as int32 arrays: a region's road surfaces are millions of
            # vertices, and tuples of floats were ten times the size.
            ext = np.rint(np.asarray(poly.exterior.coords)).astype(np.int32)
            holes = [np.rint(np.asarray(r.coords)).astype(np.int32) for r in poly.interiors]
            polys.append((ext, holes))
        if polys:
            out[(bx, by)] = polys

    def split(geom, bx0, by0, bx1, by1):
        # geom already clipped to blocks [bx0, bx1) x [by0, by1), padded
        if geom.is_empty:
            return
        if bx1 - bx0 == 1 and by1 - by0 == 1:
            emit(shapely.clip_by_rect(geom, bx0 * block - pad, by0 * block - pad,
                                      bx1 * block + pad, by1 * block + pad), bx0, by0)
            return
        if bx1 - bx0 >= by1 - by0:
            mid = (bx0 + bx1) // 2
            parts = ((bx0, by0, mid, by1), (mid, by0, bx1, by1))
        else:
            mid = (by0 + by1) // 2
            parts = ((bx0, by0, bx1, mid), (bx0, mid, bx1, by1))
        for a0, b0, a1, b1 in parts:
            sub = shapely.clip_by_rect(geom, a0 * block - pad, b0 * block - pad,
                                       a1 * block + pad, b1 * block + pad)
            split(sub, a0, b0, a1, b1)

    x0, y0, x1, y1 = surface.bounds
    bx0, by0 = int(math.floor(x0)) // block, int(math.floor(y0)) // block
    bx1, by1 = int(math.floor(x1)) // block + 1, int(math.floor(y1)) // block + 1
    split(surface, bx0, by0, bx1, by1)
    return out


def road_surfaces(strokes, block: int) -> list:
    """rendering/geometry._draw_roads, kept: [("lines1", rings)] for the
    one-tile strokes, [("tiles", {block: pieces})] for each wider width, in
    the order _draw_roads drew them."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge, unary_union

    groups: dict = {}
    for width, rings in strokes:
        width = max(1, int(round(width)))
        for ring in rings:
            points = [(round(x, 6), round(y, 6)) for x, y in ring]
            if len(set(points)) > 1:
                groups.setdefault(width, []).append(points)
    out = []
    for width, rings in groups.items():
        if width == 1:
            out.append(("lines1", rings))
            continue
        shift = 0.5 if width % 2 == 0 else 0.0
        lines = [LineString([(x + shift, y + shift) for x, y in ring]) for ring in rings]
        network = unary_union(lines)
        if network.geom_type == "MultiLineString":
            network = linemerge(network)
        surface = network.buffer((width - 1) / 2, cap_style="round", join_style="bevel")
        if surface.is_empty:
            continue
        out.append(("tiles", tile_surface(surface, block)))
    return out


def _surfaces_for(items, win) -> list:
    """The part of road_surfaces output a window needs."""
    B = None
    out = []
    x0, y0, x1, y1 = win
    for kind, payload in items:
        if kind == "lines1":
            keep = [r for r in payload
                    if max(p[0] for p in r) >= x0 - 8 and min(p[0] for p in r) <= x1 + 8
                    and max(p[1] for p in r) >= y0 - 8 and min(p[1] for p in r) <= y1 + 8]
            if keep:
                out.append((kind, keep))
        else:
            B = B or _block_size()
            keep = {k: v for k, v in payload.items()
                    if (k[0] + 1) * B > x0 and k[0] * B < x1 and (k[1] + 1) * B > y0
                    and k[1] * B < y1}
            if keep:
                out.append((kind, keep))
    return out


def _block_size() -> int:
    from .rendering.window import BLOCK
    return BLOCK


def dense_blocks(building_feats, buckets, proj) -> tuple[list, list]:
    """roads._pave_dense_ground's decision for the whole canvas: the parts of
    the paved blocks [(exterior, holes)] and the green rings kept inside them."""
    from shapely import STRtree
    from shapely.geometry import LineString, Polygon, box
    from shapely.ops import polygonize, unary_union

    from .rendering.geometry import _feature_coords_px, _is_polygon
    from .rendering.landcover import DENSE_COVERAGE, GREEN_CATEGORIES, MAX_PAVED_BLOCK

    w, h = proj.width, proj.height
    frame = box(0, 0, w, h)
    streets = []
    for cat in ("road_major", "road_medium", "road_minor", "road_service", "pedestrian"):
        for feat in buckets.get(cat, []):
            if feat.kind == "way" and not _is_polygon(feat):
                pts = [proj.to_px(la, lo) for la, lo in feat.geometry]
                if len(pts) >= 2:
                    streets.append(LineString(pts))
    if not streets:
        return [], []
    blocks = [b.intersection(frame) for b in polygonize(unary_union(streets + [frame.exterior]))]
    blocks = [b for b in blocks if not b.is_empty and b.area > 50]
    footprints = []
    for feat in building_feats:
        for ring in _feature_coords_px(feat, proj):
            if len(ring) >= 3:
                poly = Polygon(ring)
                footprints.append(poly if poly.is_valid else poly.buffer(0))
    if not footprints:
        return [], []
    tree = STRtree(footprints)
    parts = []
    for block in blocks:
        covered = sum(footprints[i].intersection(block).area for i in tree.query(block))
        if block.area > MAX_PAVED_BLOCK or covered / block.area < DENSE_COVERAGE:
            continue
        for part in getattr(block, "geoms", None) or [block]:
            if hasattr(part, "exterior"):
                parts.append((list(part.exterior.coords), [list(r.coords) for r in part.interiors]))
    if not parts:
        return [], []
    keep = []
    for cat in sorted(GREEN_CATEGORIES):
        for feat in buckets.get(cat, []):
            if _is_polygon(feat):
                keep += [r for r in _feature_coords_px(feat, proj) if len(r) >= 3]
    return parts, keep


LANE_CODE = {("yellow", "N"): 0, ("yellow", "W"): 1, ("white", "N"): 2, ("white", "W"): 3}


def lane_marks(buckets, proj):
    """roads._paint_road_details' lane markings, stepped out in canvas tiles:
    arrays (x, y, colour code, north edge, road width) in drawing order."""
    from .rendering.geometry import _feature_coords_px, _is_polygon
    from .rendering.widths import _road_markings, _way_width_m

    from array import array

    mpt = proj.meters_per_tile
    # Typed arrays, not lists: a region is millions of marked squares.
    xs, ys, cs, ns, ws = array("q"), array("q"), array("b"), array("b"), array("d")
    for cat in ("road_major", "road_medium", "road_minor"):
        for feat in buckets.get(cat, []):
            if _is_polygon(feat):
                continue
            width = _way_width_m(feat, cat) / mpt
            markings = _road_markings(feat, cat)
            if not markings:
                continue
            for ring in _feature_coords_px(feat, proj):
                for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                    dx, dy = bx - ax, by - ay
                    length = math.hypot(dx, dy)
                    if not length:
                        continue
                    nx, ny = -dy / length, dx / length
                    if abs(dy) <= 0.2 * abs(dx):
                        edge = "N"
                    elif abs(dx) <= 0.2 * abs(dy):
                        edge = "W"
                    else:
                        continue
                    for style, offset_m in markings:
                        ox_, oy_ = nx * offset_m / mpt, ny * offset_m / mpt
                        a_x, a_y, b_x, b_y = ax + ox_, ay + oy_, bx + ox_, by + oy_
                        steps = int(max(abs(b_x - a_x), abs(b_y - a_y)))
                        code = LANE_CODE[(style, edge)]
                        for i in range(steps + 1):
                            t = i / steps if steps else 0
                            x = int(round(a_x + (b_x - a_x) * t))
                            y = int(round(a_y + (b_y - a_y) * t))
                            along = x if edge == "N" else y
                            if style == "white" and (along // 3) % 2:
                                continue
                            xs.append(x)
                            ys.append(y)
                            cs.append(code)
                            ns.append(1 if edge == "N" else 0)
                            ws.append(width)
    return (np.frombuffer(xs, dtype=np.int64).copy(), np.frombuffer(ys, dtype=np.int64).copy(),
            np.frombuffer(cs, dtype=np.int8).copy(),
            np.frombuffer(ns, dtype=np.int8).astype(bool),
            np.frombuffer(ws, dtype=np.float64).copy())


class _PointRecorder:
    """Stands in for an ImageDraw to keep the rail pieces' squares."""

    def __init__(self):
        self.points = []

    def point(self, xy, fill=None):
        self.points.append((int(xy[0]), int(xy[1]), tuple(fill)))


# ---- BMP and PNG files ----------------------------------------------------------------------

def _outputs(map_dir: str, map_name: str) -> dict:
    j = os.path.join
    return {"landscape": (j(map_dir, f"{map_name}.bmp"), "RGB"),
            "ground_base": (j(map_dir, f"{map_name}_ground_base.bmp"), "RGB"),
            "veg": (j(map_dir, f"{map_name}_veg.bmp"), "RGB"),
            "veg_base": (j(map_dir, f"{map_name}_veg_base.bmp"), "RGB"),
            "road_hierarchy": (j(map_dir, f"{map_name}_road_hierarchy.bmp"), "L")}


def _bitmap_files(map_dir: str, map_name: str, width: int, height: int) -> list:
    """(path, mode, width, height) of every full bitmap prepare() makes."""
    files = [(path, mode, width, height) for path, mode in _outputs(map_dir, map_name).values()]
    files.append((os.path.join(map_dir, f"{map_name}_ZombieSpawnMap.bmp"), "RGB",
                  width // C.SPAWN_MAP_SCALE, height // C.SPAWN_MAP_SCALE))
    return files


# Room kept free on the disk past the bitmaps: the plans, the preview PNG and
# the build's own files come after them.
DISK_SPARE = 4 * 2**30


def check_canvas(map_dir: str, map_name: str, width: int, height: int) -> int:
    """Raise now, not after the global pass, if this canvas's bitmaps cannot
    be made: a size no BMP can hold, or too little disk for them. Returns the
    bytes they will take."""
    from knoxbuild import bitmaps

    files = _bitmap_files(map_dir, map_name, width, height)
    sizes = []
    for path, mode, w, h in files:
        try:
            sizes.append(bitmaps.bmp_bytes(mode, w, h))
        except (ValueError, struct.error) as exc:
            raise RuntimeError(f"canvas {width}x{height}: no {mode} bitmap "
                               f"{os.path.basename(path)} of {w}x{h} ({exc})") from exc
    old = sum(os.path.getsize(p) for p, *_ in files if os.path.isfile(p))
    # Each file is written beside the old one (.part) before it replaces it.
    need = max(0, sum(sizes) - old) + max(sizes) + DISK_SPARE
    os.makedirs(map_dir, exist_ok=True)
    free = shutil.disk_usage(map_dir).free
    if free < need:
        raise RuntimeError(f"canvas {width}x{height}: its bitmaps need "
                           f"{need / 2**30:.1f} GB free on the disk of {map_dir} "
                           f"({sum(sizes) / 2**30:.1f} GB of bitmaps, "
                           f"{DISK_SPARE / 2**30:.0f} GB spare); {free / 2**30:.1f} GB is free")
    return sum(sizes)


def write_png(path: str, width: int, height: int, strips) -> None:
    """A PNG streamed from (rows, width, 3) uint8 strips, top to bottom."""
    def chunk(fh, kind: bytes, data: bytes) -> None:
        fh.write(struct.pack(">I", len(data)))
        fh.write(kind)
        fh.write(data)
        fh.write(struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    part = path + ".part"
    with open(part, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        chunk(fh, b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        comp = zlib.compressobj(6)
        pending = bytearray()
        rows = 0
        for strip in strips:
            n = strip.shape[0]
            raw = np.zeros((n, 1 + width * 3), dtype=np.uint8)
            raw[:, 1:] = strip.reshape(n, width * 3)
            pending += comp.compress(raw.tobytes())
            rows += n
            while len(pending) >= 1 << 20:
                chunk(fh, b"IDAT", bytes(pending[:1 << 20]))
                del pending[:1 << 20]
        pending += comp.flush()
        for i in range(0, len(pending), 1 << 20):
            chunk(fh, b"IDAT", bytes(pending[i:i + (1 << 20)]))
        chunk(fh, b"IEND", b"")
    if rows != height:
        os.remove(part)
        raise RuntimeError(f"preview: {rows} rows written, {height} expected")
    os.replace(part, path)


# ---- the global pass --------------------------------------------------------------------

def prepare(features, south: float, west: float, north: float, east: float,
            meters_per_tile: float, output_dir: str, map_name: str,
            spawn_density: int = 10, tree_density: float = 1.0,
            forest_density: float = 1.0, rotation: float = 0.0,
            osm_cache: str | None = None, osm_bbox=None, shape=None,
            straight_roads: int = 4, include_proposed_roads: int = 0,
            fill_frontage: int = 0, landcover_for=None, climate=None,
            winter_look: str = "auto", elevation=None, elevation_span=None,
            should_stop=None, progress=None, projector=None, metro=None):
    """renderer.render for the metro region (see the module text)."""
    import knoxstop

    from . import renderer as R
    from .rendering.window import BLOCK

    t0 = time.time()
    proj = projector
    if shape:
        raise ValueError("a sectioned (metro) map has no drawn shape")
    # The full bitmaps are made at the end of this pass: a canvas they cannot
    # take fails here, in seconds.
    total = check_canvas(output_dir, map_name, proj.width, proj.height)
    _log(f"canvas {proj.width}x{proj.height}: bitmaps {total / 2**30:.1f} GB on disk")
    features = list(features)
    road_layout = int(straight_roads or 0)
    if road_layout in (1, 4):
        from .octilinear import straighten_roads
        straighten_roads(features, proj, classify, R._is_polygon, clean=(road_layout == 4))
    elif road_layout in R.ROAD_LAYOUTS:
        from .octilinear import apply_road_graph, graph_path
        from .roadgraph.route import route

        def tick(done, total):
            knoxstop.check(should_stop, "the roads")
            if progress:
                progress(done, total)
        graph = route(features, proj, R.ROAD_LAYOUTS[road_layout], shape, tick=tick)
        knoxfiles.write(graph_path(output_dir, map_name), graph)
        apply_road_graph(features, graph, proj)
    _log(f"roads laid out ({time.time() - t0:.0f}s)")
    clip = None

    # Bucketed exactly as renderer.render does.
    buckets: dict = {}
    vegetation_feats, building_feats, indoor_feats = [], [], []
    fence_feats, gate_feats, place_feats, monument_feats = [], [], [], []
    for feat in features:
        if feat.kind == "node" and "population" in feat.tags and "place" in feat.tags:
            place_feats.append(feat)
            continue
        if structures.monument_kind(feat.tags):
            monument_feats.append(feat)
        if feat.kind == "node" and feat.tags.get("barrier") in GATE_BARRIERS:
            gate_feats.append(feat)
        if feat.kind == "node" and "natural" not in feat.tags:
            continue
        if feat.kind == "way" and feat.tags.get("indoor") in ("room", "corridor"):
            indoor_feats.append(feat)
            continue
        barrier = feat.tags.get("barrier")
        if barrier in FENCE_BARRIERS and feat.kind == "way":
            fence_feats.append(feat)
        elif barrier == "hedge" and feat.kind == "way":
            vegetation_feats.append(feat)
        cat = classify(feat.tags, R._is_polygon(feat))
        if cat is None:
            continue
        if cat in {"fence", "hedge"}:
            continue
        if cat in R.VEG_CATEGORIES:
            vegetation_feats.append(feat)
            if cat in {"forest", "scrub", "tree_single", "hedge"}:
                continue
        if cat == "building":
            building_feats.append(feat)
        buckets.setdefault(cat, []).append(feat)

    lifted = structures.Plan()
    structures.plan_bridges(buckets, proj, meters_per_tile, R._way_width_m, lifted)
    structures.plan_piers(buckets, proj, meters_per_tile, R._way_width_m, lifted)
    structures.plan_monuments(monument_feats, proj, meters_per_tile, lifted)
    if lifted.not_buildings:
        building_feats = [f for f in building_feats if id(f) not in lifted.not_buildings]
        buckets["building"] = [f for f in buckets.get("building", [])
                               if id(f) not in lifted.not_buildings]
    addressed = R._houses_from_addresses(features, building_feats, proj)
    if addressed:
        building_feats = building_feats + addressed
        buckets["building"] = buckets.get("building", []) + addressed
    infilled, sheds = [], []
    if fill_frontage:
        infilled = R._infill_frontage(buckets, vegetation_feats, building_feats, proj, clip)
        if infilled:
            building_feats = building_feats + infilled
            buckets["building"] = buckets.get("building", []) + infilled
    sheds = R._back_sheds(buckets, vegetation_feats, building_feats, proj, clip)
    if sheds:
        building_feats = building_feats + sheds
        buckets["building"] = buckets.get("building", []) + sheds
    _log(f"{len(features)} features, {len(building_feats)} buildings "
         f"({len(addressed)} from addresses, {len(infilled)} infilled, {len(sheds)} sheds) "
         f"({time.time() - t0:.0f}s)")
    knoxstop.check(should_stop, "the terrain")

    def ground_rings(feat):
        rings = R._feature_coords_px(feat, proj)
        cut = lifted.cut.get(id(feat))
        if cut is None:
            return rings
        from shapely.geometry import LineString as _Line
        left = _Line(rings[0]).difference(cut)
        return [list(g.coords) for g in getattr(left, "geoms", [left])
                if g.geom_type == "LineString" and not g.is_empty]

    # The ground, in the renderer's order: what windows draw for each step.
    ground_ops = []
    for cat in R.LANDSCAPE_ORDER:
        if cat == "railway":
            for fill, is_sidewalk in ((C.PALE_CONCRETE, True), (C.DARK_GRASS, False)):
                strokes = []
                for road in ("road_service", "road_minor", "road_medium", "road_major"):
                    for feat in buckets.get(road, []):
                        if R._is_polygon(feat):
                            continue
                        w_road = R._pixel_width(R._way_width_m(feat, road), meters_per_tile)
                        v_m = R._verge_width_m(feat, road)
                        verge_side = max(1, int(v_m / meters_per_tile + 0.49)) if v_m > 0 else 0
                        if not is_sidewalk:
                            if verge_side <= 0:
                                continue
                            w_stroke = w_road + 2 * verge_side
                        else:
                            s_m = R._sidewalk_width_m(feat, road)
                            if s_m <= v_m:
                                continue
                            pave_side = max(1, round((s_m - v_m) / meters_per_tile))
                            r_v = (w_road + 2 * verge_side - 1) / 2.0
                            r_s = r_v + pave_side
                            if int(r_s * 1.41421356) - int((r_v * 1.41421356) + 0.999999) + 1 < 2:
                                pave_side += 1
                            w_stroke = w_road + 2 * (verge_side + pave_side)
                        strokes.append((w_stroke, ground_rings(feat)))
                ground_ops.append(("surfaces", fill, road_surfaces(strokes, BLOCK)))
        fill = R.LANDSCAPE_FILL.get(cat)
        if fill is None:
            continue
        if cat in R.ROAD_WIDTHS_M:
            strokes = [(R._pixel_width(R._way_width_m(feat, cat), meters_per_tile), ground_rings(feat))
                       for feat in buckets.get(cat, []) if not R._is_polygon(feat)]
            ground_ops.append(("surfaces", fill, road_surfaces(strokes, BLOCK)))
        ground_ops.append(("features", cat, fill))
    _log(f"road surfaces ({time.time() - t0:.0f}s)")

    sea = []
    for poly in R.sea_polygons(buckets.get("coastline", []), proj):
        for part in getattr(poly, "geoms", None) or [poly]:
            if hasattr(part, "exterior"):
                sea.append((list(part.exterior.coords), [list(h.coords) for h in part.interiors]))
    rails = _PointRecorder()
    R.paint_rails(rails, buckets, proj, should_stop)
    paved_parts, keep_rings = dense_blocks(building_feats, buckets, proj)
    marks = lane_marks(buckets, proj)
    hierarchy_ops = []
    road_buckets = ("road_service", "road_minor", "road_medium", "road_major",
                    "paved_path", "dirt_path")
    for hierarchy, code in sorted(R.ROAD_HIERARCHY_CODES.items(), key=lambda item: item[1]):
        strokes = []
        for cat in road_buckets:
            for feat in buckets.get(cat, []):
                if R._is_polygon(feat) or R.road_hierarchy(feat.tags) != hierarchy:
                    continue
                width = R._way_width_m(feat, cat)
                if cat in R.ROAD_WIDTHS_M:
                    width += 2 * R._sidewalk_width_m(feat, cat)
                strokes.append((R._pixel_width(width, proj.meters_per_tile),
                                R._feature_coords_px(feat, proj)))
        hierarchy_ops.append((code, road_surfaces(strokes, BLOCK)))
    from .rendering import windowed
    edge = windowed.grove_edge(proj.width, proj.height, meters_per_tile,
                               tree_density * forest_density)
    _log(f"global products ({time.time() - t0:.0f}s)")

    os.makedirs(output_dir, exist_ok=True)
    plan_dir = os.path.join(output_dir, PLAN)
    if os.path.isdir(plan_dir):
        shutil.rmtree(plan_dir)
    os.makedirs(plan_dir)
    # What is not a picture: written now, as the renderer writes it.
    j = os.path.join
    knoxfiles.write(j(output_dir, f"{map_name}_buildings.geojson"),
                    R._buildings_geojson(building_feats, indoor_feats))
    knoxfiles.write(j(output_dir, f"{map_name}_areas.geojson"), R._areas_geojson(buckets))
    knoxfiles.write(j(output_dir, f"{map_name}_fences.geojson"), R._lines_geojson(fence_feats))
    knoxfiles.write(j(output_dir, f"{map_name}_fence_openings.geojson"),
                    R._openings_geojson(gate_feats, buckets))
    knoxfiles.write(j(output_dir, f"{map_name}_places.json"), R._places(place_feats, proj),
                    ensure_ascii=False)
    landcover_path = None
    if landcover_for is not None:
        try:
            grid = np.asarray(landcover_for(proj.width, proj.height), dtype=np.uint8)
            landcover_path = j(plan_dir, "landcover.npy")
            np.save(landcover_path, grid)
            del grid
        except Exception as exc:          # noqa: BLE001 - optional, as in render
            _log(f"landcover skipped: {exc}")
            landcover_path = None

    cells_x, cells_y = proj.cell_grid()
    info = {
        "map_name": map_name,
        "bbox": {"south": south, "west": west, "north": north, "east": east},
        "rotation": rotation, "osm_cache": osm_cache, "straight_roads": road_layout,
        "include_proposed_roads": include_proposed_roads,
        "osm_bbox": list(osm_bbox) if osm_bbox else None, "shape": shape,
        "meters_per_tile": meters_per_tile, "width_tiles": proj.width,
        "height_tiles": proj.height, "cells_x": cells_x, "cells_y": cells_y,
        "spawn_density_max": spawn_density, "building_count": len(building_feats),
        "feature_count": sum(len(v) for v in buckets.values()),
        "houses_from_addresses": len(addressed), "houses_infilled": len(infilled),
        "sheds_infilled": len(sheds), "guide_reference": "Thuztor Mapping Guide v0.2",
        **(metro or {}),
    }
    cfg = section_config(proj.width, proj.height)
    elev = None
    if elevation is not None:
        m = np.asarray(elevation, dtype=np.float32)
        if m.ndim == 2 and m.size and np.isfinite(m).any():
            elev = {"grid": m, "span": list(elevation_span) if elevation_span else None}
    manifest = {
        "map_name": map_name, "width": proj.width, "height": proj.height,
        "meters_per_tile": meters_per_tile, "block": BLOCK, "margin": cfg["margin"],
        "grid": cfg["grid"], "tiles": cfg["tiles"], "sections": cfg["sections"],
        "metro_warp": (metro or {}).get("metro_warp") or getattr(proj, "region_path", ""),
        "rotation": rotation, "tree_density": tree_density, "forest_density": forest_density,
        "spawn_density": spawn_density, "climate": climate, "winter_look": winter_look,
        "landcover": landcover_path, "grove_edge": edge, "info": info,
        "structures": {"bridges": lifted.bridges, "monuments": lifted.monuments},
        "made": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    # Every feature list a window draws from, cut to what each window can see.
    lists = {"buckets": [(cat, feats) for cat, feats in buckets.items()],
             "vegetation": vegetation_feats, "building": building_feats}
    every = []
    seen = {}
    for _cat, feats in lists["buckets"]:
        for f in feats:
            if id(f) not in seen:
                seen[id(f)] = len(every)
                every.append(f)
    for f in vegetation_feats + building_feats:
        if id(f) not in seen:
            seen[id(f)] = len(every)
            every.append(f)
    boxes = feature_boxes(every, proj)
    tiles_all = dict(lifted.tiles)
    for sec in cfg["sections"]:
        win = sec["window"]
        hit = _hits(boxes, win)
        bucket_w = {cat: [f for f in feats if hit[seen[id(f)]]]
                    for cat, feats in buckets.items()}
        bucket_w = {k: v for k, v in bucket_w.items() if v}
        x0, y0, x1, y1 = win
        pad = 16

        def near(x, y):
            return x0 - pad <= x < x1 + pad and y0 - pad <= y < y1 + pad

        def ring_near(ring):
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            return (max(xs) >= x0 - pad and min(xs) <= x1 + pad
                    and max(ys) >= y0 - pad and min(ys) <= y1 + pad)

        mx, my = marks[0], marks[1]
        mk = (mx >= x0 - pad) & (mx < x1 + pad) & (my >= y0 - pad) & (my < y1 + pad)
        plan = {
            "section": sec,
            "buckets": bucket_w,
            "vegetation": [f for f in vegetation_feats if hit[seen[id(f)]]],
            "building": [f for f in building_feats if hit[seen[id(f)]]],
            "ground_ops": [(op[0], op[1], _surfaces_for(op[2], win)) if op[0] == "surfaces"
                           else op for op in ground_ops],
            "hierarchy_ops": [(code, _surfaces_for(items, win)) for code, items in hierarchy_ops],
            "sea": [p for p in sea if ring_near(p[0])],
            "rails": [p for p in rails.points if near(p[0], p[1])],
            "straight": [(tuple(deck.bounds), cat) for deck, cat in lifted.straight
                         if ring_near([(deck.bounds[0], deck.bounds[1]),
                                       (deck.bounds[2], deck.bounds[3])])],
            "paving": [list(p.exterior.coords) for p in lifted.paving
                       if ring_near(list(p.exterior.coords))],
            "paved_parts": [p for p in paved_parts if ring_near(p[0])],
            "keep_rings": [r for r in keep_rings if ring_near(r)],
            "marks": tuple(a[mk] for a in marks),
            "clear_veg": [(x, y) for x, y in lifted.clear_veg if near(x, y)],
            "water_rails": [s for s in lifted.water_rails
                            if ring_near([(s.bounds[0], s.bounds[1]), (s.bounds[2], s.bounds[3])])],
            "posts": [p for p in lifted.posts if near(p[0], p[1])],
            "tiles": {k: v for k, v in tiles_all.items() if near(k[0], k[1])},
        }
        with open(j(plan_dir, f"plan_{sec['index']}.pkl"), "wb") as fh:
            pickle.dump(plan, fh, protocol=pickle.HIGHEST_PROTOCOL)
    with open(j(plan_dir, "global.pkl"), "wb") as fh:
        pickle.dump({"tiles": tiles_all, "elevation": elev}, fh,
                    protocol=pickle.HIGHEST_PROTOCOL)

    # The full bitmaps, empty: each section writes its core into them.
    from knoxbuild import bitmaps
    for path, mode, w, h in _bitmap_files(output_dir, map_name, proj.width, proj.height):
        bitmaps.create_bmp(path, mode, w, h)
    for stale in (f"{map_name}_info.json", f"{map_name}_preview.png"):
        if os.path.exists(j(output_dir, stale)):
            os.remove(j(output_dir, stale))
    knoxfiles.write(j(plan_dir, "manifest.json"), manifest, indent=1)
    from .memwatch import peak_report
    _log(f"plan for {len(cfg['sections'])} sections written ({time.time() - t0:.0f}s, "
         f"{peak_report()})")

    if os.environ.get("KNOXMAP_SECTIONS_EXTERNAL") != "1":
        run_sections(output_dir, jobs=int(os.environ.get("KNOXMAP_SECTION_JOBS") or 1),
                     cap_gb=float(os.environ.get("KNOXMAP_SECTION_CAP_GB") or 0) or None,
                     budget_gb=float(os.environ.get("KNOXMAP_SECTION_BUDGET_GB") or 0) or None,
                     should_stop=should_stop)
        finalize(output_dir)

    return R.RenderResult(
        landscape_path=j(output_dir, f"{map_name}.bmp"),
        vegetation_path=j(output_dir, f"{map_name}_veg.bmp"),
        spawn_map_path=j(output_dir, f"{map_name}_ZombieSpawnMap.bmp"),
        preview_path=j(output_dir, f"{map_name}_preview.png"),
        buildings_geojson_path=j(output_dir, f"{map_name}_buildings.geojson"),
        meta_path=j(output_dir, f"{map_name}_info.json"),
        width=proj.width, height=proj.height, cells_x=cells_x, cells_y=cells_y)


# ---- one section ----------------------------------------------------------------------------

def _manifest(map_dir: str) -> dict:
    with open(os.path.join(map_dir, PLAN, "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _done_path(map_dir: str, index: int) -> str:
    return os.path.join(map_dir, PLAN, f"done_{index}.json")


def render_window(map_dir: str, index: int) -> dict:
    """Draw section `index` of a prepared map and write its core."""
    from knoxbuild import bitmaps

    from . import renderer as R
    from . import warp
    from .rendering import window as W
    from .rendering import windowed as WD

    t0 = time.time()
    man = _manifest(map_dir)
    with open(os.path.join(map_dir, PLAN, f"plan_{index}.pkl"), "rb") as fh:
        plan = pickle.load(fh)
    sec = plan["section"]
    x0, y0, x1, y1 = sec["window"]
    win = W.Window(x0, y0, x1 - x0, y1 - y0, man["width"], man["height"],
                   core=sec["core"], block=man["block"])
    W.set_active(win)
    base = warp.AnchoredProjector.build(man["metro_warp"], man["meters_per_tile"],
                                        man["rotation"])
    if (base.width, base.height) != (man["width"], man["height"]):
        raise RuntimeError("the region's canvas changed since the plan was made")
    proj = W.WindowProjector(base, win)
    mpt = man["meters_per_tile"]
    w, h = win.width, win.height
    buckets = plan["buckets"]
    tree_density, forest_density = man["tree_density"], man["forest_density"]
    try:
        landscape = Image.new("RGB", (w, h), C.DARK_GRASS)
        if man.get("landcover"):
            try:
                grid = np.load(man["landcover"], mmap_mode="r")[y0:y1, x0:x1]
                from .rendering.landcover import WORLDCOVER_PAINT
                rgb = np.zeros((h, w, 3), dtype=np.uint8)
                for code, colour in WORLDCOVER_PAINT.items():
                    rgb[grid == code] = colour
                landscape.paste(Image.fromarray(rgb, "RGB"), (0, 0))
                del rgb, grid
            except Exception as exc:     # noqa: BLE001 - optional, as in render
                _log(f"section {index}: landcover skipped: {exc}")
        with open(os.path.join(map_dir, PLAN, "global.pkl"), "rb") as fh:
            glob = pickle.load(fh)
        elev = glob.get("elevation")
        if elev is not None:
            _relief_ground_window(landscape, elev, man, win)
        vegetation = Image.new("RGB", (w, h), C.VEG_NOTHING)
        draw = W.BlockDraw(landscape)
        for ext, holes in plan["sea"]:
            draw.polygon(WD.to_window(ext), fill=C.WATER)
            for hole in holes:
                draw.polygon(WD.to_window(hole), fill=C.DARK_GRASS)
        for op in plan["ground_ops"]:
            if op[0] == "surfaces":
                WD.draw_surfaces(landscape, op[2], op[1])
                continue
            _kind, cat, fill = op
            polys, lines = [], []
            for feat in buckets.get(cat, []):
                is_poly = R._is_polygon(feat)
                if cat == "railway" and not is_poly:
                    continue
                if cat in R.ROAD_WIDTHS_M and not is_poly:
                    continue
                if feat.kind == "relation":
                    WD.paint_multipolygon(landscape, feat, proj, fill)
                elif is_poly:
                    polys += [r for r in R._feature_coords_px(feat, proj) if len(r) >= 3]
                else:
                    metres = R.WATERWAY_WIDTH_M.get(feat.tags.get("waterway"), 3.0)
                    lines.append((R._feature_coords_px(feat, proj), R._pixel_width(metres, mpt)))
            # One fill for the whole category: the order inside it cannot matter.
            WD.draw_polygon(landscape, polys, fill)
            for rings, width in lines:
                WD.draw_line(landscape, rings, fill, width)
        lp = landscape.load()
        for x, y, colour in plan["rails"]:
            xx, yy = x - x0, y - y0
            if 0 <= xx < w and 0 <= yy < h:
                lp[xx, yy] = colour
        for bounds, cat in plan["straight"]:
            bx0, by0 = WD.to_window([(bounds[0], bounds[1])])[0]
            bx1, by1 = WD.to_window([(bounds[2], bounds[3])])[0]
            draw.rectangle((bx0, by0, bx1, by1), fill=R.LANDSCAPE_FILL.get(cat, C.MEDIUM_ASPHALT))
        WD.pave_dense(landscape, plan["paved_parts"], plan["keep_rings"])
        for ring in plan["paving"]:
            draw.polygon(WD.to_window(ring), fill=C.PAVING)
        WD.weather_roads(landscape)
        _log(f"section {index}: ground ({time.time() - t0:.0f}s)")

        veg_feats, building_feats = plan["vegetation"], plan["building"]
        parks = buckets.get("park", [])
        WD.vegetation_extras(vegetation, landscape, veg_feats, proj)
        WD.woodland(vegetation, landscape,
                    [f for f in veg_feats if classify(f.tags, R._is_polygon(f))
                     in {"forest", "scrub", "tree_single"}],
                    proj, tree_density * forest_density)
        WD.parks(vegetation, landscape, parks, proj, density=tree_density)
        WD.gardens(vegetation, landscape, building_feats, proj, density=tree_density)
        WD.wild_growth(vegetation, landscape, proj, density=tree_density)
        WD.groves(vegetation, landscape, proj, tree_density * forest_density, man["grove_edge"])
        WD.big_trees(vegetation, landscape, veg_feats, parks, building_feats, proj,
                     density=tree_density)
        WD.clear_building_vegetation(vegetation, building_feats, proj)
        R._clear_road_vegetation(vegetation, landscape)
        mxs, mys, mcs, mns, mws = plan["marks"]
        WD.road_details(vegetation, landscape, (mxs - x0, mys - y0, mcs, mns, mws))
        road_hierarchy = Image.new("L", (w, h), 0)
        for code, items in plan["hierarchy_ops"]:
            WD.draw_surfaces(road_hierarchy, items, code)
        building_mask = Image.new("L", (w, h), 0)
        W.BlockDraw(building_mask).polygons(
            [ring for feat in building_feats for ring in R._feature_coords_px(feat, proj)
             if len(ring) >= 3], 255)
        WD.street_furniture(vegetation, landscape, road_hierarchy, building_mask)
        del building_mask
        vp = vegetation.load()
        for x, y in plan["clear_veg"]:
            xx, yy = x - x0, y - y0
            if 0 <= xx < w and 0 <= yy < h:
                vp[xx, yy] = C.VEG_NOTHING
        added = _structures_window(plan, landscape, win)
        if man.get("climate"):
            try:
                R._paint_climate_ground(landscape, man["climate"], man.get("winter_look", "auto"))
            except Exception:            # noqa: BLE001 - optional, as in render
                pass
        _log(f"section {index}: drawn ({time.time() - t0:.0f}s)")

        # The core into the full bitmaps.
        cx0, cy0, cx1, cy1 = sec["core"]
        box = (cx0 - x0, cy0 - y0, cx1 - x0, cy1 - y0)
        outs = _outputs(map_dir, man["map_name"])
        land_core = np.asarray(landscape.crop(box))
        bitmaps.write_window(outs["landscape"][0], cx0, cy0, land_core)
        bitmaps.write_window(outs["ground_base"][0], cx0, cy0, land_core)
        veg_core = np.asarray(vegetation.crop(box))
        bitmaps.write_window(outs["veg"][0], cx0, cy0, veg_core)
        bitmaps.write_window(outs["veg_base"][0], cx0, cy0, veg_core)
        bitmaps.write_window(outs["road_hierarchy"][0], cx0, cy0,
                             np.asarray(road_hierarchy.crop(box)))
        s = C.SPAWN_MAP_SCALE
        spawn = WD.spawn_block(land_core, cx0, cy0, man["spawn_density"])
        bitmaps.write_window(os.path.join(map_dir, f"{man['map_name']}_ZombieSpawnMap.bmp"),
                             cx0 // s, cy0 // s, spawn)
    finally:
        W.set_active(None)
    from .memwatch import peak_bytes
    result = {"index": index, "core": sec["core"], "window": sec["window"],
              "tiles": [[k[0], k[1], k[2], k[3], v] for k, v in sorted(added.items())],
              "seconds": round(time.time() - t0, 1), "peak_bytes": peak_bytes(),
              "window_tiles": w * h}
    knoxfiles.write(_done_path(map_dir, index), result)
    _log(f"section {index}: done in {result['seconds']}s, peak "
         f"{result['peak_bytes'] / 2**30:.2f} GB for {w}x{h} tiles")
    return result


def _structures_window(plan, landscape, win) -> dict:
    """structures.rail_water and settle_posts for the tiles of this core:
    {(x, y, level, layer): tile} that changed."""
    import shapely

    from .rendering import window as W

    ox, oy = win.ox, win.oy
    cx0, cy0, cx1, cy1 = win.core

    def mine(x, y):
        return cx0 <= x < cx1 and cy0 <= y < cy1

    sub = structures.Plan()
    sub.water_rails = [shapely.transform(s, lambda c: W.q_array(c) - np.array([ox, oy]))
                       for s in plan["water_rails"]]
    sub.tiles = {(x - ox, y - oy, z, layer): t for (x, y, z, layer), t in plan["tiles"].items()}
    before = dict(sub.tiles)
    structures.rail_water(sub, landscape, C.WATER)
    ground_px = landscape.load()
    w, h = landscape.size
    under = {C.WATER, C.MEDIUM_ASPHALT, C.DARK_ASPHALT, C.DARKEST_ASPHALT,
             C.LIGHT_ASPHALT, C.PALE_CONCRETE}
    sub.posts = [(x - ox, y - oy, top) for x, y, top in plan["posts"] if mine(x, y)]
    structures.settle_posts(sub, lambda x, y: 0 <= x < w and 0 <= y < h
                            and ground_px[x, y] not in under)
    out = {}
    for (x, y, z, layer), t in sub.tiles.items():
        if before.get((x, y, z, layer)) != t and mine(x + ox, y + oy):
            out[(x + ox, y + oy, z, layer)] = t
    return out


def _relief_ground_window(landscape, elev: dict, man: dict, win) -> None:
    """renderer._paint_relief_ground through the window: the 1/16 elevation
    grid stretched bilinearly (Pillow's centre mapping) at absolute tiles, the
    percentiles taken from the grid itself."""
    from . import renderer as R

    m = np.asarray(elev["grid"], dtype=np.float32)
    if not np.isfinite(m).any():
        return
    span = elev.get("span")
    lo, hi = span if span else (float(np.nanmin(m)), float(np.nanmax(m)))
    relief = float(hi) - float(lo)
    if relief < R.MIN_RELIEF_M:
        return
    m = np.nan_to_num(m, nan=float(np.nanmin(m)))
    p65, p88, p95 = (float(np.percentile(m, q)) for q in (65, 88, 95))
    gh, gw = m.shape
    sx, sy = gw / man["width"], gh / man["height"]
    w, h = landscape.size
    fx = (np.arange(win.ox, win.ox + w) + 0.5) * sx - 0.5
    ix = np.clip(np.floor(fx).astype(int), 0, gw - 2) if gw > 1 else np.zeros(w, int)
    tx = np.clip(fx - ix, 0, 1) if gw > 1 else np.zeros(w)
    for top in range(0, h, 512):
        bottom = min(h, top + 512)
        fy = (np.arange(win.oy + top, win.oy + bottom) + 0.5) * sy - 0.5
        iy = np.clip(np.floor(fy).astype(int), 0, gh - 2) if gh > 1 else np.zeros(bottom - top, int)
        ty = (np.clip(fy - iy, 0, 1) if gh > 1 else np.zeros(bottom - top))[:, None]
        if gh > 1 and gw > 1:
            v = ((m[np.ix_(iy, ix)] * (1 - tx) + m[np.ix_(iy, ix + 1)] * tx) * (1 - ty)
                 + (m[np.ix_(iy + 1, ix)] * (1 - tx) + m[np.ix_(iy + 1, ix + 1)] * tx) * ty)
        else:
            v = np.full((bottom - top, w), float(m.mean()), dtype=np.float32)
        arr = np.array(landscape.crop((0, top, w, bottom)), dtype=np.uint8)
        arr[v >= p65] = C.MEDIUM_GRASS
        arr[v >= p88] = C.GRAVEL_DIRT
        if relief >= R.SNOW_RELIEF_M:
            arr[v >= p95] = C.LIGHT_GRASS
        landscape.paste(Image.fromarray(arr, "RGB"), (0, top))


# ---- running the sections ----------------------------------------------------------------

def sections_left(map_dir: str) -> list[int]:
    man = _manifest(map_dir)
    return [s["index"] for s in man["sections"] if not os.path.exists(_done_path(map_dir, s["index"]))]


def run_sections(map_dir: str, jobs: int = 1, cap_gb: float | None = None,
                 python: str | None = None, should_stop=None, only=None,
                 budget_gb: float | None = None) -> list[dict]:
    """Every section not yet done, up to `jobs` processes at a time. Memory
    is watched per process tree (a venv's python.exe is a launcher running
    the real interpreter as its child):

      * a section whose tree passes `cap_gb` is killed and fails the run;
      * when the sections running together pass `budget_gb`, the one started
        last is stopped and drawn again later, and from then on one job fewer
        runs at a time (a section alone is held only to `cap_gb`), so the
        stage stays under its budget without failing on a dense section.

    A section that is done is kept (resume); one stopped before it was done
    has no done file and is drawn whole again."""
    from .memwatch import kill_tree, tree_working_set

    knox_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    python = python or sys.executable
    todo = [i for i in sections_left(map_dir) if only is None or i in only]
    jobs = max(1, min(int(jobs or 1), 6))
    limit = jobs
    cap = int(cap_gb * 2**30) if cap_gb else None
    budget = int(budget_gb * 2**30) if budget_gb else None
    running: dict = {}
    failed = []
    peaks: dict = {}
    now: dict = {}
    started: dict = {}
    stopped = 0
    logs_dir = os.path.join(map_dir, PLAN, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    _log(f"{len(todo)} sections to draw, {jobs} at a time"
         + (f", cap {cap_gb:g} GB each" if cap else "")
         + (f", {budget_gb:g} GB together" if budget else ""))
    while todo or running:
        if should_stop and should_stop():
            for proc, _fh in running.values():
                kill_tree(proc.pid)
            import knoxstop
            raise knoxstop.Stopped("the sections")
        while todo and len(running) < limit:
            i = todo.pop(0)
            fh = open(os.path.join(logs_dir, f"section_{i}.log"), "w", encoding="utf-8")
            env = dict(os.environ)
            env.setdefault("PYTHONHASHSEED", "0")
            proc = subprocess.Popen([python, "-u", "-m", "generator.sectioned", "window",
                                     map_dir, str(i)], cwd=knox_root, stdout=fh,
                                    stderr=subprocess.STDOUT, env=env)
            running[i] = (proc, fh)
            peaks.setdefault(i, 0)
            started[i] = time.time()
        for i, (proc, fh) in list(running.items()):
            code = proc.poll()
            ws = tree_working_set(proc.pid) if code is None else 0
            now[i] = ws
            peaks[i] = max(peaks[i], ws)
            if cap and ws > cap:
                kill_tree(proc.pid)
                proc.wait()
                fh.close()
                del running[i]
                failed.append((i, f"over the {cap_gb:g} GB cap ({ws / 2**30:.2f} GB); killed"))
                _log(f"section {i} FAILED: {failed[-1][1]}")
                continue
            if code is None:
                continue
            fh.close()
            del running[i]
            if code != 0 or not os.path.exists(_done_path(map_dir, i)):
                failed.append((i, f"exit {code}; see {os.path.join(logs_dir, f'section_{i}.log')}"))
                _log(f"section {i} FAILED: {failed[-1][1]}")
            else:
                try:
                    with open(_done_path(map_dir, i), encoding="utf-8") as dfh:
                        own = json.load(dfh).get("peak_bytes", 0)
                except (OSError, ValueError):
                    own = 0
                _log(f"section {i} done, watched tree peak {peaks[i] / 2**30:.2f} GB "
                     f"(its own peak {own / 2**30:.2f} GB)")
        if budget and len(running) > 1:
            total = sum(now.get(i, 0) for i in running)
            if total > budget:
                newest = max(running, key=lambda k: started[k])
                proc, fh = running.pop(newest)
                kill_tree(proc.pid)
                proc.wait()
                fh.close()
                todo.insert(0, newest)
                limit = max(1, len(running))
                stopped += 1
                _log(f"sections together {total / 2**30:.2f} GB, over {budget_gb:g} GB: "
                     f"section {newest} stopped, to be drawn again; {limit} at a time from now")
        time.sleep(0.5)
    if stopped:
        _log(f"{stopped} sections stopped for memory and drawn again")
    if failed:
        raise RuntimeError("sections failed: " + "; ".join(f"{i}: {why}" for i, why in failed))
    return [json.load(open(_done_path(map_dir, s["index"]), encoding="utf-8"))
            for s in _manifest(map_dir)["sections"]]


# ---- finalize --------------------------------------------------------------------------

def finalize(map_dir: str) -> dict:
    """Preview, structures.json and <map>_info.json (last) once every section is done."""
    from knoxbuild import bitmaps

    from . import renderer as R
    from .rendering import windowed as WD

    t0 = time.time()
    man = _manifest(map_dir)
    left = sections_left(map_dir)
    if left:
        raise RuntimeError(f"sections not drawn yet: {left}")
    name = man["map_name"]
    j = os.path.join
    with open(j(map_dir, PLAN, "global.pkl"), "rb") as fh:
        glob = pickle.load(fh)
    tiles = dict(glob["tiles"])
    results = []
    for sec in man["sections"]:
        with open(_done_path(map_dir, sec["index"]), encoding="utf-8") as fh:
            res = json.load(fh)
        results.append(res)
        for x, y, z, layer, t in res["tiles"]:
            tiles[(x, y, z, layer)] = t
    knoxfiles.write(j(map_dir, f"{name}_structures.json"),
                    {"bridges": man["structures"]["bridges"],
                     "monuments": man["structures"]["monuments"],
                     "tiles": [[x, y, z, layer, t] for (x, y, z, layer), t in sorted(tiles.items())]})
    W_, H_ = man["width"], man["height"]
    # The preview is the generator's picture, as render draws it: read from
    # the untouched copies the sections write, since the build later draws
    # paths and drives into <map>.bmp and _veg.bmp, and a finalize after some
    # sections were drawn again would otherwise mix the two.
    land_path = j(map_dir, f"{name}_ground_base.bmp")
    veg_path = j(map_dir, f"{name}_veg_base.bmp")
    if not (os.path.exists(land_path) and os.path.exists(veg_path)):
        land_path, veg_path = j(map_dir, f"{name}.bmp"), j(map_dir, f"{name}_veg.bmp")
    climate = man.get("climate")

    def strips():
        step = 512
        for top in range(0, H_, step):
            bottom = min(H_, top + step)
            a, b = max(0, top - 2), min(H_, bottom + 2)
            land = bitmaps.read_rgb_rows(land_path, a, b)
            veg = bitmaps.read_rgb_rows(veg_path, a, b)
            arr = WD.preview_strip(land, veg)[top - a:top - a + (bottom - top)]
            if climate:
                im = Image.fromarray(np.ascontiguousarray(arr), "RGB")
                try:
                    R._paint_climate(im, climate, man.get("winter_look", "auto"))
                except Exception:        # noqa: BLE001 - optional, as in render
                    pass
                arr = np.asarray(im)
            yield arr

    write_png(j(map_dir, f"{name}_preview.png"), W_, H_, strips())
    info = dict(man["info"])
    info["sections"] = {"count": len(man["sections"]), "margin": man["margin"],
                        "grid": man["grid"], "tiles": man["tiles"],
                        "peak_bytes": max(r.get("peak_bytes", 0) for r in results)}
    knoxfiles.write(j(map_dir, f"{name}_info.json"), info, indent=2)
    _log(f"finalized in {time.time() - t0:.0f}s")
    return info


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "window" and len(argv) == 3:
        render_window(os.path.abspath(argv[1]), int(argv[2]))
        return 0
    if cmd == "run" and len(argv) >= 2:
        jobs = int(os.environ.get("KNOXMAP_SECTION_JOBS") or 1)
        cap = float(os.environ.get("KNOXMAP_SECTION_CAP_GB") or 0) or None
        budget = float(os.environ.get("KNOXMAP_SECTION_BUDGET_GB") or 0) or None
        for a in argv[2:]:
            if a.startswith("--jobs="):
                jobs = int(a.split("=", 1)[1])
            elif a.startswith("--cap-gb="):
                cap = float(a.split("=", 1)[1]) or None
            elif a.startswith("--budget-gb="):
                budget = float(a.split("=", 1)[1]) or None
        run_sections(os.path.abspath(argv[1]), jobs=jobs, cap_gb=cap, budget_gb=budget)
        return 0
    if cmd == "finalize" and len(argv) == 2:
        finalize(os.path.abspath(argv[1]))
        return 0
    if cmd == "left" and len(argv) == 2:
        print(json.dumps(sections_left(os.path.abspath(argv[1]))))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
