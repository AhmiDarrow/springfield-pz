"""tools/roof_plant.py: ducting, pipes and vents on flat roofs, adding only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import roof_plant as r  # noqa: E402


def building(size=30):
    header = {"names": [r.TAR, r.CUBES[1]], "lo": 0, "hi": 1, "buildings": [[0]],
              "rooms": [{"name": "office", "z": 0, "rects": [(10, 10, size, size)], "objects": []}]}
    squares = {(x, y, 1): [r.NONE, 0] for x in range(10, 10 + size) for y in range(10, 10 + size)}
    for x in range(15, 36, 5):
        squares[(x, 20, 1)] = [r.NONE, 0, 1]
    return header, squares


def test_plant_adds_only_and_stays_off_the_edge():
    header, squares = building()
    before = {k: list(v) for k, v in squares.items()}
    assert r.plant(header, squares) > 0
    names = header["names"]
    changed = {k for k in squares if squares[k] != before[k]}
    assert set(squares) == set(before)
    for k in changed:
        assert squares[k][:-1] == before[k] and before[k] == [r.NONE, 0]      # bare tar, nothing removed
        assert 10 < k[0] < 39 and 10 < k[1] < 39
    laid = [names[squares[k][-1]] for k in changed]
    assert r.VENT in laid and r.FAN in laid and (r.DUCT_X in laid or r.DUCT_Y in laid)
    assert r.plant(header, squares) == 0                                      # once


def test_no_plant_on_a_deck_with_nothing_under_it():
    header, squares = building()
    header["rooms"] = []
    assert r.plant(header, squares) == 0


def test_roof_over_an_indoor_floor_with_no_room_listed():
    header, squares = building()
    header["rooms"] = []
    header["names"].append("floors_interior_carpet_01_12")
    for k in list(squares):
        squares[(k[0], k[1], 0)] = [r.NONE, 2]
    assert r.plant(header, squares) > 0


def test_small_roof_left_alone():
    header, squares = building(size=7)
    assert r.plant(header, squares) == 0
