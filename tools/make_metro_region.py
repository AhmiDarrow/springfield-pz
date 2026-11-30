"""Compute tools/metro_region.json, the Springfield metro warp (docs/METRO_REBUILD.md).

    py -3 -I tools/make_metro_region.py            # build, check, write the json
    py -3 -I tools/make_metro_region.py --check    # check the json as it is
    py -3 -I tools/make_metro_region.py --tune     # the band / core-size trade-off table
    py -3 -I tools/make_metro_region.py --preview  # output/metro/preview_*.png

The warp is tools/metro_warp.py's "discs" formula: the city canvas and all
ground outside the towns' zones are the identity; each town is a half-size
disc round its real centre (radius R), with a band out to R + D (D = band R)
that takes the map back to the identity radially, along the C2 "plateau"
profile in log radius (metro_warp.Profile). The band and the profile's outer
ramp are tuned (tune_profile) as the least band whose profile stays under
TARGET_ANISO / TARGET_SIGMA (ratio / largest singular value), with the inner
ramp RAMP_IN; a radial profile's extremes do not depend on R, so these hold
over all ground. R is the town's 1993 built-up radius (R_CAP), cut down so
the zone keeps CANVAS_GAP tiles off the canvas, ZONE_GAP tiles off every
other zone and off the Fantastic Caverns crop (scale 1.0, identity ground);
two zones that would touch share the room in proportion to their caps. A
wider band therefore means a smaller half-size disc beside the canvas: --tune
prints that trade-off.

The region is the box round the canvas, each town's image out to INCLUDE real
tiles beyond its 1993 built-up radius (or its disc, if larger) and its real
core box, and the Caverns crop, plus PAD tiles; its corner is snapped down to
lot cells. knoxmap_canvas is that box rounded up to whole
300-tile KnoxMap cells (stored explicitly), and region_world / region_cells
then cover the whole KnoxMap canvas in whole lot cells. The region must stay
clear of vanilla Kentucky (cells 0..77 x 0..62), the RV Interior ring
(87..97 x 46..49) and below cell 98.

Every check is a hard assert on a 25-tile grid over the whole region (real
ground and map tiles): det J > 0.15, largest singular value of J <=
TARGET_SIGMA, ratio of singular values <= TARGET_ANISO, forward exactly the
identity on the canvas,
inverse(forward(p)) within 0.01 tile, town images disjoint from each other,
the canvas and Caverns, and zones clear of the canvas and of each other.

Each town's world_box is the whole town as drawn (drawn_boxes): disjoint from
the other towns and the city in tiles and lot cells, holding its disc and inner
band and at least WORLD_BOX_HOLD of the tiles Region.town_index gives it;
Region.town_at_world then goes by the boxes, as tools/lots_target.town_at does.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import metro_warp as mw  # noqa: E402

SATELLITES = ROOT / "bounds" / "satellites.json"
OUT_JSON = HERE / "metro_region.json"
OUT_DIR = ROOT / "output" / "metro"

S_TOWN = 0.5          # town scale (blueprint)
TARGET_ANISO = 1.35   # ratio of singular values, over all ground (also the hard limit)
TARGET_SIGMA = 1.25   # largest singular value, over all ground (also the hard limit)
TUNE_MARGIN = 0.0005  # the profile is tuned this far under both targets
RAMP_IN = 0.1         # profile: inner smoothstep ramp, as a share of the band in log radius
CANVAS_GAP = 100.0    # tiles between a zone and the canvas
ZONE_GAP = 100.0      # tiles between two zones, or a zone and the Caverns crop
INCLUDE = 1500.0      # real tiles round a town's built-up radius that the region must hold
PAD = 512
GRID = 25
WB_STEP = 16           # tiles: grid for the world_box against town_at_world check
WORLD_BOX_HOLD = 0.75  # a world_box must hold this share of the town's drawn tiles
#                        (Willard, round the canvas's NW corner, holds 76%)
DET_MIN = 0.15
SIGMA_MAX = TARGET_SIGMA
ANISO_MAX = TARGET_ANISO
INV_TOL = 0.01
OZARK_SOUTH = 37.0
CAVERNS = (37.28273, -93.36634, 37.29377, -93.35066)  # S, W, N, E

TOWNS = [  # key, name, satellites.json map, town centre (lat, lon), R cap (1993 built-up radius)
    ("nixa", "Nixa", "SgfNixa", (37.0431, -93.2958), 2000.0),
    ("ozark", "Ozark", "SgfOzark", (37.0208, -93.2058), 2000.0),
    ("republic", "Republic", "SgfRepublic", (37.1197, -93.4808), 2000.0),
    ("willard", "Willard", "SgfWillard", (37.3047, -93.4289), 1500.0),
    ("strafford", "Strafford", "SgfStrafford", (37.2692, -93.1175), 1200.0),
    ("rogersville", "Rogersville", "SgfRogersville", (37.1194, -93.0561), 1500.0),
]
KEEP_OUT = [((0, 0), (77, 62), "vanilla Kentucky"), ((87, 46), (97, 49), "RV Interior ring")]
MIN_CELL = 98


def log(msg: str) -> None:
    print(msg, flush=True)


# ---- geometry helpers ------------------------------------------------------------------

def latlon_box_ring(box, n: int = 200):
    s, w, nn, e = box
    t = np.linspace(0.0, 1.0, n, endpoint=False)
    lats = np.concatenate([np.full(n, s), s + (nn - s) * t, np.full(n, nn), nn - (nn - s) * t])
    lons = np.concatenate([w + (e - w) * t, np.full(n, e), e - (e - w) * t, np.full(n, w)])
    return lats, lons


def canvas_box(city: mw.CityFrame, box):
    """Axis-aligned canvas-tile box round a lat/lon box (the map is turned)."""
    x, y = city.to_px(*latlon_box_ring(box))
    return (float(x.min()), float(y.min()), float(x.max()), float(y.max()))


def dist_to_box(p, box) -> float:
    """Distance from point p to an axis-aligned box (0 inside it)."""
    dx = max(box[0] - p[0], 0.0, p[0] - box[2])
    dy = max(box[1] - p[1], 0.0, p[1] - box[3])
    return math.hypot(dx, dy)


def dist_to_canvas_outside(p, W: float, H: float) -> float:
    """Distance from a point outside the canvas to the canvas (0 inside)."""
    return dist_to_box(p, (0.0, 0.0, W, H))


def profile_extremes(scale: float, band: float, profile: dict, n: int = 400001):
    """(max ratio of singular values, max singular value, min singular value)
    of the radial profile over its band, at 1-D resolution n, sampled evenly
    in log radius (scale-free: they do not depend on R)."""
    town = mw.Town({"key": "probe", "scale": scale, "centre_canvas": [0.0, 0.0],
                    "R": 1.0, "D": band}, mw.Profile(profile))
    r = np.exp(np.linspace(0.0, math.log(1.0 + band), n))
    g, dg = town.g(r, deriv=True)
    rad, tan = g + r * dg, g
    hi, lo = np.maximum(rad, tan), np.minimum(rad, tan)
    return float((hi / lo).max()), float(hi.max()), float(lo.min())


def _score(scale, band, profile, ka, ks, n=20001):
    pa, ps, _pl = profile_extremes(scale, band, profile, n)
    return max((pa - 1.0) / (ka - 1.0), (ps - 1.0) / (ks - 1.0))


def _golden(f, lo, hi, iters=60):
    g = (math.sqrt(5.0) - 1.0) / 2.0
    a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(iters):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return (a + b) / 2.0


def fit_ramp_out(band: float, ramp_in: float = RAMP_IN, ka: float = TARGET_ANISO,
                 ks: float = TARGET_SIGMA, scale: float = S_TOWN) -> float:
    """The outer ramp that keeps the profile's extremes lowest (relative to
    the targets) for this band: a coarse scan, then golden section."""
    hi = 0.97 - ramp_in
    grid = np.linspace(0.02, hi, 48)
    f = lambda b: _score(scale, band, {"ramp_in": ramp_in, "ramp_out": float(b)}, ka, ks, 4001)
    k = int(np.argmin([f(b) for b in grid]))
    lo_, hi_ = grid[max(0, k - 1)], grid[min(len(grid) - 1, k + 1)]
    return round(_golden(f, float(lo_), float(hi_)), 4)


def tune_profile(ka: float = TARGET_ANISO, ks: float = TARGET_SIGMA,
                 ramp_in: float = RAMP_IN, scale: float = S_TOWN, margin: float = TUNE_MARGIN):
    """(band, profile dict, extremes): the least band (to 0.001) whose best
    plateau profile stays TUNE_MARGIN under both targets."""
    ka_, ks_ = ka - margin, ks - margin

    def ok(band):
        prof = {"kind": "plateau", "ramp_in": ramp_in, "ramp_out": fit_ramp_out(band, ramp_in, ka, ks, scale)}
        pa, ps, _ = profile_extremes(scale, band, prof)
        return pa <= ka_ and ps <= ks_, prof
    lo, hi = 1.0, 40.0
    if not ok(hi)[0]:
        raise SystemExit(f"no band up to {hi} meets ratio {ka} / largest {ks}")
    while hi - lo > 1e-3:
        mid = (lo + hi) / 2.0
        if ok(mid)[0]:
            hi = mid
        else:
            lo = mid
    band = math.ceil(hi * 1000.0) / 1000.0
    good, prof = ok(band)
    if not good:
        raise SystemExit(f"band {band}: the tuned profile misses the targets")
    return band, prof, profile_extremes(scale, band, prof)


_TUNED: dict = {}


def tuned():
    """tune_profile() for the module's targets, worked out once."""
    if "v" not in _TUNED:
        _TUNED["v"] = tune_profile()
    return _TUNED["v"]


