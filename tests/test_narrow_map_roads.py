"""tools/narrow_map_roads.py: town road shapes narrow along their centre line and still meet."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("shapely")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import narrow_map_roads as n  # noqa: E402

STREETS = ('<street name="Elm" width="8"><points><point x="0" y="104"/><point x="60" y="104"/>'
           '<point x="120" y="104"/></points></street>')


def test_narrow_and_still_meet():
    lines = n.centre_lines(STREETS)
    a = n.narrow([(0, 100), (60, 100), (60, 108), (0, 108)], lines, 0.5)
    b = n.narrow([(60, 100), (120, 100), (120, 108), (60, 108)], lines, 0.5)
    for ring in (a, b):
        ys = [y for _x, y in ring]
        assert max(ys) - min(ys) == 5
    assert max(x for x, _ in a) == 60 == min(x for x, _ in b)
    assert n.narrow([(0, 300), (60, 300), (60, 308), (0, 308)], lines, 0.5) is None     # no street through it
    assert n.narrow([(0, 100), (60, 100), (60, 108), (0, 108)], lines, 1.0) is None     # the city


def test_names_in_town_only():
    new, count = n.narrow_names(STREETS, lambda x, y: 0.5)
    assert count == 1 and 'width="5"' in new
    assert n.narrow_names(STREETS, lambda x, y: 1.0) == (STREETS, 0)
