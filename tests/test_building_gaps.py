"""Tests for tools/fix_building_gaps.py.

    python tests/test_building_gaps.py

Synthetic cells only; the tile definitions are replaced by a small table, so
the game does not need to be installed.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import fix_building_gaps as gaps  # noqa: E402
import fix_room_only_squares as fx  # noqa: E402
import polish_house_lots as ph  # noqa: E402

NONE = 0xFFFFFFFF
CAP = "walls_exterior_roofs_30_05_"      # second colour block: 48 + offset
NAMES = [
    "floors_a_0",                      # 0 floor
    "ceilings_01_0",                   # 1 ceiling (a floor to the game, not a storey)
    "walls_exterior_wooden_02_1",      # 2 outside wall, north edge
    "walls_exterior_wooden_02_0",      # 3 outside wall, west edge
    "roofs_30_09_16",                  # 4 Slope30W1
    "roofs_30_09_108",                 # 5 Peak30WE2
    "roofs_30_09_13",                  # 6 Slope30E1
    CAP + "64",                        # 7 CapSlope30RiseS1
    CAP + "89",                        # 8 CapPeak30S2
    CAP + "77",                        # 9 CapSlope30FallS1
    "roofs_30_09_17",                  # 10 Slope30W2
    "roofs_30_09_107",                 # 11 Peak30WE3
    "roofs_30_09_12",                  # 12 Slope30E2
    "blends_natural_01_16",            # 13 grass
    "walls_exterior_house_01_1",       # 14 a brick north wall
]
FLOOR, CEIL, WN, WW, SW1, PK2, SE1, C_W1, C_PK2, C_E1, SW2, PK3, SE2, GRASS, BRICK = range(len(NAMES))
TILES = gaps.Tiles({
    "floors_a_0": frozenset({"solidfloor"}),
    "ceilings_01_0": frozenset({"solidfloor"}),
    "blends_natural_01_16": frozenset({"solidfloor"}),
    "walls_exterior_wooden_02_1": frozenset({"WallN"}),
    "walls_exterior_wooden_02_0": frozenset({"WallW"}),
    "walls_exterior_house_01_1": frozenset({"WallN"}),
    CAP + "64": frozenset({"WallN"}),
    CAP + "89": frozenset({"WallN"}),
    CAP + "77": frozenset({"WallN"}),
    CAP + "65": frozenset({"WallN"}),
    CAP + "76": frozenset({"WallN"}),
    CAP + "90": frozenset({"WallN"}),
})
PASSED: list[str] = []


def call(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = gaps.main([str(a) for a in argv] + ["--force", "--jobs", "1", "--areas", "-"], tiles=TILES)
    return rc, buf.getvalue()


def room(name, x, y, w, h, z=0) -> dict:
    return {"name": name, "z": z, "rects": [(x, y, w, h)], "objects": []}


def house(squares: dict, x0: int, y0: int, depth: int, roof=(SW1, PK2, SE1)) -> None:
    """A one-storey house three (or five) wide: floors, outside walls on all four
    sides, and its roof on level 1 running north-south."""
    w = len(roof)
    for x in range(x0, x0 + w):
        for y in range(y0, y0 + depth):
            squares[(x, y, 0)] = [NONE, FLOOR]
            squares[(x, y, 1)] = [NONE, CEIL, roof[x - x0]]
        squares[(x, y0, 0)].append(WN)
        squares.setdefault((x, y0 + depth, 0), [NONE, GRASS]).append(WN)
    for y in range(y0, y0 + depth):
        squares[(x0, y, 0)].append(WW)
        squares.setdefault((x0 + w, y, 0), [NONE, GRASS]).append(WW)


def build(lots: Path) -> tuple[dict, list]:
    squares: dict = {}
    # A: rows 1-3, its north end properly capped. B: rows 5-7. Row 4 is the
    # one-tile slot between them. A's south end is closed only by a plank wall
    # on level 1 (row 4); B's north end has a plank wall in its own first row;
    # B's south end (row 8) has nothing.
    house(squares, 10, 1, 3)
    house(squares, 10, 5, 3)
    for x, cap in zip(range(10, 13), (C_W1, C_PK2, C_E1)):
        squares[(x, 1, 1)].insert(2, cap)
        squares[(x, 4, 1)] = [NONE, WN]
        squares[(x, 5, 1)].insert(2, WN)
    squares[(11, 6, 1)].append(WW)                 # a plank wall in the middle of B's roof
    # C: a two-storey house; its upper outside wall has no floor at one corner
    # (a hole the generator left) and must stay.
    for x in range(20, 23):
        for y in range(1, 4):
            squares[(x, y, 0)] = [NONE, FLOOR]
            squares[(x, y, 1)] = [NONE, FLOOR]
    squares[(23, 2, 1)] = [NONE, WW]               # bounds the room at (22, 2, 1)
    squares[(22, 3, 1)] = [NONE, WN]               # floorless corner, in the room rect
    # D and E: two units in one header building, a wall between them with one
    # piece missing at (32, 11).
    for x in range(30, 34):
        for y in range(10, 12):
            squares[(x, y, 0)] = [NONE, FLOOR]
    squares[(32, 10, 0)].append(WW)
    # F: five wide, nothing capped anywhere on it, its south end open at the
    # cell's commonest cap colour, with cap pieces the header does not name.
    house(squares, 40, 1, 2, roof=(SW1, SW2, PK3, SE2, SE1))
    # G: a roof running off the bottom of the cell, its north end capped.
    # Nothing marks its last row as an end: no cap goes there.
    house(squares, 50, 253, 3)
    for x in range(50, 53):
        del squares[(x, 256, 0)]                   # past the cell: the next cell's
    for x, cap in zip(range(50, 53), (C_W1, C_PK2, C_E1)):
        squares[(x, 253, 1)].insert(2, cap)
    # A ring of wall on level 1 with no pitched roof near it: left alone.
    squares[(60, 60, 1)] = [NONE, BRICK]
    rooms = [room("livingroom", 10, 1, 3, 3), room("livingroom", 10, 5, 3, 3),
             room("livingroom", 20, 1, 3, 3), room("bedroom", 20, 1, 3, 3, z=1),
             room("kitchen", 30, 10, 2, 2), room("kitchen", 32, 10, 2, 2),
             room("livingroom", 40, 1, 5, 2), room("livingroom", 50, 253, 3, 3)]
    header = {
        "version": 1, "names": list(NAMES), "field_a": 8, "field_b": 8, "lo": 0, "hi": 1,
        "rooms": rooms, "buildings": [[0], [1], [2, 3], [4, 5], [6], [7]], "chunks": bytearray(1024),
    }
    lots.mkdir(parents=True, exist_ok=True)
    (lots / "5_5.lotheader").write_bytes(ph.write_header(header))
    ph.write_pack(lots / "world_5_5.lotpack", 1, 0, 1, dict(squares))
    return squares, rooms


def read_cell(lots: Path):
    header = ph.read_header(lots / "5_5.lotheader")
    squares = ph.read_pack(lots / "world_5_5.lotpack", header["lo"], header["hi"])
    squares.pop("__version__")
    return header, squares


def test_repair(tmp: Path) -> None:
    lots = tmp / "lots"
    squares, rooms = build(lots)
    before_h = (lots / "5_5.lotheader").read_bytes()
    before_p = (lots / "world_5_5.lotpack").read_bytes()

    rc, out = call("--check", "--lots", lots, "--verbose")
    assert rc == 1 and "ENDS     5_5" in out, out
    assert (lots / "5_5.lotheader").read_bytes() == before_h
    assert (lots / "world_5_5.lotpack").read_bytes() == before_p
    assert "floating walls left alone (no 30-degree roof beside them): 1" in out, out
    PASSED.append("check: reports and writes nothing")

    rc, out = call("--lots", lots, "--backup-dir", tmp / "b", "--verbose")
    assert rc == 0 and "1 repaired" in out, out
    assert (tmp / "b" / "world_5_5.lotpack").read_bytes() == before_p
    assert (tmp / "b" / "5_5.lotheader").read_bytes() == before_h
    header, got = read_cell(lots)
    names = header["names"]
    assert names[:len(NAMES)] == NAMES
    assert header["rooms"] == rooms and header["buildings"] == [[0], [1], [2, 3], [4, 5], [6], [7]]

    caps = (C_W1, C_PK2, C_E1)
    for x, cap in zip(range(10, 13), caps):
        assert got[(x, 4, 1)] == [NONE, cap], (x, got[(x, 4, 1)])          # A's south end
        assert got[(x, 5, 1)] == [NONE, CEIL, cap, (SW1, PK2, SE1)[x - 10]], got[(x, 5, 1)]
        assert got[(x, 8, 1)] == [NONE, cap], got.get((x, 8, 1))             # B's open south end
        assert got[(x, 1, 1)] == squares[(x, 1, 1)]                          # A's north end as it was
    assert got[(11, 6, 1)] == [NONE, CEIL, PK2], got[(11, 6, 1)]
    PASSED.append("roof ends: plank walls swapped for caps in the colour of the roof's capped end, open south end capped")

    assert got[(23, 2, 1)] == [NONE, WW] and got[(22, 3, 1)] == [NONE, WN]
    PASSED.append("storeys: an upper outside wall beside a room stays, floorless corner or not")

    assert got[(32, 11, 0)] == [NONE, FLOOR], got[(32, 11, 0)]
    PASSED.append("holes: an opening between two units is reported and left as it is")

    for x in range(50, 53):
        assert got[(x, 255, 1)] == squares[(x, 255, 1)]
        assert got[(x, 253, 1)] == squares[(x, 253, 1)]
    PASSED.append("cell edge: a roof running off the cell's last row is not taken for an end")

    new = names[len(NAMES):]
    assert sorted(new) == sorted([CAP + "65", CAP + "90", CAP + "76"]), new
    want_f = [C_W1, names.index(CAP + "65"), names.index(CAP + "90"), names.index(CAP + "76"), C_E1]
    for x, cap in zip(range(40, 45), want_f):
        assert got[(x, 3, 1)] == [NONE, cap], (x, got.get((x, 3, 1)))
    assert (40, 0, 1) not in got                        # its north end faces away: left open
    PASSED.append("roof ends: a roof with no cap of its own gets the cell's colour; new names appended to the header")

    assert got[(60, 60, 1)] == [NONE, BRICK]
    for key, vals in squares.items():
        if key[2] == 0:
            assert got[key] == vals, key                # nothing on the ground floor moved
    PASSED.append("ground floor untouched; a wall far from any pitched roof stays")

    new_h, new_p = (lots / "5_5.lotheader").read_bytes(), (lots / "world_5_5.lotpack").read_bytes()
    rc, out = call("--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 0 and "1 clean, 0 repaired" in out, out
    assert (lots / "5_5.lotheader").read_bytes() == new_h
    assert (lots / "world_5_5.lotpack").read_bytes() == new_p
    rc, out = call("--check", "--lots", lots)
    assert rc == 0, out
    assert (tmp / "b" / "world_5_5.lotpack").read_bytes() == before_p      # first backup kept
    PASSED.append("second run rewrites nothing; --check 1 before, 0 after; the first backup is kept")


def test_survey(tmp: Path) -> None:
    lots = tmp / "lots"
    build(lots)
    rc, out = call("--check", "--lots", lots)
    lines = [ln for ln in out.splitlines() if ln.startswith("TOTAL")]
    assert lines, out
    cols = lines[0].split()[1:]
    units, close, party, slot = (int(v) for v in cols[:4])
    assert units == 7, out             # A, B, C, D, E, F, G
    assert "holes (an edge with no wall or door between two units' rooms), reported only: 1" in out, out
    assert close == 1 and slot == 1 and party == 0, out    # A and B across the slot
    PASSED.append("survey: seven units, A and B a one-tile slot apart, one hole between D and E")


def test_refuse(tmp: Path) -> None:
    lots = tmp / "lots"
    build(lots)
    before = (lots / "world_5_5.lotpack").read_bytes()
    real = fx.pz_running
    fx.pz_running = lambda: True
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gaps.main(["--lots", str(lots), "--backup-dir", str(tmp / "b"), "--jobs", "1",
                            "--areas", "-"], tiles=TILES)
    finally:
        fx.pz_running = real
    if gaps.os.name == "nt":
        assert rc == 2 and "refusing" in buf.getvalue(), buf.getvalue()
        assert (lots / "world_5_5.lotpack").read_bytes() == before
        PASSED.append("refuses to write while the game runs")
    else:
        PASSED.append("refusal: not checked off Windows")
    rc, out = call("--lots", lots, "--backup-dir", lots / "bk")
    assert rc == 2 and "inside the map folder" in out, out
    PASSED.append("refuses a backup folder inside the map folder")


def main() -> int:
    tests = [test_repair, test_survey, test_refuse]
    failed = 0
    for t in tests:
        with tempfile.TemporaryDirectory(prefix="building_gaps_") as d:
            try:
                t(Path(d))
                print(f"ok   {t.__name__}")
            except Exception:
                failed += 1
                import traceback
                print(f"FAIL {t.__name__}")
                traceback.print_exc()
    for p in PASSED:
        print(f"  - {p}")
    print(f"{len(tests) - failed}/{len(tests)} test groups passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
