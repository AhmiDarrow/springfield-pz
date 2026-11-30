"""tools/polish_underground.py: rock for the cave build's stand-in tiles, lamps, and nothing above ground."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import polish_underground as u  # noqa: E402

NAMES = ["blends_natural_01_16", "carpentry_02_56", "industry_01_0", "industry_01_1",
         "floors_interior_tilesandwood_01_18", "furniture_storage_02_16"]


def cell():
    header = {"names": list(NAMES), "lo": -3, "hi": 0, "buildings": [], "rooms": [
        {"name": "sgf_warehouse", "z": -1, "rects": [(0, 0, 20, 20)], "objects": []},
        {"name": "sgf_cheesebunker", "z": -2, "rects": [(0, 0, 20, 20)], "objects": []},
        {"name": "sgf_caveleg", "z": -3, "rects": [(0, 0, 20, 20)], "objects": []},
        {"name": "basement", "z": -1, "rects": [(40, 40, 4, 4)], "objects": []}]}
    squares = {}
    for x in range(20):
        for y in range(20):
            squares[(x, y, 0)] = [u.NONE, 0]
            squares[(x, y, -1)] = [0, 1] + ([2] if x == 0 else []) + ([3] if y == 0 else [])
            squares[(x, y, -2)] = [1, 4]
            squares[(x, y, -3)] = [2, 1]
    squares[(5, 5, -1)].append(5)                       # a crate: no lamp on it
    for x in range(40, 44):
        for y in range(40, 44):
            squares[(x, y, -1)] = [3, 1, 2]             # a house's basement in the same tiles
    return header, squares


def test_polish():
    header, squares = cell()
    before = {k: list(v) for k, v in squares.items()}
    stats = u.polish(header, squares, 0, 0)
    names = header["names"]
    tiles = lambda k: [names[t] for t in squares[k][1:]]  # noqa: E731
    assert all(squares[k] == before[k] for k in before if k[2] == 0)             # the surface
    assert all(squares[(x, y, -1)] == [3, 1, 2] for x in range(40, 44) for y in range(40, 44))
    assert tiles((0, 0, -1))[0] in u.FLOORS["mine"] and u.WALLS["mine"]["w"] in tiles((0, 0, -1))
    assert tiles((3, 3, -3))[0] in u.FLOORS["cave"]
    assert tiles((4, 4, -1))[-1] == u.HUNG_LAMP and tiles((4, 4, -2)) == [NAMES[4], u.HUNG_LAMP]
    assert u.HUNG_LAMP not in tiles((5, 5, -1)) and NAMES[5] in tiles((5, 5, -1))
    assert not any(n in ("carpentry_02_56", "industry_01_0") for k in squares if k[2] < 0 and k[0] < 20
                   for n in tiles(k))
    assert stats["floors"] == 800 and stats["walls"] == 40 and stats["lamps"] >= 8
    again = {k: list(v) for k, v in squares.items()}
    assert not any(u.polish(header, squares, 0, 0)[k] for k in ("floors", "walls")) and squares[(0, 0, -1)] == again[(0, 0, -1)]


def test_entrance():
    header, squares = cell()
    header["hi"] = 0
    for x in range(60):
        for y in range(60):
            squares.setdefault((x, y, 0), [u.NONE, 0])
    for y in (21, 22, 23):
        del squares[(32, y, 0)]                          # the stair hole
    names = header["names"]
    names += ["fixtures_stairs_01_10", "fixtures_stairs_01_9", "fixtures_stairs_01_8"]
    for i, y in enumerate((21, 22, 23)):
        squares[(32, y, -1)] = [u.NONE, 1, len(names) - 3 + i]                   # the flight, top at the north
    assert u.entrance(header, squares, "gate", (32, 21)) > 0
    assert header["rooms"][-1] == {"name": u.GATEHOUSE, "z": 0, "rects": [(30, 20, 5, 6)], "objects": []}
    assert header["hi"] == 1
    assert all((32, y, 0) not in squares for y in (21, 22, 23))                  # still open
    assert any("fixtures_doors" in names[t] for t in squares[(32, 20, 0)][1:])
    assert u.FENCE["n"] not in [names[t] for t in squares[(38, 20, 0)][1:]]      # the truck gate
    assert u.entrance(header, squares, "gate", (32, 21)) == 0                    # once


def test_mouth():
    header, squares = cell()
    for x in range(60):
        for y in range(60):
            squares.setdefault((x, y, 0), [u.NONE, 0])
    names = header["names"]
    names += ["fixtures_stairs_01_10", "fixtures_stairs_01_9", "fixtures_stairs_01_8"]
    for i, y in enumerate((41, 42, 43)):
        del squares[(32, y, 0)]
        squares[(32, y, -1)] = [u.NONE, 1, len(names) - 3 + i]
    assert u.entrance(header, squares, "mouth", (32, 41)) > 0
    rocks = {k: names[t] for k, v in squares.items() if k[2] == 0 for t in v[1:] if names[t] in u.ROCKS}
    collar = [(31, y, 0) for y in (41, 42, 43, 44)] + [(33, y, 0) for y in (41, 42, 43, 44)] + [(32, 44, 0)]
    assert set(collar) <= set(rocks)
    assert [rocks[(31, y, 0)] for y in (41, 42, 43)] == [u.ROCK_LOW, u.ROCK_MID, u.ROCK]   # rises inward
    assert rocks[(32, 44, 0)] == u.ROCK_TALL
    assert not [k for k in rocks if k[1] <= 40 or (k[0] == 32 and k[1] <= 43)]   # the way in is clear
    assert u.entrance(header, squares, "mouth", (32, 41)) == 0
    assert u.mouth_rocks(header, squares, (32, 41)) == 0                         # settled


def test_mouth_rocks_mends_the_block_collar():
    header, squares = cell()
    names = header["names"]
    names += ["fixtures_stairs_01_10", u.FLOORS["cave"][0], u.ROCK, "blends_natural_01_70"]
    for x in range(28, 37):
        for y in range(36, 48):
            squares[(x, y, 0)] = [u.NONE, len(names) - 1]
    squares[(32, 41, -1)] = [u.NONE, names.index("fixtures_stairs_01_10")]
    for x in range(29, 36):
        for y in range(37, 47):
            squares[(x, y, 0)] = [u.NONE, names.index(u.FLOORS["cave"][0])]
    for k in ((31, 41, 0), (33, 41, 0), (32, 44, 0)):
        squares[k].append(names.index(u.ROCK))
    assert u.mouth_rocks(header, squares, (32, 41)) > 0
    assert names[squares[(32, 44, 0)][-1]] == u.ROCK_TALL
    assert names[squares[(29, 37, 0)][1]] == "blends_natural_01_70"              # the corner takes the lawn's grass
    assert u.mouth_rocks(header, squares, (32, 41)) == 0


def test_missing_flight_and_walk():
    """A cave two levels under its room with one flight between: the walk stops short,
    link_flights builds the other flight, the walk reaches the cave."""
    import underground_walk as w
    names = ["blends_natural_01_16", "floors_interior_tilesandwood_01_18",
             "fixtures_stairs_01_10", "fixtures_stairs_01_9", "fixtures_stairs_01_8", u.FLOORS["cave"][0]]
    header = {"names": names, "lo": -3, "hi": 0, "buildings": [], "rooms": [
        {"name": "sgf_cavernmouth", "z": -1, "rects": [(10, 10, 9, 9)], "objects": []},
        {"name": "sgf_caveleg", "z": -3, "rects": [(10, 20, 9, 9)], "objects": []}]}
    squares = {(x, y, 0): [u.NONE, 0] for x in range(40) for y in range(40)}
    for x in range(10, 19):
        for y in range(10, 19):
            squares[(x, y, -1)] = [0, 1]
        for y in range(20, 29):
            squares[(x, y, -3)] = [1, 5]
    for i, y in enumerate((11, 12, 13)):                       # the surface flight
        del squares[(12, y, 0)]
        squares[(12, y, -1)] = [0, 1, 2 + i]
    for i, y in enumerate((20, 21, 22)):                       # the cave's flight: comes up into nothing on -2
        squares[(14, y, -3)] = [1, 5, 2 + i]
    assert [e["lowest"] for e in w.walk(header, squares)] == [-1]
    assert u.link_flights(header, squares) == 1
    assert all((14, y, -1) not in squares for y in (16, 17, 18))                 # the opening over the new flight
    assert [e["lowest"] for e in w.walk(header, squares)] == [-3]
    assert u.link_flights(header, squares) == 0


def test_bunker_rooms():
    header, squares = cell()
    header["rooms"][1]["rects"] = [(0, 0, 40, 40)]
    for x in range(40):
        for y in range(40):
            squares[(x, y, -2)] = [1, 4]
    assert u.bunker_rooms(header, squares) > 0
    names = header["names"]
    has = lambda k, t: t in [names[i] for i in squares[k][1:]]  # noqa: E731
    assert has((18, 3, -2), u.WALLS["bunker"]["w"]) and has((22, 3, -2), u.WALLS["bunker"]["w"])
    assert not has((18, 7, -2), u.WALLS["bunker"]["w"])                          # a doorway
    assert has((5, 16, -2), u.WALLS["bunker"]["n"]) and not has((19, 16, -2), u.WALLS["bunker"]["n"])
    assert u.bunker_rooms(header, squares) == 0


def test_ceilings():
    header, squares = cell()
    for x in range(20):
        for y in range(20):
            del squares[(x, y, -2)]                              # a cave with two empty levels over it
    header["rooms"] = [r for r in header["rooms"] if r["z"] != -2]
    names = header["names"]
    names.append("fixtures_stairs_01_10")
    squares[(5, 5, -3)].append(len(names) - 1)
    squares[(10, 10, -2)] = [u.NONE, 1]                          # a landing that was there
    before = {k: list(v) for k, v in squares.items()}
    assert u.ceilings(header, squares) == 20 * 20 - 2            # not over the stair, not on the landing
    assert (5, 5, -2) not in squares
    assert all(squares[k] == before[k] for k in before if k[2] != -2)
    tiles = lambda k: [names[t] for t in squares[k][1:]]         # noqa: E731
    assert u.WALLS["cave"]["w"] in tiles((10, 10, -2)) and u.WALLS["cave"]["n"] in tiles((10, 10, -2))
    assert u.WALLS["cave"]["w"] in tiles((11, 10, -2)) and u.WALLS["cave"]["n"] in tiles((10, 11, -2))
    assert u.ceilings(header, squares) == 0


def test_name_listed_twice():
    """unpad_names.py leaves one name in two slots of a cell's table; squares use either."""
    header, squares = cell()
    names = header["names"]
    names += ["carpentry_02_56", "industry_01_0"]
    squares[(2, 2, -3)] = [2, len(names) - 2, len(names) - 1]
    u.polish(header, squares, 0, 0)
    assert not any(names[t] in ("carpentry_02_56", "industry_01_0")
                   for k, v in squares.items() if k[2] < 0 and k[0] < 20 for t in v[1:])


