"""Water and the two squares round it weigh past ROAD_WEIGHT, so no room stands in a pond;
a rail tile keeps its own weight."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

KNOX = Path(__file__).resolve().parents[1] / "tools" / "knoxmap" / "KnoxMap"
sys.path.insert(0, str(KNOX))
from generator import pz_colors as C  # noqa: E402
from knoxbuild import footprint as F  # noqa: E402
from knoxbuild import sections as S  # noqa: E402


def test_water_and_its_ring_are_kept_off():
    ground = np.zeros((7, 7, 3), dtype=np.uint8)
    ground[3, 3] = C.WATER
    weight = np.zeros((7, 7), dtype=np.int8)
    weight[2, 4] = 8
    S.mark_water(weight, ground)
    assert weight[3, 3] == S.WATER_WEIGHT >= F.ROAD_WEIGHT
    assert weight[2, 2] == weight[4, 4] == S.WATER_WEIGHT
    assert weight[1, 1] == weight[3, 5] == S.WATER_WEIGHT     # two squares out: past the shore blend
    assert weight[2, 4] == 8 and weight[0, 0] == 0 and weight[3, 6] == 0


def test_a_footprint_in_a_pond_is_refused():
    weight = np.full((40, 40), S.WATER_WEIGHT, dtype=np.int8)
    occupied = np.zeros((40, 40), dtype=bool)
    fp, reason = F.place([(10, 10), (22, 10), (22, 22), (10, 22)], occupied, avoid=weight)
    assert fp is None and reason == "road"
