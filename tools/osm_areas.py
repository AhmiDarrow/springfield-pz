"""OSM land use from KnoxMap's caches, in live world tiles.

KnoxMap projected each map with UTM (WGS84) and turned it by a few degrees so
its street grid runs along the tiles (knoxmap generator/rendering/
projection.py, Projector). This is the same projection, written out here
because KnoxMap's virtualenv ships pyproj without its Python files.

Metro map (tools/metro_region.json present): every ring is densified to a
vertex every 20 m and each vertex goes through metro_warp's latlon_to_world,
the same warp the generator gave the roads, so an area is right inside and
outside the city. Old stitched map: live tile = KnoxMap pixel + the town's
place_cell (satellites) + the origin shift.

    py -3 -I tools/osm_areas.py                 write output/osm_areas.json and print a summary
    py -3 -I tools/osm_areas.py --old-caches    metro map without SpringfieldMetro's cache:
                                                use the old maps' caches (else it refuses)
    py -3 -I tools/osm_areas.py --at LAT LON    where a point lands (live tile and cell)

Kinds exported: trailer_park, farmyard, farmland, meadow, rural (residential=rural),
orchard, and building=static_caravan footprints.
"""
from __future__ import annotations

import gzip
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap" / "output"
OUT = ROOT / "output" / "osm_areas.json"
CELL = 300           # KnoxMap rounds its bitmap up to 300-tile cells
SHIFT = (160 * 256, 156 * 256)   # city canvas tile 0,0 in live tiles (both maps)
DENSIFY_M = 20.0                 # metro: a vertex every 20 m before warping, as the generator does
sys.path.insert(0, str(Path(__file__).resolve().parent))


def utm(lat: float, lon: float, zone: int) -> tuple[float, float]:
    """WGS84 -> UTM north (Krueger series), metres."""
    a, f, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    n = f / (2 - f)
    A = a / (1 + n) * (1 + n * n / 4 + n ** 4 / 64)
    al = (n / 2 - 2 * n * n / 3 + 5 * n ** 3 / 16, 13 * n * n / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240)
    phi = math.radians(lat)
    lam = math.radians(lon - (-183 + 6 * zone))
    c = 2 * math.sqrt(n) / (1 + n)
    t = math.sinh(math.atanh(math.sin(phi)) - c * math.atanh(c * math.sin(phi)))
    xi = math.atan2(t, math.cos(lam))
    eta = math.atanh(math.sin(lam) / math.sqrt(1 + t * t))
    E = 500000 + k0 * A * (eta + sum(al[j] * math.cos(2 * (j + 1) * xi) * math.sinh(2 * (j + 1) * eta) for j in range(3)))
    N = k0 * A * (xi + sum(al[j] * math.sin(2 * (j + 1) * xi) * math.cosh(2 * (j + 1) * eta) for j in range(3)))
    return E, N


