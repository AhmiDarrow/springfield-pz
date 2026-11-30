"""tools/dry_paving.py: water edge tiles leave paved squares, grass edge tiles leave pavements,
and nothing else changes."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dry_paving as dp  # noqa: E402
import polish_house_lots as p  # noqa: E402

NAMES = ["blends_street_01_37",        # 0 tarmac
         "blends_natural_02_10",       # 1 water edge
         "street_trafficlines_01_0",   # 2
         "blends_natural_02_0",        # 3 water
         "blends_natural_01_21",       # 4 grass, a whole square
         "blends_street_01_40",        # 5 a street edge piece
         "fencing_01_2",               # 6
         "blends_street_01_101",       # 7 pale concrete: pavement
         "blends_natural_01_26",       # 8 grass edge
         "blends_natural_01_17",       # 9 grass corner
         "street_curbs_01_40"]         # 10 kerb
NONE = 0xFFFFFFFF


def cell(folder: Path, label: str, squares: dict) -> None:
    header = {"version": 1, "names": list(NAMES), "field_a": 8, "field_b": 8, "lo": 0, "hi": 1,
              "rooms": [], "buildings": [], "chunks": bytearray(1024)}
    (folder / f"{label}.lotheader").write_bytes(p.write_header(header))
    p.write_pack(folder / f"world_{label}.lotpack", 1, 0, 1, squares)


def read(folder: Path, label: str) -> dict:
    sq = p.read_pack(folder / f"world_{label}.lotpack", 0, 1)
    sq.pop("__version__")
    return sq


def test_clears_paving_only(tmp_path):
    lots, backup = tmp_path / "lots", tmp_path / "backup"
    lots.mkdir()
    squares = {
        (1, 1, 0): [NONE, 0, 1, 2],          # road, water edge, lane line: the edge goes, the line stays
        (2, 1, 0): [NONE, 0, 2],             # road with no water: as it is
        (3, 1, 0): [NONE, 3],                # the river itself
        (4, 1, 0): [NONE, 4, 1],             # grass bank with the water's edge: not paving
        (5, 1, 0): [NONE, 5, 1],             # a street edge piece on top of no street floor: not paving
        (6, 1, 0): [NONE, 0, 1, 6, 1],       # two edge tiles and a railing
        (1, 1, 1): [NONE, 0, 1],             # a deck one level up is not this tool's
        (1, 2, 0): [NONE, 7, 8, 10],         # pavement, grass edge, kerb: the grass goes, the kerb stays
        (2, 2, 0): [NONE, 7, 9, 8, 1],       # corner, edge and water: all three go
        (3, 2, 0): [NONE, 7, 4],             # a whole grass tile over a slab is left
        (4, 2, 0): [NONE, 0, 8],             # grass edge on tarmac: a road's verge, left
        (5, 2, 0): [NONE, 4, 8],             # grass on grass: not paving
        (6, 2, 0): [NONE, 7],                # bare pavement
    }
    cell(lots, "10_20", squares)
    cell(lots, "10_21", {(0, 0, 0): [NONE, 3], (1, 0, 0): [NONE, 0], (2, 0, 0): [NONE, 0, 8]})
    before = (lots / "world_10_21.lotpack").read_bytes()
    assert dp.main([str(lots), "--jobs", "1"]) == 1                       # --check: found, nothing written
    assert read(lots, "10_20") == squares and not backup.exists()
    assert dp.main([str(lots), "--write", "--backup", str(backup), "--jobs", "1"]) == 0
    want = dict(squares)
    want[(1, 1, 0)] = [NONE, 0, 2]
    want[(6, 1, 0)] = [NONE, 0, 6]
    want[(1, 2, 0)] = [NONE, 7, 10]
    want[(2, 2, 0)] = [NONE, 7]
    assert read(lots, "10_20") == want
    assert (lots / "world_10_21.lotpack").read_bytes() == before and not (backup / "world_10_21.lotpack").exists()
    back = p.read_pack(backup / "world_10_20.lotpack", 0, 1)
    back.pop("__version__")
    assert back == squares
    assert dp.main([str(lots), "--jobs", "1"]) == 0
