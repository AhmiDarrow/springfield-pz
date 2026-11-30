"""tools/furnish_rooms.py: bare rooms are furnished, with a clear square round everything."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import furnish_rooms as f  # noqa: E402

NONE = 0xFFFFFFFF


def cell(name):
    header = {"names": ["floors_interior_tilesandwood_01_0", "walls_interior_house_01_0", "fixtures_doors_01_0"],
              "rooms": [{"name": name, "z": 0, "rects": [(0, 0, 20, 14)], "objects": []}], "buildings": [[0]]}
    squares = {(x, y, 0): [0, 0] for x in range(20) for y in range(14)}
    for x in range(20):
        squares[(x, 0, 0)].append(1)
    squares[(10, 0, 0)] = [0, 0, 2]                     # a door
    return header, squares


def test_warehouse_keeps_clear_of_walls_and_doors():
    header, squares = cell("warehouse")
    before = {k: list(v) for k, v in squares.items()}
    done = f.furnish(header, squares)
    changed = {k for k in squares if squares[k] != before[k]}
    assert done["warehouse"] == 1 and done["_pieces"] == len(changed) > 12
    for x, y, z in changed:
        assert len(before[(x, y, z)]) == 2              # bare floor before
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                assert len(before.get((x + dx, y + dy, z), [])) == 2     # inside, no wall or door beside it
    shelves = [header["names"][squares[k][-1]] for k in changed]
    assert shelves.count(f.SHELVES[0]) == shelves.count(f.SHELVES[1])    # never half a shelf
    assert not f.furnish(header, squares)               # once


def test_a_house_hall_and_a_basement_are_left():
    for name in ("hall", "sgf_warehouse", "bedroom"):
        header, squares = cell(name)
        assert not f.furnish(header, squares)


def test_mall_concourse_once():
    header, squares = cell("hall")
    header["rooms"] += [{"name": n, "z": 0, "rects": [(40, 40, 2, 2)], "objects": []}
                        for n in ("foodcourt", "departmentstore")]
    header["buildings"] = [[0, 1, 2]]
    assert f.furnish(header, squares)["mall concourse"] == 1
    assert not f.furnish(header, squares)


def test_fountain_court_once():
    header, squares = cell("hall")
    header["rooms"] += [{"name": n, "z": 0, "rects": [(40, 40, 2, 2)], "objects": []}
                        for n in ("foodcourt", "departmentstore")]
    header["buildings"] = [[0, 1, 2]]
    assert f.fountain_court(header, squares) == len(f.COURT)
    assert f.fountain_court(header, squares) == 0
    house, sq = cell("hall")
    assert f.fountain_court(house, sq) == 0                 # not a mall


def test_mall_bathroom_rows():
    header, squares = cell("bathroom")
    header["rooms"] += [{"name": n, "z": 0, "rects": [(40, 40, 2, 2)], "objects": []}
                        for n in ("foodcourt", "departmentstore")]
    header["buildings"] = [[0, 1, 2]]
    n = f.mall_bathrooms(header, squares)
    names = header["names"]
    got = {k: names[v[-1]] for k, v in squares.items() if names[v[-1]] in (f.TOILET, f.SINK)}
    assert n == len(got) > 6 and all(abs(x - 10) > 2 or y > 2 for x, y, _ in got)      # clear of the door
    assert all(y == 13 for (x, y, _), t in got.items() if t == f.TOILET)
    assert all(x == 0 for (x, y, _), t in got.items() if t == f.SINK)
    assert f.mall_bathrooms(header, squares) == 0
