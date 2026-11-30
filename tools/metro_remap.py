"""Carry hand-placed tiles of the old stitched map into the one-region metro map.

The old map was the city (city canvas tile + (40960, 39936), unchanged in the
metro map) plus eight satellite sheets. Each sheet was its own KnoxMap map:
real OpenStreetMap shrunk toward the town's centre (tools/make_satellites.py
scale_town: Meters(centre of real_bbox), to_m * scale), rendered with that
map's own Projector (its _info.json bbox and rotation), and its cell 0,0 copied
to live lot cell place_cell + origin_shift_cells (bounds/satellites.json).

So an old satellite tile goes back to the real place it stood for by:
    live tile - sheet origin  -> sheet pixel (tile centre, +0.5)
    sheet Projector.to_latlon -> shrunk lat/lon
    Meters: to_m / scale      -> real lat/lon
and from the real place into the metro map by metro_warp.latlon_to_world.
A tile inside the city canvas is unchanged (the warp is the identity there).

The old map's Lua (the positions being moved) is read from git at OLD_REV, the
last master before the metro rebuild was merged; the working tree holds the new
values. The sheets' _info.json files are read from the KnoxMap output if still on
disk. A sheet whose output is gone is read from tools/metro_remap_places.json
instead: the real place of each hand-placed tile that lay on it and each town bus
stop's real centre road, frozen from a run with every sheet on disk (they do not
depend on the warp). Pure Python + numpy; no pyproj (metro_warp.CityFrame is
KnoxMap's Projector in numpy).

    py -3 -I tools/metro_remap.py 45568 39168      one tile, old -> new
    py -3 -I tools/metro_remap.py --check          round trips and sheet sizes
    py -3 -I tools/metro_remap.py --table          write output/metro/remap_coords.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import metro_warp  # noqa: E402

# Last master before the metro rebuild merged: its Lua holds the old map's positions.
OLD_REV = "1e54bca6488f4c513dc130869622984aa6c4ecac"
SHEET_INFO_DIR = REPO / "tools" / "knoxmap" / "KnoxMap" / "output"
SATELLITES = REPO / "bounds" / "satellites.json"
PLACES = TOOLS / "metro_remap_places.json"
LOT = 256
CITY_OFFSET = (40960, 39936)
CITY_TILES = 21000
M_PER_DEG = 111320.0          # make_satellites.Meters


def in_city(x: float, y: float) -> bool:
    return (CITY_OFFSET[0] <= x < CITY_OFFSET[0] + CITY_TILES
            and CITY_OFFSET[1] <= y < CITY_OFFSET[1] + CITY_TILES)


@dataclass
class Sheet:
    """One old satellite sheet in the live frame of the old stitched map."""
    map: str
    title: str
    scale: float
    origin: tuple[int, int]
    size: tuple[int, int]
    frame: metro_warp.CityFrame
    lat0: float
    lon0: float

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (self.origin[0], self.origin[1],
                self.origin[0] + self.size[0], self.origin[1] + self.size[1])

    def contains(self, x: float, y: float) -> bool:
        x0, y0, x1, y1 = self.box
        return x0 <= x < x1 and y0 <= y < y1

    def _mlon(self) -> float:
        return M_PER_DEG * math.cos(math.radians(self.lat0))

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        """Real (lat, lon) of a continuous old live position on this sheet."""
        lat_s, lon_s = self.frame.to_latlon(x - self.origin[0], y - self.origin[1])
        lat_s, lon_s = float(lat_s), float(lon_s)
        mx = (lon_s - self.lon0) * self._mlon() / self.scale
        my = (lat_s - self.lat0) * M_PER_DEG / self.scale
        return self.lat0 + my / M_PER_DEG, self.lon0 + mx / self._mlon()

    def from_latlon(self, lat: float, lon: float) -> tuple[float, float]:
        """Old live position of a real place (make_satellites' forward path)."""
        mx = (lon - self.lon0) * self._mlon() * self.scale
        my = (lat - self.lat0) * M_PER_DEG * self.scale
        px, py = self.frame.to_px(self.lat0 + my / M_PER_DEG, self.lon0 + mx / self._mlon())
        return float(px) + self.origin[0], float(py) + self.origin[1]


_SHEETS: list[Sheet] | None = None
_GONE: list[tuple[str, tuple[int, int, int, int]]] = []    # (map, live box) of sheets with no output
_PLACES: dict | None = None
_REGION = None


def frozen() -> dict:
    """tools/metro_remap_places.json: {"tiles": {"x,y": {"latlon": ...}}, "roads": {stop: ...}}."""
    global _PLACES
    if _PLACES is None:
        _PLACES = (json.loads(PLACES.read_text(encoding="utf-8")) if PLACES.is_file()
                   else {"tiles": {}, "roads": {}})
    return _PLACES


def region():
    global _REGION
    if _REGION is None:
        _REGION = metro_warp.load()
    return _REGION


def sheets() -> list[Sheet]:
    global _SHEETS
    if _SHEETS is not None:
        return _SHEETS
    data = json.loads(SATELLITES.read_text(encoding="utf-8"))
    sx, sy = data["origin_shift_cells"]
    out = []
    _GONE.clear()
    for t in data["towns"]:
        info_path = SHEET_INFO_DIR / t["map"] / f"{t['map']}_info.json"
        if not info_path.is_file():
            px, py = t["place_cell"]
            tw, th = t["tiles"]
            x0, y0 = (px + sx) * LOT, (py + sy) * LOT
            _GONE.append((t["map"], (x0, y0, x0 + tw, y0 + th)))
            continue
        info = json.loads(info_path.read_text(encoding="utf-8"))
        b = info["bbox"]
        frame = metro_warp.CityFrame((b["south"], b["west"], b["north"], b["east"]),
                                     info.get("rotation", 0.0) or 0.0,
                                     info.get("meters_per_tile", 1.0))
        if (frame.width, frame.height) != (info["width_tiles"], info["height_tiles"]):
            raise SystemExit(f"{t['map']}: projector {frame.width}x{frame.height} != info "
                             f"{info['width_tiles']}x{info['height_tiles']}")
        px, py = t["place_cell"]
        rs, rw, rn, re_ = t["real_bbox"]
        out.append(Sheet(t["map"], t["title"], float(t["scale"]),
                         ((px + sx) * LOT, (py + sy) * LOT),
                         (int(info["width_tiles"]), int(info["height_tiles"])),
                         frame, (rs + rn) / 2.0, (rw + re_) / 2.0))
    _SHEETS = out
    return out


def sheet_at(x: float, y: float) -> Sheet | None:
    for s in sheets():
        if s.contains(x, y):
            return s
    return None


def old_latlon(x: float, y: float) -> tuple[float, float, str]:
    """(lat, lon, method) of an old live tile position (continuous)."""
    if in_city(x, y):
        lat, lon = region().city_latlon(x - CITY_OFFSET[0], y - CITY_OFFSET[1])
        return float(lat), float(lon), "city"
    s = sheet_at(x, y)
    if s is None:
        for name, (x0, y0, x1, y1) in _GONE:
            if x0 <= x < x1 and y0 <= y < y1:
                tile = (math.floor(x), math.floor(y))
                hit = frozen()["tiles"].get(f"{tile[0]},{tile[1]}")
                if hit is None or abs(x - tile[0] - 0.5) > 1e-9 or abs(y - tile[1] - 0.5) > 1e-9:
                    raise ValueError(f"old tile {x},{y} is on {name}, whose KnoxMap output is gone, "
                                     f"and is not in {PLACES.name}")
                lat, lon = hit["latlon"]
                return float(lat), float(lon), f"sheet-inverse:{name} (frozen: {PLACES.name})"
        raise ValueError(f"old tile {x},{y} is in no city or satellite sheet")
    lat, lon = s.to_latlon(x, y)
    return lat, lon, f"sheet-inverse:{s.map}@1:{1 / s.scale:.2f}"


def latlon_to_new(lat: float, lon: float) -> tuple[float, float]:
    X, Y = region().latlon_to_world(lat, lon)
    return float(X), float(Y)


def remap_tile(x: int, y: int) -> dict:
    """Old integer tile -> new integer tile, through the tile centre."""
    if in_city(x, y):
        lat, lon = region().city_latlon(x + 0.5 - CITY_OFFSET[0], y + 0.5 - CITY_OFFSET[1])
        return {"old": [x, y], "latlon": [round(float(lat), 7), round(float(lon), 7)],
                "new": [x, y], "method": "city (unchanged)"}
    lat, lon, method = old_latlon(x + 0.5, y + 0.5)
    X, Y = latlon_to_new(lat, lon)
    return {"old": [x, y], "latlon": [round(lat, 7), round(lon, 7)],
            "new": [int(math.floor(X)), int(math.floor(Y))], "method": method}


def place_tile(lat: float, lon: float) -> tuple[int, int]:
    X, Y = latlon_to_new(lat, lon)
    return int(math.floor(X)), int(math.floor(Y))


# ---- town centre roads (bus stops) ------------------------------------------------------

# A stop's real place (the town centre its ride time is measured to) and the sheet
# whose OpenStreetMap cache holds that town's roads. Each sheet cache is the real
# OSM shrunk by Meters * scale, so un-shrinking it gives the real roads exactly.
STOP_PLACES = {
    "sgf_battlefield": ("SgfBattlefield", 37.1156, -93.3702),
    "sgf_nixa": ("SgfNixa", 37.0434, -93.2944),
    "sgf_ozark": ("SgfOzark", 37.0209, -93.206),
    "sgf_republic": ("SgfRepublic", 37.12, -93.4802),
    "sgf_rogersville": ("SgfRogersville", 37.117, -93.0558),
    "sgf_strafford": ("SgfStrafford", 37.2684, -93.1171),
    "sgf_willard": ("SgfWillard", 37.305, -93.4285),
}
ROAD_RANK = {"trunk": 0, "primary": 0, "secondary": 1, "tertiary": 2,
             "unclassified": 3, "residential": 3}
CENTRE_REACH_M = 40.0
# The metro map's own generated ground, read to place each stop's booth.
METRO_PROJECT = REPO / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMetro"
SQUARE_OSM = TOOLS / "park_central_square_osm.json"
SQUARE_OUTLINE_ID = 298458667       # build_square.OUTLINE_ID: rebuilt by build_square, kept clear
SITE_REACH = 60                     # tiles round the road point searched for a booth site


def _sheet(map_name: str) -> Sheet:
    for s in sheets():
        if s.map == map_name:
            return s
    raise KeyError(map_name)


def real_roads(map_name: str):
    """[(highway, name, [(lat, lon), ...])] real roads of a sheet's town."""
    import gzip
    s = _sheet(map_name)
    path = SHEET_INFO_DIR / map_name / f"{map_name}_turned_osm.json.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        feats = json.load(fh)["features"]
    mlon = s._mlon()
    out = []
    for f in feats:
        tags = f.get("tags") or {}
        hw = tags.get("highway")
        geom = f.get("geometry") or []
        if hw not in ROAD_RANK or len(geom) < 2 or not isinstance(geom[0][0], (int, float)):
            continue
        pts = []
        for lat, lon in geom:
            mx = (lon - s.lon0) * mlon / s.scale
            my = (lat - s.lat0) * M_PER_DEG / s.scale
            pts.append((s.lat0 + my / M_PER_DEG, s.lon0 + mx / mlon))
        out.append((hw, tags.get("name") or tags.get("ref") or "", pts))
    return out


def centre_road(map_name: str, lat: float, lon: float) -> dict:
    """The main road at a town centre: the highest class within CENTRE_REACH_M of
    (lat, lon), then the nearest. Returns its nearest point and a point 10 m on."""
    mlon = M_PER_DEG * math.cos(math.radians(lat))
    best = None
    for hw, name, pts in real_roads(map_name):
        m = [((lo - lon) * mlon, (la - lat) * M_PER_DEG) for la, lo in pts]
        for (ax, ay), (bx, by) in zip(m, m[1:]):
            dx, dy = bx - ax, by - ay
            seg = math.hypot(dx, dy)
            if seg == 0:
                continue
            u = max(0.0, min(1.0, -(ax * dx + ay * dy) / (seg * seg)))
            cx, cy = ax + u * dx, ay + u * dy
            d = math.hypot(cx, cy)
            if d > CENTRE_REACH_M:
                continue
            key = (ROAD_RANK[hw], d)
            if best is None or key < best[0]:
                ux, uy = dx / seg, dy / seg
                best = (key, hw, name, (cx, cy), (cx + 10 * ux, cy + 10 * uy), d)
    if best is None:
        raise SystemExit(f"{map_name}: no road within {CENTRE_REACH_M} m of {lat},{lon}")
    _key, hw, name, p, q, d = best

    def ll(xy):
        return lat + xy[1] / M_PER_DEG, lon + xy[0] / mlon
    return {"highway": hw, "name": name, "point": ll(p), "ahead": ll(q), "metres": d}


# ---- booth sites on the generated ground ---------------------------------------------------
# Map to Map Bus's own rules (its tools/review_stops.py, LAYOUT and score_site),
# applied to the metro project's bitmaps before the lots exist: booth and kerb on
# a sidewalk or open ground, never in the road; the bus bay on the road with a
# lane beyond it; a kerb line between them; close to the town's centre road.

# Booth NW square (x, y); facing S or E. As in MapToMapBus_Booths.lua.
BOOTH_LAYOUT = {
    "S": {"booth": [(0, 0), (0, 1), (1, 0), (2, 0)], "kerb": [(1, 1), (2, 1)],
          "bay": [(dx, dy) for dx in range(-1, 4) for dy in (2, 3)], "beyond": [(dx, 4) for dx in range(-1, 4)]},
    "E": {"booth": [(0, 0), (0, 1), (0, 2), (1, 2)], "kerb": [(1, 0), (1, 1)],
          "bay": [(dx, dy) for dx in (2, 3) for dy in range(-1, 4)], "beyond": [(4, dy) for dy in range(-1, 4)]},
}
# KnoxMap generator/pz_colors.py
G_ROAD = {(100, 100, 100), (150, 150, 150), (80, 80, 80), (110, 100, 100), (130, 120, 120)}
G_WALK = {(120, 120, 120), (170, 160, 130)}
G_WATER = (0, 138, 255)
V_BLOCK_RG = {(255, 0), (127, 0), (64, 0), (250, 0), (200, 0)}   # trees and bushes
V_FURNITURE = {202, 203, 204, 205, 206, 208, 209, 210}            # lamps, hydrant, mailbox, bin (12,36,*)
_BUILDINGS: list | None = None


def _bmp_window(path: Path, x0: int, y0: int, x1: int, y1: int):
    """{(world x, y): (r, g, b)} of a 24-bit bottom-up project bitmap (x1, y1 exclusive)."""
    info = json.loads((METRO_PROJECT / "SpringfieldMetro_info.json").read_text(encoding="utf-8"))
    ox, oy = info["origin_world"]
    w, h = info["width_tiles"], info["height_tiles"]
    out = {}
    with open(path, "rb") as f:
        head = f.read(54)
        if head[:2] != b"BM" or int.from_bytes(head[28:30], "little") != 24:
            raise SystemExit(f"{path}: not a 24-bit bitmap")
        for y in range(y0, y1):
            f.seek(54 + (h - 1 - (y - oy)) * w * 3 + (x0 - ox) * 3)
            data = f.read((x1 - x0) * 3)
            for i in range(x1 - x0):
                b, g, r = data[3 * i:3 * i + 3]
                out[(x0 + i, y)] = (r, g, b)
    return out


def _inside(x: float, y: float, ring) -> bool:
    hit = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def _building_rings(x0, y0, x1, y1):
    """Outer rings (world tiles) of the metro buildings whose box meets the window."""
    global _BUILDINGS
    if _BUILDINGS is None:
        feats = json.loads((METRO_PROJECT / "SpringfieldMetro_buildings.geojson").read_text(encoding="utf-8"))["features"]
        _BUILDINGS = []
        for ft in feats:
            g = ft.get("geometry") or {}
            polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", []) if g.get("type") == "MultiPolygon" else []
            for poly in polys:
                lons, lats = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
                _BUILDINGS.append(((min(lats), min(lons), max(lats), max(lons)), poly[0]))
    reg = region()
    # The window's lat/lon box (a building's drawn place is its lat/lon through the warp).
    lats, lons = zip(*(reg.world_to_latlon(x, y) for x in (x0, x1) for y in (y0, y1)))
    pad = 0.002                                                  # ~200 m: the largest footprints
    s, w, n, e = min(lats) - pad, min(lons) - pad, max(lats) + pad, max(lons) + pad
    out = []
    for (bs, bw, bn, be), ring in _BUILDINGS:
        if bn < s or bs > n or be < w or bw > e:
            continue
        pts = [reg.latlon_to_world(lat, lon) for lon, lat in ring]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if min(xs) < x1 and max(xs) >= x0 and min(ys) < y1 and max(ys) >= y0:
            out.append(pts)
    return out


def ground_grid(cx: int, cy: int, reach: int = SITE_REACH) -> dict:
    """{(x, y): (kind, marks)} round a point: kind road / walk / open / building / water /
    blocked, marks a set of 'curb' / 'line' from the vegetation bitmap's road details."""
    if not (METRO_PROJECT / "SpringfieldMetro.bmp").is_file():
        raise SystemExit(f"no generated metro ground at {METRO_PROJECT}: booths are placed on it")
    pad = 6
    x0, y0, x1, y1 = cx - reach - pad, cy - reach - pad, cx + reach + pad, cy + reach + pad
    ground = _bmp_window(METRO_PROJECT / "SpringfieldMetro.bmp", x0, y0, x1, y1)
    veg = _bmp_window(METRO_PROJECT / "SpringfieldMetro_veg.bmp", x0, y0, x1, y1)
    rings = _building_rings(x0, y0, x1, y1)
    square = []
    if SQUARE_OSM.is_file():
        for way in json.loads(SQUARE_OSM.read_text(encoding="utf-8"))["ways"]:
            if way["id"] == SQUARE_OUTLINE_ID:
                square = [tuple(p) for p in way["pts"]]
    grid = {}
    for (x, y), c in ground.items():
        r, g, b = veg[(x, y)]
        marks = set()
        if (r, g) == (12, 34):
            marks.add("curb")
        elif (r, g) == (12, 35):
            marks.add("line")
        if c == G_WATER:
            kind = "water"
        elif c in G_ROAD:
            kind = "road"
        elif c in G_WALK:
            kind = "walk"
        else:
            kind = "open"
        if kind != "road" and ((r, g) in V_BLOCK_RG or ((r, g) == (12, 36) and b in V_FURNITURE)):
            kind = "blocked"
        grid[(x, y)] = (kind, marks)
    for ring in rings:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        for y in range(max(y0, int(min(ys))), min(y1, int(max(ys)) + 1)):
            for x in range(max(x0, int(min(xs))), min(x1, int(max(xs)) + 1)):
                if _inside(x + 0.5, y + 0.5, ring):
                    grid[(x, y)] = ("building", set())
    if square:
        for (x, y) in list(grid):
            if _inside(x + 0.5, y + 0.5, square):
                grid[(x, y)] = ("blocked", set())
    return grid


def dry_tile(x: int, y: int, reach: int = 8) -> tuple[int, int]:
    """(x, y) itself, or the nearest tile that is not water on the generated ground."""
    grid = ground_grid(x, y, reach)
    if grid[(x, y)][0] != "water":
        return x, y
    land = [(math.hypot(a - x, b - y), a, b) for (a, b), (k, _m) in grid.items()
            if k not in ("water", "building") and abs(a - x) <= reach and abs(b - y) <= reach]
    if not land:
        raise SystemExit(f"no dry tile within {reach} of {x},{y}")
    _d, a, b = min(land)
    return a, b


def score_site(grid, px, py, x, y, f):
    """review_stops.score_site on the generated ground (lower is better), or None."""
    lay = BOOTH_LAYOUT[f]
    k = lambda dx, dy: grid.get((x + dx, y + dy), ("blocked", set()))[0]   # noqa: E731
    m = lambda dx, dy: grid.get((x + dx, y + dy), ("blocked", set()))[1]   # noqa: E731
    if any(k(*p) not in ("walk", "open") for p in lay["booth"] + lay["kerb"]):
        return None
    bay = [k(*p) for p in lay["bay"]]
    if any(b not in ("road", "walk", "open") for b in bay):
        return None
    on_road = sum(b == "road" for b in bay)
    beyond = [k(*p) for p in lay["beyond"]]
    s = math.hypot(x + 1 - px, y + 1 - py)
    s -= on_road * 3
    if on_road == len(bay) and all(b == "road" for b in beyond):
        s -= 10
    s -= sum(k(*p) == "walk" for p in lay["booth"] + lay["kerb"]) * 1.5
    edge = lay["kerb"] + (lay["bay"][: len(lay["bay"]) // 2] if f == "E" else [p for p in lay["bay"] if p[1] == 2])
    if any("curb" in m(*p) for p in edge):
        s -= 8
    if any("line" in m(*p) for p in lay["bay"] + lay["beyond"]):
        s -= 4
    if on_road < len(bay):
        s += 25
    return s


def booth_site(px: float, py: float) -> tuple[int, int, str, float]:
    """The best booth (x, y, facing, score) round a road point on the generated ground."""
    cx, cy = int(math.floor(px)), int(math.floor(py))
    grid = ground_grid(cx, cy)
    best = None
    for y in range(cy - SITE_REACH, cy + SITE_REACH):
        for x in range(cx - SITE_REACH, cx + SITE_REACH):
            for f in ("S", "E"):
                s = score_site(grid, px, py, x, y, f)
                if s is not None and (best is None or (s, x, y, f) < best):
                    best = (s, x, y, f)
    if best is None:
        raise SystemExit(f"no booth site within {SITE_REACH} tiles of {cx},{cy}")
    s, x, y, f = best
    return x, y, f, s


def frozen_road(stop_id: str) -> dict:
    """centre_road() for a stop whose sheet output is gone, from PLACES: the road
    point, and a point 10 m on along its axis (all bus_stop reads of it)."""
    r = frozen()["roads"][stop_id]
    plat, plon = r["point"]
    mlon = M_PER_DEG * math.cos(math.radians(plat))
    ahead = (plat, plon + 10.0 / mlon) if r["axis"] == "EW" else (plat - 10.0 / M_PER_DEG, plon)
    return {"highway": r["highway"], "name": r["name"], "point": (plat, plon), "ahead": ahead,
            "metres": r["metres"]}


def bus_stop(stop_id: str) -> dict:
    """Kerb and booth of a town stop: the best booth site on the generated ground
    round the town's real centre road (booth_site). The kerb is the booth's (1, 1)."""
    map_name, lat, lon = STOP_PLACES[stop_id]
    cache = SHEET_INFO_DIR / map_name / f"{map_name}_turned_osm.json.gz"
    road = centre_road(map_name, lat, lon) if cache.is_file() else frozen_road(stop_id)
    px, py = latlon_to_new(*road["point"])
    bx, by, facing, score = booth_site(px, py)
    return {"id": stop_id, "real": [lat, lon], "road": road["name"], "highway": road["highway"],
            "road_metres_from_centre": round(road["metres"], 1),
            "centre_line": [round(px, 1), round(py, 1)], "site_score": round(score, 1),
            "kerb": [bx + 1, by + 1], "booth": [bx, by, facing],
            "road_latlon": [round(road["point"][0], 7), round(road["point"][1], 7)]}


# ---- the remap table (output/metro/remap_coords.json) -------------------------------------

TABLE = REPO / "output" / "metro" / "remap_coords.json"
ALIFE_REL = "assets/legends/map_bundle/42/media/lua/server/SpringfieldCompat/ALifeSpringfield.lua"
# Spawn-select town centres (icons and zoom): the real centre each town's bus stop
# measures rides to (tools/SpringfieldBusStops.lua), Springfield's Square, and the
# Fantastic Caverns site (the middle of its crop in metro_region.json).
TOWN_CENTRES = {
    "springfield": ("Springfield", 37.2089, -93.2924),
    "battlefield": ("Battlefield", 37.1156, -93.3702),
    "nixa": ("Nixa", 37.0434, -93.2944),
    "ozark": ("Ozark", 37.0209, -93.206),
    "republic": ("Republic", 37.12, -93.4802),
    "willard": ("Willard", 37.305, -93.4285),
    "strafford": ("Strafford", 37.2684, -93.1171),
    "rogersville": ("Rogersville", 37.117, -93.0558),
}


def town_centres() -> list[tuple[str, str, int, int]]:
    """[(key, title, world x, world y)] for the spawn-select picture, Caverns included."""
    out = []
    for key, (title, lat, lon) in TOWN_CENTRES.items():
        out.append((key, title, *place_tile(lat, lon)))
    cav = region().town("caverns")
    if cav is not None:
        spec = next(t for t in region().data["towns"] if t["key"] == "caverns")
        s, w, n, e = spec["core_latlon"]
        out.append(("caverns", "Fantastic Caverns", *place_tile((s + n) / 2, (w + e) / 2)))
    return out


def old_text(rel: str) -> str:
    """A file as the old map had it (git show OLD_REV:rel)."""
    import subprocess
    out = subprocess.run(["git", "-C", str(REPO), "show", f"{OLD_REV}:{rel}"],
                         capture_output=True, check=True)
    return out.stdout.decode("utf-8").replace("\r\n", "\n")


def _rect_entry(name: str, file: str, rect: tuple[int, int, int, int]) -> dict:
    x1, y1, x2, y2 = rect
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    hx, hy = (x2 - x1) // 2, (y2 - y1) // 2
    row = remap_tile(cx, cy)
    nx, ny = row["new"]
    row.update(name=name, file=file, old_rect=list(rect),
               new_rect=[nx - hx, ny - hy, nx + hx, ny + hy])
    return row


def build_table() -> list[dict]:
    import re
    rows: list[dict] = []

    def add(name, file, row, **extra):
        row = dict(row)
        row.update(name=name, file=file, **extra)
        rows.append(row)

    # Legends: every surface site of the old file (the city ones come out unchanged).
    legends = old_text("tools/SpringfieldLegends.lua")
    for sid, x, y in re.findall(r'\{ id = "([\w-]+)", x = (\d+), y = (\d+)', legends):
        row = remap_tile(int(x), int(y))
        if sid == "gowrow-caverns":
            row["method"] = "real place: Fantastic Caverns mouth (Caverns sheet was 1:1, so its inverse is the real place)"
        dry = dry_tile(*row["new"])
        if dry != tuple(row["new"]):
            row["method"] += f"; {row['new'][0]},{row['new'][1]} is water on the generated ground: nearest dry tile"
            row["new"] = list(dry)
        add(sid, "tools/SpringfieldLegends.lua", row)

    # Print-media pins: rects keep their size in tiles around the moved centre. A pin
    # named after a Legends site that it covered is centred on that site's new place
    # instead: a 1:5 sheet inverse stretches the old offset (Snawfus: 20 tiles became
    # ~101), which would leave the site outside the pin.
    sites = {r["name"]: r for r in rows if r["file"] == "tools/SpringfieldLegends.lua"}
    pins = old_text("tools/SpringfieldPrintMedia.lua")
    for name, x1, y1, x2, y2 in re.findall(
            r"local (\w+) = \{ x1 = (\d+), y1 = (\d+), x2 = (\d+), y2 = (\d+) \}", pins):
        rect = (int(x1), int(y1), int(x2), int(y2))
        row = _rect_entry(name, "tools/SpringfieldPrintMedia.lua", rect)
        site = sites.get(name)
        if name == "caverns":
            row["method"] = "real place: Fantastic Caverns mouth (Caverns sheet 1:1)"
        elif site is not None and rect[0] <= site["old"][0] <= rect[2] and rect[1] <= site["old"][1] <= rect[3]:
            hx, hy = (rect[2] - rect[0]) // 2, (rect[3] - rect[1]) // 2
            sx, sy = site["new"]
            row.update(new=[sx, sy], latlon=site["latlon"],
                       new_rect=[sx - hx, sy - hy, sx + hx, sy + hy],
                       method=f"centred on the Legends site {name} ({site['method']})")
        rows.append(row)

    # Bus stops: the town's real centre road, not the old kerb (the old sheets put the
    # stop near the sheet centre, which for Republic/Rogersville/Willard was km off).
    stops = old_text("tools/SpringfieldBusStops.lua")
    for sid, x, y in re.findall(r'\{ "(sgf_\w+)",\s+"[^"]*",\s+(\d+), (\d+),', stops):
        old = (int(x), int(y))
        if sid not in STOP_PLACES:
            # The Square: its old place on the city (the identity), booth placed round it.
            row = remap_tile(*old)
            bx, by, facing, score = booth_site(row["new"][0] + 0.5, row["new"][1] + 0.5)
            row.update(new=[bx + 1, by + 1], booth=[bx, by, facing],
                       method=f"{row['method']}; booth site on the generated ground (score {score:.1f})")
            add(sid, "tools/SpringfieldBusStops.lua", row)
            continue
        stop = bus_stop(sid)
        inv = remap_tile(*old)
        add(sid, "tools/SpringfieldBusStops.lua",
            {"old": list(old), "latlon": stop["road_latlon"], "new": stop["kerb"],
             "method": f"real centre road: {stop['road']} ({stop['highway']}) "
                       f"{stop['road_metres_from_centre']} m from the town centre {stop['real']}"
                       f"; booth site on the generated ground (score {stop['site_score']})",
             "booth": stop["booth"], "old_kerb_inverse": {"latlon": inv["latlon"], "new": inv["new"]}})

    # Cave mouth outside the canvas (add_deep_leg.CAVERNS_MOUTH_OLD).
    row = remap_tile(45568, 39168)
    row["method"] = ("real place: Fantastic Caverns mouth; lots_target.from_old_caverns "
                     "(tile corner, no +0.5) gives the tile west of this one")
    add("sgf_cavernmouth", "tools/add_deep_leg.py", row)

    # Town centres (spawn-select zoom and icons).
    reg = region()
    for key, title, X, Y in town_centres():
        lat, lon = reg.world_to_latlon(X + 0.5, Y + 0.5)
        add(f"centre:{key}", "tools/KnoxMapSpawnSelectFix.lua, tools/spawn_map_icons.py",
            {"old": None, "latlon": [round(float(lat), 7), round(float(lon), 7)], "new": [X, Y],
             "method": f"real place -> latlon_to_world (town_at_world={reg.town_at_world(X, Y)})"})

    # Loot-map crops: the whole region, the city, and each town's world_box.
    spec = reg.data if hasattr(reg, "data") else json.loads(metro_warp.DEFAULT_PATH.read_text())
    x0, y0, x1, y1 = spec["region_world"]
    add("SgfMapMetro", "tools/SpringfieldLootMaps.lua",
        {"old": None, "latlon": None, "new": [x0, y0, x1 - 1, y1 - 1], "method": "region_world"})
    cx0, cy0, cx1, cy1 = spec["city_world_box"]
    add("SgfMapSpringfield", "tools/SpringfieldLootMaps.lua",
        {"old": [40960, 39936, 61959, 60935], "latlon": None, "new": [cx0, cy0, cx1 - 1, cy1 - 1],
         "method": "city_world_box (unchanged)"})
    for t in spec["towns"]:
        bx0, by0, bx1, by1 = t["world_box"]
        add(f"SgfMap{'Caverns' if t['key'] == 'caverns' else t['name']}", "tools/SpringfieldLootMaps.lua",
            {"old": None, "latlon": None, "new": [bx0, by0, bx1 - 1, by1 - 1],
             "method": f"world_box of {t['key']}"})

    # World-gen clamp.
    rc = spec["region_cells"]
    add("worldgen-min-cell", "tools/SpringfieldWorldNames.lua",
        {"old": [150, 150], "latlon": None, "new": [rc[0], rc[1]], "method": "region_cells min (lot cells)"})

    # A-Life arrival sites outside the city: dropped from M.SITES, regenerated after
    # generation (gen_sites.py / verify_sites.py). The inverse is listed for reference.
    text = old_text(ALIFE_REL)
    for town, x, y, note in re.findall(
            r'\{ town = "(\w+)", x = (\d+), y = (\d+), heading = \d+, len = \d+, note = "([^"]*)" \}', text):
        if in_city(int(x), int(y)):
            continue
        row = remap_tile(int(x), int(y))
        row["method"] = "dropped from M.SITES (regenerate with gen_sites.py + verify_sites.py); " + row["method"]
        add(f"alife:{town}:{note}", ALIFE_REL, row)
    return rows


def write_table(path: Path = TABLE) -> int:
    rows = build_table()
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = ("name", "file", "old", "latlon", "new", "method")
    ordered = [{**{k: r.get(k) for k in keys}, **{k: v for k, v in r.items() if k not in keys}} for r in rows]
    path.write_text(json.dumps(ordered, indent=1), encoding="utf-8")
    print(f"wrote {path} ({len(rows)} rows)")
    return 0


def check() -> int:
    """Each sheet: forward(inverse) round trip on a grid, and size from its info."""
    import numpy as np
    worst = 0.0
    sheets()
    for name, box in _GONE:
        print(f"{name:15} output gone: read from {PLACES.name} (box {box})")
    for s in sheets():
        x0, y0, x1, y1 = s.box
        for gx in np.linspace(x0 + 1, x1 - 1, 9):
            for gy in np.linspace(y0 + 1, y1 - 1, 9):
                lat, lon = s.to_latlon(gx, gy)
                bx, by = s.from_latlon(lat, lon)
                worst = max(worst, math.hypot(bx - gx, by - gy))
        print(f"{s.map:15} {s.title:18} 1:{1 / s.scale:5.2f} box {s.box}")
    print(f"sheet round trip max {worst:.2e} tile")
    return 0 if worst < 1e-3 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xy", nargs="*", type=int)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--table", action="store_true", help=f"write {TABLE.relative_to(REPO)}")
    args = ap.parse_args(argv)
    if args.check:
        return check()
    if args.table:
        return write_table()
    for i in range(0, len(args.xy) - 1, 2):
        print(json.dumps(remap_tile(args.xy[i], args.xy[i + 1])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
