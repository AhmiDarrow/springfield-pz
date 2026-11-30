"""vanilla_library.lost_squares: a building stamped alone keeps every square it needs only
when no other building holds its room squares or the squares of its east/south walls."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vanilla_library as V  # noqa: E402

NONE = 0xFFFFFFFF
ROOMS = [{"name": "kitchen", "z": 0, "rects": [(10, 10, 3, 2)]}]   # room id 0 is ours


def _pack(owner=lambda x, y: 0):
    """Our 3x2 room and a 1-square ring round it, outside rooms (NONE) unless owner says."""
    sq = {}
    for x in range(9, 14):
        for y in range(9, 13):
            inside = 10 <= x < 13 and 10 <= y < 12
            sq[(x, y, 0)] = [owner(x, y) if inside else NONE, 1]
    return sq


def test_a_building_alone_loses_nothing():
    assert V.lost_squares([0], ROOMS, _pack(), NONE) == 0


def test_room_squares_held_by_another_building():
    # vanilla drew a restaurant (room 7) over two of our kitchen squares
    sq = _pack(lambda x, y: 7 if (x, y) in ((10, 10), (11, 10)) else 0)
    assert V.lost_squares([0], ROOMS, sq, NONE) == 2


def test_room_square_with_no_data():
    sq = _pack()
    del sq[(12, 11, 0)]
    assert V.lost_squares([0], ROOMS, sq, NONE) == 1


def test_south_wall_on_the_neighbours_room():
    # the house next door (room 4) starts on the row our south wall stands on
    sq = _pack()
    for x in range(10, 13):
        sq[(x, 12, 0)] = [4, 1]
    assert V.lost_squares([0], ROOMS, sq, NONE) == 3


def test_west_and_north_rings_are_ours_to_share():
    # a neighbour to the north or west: our walls there stand on our own squares
    sq = _pack()
    for x in range(10, 13):
        sq[(x, 9, 0)] = [4, 1]
    for y in range(10, 12):
        sq[(9, y, 0)] = [4, 1]
    assert V.lost_squares([0], ROOMS, sq, NONE) == 0