def test_whole_ground_under_a_new_level():
    import whole_chunks as wc
    header, squares = {"names": [wc.GRASS[0], "roofs_30_06_29"]}, {(3, 3, 0): [u.NONE, 0], (3, 3, 1): [u.NONE, 1],
                                                              (20, 20, 0): [u.NONE, 0]}
    assert u.whole_ground(header, squares) == 63                  # its chunk only
    assert not wc.needs(squares) and u.whole_ground(header, squares) == 0


def test_furnishing():
    header, squares = cell()
    header["rooms"][1]["rects"] = [(0, 0, 40, 40)]
    header["rooms"][3].update(name="sgf_breach")
    for x in range(40):
        for y in range(40):
            squares[(x, y, -2)] = [1, 4]
    for x in range(40, 60):
        for y in range(40, 60):
            squares[(x, y, -1)] = [3, 4]
    header["rooms"][3]["rects"] = [(40, 40, 20, 20)]
    u.bunker_rooms(header, squares)
    before = {k: list(v) for k, v in squares.items()}
    assert u.furnish_bunker(header, squares) > 10 and u.dress_cellars(header, squares) == len(u.CELLAR)
    changed = [k for k in squares if squares[k] != before[k]]
    assert all(len(before[k]) == 2 for k in changed)                  # never on a wall or a fitting
    assert u.furnish_bunker(header, squares) == 0 and u.dress_cellars(header, squares) == 0


def test_half_height_walls_raised():
    low, high = list(u.LOW_WALLS)[0], u.WALLS["bunker"]["w"]
    frame = "fixtures_doors_frames_01_38"
    header = {"names": [low, frame], "rooms": [{"name": u.GATEHOUSE, "z": 0, "rects": [(0, 0, 2, 2)], "objects": []}]}
    squares = {(0, 0, -2): [1, 0], (1, 0, 0): [0, 1], (9, 9, 0): [u.NONE, 1]}
    assert u.raise_walls(header, squares) == 2
    n = header["names"]
    assert n[squares[(0, 0, -2)][1]] == high and n[squares[(1, 0, 0)][1]] == "walls_commercial_01_59"
    assert n[squares[(9, 9, 0)][1]] == frame                       # elsewhere a double-door frame stays
    assert u.raise_walls(header, squares) == 0
