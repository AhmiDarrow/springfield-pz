"""tools/building_sanity.py finds what a player would call broken; tools/building_surgery.py
repairs strip rooms and cut-off rooms."""
from __future__ import annotations

import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import building_sanity as bs  # noqa: E402
import building_surgery as surgery  # noqa: E402
import rebuild_big_buildings as r  # noqa: E402
from test_rebuild_big_buildings import FLOOR, PROPS, WN, WNW, WW, MemPacks  # noqa: E402

W, H = 20, 12


def building(strip=True, inner_door=True):
    """20 x 12: a 3-deep strip along the north side (the way in), two rooms below it."""
    names = [FLOOR, WW, WN, WNW, *r.DOOR_W, *r.DOOR_N]
    idx = {n: i for i, n in enumerate(names)}
    sq = {}
    for x in range(W + 1):
        for y in range(H + 1):
            t = [FLOOR]
            inside = x < W and y < H
            w = x in (0, 10, W) and y < H and (x != 10 or y >= 3)
            n = (y in (0, H) or (y == 3 and strip)) and x < W
            if not inside and not (x == W and y < H) and not (y == H and x < W):
                continue
            if w and n:
                t.append(WNW)
            elif w:
                t.append(WW)
            elif n:
                t.append(WN)
            sq[(x, y, 0)] = [r.SKIP] + [idx[a] for a in t]
    # the way in: a door on the north wall of the strip; doors from the strip into each room
    def door(x, y, e):
        v = [i for i in sq[(x, y, 0)] if i == r.SKIP or names[i] not in (WN, WW, WNW)]
        v += [idx[a] for a in (r.DOOR_N if e == "N" else r.DOOR_W)]
        sq[(x, y, 0)] = v
    door(5, 0, "N")
    if inner_door:
        door(4, 3, "N")
        door(15, 3, "N")
    rooms = {0: "storage", 1: "office", 2: "office"}
    owner = {}
    for x in range(W):
        for y in range(H):
            owner[(x, y)] = 0 if (y < 3 and strip) else (1 if x < 10 else 2)
    return MemPacks({(0, 0): (names, sq)}), owner, rooms


def level_of(packs, owner):
    return r.Level(packs, 0, 0, 0, set(owner), PROPS)


def test_finds_the_strip_and_repairs_it():
    packs, owner, names = building()
    level = level_of(packs, owner)
    names[0] = "storage"
    # the strip is 20 x 3: not over 8 to 1, so widen the building's idea of it
    found = bs.check_level(level.tiles, set(owner), owner, names, PROPS)
    assert found == []
    assert surgery.is_strip("storage", {(x, y) for x in range(30) for y in range(3)})
    assert not surgery.is_strip("hall", {(x, y) for x in range(30) for y in range(3)})


def test_merge_strips_shares_the_strip_out():
    packs, owner, names = building()
    level = level_of(packs, owner)
    # make the strip a real strip: 20 long, 2 deep is not enough rooms; force the rule
    old = surgery.is_strip
    surgery.is_strip = lambda n, s: n == "storage"
    try:
        changed = surgery.merge_strips(level, owner, names)
    finally:
        surgery.is_strip = old
    assert changed[0] == set()
    assert {owner[(x, 1)] for x in range(10)} == {1} and {owner[(x, 1)] for x in range(10, 20)} == {2}
    # the old strip wall is gone, a wall now splits the strip between the two rooms
    assert not any("N" in r.edges_of(t, PROPS) for t in level.tiles(3, 3))
    assert any("W" in r.edges_of(t, PROPS) for t in level.tiles(10, 1))
    # the east room lost its way in with the strip wall: a door to the west room puts it back
    assert surgery.open_doors(level, owner, names) == 1
    assert bs.check_level(level.tiles, set(owner), owner, names, PROPS) == []


def test_open_doors_reaches_a_cut_off_room():
    packs, owner, names = building(inner_door=False)
    level = level_of(packs, owner)
    found = bs.check_level(level.tiles, set(owner), owner, names, PROPS)
    assert sorted(k for k, _ in found) == ["doorless", "doorless"]
    made = surgery.open_doors(level, owner, names)
    assert made == 2
    assert bs.check_level(level.tiles, set(owner), owner, names, PROPS) == []
    assert surgery.open_doors(level, owner, names) == 0          # a second run: nothing to do


def test_maze_and_sliver():
    # a 2-wide corridor that winds back and forth: a maze
    F = set()
    for k in range(8):
        F |= {(x, k * 4 + y) for x in range(40) for y in range(2)}
        F |= {((39 if k % 2 == 0 else 0), k * 4 + y) for y in range(2, 4)}
    owner = {c: 0 for c in F}
    found = bs.check_level(lambda x, y: ["dW"] if (x, y) == (0, 0) else [], F, owner, {0: "hall"},
                           {"dW": {"WallW": "", "doorW": ""}})
    kinds = {k for k, _ in found}
    assert "maze" in kinds
    thin = {(x, y) for x in range(20) for y in range(3)}
    assert ("sliver", "20x3") in bs.check_level(lambda x, y: [], thin, {c: 0 for c in thin}, {0: "garage"}, {})
