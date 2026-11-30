"""tools/cave_squares.py takes a cave room's squares from its header rects: the compiler
and the cave tools leave each square's room id empty (full post run 2026-11-22 found
none by id and stopped)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cave_squares as C  # noqa: E402
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF


def test_cave_room_by_rects(tmp_path):
    rooms = [{"name": "sgf_caveleg", "z": -3, "rects": [(10, 10, 2, 1)], "objects": []},
             {"name": "storage", "z": -1, "rects": [(30, 30, 1, 1)], "objects": []}]
    header = {"version": 1, "names": ["floors_interior_tilesandwood_01_0"], "field_a": 0,
              "field_b": 0, "lo": -3, "hi": 0, "rooms": rooms, "buildings": [[0], [1]],
              "chunks": bytearray(1024)}
    (tmp_path / "2_3.lotheader").write_bytes(p.write_header(header))
    sq = {(10, 10, -3): [NONE, 0], (11, 10, -3): [NONE, 0], (12, 10, -3): [NONE, 0],
          (30, 30, -1): [NONE, 0]}
    p.write_pack(tmp_path / "world_2_3.lotpack", 1, -3, 0, sq)
    got = C.cell_squares(str(tmp_path), "2_3", False)
    assert got == [[2 * 256 + 10, 3 * 256 + 10, -3], [2 * 256 + 11, 3 * 256 + 10, -3]]
    assert len(C.cell_squares(str(tmp_path), "2_3", True)) == 4
