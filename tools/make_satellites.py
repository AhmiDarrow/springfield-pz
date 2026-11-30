"""Quarter-scale (or smaller) towns sitting just outside Springfield.

Streets, woods, and water are scaled toward the town center. The scale is
never larger than 1:4, and a town whose quarter-size copy would still be
longer than 1000 m is shrunk further so it stays a satellite. Buildings move
with the streets, then grow until the short side is at least 9 m, and any
that overlap are dropped, largest first. A 4 m/tile render would leave houses
too small to walk into; this keeps the town small and the rooms usable.

Fantastic Caverns is not scaled. It is the real site, cropped to a small box
north of the city.

The scaled features are written as that map's KnoxMap OSM cache. Generate
with fill_gaps off so a full-size building download is not pasted back on.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
PBF = KNOX / "cache" / "extracts" / "us_missouri.osm.pbf"
OUT = KNOX / "output"
BOUNDS = ROOT / "bounds" / "satellites.json"

# Springfield city map, cells 0..82. North is low Y.
CITY_BBOX = (37.0887889, -93.4132228, 37.2769839, -93.1784958)
CITY_ROT = 1.3131578246131976
CITY_CELLS = 83
CELL = 256

MAX_SCALE = 0.25
# A quarter of a 10 km town is 2.5 km of tiles. Larger than that, shrink more.
MAX_LONG_M = 2500.0
MIN_BUILDING_M = 9.0
# A real house scaled to 1:4 is about 2–4 m. Only a clipped scrap is under 1 m.
SLIVER_M = 1.0
PAD_M = 30.0

# side is which outside edge the town sits on. Order along an edge is
# west-to-east or north-to-south, matching where the real town is.
TOWNS = [
    ("SgfBattlefield", "Battlefield", "Battlefield, Missouri", "south"),
    ("SgfNixa", "Nixa", "Nixa, Missouri", "south"),
    ("SgfOzark", "Ozark", "Ozark, Missouri", "south"),
    ("SgfWillard", "Willard", "Willard, Missouri", "west"),
    ("SgfRepublic", "Republic", "Republic, Missouri", "west"),
    ("SgfStrafford", "Strafford", "Strafford, Missouri", "east"),
    ("SgfRogersville", "Rogersville", "Rogersville, Missouri", "east"),
]

# south, west, north, east. About 1 km across the show-cave grounds.
CAVERNS = {
    "map": "SgfCaverns",
    "title": "Fantastic Caverns",
    "side": "north",
    "scale": 1.0,
    "bbox": (37.2830, -93.3660, 37.2935, -93.3510),
}


def _log(msg: str) -> None:
    print(msg, flush=True)


def nominatim_bbox(query: str) -> tuple[float, float, float, float]:
    """(south, west, north, east) for a Missouri city or town."""
    params = urllib.parse.urlencode({
        "q": query,
        "format": "jsonv2",
        "limit": "8",
        "countrycodes": "us",
        "addressdetails": "1",
    })
    req = urllib.request.Request(
        "https://nominatim.openstreetmap.org/search?" + params,
        headers={"User-Agent": "SpringfieldPZ/1.0 (local Project Zomboid map)"},
    )
    with urllib.request.urlopen(req, timeout=40) as resp:
        rows = json.loads(resp.read().decode("utf-8"))
    best = None
    rejected = []
    for row in rows:
        addr = row.get("address") or {}
        if addr.get("state") not in ("Missouri", "MO"):
            rejected.append(f"{row.get('type')} {row.get('display_name')} not Missouri")
            continue
        if row.get("type") not in ("city", "town", "village", "administrative", "hamlet"):
            rejected.append(f"{row.get('type')} {row.get('display_name')} skipped type")
            continue
        south, north, west, east = (float(v) for v in row["boundingbox"])
        # Nominatim boundingbox is min lat, max lat, min lon, max lon.
        if north < south:
            south, north = north, south
        if east < west:
            west, east = east, west
        height = (north - south) * 111320.0
        width = (east - west) * 111320.0 * math.cos(math.radians((south + north) / 2))
        area = width * height / 1e6
        if area < 0.4 or area > 200:
            rejected.append(f"{row.get('type')} {area:.0f} km2 {row.get('display_name')}")
            continue
        rank = {"city": 0, "town": 1, "village": 2, "hamlet": 3, "administrative": 4}
        score = (rank.get(row.get("type"), 9), area)
        if best is None or score < best[0]:
            best = (score, (south, west, north, east), row.get("display_name"), area)
    if best is None:
        raise RuntimeError(
            f"no Missouri town bbox for {query!r}: {'; '.join(rejected) or 'no rows'}")
    _log(f"  nominatim {query}: {best[2]}  {best[3]:.1f} km2")
    return best[1]


class Meters:
    def __init__(self, lat0: float, lon0: float):
        self.lat0 = lat0
        self.lon0 = lon0
        self.mlat = 111320.0
        self.mlon = 111320.0 * math.cos(math.radians(lat0))

    def to_m(self, lat: float, lon: float) -> tuple[float, float]:
        return ((lon - self.lon0) * self.mlon, (lat - self.lat0) * self.mlat)

    def to_ll(self, x: float, y: float) -> tuple[float, float]:
        return (self.lat0 + y / self.mlat, self.lon0 + x / self.mlon)


def _is_pair(value) -> bool:
    return (isinstance(value, (list, tuple)) and len(value) >= 2
            and isinstance(value[0], (int, float))
            and isinstance(value[1], (int, float))
            and not isinstance(value[0], bool))


def parts_of(feat) -> list[list[tuple[float, float]]]:
    """Each ring or line on a feature, as (lat, lon) points."""
    geom = feat.geometry or []
    if geom:
        head = geom[0]
        if _is_pair(head):
            return [list(geom)]
        if isinstance(head, (list, tuple)) and head and _is_pair(head[0]):
            return [list(ring) for ring in geom if ring]
    rings = []
    for role, ring in feat.role_geoms or []:
        if role == "inner" or not ring:
            continue
        rings.append(list(ring))
    return rings


def _closed(pts: list[tuple[float, float]]) -> bool:
    return len(pts) >= 4 and pts[0] == pts[-1]


def clip_part(pts, box, area: bool = False):
    """Pieces of a line or ring that sit inside the town box.

    `box` is (west, south, east, north). A building is clipped as an area
    even when the ring was not explicitly closed.
    """
    from shapely.geometry import LineString, Polygon, box as sbox

    if len(pts) < 2:
        return []
    xy = [(lon, lat) for lat, lon in pts]
    region = sbox(box[0], box[1], box[2], box[3])
    try:
        if area or _closed(pts):
            if xy[0] != xy[-1]:
                xy = xy + [xy[0]]
            geom = Polygon(xy)
            if not geom.is_valid:
                geom = geom.buffer(0)
            cut = geom.intersection(region)
        else:
            cut = LineString(xy).intersection(region)
    except Exception:
        return []
    out = []

    def take(g) -> None:
        if g.is_empty:
            return
        kind = g.geom_type
        if kind == "Polygon":
            ring = [(lat, lon) for lon, lat in g.exterior.coords]
            if len(ring) >= 4:
                out.append(ring)
        elif kind == "LineString":
            ring = [(lat, lon) for lon, lat in g.coords]
            if len(ring) >= 2:
                out.append(ring)
        elif kind in ("MultiPolygon", "MultiLineString", "GeometryCollection"):
            for part in g.geoms:
                take(part)

    take(cut)
    return out


def is_building(tags: dict) -> bool:
    value = tags.get("building")
    return bool(value) and value not in ("no", "entrance")


def short_side(ring, meters: Meters) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for lat, lon in ring:
        x, y = meters.to_m(lat, lon)
        xs.append(x)
        ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def expand_ring(ring, meters: Meters):
    """Grow a building until its short side is walkable. None if it is a sliver."""
    minx, miny, maxx, maxy = short_side(ring, meters)
    width = maxx - minx
    height = maxy - miny
    short = min(width, height)
    if short < SLIVER_M or short == 0:
        return None
    if short >= MIN_BUILDING_M:
        return ring
    factor = MIN_BUILDING_M / short
    cx = (minx + maxx) / 2
    cy = (miny + maxy) / 2
    grown = []
    for lat, lon in ring:
        x, y = meters.to_m(lat, lon)
        grown.append(meters.to_ll(cx + (x - cx) * factor, cy + (y - cy) * factor))
    return grown


def scale_town(features, bbox, scale: float):
    """Clip to the town, scale toward its center, and thin overlapping buildings."""
    from shapely.geometry import Polygon

    south, west, north, east = bbox
    lat0 = (south + north) / 2
    lon0 = (west + east) / 2
    meters = Meters(lat0, lon0)
    # shapely box is minx, miny, maxx, maxy = west, south, east, north
    box = (west, south, east, north)
    kept_buildings = []
    others = []
    slivers = 0
    next_id = -1

    def emit(tags, ring, building: bool) -> None:
        nonlocal next_id
        from generator.osm import OSMFeature
        feat = OSMFeature(next_id, "way", dict(tags), list(ring))
        next_id -= 1
        (kept_buildings if building else others).append(feat)

    for feat in features:
        tags = feat.tags or {}
        building = is_building(tags)
        for part in parts_of(feat):
            for ring in clip_part(part, box, area=building):
                moved = [meters.to_ll(*_mul(meters.to_m(lat, lon), scale))
                         for lat, lon in ring]
                if building:
                    moved = expand_ring(moved, meters)
                    if not moved:
                        slivers += 1
                        continue
                emit(tags, moved, building)

    before = len(kept_buildings)
    buildings = _drop_overlaps(kept_buildings, meters)
    _log(f"  buildings kept {len(buildings)} of {before} "
         f"({slivers} scraps dropped, {before - len(buildings)} overlaps dropped)")
    return buildings + others, meters


def building_core(features, admin):
    """The box around the buildings, so city-limit farmland is not scaled in.

    A 2% trim drops a handful of outlying sheds. Fewer than 40 buildings
    keeps the admin box.
    """
    lats, lons = [], []
    for feat in features:
        if not is_building(feat.tags or {}):
            continue
        pts = [p for part in parts_of(feat) for p in part]
        if not pts:
            continue
        lats.append(sum(p[0] for p in pts) / len(pts))
        lons.append(sum(p[1] for p in pts) / len(pts))
    if len(lats) < 40:
        return admin
    lats.sort()
    lons.sort()

    def pct(vals, p):
        return vals[int(round((len(vals) - 1) * p))]

    south, north = pct(lats, 0.02), pct(lats, 0.98)
    west, east = pct(lons, 0.02), pct(lons, 0.98)
    pad_lat = 80.0 / 111320.0
    pad_lon = 80.0 / (111320.0 * math.cos(math.radians((south + north) / 2)))
    return (south - pad_lat, west - pad_lon, north + pad_lat, east + pad_lon)


def _mul(xy, scale: float) -> tuple[float, float]:
    return (xy[0] * scale, xy[1] * scale)


def _drop_overlaps(buildings, meters: Meters):
    from shapely.geometry import Polygon

    ranked = []
    for feat in buildings:
        ring = [(meters.to_m(lat, lon)) for lat, lon in feat.geometry]
        if len(ring) < 4:
            continue
        poly = Polygon(ring)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty or poly.area < 20:
            continue
        ranked.append((poly.area, poly, feat))
    ranked.sort(key=lambda item: -item[0])
    kept_geom = []
    kept = []
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    step = 16.0

    def cells_for(poly):
        minx, miny, maxx, maxy = poly.bounds
        for ix in range(int(math.floor(minx / step)), int(math.floor(maxx / step)) + 1):
            for iy in range(int(math.floor(miny / step)), int(math.floor(maxy / step)) + 1):
                yield ix, iy

    for _area, poly, feat in ranked:
        hit = False
        seen = set()
        for key in cells_for(poly):
            for index in buckets.get(key, ()):
                if index in seen:
                    continue
                seen.add(index)
                if kept_geom[index].intersects(poly):
                    hit = True
                    break
            if hit:
                break
        if hit:
            continue
        index = len(kept_geom)
        kept_geom.append(poly)
        kept.append(feat)
        for key in cells_for(poly):
            buckets[key].append(index)
    return kept


def selection_bbox(features, meters: Meters):
    xs, ys = [], []
    for feat in features:
        for lat, lon in feat.geometry or []:
            x, y = meters.to_m(lat, lon)
            xs.append(x)
            ys.append(y)
    if not xs:
        raise RuntimeError("scaled town has no geometry")
    # to_ll returns (lat, lon).
    south, west = meters.to_ll(min(xs) - PAD_M, min(ys) - PAD_M)
    north, east = meters.to_ll(max(xs) + PAD_M, max(ys) + PAD_M)
    return (south, west, north, east)


def _roundtrip(bbox):
    """The floats generate will see after JSON, so the cache box matches."""
    return tuple(json.loads(json.dumps(list(bbox))))


def write_cache(map_name: str, bbox, features) -> dict:
    from generator import osm, renderer
    from generator.rendering.projection import Projector

    bbox = _roundtrip(bbox)
    cover = _roundtrip(renderer.cover_bbox(*bbox, 1.0))
    map_dir = OUT / map_name
    map_dir.mkdir(parents=True, exist_ok=True)
    path = osm.cache_path(str(map_dir), f"{map_name}_turned")
    osm.save_cache(path, cover, features)
    proj = Projector.build(*bbox, 1.0)
    roads = sum(1 for f in features if f.tags.get("highway") or f.tags.get("railway"))
    buildings = sum(1 for f in features if is_building(f.tags))
    try:
        cache = Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        cache = str(path)
    return {
        "selection_bbox": list(bbox),
        "cover_bbox": list(cover),
        "cache": cache,
        "tiles": [proj.width, proj.height],
        "cells": [math.ceil(proj.width / CELL), math.ceil(proj.height / CELL)],
        "features": len(features),
        "buildings": buildings,
        "roads": roads,
    }


def pack(entries: list[dict], cavern_px: float | None) -> None:
    """Sit each town against the outside of cells 0..82. No gap cell, so
    you can walk out of Springfield into the town. Towns on the same edge
    do not have to touch each other: the city connects them."""
    used: list[tuple[int, int, int, int]] = []  # x0, y0, x1, y1 exclusive

    def overlaps(x, y, w, h) -> bool:
        x1, y1 = x + w, y + h
        for ax, ay, bx, by in used:
            if x < bx and x1 > ax and y < by and y1 > ay:
                return True
        # The city itself.
        if x < CITY_CELLS and x1 > 0 and y < CITY_CELLS and y1 > 0:
            return True
        return False

    def claim(entry, x, y) -> bool:
        w, h = entry["cells"]
        if overlaps(x, y, w, h):
            return False
        used.append((x, y, x + w, y + h))
        entry["place_cell"] = [int(x), int(y)]
        return True

    by_side: dict[str, list[dict]] = defaultdict(list)
    for entry in entries:
        by_side[entry["side"]].append(entry)

    cursor = 0
    for entry in by_side["south"]:
        w, h = entry["cells"]
        if not claim(entry, cursor, CITY_CELLS):
            raise RuntimeError(f"no south room for {entry['map']}")
        cursor += w

    cursor = 0
    for entry in by_side["west"]:
        w, h = entry["cells"]
        if not claim(entry, -w, cursor):
            raise RuntimeError(f"no west room for {entry['map']}")
        cursor += h

    cursor = 0
    for entry in by_side["east"]:
        w, h = entry["cells"]
        if not claim(entry, CITY_CELLS, cursor):
            raise RuntimeError(f"no east room for {entry['map']}")
        cursor += h

    for entry in by_side["north"]:
        w, h = entry["cells"]
        prefer = 19 if cavern_px is None else int(cavern_px // CELL) - w // 2
        prefer = max(0, min(prefer, CITY_CELLS - w))
        if not claim(entry, prefer, -h):
            raise RuntimeError(f"no north room for {entry['map']}")


def _union(boxes):
    south = min(b[0] for b in boxes)
    west = min(b[1] for b in boxes)
    north = max(b[2] for b in boxes)
    east = max(b[3] for b in boxes)
    return (south, west, north, east)


def _feat_hits(feat, bbox) -> bool:
    south, west, north, east = bbox
    for lat, lon in feat.geometry or []:
        if south <= lat <= north and west <= lon <= east:
            return True
    return False


def load_roofs(bbox):
    """Microsoft roofprints for the whole ring of towns, fetched once."""
    from generator import msbuildings, overture

    path = OUT / "_metro_microsoft.json.gz"
    rows = msbuildings.load_cache(str(path), bbox)
    if rows is None:
        _log("downloading Microsoft roofprints for the towns around Springfield")
        rows = msbuildings.fetch(*bbox)
        msbuildings.save_cache(str(path), bbox, rows)
        _log(f"  {len(rows)} roofs")
    else:
        _log(f"Microsoft roofs cached: {len(rows)}")
    return overture.to_features(rows)


def add_roofs(features, bbox, roofs):
    """Roofs inside this town that OpenStreetMap did not already draw."""
    from generator import overture

    inside = [feat for feat in roofs if _feat_hits(feat, bbox)]
    extra = overture.only_missing(inside, features)
    _log(f"  roofs added {len(extra)} (of {len(inside)} in the town box)")
    return features + extra


def prepare() -> dict:
    os.environ["KNOXMAP_PBF_FILE"] = str(PBF)
    sys.path.insert(0, str(KNOX))
    from generator.extract import features as read_features
    from generator.rendering.projection import Projector

    if not PBF.is_file():
        raise SystemExit(f"missing extract {PBF}")

    city = Projector.build(*CITY_BBOX, 1.0, CITY_ROT)
    admins = []
    for map_name, title, query, side in TOWNS:
        _log(f"{title}: looking up bounds")
        admins.append((map_name, title, side, nominatim_bbox(query)))
        time.sleep(1.1)
    union = _union([box for _n, _t, _s, box in admins] + [CAVERNS["bbox"]])
    roofs = load_roofs(union)
    entries = []
    for map_name, title, side, admin in admins:
        _log(f"{title}: reading OpenStreetMap")
        raw = read_features(*admin)
        raw = add_roofs(raw, admin, roofs)
        bbox = building_core(raw, admin)
        south, west, north, east = bbox
        lat0 = (south + north) / 2
        height = (north - south) * 111320.0
        width = (east - west) * 111320.0 * math.cos(math.radians(lat0))
        long_m = max(width, height)
        scale = min(MAX_SCALE, MAX_LONG_M / long_m if long_m else MAX_SCALE)
        _log(f"{title}: built-up {width:.0f} x {height:.0f} m, "
             f"scale 1:{1/scale:.1f}, {len(raw)} features")
        scaled, meters = scale_town(raw, bbox, scale)
        sel = selection_bbox(scaled, meters)
        info = write_cache(map_name, sel, scaled)
        info.update({
            "map": map_name,
            "title": title,
            "side": side,
            "scale": scale,
            "real_bbox": list(bbox),
            "real_size_m": [round(width), round(height)],
        })
        entries.append(info)
        _log(f"{title}: {info['buildings']} buildings, {info['roads']} roads, "
             f"{info['tiles'][0]}x{info['tiles'][1]} tiles, cache written")

    _log("Fantastic Caverns: reading the real site")
    cs, cw, cn, ce = CAVERNS["bbox"]
    raw = add_roofs(read_features(cs, cw, cn, ce), CAVERNS["bbox"], roofs)
    scaled = _caverns_unscaled(raw, CAVERNS["bbox"])
    sel = _bbox_of(scaled)
    info = write_cache(CAVERNS["map"], sel, scaled)
    clat = (cs + cn) / 2
    clon = (cw + ce) / 2
    cpx, _cpy = city.to_px(clat, clon)
    info.update({
        "map": CAVERNS["map"],
        "title": CAVERNS["title"],
        "side": "north",
        "scale": 1.0,
        "real_bbox": list(CAVERNS["bbox"]),
        "real_size_m": [round((ce - cw) * 111320.0 * math.cos(math.radians(clat))),
                        round((cn - cs) * 111320.0)],
    })
    entries.append(info)
    _log(f"Fantastic Caverns: {info['buildings']} buildings, {info['roads']} roads, "
         f"{info['tiles'][0]}x{info['tiles'][1]} tiles")

    pack(entries, cpx)
    payload = {
        "version": 1,
        "note": (
            "Streets are at most 1:4, and shorter when a quarter of the real "
            "town would still be over 2500 m. OpenStreetMap and Microsoft "
            "roofs are scaled together. Buildings are at least 9 m on the "
            "short side so they can be walked into. Fantastic Caverns is "
            "full size. place_cell is the lot cell where that map's cell 0,0 "
            "is copied. Springfield stays cells 0..82. North and west use "
            "negative cells. Do not generate SpringfieldMO again for this."
        ),
        "city_cells": [0, 0, CITY_CELLS - 1, CITY_CELLS - 1],
        "towns": entries,
    }
    BOUNDS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _log(f"wrote {BOUNDS}")
    return payload


def _caverns_unscaled(features, bbox):
    """Clip the real site. Do not shrink it and do not grow its buildings."""
    from generator.osm import OSMFeature

    south, west, north, east = bbox
    box = (west, south, east, north)
    out = []
    next_id = -1
    for feat in features:
        tags = feat.tags or {}
        for part in parts_of(feat):
            for ring in clip_part(part, box):
                out.append(OSMFeature(next_id, "way", dict(tags), list(ring)))
                next_id -= 1
    return out


def _bbox_of(features):
    lats, lons = [], []
    for feat in features:
        for lat, lon in feat.geometry or []:
            lats.append(lat)
            lons.append(lon)
    if not lats:
        raise RuntimeError("caverns clip is empty")
    # Pad in degrees, about PAD_M.
    dlat = PAD_M / 111320.0
    dlon = PAD_M / (111320.0 * math.cos(math.radians(sum(lats) / len(lats))))
    return (min(lats) - dlat, min(lons) - dlon, max(lats) + dlat, max(lons) + dlon)


def main() -> None:
    # The old stitched map's pipeline: it writes the main checkout's KnoxMap output and
    # the Workshop map. The metro rebuild places its one region with place_metro.py.
    # Refused on the metro map (tools/metro_region.json present) and with SPRINGFIELD_REBUILD=1.
    _os = __import__("os")
    __import__("sys").path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    __import__("lots_target").refuse_old_map_tool("make_satellites.py")
    prepare()


if __name__ == "__main__":
    main()
