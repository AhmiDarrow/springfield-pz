"""Tests for tools/drop_empty_rooms.py.

    python tests/test_drop_empty_rooms.py

Real sample cells are used when SGF_SAMPLES (or output/samples) holds
8_10/8_11 lotheader + lotpack; synthetic cases always run.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
import drop_empty_rooms as drop  # noqa: E402
import fix_room_only_squares as fx  # noqa: E402
import polish_house_lots as ph  # noqa: E402

SAMPLES = Path(os.environ.get("SGF_SAMPLES") or ROOT / "output" / "samples")
SAMPLE_CELLS = ("8_10", "8_11")
NONE = 0xFFFFFFFF
PASSED: list[str] = []


def run(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = drop.main([str(a) for a in argv] + ["--force"])
    return rc, buf.getvalue()


def room(name: str, rects=(), z: int = 0) -> dict:
    return {"name": name, "z": z, "rects": [tuple(r) for r in rects], "objects": []}


def make_cell(lots: Path, label: str, rooms: list, buildings: list, squares: dict) -> None:
    header = {
        "version": 1, "names": ["floor_a", "wall_b", "sofa_c"], "field_a": 8, "field_b": 8,
        "lo": 0, "hi": 1, "rooms": rooms, "buildings": buildings, "chunks": bytearray(1024),
    }
    lots.mkdir(parents=True, exist_ok=True)
    (lots / f"{label}.lotheader").write_bytes(ph.write_header(header))
    ph.write_pack(lots / f"world_{label}.lotpack", 1, 0, 1, dict(squares))


def read_cell(lots: Path, label: str):
    header = ph.read_header(lots / f"{label}.lotheader")
    squares = ph.read_pack(lots / f"world_{label}.lotpack", header["lo"], header["hi"])
    squares.pop("__version__")
    return header, squares


ROOMS = [
    room("kitchen", [(1, 1, 3, 3)]),
    room("hall"),
    room("bedroom", [(5, 1, 3, 3)], z=1),
    room("closet"),
    room("closet"),
    room("shop", [(40, 40, 6, 6)]),
]
BUILDINGS = [[0, 2], [5]]
SQUARES = {
    (1, 1, 0): [0, 0, 1],
    (2, 1, 0): [0, 0],
    (5, 1, 1): [2, 0, 2],
    (40, 40, 0): [5, 0, 1, 2],
    (41, 40, 0): [5, 0],
    (100, 100, 0): [NONE, 0],
    (255, 255, 1): [NONE, 1],
}


def test_synthetic(tmp: Path) -> None:
    lots = tmp / "lots"
    make_cell(lots, "3_4", ROOMS, BUILDINGS, SQUARES)
    make_cell(lots, "3_5", [ROOMS[0], ROOMS[2]], [[0, 1]], {(1, 1, 0): [0, 0], (5, 1, 1): [1, 0]})
    clean_h = (lots / "3_5.lotheader").read_bytes()
    clean_p = (lots / "world_3_5.lotpack").read_bytes()
    clean_m = (lots / "3_5.lotheader").stat().st_mtime_ns
    old_h = (lots / "3_4.lotheader").read_bytes()
    old_p = (lots / "world_3_4.lotpack").read_bytes()

    rc, out = run("--check", "--lots", lots)
    assert rc == 1 and "1 with empty rooms (3 rooms" in out, out
    assert (lots / "3_4.lotheader").read_bytes() == old_h

    rc, out = run("--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 0 and "1 repaired (3 empty rooms dropped)" in out, out
    header, squares = read_cell(lots, "3_4")
    assert [r["name"] for r in header["rooms"]] == ["kitchen", "bedroom", "shop"]
    assert header["rooms"] == [ROOMS[0], ROOMS[2], ROOMS[5]]
    assert header["buildings"] == [[0, 1], [2]]
    want = {k: list(v) for k, v in SQUARES.items()}
    for key, new_room in (((5, 1, 1), 1), ((40, 40, 0), 2), ((41, 40, 0), 2)):
        want[key][0] = new_room
    assert squares == want, squares
    assert len((lots / "world_3_4.lotpack").read_bytes()) == len(old_p)
    assert (tmp / "b" / "3_4.lotheader").read_bytes() == old_h
    assert (tmp / "b" / "world_3_4.lotpack").read_bytes() == old_p
    assert (lots / "3_5.lotheader").read_bytes() == clean_h
    assert (lots / "world_3_5.lotpack").read_bytes() == clean_p
    assert (lots / "3_5.lotheader").stat().st_mtime_ns == clean_m
    assert not (tmp / "b" / "3_5.lotheader").exists()
    PASSED.append("synthetic: empty rooms dropped, buildings and squares renumbered, clean cell untouched")

    new_h = (lots / "3_4.lotheader").read_bytes()
    rc, out = run("--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 0 and "2 clean, 0 repaired" in out, out
    assert (lots / "3_4.lotheader").read_bytes() == new_h
    rc, out = run("--check", "--lots", lots)
    assert rc == 0, out
    assert (tmp / "b" / "3_4.lotheader").read_bytes() == old_h
    PASSED.append("synthetic: second run rewrites nothing; --check 1 before, 0 after; backup kept")


def test_refusals(tmp: Path) -> None:
    lots = tmp / "lots"
    squares = dict(SQUARES)
    squares[(9, 9, 0)] = [3, 0]  # a square inside an empty room
    make_cell(lots, "1_1", ROOMS, BUILDINGS, squares)
    make_cell(lots, "1_2", ROOMS, [[0, 1, 2], [5]], SQUARES)  # a building lists an empty room
    before = {p.name: p.read_bytes() for p in lots.iterdir()}
    rc, out = run("--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 1, out
    assert "ERROR    1_1: pack: square in empty room 3" in out, out
    assert "ERROR    1_2: building 0 lists empty room 1" in out, out
    assert {p.name: p.read_bytes() for p in lots.iterdir()} == before
    assert not (tmp / "b").exists() or not list((tmp / "b").iterdir())
    PASSED.append("synthetic: referenced empty room refused, nothing written, exit 1")

    rc, out = run("--lots", lots, "--backup-dir", lots / "inside")
    assert rc == 2, out
    PASSED.append("synthetic: backup dir inside the map refused, exit 2")


def test_locked_pack(tmp: Path) -> None:
    lots = tmp / "lots"
    make_cell(lots, "3_4", ROOMS, BUILDINGS, SQUARES)
    old_h = (lots / "3_4.lotheader").read_bytes()
    old_p = (lots / "world_3_4.lotpack").read_bytes()
    real = fx.os.replace

    def deny(src, dst):
        if str(dst).endswith(".lotpack") and "lots" in Path(dst).parts:
            raise PermissionError("in use")
        return real(src, dst)

    fx.os.replace = deny
    try:
        rc, out = run("--lots", lots, "--backup-dir", tmp / "b")
    finally:
        fx.os.replace = real
    assert rc == 1 and "pack not replaced; header restored" in out, out
    assert (lots / "3_4.lotheader").read_bytes() == old_h
    assert (lots / "world_3_4.lotpack").read_bytes() == old_p
    assert not [p for p in lots.iterdir() if p.name.endswith(".tmp")]
    PASSED.append("synthetic: locked pack leaves header and pack as they were, exit 1")


def test_resume(tmp: Path) -> None:
    lots = tmp / "lots"
    for y in range(4):
        make_cell(lots, f"2_{y}", ROOMS, BUILDINGS, SQUARES)
    rc, out = run("--lots", lots, "--backup-dir", tmp / "b", "--max-seconds", 0)
    assert rc == 3 and "resume with --start-after 2_0" in out, out
    rc, out = run("--lots", lots, "--backup-dir", tmp / "b", "--start-after", "2_0")
    assert rc == 0 and "3 repaired" in out, out
    rc, out = run("--check", "--lots", lots)
    assert rc == 0, out
    PASSED.append("synthetic: --max-seconds 0 stops after one cell, --start-after finishes the rest")


def test_samples(tmp: Path) -> None:
    lots = tmp / "lots"
    lots.mkdir()
    for cell in SAMPLE_CELLS:
        shutil.copy2(SAMPLES / f"{cell}.lotheader", lots)
        shutil.copy2(SAMPLES / f"world_{cell}.lotpack", lots)
    before = {}
    for cell in SAMPLE_CELLS:
        header, squares = read_cell(lots, cell)
        before[cell] = (header, squares)
    empties = sum(len(drop.empty_rooms(h)) for h, _s in before.values())
    rc, out = run("--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 0, out
    assert f"({empties} empty rooms dropped)" in out, out
    for cell in SAMPLE_CELLS:
        h0, s0 = before[cell]
        h1, s1 = read_cell(lots, cell)
        assert not drop.empty_rooms(h1)
        assert h1["names"] == h0["names"] and h1["chunks"] == h0["chunks"]
        assert h1["rooms"] == [r for r in h0["rooms"] if r["rects"]]
        assert [[h0["rooms"][i] for i in ids] for ids in h0["buildings"]] == \
               [[h1["rooms"][i] for i in ids] for ids in h1["buildings"]]
        assert s0.keys() == s1.keys()
        for key, old in s0.items():
            new = s1[key]
            assert old[1:] == new[1:], key
            if old[0] == NONE:
                assert new[0] == NONE, key
            else:
                assert h0["rooms"][old[0]] == h1["rooms"][new[0]], key
    rc, out = run("--check", "--lots", lots)
    assert rc == 0, out
    PASSED.append(f"samples: {empties} empty rooms dropped, every building and square keeps its room")


def main() -> int:
    tests = [test_synthetic, test_refusals, test_locked_pack, test_resume]
    have = all((SAMPLES / f"{c}.lotheader").exists() and (SAMPLES / f"world_{c}.lotpack").exists()
               for c in SAMPLE_CELLS)
    if have:
        tests.append(test_samples)
    else:
        print(f"samples not found in {SAMPLES}; running synthetic cases only")
    failed = 0
    for t in tests:
        with tempfile.TemporaryDirectory(prefix="drop_rooms_") as d:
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
