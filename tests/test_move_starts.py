"""tools/move_starts.py finds a start's room by the header rects: lot squares carry no
room id (full post run 2026-11-22: every start read as not in a home)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import move_starts as ms  # noqa: E402


def test_room_at_reads_header_rects():
    h = {"rooms": [{"name": "bedroom", "z": 0, "rects": [(10, 10, 4, 3)]},
                   {"name": "kitchen", "z": 1, "rects": [(20, 20, 2, 2)]}]}
    assert ms.room_at(h, 13, 12) == "bedroom"
    assert ms.room_at(h, 14, 12) is None          # rects end exclusive
    assert ms.room_at(h, 20, 20) is None          # an upper floor is not where a start stands
