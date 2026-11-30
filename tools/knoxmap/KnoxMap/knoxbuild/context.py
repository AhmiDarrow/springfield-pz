"""What a building's surroundings say about it.

OSM describes a few buildings well and the rest barely at all. The ones it does
describe say a lot about their neighbours: a street where every mapped block is
six storeys tall is not lined with bungalows in between, and a quarter packed
wall to wall with buildings is not the place for a log cabin. This looks at all
the footprints at once, before any building is placed, so each untagged one
can borrow what its neighbours make plain. The road hierarchy adds a smaller
signal: a connected street grid is urban even before buildings fill the block.
"""
from __future__ import annotations

import math

import numpy as np

# Coverage is measured on a coarse grid and averaged over a 3x3 window of it,
# so a building sees roughly the 120 m around it - a block or two. Distances
# here are real metres, whatever the map's scale: the question is what the
# street is like, not how many tiles it became.
DENSITY_CELL_M = 40
# Share of the ground under buildings. Measured on real places: central
# Paris, Kadikoy and a Tokyo neighbourhood put most buildings at 0.4-0.5;
# Levittown and a French village both sit around 0.16, so density cannot tell
# a suburb from a village - but it does pick out the farmstead or the house at
# the end of the lane, below SPARSE, which is where a log cabin belongs.
DENSE = 0.28
SPARSE = 0.06

# Wall styles that belong only in some places. A log cabin or a trailer in the
# middle of a city reads as a mistake at first glance, and clapboard or timber
# framing looks lost among blocks of flats.
RURAL_ONLY = {"logs", "trailer"}
NOT_DENSE = {"clapboard", "timber", "siding_blue", "siding_yellow", "siding_green",
             "siding_pink", "siding_grey"}

# Tagged heights count within this distance of a building, and only when
# enough of them agree to be a pattern rather than one tower.
NEIGHBOUR_RADIUS_M = 120
NEIGHBOUR_SAMPLES = 4


class Context:
    def __init__(self, width: int, height: int,
                 buildings: list[tuple[float, float, float, int | None]],
                 metres_per_tile: float = 1.0,
                 road_hierarchy: np.ndarray | None = None):
        """`buildings` holds (centre x, centre y, area in tiles, storeys or None)."""
        self.cell = max(1.0, DENSITY_CELL_M / metres_per_tile)
        self.radius = NEIGHBOUR_RADIUS_M / metres_per_tile
        gw = max(1, math.ceil(width / self.cell))
        gh = max(1, math.ceil(height / self.cell))
        covered = np.zeros((gh, gw), dtype=float)
        for x, y, area, _levels in buildings:
            gx = min(gw - 1, max(0, int(x // self.cell)))
            gy = min(gh - 1, max(0, int(y // self.cell)))
            covered[gy, gx] += area
        # 3x3 window sums, divided by the ground each window really spans so
        # the map's edges are not read as empty countryside.
        padded = np.pad(covered, 1)
        ground = np.pad(np.ones_like(covered), 1)
        sums = sum(padded[dy:dy + gh, dx:dx + gw] for dy in range(3) for dx in range(3))
        spans = sum(ground[dy:dy + gh, dx:dx + gw] for dy in range(3) for dx in range(3))
        self.coverage = np.clip(sums / (spans * self.cell * self.cell), 0, 1)
        if road_hierarchy is not None:
            road_urbanity = np.zeros(9, dtype=float)
            road_urbanity[1:] = (0.08, 0.18, 0.58, 0.76, 0.86, 0.90, 0.72, 0.48)
            # A metro map's road classes are read a block at a time
            # (knoxbuild/tiles.TileGrid): never made into one whole array.
            lazy = getattr(road_hierarchy, "lazy", False)
            road = None if lazy else np.minimum(
                np.asarray(road_hierarchy[:height, :width], dtype=np.uint8),
                len(road_urbanity) - 1)
            road_cells = np.zeros_like(covered)
            for gy in range(gh):
                y0, y1 = int(gy * self.cell), min(height, int((gy + 1) * self.cell))
                for gx in range(gw):
                    x0, x1 = int(gx * self.cell), min(width, int((gx + 1) * self.cell))
                    if x1 > x0 and y1 > y0:
                        part = (np.minimum(road_hierarchy[y0:y1, x0:x1], len(road_urbanity) - 1)
                                if lazy else road[y0:y1, x0:x1])
                        road_cells[gy, gx] = road_urbanity[part].mean()
            road_padded = np.pad(road_cells, 1)
            road_sums = sum(road_padded[dy:dy + gh, dx:dx + gw]
                            for dy in range(3) for dx in range(3))
            self.coverage = np.clip(self.coverage + 0.45 * road_sums / spans, 0, 1)

        tagged = [(x, y, lv) for x, y, _a, lv in buildings if lv is not None]
        self._tagged = np.array(tagged, dtype=float).reshape(-1, 3)
        # The tagged buildings by square of a little over the radius, so a
        # building asks only the nine squares round it (every one within the
        # radius is in them) rather than every tagged building on the map:
        # the same ones, in the same order, so the same median.
        self._near_cell = self.radius * 1.0001 + 1e-9
        self._near: dict = {}
        for k, (x, y, _lv) in enumerate(tagged):
            key = (math.floor(x / self._near_cell), math.floor(y / self._near_cell))
            self._near.setdefault(key, []).append(k)

    def density(self, x: float, y: float) -> float:
        gh, gw = self.coverage.shape
        gx = min(gw - 1, max(0, int(x // self.cell)))
        gy = min(gh - 1, max(0, int(y // self.cell)))
        return float(self.coverage[gy, gx])

    def neighbour_levels(self, x: float, y: float) -> float | None:
        """Median tagged storey count nearby, or None when too few say."""
        if len(self._tagged) < NEIGHBOUR_SAMPLES:
            return None
        gx, gy = math.floor(x / self._near_cell), math.floor(y / self._near_cell)
        idx = [k for dy in (-1, 0, 1) for dx in (-1, 0, 1)
               for k in self._near.get((gx + dx, gy + dy), ())]
        if len(idx) < NEIGHBOUR_SAMPLES:
            return None
        idx.sort()
        some = self._tagged[idx]
        d2 = (some[:, 0] - x) ** 2 + (some[:, 1] - y) ** 2
        near = some[d2 <= self.radius ** 2, 2]
        if len(near) < NEIGHBOUR_SAMPLES:
            return None
        return float(np.median(near))


def style_fits(style_name: str, density: float) -> bool:
    if style_name in RURAL_ONLY:
        return density < SPARSE
    if style_name in NOT_DENSE:
        return density < DENSE
    return True
