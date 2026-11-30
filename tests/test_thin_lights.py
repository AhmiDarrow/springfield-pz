"""tools/thin_lights.py: crowded cells come down to MOST, spread out; the rest is untouched."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import thin_lights as t  # noqa: E402


def test_thin():
    header = {"names": ["blends_street_01_96", t.POLES[0], t.HEADS[0]]}
    squares = {}
    for i in range(30):
        for row in (10, 40):
            squares[(i * 8, row, 0)] = [0xFFFFFFFF, 0, 1]
            squares[(i * 8, row, 1)] = [0xFFFFFFFF, 2]
    before, gone = t.thin(header, squares)
    left = [(x, y) for (x, y, z), v in squares.items() if z == 0 and 1 in v]
    assert before == 60 and before - gone == len(left) <= t.MOST and len(left) > 8
    assert min((a - c) ** 2 + (b - d) ** 2 for a, b in left for c, d in left if (a, b) != (c, d)) >= 14 ** 2
    assert all(squares[(i * 8, row, 0)][:2] == [0xFFFFFFFF, 0] for i in range(30) for row in (10, 40))
    assert all(((x, y, 1) in squares) == ((x, y) in left) for i in range(30) for x, y in [(i * 8, 10)])
    assert t.thin(header, squares)[1] == 0


def test_a_quiet_cell_is_left():
    poles = [(i, i) for i in range(t.MOST)]
    assert t.keep(poles) == set(poles)
