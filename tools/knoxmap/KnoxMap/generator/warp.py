"""The Springfield metro warp inside KnoxMap (docs/METRO_REBUILD.md, step 1).

Settings key "metro_warp" names a metro_region.json (tools/metro_region.json,
made by tools/make_metro_region.py). With it, generate draws one continuous
region in one frame:

  * AnchoredProjector: to_px = forward(city_px) - region origin, to_latlon is
    its inverse. city_px is the city's own Projector (the same UTM, the same
    1.3131578 degree turn), so inside the city canvas every lat/lon lands on
    exactly the tile it always did, shifted by a whole number of tiles.
  * The warp (tools/metro_warp.py, formula "discs") is the identity on the
    canvas and on all ground off the towns' zones; each town is a half-size
    disc round its real centre with a radial band back to the identity.
  * prepare_features: roads, rails, water and areas are densified to a vertex
    every 20 m or less on every segment that reaches a town's zone, so they
    stay connected through the bands; buildings whose centroid is in a zone
    move by their centroid only and keep their shape at clip(smallest
    singular value of J at the centroid, 0.7, 1.0), grown to a 9 m short
    side, overlaps dropped largest first (tools/make_satellites.py's rules).
    A building is given the lat/lon pre-image of where it should be drawn,
    so every later to_px (the renderer, knoxbuild) draws it right; buildings
    on the canvas edge or a zone's edge keep their exact footprint.
  * raster sampling through the inverse warp, so WorldCover and 3DEP lie
    under the roads they belong to.

Without the setting none of this is imported and KnoxMap is unchanged.
tools/metro_warp.py (pure Python + numpy) holds the warp itself; it is found
beside the metro_region.json it is given.
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

DENSIFY_M = 20.0         # vertex spacing near the towns' zones, real metres (tiles)
MIN_BUILDING_SCALE = 0.7
MAX_BUILDING_SCALE = 1.0  # a moved building is never drawn larger than it is
NEAR_ZONE_M = 200.0      # buildings this near a zone stand in the way of moved ones
MIN_BUILDING_M = 9.0     # make_satellites.MIN_BUILDING_M
SLIVER_M = 1.0           # make_satellites.SLIVER_M
MIN_AREA_M2 = 20.0       # make_satellites._drop_overlaps
OVERLAP_STEP = 16.0      # make_satellites._drop_overlaps bucket size
KNOX_CELL = 300
RASTER_STEP = 16         # output tiles between exact warp samples for rasters


# ---- loading ----------------------------------------------------------------------------

_MODULES: dict[str, object] = {}


def warp_module(region_path: str | os.PathLike):
    """tools/metro_warp.py from beside metro_region.json, imported once."""
    path = Path(region_path).resolve()
    src = path.parent / "metro_warp.py"
    key = str(src)
    if key not in _MODULES:
        if not src.is_file():
            raise FileNotFoundError(f"metro_warp.py not found beside {path}")
        spec = importlib.util.spec_from_file_location("metro_warp", src)
        mod = importlib.util.module_from_spec(spec)
        sys.modules.setdefault("metro_warp", mod)
        spec.loader.exec_module(mod)
        _MODULES[key] = mod
    return _MODULES[key]


def load_region(region_path: str | os.PathLike):
    return warp_module(region_path).load(region_path)


def setting_path(settings=None, raw: dict | None = None) -> str:
    """The metro_warp setting, from the Settings object or the raw request."""
    value = getattr(settings, "metro_warp", "") if settings is not None else ""
    if not value and isinstance(raw, dict):
        value = raw.get("metro_warp") or ""
    return str(value or "").strip()


# ---- the projector ------------------------------------------------------------------------

class AnchoredProjector:
    """A Projector for the whole metro region.

    Pixel (0, 0) is world tile region_world[0..1]; the canvas is the region
    rounded up to whole 300-tile KnoxMap cells (metro_region.json
    knoxmap_canvas). The city canvas sits at (ox, oy) = city world corner -
    region corner, and inside it to_px is the city Projector's own to_px plus
    (ox, oy): the same floating-point operations, then one exact shift.
    """

    def __init__(self, base, region, region_path: str = ""):
        self.base = base
        self.region = region
        self.region_path = str(region_path)
        X0, Y0, X1, Y1 = region.region_world
        wx, wy = region.world_offset
        self.origin_world = (X0, Y0)
        self.ox = float(wx - X0)
        self.oy = float(wy - Y0)
        canvas = region.data.get("knoxmap_canvas") or [
            int(math.ceil((X1 - X0) / KNOX_CELL) * KNOX_CELL),
            int(math.ceil((Y1 - Y0) / KNOX_CELL) * KNOX_CELL)]
        self.width = int(canvas[0])
        self.height = int(canvas[1])
        self.meters_per_tile = base.meters_per_tile
        self.rotation = base.rotation
        self.min_x_m = base.min_x_m
        self.min_y_m = base.min_y_m
        self._transformer = base._transformer
        self.cw, self.ch = float(base.width), float(base.height)
        self.south, self.west, self.north, self.east = self.real_bbox()

    @classmethod
    def build(cls, region_path: str | os.PathLike, meters_per_tile: float = 1.0,
              rotation: float | None = None):
        from .rendering.projection import Projector

        region = load_region(region_path)
        s, w, n, e = region.city.bbox
        rot = region.city.rotation if rotation is None else float(rotation)
        base = Projector.build(s, w, n, e, meters_per_tile, rot)
        if (base.width, base.height) != (int(region.canvas[2]), int(region.canvas[3])):
            raise ValueError(f"the city projector is {base.width}x{base.height}, the region's "
                             f"canvas {region.canvas[2]:g}x{region.canvas[3]:g}")
        return cls(base, region, str(region_path))

    # -- the Projector interface --------------------------------------------------------

    def to_px(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = self.base.to_px(lat, lon)
        if not (0.0 <= x <= self.cw and 0.0 <= y <= self.ch):
            x, y = self.region.forward_scalar(x, y)
        return x + self.ox, y + self.oy

    def to_latlon(self, px: float, py: float) -> tuple[float, float]:
        x, y = px - self.ox, py - self.oy
        if not (0.0 <= x <= self.cw and 0.0 <= y <= self.ch):
            x, y = self.region.inverse_scalar(x, y)
        return self.base.to_latlon(x, y)

    def cell_grid(self) -> tuple[int, int]:
        return self.width // KNOX_CELL, self.height // KNOX_CELL

    def latlon_bbox(self) -> tuple[float, float, float, float]:
        return self.south, self.west, self.north, self.east

    # -- vectorised helpers (numpy; metro_warp's own UTM, equal to the base's to 1e-8) ----

    def canvas_px(self, lats, lons):
        """Real (unwarped) city-canvas tiles for many points."""
        return self.region.city_px(np.asarray(lats, dtype="float64"),
                                   np.asarray(lons, dtype="float64"))

    def map_to_real(self, px, py):
        """Output pixels -> real city-canvas tiles, many at once."""
        return self.region.inverse(np.asarray(px, dtype="float64") - self.ox,
                                   np.asarray(py, dtype="float64") - self.oy)

    def real_bbox(self, pad_deg: float = 0.01) -> tuple[float, float, float, float]:
        """(S, W, N, E) of the real ground that maps onto the canvas, padded."""
        n = 64
        xs = np.concatenate([np.linspace(0, self.width, n), np.full(n, self.width),
                             np.linspace(0, self.width, n), np.zeros(n)])
        ys = np.concatenate([np.zeros(n), np.linspace(0, self.height, n),
                             np.full(n, self.height), np.linspace(0, self.height, n)])
        rx, ry = self.map_to_real(xs, ys)
        lat, lon = self.region.city_latlon(rx, ry)
        return (round(float(lat.min()) - pad_deg, 6), round(float(lon.min()) - pad_deg, 6),
                round(float(lat.max()) + pad_deg, 6), round(float(lon.max()) + pad_deg, 6))

    def info(self) -> dict:
        """What _info.json carries so knoxbuild can rebuild this projector."""
        X0, Y0, X1, Y1 = self.region.region_world
        return {"metro_warp": self.region_path,
                "region_world": [X0, Y0, X1, Y1],
                "region_cells": list(self.region.region_cells),
                "origin_world": list(self.origin_world),
                "city_bbox": list(self.region.city.bbox),
                "city_offset_px": [self.ox, self.oy]}


def projector_for_info(info: dict, settings=None):
    """The projector a generated map was drawn with: anchored when its
    _info.json (or the settings) name a metro_warp, else the plain Projector.
    knoxbuild/build.py should build its projector through this."""
    from .rendering.projection import Projector

    path = (info or {}).get("metro_warp") or setting_path(settings)
    if path and not os.path.isfile(path):
        # The map was generated in a folder since moved (the metro worktree,
        # folded into the main checkout 2026-11-21): the region the build is
        # given now is the same file in its new place.
        path = setting_path(settings) or path
    if path:
        proj = AnchoredProjector.build(path, info.get("meters_per_tile", 1.0),
                                       info.get("rotation"))
        return proj
    b = info["bbox"]
    return Projector.build(b["south"], b["west"], b["north"], b["east"],
                           info["meters_per_tile"], info.get("rotation") or 0.0)


# ---- features ---------------------------------------------------------------------------------

def _is_pair(v) -> bool:
    return (isinstance(v, (list, tuple)) and len(v) >= 2
            and isinstance(v[0], (int, float)) and not isinstance(v[0], bool))


def _rings(feat) -> list[list]:
    """Each ring or line of a way or relation, as the (lat, lon) lists it holds."""
    if feat.kind == "relation":
        if feat.role_geoms:
            return [ring for _role, ring in feat.role_geoms]
        return [ring for ring in feat.geometry if ring and not _is_pair(ring)]
    if feat.geometry and _is_pair(feat.geometry[0]):
        return [feat.geometry]
    return []


def _with_rings(feat, rings: list[list]):
    """A copy of the feature with its rings replaced (same order as _rings)."""
    if feat.kind == "relation":
        if feat.role_geoms:
            role_geoms = [(role, ring) for (role, _old), ring in zip(feat.role_geoms, rings)]
            return dataclasses.replace(feat, geometry=[r for _ro, r in role_geoms],
                                       role_geoms=role_geoms)
        return dataclasses.replace(feat, geometry=list(rings))
    return dataclasses.replace(feat, geometry=rings[0])


def segments_near_zones(region, x0, y0, x1, y1, pad: float = 0.0):
    """True for each segment (x0, y0)-(x1, y1) (real canvas tiles) that comes
    within pad tiles of a town's zone."""
    near = np.zeros(np.shape(x0), dtype=bool)
    dx, dy = x1 - x0, y1 - y0
    len2 = dx * dx + dy * dy
    for town in getattr(region, "zones", ()):
        cx, cy = town.centre
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(len2 > 0, ((cx - x0) * dx + (cy - y0) * dy) / len2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        near |= np.hypot(x0 + t * dx - cx, y0 + t * dy - cy) < town.Z + pad
    return near


def zone_depth(region, x, y):
    """For points (real canvas tiles): how far inside the nearest zone they
    are (Z - r; > 0 inside a zone), -inf with no zones."""
    out = np.full(np.shape(x), -np.inf)
    for town in getattr(region, "zones", ()):
        out = np.maximum(out, town.Z - np.hypot(x - town.centre[0], y - town.centre[1]))
    return out


def building_scale(region, x, y):
    """clip(smallest singular value of J, 0.7, 1.0) at real positions: how a
    moved building is drawn, never larger than it really is."""
    smin, _smax = region.sigma(np.asarray(x, dtype="float64"), np.asarray(y, dtype="float64"))
    return np.clip(smin, MIN_BUILDING_SCALE, MAX_BUILDING_SCALE)


def densify_features(feats: list, proj: AnchoredProjector) -> tuple[list, int]:
    """Vertices every DENSIFY_M or less on every segment that reaches a town's
    zone (linear in lat/lon; 20 m is far below where that bends). Off the
    zones the warp is the identity, so a straight segment stays straight."""
    flat_lat, flat_lon, sizes = [], [], []
    for f in feats:
        for ring in _rings(f):
            sizes.append(len(ring))
            for la, lo in ring:
                flat_lat.append(la)
                flat_lon.append(lo)
    if not flat_lat:
        return feats, 0
    lat = np.asarray(flat_lat, dtype="float64")
    lon = np.asarray(flat_lon, dtype="float64")
    x, y = proj.canvas_px(lat, lon)
    seg_len = np.hypot(np.diff(x), np.diff(y))
    starts = np.cumsum([0] + sizes[:-1])
    same_ring = np.ones(lat.size - 1, dtype=bool)
    ends = starts + np.asarray(sizes) - 1
    same_ring[ends[ends < lat.size - 1]] = False
    need = same_ring & (seg_len > DENSIFY_M) & segments_near_zones(
        proj.region, x[:-1], y[:-1], x[1:], y[1:])
    added = np.where(need, np.ceil(seg_len / DENSIFY_M).astype(np.int64) - 1, 0)
    if not added.any():
        return feats, 0
    out, ring_i, total = [], 0, 0
    for f in feats:
        rings = _rings(f)
        if not rings:
            out.append(f)
            continue
        new_rings, changed = [], False
        for ring in rings:
            s0 = starts[ring_i]
            n = sizes[ring_i]
            ring_i += 1
            extra = added[s0:s0 + n - 1] if n > 1 else np.zeros(0, dtype=np.int64)
            if not extra.any():
                new_rings.append(ring)
                continue
            changed = True
            pts = []
            for j in range(n - 1):
                a, b = ring[j], ring[j + 1]
                pts.append(a)
                m = int(extra[j])
                for q in range(1, m + 1):
                    t = q / (m + 1)
                    pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                total += m
            pts.append(ring[-1])
            new_rings.append(pts)
        out.append(_with_rings(f, new_rings) if changed else f)
    return out, total


def _grow(ring_xy: np.ndarray) -> np.ndarray | None:
    """make_satellites.expand_ring in tiles: grow about the bounding-box middle
    until the short side is MIN_BUILDING_M; None for a sliver."""
    minx, miny = ring_xy.min(axis=0)
    maxx, maxy = ring_xy.max(axis=0)
    short = min(maxx - minx, maxy - miny)
    if short < SLIVER_M or short == 0:
        return None
    if short >= MIN_BUILDING_M:
        return ring_xy
    factor = MIN_BUILDING_M / short
    c = np.array([(minx + maxx) / 2, (miny + maxy) / 2])
    return c + (ring_xy - c) * factor


def move_buildings(feats: list, proj: AnchoredProjector) -> tuple[list, dict]:
    """Buildings in the towns' zones, moved by centroid (see the module text).

    A building with no vertex in a zone is on identity ground and comes back
    as it is. A building whose centroid is in the canvas, or outside every
    zone, keeps its footprint exactly: its vertices are untouched except
    those in a zone, which are given the pre-image of where they already
    were, so the warp does not squash the part that hangs into the zone. A
    building whose centroid is in a zone is moved; one that would then reach
    into the canvas is dropped. Returns a list aligned with `feats`, None
    where a building was dropped."""
    from shapely.geometry import Polygon
    from shapely.strtree import STRtree

    region = proj.region
    cw, ch = proj.cw, proj.ch
    stats = {"buildings": len(feats), "in_canvas": 0, "off_zones": 0, "edge_kept": 0,
             "moved": 0, "slivers": 0, "into_canvas": 0, "overlaps": 0, "small": 0}
    work = []                                     # (index, feat, rings, xy per ring)
    all_lat, all_lon, sizes = [], [], []
    for i, f in enumerate(feats):
        rings = _rings(f)
        if not rings:
            continue
        work.append((i, f, rings))
        for ring in rings:
            sizes.append(len(ring))
            all_lat += [p[0] for p in ring]
            all_lon += [p[1] for p in ring]
    if not work:
        return feats, stats
    x, y = proj.canvas_px(np.asarray(all_lat), np.asarray(all_lon))
    depth = zone_depth(region, x, y)            # > 0: in a zone
    pos = 0
    keep_same, plans = {}, []        # plans: (i, f, rings, [xy...], kind)
    obstacles = []                   # buildings off the zones but near one (real = map)
    for i, f, rings in work:
        p0 = pos
        xys = []
        for ring in rings:
            n = len(ring)
            xys.append(np.column_stack([x[pos:pos + n], y[pos:pos + n]]))
            pos += n
        allxy = np.vstack(xys)
        inside = ((allxy[:, 0] >= 0) & (allxy[:, 0] <= cw)
                  & (allxy[:, 1] >= 0) & (allxy[:, 1] <= ch))
        if inside.all():
            stats["in_canvas"] += 1
            keep_same[i] = f
            continue
        d = depth[p0:pos]
        if not (d > 0).any():
            stats["off_zones"] += 1
            keep_same[i] = f
            if d.max() > -NEAR_ZONE_M and len(xys[0]) >= 3:
                obstacles.append(xys[0])
            continue
        outer = Polygon(xys[0]) if len(xys[0]) >= 3 else None
        if outer is None or outer.is_empty:
            keep_same[i] = f
            continue
        if not outer.is_valid:
            outer = outer.buffer(0)
        c = outer.centroid if not outer.is_empty else None
        if c is None or c.is_empty:
            keep_same[i] = f
            continue
        cx, cy = float(c.x), float(c.y)
        in_zone = float(zone_depth(region, np.array([cx]), np.array([cy]))[0]) > 0
        if (0 <= cx <= cw and 0 <= cy <= ch) or not in_zone:
            plans.append((i, f, rings, xys, "edge", (cx, cy)))
        else:
            plans.append((i, f, rings, xys, "move", (cx, cy)))
    moving = [p for p in plans if p[4] == "move"]
    if moving:
        cxy = np.array([p[5] for p in moving])
        fx, fy = region.forward(cxy[:, 0], cxy[:, 1])
        sc = building_scale(region, cxy[:, 0], cxy[:, 1])
    targets = {}                     # i -> list of target rings (map tiles, canvas origin)
    for p in plans:
        if p[4] == "edge":
            targets[p[0]] = p[3]
    for j, p in enumerate(moving):
        i, f, rings, xys, _kind, (cx, cy) = p
        c0 = np.array([cx, cy])
        c1 = np.array([fx[j], fy[j]])
        new = [c1 + (xy - c0) * sc[j] for xy in xys]
        grown = _grow(new[0])
        if grown is None:
            stats["slivers"] += 1
            continue
        if grown is not new[0]:
            # Grow every ring with the outer ring's factor, about the same point.
            minx, miny = new[0].min(axis=0)
            maxx, maxy = new[0].max(axis=0)
            mid = np.array([(minx + maxx) / 2, (miny + maxy) / 2])
            factor = MIN_BUILDING_M / min(maxx - minx, maxy - miny)
            new = [mid + (xy - mid) * factor for xy in new]
        allxy = np.vstack(new)
        if (((allxy[:, 0] >= 0) & (allxy[:, 0] <= cw)
             & (allxy[:, 1] >= 0) & (allxy[:, 1] <= ch)).any()):
            stats["into_canvas"] += 1       # would reach into the city: dropped
            continue
        targets[i] = new
    # Overlaps, largest first, against the kept edge buildings (make_satellites).
    edge_polys = []
    for ring_xy in [p[3][0] for p in plans if p[4] == "edge"] + obstacles:
        if len(ring_xy) < 3:
            continue
        poly = Polygon(ring_xy)
        poly = poly if poly.is_valid else poly.buffer(0)
        if not poly.is_empty:
            edge_polys.append(poly)
    ranked = []
    for p in moving:
        i = p[0]
        if i not in targets:
            continue
        poly = Polygon(targets[i][0])
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty or poly.area < MIN_AREA_M2:
            stats["small"] += 1
            targets.pop(i)
            continue
        ranked.append((poly.area, i, poly))
    ranked.sort(key=lambda r: -r[0])
    fixed = STRtree(edge_polys) if edge_polys else None
    kept_geom: list = []
    buckets: dict[tuple[int, int], list[int]] = {}

    def cells_for(poly):
        minx, miny, maxx, maxy = poly.bounds
        for ix in range(int(math.floor(minx / OVERLAP_STEP)), int(math.floor(maxx / OVERLAP_STEP)) + 1):
            for iy in range(int(math.floor(miny / OVERLAP_STEP)), int(math.floor(maxy / OVERLAP_STEP)) + 1):
                yield ix, iy

    for _area, i, poly in ranked:
        hit = False
        if fixed is not None:
            for k in fixed.query(poly):
                if edge_polys[int(k)].intersects(poly):
                    hit = True
                    break
        if not hit:
            seen = set()
            for key in cells_for(poly):
                for idx in buckets.get(key, ()):
                    if idx in seen:
                        continue
                    seen.add(idx)
                    if kept_geom[idx].intersects(poly):
                        hit = True
                        break
                if hit:
                    break
        if hit:
            stats["overlaps"] += 1
            targets.pop(i)
            continue
        idx = len(kept_geom)
        kept_geom.append(poly)
        for key in cells_for(poly):
            buckets.setdefault(key, []).append(idx)
    # Every target vertex the warp moves (outside the canvas, in a zone) becomes
    # its lat/lon pre-image; a moved building's vertices all do.
    flat = []
    for i, rings_xy in targets.items():
        for xy in rings_xy:
            flat.append(xy)
    new_feats: dict[int, object] = {}
    if flat:
        allxy = np.vstack(flat)
        out_mask = (~((allxy[:, 0] >= 0) & (allxy[:, 0] <= cw)
                      & (allxy[:, 1] >= 0) & (allxy[:, 1] <= ch))
                    & (zone_depth(region, allxy[:, 0], allxy[:, 1]) > 0))
        rx, ry = allxy[:, 0].copy(), allxy[:, 1].copy()
        if out_mask.any():
            ix, iy = region.inverse(allxy[out_mask, 0], allxy[out_mask, 1])
            rx[out_mask], ry[out_mask] = ix, iy
        lat, lon = region.city_latlon(rx, ry)
        pos = 0
        moving_ids = {p[0] for p in moving}
        for i, rings_xy in targets.items():
            f = feats[i]
            old_rings = _rings(f)
            new_rings = []
            for r, xy in enumerate(rings_xy):
                n = len(xy)
                ring = []
                for q in range(n):
                    if not out_mask[pos + q] and i not in moving_ids:
                        ring.append(old_rings[r][q])        # not warped: untouched
                    else:
                        ring.append((float(lat[pos + q]), float(lon[pos + q])))
                pos += n
                if old_rings[r] and old_rings[r][0] == old_rings[r][-1]:
                    ring[-1] = ring[0]                      # closed stays closed
                new_rings.append(ring)
            new_feats[i] = _with_rings(f, new_rings)
            if i in moving_ids:
                stats["moved"] += 1
            else:
                stats["edge_kept"] += 1
    # Aligned with the input; None where a building was dropped.
    out = []
    for i, f in enumerate(feats):
        if i in new_feats:
            out.append(new_feats[i])
        elif i in keep_same or not _rings(f):
            out.append(f)
        else:
            out.append(None)
    return out, stats


def prepare_features(features: list, proj: AnchoredProjector, log=None) -> tuple[list, dict]:
    """Every feature ready for the anchored projector (see the module text)."""
    from .osm import classify
    from .rendering.geometry import _is_polygon

    buildings, others, order = [], [], []
    for f in features:
        if f.kind == "node":
            order.append(("n", f))
            continue
        try:
            cat = classify(f.tags, _is_polygon(f))
        except Exception:                       # noqa: BLE001 - odd geometry: as a line
            cat = None
        if cat == "building":
            order.append(("b", len(buildings)))
            buildings.append(f)
        else:
            order.append(("o", len(others)))
            others.append(f)
    others2, added = densify_features(others, proj)
    moved, stats = move_buildings(buildings, proj)
    out = []
    for kind, ref in order:
        if kind == "n":
            out.append(ref)
        elif kind == "o":
            out.append(others2[ref])
        elif moved[ref] is not None:
            out.append(moved[ref])
    stats.update({"features_in": len(features), "features_out": len(out),
                  "densify_points_added": int(added), "lines_and_areas": len(others)})
    if log:
        log(f"metro warp: {stats['moved']} buildings moved, {stats['edge_kept']} on the "
            f"canvas or a zone's edge kept whole, {stats['off_zones']} off the zones as they "
            f"are, {stats['overlaps']} overlaps, {stats['slivers']} "
            f"slivers, {stats['small']} small, {stats['into_canvas']} reaching into the "
            f"city dropped; {added} points added to {len(others)} lines and areas")
    return out, stats


# ---- rasters --------------------------------------------------------------------------------

def _lattice(proj: AnchoredProjector, step: int):
    """Real canvas positions at every `step` tiles of the output canvas (exact
    inverse warp); pixel i covers [i, i+1)."""
    gx = np.arange(0, proj.width + step, step, dtype="float64")
    gy = np.arange(0, proj.height + step, step, dtype="float64")
    mx, my = np.meshgrid(gx, gy)
    rx, ry = proj.map_to_real(mx.ravel(), my.ravel())
    return gx, gy, rx.reshape(mx.shape), ry.reshape(my.shape), float(step)


def _latlon_at(proj: AnchoredProjector, lattice, ys, xs):
    """lat/lon at output positions ys (rows) x xs (columns): bilinear between
    lattice samples, and exact (no warp) inside the city canvas."""
    gx, gy, rx, ry, step = lattice
    fy = ys / step
    fx = xs / step
    iy = np.clip(np.floor(fy).astype(int), 0, len(gy) - 2)
    ix = np.clip(np.floor(fx).astype(int), 0, len(gx) - 2)
    ty = (fy - iy)[:, None]
    tx = (fx - ix)[None, :]

    def lerp(g):
        a, b = g[iy][:, ix], g[iy][:, ix + 1]
        c, d = g[iy + 1][:, ix], g[iy + 1][:, ix + 1]
        return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty

    bx, by = lerp(rx), lerp(ry)
    cx = np.broadcast_to((xs - proj.ox)[None, :], bx.shape)
    cy = np.broadcast_to((ys - proj.oy)[:, None], by.shape)
    inside = (cx >= 0) & (cx <= proj.cw) & (cy >= 0) & (cy <= proj.ch)
    return proj.region.city_latlon(np.where(inside, cx, bx), np.where(inside, cy, by))


def sample_grid(grid, grid_bbox, proj: AnchoredProjector, out_w: int, out_h: int,
                nearest: bool = True, band: int = 256, step: int = RASTER_STEP):
    """Resample a lat/lon-aligned grid (row 0 north, as rasterio reads a window
    over (S, W, N, E)) onto an out_w x out_h picture of the whole output
    canvas, through the inverse warp. Nearest for classes, bilinear for values."""
    s, w, n, e = grid_bbox
    grid = np.asarray(grid)
    gh, gw = grid.shape
    lattice = _lattice(proj, step)
    sx, sy = proj.width / out_w, proj.height / out_h
    xs = (np.arange(out_w) + 0.5) * sx
    out = np.zeros((out_h, out_w), dtype=grid.dtype if nearest else "float32")
    g = grid if nearest else grid.astype("float32")
    for r0 in range(0, out_h, band):
        r1 = min(out_h, r0 + band)
        ys = (np.arange(r0, r1) + 0.5) * sy
        lat, lon = _latlon_at(proj, lattice, ys, xs)
        fr = (n - lat) / (n - s) * gh - 0.5
        fc = (lon - w) / (e - w) * gw - 0.5
        if nearest:
            r = np.clip(np.rint(fr).astype(int), 0, gh - 1)
            c = np.clip(np.rint(fc).astype(int), 0, gw - 1)
            out[r0:r1] = g[r, c]
        else:
            r = np.clip(np.floor(fr).astype(int), 0, gh - 2)
            c = np.clip(np.floor(fc).astype(int), 0, gw - 2)
            tr = np.clip(fr - r, 0, 1)
            tc = np.clip(fc - c, 0, 1)
            out[r0:r1] = ((g[r, c] * (1 - tc) + g[r, c + 1] * tc) * (1 - tr)
                          + (g[r + 1, c] * (1 - tc) + g[r + 1, c + 1] * tc) * tr)
    return out


def warped_landcover(base_for, real_box, proj: AnchoredProjector, metres_per_sample: float = 10.0):
    """landcover_for(width, height) for the anchored canvas: WorldCover read once
    over the real box at ~10 m, then sampled through the inverse warp."""
    if base_for is None:
        return None
    s, w, n, e = real_box
    lat_m = 111320.0
    lon_m = 111320.0 * math.cos(math.radians((s + n) / 2))
    gw = max(16, int(math.ceil((e - w) * lon_m / metres_per_sample)))
    gh = max(16, int(math.ceil((n - s) * lat_m / metres_per_sample)))

    def landcover(width: int, height: int):
        grid = np.asarray(base_for(gw, gh))
        return sample_grid(grid, real_box, proj, width, height, nearest=True)
    return landcover


def warped_elevation(metres, real_box, proj: AnchoredProjector, shrink: int = 16):
    """A 3DEP grid over the real box, resampled onto a 1/shrink picture of the
    anchored canvas (the renderer stretches it to the ground)."""
    if metres is None:
        return None
    m = np.asarray(metres, dtype="float32")
    if m.ndim != 2 or m.size == 0:
        return None
    return sample_grid(m, real_box, proj, max(1, proj.width // shrink),
                       max(1, proj.height // shrink), nearest=False)


def summary_json(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
