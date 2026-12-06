"""tools/rebuild_big_buildings.py: a honeycomb level becomes one building with a purpose."""
from __future__ import annotations

import collections
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import rebuild_big_buildings as r  # noqa: E402

FLOOR = "floors_interior_tilesandwood_01_0"
WW, WN, WNW = r.WALL_W, r.WALL_N, r.WALL_NW
SHELF = "furniture_shelving_01_19"
STAIRS = "fixtures_stairs_01_0"
PROPS = {
    FLOOR: {"solidfloor": ""},
    WW: {"WallW": ""},
    WN: {"WallN": ""},
    WNW: {"WallNW": "", "CornerNorthWall": WN, "CornerWestWall": WW},
    SHELF: {"container": "shelves", "solid": ""},
    STAIRS: {"stairsTN1": ""},
    r.DOOR_W[0]: {"DoorWallW": ""}, r.DOOR_W[1]: {"doorFrW": ""}, r.DOOR_W[2]: {"doorW": ""},
    r.DOOR_N[0]: {"DoorWallN": ""}, r.DOOR_N[1]: {"doorFrN": ""}, r.DOOR_N[2]: {"doorN": ""},
    r.RACK_X[0]: {"container": "shelves", "solid": ""}, r.RACK_X[1]: {"container": "shelves", "solid": ""},
    r.RACK_Y[0]: {"container": "shelves", "solid": ""}, r.RACK_Y[1]: {"container": "shelves", "solid": ""},
}

N = 60      # a 60 x 60 building of 10 x 10 storerooms at the cell's corner (10, 10)
X0 = Y0 = 10


class MemPacks(r.Packs):
    def __init__(self, cells):
        super().__init__(Path("."))
        self.cells = cells

    def cell(self, cx, cy):
        return self.cells.get((cx, cy))


def honeycomb():
    names = [FLOOR, WW, WN, WNW, SHELF, STAIRS]
    idx = {n: i for i, n in enumerate(names)}
    sq = {}
    for x in range(X0, X0 + N):
        for y in range(Y0, Y0 + N):
            t = [FLOOR]
            w, n = (x - X0) % 10 == 0, (y - Y0) % 10 == 0
            t += [WNW] if (w and n) else [WW] if w else [WN] if n else []
            if (x - X0) % 10 == 1 and (y - Y0) % 10 not in (0, 5):
                t.append(SHELF)
            sq[(x, y, 0)] = [r.SKIP] + [idx[a] for a in t]
    # the east and south outer walls stand on the squares just outside
    for y in range(Y0, Y0 + N):
        sq[(X0 + N, y, 0)] = [r.SKIP, idx[FLOOR], idx[WW]]
    for x in range(X0, X0 + N):
        sq[(x, Y0 + N, 0)] = [r.SKIP, idx[FLOOR], idx[WN]]
    sq[(X0 + 30, Y0 + 30, 0)].append(idx[STAIRS])
    return names, sq


