"""tools/demolish_slivers.py, tools/building_sanity.patchwork, big_building_plans.blocks_of."""
from __future__ import annotations

import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import big_building_plans as b  # noqa: E402
import building_sanity as s  # noqa: E402
import demolish_slivers as d  # noqa: E402


def rect(x0, y0, x1, y1):
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def test_sliver_rule():
    assert d.is_sliver(rect(0, 0, 3, 16))          # a house three squares wide
    assert d.is_sliver(rect(0, 0, 40, 2))
    assert not d.is_sliver(rect(0, 0, 4, 30))      # four across is a narrow building, not a sliver
    assert not d.is_sliver(rect(0, 0, 3, 8))       # a short one is a porch or a shed
    assert "shed" in d.OUTBUILDINGS and "livingroom" not in d.OUTBUILDINGS


def test_patchwork_flags_knoxmap_halls_not_a_corridor_plan():
    knox = {i: ("office", 25) for i in range(24)}
    knox.update({100 + i: ("hall", 12) for i in range(4)})     # stubs off the spine
    knox[200] = ("hall", 150)
    assert s.patchwork(knox, 1200)
    plan = {i: ("office", 40) for i in range(24)}
    plan[100] = ("hall", 300)
    plan[101] = ("lobby", 60)
    assert s.patchwork(plan, 1300) is None
    flats = {i: (n, 30) for i, n in enumerate(["bedroom", "kitchen", "livingroom", "bathroom"] * 6)}
    flats.update({100 + i: ("hall", 10) for i in range(5)})
    assert s.patchwork(flats, 900) is None                    # apartments: residential, left alone
    mall = dict(knox)
    mall[300] = ("departmentstore", 200)
    assert s.patchwork(mall, 1400) is None                    # the mall is hand-built


def test_blocks_of_splits_wings():
    L = rect(0, 0, 70, 30) | rect(0, 30, 30, 70)
    blocks = b.blocks_of(L)
    assert blocks[0] == (0, 0, 69, 29)
    assert blocks[1] == (0, 30, 29, 69)
    annex = rect(0, 0, 40, 40) | rect(-8, -20, 10, 0)
    assert b.blocks_of(annex)[0] == (0, 0, 39, 39)


def test_office_floor_with_lobby_has_rooms_off_corridors():
    F = rect(0, 0, 44, 40)
    spec = dict(style="office_floor", fill=0.3, hall="hall",
                seq=("policeoffice", "prisoncells", "office", "bathroom", "office"))
    plan = b.plan_level(F, [], "rooms", spec, 7, 0, lambda x, y: True,
                        lambda c, e: "door" if c == (22, 0) and e == "N" else None, lambda x, y, r: False)
    names = [n for n, _s, _w in plan.rooms]
    assert "lobby" in names and "hall" in names
    halls = [sqs for n, sqs, _w in plan.rooms if n == "hall"]
    assert len(halls) == 1
    walled = [sqs for n, sqs, w in plan.rooms if w]
    assert all(len(q) <= 200 for q in walled)
