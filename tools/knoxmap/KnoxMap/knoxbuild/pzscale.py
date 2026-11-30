"""Buildings at Project Zomboid's proportions, on the real map.

The map stays at 1 m a tile: the roads, the lots and every town stand where
they are. A real footprint, though, is drawn about twice the floor area of the
building vanilla Kentucky puts in its place - a real ranch house is 195 m^2 at
the median, vanilla's 80 tiles - so its interior comes out sprawling. Here each
detached building is shrunk about its own centroid, before it is placed, to
the size vanilla would give its kind:

- the factor maps the footprint's area through our size quantiles onto
  vanilla's for the same class (QUANTILES, measured: vanilla from
  output/vanilla_library, ours from SpringfieldMetro_buildings.geojson), in
  log area, linear between the knots and held at the end ratios past them;
- it is a scale on both sides (shape and angle kept), never below MIN_FACTOR
  and never growing a building (at most 1.0);
- buildings that touch another (row houses, downtown blocks: their party
  walls) keep their size, so no gap opens between them; sheds, garages,
  presets and named or tagged landmarks keep theirs too;
- the factor is a pure function of the footprint, its tags and the land: no
  random draw, so the block and whole-map builds agree.

The rules that read a building's size (flats, sheds, farms, suburbs) keep
reading its real area; only the tiles it is built on shrink.
"""
from __future__ import annotations

import math

# Classes scaled, with (our quantiles, vanilla's), area in m^2 / tiles at
# p10, p25, p50, p75, p90. Vanilla: output/vanilla_library index (kind house,
# barn; the shop kinds pooled). Ours: the metro's footprints (2026-11-18).
QUANTILES = {
    "house": ((91, 134, 195, 255, 315), (58, 66, 80, 99, 145)),
    "barn": ((60, 119, 181, 248, 420), (22, 60, 77, 192, 270)),
    "shop": ((150, 345, 740, 1631, 3000), (60, 110, 200, 380, 900)),
}
MIN_FACTOR = 0.55          # linear: no building loses more than ~70% of its floor
MIN_TILES_AFTER = 36       # nor ends smaller than a 6x6 room
TOUCH_M = 0.6              # footprints this close share a wall
KEEP_TAGS = {"garage", "garages", "shed", "carport", "hut", "cabin", "kiosk", "roof",
             "church", "cathedral", "chapel", "school", "hospital", "university",
             "college", "stadium", "hangar", "train_station", "transportation",
             "government", "civic", "public", "fire_station", "police", "apartments",
             "dormitory", "hotel", "warehouse", "industrial", "manufacture"}
HOUSE_TAGS = {"house", "detached", "residential", "semidetached_house", "bungalow",
              "farm", "yes", ""}
SHOP_TAGS = {"retail", "commercial", "supermarket", "shop", "office"}


def _interp_log(area: float, ours: tuple, vanilla: tuple) -> float:
    """vanilla's area at area's place among ours, in log area."""
    la = math.log(max(area, 1.0))
    lo = [math.log(v) for v in ours]
    lv = [math.log(v) for v in vanilla]
    if la <= lo[0]:
        return math.exp(la + (lv[0] - lo[0]))
    if la >= lo[-1]:
        return math.exp(la + (lv[-1] - lo[-1]))
    for k in range(len(lo) - 1):
        if lo[k] <= la <= lo[k + 1]:
            t = (la - lo[k]) / (lo[k + 1] - lo[k]) if lo[k + 1] > lo[k] else 0.0
            return math.exp(lv[k] + t * (lv[k + 1] - lv[k]))
    return area


def scale_class(tags: dict, farm_role: str | None, area_kind: str | None,
                notable: bool) -> str | None:
    """Which QUANTILES class a building is scaled as, or None to keep its size."""
    btag = (tags.get("building") or "").strip().lower()
    if notable or tags.get("name") or btag in KEEP_TAGS:
        return None
    if farm_role in ("barn",):
        return "barn"
    if farm_role in ("shed", "silo"):
        return None
    if farm_role in ("farmhouse", "house"):
        return "house"
    # areas.kind_for: "shop" on commercial land; None on residential or none;
    # industrial, school, medical, military, church, civic grounds keep their size.
    if btag in SHOP_TAGS or tags.get("shop") or area_kind == "shop":
        return "shop"
    if btag in HOUSE_TAGS and area_kind in (None, "residential", "house"):
        return "house"
    return None


def factor(area_m2: float, cls: str | None, metres_per_tile: float = 1.0) -> float:
    """The linear scale for a footprint of area_m2 in class cls (1.0: kept)."""
    if cls is None or area_m2 <= 0:
        return 1.0
    ours, vanilla = QUANTILES[cls]
    target = _interp_log(area_m2, ours, vanilla)
    f = math.sqrt(target / area_m2)
    tiles = area_m2 / (metres_per_tile * metres_per_tile)
    if tiles * f * f < MIN_TILES_AFTER:
        f = math.sqrt(MIN_TILES_AFTER / tiles) if tiles > 0 else 1.0
    return max(MIN_FACTOR, min(1.0, f))


def attached(shapes: dict, metres_per_tile: float = 1.0) -> set:
    """The ids of footprints that touch another (a party wall): kept at size."""
    from shapely.strtree import STRtree

    ids = list(shapes)
    geoms = [shapes[i] for i in ids]
    if not geoms:
        return set()
    tree = STRtree(geoms)
    reach = TOUCH_M / metres_per_tile
    out: set = set()
    for k, g in enumerate(geoms):
        for j in tree.query(g.buffer(reach)):
            if j != k and geoms[j].distance(g) <= reach:
                out.add(ids[k])
                break
    return out


def scaled_points(px: list, f: float) -> list:
    """px shrunk by f about its polygon's centroid (unchanged at f >= 1)."""
    if f >= 0.9999:
        return px
    from shapely.geometry import Polygon

    poly = Polygon(px)
    if not poly.is_valid:
        poly = poly.buffer(0)
    c = poly.centroid
    if c.is_empty:
        return px
    cx, cy = c.x, c.y
    return [(cx + (x - cx) * f, cy + (y - cy) * f) for x, y in px]
