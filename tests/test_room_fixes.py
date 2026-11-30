"""Tests for tools/fix_room_floors.py and tools/add_missing_beds.py.

    python tests/test_room_fixes.py

Synthetic cells only; the tile definitions are replaced by small tables, so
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
import add_missing_beds as beds  # noqa: E402
import fix_room_floors as floors  # noqa: E402
import polish_house_lots as ph  # noqa: E402

NONE = 0xFFFFFFFF
NAMES = ["floors_wood_0", "floors_carpet_0", "walls_house_0", "fixtures_doors_0", "furniture_storage_0",
         "fixtures_stairs_0", "blends_natural_0"]
FLOOR, CARPET, WALL, DOOR, WARDROBE, STAIRS, GRASS = range(7)
FLOORS = frozenset({"floors_wood_0", "floors_carpet_0", "blends_natural_0"})
FLAGS = {"walls_house_0": "N", "fixtures_doors_0": "N"}
PASSED: list[str] = []


def call(module, *argv, **kw) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = module.main([str(a) for a in argv] + ["--force", "--jobs", "1"], **kw)
    return rc, buf.getvalue()


def make_cell(lots: Path, label: str, rooms: list, squares: dict, lo: int = 0, hi: int = 1) -> None:
    header = {
        "version": 1, "names": list(NAMES), "field_a": 8, "field_b": 8, "lo": lo, "hi": hi,
        "rooms": rooms, "buildings": [list(range(len(rooms)))], "chunks": bytearray(1024),
    }
    lots.mkdir(parents=True, exist_ok=True)
    (lots / f"{label}.lotheader").write_bytes(ph.write_header(header))
    ph.write_pack(lots / f"world_{label}.lotpack", 1, lo, hi, dict(squares))


def read_cell(lots: Path, label: str):
    header = ph.read_header(lots / f"{label}.lotheader")
    squares = ph.read_pack(lots / f"world_{label}.lotpack", header["lo"], header["hi"])
    squares.pop("__version__")
    return header, squares


def room(name, x, y, w, h, z=0) -> dict:
    return {"name": name, "z": z, "rects": [(x, y, w, h)], "objects": []}


def test_floors(tmp: Path) -> None:
    lots = tmp / "lots"
    squares = {}
    for x in range(10, 14):          # a 4x3 living room, wood, one carpet corner
        for y in range(10, 13):
            squares[(x, y, 0)] = [NONE, FLOOR]
    squares[(13, 12, 0)] = [NONE, CARPET]
    del squares[(11, 11, 0)]                   # a hole
    squares[(10, 10, 0)] = [0, WALL]           # wall, no floor
    squares[(12, 10, 0)] = [NONE, STAIRS]      # stairs stay as they are
    for x in range(10, 14):                    # the level above: open over the stairs
        for y in range(10, 13):
            squares[(x, y, 1)] = [NONE, FLOOR]
    del squares[(12, 10, 1)]
    squares[(40, 40, 0)] = [NONE, GRASS]       # outside any room: untouched
    rooms = [room("livingroom", 10, 10, 4, 3), room("hall", 10, 10, 4, 3, z=1)]
    make_cell(lots, "5_5", rooms, squares)
    before_h = (lots / "5_5.lotheader").read_bytes()
    old_p = (lots / "world_5_5.lotpack").read_bytes()

    rc, out = call(floors, "--check", "--lots", lots, floors=FLOORS)
    assert rc == 1 and "(1 empty, 1 without a floor)" in out, out
    rc, out = call(floors, "--lots", lots, "--backup-dir", tmp / "b", floors=FLOORS)
    assert rc == 0 and "1 repaired (1 empty squares floored, 1 floors added" in out, out
    _h, got = read_cell(lots, "5_5")
    want = {k: list(v) for k, v in squares.items()}
    want[(11, 11, 0)] = [NONE, FLOOR]
    want[(10, 10, 0)] = [0, FLOOR, WALL]
    assert got == want, {k: (got.get(k), want.get(k)) for k in set(got) | set(want) if got.get(k) != want.get(k)}
    assert (lots / "5_5.lotheader").read_bytes() == before_h
    assert (tmp / "b" / "world_5_5.lotpack").read_bytes() == old_p
    PASSED.append("floors: hole and wall-only square floored, stairs and the opening above them left")

    new_p = (lots / "world_5_5.lotpack").read_bytes()
    rc, out = call(floors, "--lots", lots, "--backup-dir", tmp / "b", floors=FLOORS)
    assert rc == 0 and "1 clean, 0 repaired" in out, out
    assert (lots / "world_5_5.lotpack").read_bytes() == new_p
    rc, out = call(floors, "--check", "--lots", lots, floors=FLOORS)
    assert rc == 0, out
    PASSED.append("floors: second run rewrites nothing; --check 1 before, 0 after")


def test_floor_spill(tmp: Path) -> None:
    """A room listed by 5_5 that stands in 6_5 is repaired in 6_5's pack."""
    lots = tmp / "lots"
    make_cell(lots, "5_5", [room("kitchen", 258, 20, 3, 2)], {(1, 1, 0): [NONE, GRASS]})
    squares = {(x, y, 0): [NONE, FLOOR] for x in range(2, 5) for y in range(20, 22)}
    squares[(3, 21, 0)] = [NONE, WALL]
    make_cell(lots, "6_5", [], squares)
    rc, out = call(floors, "--lots", lots, "--backup-dir", tmp / "b", floors=FLOORS)
    assert rc == 0 and "1 repaired" in out, out
    _h, got = read_cell(lots, "6_5")
    assert got[(3, 21, 0)] == [NONE, FLOOR, WALL], got[(3, 21, 0)]
    PASSED.append("floors: a room that spills into the next cell is repaired there")