def header():
    rooms = []
    for i in range(N // 10):
        for j in range(N // 10):
            rooms.append({"name": "warehouse" if (i + j) % 3 else "storage", "z": 0,
                          "rects": [(X0 + 10 * i, Y0 + 10 * j, 10, 10)], "objects": []})
    rooms.append({"name": "kitchen", "z": 0, "rects": [(200, 200, 5, 5)], "objects": []})   # another building
    return {"rooms": rooms, "buildings": [list(range(len(rooms) - 1)), [len(rooms) - 1]]}


def test_detects_the_honeycomb_only():
    h = header()
    found = r.candidates(h)
    assert [(b, z, len(rids)) for b, z, rids, _ in found] == [(0, 0, 36)]
    # a few real rooms is a building, not a honeycomb
    h["rooms"] = [{"name": "warehouse", "z": 0, "rects": [(0, 0, 30, 30)], "objects": []}] * 9
    h["buildings"] = [list(range(9))]
    assert r.candidates(h) == []
    # never a landmark
    h = header()
    h["rooms"][0]["name"] = "sgf_lab"
    assert r.candidates(h) == []


def rebuilt(purpose="distribution"):
    names, sq = honeycomb()
    packs = MemPacks({(0, 0): (names, sq)})
    foot = {(x, y) for x in range(X0, X0 + N) for y in range(Y0, Y0 + N)}
    level = r.Level(packs, 0, 0, 0, foot, PROPS)
    made, pieces = r.rebuild_level(level, purpose, 12345, None)
    return level, foot, made, pieces


def test_rebuild_opens_the_floor_and_keeps_the_shell():
    level, foot, made, pieces = rebuilt()
    tiles = {c: level.tiles(*c) for c in foot}
    # the outer walls stay: the west and north edges of the footprint
    assert all(any(t in (WW, WNW) for t in tiles[(X0, y)]) for y in range(Y0, Y0 + N))
    assert all(any(t in (WN, WNW) for t in tiles[(x, Y0)]) for x in range(X0, X0 + N))
    # the stairs stay
    assert STAIRS in tiles[(X0 + 30, Y0 + 30)]
    # the old shelves are gone and far fewer containers come back
    assert not any(SHELF in t for t in tiles.values())
    containers = sum(1 for t in tiles.values() for a in t if "container" in PROPS.get(a, {}))
    assert 0 < containers < 0.12 * len(foot)
    # every square belongs to exactly one new room
    seen = collections.Counter(c for _n, sqs in made for c in sqs)
    assert set(seen) == foot and max(seen.values()) == 1
    names = [n for n, _ in made]
    assert "warehouse" in names and "office" in names and "bathroom" in names
    assert all(len(sqs) <= 72 * 72 for _n, sqs in made)
    # doors: at least one per walled room, and nothing a player would call broken
    doors = sum(1 for t in tiles.values() if r.DOOR_W[2] in t or r.DOOR_N[2] in t)
    assert doors >= len([n for n in names if n in ("office", "bathroom", "breakroom", "janitor")])
    assert sanity(level, made) == []


def sanity(level, made):
    import building_sanity as bs
    owner = {c: i for i, (_n, sqs) in enumerate(made) for c in sqs}
    names = {i: n for i, (n, _s) in enumerate(made)}
    return bs.check_level(level.tiles, set(level.F), owner, names, PROPS)


def test_rebuild_is_deterministic():
    a = rebuilt()
    b = rebuilt()
    assert a[2] == b[2] and a[3] == b[3]
    assert a[0].packs.changed == b[0].packs.changed


def test_apply_rooms_renumbers():
    h = header()
    plan = {"replace": list(range(36)),
            "added": {"0": [{"name": "warehouse", "z": 0, "rects": [(X0, Y0, N, N)]}]}}
    r.apply_rooms(h, plan)
    assert [x["name"] for x in h["rooms"]] == ["kitchen", "warehouse"]
    assert h["buildings"] == [[1], [0]]


def test_rects_cover_cells():
    cells = {(x, y) for x in range(5, 200) for y in range(3, 9)} | {(7, 20)}
    rects = r.rects_from(cells)
    assert r.cells_of(rects) == cells
    assert all(w <= 80 and h <= 80 for _x, _y, w, h in rects)


def test_a_rebuilt_level_is_not_found_again():
    _level, _foot, made, _pieces = rebuilt()
    big = made * 10                                  # even with 40+ rooms
    h = {"rooms": [{"name": n, "z": 0, "rects": r.rects_from(sqs), "objects": []} for n, sqs in big],
         "buildings": [list(range(len(big)))]}
    assert r.candidates(h) == []


def test_every_purpose_gives_a_sane_building():
    for purpose in r.PURPOSES:
        if purpose in ("rooms",):
            continue
        level, foot, made, _pieces = rebuilt(purpose)
        assert sanity(level, made) == [], purpose
        assert {c for _n, sqs in made for c in sqs} == foot


def test_a_maze_level_becomes_rooms_along_corridors():
    names, sq = honeycomb()
    packs = MemPacks({(0, 0): (names, sq)})
    foot = {(x, y) for x in range(X0, X0 + N) for y in range(Y0, Y0 + N)}
    level = r.Level(packs, 0, 0, 0, foot, PROPS)
    area = collections.Counter({"classroom": 2000, "bathroom": 300, "office": 400, "hall": 800})
    spec = dict(r.PURPOSES["rooms"], seq=r.room_sequence(area, 7))
    made, _pieces = r.rebuild_level(level, "rooms", 7, None, spec)
    got = collections.Counter(n for n, _s in made)
    assert got["classroom"] >= 4 and got["bathroom"] >= 1 and got["hall"] >= 1
    assert sanity(level, made) == []
