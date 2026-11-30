"""tools/unpad_names.py: padded tile names become the game's spelling; nothing else in the header moves."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import polish_house_lots as p  # noqa: E402
import unpad_names as un  # noqa: E402


def header(names):
    return {"version": 1, "names": list(names), "field_a": 8, "field_b": 8, "lo": -2, "hi": 1,
            "rooms": [{"name": "sgf_cave", "z": -1, "rects": [(1, 2, 3, 4)], "objects": []}],
            "buildings": [[0]], "chunks": bytearray(range(256)) * 4}


def test_plain():
    assert un.plain("carpentry_02_056") == "carpentry_02_56"
    assert un.plain("industry_01_000") == "industry_01_0"
    for same in ("industry_01_0", "roofs_02_10", "walls_exterior_house_01_100", "x"):
        assert un.plain(same) == same


def test_write_and_check(tmp_path):
    lots, backup = tmp_path / "lots", tmp_path / "backup"
    lots.mkdir()
    names = ["blends_natural_01_64", "carpentry_02_056", "industry_01_000", "industry_01_0"]
    (lots / "1_2.lotheader").write_bytes(p.write_header(header(names)))
    clean = p.write_header(header(["roofs_02_3"]))
    (lots / "3_4.lotheader").write_bytes(clean)
    assert un.main([str(lots)]) == 1                      # --check finds it and writes nothing
    assert not backup.exists()
    assert un.main([str(lots), "--write", "--backup", str(backup)]) == 0
    got = p.read_header(lots / "1_2.lotheader")
    want = header(["blends_natural_01_64", "carpentry_02_56", "industry_01_0", "industry_01_0"])
    assert got == want                                    # same indices, rooms, buildings, tail
    assert p.read_header(backup / "1_2.lotheader")["names"] == names
    assert (lots / "3_4.lotheader").read_bytes() == clean and not (backup / "3_4.lotheader").exists()
    assert un.main([str(lots)]) == 0
