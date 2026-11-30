"""D7: a town's real core off its box counts as the town (metro_warp.town_extra_boxes), the
same in lots_target, metro_warp and the tools that test a town's ground."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import lots_target as L  # noqa: E402
import metro_warp as mw  # noqa: E402

SPEC = json.loads((ROOT / "tools" / "metro_region.json").read_text(encoding="utf-8"))


def test_rect_minus():
    assert mw.rect_minus([0, 0, 10, 10], [20, 20, 30, 30]) == [[0, 0, 10, 10]]
    got = mw.rect_minus([0, 0, 10, 10], [3, 3, 7, 7])
    assert sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in got) == 100 - 16
    assert mw.rect_minus([0, 0, 10, 10], [0, 0, 10, 10]) == []


def test_extras_are_off_every_box():
    extras = mw.town_extra_boxes(SPEC)
    assert set(extras) == {"willard", "republic", "rogersville"}
    boxes = [SPEC["city_world_box"]] + [t["world_box"] for t in SPEC["towns"]]
    for pieces in extras.values():
        for p in pieces:
            assert all(mw.rect_minus(p, b) == [p] for b in boxes), p


def test_willard_north_of_the_city_is_willard():
    R = mw.load(str(ROOT / "tools" / "metro_region.json"))
    for X, Y, want in ((42000, 37000, "willard"), (38000, 40000, "willard"),
                       (42000, 61000, "republic"), (76800, 55000, "rogersville"), (50000, 50000, None)):
        t = L.town_at(X, Y)
        assert (t.key if t else None) == want, (X, Y)
        assert R.town_at_world(X, Y) == (want or "springfield"), (X, Y)
    assert L.town_of_cell(42000 // 256, 37000 // 256).key == "willard"
