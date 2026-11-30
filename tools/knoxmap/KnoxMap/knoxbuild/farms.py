"""Farmsteads: what the untagged buildings out in the country really are.

OSM and the Microsoft roofprints give a farm as a handful of plain
building=yes outlines: the house, a barn or two, a machine shed, the grain
bins. Read one at a time, every one of them was a house (a barn-sized one a
sprawling house, or more often a block of flats: of 40,261 buildings outside
the Springfield metro's city and town boxes about 3,600 would have been flats).
Read together they are a farm, which is what this works out, before any
building is placed:

* A building is *rural* when nothing says otherwise about it - building=yes or
  no building value, no use, no name - and it stands in open country: the
  ground around it is below context.SPARSE built up, and it is in no mapped
  area or in a residential one.
* A small tall footprint (under SILO_MAX_M2, SILO_MIN_HEIGHT_M or more high) is
  a silo or a grain bin, not a building anybody walks into.
* The rest are grouped: two buildings within LINK_M of each other are in one
  group, and a group spans at most FARM_REACH_M from its house.
* In a group, the house-sized building (HOUSE_MIN_M2 to HOUSE_MAX_M2) nearest
  a public road is the farmhouse. The buildings around it at BARN_MIN_M2 or
  more, or BARN_RATIO times the farmhouse, are barns; the smaller ones are
  barns or sheds by their size and shape. A house-sized one as near the road
  as the farmhouse and well apart from it is a neighbour's house, not a barn,
  and stays one.

Vanilla Kentucky's farms are the measure: 383 barn-type buildings, median
ground floor 89 tiles, one or two storeys, a median ~72 tiles from their
farmhouse.

Everything here is a function of the footprints, the land and the roads; no
random draw is made, so the build's own random stream is left as it was.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Square metres, real ground (the map's metres per tile are applied by the caller).
SILO_MAX_M2 = 150
SILO_MIN_HEIGHT_M = 8.0
HOUSE_MIN_M2 = 80
HOUSE_MAX_M2 = 250
BARN_MIN_M2 = 250
BARN_RATIO = 1.8
# An outbuilding under this is a shed (one room, the game's tool loot)...
SHED_MAX_M2 = 60
# ...and up to this it is a shed unless it is long and narrow - a chicken
# house, a run of stalls - which is a barn.
SMALL_BARN_M2 = 120
LONG_ASPECT = 1.8
# Metres.
LINK_M = 60           # outbuildings stand closer than this to the next one
FARM_REACH_M = 150    # and no further than this from the farmhouse
ROAD_SEARCH_M = 250   # how far to look for the road the farmhouse faces
# A house-sized building at least this far from the farmhouse, and no further
# from the road than the farmhouse is plus NEIGHBOUR_ROAD_SLACK_M, is the
# house next door on the same road.
NEIGHBOUR_APART_M = 35
NEIGHBOUR_ROAD_SLACK_M = 20
# Road classes (generator/osm.ROAD_HIERARCHY_CODES) that are a road a house
# faces: residential and up. Service ways are drives and farm tracks.
PUBLIC_ROAD_MIN_CODE = 3

ROLES = ("farmhouse", "barn", "shed", "silo")


@dataclass
class Rural:
    """One rural building, as farmsteads() needs it."""
    index: int
    shape: object          # shapely Polygon, in tiles
    m2: float              # real square metres
    height_m: float | None


def shape_aspect(shape) -> float:
    """Long side over short side of the smallest rectangle round the outline."""
    try:
        rect = shape.minimum_rotated_rectangle
        xs, ys = rect.exterior.coords.xy
        sides = sorted(math.dist((xs[k], ys[k]), (xs[k + 1], ys[k + 1])) for k in range(2))
    except Exception:  # noqa: BLE001 - a degenerate outline is no shape at all
        return 1.0
    return sides[1] / sides[0] if sides[0] > 0 else 1.0


def road_distance(road_hierarchy, x: float, y: float, reach: float,
                  min_code: int = PUBLIC_ROAD_MIN_CODE) -> float:
    """Tiles from (x, y) to the nearest public road square within `reach`,
    or `reach` when there is none. Reads only that window of the grid."""
    import numpy as np

    if road_hierarchy is None:
        return reach
    height, width = road_hierarchy.shape[:2]
    r = int(math.ceil(reach))
    x0, y0 = max(0, int(x) - r), max(0, int(y) - r)
    x1, y1 = min(width, int(x) + r + 1), min(height, int(y) + r + 1)
    if x1 <= x0 or y1 <= y0:
        return reach
    window = np.asarray(road_hierarchy[y0:y1, x0:x1])
    ys, xs = np.nonzero(window >= min_code)
    if not len(xs):
        return reach
    d = np.hypot(xs + x0 + 0.5 - x, ys + y0 + 0.5 - y).min()
    return float(min(reach, d))


def is_silo(m2: float, height_m: float | None) -> bool:
    return height_m is not None and m2 < SILO_MAX_M2 and height_m >= SILO_MIN_HEIGHT_M


def outbuilding(m2: float, shape) -> str:
    """A barn or a shed, for a farm building that is not the farmhouse."""
    if m2 >= SMALL_BARN_M2:
        return "barn"
    if m2 < SHED_MAX_M2:
        return "shed"
    return "barn" if shape_aspect(shape) >= LONG_ASPECT else "shed"


def untagged(tags: dict) -> bool:
    """building=yes (or no value) and nothing else that says what it is: no
    use, no shop or amenity, no name. Addresses, heights and levels say
    nothing about what a building is for."""
    from .build import classify_building

    btag = (tags.get("building") or "").strip().lower()
    return (btag in ("", "yes") and not (tags.get("name") or "").strip()
            and classify_building(tags) is None)


def height_m(tags: dict) -> float | None:
    """The mapped height in metres, or storeys at 3 m, or None."""
    from .build import METRES_PER_LEVEL, _number

    for key in ("height", "building:height", "est_height"):
        value = _number(tags.get(key))
        if value and value > 0:
            return value
    for key in ("building:levels", "levels"):
        value = _number(tags.get(key))
        if value and value >= 1:
            return value * METRES_PER_LEVEL
    return None


def is_rural(x: float, y: float, context, areas) -> bool:
    """Open country: thinly built up, and in no mapped area or a residential one."""
    from .context import SPARSE

    if context.density(x, y) >= SPARSE:
        return False
    category = areas.category_at(x, y) if areas is not None else None
    return category in (None, "residential")


def plan(features: list, shapes: dict, context, areas, metres_per_tile: float,
         road_hierarchy=None) -> tuple[set, dict[int, str]]:
    """(the rural buildings, {index: role} for those on a farm), over the
    footprints `shapes` ({feature index: Polygon in tiles}) of `features`."""
    rural: list[Rural] = []
    m2_per_tile = metres_per_tile * metres_per_tile
    for i in sorted(shapes):
        shape = shapes[i]
        tags = features[i].get("properties") or {}
        if not untagged(tags):
            continue
        c = shape.centroid
        if c.is_empty or not is_rural(c.x, c.y, context, areas):
            continue
        rural.append(Rural(i, shape, shape.area * m2_per_tile, height_m(tags)))
    return ({b.index for b in rural},
            farmsteads(rural, metres_per_tile, road_hierarchy))


def farmsteads(rural: list[Rural], metres_per_tile: float = 1.0,
               road_hierarchy=None) -> dict[int, str]:
    """{building index: role} for the rural buildings that are part of a farm
    (ROLES). A rural building with no role is a house in the country."""
    from shapely import STRtree

    mpt = metres_per_tile or 1.0
    roles: dict[int, str] = {}
    standing = []
    for b in rural:
        if is_silo(b.m2, b.height_m):
            roles[b.index] = "silo"
        else:
            standing.append(b)
    if not standing:
        return roles

    # Groups: single linkage at LINK_M between outlines, in the order given,
    # so the answer does not depend on how a tree happens to be built.
    tree = STRtree([b.shape for b in standing])
    parent = list(range(len(standing)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    link = LINK_M / mpt
    for a, b in enumerate(standing):
        for j in sorted(int(k) for k in tree.query(b.shape.buffer(link))):
            if j <= a:
                continue
            if b.shape.distance(standing[j].shape) <= link:
                ra, rj = find(a), find(j)
                if ra != rj:
                    parent[max(ra, rj)] = min(ra, rj)
    groups: dict[int, list[int]] = {}
    for a in range(len(standing)):
        groups.setdefault(find(a), []).append(a)

    reach = FARM_REACH_M / mpt
    road_reach = ROAD_SEARCH_M / mpt
    for members in groups.values():
        if len(members) < 2:
            continue
        houses = [a for a in members if HOUSE_MIN_M2 <= standing[a].m2 <= HOUSE_MAX_M2]
        if not houses:
            continue
        to_road = {}
        for a in houses:
            c = standing[a].shape.centroid
            to_road[a] = road_distance(road_hierarchy, c.x, c.y, road_reach)
        # Nearest the road; the bigger one, then the first, where two tie.
        home = min(houses, key=lambda a: (round(to_road[a], 1), -standing[a].m2, a))
        hb = standing[home]
        hc = hb.shape.centroid
        others = []
        for a in members:
            if a == home:
                continue
            b = standing[a]
            c = b.shape.centroid
            if math.dist((c.x, c.y), (hc.x, hc.y)) > reach:
                continue
            if a in to_road and (
                    math.dist((c.x, c.y), (hc.x, hc.y)) * mpt >= NEIGHBOUR_APART_M
                    and (to_road[a] - to_road[home]) * mpt <= NEIGHBOUR_ROAD_SLACK_M):
                continue                   # the house next door
            others.append(a)
        # A house with only sheds round it is a house with sheds, which is
        # what the build already makes; a farm has a barn.
        made = {}
        for a in others:
            b = standing[a]
            if b.m2 >= BARN_MIN_M2 or b.m2 >= BARN_RATIO * hb.m2:
                made[a] = "barn"
            elif b.m2 * 1.0 > 30.0:
                made[a] = outbuilding(b.m2, b.shape)
        if "barn" not in made.values():
            continue
        roles[hb.index] = "farmhouse"
        for a, role in made.items():
            roles[standing[a].index] = role
    return roles
