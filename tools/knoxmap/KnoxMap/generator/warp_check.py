"""Checks for the metro warp inside KnoxMap (generator/warp.py).

    python -m generator.warp_check [path/to/metro_region.json]

1. Inside the city canvas the anchored projector is the city Projector:
   to_px(lat, lon) == Projector.to_px(lat, lon) + (ox, oy), compared with ==
   on float values, on random points and on a lattice of tile corners.
2. Outside, to_px is forward(city_px) + offset and to_latlon inverts it.
3. prepare_features: canvas features and everything off the towns' zones
   untouched, edge buildings (canvas or zone) drawn exactly where they are,
   a town building moved by its centroid at clip(smallest singular value of
   J, 0.7, 1.0) with a 9 m short side, overlaps dropped, roads reaching a
   zone densified to 20 m.
4. Raster sampling through the inverse warp.
Exit status 0 when every check passes.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT_REGION = HERE.parents[2] / "metro_region.json"      # <worktree>/tools/

FAILS: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("  ok    " if ok else "  FAIL  ") + what, flush=True)
    if not ok:
        FAILS.append(what)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    region_path = Path(argv[0]) if argv else DEFAULT_REGION
    sys.path.insert(0, str(HERE.parent))
    from generator import warp
    from generator.osm import OSMFeature
    from generator.rendering.projection import Projector

    new = warp.AnchoredProjector.build(region_path)
    region = new.region
    s, w, n, e = region.city.bbox
    old = Projector.build(s, w, n, e, 1.0, region.city.rotation)
    print(f"region {region.region_world}, canvas {new.width}x{new.height}, city at "
          f"({new.ox:g}, {new.oy:g}), real box {new.latlon_bbox()}")

    # 1. identity on the canvas --------------------------------------------------------
    rng = np.random.default_rng(7)
    pts = []
    while len(pts) < 20000:
        la = float(rng.uniform(s - 0.002, n + 0.002))
        lo = float(rng.uniform(w - 0.002, e + 0.002))
        x, y = old.to_px(la, lo)
        if 0 <= x <= old.width and 0 <= y <= old.height:
            pts.append((la, lo, x, y))
    exact = sum(1 for la, lo, x, y in pts if new.to_px(la, lo) == (x + new.ox, y + new.oy))
    check(exact == len(pts), f"to_px == city Projector.to_px + ({new.ox:g},{new.oy:g}) "
                             f"bit for bit on {exact}/{len(pts)} random canvas points")
    lattice = [(old.to_latlon(px, py)) for px in range(0, 21001, 500) for py in range(0, 21001, 500)]
    exact2 = 0
    for la, lo in lattice:
        x, y = old.to_px(la, lo)
        inside = 0 <= x <= old.width and 0 <= y <= old.height
        if not inside or new.to_px(la, lo) == (x + new.ox, y + new.oy):
            exact2 += 1
    check(exact2 == len(lattice), f"bit for bit on {exact2}/{len(lattice)} lattice points "
                                  f"(every 500 tiles, edges included)")
    worst = 0.0
    for la, lo, x, y in pts[:5000]:
        a = new.to_latlon(x + new.ox, y + new.oy)
        b = old.to_latlon(x, y)
        worst = max(worst, abs(a[0] - b[0]), abs(a[1] - b[1]))
    check(worst < 1e-11, f"to_latlon matches the city Projector inside the canvas "
                         f"(max {worst:.2e} deg)")

    # 2. outside the canvas -----------------------------------------------------------
    S, W, N, E = new.latlon_bbox()
    out_pts = []
    while len(out_pts) < 3000:
        la = float(rng.uniform(S, N))
        lo = float(rng.uniform(W, E))
        x, y = old.to_px(la, lo)
        if not (0 <= x <= old.width and 0 <= y <= old.height):
            out_pts.append((la, lo, x, y))
    err = 0.0
    rt = 0.0
    for la, lo, x, y in out_pts:
        fx, fy = region.forward(x, y)
        px, py = new.to_px(la, lo)
        err = max(err, abs(px - fx - new.ox), abs(py - fy - new.oy))
        la2, lo2 = new.to_latlon(px, py)
        rt = max(rt, abs(la2 - la), abs(lo2 - lo))
    check(err < 1e-9, f"outside: to_px == forward(city px) + offset (max {err:.2e} tile)")
    check(rt < 1e-9, f"outside: to_latlon(to_px(p)) == p (max {rt:.2e} deg, "
                     f"{rt * 111320:.2e} m)")
    again = warp.projector_for_info({"metro_warp": str(region_path), "meters_per_tile": 1.0,
                                     "rotation": region.city.rotation, "bbox": {}})
    same = all(again.to_px(la, lo) == new.to_px(la, lo) for la, lo, _x, _y in out_pts[:500] + pts[:500])
    check(same and (again.width, again.height) == (new.width, new.height),
          "projector_for_info(_info.json fields) rebuilds the same projector (for knoxbuild)")
    inside_region = sum(1 for la, lo, _x, _y in out_pts
                        if 0 <= new.to_px(la, lo)[0] < new.width
                        and 0 <= new.to_px(la, lo)[1] < new.height)
    print(f"  ({inside_region}/{len(out_pts)} random real-box points land on the canvas)")

    # 3. features ------------------------------------------------------------------------
    def ll(x, y):
        return tuple(float(v) for v in region.city_latlon(x, y))

    def ring(cx, cy, hw, hh):
        return [ll(cx - hw, cy - hh), ll(cx + hw, cy - hh), ll(cx + hw, cy + hh),
                ll(cx - hw, cy + hh), ll(cx - hw, cy - hh)]

    nixa = region.town("nixa")
    kx, ky = nixa.centre
    rb = nixa.R + 0.4 * nixa.D                  # in the band, east of the centre
    rz = nixa.Z + 8.0                           # just off the zone, east of the centre
    feats = [
        OSMFeature(1, "way", {"building": "yes"}, ring(10000, 10000, 6, 5)),      # canvas
        OSMFeature(2, "way", {"building": "yes"}, ring(20995, 9000, 20, 8)),      # canvas edge
        OSMFeature(3, "way", {"building": "house"}, ring(kx, ky, 6, 4)),          # town
        OSMFeature(4, "way", {"building": "house"}, ring(kx + 1, ky, 5, 4)),      # overlaps 3, smaller
        OSMFeature(5, "way", {"building": "yes"}, ring(kx + 300, ky, 20, 15)),    # town, big
        OSMFeature(6, "way", {"highway": "primary"},
                   [ll(kx, 20000), ll(kx, ky), ll(kx + 700, ky + 1000)]),        # into Nixa
        OSMFeature(7, "way", {"highway": "residential"},
                   [ll(1000, 1000), ll(2000, 1500)]),                            # canvas
        OSMFeature(8, "node", {"amenity": "cafe"}, [ll(kx, ky)]),
        OSMFeature(9, "way", {"building": "yes"}, ring(kx + rb, ky, 20, 15)),     # band
        OSMFeature(10, "way", {"building": "yes"}, ring(-3000, 5000, 7, 5)),      # off the zones
        OSMFeature(11, "way", {"highway": "track"},
                   [ll(-3000, 5000), ll(-4000, 6200)]),                          # off the zones
        OSMFeature(12, "way", {"building": "yes"}, ring(kx + rz, ky, 15, 10)),    # zone edge
    ]
    out, stats = warp.prepare_features(feats, new)
    by_id = {f.osm_id: f for f in out}
    print(f"  stats {stats}")
    check(by_id[1] is feats[0] and by_id[7] is feats[6] and by_id[8] is feats[7],
          "canvas building, canvas road and a node come back as the same objects")
    check(by_id[10] is feats[9] and by_id[11] is feats[10] and by_id[2] is feats[1],
          "a building and a road off the zones, and one on the canvas edge, come back as they are")
    a = np.array([new.to_px(*p) for p in by_id[2].geometry])
    b = np.array([old.to_px(*p) for p in feats[1].geometry]) + [new.ox, new.oy]
    check(float(np.abs(a - b).max()) < 1e-6,
          f"canvas-edge building drawn exactly where the city drew it (max {np.abs(a - b).max():.2e})")
    a = np.array([new.to_px(*p) for p in by_id[12].geometry])
    rx_, ry_ = region.city_px(np.array([p[0] for p in feats[11].geometry]),
                              np.array([p[1] for p in feats[11].geometry]))
    b = np.column_stack([rx_, ry_]) + [new.ox, new.oy]
    kept = sum(1 for p, q in zip(by_id[12].geometry, feats[11].geometry) if p == q)
    check(float(np.abs(a - b).max()) < 1e-6 and 0 < kept < len(feats[11].geometry),
          f"a building hanging into a zone keeps its real footprint (max {np.abs(a - b).max():.2e}; "
          f"{kept} vertices off the zone keep their own lat/lon)")
    check(4 not in by_id and 3 in by_id, "of two overlapping town buildings the larger stays")
    from shapely.geometry import Polygon
    poly = Polygon([new.to_px(*p) for p in by_id[3].geometry])
    want = np.array(region.forward(kx, ky)) + [new.ox, new.oy]
    got = np.array([poly.centroid.x, poly.centroid.y])
    minx, miny, maxx, maxy = poly.bounds
    check(float(np.hypot(*(got - want))) < 0.05,
          f"town building centred on forward(centroid) (off {np.hypot(*(got - want)):.3f})")
    check(min(maxx - minx, maxy - miny) >= 9 - 1e-6,
          f"town building grown to a 9 m short side ({maxx - minx:.2f} x {maxy - miny:.2f})")
    big = Polygon([new.to_px(*p) for p in by_id[5].geometry])
    bx0, by0, bx1, by1 = big.bounds
    scale = (bx1 - bx0) / 40.0
    smin, _ = region.sigma(kx + 300, ky)
    check(abs(scale - 0.7) < 1e-6 and abs(smin - 0.5) < 1e-12,
          f"big town building drawn at clip(smallest singular value {smin:.3f}, 0.7, 1.0) = {scale:.4f}")
    band = Polygon([new.to_px(*p) for p in by_id[9].geometry])
    bx0, by0, bx1, by1 = band.bounds
    scale = (bx1 - bx0) / 40.0
    smin, smax = region.sigma(kx + rb, ky)
    want_sc = min(max(smin, 0.7), 1.0)
    check(abs(scale - want_sc) < 1e-6 and want_sc < smax,
          f"band building drawn at clip(smallest singular value, 0.7, 1.0) = {scale:.4f} "
          f"(singular values {smin:.3f}, {smax:.3f}): never stretched")
    road = by_id[6]
    rx, ry = region.city_px(np.array([p[0] for p in road.geometry]),
                            np.array([p[1] for p in road.geometry]))
    seg = np.hypot(np.diff(rx), np.diff(ry))
    near = warp.segments_near_zones(region, rx[:-1], ry[:-1], rx[1:], ry[1:])
    check(len(road.geometry) > 3 and float(seg[near].max()) <= 20.0 + 1e-6,
          f"road into a town's zone densified: {len(road.geometry)} points, longest "
          f"segment reaching the zone {seg[near].max():.2f} m")
    check(all(p in road.geometry for p in feats[5].geometry),
          "the road's own vertices are all still there")

    # 4. rasters ---------------------------------------------------------------------------
    gbox = new.latlon_bbox()
    gh, gw = 400, 500                       # about 105 x 101 m cells
    grid = (np.arange(gh)[:, None] * 1000 + np.arange(gw)[None, :]).astype("int32")
    pic = warp.sample_grid(grid, gbox, new, new.width // 64, new.height // 64, nearest=True)
    bad = same = total = 0
    pitch_x, pitch_y = new.width / pic.shape[1], new.height / pic.shape[0]
    for r in range(0, pic.shape[0], 5):
        for c in range(0, pic.shape[1], 5):
            px, py = (c + 0.5) * pitch_x, (r + 0.5) * pitch_y
            la, lo = new.to_latlon(px, py)
            gr = min(gh - 1, max(0, int(round((gbox[2] - la) / (gbox[2] - gbox[0]) * gh - 0.5))))
            gc = min(gw - 1, max(0, int(round((lo - gbox[1]) / (gbox[3] - gbox[1]) * gw - 0.5))))
            v = int(pic[r, c])
            total += 1
            same += v == int(grid[gr, gc])
            if abs(v // 1000 - gr) > 1 or abs(v % 1000 - gc) > 1:
                bad += 1
    check(bad == 0, f"raster sampled through the inverse warp: {same}/{total} on the exact "
                    f"cell, {bad} more than one cell off")

    print("OK" if not FAILS else f"FAILED: {len(FAILS)}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
