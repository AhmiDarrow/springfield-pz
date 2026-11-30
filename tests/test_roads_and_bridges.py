"""tools/ramp_tops.py (every ramp gets its piece 20, in the installed map and in the generator)
and tools/quiet_map.py (unnamed minor road shapes become paths, once)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import polish_house_lots as p  # noqa: E402
import quiet_map as q  # noqa: E402
import ramp_tops as r  # noqa: E402

VENV_PY = ROOT / "tools" / "knoxmap" / "KnoxMap" / ".venv" / "Scripts" / "python.exe"


def bridge():
    """An east ramp (pieces 1..19), a deck, and a west ramp coming down: both stop short."""
    names = ["blends_street_01_32", r.DECK, "fencing_01_2"] + [f"ramps_01_{i}" for i in range(96)]
    sq = {}
    tile = {n: i for i, n in enumerate(names)}
    for seg in range(1, 20):
        sq[(9 + seg, 5, 0)] = [p.NONE_ROOM, 0, tile[f"ramps_01_{r.BASE['E'] + seg - 1}"]]
        sq[(79 - seg, 5, 0)] = [p.NONE_ROOM, 0, tile[f"ramps_01_{r.BASE['W'] + seg - 1}"]]
    for x in range(29, 60):
        sq[(x, 5, 0)] = [p.NONE_ROOM, 0]
        sq[(x, 5, 1)] = [p.NONE_ROOM, tile[r.DECK]]
    sq[(29, 5, 1)].append(tile["fencing_01_2"])                 # a rail across the way
    return {"names": names, "lo": 0, "hi": 1}, sq


def test_ramp_tops():
    header, squares = bridge()
    cells = r.Cells(Path("."))
    cells.cells = {(0, 0): (header, squares, 1), (-1, 0): None, (1, 0): None}
    assert [b["ends"] for b in r.bridges(cells, [(0, 0)])] == [0]   # nobody can climb it
    assert r.fix(cells, [(0, 0)]) == 2
    n = header["names"]
    assert n[squares[(29, 5, 0)][-1]] == "ramps_01_91" and n[squares[(59, 5, 0)][-1]] == "ramps_01_67"
    assert (29, 5, 1) not in squares and (59, 5, 1) not in squares  # deck floor and cross rail gone
    assert [b["ends"] for b in r.bridges(cells, [(0, 0)])] == [2]
    assert r.fix(cells, [(0, 0)]) == 0


GENERATOR = r"""
import sys
sys.path.insert(0, sys.argv[1])
from shapely.geometry import LineString
from generator import structures as S
plan = S.Plan()
class Proj: width = height = 200
S._lay_run(plan, LineString([(10.2, 50), (150.2, 50)]), S._profile([(60, 80)], 1, 140)[0], 1, 6, "road_minor", Proj())
floor = {(x, y, z): t for (x, y, z, layer), t in plan.tiles.items() if layer == "Floor"}
tops = [(x, y) for (x, y, z), t in floor.items() if t in ("ramps_01_91", "ramps_01_67")]
assert len(tops) >= 8, len(tops)
for x, y in tops:
    assert (x, y, 1) not in floor
    assert floor.get((x + 1, y, 1)) == S.DECK_FLOOR or floor.get((x - 1, y, 1)) == S.DECK_FLOOR
print("ok")
"""


@pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
def test_generator_lays_piece_20():
    out = subprocess.run([str(VENV_PY), "-c", GENERATOR, str(ROOT / "tools" / "knoxmap" / "KnoxMap")],
                         capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr[-1500:]


def test_quiet_map():
    ring = lambda x0, y0, x1, y1: "".join(  # noqa: E731
        f'<point x="{x}" y="{y}"/>' for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    feat = lambda pts: f"<feature><geometry><coordinates>{pts}</coordinates></geometry><properties>{q.MINOR}</properties></feature>"  # noqa: E731
    world = f'<world><cell x="1" y="0">{feat(ring(10, 10, 90, 16))}{feat(ring(10, 100, 90, 106))}</cell></world>'
    streets = '<street name="Elm" width="6"><points><point x="310" y="13"/><point x="390" y="13"/></points></street>'
    new, gone, kept = q.demote(world, streets)
    assert len(gone) == 1 and len(kept) == 1 and gone[0][0] == (310.0, 100.0)
    assert new.count(q.PATH) == 1 and new.count(q.MINOR) == 1
    assert q.demote(new, streets)[1] == []


def test_straighten():
    """A lane that jumps pieces is laid 1 to 20; a monument's solid block is left alone."""
    header, squares = bridge()
    cells = r.Cells(Path("."))
    cells.cells = {(0, 0): (header, squares, 1), (-1, 0): None, (1, 0): None}
    r.fix(cells, [(0, 0)])
    tile = {n: i for i, n in enumerate(header["names"])}
    squares[(13, 5, 0)] = [p.NONE_ROOM, 0, tile["ramps_01_74"]]          # piece 3 where piece 4 belongs
    del squares[(10, 5, 0)]                                              # and no foot
    squares[(100, 100, 0)] = [p.NONE_ROOM, tile["ramps_01_19"]]          # a column's block
    before = len(squares)
    assert r.straighten(cells, [(0, 0)]) == (1, 0)
    n = header["names"]
    assert [n[squares[(x, 5, 0)][-1]] for x in (10, 13, 29)] == ["ramps_01_72", "ramps_01_75", "ramps_01_91"]
    assert squares[(100, 100, 0)] == [p.NONE_ROOM, tile["ramps_01_19"]] and len(squares) == before + 1
    assert [b["ends"] for b in r.bridges(cells, [(0, 0)])] == [2]
    assert r.straighten(cells, [(0, 0)]) == (0, 0)


def test_turned_end():
    """A deck with no way up at one end gets a straight flight east; a building in the way stops it."""
    names = ["blends_natural_01_16", r.DECK, "walls_exterior_house_01_0"]
    squares = {(x, y, 0): [p.NONE_ROOM, 0] for x in range(80) for y in range(4, 8)}
    for x in range(10, 21):
        squares[(x, 5, 1)] = [p.NONE_ROOM, 1]
    header = {"names": names, "lo": 0, "hi": 1}
    cells = r.Cells(Path("."))
    cells.cells = {(0, 0): (header, squares, 1), (1, 0): None, (-1, 0): None}
    spec = {"end": {"deck": 1, "rows": (5,), "inside": 12, "old": (0, 0, 1, 1)}}
    assert r.turn_ends(cells, spec) == (1, [])
    assert r.ramp_of(names, squares[(21, 5, 0)]) == ("W", 20) and r.ramp_of(names, squares[(40, 5, 0)]) == ("W", 1)
    assert r.bridges(cells, [(0, 0)])[0]["ends"] == 1                # the only foot is the new one
    assert r.turn_ends(cells, spec) == (0, [])
    squares[(30, 5, 0)] = [p.NONE_ROOM, 0, 2]
    assert r.turn_ends(cells, spec) == (0, ["end"])
