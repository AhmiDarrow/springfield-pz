"""tools/make_parks.py: a park on the open ground by its label, once; never over a building."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_parks as m  # noqa: E402
import polish_house_lots as p  # noqa: E402
import ramp_tops as r  # noqa: E402


def test_labels():
    ann = "".join(f'addUntranslatedText("{n}", "text-place", 10, 20)' for n in
                  ("Phelps Grove Park", "Edgar Cemetery", "Park Central Square", "Hilltop Mobile Home Park", "Main Street"))
    assert [(k, n) for k, n, _x, _y in m.sites(ann)] == [("park", "Phelps Grove Park"), ("cemetery", "Edgar Cemetery")]


def test_plan():
    park = m.plan("park", 320, 320)
    tiles = [q for t in park.values() if t for q in ((t,) if isinstance(t, str) else t)]
    assert sum(t.startswith("location_community_park") for t in tiles) == 13
    assert sum(t.startswith("furniture_seating_outdoor") for t in tiles) == 8
    assert any(t in m.TREES for t in tiles)
    assert sum(t in m.GRAVES for t in m.plan("cemetery", 320, 320).values() if t) > 30


def test_build_once_and_never_over_a_house():
    names = [m.LAWN[0], "walls_exterior_house_01_0"]
    squares = {(x, y, 0): [p.NONE_ROOM, 0] for x in range(256) for y in range(256)}
    squares[(128, 128, 0)].append(1)                          # a house wall at the label
    cells = r.Cells(Path("."))
    cells.cells = {(i, j): None for i in range(-2, 3) for j in range(-2, 3)}
    cells.cells[(0, 0)] = ({"names": names, "lo": 0, "hi": 0}, squares, 1)
    spot = m.find_site(cells, 128, 128, set())
    assert spot and spot[0] % 8 == 0 and spot[1] % 8 == 0
    assert not (spot[0] <= 128 < spot[0] + m.W and spot[1] <= 128 < spot[1] + m.H)
    m.build(cells, "park", *spot)
    assert squares[(128, 128, 0)] == [p.NONE_ROOM, 0, 1]
    assert m.has_already(cells, "park", 128, 128) and not m.has_already(cells, "cemetery", 128, 128)


def test_small_and_sports_plans():
    for kind in ("green", "pocket", "diamond", "pitch"):
        w, h = m.SIZE[kind]
        assert w % 8 == 0 and h % 8 == 0
        plan = m.plan(kind, 320, 320)
        assert len(plan) == w * h and any(plan.values())
    diamond = list(m.plan("diamond", 0, 0).values())
    assert diamond.count(m.DIRT) > 60 and m.BACKSTOP_N in diamond and m.BENCH_N[0] in diamond
    ann = 'addUntranslatedText("Coryell Field", "text-building", 5, 6)addUntranslatedText("JFK Stadium", "text-place", 7, 8)'
    assert [k for k, *_ in m.sport_sites(ann)] == ["diamond", "pitch"]


def test_swings_as_the_base_game_stands_them():
    names = [m.LAWN[0], *m.OLD_SWINGS]
    squares = {(x, y, 0): [p.NONE_ROOM, 0] for x in range(20) for y in range(20)}
    for i in range(5):
        squares[(3 + i, 5, 0)].append(1 + i)
    cells = r.Cells(Path("."))
    cells.cells = {(0, 0): ({"names": names, "lo": 0, "hi": 0}, squares, 1)}
    assert m.mend_swings(cells, [(0, 0)]) == 1
    got = lambda x, y: [names[t][-1] for t in squares[(x, y, 0)][2:]]  # noqa: E731
    assert [got(3, 5), got(3, 6), got(4, 5), got(5, 5), got(6, 5), got(6, 6), got(7, 5)] == \
        [["1"], ["0"], ["3"], ["4"], ["2", "1"], ["0"], []]
    assert m.mend_swings(cells, [(0, 0)]) == 0
