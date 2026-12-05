"""tools/big_building_plans.py: floor plans a player would call a real building."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import big_building_plans as b  # noqa: E402
import building_sanity as s  # noqa: E402


def rect(x0, y0, x1, y1):
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


SHAPES = {
    "rect80x50": rect(0, 0, 80, 50),
    "L": rect(0, 0, 70, 30) | rect(0, 30, 30, 70),
    "spur": rect(0, 0, 60, 40) | rect(60, 10, 80, 12),        # a 2-wide spur off the side
    "long_narrow": rect(0, 0, 100, 9),
    "small": rect(0, 0, 30, 24),
    "irregular": rect(0, 0, 50, 40) | rect(10, 40, 45, 55) | rect(50, 5, 64, 30),
}
SPECS = {
    "warehouse": dict(style="racks", fill=0.6, hall="warehouse", dock="loggingwarehouse", block=None,
                      rooms=(("janitor", 4, 4),)),
    "offices": dict(style="office_floor", fill=0.5, hall="hall"),
    "store": dict(style="aisles", fill=0.6, hall="generalstore", stock="generalstorestorage",
                  block=("office", "bathroom")),
    "units": dict(style="units", fill=0.3, hall="hall", block=("office", "bathroom")),
    "school": dict(style="office_floor", fill=0.5, hall="hall",
                   seq=("classroom", "classroom", "bathroom", "classroom", "janitor", "library", "office")),
    "flats": dict(style="office_floor", fill=0.5, hall="hall",
                  seq=("livingroom", "kitchen", "bedroom", "bathroom", "bedroom")),
    "church": dict(style="church", fill=0.0, hall="church", block=("office", "bathroom", "storage")),
    "factory": dict(style="machines", fill=0.5, hall="factory", dock="factorystorage", block=None,
                    rooms=(("garagestorage", 8, 6),)),
}
PROPS = {"wW": {"WallW": ""}, "wN": {"WallN": ""}, "dW": {"WallW": "", "doorW": ""},
         "dN": {"WallN": "", "doorN": ""}, "grass": {"floor": ""}}


def plan_and_check(F, spec, seed):
    xs = [x for x, _ in F]
    ys = [y for _, y in F]
    outer = {}
    for x, y in F:
        for n, key in (((x - 1, y), ((x, y), "W")), ((x + 1, y), ((x + 1, y), "W")),
                       ((x, y - 1), ((x, y), "N")), ((x, y + 1), ((x, y + 1), "N"))):
            if n not in F:
                outer[key] = "wall"
    bottom = sorted(x for x, y in F if y == max(ys))
    outer[((bottom[len(bottom) // 2], max(ys) + 1), "N")] = "door"
    east = sorted(y for x, y in F if x == max(xs))
    outer[((max(xs) + 1, east[len(east) // 2]), "W")] = "door"
    plan = b.plan_level(F, [], "test", spec, seed, 0, lambda x, y: True,
                        lambda sq, e: outer.get((sq, e)), lambda x, y, r: False)
    edges = dict(outer)
    edges.update(b.plan_edges(plan))
    tiles = {}
    for (sq, e), k in edges.items():
        tiles.setdefault(sq, []).append(("d" if k == "door" else "w") + e)

    def get(x, y):
        return tiles.get((x, y), []) + ([] if (x, y) in F else ["grass"])
    names = {i: rm[0] for i, rm in enumerate(plan.rooms)}
    return plan, s.check_level(get, F, plan.room_of, names, PROPS)


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("kind", sorted(SPECS))
def test_plans_are_sane(shape, kind):
    for seed in (1, 2):
        plan, found = plan_and_check(SHAPES[shape], SPECS[kind], seed)
        assert set(plan.room_of) == SHAPES[shape], "every square in a room"
        found = [f for f in found if f[0] not in ("arm",)] if shape == "spur" else found
        assert found == [], (shape, kind, seed)


def test_the_spur_is_a_passage():
    plan, found = plan_and_check(SHAPES["spur"], SPECS["warehouse"], 1)
    assert plan.rooms[plan.room_of[(70, 10)]][0] == "hall"
    assert found == []


def test_seeded_variation():
    a, _ = plan_and_check(SHAPES["rect80x50"], SPECS["warehouse"], 1)
    b2, _ = plan_and_check(SHAPES["rect80x50"], SPECS["warehouse"], 1)
    c, _ = plan_and_check(SHAPES["rect80x50"], SPECS["warehouse"], 2)
    assert a.room_of == b2.room_of and a.furniture == b2.furniture
    assert a.furniture != c.furniture


def test_moderate_loot():
    plan, _ = plan_and_check(SHAPES["rect80x50"], SPECS["warehouse"], 1)
    assert 0.02 * 4000 < len(plan.furniture) < 0.2 * 4000      # vanilla: ~14 containers per 100 squares