# ---- building the region ---------------------------------------------------------------

def allot_radii(towns: list[dict], W: float, H: float, caverns_box, notes: list[str],
                band: float) -> None:
    """R per town: its cap, cut so the zone (R (1 + band)) keeps clear of the
    canvas and the Caverns crop, then pairs that would touch share the room
    between them in proportion to their caps (a town held smaller by its own
    limit leaves the rest to the other)."""
    f = 1.0 + band
    for t in towns:
        c = t["centre_canvas"]
        lim_canvas = (dist_to_canvas_outside(c, W, H) - CANVAS_GAP) / f
        lim_cav = (dist_to_box(c, caverns_box) - ZONE_GAP) / f
        t["_limit"] = min(lim_canvas, lim_cav)
        t["R"] = min(t["_cap"], t["_limit"])
        if t["R"] < t["_cap"]:
            why = "the canvas" if lim_canvas <= lim_cav else "the Caverns crop"
            notes.append(f"{t['key']}: R {t['R']:.0f} (cap {t['_cap']:.0f}) so its zone keeps "
                         f"{CANVAS_GAP if why == 'the canvas' else ZONE_GAP:.0f} tiles off {why}")
        if t["R"] <= 0:
            raise SystemExit(f"{t['key']}: no room for a zone (centre too near {why})")
    for _ in range(10):
        changed = False
        for i, a in enumerate(towns):
            for b in towns[i + 1:]:
                d = math.dist(a["centre_canvas"], b["centre_canvas"])
                budget = (d - ZONE_GAP) / f              # R_a + R_b may not exceed this
                if a["R"] + b["R"] <= budget + 1e-9:
                    continue
                share_a = budget * a["_cap"] / (a["_cap"] + b["_cap"])
                ra = min(a["R"], share_a)
                rb = min(b["R"], budget - ra)
                ra = min(a["R"], budget - rb)
                notes.append(f"{a['key']} and {b['key']} zones would touch ({d:.0f} tiles between "
                             f"centres): R {a['R']:.0f} -> {ra:.0f}, {b['R']:.0f} -> {rb:.0f}")
                a["R"], b["R"] = ra, rb
                changed = True
        if not changed:
            break


def town_entries(city: mw.CityFrame, notes: list[str], band: float):
    W, H = float(city.width), float(city.height)
    sats = {t["map"]: t for t in json.loads(SATELLITES.read_text(encoding="utf-8"))["towns"]}
    cav_box = canvas_box(city, CAVERNS)
    out = []
    for key, name, mapname, (clat, clon), cap in TOWNS:
        s, w, n, e = sats[mapname]["real_bbox"]
        if key == "ozark":
            s = max(s, OZARK_SOUTH)
        core = (s, w, n, e)
        centre = [float(v) for v in city.to_px(clat, clon)]
        out.append({"key": key, "name": name, "map_name": mapname,
                    "core_latlon": [round(v, 7) for v in core],
                    "core_canvas": [round(v, 3) for v in canvas_box(city, core)],
                    "centre_latlon": [clat, clon],
                    "centre_canvas": [round(v, 3) for v in centre],
                    "scale": S_TOWN, "_cap": cap})
    allot_radii(out, W, H, cav_box, notes, band)
    for t in out:
        t["R"] = math.floor(t["R"])               # whole tiles, rounded inward
        t["D"] = round(band * t["R"], 3)
        t["R_cap"] = t["_cap"]
        cx, cy = t["centre_canvas"]
        t["K_canvas"] = [round(cx - t["R"], 3), round(cy - t["R"], 3),
                         round(cx + t["R"], 3), round(cy + t["R"], 3)]
        for k in ("_cap", "_limit"):
            t.pop(k, None)
    out.append({"key": "caverns", "name": "Fantastic Caverns", "map_name": "SgfCaverns",
                "core_latlon": list(CAVERNS), "core_canvas": [round(v, 3) for v in cav_box],
                "K_canvas": [round(v, 3) for v in cav_box], "scale": 1.0, "fixed": True})
    return out


