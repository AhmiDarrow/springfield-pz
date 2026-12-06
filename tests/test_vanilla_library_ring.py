"""A library lot holds the squares just east and south of its building (its walls and
gable caps stand there), even where grow() stops at a curb, but never another building's."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vanilla_library as V  # noqa: E402


def test_ring_past_the_curb():
    cells = {(x, y) for x in range(10, 14) for y in range(10, 13)}
    other = {(14, 10)}
    owner = {c: 0 for c in cells} | {c: 1 for c in other}
    curb = {(x, 13) for x in range(0, 30)} | {(14, y) for y in range(11, 14)}
    lots = V.with_ring(V.grow({0: cells, 1: other}, 8, curb), [(0, None, None, cells, None)], owner)
    for x in range(10, 15):
        assert (x, 13) in lots[0]          # south ring on the curb row, and the south-east corner
    assert (14, 11) in lots[0] and (14, 12) in lots[0]
    assert (14, 10) not in lots[0]         # the house next door's square


def test_a_design_with_a_ghost_room_is_left_out():
    import pytest
    import polish_house_lots as P
    if not P.TILES.is_file():   # the game's tile definitions: set SPRINGFIELD_TILEDEFS off Windows
        pytest.skip(f"tile definitions not found at {P.TILES}")
    import vanilla_houses as VH
    floor, wall = "floors_interior_tilesandwood_01_45", "walls_exterior_house_01_0"
    sq = [[x, y, 0, 0, [floor] + ([wall] if x == 0 else [])] for x in range(4) for y in range(4)]
    good = {"rooms": [{"name": "kitchen", "z": 0, "rects": [[0, 0, 4, 4]]}], "squares": sq}
    assert not VH.ghost_room(good)
    bad = {"rooms": good["rooms"] + [{"name": "closet", "z": 0, "rects": [[6, 6, 1, 1]]}],
           "squares": sq + [[6, 6, 0, -1, ["floors_exterior_tilesandstone_01_0", "furniture_shelving_01_28"]]]}
    assert VH.ghost_room(bad)
