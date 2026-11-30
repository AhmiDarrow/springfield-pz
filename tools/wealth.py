"""How well off a part of Springfield is, from a map position.

Tiers: 0 poor, 1 working, 2 middle, 3 upper, 4 affluent.

Springfield's income runs north to south, with a step up again in the
southeast. The tiers follow ZIP-area median household income (ACS 5-year, as
summarised by statisticalatlas.com, city-stats.com and zipdataportal.com,
checked 2026-11-15); the sources disagree on dollars but agree on order:

    65806 downtown / West Central   ~$26k   poor
    Midtown tracts                  ~$27k   poor (old big houses, worn)
    65803 north side                ~$45-50k working
    65802 west, 65807 central SW    ~$48-55k middle
    65804 southeast                 ~$56-62k upper
    65810 far south                 ~$85-95k affluent
    65809 east-southeast            ~$102-111k affluent

The boxes below are those areas, roughly, in latitude and longitude. A town
outside the city takes one tier for the whole town.

Metro map (tools/metro_region.json present): a live tile goes back to its
real place through metro_warp's world_to_latlon, so the boxes are right in
the city and outside it, and a tile in a town's box takes that town's tier.
Old stitched map: live tile = city tile + origin shift (160, 156 cells), city
tile 0,0 the northwest corner of the city bounding box in bounds/phases.json
at 1 m a tile; a satellite town is named by the caller.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402
_PH = json.loads((ROOT / "bounds" / "phases.json").read_text(encoding="utf-8"))
_BB = _PH["phases"]["phase4_full_city"]["bbox"]
WEST, EAST, NORTH, SOUTH = _BB["west"], _BB["east"], _BB["north"], _BB["south"]
TILES_X, TILES_Y = 20818, 20950
SHIFT = (160 * 256, 156 * 256)

TOWNS = {  # one tier per satellite town
    "Battlefield": 3, "Nixa": 2, "Ozark": 2, "Republic": 2,
    "Willard": 1, "Strafford": 1, "Rogersville": 2,
}

# (south, west, north, east, tier). Later boxes win.
ZONES = [
    (SOUTH, WEST, NORTH, EAST, 2),                     # default: middle
    (37.2155, WEST, NORTH, EAST, 1),                   # north of Chestnut Expressway: north side
    (37.1950, -93.3180, 37.2155, -93.2800, 0),         # downtown and West Central (to Kansas Expwy)
    (37.2155, -93.3050, 37.2360, -93.2650, 0),         # Midtown, Commercial Street
    (37.1400, -93.2900, 37.1950, -93.2200, 3),         # southeast (65804)
    (37.1400, -93.2200, 37.2100, EAST, 4),             # east-southeast (65809)
    (SOUTH, WEST, 37.1400, EAST, 4),                   # far south (65810)
    (SOUTH, WEST, 37.1400, -93.3600, 3),               # far southwest: newer, a step below
]


def latlon(x: int, y: int) -> tuple[float, float]:
    """Live world tile -> (lat, lon). Metro: exact, anywhere in the region (the
    inverse warp). Old map: a linear fit, inside the city only."""
    if lots_target.is_metro():
        return lots_target.world_to_latlon(x + 0.5, y + 0.5)
    fx = (x - SHIFT[0]) / TILES_X
    fy = (y - SHIFT[1]) / TILES_Y
    return NORTH - fy * (NORTH - SOUTH), WEST + fx * (EAST - WEST)


def tier(x: int, y: int, town: str | None = None) -> int:
    """Wealth tier at live world tile x, y. Pass the town name for a satellite; on
    the metro map a tile inside a town's box is found without it."""
    if not town and lots_target.is_metro():
        t = lots_target.town_at(x, y, include_caverns=False)
        town = t.title if t else None
    if town:
        return TOWNS.get(town, 2)
    lat, lon = latlon(x, y)
    out = 2
    for s, w, n, e, t in ZONES:
        if s <= lat <= n and w <= lon <= e:
            out = t
    return out


# What a tier asks of a house. footprint: target ground tiles. garage: chance
# the house has an attached or detached garage. two_storey: share of houses
# with an upstairs. worn: share left derelict, plus how much wear to lay.
PROFILE = {
    0: {"footprint": 70, "garage": 0.10, "two_storey": 0.35, "worn": 0.12, "trailer_ok": True},
    1: {"footprint": 80, "garage": 0.25, "two_storey": 0.40, "worn": 0.06, "trailer_ok": True},
    2: {"footprint": 95, "garage": 0.45, "two_storey": 0.45, "worn": 0.03, "trailer_ok": False},
    3: {"footprint": 115, "garage": 0.70, "two_storey": 0.55, "worn": 0.01, "trailer_ok": False},
    4: {"footprint": 140, "garage": 0.85, "two_storey": 0.65, "worn": 0.0, "trailer_ok": False},
}


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3:
        cx, cy = int(sys.argv[1]), int(sys.argv[2])
        x, y = cx * 256 + 128, cy * 256 + 128
        print((cx, cy), latlon(x, y), "tier", tier(x, y))
    else:
        # A coarse map of the map, one character per 2x2 cells.
        cx0, cy0, cx1, cy1 = lots_target.region_cells() if lots_target.is_metro() else (160, 156, 242, 238)
        for cy in range(cy0, cy1, 2):
            print("".join(str(tier(cx * 256 + 256, cy * 256 + 256)) for cx in range(cx0, cx1, 2)))