def make(include: float = INCLUDE):
    notes: list[str] = []
    city = mw.CityFrame()
    if (city.width, city.height) != (21000, 21000):
        raise SystemExit(f"city frame is {city.width}x{city.height}, not 21000x21000")
    band, profile, (pa, ps, pl) = tuned()
    log(f"tuned: band {band} R, profile {profile}: ratio {pa:.4f}, largest {ps:.4f}, "
        f"smallest {pl:.4f}")
    towns = town_entries(city, notes, band)
    data = {
        "warp": mw.FORMULA, "world_offset": list(mw.WORLD_OFFSET),
        "town_scale": S_TOWN, "band": band, "profile": profile,
        "targets": {"aniso_max": TARGET_ANISO, "sigma_max": TARGET_SIGMA,
                    "tune_margin": TUNE_MARGIN},
        "include": include,
        "canvas_gap": CANVAS_GAP, "zone_gap": ZONE_GAP,
        "canvas": [0, 0, city.width, city.height],
        "city_bbox": list(mw.CITY_BBOX), "city_rotation": mw.CITY_ROTATION,
        "towns": towns,
    }
    region = mw.Region(data)
    ox, oy = mw.WORLD_OFFSET
    xs, ys = [0.0, float(city.width)], [0.0, float(city.height)]
    caps = {t["key"]: float(t.get("R_cap", t.get("R", 0.0))) for t in towns}
    for town in region.towns:
        if town.fixed:
            x0, y0, x1, y1 = town.K
        else:
            cx, cy = town.centre
            reach = max(town.R, caps.get(town.key, town.R)) + include
            rho = float(town.map_radius(min(reach, town.Z)))
            x0, y0, x1, y1 = cx - rho, cy - rho, cx + rho, cy + rho
            if town.core_canvas:                   # the town's real core box, as drawn
                bx0, by0, bx1, by1 = town.core_canvas
                ring_x = np.concatenate([np.linspace(bx0, bx1, 200), np.full(200, bx1),
                                         np.linspace(bx1, bx0, 200), np.full(200, bx0)])
                ring_y = np.concatenate([np.full(200, by0), np.linspace(by0, by1, 200),
                                         np.full(200, by1), np.linspace(by1, by0, 200)])
                off = ~region.in_canvas(ring_x, ring_y)
                if off.any():
                    fx, fy = region.forward(ring_x[off], ring_y[off])
                    x0, y0 = min(x0, float(fx.min())), min(y0, float(fy.min()))
                    x1, y1 = max(x1, float(fx.max())), max(y1, float(fy.max()))
        xs += [x0, x1]
        ys += [y0, y1]
    X0 = int(math.floor((min(xs) + ox - PAD) / mw.LOT) * mw.LOT)
    Y0 = int(math.floor((min(ys) + oy - PAD) / mw.LOT) * mw.LOT)
    kw = int(math.ceil((max(xs) + ox + PAD - X0) / 300) * 300)
    kh = int(math.ceil((max(ys) + oy + PAD - Y0) / 300) * 300)
    X1 = X0 + int(math.ceil(kw / mw.LOT)) * mw.LOT
    Y1 = Y0 + int(math.ceil(kh / mw.LOT)) * mw.LOT
    data["region_world"] = [X0, Y0, X1, Y1]
    data["region_cells"] = [X0 // mw.LOT, Y0 // mw.LOT, X1 // mw.LOT, Y1 // mw.LOT]
    data["knoxmap_canvas"] = [kw, kh]
    data["city_world_box"] = [ox, oy, ox + city.width, oy + city.height]
    region = mw.Region(data)
    boxes, stats = drawn_boxes(region, data["city_world_box"], notes)
    for entry, town in zip(towns, region.towns):
        bx0, by0, bx1, by1 = town.image_box()
        entry["disc_world_box"] = [int(math.floor(bx0 + ox)), int(math.floor(by0 + oy)),
                                   int(math.ceil(bx1 + ox)), int(math.ceil(by1 + oy))]
        entry["world_box"] = [int(v) for v in boxes[town.key]]
        entry["world_box_side"] = stats[town.key]["side"]
        if town.zone:
            zx0, zy0, zx1, zy1 = town.zone_box()
            entry["zone_world_box"] = [int(math.floor(zx0 + ox)), int(math.floor(zy0 + oy)),
                                       int(math.ceil(zx1 + ox)), int(math.ceil(zy1 + oy))]
    return data, notes


# ---- each town's world_box: the town as drawn ----------------------------------------------

BOX_COARSE = 32       # tiles: first pass over the whole region
BOX_FINE = 4          # tiles: second pass over each town's coarse box
SIDES = ("west", "north", "east", "south")


def _side_of(X, Y, city_box, side: str):
    """Mask of world tiles on one side of the city canvas (its half-plane)."""
    cx0, cy0, cx1, cy1 = city_box
    return {"west": X < cx0, "north": Y < cy0, "east": X >= cx1, "south": Y >= cy1}[side]


def _clip_side(box, city_box, side: str):
    """Keep a box on one side of the city, its city-facing edge on a lot-cell
    line clear of the city's lot cells (the city starts on a cell line; its
    east and south edges are mid-cell, so the town starts at the next one)."""
    x0, y0, x1, y1 = box
    cx0, cy0, cx1, cy1 = city_box
    L = mw.LOT
    if side == "west":
        x1 = min(x1, (cx0 // L) * L)
    elif side == "north":
        y1 = min(y1, (cy0 // L) * L)
    elif side == "east":
        x0 = max(x0, -(-cx1 // L) * L)
    else:
        y0 = max(y0, -(-cy1 // L) * L)
    return [x0, y0, x1, y1]


def _bbox(X, Y, step: int):
    """Exclusive world-tile box round sample tiles taken every `step` tiles."""
    return [int(X.min()) - (step - 1), int(Y.min()) - (step - 1),
            int(X.max()) + step, int(Y.max()) + step]


def _inside(X, Y, b):
    return (X >= b[0]) & (X < b[2]) & (Y >= b[1]) & (Y < b[3])


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def drawn_boxes(region: mw.Region, city_box, notes: list[str]):
    """({town key: world_box}, {town key: stats}).

    A town's world_box is the bounding box of the world tiles where
    Region.town_at_world returns the town (its disc, its inner band and the
    rest of its real core box, which off the zone is drawn 1:1), sampled
    every BOX_FINE tiles, then
      * kept on one side of the city canvas (the side holding most of the
        town's tiles), its city-facing edge on the first lot-cell line clear
        of the city's cells, so it never overlaps city_world_box or CITY_CELLS;
      * clipped to the region;
      * split from any other town box it overlaps, on a lot-cell line across
        the axis their centres differ most along, where the fewest tiles end
        up in the wrong box (Nixa and Ozark); a fixed crop (Caverns) keeps its
        own box and the town gives way at its edge.
    Fantastic Caverns keeps its crop box. stats counts the town's tiles that
    fall outside its box (cut off at the canvas side, the split or the region)."""
    ox, oy = region.world_offset
    RX0, RY0, RX1, RY1 = region.region_world
    xs = np.arange(RX0, RX1, BOX_COARSE, dtype="float64")
    ys = np.arange(RY0, RY1, BOX_COARSE, dtype="float64")
    gx, gy = np.meshgrid(xs, ys)
    gx, gy = gx.ravel(), gy.ravel()
    lab = region.town_index_at_world(gx, gy)
    boxes, pts, stats = {}, {}, {}
    for i, town in enumerate(region.towns):
        if town.fixed:
            b = town.image_box()
            boxes[town.key] = [int(math.floor(b[0] + ox)), int(math.floor(b[1] + oy)),
                               int(math.ceil(b[2] + ox)), int(math.ceil(b[3] + oy))]
            stats[town.key] = {"side": None}
            continue
        m = lab == i
        if not m.any():
            raise SystemExit(f"{town.key}: town_at_world returns it nowhere in the region")
        cb = _bbox(gx[m], gy[m], BOX_COARSE)
        cb = [max(cb[0] - 2 * BOX_COARSE, RX0), max(cb[1] - 2 * BOX_COARSE, RY0),
              min(cb[2] + 2 * BOX_COARSE, RX1), min(cb[3] + 2 * BOX_COARSE, RY1)]
        fx, fy = np.meshgrid(np.arange(cb[0], cb[2], BOX_FINE, dtype="float64"),
                             np.arange(cb[1], cb[3], BOX_FINE, dtype="float64"))
        fx, fy = fx.ravel(), fy.ravel()
        keep = region.town_index_at_world(fx, fy) == i
        X, Y = fx[keep], fy[keep]
        del fx, fy, keep
        counts = {sd: int(_side_of(X, Y, city_box, sd).sum()) for sd in SIDES}
        side = max(SIDES, key=lambda sd: counts[sd])
        on = _side_of(X, Y, city_box, side)
        b = _clip_side(_bbox(X[on], Y[on], BOX_FINE), city_box, side)
        b = [max(b[0], RX0), max(b[1], RY0), min(b[2], RX1), min(b[3], RY1)]
        boxes[town.key] = b
        pts[town.key] = (X.astype(np.int32), Y.astype(np.int32))
        stats[town.key] = {"side": side}
    # Split overlapping boxes.
    keys = [t.key for t in region.towns]
    centre = {t.key: (t.centre[0] + ox, t.centre[1] + oy) for t in region.towns}
    fixed = {t.key for t in region.towns if t.fixed}
    L = mw.LOT
    for ia, ka in enumerate(keys):
        for kb in keys[ia + 1:]:
            a, b = boxes[ka], boxes[kb]
            if not _overlap(a, b):
                continue
            if ka in fixed and kb in fixed:
                raise SystemExit(f"fixed crops {ka} and {kb} overlap")
            d = [centre[kb][0] - centre[ka][0], centre[kb][1] - centre[ka][1]]
            ax = 0 if abs(d[0]) >= abs(d[1]) else 1
            lo_k, hi_k = (ka, kb) if d[ax] > 0 else (kb, ka)     # lo_k: smaller coordinate
            lo, hi = boxes[lo_k], boxes[hi_k]
            if lo_k in fixed:
                v = lo[ax + 2]
            elif hi_k in fixed:
                v = hi[ax]
            else:
                o0, o1 = hi[ax], lo[ax + 2]                       # the overlap [o0, o1)
                cands = range((o0 // L - 1) * L, (o1 // L + 2) * L, L)
                lp = pts[lo_k][ax][_inside(*pts[lo_k], lo)]
                hp = pts[hi_k][ax][_inside(*pts[hi_k], hi)]
                v = min(cands, key=lambda c: int((lp >= c).sum()) + int((hp < c).sum()))
            notes.append(f"{ka} and {kb} world_boxes overlapped; split on world "
                         f"{'xy'[ax]} = {v}")
            if lo_k not in fixed:
                lo[ax + 2] = min(lo[ax + 2], v)
            if hi_k not in fixed:
                hi[ax] = max(hi[ax], v)
    for key, (X, Y) in pts.items():
        n = int(X.size)
        out = int((~_inside(X, Y, boxes[key])).sum())
        b = boxes[key]
        stats[key].update({"drawn_km2": round(n * BOX_FINE ** 2 / 1e6, 2),
                           "outside_box_km2": round(out * BOX_FINE ** 2 / 1e6, 2),
                           "box_km2": round((b[2] - b[0]) * (b[3] - b[1]) / 1e6, 2)})
        log(f"  {key:12s} world_box {b} ({stats[key]['side']} of the city): drawn "
            f"{stats[key]['drawn_km2']} km2, {stats[key]['outside_box_km2']} km2 of it outside "
            f"the box; box {stats[key]['box_km2']} km2")
    return boxes, stats


# ---- the checks ---------------------------------------------------------------------------

def grid_points(region: mw.Region, step: int = GRID):
    """Every `step` tiles over the region, in canvas-origin tiles (map side)."""
    X0, Y0, X1, Y1 = region.region_world
    ox, oy = region.world_offset
    xs = np.arange(X0, X1 + 1, step, dtype="float64") - ox
    ys = np.arange(Y0, Y1 + 1, step, dtype="float64") - oy
    gx, gy = np.meshgrid(xs, ys)
    return gx.ravel(), gy.ravel()


def real_grid(region: mw.Region, step: int = GRID):
    """A `step`-tile grid over the real ground that maps onto the region (each
    zone maps onto its own disc and the rest is the identity, so it is the
    region's own box)."""
    gx, gy = grid_points(region, step * 8)
    rx, ry = region.inverse(gx, gy)
    x0, x1 = math.floor(rx.min() / step) * step, math.ceil(rx.max() / step) * step
    y0, y1 = math.floor(ry.min() / step) * step, math.ceil(ry.max() / step) * step
    xs = np.arange(x0, x1 + 1, step, dtype="float64")
    ys = np.arange(y0, y1 + 1, step, dtype="float64")
    mx, my = np.meshgrid(xs, ys)
    return mx.ravel(), my.ravel()


def distortion(region: mw.Region, x, y, chunk: int = 1 << 20):
    """(det J, smallest and largest singular value, their ratio), in chunks."""
    out = [np.empty(x.size) for _ in range(4)]
    for a in range(0, x.size, chunk):
        b = min(x.size, a + chunk)
        j = region.jacobian(x[a:b], y[a:b])
        smin, smax = mw.singular_values(*j)
        out[0][a:b] = j[0] * j[3] - j[1] * j[2]
        out[1][a:b] = smin
        out[2][a:b] = smax
        out[3][a:b] = smax / np.maximum(smin, 1e-300)
    return out


def check(data: dict, verbose: bool = True, step: int = GRID) -> dict:
    region = mw.Region(data)
    res: dict = {"ok": True, "fail": []}

    def fail(msg):
        res["ok"] = False
        res["fail"].append(msg)

    # Lot cells clear of what is already in the world, and round the KnoxMap canvas.
    X0, Y0, X1, Y1 = data["region_world"]
    cx0, cy0, cx1, cy1 = data["region_cells"]
    if [cx0, cy0, cx1, cy1] != [X0 // mw.LOT, Y0 // mw.LOT, X1 // mw.LOT, Y1 // mw.LOT] or \
            any(v % mw.LOT for v in (X0, Y0, X1, Y1)):
        fail(f"region_world {data['region_world']} is not region_cells {data['region_cells']} x {mw.LOT}")
    kw, kh = data["knoxmap_canvas"]
    if kw % 300 or kh % 300:
        fail(f"knoxmap_canvas {data['knoxmap_canvas']} is not whole 300-tile KnoxMap cells")
    if X1 - X0 < kw or Y1 - Y0 < kh or X1 - X0 - kw >= mw.LOT or Y1 - Y0 - kh >= mw.LOT:
        fail(f"region_world {data['region_world']} does not cover the KnoxMap canvas "
             f"{data['knoxmap_canvas']} in whole lot cells (ceil)")
    if cx0 < MIN_CELL or cy0 < MIN_CELL:
        fail(f"region cells start at {cx0},{cy0}; must be >= {MIN_CELL}")
    for (ax, ay), (bx, by), what in KEEP_OUT:
        if cx0 <= bx and ax <= cx1 - 1 and cy0 <= by and ay <= cy1 - 1:
            fail(f"region cells {data['region_cells']} touch {what}")

    # The zones: clear of the canvas, of each other and of the Caverns crop.
    W, H = region.canvas[2], region.canvas[3]
    fixed = [t for t in region.towns if t.fixed]
    for t in region.zones:
        gap = dist_to_canvas_outside(t.centre, W, H) - t.Z
        if gap < CANVAS_GAP - 1e-6:
            fail(f"{t.key} zone is {gap:.0f} tiles off the canvas (< {CANVAS_GAP:g})")
        for f_ in fixed:
            g2 = dist_to_box(t.centre, f_.K) - t.Z
            if g2 < ZONE_GAP - 1e-6:
                fail(f"{t.key} zone is {g2:.0f} tiles off the {f_.key} crop")
    for i_, a in enumerate(region.zones):
        for b in region.zones[i_ + 1:]:
            g3 = math.dist(a.centre, b.centre) - a.Z - b.Z
            if g3 < ZONE_GAP - 1e-6:
                fail(f"{a.key} and {b.key} zones are {g3:.0f} tiles apart (< {ZONE_GAP:g})")
    pa, ps, pl = profile_extremes(data.get("town_scale", S_TOWN), data["band"], data.get("profile"))
    res["profile_aniso_max"], res["profile_sigma_max"], res["profile_sigma_min"] = pa, ps, pl
    if pa > ANISO_MAX or ps > SIGMA_MAX:
        fail(f"the band's radial profile reaches ratio {pa:.3f} / largest {ps:.3f}")

    # det J, singular values and their ratio on the real grid and on the map grid.
    rx, ry = real_grid(region, step)
    res["real_grid_points"] = int(rx.size)
    for label, pts_ in (("real", (rx, ry)), ("map", None)):
        if pts_ is not None:
            px_, py_ = pts_
        else:
            gx, gy = grid_points(region, step)
            px_, py_ = region.inverse(gx, gy)
        det, smin, smax, an = distortion(region, px_, py_)
        i = int(np.argmin(det))
        j = int(np.argmax(smax))
        k = int(np.argmax(an))
        res[f"det_min_{label}"] = float(det[i])
        res[f"sigma_max_{label}"] = float(smax[j])
        res[f"sigma_min_{label}"] = float(smin.min())
        res[f"aniso_max_{label}"] = float(an[k])
        if label == "real":
            res["det_min_at"] = [float(px_[i]), float(py_[i])]
            res["sigma_max_at"] = [float(px_[j]), float(py_[j])]
            res["aniso_max_at"] = [float(px_[k]), float(py_[k])]
        if det[i] <= DET_MIN:
            fail(f"det J min {det[i]:.4f} at real ({px_[i]:.0f},{py_[i]:.0f}) [{label} grid]")
        if smax[j] > SIGMA_MAX:
            fail(f"largest singular value {smax[j]:.3f} at real ({px_[j]:.0f},{py_[j]:.0f}) "
                 f"[{label} grid]")
        if an[k] > ANISO_MAX:
            fail(f"singular value ratio {an[k]:.3f} at real ({px_[k]:.0f},{py_[k]:.0f}) "
                 f"[{label} grid]")
        del det, smin, smax, an
    res["det_min"] = res["det_min_real"]
    res["det_min_image_grid"] = res["det_min_map"]

    # Forward is exactly the identity on the canvas.
    on = region.in_canvas(rx, ry)
    fx, fy = region.forward(rx[on], ry[on])
    ident = float(max(np.abs(fx - rx[on]).max(), np.abs(fy - ry[on]).max()))
    rng = np.random.default_rng(1)
    qx = rng.uniform(0, W, 200000)
    qy = rng.uniform(0, H, 200000)
    qfx, qfy = region.forward(qx, qy)
    ident = max(ident, float(max(np.abs(qfx - qx).max(), np.abs(qfy - qy).max())))
    sc = [region.forward_scalar(float(a), float(b)) for a, b in zip(qx[:2000], qy[:2000])]
    ident = max(ident, max(max(abs(a - x), abs(b - y)) for (a, b), x, y in zip(sc, qx, qy)))
    edge = np.concatenate([np.zeros(500), np.full(500, W), rng.uniform(0, W, 1000)])
    edge2 = np.concatenate([rng.uniform(0, H, 1000), np.zeros(500), np.full(500, H)])
    efx, efy = region.forward(edge, edge2)
    ident = max(ident, float(max(np.abs(efx - edge).max(), np.abs(efy - edge2).max())))
    ix_, iy_ = region.inverse(qx, qy)
    ident = max(ident, float(max(np.abs(ix_ - qx).max(), np.abs(iy_ - qy).max())))
    res["identity_max_error"] = ident
    if ident != 0.0:
        fail(f"forward/inverse are not exactly the identity on the canvas (max {ident})")
    res["canvas_grid_points"] = int(on.sum())

    # Inverse of forward on the real grid, forward of inverse on the map grid.
    ffx, ffy = region.forward(rx, ry)
    bx_, by_ = region.inverse(ffx, ffy)
    err = np.hypot(bx_ - rx, by_ - ry)
    res["inverse_max_error"] = float(err.max())
    if not res["inverse_max_error"] < INV_TOL:
        k = int(np.argmax(err))
        fail(f"inverse(forward(p)) off by {err[k]:.4f} at ({rx[k]:.0f},{ry[k]:.0f})")
    gx, gy = grid_points(region, step)
    px, py = region.inverse(gx, gy)
    gfx, gfy = region.forward(px, py)
    res["forward_inverse_max_error"] = float(np.hypot(gfx - gx, gfy - gy).max())
    if not res["forward_inverse_max_error"] < INV_TOL:
        fail(f"forward(inverse(q)) off by {res['forward_inverse_max_error']:.4f}")
    del ffx, ffy, bx_, by_, err, px, py, gfx, gfy

    # Scalar and vector agree, forward and inverse, round the zones.
    pts = []
    for t in region.zones:
        ang = rng.uniform(0, 2 * math.pi, 3000)
        rad = t.Z * np.sqrt(rng.uniform(0, 1.05, 3000))
        pts.append(np.column_stack([t.centre[0] + rad * np.cos(ang), t.centre[1] + rad * np.sin(ang)]))
    pts = np.vstack(pts)
    vfx, vfy = region.forward(pts[:, 0], pts[:, 1])
    sfx = np.array([region.forward_scalar(float(a), float(b)) for a, b in pts])
    res["scalar_vs_vector"] = float(max(np.abs(sfx[:, 0] - vfx).max(), np.abs(sfx[:, 1] - vfy).max()))
    vix, viy = region.inverse(vfx, vfy)
    six = np.array([region.inverse_scalar(float(a), float(b)) for a, b in zip(vfx, vfy)])
    res["inverse_scalar_vs_vector"] = float(max(np.abs(six[:, 0] - vix).max(),
                                                np.abs(six[:, 1] - viy).max()))
    res["inverse_zone_max_error"] = float(np.hypot(vix - pts[:, 0], viy - pts[:, 1]).max())
    if res["scalar_vs_vector"] > 1e-9:
        fail(f"forward_scalar differs from forward by {res['scalar_vs_vector']}")
    if res["inverse_scalar_vs_vector"] > 1e-7 or res["inverse_zone_max_error"] > 1e-6:
        fail(f"inverse in the zones off: scalar vs vector {res['inverse_scalar_vs_vector']}, "
             f"round trip {res['inverse_zone_max_error']}")

    # world_box (the town as drawn): disjoint from each other and from the city,
    # in tiles and in lot cells, inside the region, holding the town's disc and
    # (WORLD_BOX_HOLD of) the tiles town_at_world gives the town.
    wb = {t["key"]: [int(v) for v in t["world_box"]] for t in data["towns"]}
    cwb = [int(v) for v in data["city_world_box"]]
    L = mw.LOT

    def cells(b):
        return (b[0] // L, b[1] // L, (b[2] - 1) // L, (b[3] - 1) // L)

    def cells_meet(a, b):
        return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]

    city_cells = cells(cwb)
    ox, oy = data["world_offset"]
    for key, b in wb.items():
        if not (b[0] < b[2] and b[1] < b[3]):
            fail(f"{key} world_box {b} is empty")
            continue
        if b[0] < X0 or b[1] < Y0 or b[2] > X1 or b[3] > Y1:
            fail(f"{key} world_box {b} leaves the region")
        if _overlap(b, cwb):
            fail(f"{key} world_box {b} overlaps city_world_box {cwb}")
        if key != "caverns" and cells_meet(cells(b), city_cells):
            fail(f"{key} world_box cells {cells(b)} share a lot cell with the city {city_cells}")
        t = region.town(key)
        if t.fixed:
            ib = t.image_box()
        else:                      # the disc and inner band (weight >= 0.5), as drawn
            lo_, hi_ = 0.0, 1.0                  # the t where weight = 1 - P(t) = 0.5
            for _ in range(60):
                mid_ = (lo_ + hi_) / 2.0
                if t.profile.P_scalar(mid_) < 0.5:
                    lo_ = mid_
                else:
                    hi_ = mid_
            rh = float(t.map_radius(t.R * (t.Z / t.R) ** lo_))
            ib = (t.centre[0] - rh, t.centre[1] - rh, t.centre[0] + rh, t.centre[1] + rh)
        if not (b[0] <= math.floor(ib[0] + ox) and b[1] <= math.floor(ib[1] + oy)
                and math.ceil(ib[2] + ox) <= b[2] and math.ceil(ib[3] + oy) <= b[3]):
            fail(f"{key} world_box {b} does not hold its "
                 f"{'crop' if t.fixed else 'disc and inner band'}")
        if region.town_at_world(t.centre[0] + ox, t.centre[1] + oy) != key:
            fail(f"town_at_world at {key}'s centre is not {key}")
    keys = list(wb)
    for i_, ka in enumerate(keys):
        for kb in keys[i_ + 1:]:
            if _overlap(wb[ka], wb[kb]):
                fail(f"{ka} and {kb} world_boxes overlap")
            elif "caverns" not in (ka, kb) and cells_meet(cells(wb[ka]), cells(wb[kb])):
                fail(f"{ka} and {kb} world_boxes share a lot cell")
    # town_at_world against the boxes, every WB_STEP tiles over the region.
    sx, sy = np.meshgrid(np.arange(X0, X1, WB_STEP, dtype="float64"),
                         np.arange(Y0, Y1, WB_STEP, dtype="float64"))
    sx, sy = sx.ravel(), sy.ravel()
    lab = region.town_index_at_world(sx, sy)
    area = WB_STEP ** 2 / 1e6
    res["world_box"] = {}
    for i_, t in enumerate(region.towns):
        b = wb[t.key]
        mine = lab == i_
        inb = _inside(sx, sy, b)
        n = int(mine.sum())
        held = int((mine & inb).sum())
        city_in = int((inb & (lab < 0)).sum())
        other_in = int((inb & (lab >= 0) & ~mine).sum())
        frac = held / n if n else 0.0
        res["world_box"][t.key] = {"drawn_km2": round(n * area, 2),
                                   "held_fraction": round(frac, 4),
                                   "outside_box_km2": round((n - held) * area, 2),
                                   "box_city_ground_km2": round(city_in * area, 2),
                                   "box_other_town_km2": round(other_in * area, 2)}
        if frac < WORLD_BOX_HOLD:
            fail(f"{t.key} world_box holds {frac:.1%} of the tiles town_at_world gives it "
                 f"(< {WORLD_BOX_HOLD:.0%})")
    del sx, sy, lab

    # Half-size discs disjoint from each other and from the canvas, inside the region.
    boxes = [(t.key, t.image_box()) for t in region.towns]
    canvas = region.canvas
    for key, b in boxes:
        if b[0] < canvas[2] and canvas[0] < b[2] and b[1] < canvas[3] and canvas[1] < b[3]:
            fail(f"{key} image {tuple(round(v) for v in b)} overlaps the canvas")
    for i_, (ka, a) in enumerate(boxes):
        for kb, b in boxes[i_ + 1:]:
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                fail(f"{ka} and {kb} images overlap")
    ox, oy = data["world_offset"]
    for key, b in boxes:
        if b[0] + ox < X0 or b[1] + oy < Y0 or b[2] + ox > X1 or b[3] + oy > Y1:
            fail(f"{key} image leaves the region")

    # The analytic Jacobian against finite differences (in the zones).
    h = 1e-3
    f1 = region.forward(pts[:, 0] + h, pts[:, 1])
    f0 = region.forward(pts[:, 0] - h, pts[:, 1])
    g1 = region.forward(pts[:, 0], pts[:, 1] + h)
    g0 = region.forward(pts[:, 0], pts[:, 1] - h)
    j00, j01, j10, j11 = region.jacobian(pts[:, 0], pts[:, 1])
    fd = np.stack([(f1[0] - f0[0]) / (2 * h), (g1[0] - g0[0]) / (2 * h),
                   (f1[1] - f0[1]) / (2 * h), (g1[1] - g0[1]) / (2 * h)])
    an = np.stack([j00, j01, j10, j11])
    res["jacobian_fd_max_error"] = float(np.abs(fd - an).max())
    if res["jacobian_fd_max_error"] > 1e-4:
        fail(f"analytic Jacobian differs from finite differences by {res['jacobian_fd_max_error']}")

    # town_at_world at each town's centre (and the city's).
    for t in region.towns:
        X, Y = t.centre[0] + ox, t.centre[1] + oy
        got = region.town_at_world(X, Y)
        if got != t.key:
            fail(f"town_at_world at {t.key}'s centre says {got}")
    if region.town_at_world(ox + 10500, oy + 10500) != "springfield":
        fail("town_at_world at the city centre is not springfield")

    if verbose:
        for key, v in res["world_box"].items():
            log(f"  world_box {key}: {v}")
        for key in ("det_min_real", "det_min_map", "sigma_max_real", "sigma_max_map",
                    "sigma_min_real", "aniso_max_real", "aniso_max_map", "aniso_max_at",
                    "sigma_max_at", "profile_aniso_max", "profile_sigma_max",
                    "identity_max_error", "inverse_max_error", "forward_inverse_max_error",
                    "inverse_zone_max_error", "scalar_vs_vector", "inverse_scalar_vs_vector",
                    "jacobian_fd_max_error", "real_grid_points", "canvas_grid_points"):
            log(f"  {key}: {res[key]}")
        for msg in res["fail"]:
            log(f"  FAIL {msg}")
    return res


def describe(data: dict) -> None:
    X0, Y0, X1, Y1 = data["region_world"]
    log(f"region_world {data['region_world']}  cells {data['region_cells']}  "
        f"{(X1 - X0) / 1000:.2f} x {(Y1 - Y0) / 1000:.2f} km "
        f"({(X1 - X0) // 256} x {(Y1 - Y0) // 256} lot cells), knoxmap canvas {data['knoxmap_canvas']}")
    log(f"warp {data['warp']}: town scale {data['town_scale']}, band {data['band']} R, "
        f"include {data['include']:g}")
    for t in data["towns"]:
        if t.get("fixed"):
            log(f"  {t['key']:12s} fixed crop {[round(v) for v in t['K_canvas']]} scale "
                f"{t['scale']} world {t['world_box']}")
            continue
        log(f"  {t['key']:12s} centre {[round(v) for v in t['centre_canvas']]} R {t['R']:g} "
            f"D {t['D']:g} zone {t['R'] + t['D']:.0f}  world_box {t['world_box']} "
            f"({t.get('world_box_side')} of the city; disc {t.get('disc_world_box')}, "
            f"zone {t['zone_world_box']})")


# ---- preview --------------------------------------------------------------------------------

def _overlay(draw, data: dict, region: mw.Region, scale: int, X0: int, Y0: int) -> None:
    ox, oy = data["world_offset"]
    cx0, cy0 = (ox - X0) / scale, (oy - Y0) / scale
    draw.rectangle([cx0, cy0, cx0 + region.canvas[2] / scale, cy0 + region.canvas[3] / scale],
                   outline=(0, 0, 0), width=2)
    for t in region.towns:
        wb = next(e for e in data["towns"] if e["key"] == t.key)["world_box"]
        if t.zone:
            px, py = (t.centre[0] + ox - X0) / scale, (t.centre[1] + oy - Y0) / scale
            for rad, col in ((t.Z, (90, 120, 200)), (t.scale * t.R, (40, 140, 60))):
                rr = rad / scale
                draw.ellipse([px - rr, py - rr, px + rr, py + rr], outline=col)
        draw.rectangle([(wb[0] - X0) / scale, (wb[1] - Y0) / scale,
                        (wb[2] - X0) / scale, (wb[3] - Y0) / scale],
                       outline=(40, 140, 60) if t.fixed else (220, 120, 20))
        draw.text(((wb[0] - X0) / scale + 3, (wb[3] - Y0) / scale + 2), t.name, fill=(20, 60, 140))


def preview(data: dict, pbf: Path, scale: int = 16) -> None:
    """Major roads after the warp; det J and the singular-value ratio as heat maps."""
    from PIL import Image, ImageDraw

    region = mw.Region(data)
    city = region.city
    X0, Y0, X1, Y1 = data["region_world"]
    ox, oy = data["world_offset"]
    W, H = (X1 - X0) // scale, (Y1 - Y0) // scale
    bx, by = grid_points(region, 256)
    edge = ((bx <= X0 - ox + 1) | (bx >= X1 - ox - 1) | (by <= Y0 - oy + 1) | (by >= Y1 - oy - 1))
    rx, ry = region.inverse(bx[edge], by[edge])
    lat, lon = city.to_latlon(rx, ry)
    box = (float(lat.min()) - 0.01, float(lon.min()) - 0.01,
           float(lat.max()) + 0.01, float(lon.max()) + 0.01)
    major = ("motorway", "trunk", "primary", "secondary", "tertiary")
    t0 = time.time()
    ways = pbf_highways(pbf, box, set(major) | {m + "_link" for m in major})
    log(f"  read {len(ways)} major ways from {pbf.name} in {time.time() - t0:.0f}s")
    img = Image.new("RGB", (W, H), (236, 233, 222))
    draw = ImageDraw.Draw(img)

    def to_img(lat, lon, densify=True):
        x, y = city.to_px(np.asarray(lat), np.asarray(lon))
        if densify and len(x) > 1:
            seg = np.hypot(np.diff(x), np.diff(y))
            n = np.maximum(1, np.ceil(seg / 20.0)).astype(int)
            xs = [x[:1]]
            ys = [y[:1]]
            for i_ in range(len(seg)):
                t = np.arange(1, n[i_] + 1) / n[i_]
                xs.append(x[i_] + (x[i_ + 1] - x[i_]) * t)
                ys.append(y[i_] + (y[i_ + 1] - y[i_]) * t)
            x, y = np.concatenate(xs), np.concatenate(ys)
        fx, fy = region.forward(x, y)
        return list(zip(((fx + ox - X0) / scale).tolist(), ((fy + oy - Y0) / scale).tolist()))

    for t in region.zones:                         # the half-size discs, filled
        px, py = (t.centre[0] + ox - X0) / scale, (t.centre[1] + oy - Y0) / scale
        rr = t.scale * t.R / scale
        draw.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(222, 214, 196))
    style = {"motorway": ((200, 60, 40), 3), "trunk": ((210, 110, 40), 3),
             "primary": ((205, 150, 30), 2), "secondary": ((120, 120, 120), 2),
             "tertiary": ((150, 150, 150), 1)}
    for rank in ("tertiary", "secondary", "primary", "trunk", "motorway"):
        colour, width = style[rank]
        for hw, coords in ways:
            if hw.replace("_link", "") != rank:
                continue
            pts = to_img([c[0] for c in coords], [c[1] for c in coords])
            if len(pts) >= 2:
                draw.line(pts, fill=colour, width=width)
    _overlay(draw, data, region, scale, X0, Y0)
    draw.text((6, 4), f"Springfield metro warp ({data['warp']}): region {data['region_world']} "
                      f"(1 px = {scale} tiles); green: half-size towns, blue: edge of each "
                      f"town's band, orange: world_box; all else 1:1", fill=(0, 0, 0))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "preview_warp.png"
    img.save(out)
    log(f"  wrote {out} ({W}x{H})")

    # det J and the ratio of singular values at every preview pixel (by its real position).
    gx = (np.arange(W) + 0.5) * scale + X0 - ox
    gy = (np.arange(H) + 0.5) * scale + Y0 - oy
    mx, my = np.meshgrid(gx, gy)
    px, py = region.inverse(mx.ravel(), my.ravel())
    det, smin, smax, an = distortion(region, px, py)
    det, smax, an = det.reshape(H, W), smax.reshape(H, W), an.reshape(H, W)
    # det: 0.15 (the floor) dark red .. 1 white .. above 1 blue.
    rgb = np.zeros((H, W, 3), dtype="float64")
    lo = np.clip((det - DET_MIN) / (1.0 - DET_MIN), 0, 1)
    hi = np.clip(det - 1.0, 0, 1)
    rgb[..., 0] = np.where(det <= 1, 120 + 135 * lo, 255 - 155 * hi)
    rgb[..., 1] = np.where(det <= 1, 255 * lo, 255 - 105 * hi)
    rgb[..., 2] = np.where(det <= 1, 255 * lo, 255)
    rgb[det <= DET_MIN] = (0, 0, 0)
    heat = Image.fromarray(rgb.astype("uint8"), "RGB")
    d2 = ImageDraw.Draw(heat)
    _overlay(d2, data, region, scale, X0, Y0)
    d2.text((6, 4), f"det J (min {det.min():.3f}, max {det.max():.3f}): white 1, red toward the "
                    f"{DET_MIN} floor, blue above 1, black at or below {DET_MIN}", fill=(0, 0, 0))
    out2 = OUT_DIR / "preview_detj.png"
    heat.save(out2)
    log(f"  wrote {out2}; det J over the preview: min {det.min():.3f}, max {det.max():.3f}")
    # Ratio of singular values: 1 white .. 2 (the limit) deep red; black above it.
    rgb = np.zeros((H, W, 3), dtype="float64")
    a = np.clip((an - 1.0) / (ANISO_MAX - 1.0), 0, 1)
    rgb[..., 0] = 255 - 95 * a
    rgb[..., 1] = 255 * (1 - a)
    rgb[..., 2] = 255 * (1 - a)
    over = smax > SIGMA_MAX
    rgb[over] = (40, 60, 220)
    rgb[an > ANISO_MAX] = (0, 0, 0)
    heat = Image.fromarray(rgb.astype("uint8"), "RGB")
    d3 = ImageDraw.Draw(heat)
    _overlay(d3, data, region, scale, X0, Y0)
    d3.text((6, 4), f"ratio of singular values of J (max {an.max():.3f}): white 1, deep red "
                    f"{ANISO_MAX:g} (limit), black above; blue where the largest singular "
                    f"value > {SIGMA_MAX:g} (max {smax.max():.3f})", fill=(0, 0, 0))
    out3 = OUT_DIR / "preview_aniso.png"
    heat.save(out3)
    log(f"  wrote {out3}; ratio over the preview: max {an.max():.3f}; largest singular "
        f"value max {smax.max():.3f}")


# ---- a small OSM PBF reader (no pyosmium here) -------------------------------------------

def _varint(buf: bytes, pos: int):
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if b < 0x80:
            return result, pos
        shift += 7


def _fields(buf: bytes):
    """(field, wire type, value) of one protobuf message; bytes for type 2."""
    pos, end = 0, len(buf)
    while pos < end:
        key, pos = _varint(buf, pos)
        field, wt = key >> 3, key & 7
        if wt == 0:
            val, pos = _varint(buf, pos)
        elif wt == 2:
            n, pos = _varint(buf, pos)
            val = buf[pos:pos + n]
            pos += n
        elif wt == 1:
            val = buf[pos:pos + 8]
            pos += 8
        elif wt == 5:
            val = buf[pos:pos + 4]
            pos += 4
        else:
            raise ValueError(f"wire type {wt}")
        yield field, wt, val


def _packed(buf: bytes, signed: bool):
    """Packed varints, decoded in numpy (zigzag when signed)."""
    a = np.frombuffer(buf, dtype=np.uint8)
    if a.size == 0:
        return np.zeros(0, dtype=np.int64)
    ends = np.nonzero(a < 0x80)[0]
    starts = np.concatenate(([0], ends[:-1] + 1))
    owner = np.repeat(np.arange(ends.size), ends - starts + 1)
    shift = (7 * (np.arange(a.size) - starts[owner])).astype(np.uint64)
    v = np.add.reduceat((a & 0x7F).astype(np.uint64) << shift, starts)
    if signed:
        return (v >> np.uint64(1)).astype(np.int64) ^ -(v & np.uint64(1)).astype(np.int64)
    return v.astype(np.int64)


def pbf_highways(path: Path, box, wanted: set[str]):
    """[(highway, [(lat, lon), ...])] for ways tagged highway in `wanted` with
    a node inside (S, W, N, E). One pass: nodes come before ways in a sorted
    extract, so the nodes in the box are kept and the ways looked up after."""
    import struct
    import zlib

    s, w, n, e = box
    node_ids, node_lat, node_lon = [], [], []
    ways = []
    with open(path, "rb") as fh:
        while True:
            head = fh.read(4)
            if len(head) < 4:
                break
            hlen = struct.unpack(">I", head)[0]
            btype, dsize = None, 0
            for f, _wt, v in _fields(fh.read(hlen)):
                if f == 1:
                    btype = bytes(v).decode()
                elif f == 3:
                    dsize = v
            blob = fh.read(dsize)
            if btype != "OSMData":
                continue
            raw = None
            for f, _wt, v in _fields(blob):
                if f == 1:
                    raw = bytes(v)
                elif f == 3:
                    raw = zlib.decompress(v)
            if raw is None:
                raise ValueError("only raw or zlib PBF blobs are read")
            strings, groups = [], []
            gran, lat_off, lon_off = 100, 0, 0
            for f, _wt, v in _fields(raw):
                if f == 1:
                    strings = [bytes(sv) for sf, _w, sv in _fields(v) if sf == 1]
                elif f == 2:
                    groups.append(v)
                elif f == 17:
                    gran = v
                elif f == 19:
                    lat_off = v
                elif f == 20:
                    lon_off = v
            try:
                hw = strings.index(b"highway")
            except ValueError:
                hw = -1
            want_idx = {i for i, sv in enumerate(strings) if sv.decode("utf-8", "replace") in wanted}
            for g in groups:
                for f, _wt, v in _fields(g):
                    if f == 2:                       # DenseNodes
                        ids = lat = lon = None
                        for df, _dw, dv in _fields(v):
                            if df == 1:
                                ids = np.cumsum(_packed(dv, True))
                            elif df == 8:
                                lat = np.cumsum(_packed(dv, True))
                            elif df == 9:
                                lon = np.cumsum(_packed(dv, True))
                        if ids is None:
                            continue
                        la = 1e-9 * (lat_off + gran * lat)
                        lo = 1e-9 * (lon_off + gran * lon)
                        keep = (la >= s) & (la <= n) & (lo >= w) & (lo <= e)
                        if keep.any():
                            node_ids.append(ids[keep])
                            node_lat.append(la[keep])
                            node_lon.append(lo[keep])
                    elif f == 3 and hw >= 0 and want_idx:  # Way
                        keys = vals = refs = None
                        for wf, _ww, wv in _fields(v):
                            if wf == 2:
                                keys = wv
                            elif wf == 3:
                                vals = wv
                            elif wf == 8:
                                refs = wv
                        if not keys or refs is None:
                            continue
                        kk = _packed(keys, False)
                        hit = np.nonzero(kk == hw)[0]
                        if hit.size == 0:
                            continue
                        val = int(_packed(vals, False)[hit[0]])
                        if val not in want_idx:
                            continue
                        ways.append((strings[val].decode(), np.cumsum(_packed(refs, True))))
    if not node_ids:
        return []
    ids = np.concatenate(node_ids)
    order = np.argsort(ids)
    ids = ids[order]
    lat = np.concatenate(node_lat)[order]
    lon = np.concatenate(node_lon)[order]
    out = []
    for hwv, refs in ways:
        at = np.searchsorted(ids, refs)
        at = np.clip(at, 0, ids.size - 1)
        ok = ids[at] == refs
        if ok.sum() < 2:
            continue
        # Runs of nodes inside the box, as separate lines.
        run = []
        for good, j in zip(ok.tolist(), at.tolist()):
            if good:
                run.append((float(lat[j]), float(lon[j])))
            elif run:
                if len(run) >= 2:
                    out.append((hwv, run))
                run = []
        if len(run) >= 2:
            out.append((hwv, run))
    return out


# ---- main -------------------------------------------------------------------------------------

TRADEOFF_BANDS = (2.2, 3.0, 4.0, 5.0, 6.5)


def tradeoff_rows(bands=TRADEOFF_BANDS) -> list[dict]:
    """For each band (and the tuned one): the best plateau profile's extremes
    (over all ground: a radial profile's extremes do not depend on R) and the
    half-size disc radius R each town gets by the allotment rule."""
    city = mw.CityFrame()
    tb, tprof, _ = tuned()
    rows = []
    for band in sorted(set(list(bands) + [tb])):
        prof = tprof if band == tb else {"kind": "plateau", "ramp_in": RAMP_IN,
                                          "ramp_out": fit_ramp_out(band)}
        pa, ps, _pl = profile_extremes(S_TOWN, band, prof)
        towns = town_entries(city, [], band)
        rows.append({"band": band, "ramp_out": prof["ramp_out"], "aniso_max": round(pa, 4),
                     "sigma_max": round(ps, 4), "tuned": band == tb,
                     "R": {t["key"]: t["R"] for t in towns if not t.get("fixed")}})
    return rows


def tradeoff_text(rows) -> list[str]:
    keys = [k for k in rows[0]["R"]]
    head = "  band  ramp_out  ratio  largest  R: " + "  ".join(f"{k[:10]:>10s}" for k in keys)
    out = [head]
    for r in rows:
        out.append(f"  {r['band']:5.3f}  {r['ramp_out']:7.4f}  {r['aniso_max']:5.3f}  "
                   f"{r['sigma_max']:6.3f}     " + "  ".join(f"{r['R'][k]:10.0f}" for k in keys)
                   + ("   <- tuned" if r["tuned"] else ""))
    return out


def notes_for(data: dict, auto: list[str], rows=None) -> list[str]:
    pa, ps, pl = profile_extremes(data["town_scale"], data["band"], data["profile"])
    X0, Y0, X1, Y1 = data["region_world"]
    prof = data["profile"]
    rows = rows if rows is not None else tradeoff_rows()
    old = next((r for r in rows if abs(r["band"] - 2.2) < 1e-9), None)
    radii = ", ".join(f"{t['name']} {t['R']:g}" for t in data["towns"] if not t.get("fixed"))
    caps = ", ".join(f"{t['name']} {t['R_cap']:g}" for t in data["towns"] if not t.get("fixed"))
    out = [
        "Hard limits, on a 25-tile grid over the whole region (real ground and map tiles): "
        f"det J > {DET_MIN}, largest singular value of J <= {SIGMA_MAX} (no ground stretched "
        f"beyond {SIGMA_MAX}x real size), ratio of singular values <= {ANISO_MAX}. These are "
        f"the targets the band is tuned to (TARGET_ANISO, TARGET_SIGMA); the previous round's "
        "limits were 2.0 / 1.6 (band 2.2 R, smoothstep profile: ratio 1.894, largest 1.508).",
        "The blueprint's compressed background b = q + k (p - q) cannot meet the ratio limit "
        "round a half-size town beside the canvas: beside the canvas b keeps the scale along "
        "the edge at 1 and squeezes the scale across it to k, so the band round a town at "
        "s = 0.5 must stretch along the edge while it is squeezed across it (round-1 json, "
        "k 0.55: ratio up to 33.6, largest singular value 4.2). So the countryside stays 1:1 "
        "and each town is a disc round its real centre (the centre stays where it is), half "
        "size inside radius R, with a band out to Z = R + D that takes the map back to the "
        "identity radially: map radius r g(r), g = s (1/s)^P(t), t = ln(r/R)/ln(Z/R). A "
        "radial band has no shear or turn: across it the ground is squeezed round the town "
        "(g, 0.5..1) and stretched along the radius (g + r g').",
        "Profile: the 'plateau' P (metro_warp.Profile): P' is flat over the middle of the band "
        f"and rises and falls by smoothsteps over its first {prof['ramp_in']:g} and last "
        f"{prof['ramp_out']:g} (in log radius), so P and the map are C2 with no crease at "
        "either edge. The ratio of singular values is 1 + ln 2 P'(t) / ln(Z/R), so a flat P' "
        "over a band wide in log radius spreads the shrink evenly and the band widens with "
        "the distance from the town; the long outer ramp holds the radial stretch g (1 + ...) "
        "down where g nears 1. The ratio and the largest singular value do not depend on R, "
        "so they hold over all ground. tune_profile picks the least band (to 0.001) whose "
        f"best outer ramp keeps both {TUNE_MARGIN:g} under the targets: D = {data['band']:g} R "
        f"(Z = {1 + data['band']:.3f} R), ratio {pa:.4f}, largest {ps:.4f}, smallest {pl:.3f}.",
        "Trade-off (the band against the half-size disc): a band of Z/R in log radius cannot "
        "do better than ratio 1 + ln 2 / ln(Z/R) (an ideal flat profile), and the largest "
        "singular value needs ln(Z/R) >= 1.1 even with no ratio limit; with C2 ramps the "
        "targets need Z = 10.5 R. Republic, Willard, Nixa and Ozark have only 3.2 R of room "
        "at their last-round R (the canvas, or each other), where the best profile reaches "
        + (f"ratio {old['aniso_max']:.3f} / largest {old['sigma_max']:.3f}" if old else
           "about 1.72 / 1.52")
        + ", so meeting the targets cuts their R (the room is fixed). Even the best possible "
        "warp of any kind (the conformal modulus of the ring between the half-size disc and "
        "the canvas) cannot get the ratio under about 1.38 at Republic or Willard with "
        "last-round R and the centre fixed. The half-size discs are now R = " + radii
        + " tiles (caps " + caps + "); make_metro_region.py --tune prints the table "
        "(band, ratio, largest, R per town) for narrower bands with bigger discs.",
        f"R per town: its cap (1993 built-up radius), cut so each zone keeps {CANVAS_GAP:g} "
        f"tiles off the canvas (the canvas stays exactly the identity), {ZONE_GAP:g} off every "
        "other zone and off the Fantastic Caverns crop; Nixa and Ozark share the room between "
        "them in proportion to their caps. Moved buildings are drawn at clip(smallest "
        "singular value of J at the centroid, 0.7, 1.0): 0.7 in a town's disc, up to 1.0 "
        "(unchanged) off the zones.",
        "Fantastic Caverns is a fixed crop at scale 1.0 on identity ground (no zone reaches it).",
        "world_box is the whole town as drawn (spawns, town_at, loot-map crops, town cells): "
        "the bounding box of the world tiles that belong to the town on the ground "
        "(metro_warp.Region.town_index: its disc, its inner band where weight >= 0.5, and the "
        "rest of its 1993 core box), kept on the side of the city canvas that holds most of "
        "them with its city-facing edge on the first lot-cell line clear of the city's cells, "
        "clipped to the region, and split from an overlapping town box on a lot-cell line "
        "(Nixa / Ozark). So the boxes are disjoint from each other and from city_world_box, "
        "in tiles and in lot cells, and Region.town_at_world goes by them. disc_world_box is "
        "the half-size disc alone; zone_world_box the whole zone. Willard's core wraps the "
        "canvas's NW corner: its box is the part west of the canvas, and the part of its "
        "core box north of the canvas and east of its west edge counts as the city. "
        "checks.world_box gives, per town, the share of its tiles its box holds and how much "
        "city ground the box takes in.",
        f"The region is the box round the canvas, each town's image out to {data['include']:g} "
        "real tiles beyond its 1993 built-up radius (or its disc, if larger) and its real core "
        f"box, and the Caverns crop, plus {PAD} tiles; corner snapped down to lot cells. "
        "knoxmap_canvas is that box rounded up to whole 300-tile KnoxMap cells, stored "
        "explicitly; region_world/region_cells cover the whole KnoxMap canvas, rounded up to "
        f"whole lot cells: {(X1 - X0) / 1000:.2f} x {(Y1 - Y0) / 1000:.2f} km, "
        f"{(X1 - X0) // 256} x {(Y1 - Y0) // 256} lot cells. Its size is set by where the "
        "towns really are (Republic 5.8 km west of the canvas, Willard 2.8 km north, "
        "Rogersville 11 km east, Ozark 7.3 km south), since the ground between them and the "
        "city is 1:1. The zones reach further than the region on the far side of a town "
        "(the outer band beyond the drawn ground is real ground that is not drawn).",
    ]
    return out + auto


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="check the json as written")
    ap.add_argument("--tune", action="store_true",
                    help="print the band / half-size disc trade-off and the tuned band; write nothing")
    ap.add_argument("--preview", action="store_true", help="draw output/metro/preview_*.png")
    ap.add_argument("--include", type=float, default=INCLUDE,
                    help="real tiles round each town's built-up radius that the region must hold")
    ap.add_argument("--pbf", type=Path, default=ROOT / "tools" / "knoxmap" / "KnoxMap"
                    / "cache" / "extracts" / "us_missouri.osm.pbf")
    args = ap.parse_args(argv)
    if args.tune:
        band, prof, (pa, ps, pl) = tuned()
        log(f"targets: ratio <= {TARGET_ANISO}, largest <= {TARGET_SIGMA} (tuned {TUNE_MARGIN:g} "
            f"under); inner ramp {RAMP_IN}")
        log(f"tuned: band {band} R (Z = {1 + band:.3f} R), profile {prof}: ratio {pa:.4f}, "
            f"largest {ps:.4f}, smallest {pl:.4f}")
        for line in tradeoff_text(tradeoff_rows()):
            log(line)
        return 0
    if args.check or args.preview:
        data = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        describe(data)
        if args.check:
            t0 = time.time()
            res = check(data)
            log(f"  checks took {time.time() - t0:.0f}s")
            log("OK" if res["ok"] else "FAILED")
            if not res["ok"]:
                return 1
        if args.preview:
            preview(data, args.pbf)
        return 0
    data, auto = make(args.include)
    describe(data)
    t0 = time.time()
    res = check(data)
    log(f"  checks took {time.time() - t0:.0f}s")
    if not res["ok"]:
        log("FAILED; metro_region.json not written")
        return 1
    rows = tradeoff_rows()
    data["notes"] = notes_for(data, auto, rows)
    data["tradeoff"] = rows
    data["checks"] = {key: res[key] for key in (
        "det_min_real", "det_min_map", "sigma_max_real", "sigma_max_map", "sigma_min_real",
        "aniso_max_real", "aniso_max_map", "aniso_max_at", "sigma_max_at",
        "profile_aniso_max", "profile_sigma_max", "identity_max_error", "inverse_max_error",
        "forward_inverse_max_error", "inverse_zone_max_error", "scalar_vs_vector",
        "inverse_scalar_vs_vector", "jacobian_fd_max_error", "real_grid_points")}
    data["checks"]["grid_tiles"] = GRID
    data["checks"]["world_box"] = res["world_box"]
    data["checks"]["limits"] = {"det_min": DET_MIN, "sigma_max": SIGMA_MAX, "aniso_max": ANISO_MAX,
                                "inverse_tol": INV_TOL}
    OUT_JSON.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    log(f"wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