class Proj:
    """KnoxMap's Projector.build / to_px."""

    def __init__(self, info: dict):
        b = info["bbox"]
        self.mpt = info.get("meters_per_tile", 1.0)
        self.rot = info.get("rotation", 0.0) or 0.0
        lon_c = (b["west"] + b["east"]) / 2
        self.zone = int((lon_c + 180) / 6) + 1
        corners = [(b["south"], b["west"]), (b["south"], b["east"]), (b["north"], b["east"]), (b["north"], b["west"])]
        xs, ys = zip(*(utm(la, lo, self.zone) for la, lo in corners))
        tw = max(CELL, math.ceil((max(xs) - min(xs)) / self.mpt / CELL) * CELL)
        th = max(CELL, math.ceil((max(ys) - min(ys)) / self.mpt / CELL) * CELL)
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.w, self.h = tw, th
        self.min_x = cx - tw * self.mpt / 2
        self.min_y = cy - th * self.mpt / 2

    def px(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = utm(lat, lon, self.zone)
        if self.rot:
            cx = self.min_x + self.w * self.mpt / 2
            cy = self.min_y + self.h * self.mpt / 2
            a = math.radians(self.rot)
            dx, dy = x - cx, y - cy
            x = cx + dx * math.cos(a) - dy * math.sin(a)
            y = cy + dx * math.sin(a) + dy * math.cos(a)
        return (x - self.min_x) / self.mpt, self.h - (y - self.min_y) / self.mpt


def maps() -> list[tuple[str, str, Proj, tuple[int, int], float]]:
    """(map name, town title or None, projector, live offset, tiles per real metre).
    The first is always the city (its frame is the same on both maps). On the metro
    map it is the only one: export() warps everything through metro_warp instead."""
    import lots_target
    out = [("SpringfieldMO", None, Proj(lots_target.CITY_INFO), SHIFT, 1.0)]
    if lots_target.is_metro():
        return out
    sat = json.loads((ROOT / "bounds" / "satellites.json").read_text(encoding="utf-8"))
    for t in sat["towns"]:
        m = t["map"]
        p = KNOX / m / f"{m}_info.json"
        if not p.exists():
            continue
        info = json.loads(p.read_text())
        ox, oy = t["place_cell"]
        out.append((m, t["title"], Proj(info), (ox * 256 + SHIFT[0], oy * 256 + SHIFT[1]), t.get("scale", 1.0)))
    return out


def classify(tags: dict) -> str | None:
    if tags.get("residential") == "trailer_park" or tags.get("landuse") == "trailer_park":
        return "trailer_park"
    name = (tags.get("name") or "").lower()
    if tags.get("landuse") == "residential" and any(w in name for w in ("mobile home", "trailer", "manufactured")):
        return "trailer_park"
    if tags.get("building") == "static_caravan":
        return "static_caravan"
    if tags.get("residential") == "rural":
        return "rural"
    lu = tags.get("landuse")
    if lu in ("farmyard", "farmland", "meadow", "orchard"):
        return lu
    return None


def rings(f: dict) -> list:
    """Outer rings of a cached feature, as [lat, lon] lists. A way carries its
    points in 'geometry'; a relation carries (role, points) in 'role_geoms'."""
    out = []
    g = f.get("geometry")
    if isinstance(g, list) and len(g) >= 3 and isinstance(g[0], (list, tuple)):
        out.append(g)
    for rg in f.get("role_geoms") or []:
        if isinstance(rg, (list, tuple)) and len(rg) == 2 and rg[0] in ("outer", "") and len(rg[1]) >= 3:
            out.append(rg[1])
        elif isinstance(rg, dict) and rg.get("role") in ("outer", "") and len(rg.get("geometry") or []) >= 3:
            out.append(rg["geometry"])
    return out


def _densify(ring: list) -> list:
    """[lat, lon] ring with a vertex at least every DENSIFY_M metres."""
    out = []
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        out.append((a[0], a[1]))
        if i == len(ring) - 1 and (a[0], a[1]) == (ring[0][0], ring[0][1]):
            break
        dy = (b[0] - a[0]) * 111_320.0
        dx = (b[1] - a[1]) * 111_320.0 * math.cos(math.radians(a[0]))
        n = int(math.hypot(dx, dy) // DENSIFY_M)
        for k in range(1, n + 1):
            t = k / (n + 1)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _warp(points: list) -> list:
    """[(lat, lon)] -> [(x, y)] live tiles through the metro warp."""
    import lots_target
    region = lots_target.metro()
    try:
        import numpy as np
        lat = np.array([q[0] for q in points], dtype=float)
        lon = np.array([q[1] for q in points], dtype=float)
        xs, ys = region.latlon_to_world(lat, lon)
        xs, ys = np.atleast_1d(np.asarray(xs, dtype=float)), np.atleast_1d(np.asarray(ys, dtype=float))
        if xs.shape == lat.shape and ys.shape == lat.shape:
            return list(zip(xs.tolist(), ys.tolist()))
    except Exception:
        pass
    return [tuple(map(float, region.latlon_to_world(la, lo))) for la, lo in points]


def metro_sources(old_caches: bool = False) -> list[Path]:
    """OSM cache for the metro map: the SpringfieldMetro project's own
    (generate_metro.py writes it). Without it this refuses (SystemExit) rather than
    write an empty or partial output/osm_areas.json over the last one. old_caches
    (--old-caches) takes the old maps' caches (city and towns) instead."""
    import lots_target
    proj = lots_target.knox_project()
    own = proj / f"{proj.name}_turned_osm.json.gz"
    if own.exists():
        return [own]
    if old_caches:
        found = sorted(KNOX.glob("*/*_turned_osm.json.gz"))
        if found:
            return found
    raise SystemExit(f"REFUSED: metro map: no OSM cache {own} (run tools/generate_metro.py first); "
                     f"{OUT} left as it is")


def export_metro(old_caches: bool = False) -> dict:
    import lots_target
    x0, y0, x1, y1 = lots_target.region_world()
    sources = metro_sources(old_caches)
    found = []
    seen = set()
    for cache in sources:
        data = json.load(gzip.open(cache))
        for f in data["features"]:
            tags = f.get("tags") or f.get("properties") or {}
            kind = classify(tags)
            if not kind:
                continue
            for ring in rings(f):
                if len(ring) < 3:
                    continue
                key = (f.get("osm_id"), kind, round(ring[0][0], 7), round(ring[0][1], 7))
                if key in seen:     # the old maps' caches overlap
                    continue
                seen.add(key)
                pts = _warp(_densify(ring))
                mx = sum(q[0] for q in pts) / len(pts)
                my = sum(q[1] for q in pts) / len(pts)
                if not (x0 <= mx < x1 and y0 <= my < y1):
                    continue
                town = lots_target.town_at(mx, my, include_caverns=True)
                found.append({"kind": kind, "town": town.title if town else None, "name": tags.get("name"),
                              "osm_id": f.get("osm_id"),
                              "points": [[round(x, 1), round(y, 1)] for x, y in pts]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(found))
    return {"count": len(found), "sources": [str(c) for c in sources]}


def export(old_caches: bool = False) -> dict:
    import lots_target
    if lots_target.is_metro():
        return export_metro(old_caches)
    found = []
    for name, town, proj, (ox, oy), scale in maps():
        cache = KNOX / name / f"{name}_turned_osm.json.gz"
        if not cache.exists():
            continue
        data = json.load(gzip.open(cache))
        for f in data["features"]:
            tags = f.get("tags") or f.get("properties") or {}
            kind = classify(tags)
            if not kind:
                continue
            for ring in rings(f):
                pts = []
                raw = []
                for lat, lon in ring:
                    x, y = proj.px(lat, lon)
                    raw.append((x, y))
                    pts.append([round(x + ox, 1), round(y + oy, 1)])
                # The OSM download reaches past the generated map; an area
                # whose middle is off this map is drawn by nothing.
                mx = sum(q[0] for q in raw) / len(raw)
                my = sum(q[1] for q in raw) / len(raw)
                if not (0 <= mx < proj.w and 0 <= my < proj.h):
                    continue
                if len(pts) >= 3:
                    found.append({"kind": kind, "town": town, "name": tags.get("name"), "osm_id": f.get("osm_id"),
                                  "points": pts})
    OUT.write_text(json.dumps(found))
    return {"count": len(found)}


def point_in(pt, poly) -> bool:
    x, y = pt
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def load() -> list:
    return json.loads(OUT.read_text()) if OUT.exists() else []


def areas_in_cell(cx: int, cy: int, kinds=None) -> list:
    """Areas whose bounding box touches the cell, with points made cell-local."""
    out = []
    for a in load():
        if kinds and a["kind"] not in kinds:
            continue
        xs = [p[0] for p in a["points"]]
        ys = [p[1] for p in a["points"]]
        if max(xs) < cx * 256 or min(xs) > cx * 256 + 256 or max(ys) < cy * 256 or min(ys) > cy * 256 + 256:
            continue
        b = dict(a)
        b["local"] = [[x - cx * 256, y - cy * 256] for x, y in a["points"]]
        out.append(b)
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["--at"]:
        import lots_target
        lat, lon = float(sys.argv[2]), float(sys.argv[3])
        X, Y = lots_target.latlon_to_world(lat, lon)
        print("live tile", round(X), round(Y), "cell", X / 256, Y / 256)
    else:
        print(export(old_caches="--old-caches" in sys.argv[1:]))
        from collections import Counter
        a = load()
        print(Counter((x["kind"], x["town"] or "city") for x in a).most_common(40))
        for x in a:
            if x["kind"] == "trailer_park":
                xs = [p[0] for p in x["points"]]
                ys = [p[1] for p in x["points"]]
                print("  trailer park", x["town"] or "city", x["name"], "cell", int(min(xs)) // 256, int(min(ys)) // 256,
                      "size", int(max(xs) - min(xs)), "x", int(max(ys) - min(ys)))