def bedroom_squares(x0, y0, w, h, z=0) -> dict:
    return {(x, y, z): [NONE, FLOOR] for x in range(x0, x0 + w) for y in range(y0, y0 + h)}


def test_beds(tmp: Path) -> None:
    lots = tmp / "lots"
    squares = {}
    squares.update(bedroom_squares(10, 10, 4, 4))      # big bedroom: a double
    squares[(10, 10, 0)] = [NONE, FLOOR, WARDROBE]
    squares[(11, 14, 0)] = [NONE, FLOOR, DOOR]         # door below: (11, 13) is its doorway
    squares.update(bedroom_squares(30, 10, 3, 3))      # kids' room: a single
    squares.update(bedroom_squares(50, 10, 3, 3))      # already has a bed
    squares[(50, 10, 0)] = [NONE, FLOOR, len(NAMES)]
    squares.update(bedroom_squares(70, 10, 1, 2))      # too small to leave floor
    rooms = [room("bedroom", 10, 10, 4, 4), room("kidsbedroom", 30, 10, 3, 3),
             room("bedroom", 50, 10, 3, 3), room("bedroom", 70, 10, 1, 2)]
    make_cell(lots, "5_5", rooms, squares)
    # The third room's bed needs its sprite in the name table.
    hpath = lots / "5_5.lotheader"
    header = ph.read_header(hpath)
    header["names"].append("furniture_bedding_01_32")
    hpath.write_bytes(ph.write_header(header))
    old_names = list(header["names"])

    rc, out = call(beds, "--check", "--lots", lots, flags=FLAGS)
    assert rc == 1 and "need 2 beds (1 double, 1 single)" in out, out
    rc, out = call(beds, "--lots", lots, "--backup-dir", tmp / "b", flags=FLAGS)
    assert rc == 0 and "2 beds (1 double, 1 single)" in out and "1 have no clear spot" in out, out
    new_header, got = read_cell(lots, "5_5")
    names = new_header["names"]
    assert names[:len(old_names)] == old_names
    assert all(n.startswith("furniture_bedding_01_") for n in names[len(old_names):])
    assert new_header["rooms"] == header["rooms"] and new_header["buildings"] == header["buildings"]

    def bed_squares(x0, y0, w, h):
        return sorted((x, y) for x in range(x0, x0 + w) for y in range(y0, y0 + h)
                      if any(names[t].startswith("furniture_bedding") for t in got[(x, y, 0)][1:]))

    big = bed_squares(10, 10, 4, 4)
    assert len(big) == 4 and (11, 13) not in big and (10, 10) not in big, big
    xs, ys = {x for x, _y in big}, {y for _x, y in big}
    assert len(xs) == 2 and len(ys) == 2 and max(xs) - min(xs) == 1 and max(ys) - min(ys) == 1, big
    assert len(bed_squares(30, 10, 3, 3)) == 2
    assert bed_squares(50, 10, 3, 3) == [(50, 10)]
    assert bed_squares(70, 10, 1, 2) == []
    for key, vals in squares.items():
        assert got[key][:len(vals)] == vals, key      # nothing removed, beds only appended
    PASSED.append("beds: double in the big room clear of the wardrobe and doorway, single for the kids' room")

    new_h, new_p = hpath.read_bytes(), (lots / "world_5_5.lotpack").read_bytes()
    rc, out = call(beds, "--lots", lots, "--backup-dir", tmp / "b", flags=FLAGS)
    assert rc == 0 and "0 cells changed" in out, out
    assert hpath.read_bytes() == new_h and (lots / "world_5_5.lotpack").read_bytes() == new_p
    rc, out = call(beds, "--check", "--lots", lots, flags=FLAGS)
    assert rc == 0, out
    PASSED.append("beds: second run rewrites nothing; --check 1 before, 0 after")


def main() -> int:
    tests = [test_floors, test_floor_spill, test_beds]
    failed = 0
    for t in tests:
        with tempfile.TemporaryDirectory(prefix="room_fixes_") as d:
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
