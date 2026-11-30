"""Tests for tools/fix_room_only_squares.py, tools/remap_sgf_shelves.py and the
count<2 guard in tools/polish_house_lots.write_pack.

    python3 tests/test_lot_tools.py

Real sample cells are used when SGF_SAMPLES holds
8_10/8_11 lotheader + lotpack; synthetic cases always run.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True  # loading tools/*.py must not leave __pycache__ in the tree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOLS = ROOT / "tools"
FIX = TOOLS / "fix_room_only_squares.py"
SHELF = TOOLS / "remap_sgf_shelves.py"
SAMPLES = Path(os.environ["SGF_SAMPLES"]) if os.environ.get("SGF_SAMPLES") else None
SAMPLE_CELLS = ("8_10", "8_11")
SKIP = 0xFFFFFFFF
SHELF_MAP = {
    "props_sgf_01_26": "furniture_shelving_01_41",
    "props_sgf_01_27": "furniture_shelving_01_40",
    "props_sgf_01_28": "furniture_shelving_01_42",
    "props_sgf_01_29": "furniture_shelving_01_43",
}
PASSED: list[str] = []


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hermetic(args) -> list[str]:
    """Every run here works on temporary folders only, so a writing run passes
    --force: the tools' 'ProjectZomboid64 is running' refusal must not fail the
    tests while the game is open (it guards real lots, which these never touch)."""
    out = [str(a) for a in args]
    if "--check" not in out and "--force" not in out:
        out.append("--force")
    return out


def run(tool: Path, *args) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(tool), *hermetic(args)],
                       capture_output=True, text=True, check=False)
    return p.returncode, p.stdout + p.stderr


def call_main(mod, *args) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(hermetic(args))
    return rc, buf.getvalue()


def snapshot(folder: Path) -> dict:
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.iterdir())}


# ---------------------------------------------------------------- formats, written independently

def header_info(data: bytes) -> tuple[int, list[str], int, int, int]:
    """(version, names, lo, hi, offset just after the name table)."""
    assert data[:4] == b"LOTH"
    version, n = struct.unpack_from("<2I", data, 4)
    pos = 12
    names = []
    for _ in range(n):
        j = data.index(b"\n", pos)
        names.append(data[pos:j].decode("latin-1"))
        pos = j + 1
    _a, _b, lo, hi = struct.unpack_from("<2I2i", data, pos)
    return version, names, lo, hi, pos


def pack_chunks(data: bytes) -> list[bytes]:
    assert data[:4] == b"LOTP"
    _v, count = struct.unpack_from("<2I", data, 4)
    offs = struct.unpack_from(f"<{count}Q", data, 12)
    return [data[offs[i]:(offs[i + 1] if i + 1 < count else len(data))] for i in range(count)]


def tool_decode(buf: bytes) -> list:
    """Squares as the TOOL format reads them: count n then n values (room first)."""
    out, p = [], 0
    while p < len(buf):
        n = struct.unpack_from("<I", buf, p)[0]
        if n == SKIP:
            out.extend([None] * struct.unpack_from("<I", buf, p + 4)[0])
            p += 8
        else:
            out.append(struct.unpack_from(f"<{n}I", buf, p + 4))
            p += 4 + 4 * n
    assert p == len(buf)
    return out


def count_lt2(data: bytes) -> int:
    return sum(1 for c in pack_chunks(data) for s in tool_decode(c) if s is not None and len(s) < 2)


def game_chunk_ok(buf: bytes, levels: int, nnames: int) -> bool:
    """Mimic the game's reader: -1 -> skip n; >1 -> room + count-1 tiles;
    1 or 0 -> nothing more. The chunk must consume exactly its bytes, give
    levels*64 squares and use only valid tile indexes."""
    p, squares, end = 0, 0, len(buf)
    while p < end:
        if p + 4 > end:
            return False
        count = struct.unpack_from("<i", buf, p)[0]
        p += 4
        if count == -1:
            if p + 4 > end:
                return False
            squares += struct.unpack_from("<i", buf, p)[0]
            p += 4
            continue
        if count > 1:
            if p + 4 * count > end:
                return False
            p += 4  # room id
            for t in struct.unpack_from(f"<{count - 1}i", buf, p):
                if not 0 <= t < nnames:
                    return False
            p += 4 * (count - 1)
        squares += 1
    return p == end and squares == levels * 64


def game_failures(header: bytes, pack: bytes) -> set[int]:
    _v, names, lo, hi, _p = header_info(header)
    return {i for i, c in enumerate(pack_chunks(pack)) if not game_chunk_ok(c, hi - lo + 1, len(names))}


def make_header(names: list[str], lo: int = 0, hi: int = 0) -> bytes:
    out = bytearray(b"LOTH") + struct.pack("<2I", 1, len(names))
    for n in names:
        out += n.encode("latin-1") + b"\n"
    out += struct.pack("<2I2i", 8, 8, lo, hi)
    out += struct.pack("<I", 0) + struct.pack("<I", 0)  # no rooms, no buildings
    out += bytes(range(256)) * 4  # 1024 density bytes
    return bytes(out)


def make_pack(records: dict[int, list], levels: int = 1) -> bytes:
    """records: chunk index -> list of per-square entries (None or tuple)."""
    bodies = []
    for i in range(1024):
        sq = list(records.get(i, []))
        sq += [None] * (levels * 64 - len(sq))
        body, run = bytearray(), 0
        for v in sq:
            if v is None:
                run += 1
                continue
            if run:
                body += struct.pack("<2I", SKIP, run)
                run = 0
            body += struct.pack(f"<{len(v) + 1}I", len(v), *v)
        if run:
            body += struct.pack("<2I", SKIP, run)
        bodies.append(bytes(body))
    offs, pos = [], 12 + 8 * 1024
    for b in bodies:
        offs.append(pos)
        pos += len(b)
    return b"LOTP" + struct.pack("<2I", 1, 1024) + struct.pack("<1024Q", *offs) + b"".join(bodies)


# ---------------------------------------------------------------- room-only repair

def check_repair(orig: bytes, new: bytes) -> None:
    oc, nc = pack_chunks(orig), pack_chunks(new)
    assert len(oc) == len(nc) == 1024
    assert new[:12] == orig[:12]  # magic, version, chunk count
    for a, b in zip(oc, nc):
        sa, sb = tool_decode(a), tool_decode(b)
        offending = any(s is not None and len(s) < 2 for s in sa)
        if not offending:
            assert a == b, "untouched chunk changed"
            continue
        assert len(sa) == len(sb)
        for x, y in zip(sa, sb):
            if x is not None and len(x) < 2:
                assert y is None
            else:
                assert x == y
    assert count_lt2(new) == 0


def test_samples_room_only(tmp: Path) -> None:
    lots, bak = tmp / "lots", tmp / "bak"
    lots.mkdir()
    for c in SAMPLE_CELLS:
        for n in (f"{c}.lotheader", f"world_{c}.lotpack"):
            shutil.copyfile(SAMPLES / n, lots / n)
    orig = {c: (lots / f"world_{c}.lotpack").read_bytes() for c in SAMPLE_CELLS}
    heads = {c: (lots / f"{c}.lotheader").read_bytes() for c in SAMPLE_CELLS}
    expect_bad = {"8_10": {656, 657}, "8_11": {43}}
    for c in SAMPLE_CELLS:
        assert count_lt2(orig[c]) == 3, c
        bad_chunks = {i for i, ch in enumerate(pack_chunks(orig[c]))
                      if any(s is not None and len(s) < 2 for s in tool_decode(ch))}
        assert bad_chunks == expect_bad[c], (c, bad_chunks)
        fails = game_failures(heads[c], orig[c])
        assert fails == bad_chunks, (c, fails)
    PASSED.append("samples: game reader fails exactly the count-1 chunks before repair")

    t0 = time.perf_counter()
    rc, out = run(FIX, "--lots", lots, "--check")
    check_time = time.perf_counter() - t0
    assert rc == 1, out
    assert "BAD      8_10: 3 count<2 records in 2 chunks" in out, out
    assert "BAD      8_11: 3 count<2 records in 1 chunks" in out, out
    assert "(2214,2695)" in out and "(2059,2904)" in out, out
    for c in SAMPLE_CELLS:  # --check is read-only
        assert (lots / f"world_{c}.lotpack").read_bytes() == orig[c]
    print(f"  --check over 2 sample packs: {check_time * 1000:.0f} ms wall (incl. interpreter start)")
    fixmod = load("fix_room_only_squares", FIX)
    t0 = time.perf_counter()
    for _ in range(10):
        for c in SAMPLE_CELLS:
            fixmod.scan_pack(orig[c])
    print(f"  in-process scan: {(time.perf_counter() - t0) / 20 * 1000:.1f} ms per 1 MB pack")

    rc, out = run(FIX, "--lots", lots, "--backup-dir", bak)
    assert rc == 0, out
    assert "FIXED    8_10: 3 records blanked in 2 chunks" in out, out
    assert "FIXED    8_11: 3 records blanked in 1 chunks" in out, out
    for c in SAMPLE_CELLS:
        new = (lots / f"world_{c}.lotpack").read_bytes()
        check_repair(orig[c], new)
        assert game_failures(heads[c], new) == set(), c
        assert (lots / f"{c}.lotheader").read_bytes() == heads[c]
        b = bak / f"world_{c}.lotpack"
        assert b.read_bytes() == orig[c]
        assert not b.resolve().is_relative_to(lots.resolve())
    assert sorted(p.name for p in lots.iterdir()) == sorted(
        [f"{c}.lotheader" for c in SAMPLE_CELLS] + [f"world_{c}.lotpack" for c in SAMPLE_CELLS])
    PASSED.append("samples: repair blanks 3+3 records, game reader passes every chunk, backups exact")

    before = snapshot(lots)
    bak_before = snapshot(bak)
    rc, out = run(FIX, "--lots", lots, "--backup-dir", bak)
    assert rc == 0 and "FIXED" not in out and "2 clean" in out, out
    assert snapshot(lots) == before and snapshot(bak) == bak_before
    rc, out = run(FIX, "--lots", lots, "--check")
    assert rc == 0, out
    PASSED.append("samples: second run rewrites nothing; --check 1 before, 0 after")


def test_synthetic_room_only(tmp: Path) -> None:
    lots, bak = tmp / "lots", tmp / "bak"
    lots.mkdir()
    names = [f"t_{i}" for i in range(10)]
    clean = make_pack({0: [None, (7, 1, 2)], 5: [(3, 9)] * 64})
    dirty = make_pack({0: [None, (7,), (7, 1, 2), ()], 3: [(4, 4)], 1023: [None] * 63 + [(9,)]})
    for c, p in (("1_1", clean), ("1_2", dirty)):
        (lots / f"{c}.lotheader").write_bytes(make_header(names))
        (lots / f"world_{c}.lotpack").write_bytes(p)
    old = os.stat(lots / "world_1_1.lotpack").st_mtime_ns - 10_000_000_000
    os.utime(lots / "world_1_1.lotpack", ns=(old, old))
    h = make_header(names)
    assert game_failures(h, clean) == set()
    assert game_failures(h, dirty) == {0, 1023}
    rc, out = run(FIX, "--lots", lots, "--backup-dir", bak)
    assert rc == 0, out
    assert "FIXED    1_2: 3 records blanked in 2 chunks" in out, out
    st = os.stat(lots / "world_1_1.lotpack")
    assert st.st_mtime_ns == old and (lots / "world_1_1.lotpack").read_bytes() == clean
    assert not (bak / "world_1_1.lotpack").exists()
    new = (lots / "world_1_2.lotpack").read_bytes()
    check_repair(dirty, new)
    assert game_failures(h, new) == set()
    # trailing skip run kept, same as write_pack
    assert pack_chunks(new)[0] == struct.pack("<2I", SKIP, 2) + struct.pack("<4I", 3, 7, 1, 2) + struct.pack("<2I", SKIP, 61)
    PASSED.append("synthetic: count-0/count-1 blanked, clean pack untouched (bytes+mtime)")

    # a backup of the same name is never overwritten
    (lots / "world_1_2.lotpack").write_bytes(dirty)
    marker = b"older backup"
    (bak / "world_1_2.lotpack").write_bytes(marker)
    rc, out = run(FIX, "--lots", lots, "--backup-dir", bak, "--cells", "1_2")
    assert rc == 0 and "existing backup kept" in out, out
    assert (bak / "world_1_2.lotpack").read_bytes() == marker
    PASSED.append("synthetic: existing backup not overwritten")

    # backup dir inside the map folder is refused
    (lots / "world_1_2.lotpack").write_bytes(dirty)
    rc, out = run(FIX, "--lots", lots, "--backup-dir", lots / "b")
    assert rc == 2 and (lots / "world_1_2.lotpack").read_bytes() == dirty and not (lots / "b").exists(), out

    # locked file: replace fails -> temp removed, original intact, exit 1
    fixmod = load("fix_room_only_squares_locked", FIX)
    real = fixmod.os.replace

    def deny(src, dst):
        if str(dst).endswith(".lotpack") and Path(dst).parent == lots:
            raise PermissionError("in use")
        return real(src, dst)
    fixmod.os.replace = deny
    try:
        rc, out = call_main(fixmod, "--lots", lots, "--backup-dir", tmp / "bak2")
    finally:
        fixmod.os.replace = real
    assert rc == 1 and "LOCKED   1_2" in out, out
    assert (lots / "world_1_2.lotpack").read_bytes() == dirty
    assert not [p for p in lots.iterdir() if p.name.endswith(".tmp")]
    PASSED.append("synthetic: locked pack skipped, temp removed, exit 1")

    # verification failure: a broken encoder must not reach the disk
    fixmod = load("fix_room_only_squares_broken", FIX)
    good = fixmod.encode_chunk
    fixmod.encode_chunk = lambda sq: good(sq[:-1])
    rc, out = call_main(fixmod, "--lots", lots, "--backup-dir", tmp / "bak3")
    assert rc == 1 and "VERIFY   1_2" in out, out
    assert (lots / "world_1_2.lotpack").read_bytes() == dirty and not (tmp / "bak3").exists()
    fixmod = load("fix_room_only_squares_broken2", FIX)
    good2 = fixmod.encode_chunk
    fixmod.encode_chunk = lambda sq: good2([(5, 5) if v == (7, 1, 2) else v for v in sq])
    rc, out = call_main(fixmod, "--lots", lots, "--backup-dir", tmp / "bak3")
    assert rc == 1 and "values changed" in out, out
    assert (lots / "world_1_2.lotpack").read_bytes() == dirty
    PASSED.append("synthetic: verification failure writes nothing, exit 1")


def resume_loop(tool: Path, lots: Path, extra: list, tag: str, cells: list[str]) -> None:
    seen: list[str] = []
    start = None
    for _ in range(len(cells) + 2):
        args = ["--lots", lots, "--max-seconds", "0", *extra]
        if start:
            args += ["--start-after", start]
        rc, out = run(tool, *args)
        got = re.findall(rf"^{tag}\s+(\S+):", out, re.M)
        assert len(got) == 1, out
        seen += got
        m = re.search(r"resume with --start-after (\S+)", out)
        if not m:
            assert rc in (0, 1), out
            break
        assert rc in (1, 3), out
        start = m.group(1)
        assert start == got[0]
    assert seen == cells, (seen, cells)


def test_resume(tmp: Path) -> None:
    cells = ["2_9", "2_10", "10_1", "10_3"]  # numeric order, not string order
    lots = tmp / "lots"
    lots.mkdir()
    for c in cells:
        (lots / f"world_{c}.lotpack").write_bytes(make_pack({1: [(4,)]}))
        (lots / f"{c}.lotheader").write_bytes(make_header(["a", "props_sgf_01_27"]))
    resume_loop(FIX, lots, ["--check"], "BAD", cells)
    resume_loop(SHELF, lots, ["--check"], "HAS", cells)
    resume_loop(FIX, lots, ["--backup-dir", tmp / "b1"], "FIXED", cells)
    resume_loop(SHELF, lots, ["--backup-dir", tmp / "b2"], "REMAP", cells)
    rc, out = run(FIX, "--lots", lots, "--check")
    assert rc == 0, out
    rc, out = run(SHELF, "--lots", lots, "--check")
    assert rc == 0, out
    # --list limits the set
    lst = tmp / "cells.txt"
    lst.write_text("2_10\n10_3\n")
    rc, out = run(FIX, "--lots", lots, "--check", "--list", lst)
    assert rc == 0 and "2 cells" in out, out
    PASSED.append("--max-seconds 0 / --start-after: disjoint, complete, sorted, both tools")


# ---------------------------------------------------------------- write_pack guard

def test_write_pack_guard(tmp: Path) -> None:
    mod = load("polish_house_lots", TOOLS / "polish_house_lots.py")
    squares = {(0, 0, 0): [12], (1, 0, 0): [12, 3], (2, 0, 0): [], (0, 0, 1): [5, 4, 4]}
    out = tmp / "w.lotpack"
    mod.write_pack(out, 1, 0, 1, squares)
    data = out.read_bytes()
    assert count_lt2(data) == 0
    sq = tool_decode(pack_chunks(data)[0])
    assert len(sq) == 128 and sq[0] is None and sq[8] == (12, 3) and sq[64] == (5, 4, 4)
    assert game_failures(make_header([f"n{i}" for i in range(5)], 0, 1), data) == set()
    assert not list(tmp.glob("*.tmp"))
    PASSED.append("write_pack: [room]-only square written as empty")
    orig = ROOT.parent / "sfpz_orig" / "tools" / "polish_house_lots.py"
    if orig.exists():
        old = load("polish_house_lots_orig", orig)
        old.write_pack(tmp / "o.lotpack", 1, 0, 1, squares)
        assert count_lt2((tmp / "o.lotpack").read_bytes()) == 1
        PASSED.append("write_pack: unguarded pristine copy does emit the count-1 record (test is sensitive)")


# ---------------------------------------------------------------- shelf remap

def check_shelf(orig: bytes, new: bytes) -> None:
    v0, n0, _lo, _hi, p0 = header_info(orig)
    v1, n1, _lo, _hi, p1 = header_info(new)
    assert v0 == v1 and len(n0) == len(n1)
    assert orig[p0:] == new[p1:]
    for a, b in zip(n0, n1):
        assert b == SHELF_MAP.get(a, a)
    assert not set(n1) & set(SHELF_MAP)


def test_samples_shelves(tmp: Path) -> None:
    lots = tmp / "Springfield, Missouri"
    lots.mkdir()
    for c in SAMPLE_CELLS:
        shutil.copyfile(SAMPLES / f"{c}.lotheader", lots / f"{c}.lotheader")
    orig = {c: (lots / f"{c}.lotheader").read_bytes() for c in SAMPLE_CELLS}
    for c in SAMPLE_CELLS:
        names = header_info(orig[c])[1]
        assert all(names.count(s) == 1 for s in SHELF_MAP), c
    assert "props_sgf_01_2" in header_info(orig["8_11"])[1]
    rc, out = run(SHELF, "--lots", lots, "--check")
    assert rc == 1 and "2 with source names" in out and "props_sgf_01_26 x2" in out, out
    bak = tmp / "sbak"
    rc, out = run(SHELF, "--lots", lots, "--backup-dir", bak)
    assert rc == 0 and out.count("REMAP ") == 2, out
    for c in SAMPLE_CELLS:
        new = (lots / f"{c}.lotheader").read_bytes()
        check_shelf(orig[c], new)
        names = header_info(new)[1]
        assert all(v in names for v in SHELF_MAP.values())
        b = bak / lots.name / f"{c}.lotheader"
        assert b.read_bytes() == orig[c]
        assert not b.resolve().is_relative_to(lots.resolve())
    assert "props_sgf_01_2" in header_info((lots / "8_11.lotheader").read_bytes())[1]
    assert sorted(p.name for p in lots.iterdir()) == [f"{c}.lotheader" for c in SAMPLE_CELLS]
    before = snapshot(lots)
    rc, out = run(SHELF, "--lots", lots, "--backup-dir", bak)
    assert rc == 0 and "REMAP" not in out and snapshot(lots) == before, out
    rc, out = run(SHELF, "--lots", lots, "--check")
    assert rc == 0, out
    PASSED.append("samples: shelf names remapped, suffix identical, rerun no-op, --check 1/0, backups exact")


def test_synthetic_shelves(tmp: Path) -> None:
    lots = tmp / "lots"
    lots.mkdir()
    names = ["props_sgf_01_2", "props_sgf_01_260", "props_sgf_01_26", "xprops_sgf_01_27",
             "props_sgf_01_29", "props_sgf_01_26x", "furniture_shelving_01_43"]
    h = make_header(names)
    (lots / "3_4.lotheader").write_bytes(h)
    only_near = make_header(["props_sgf_01_2", "props_sgf_01_260", "props_sgf_01_21"])
    (lots / "3_5.lotheader").write_bytes(only_near)
    old = os.stat(lots / "3_5.lotheader").st_mtime_ns - 10_000_000_000
    os.utime(lots / "3_5.lotheader", ns=(old, old))
    rc, out = run(SHELF, "--lots", lots, "--backup-dir", tmp / "b")
    assert rc == 0, out
    new_names = header_info((lots / "3_4.lotheader").read_bytes())[1]
    assert new_names == ["props_sgf_01_2", "props_sgf_01_260", "furniture_shelving_01_41",
                         "xprops_sgf_01_27", "furniture_shelving_01_43", "props_sgf_01_26x",
                         "furniture_shelving_01_43"], new_names
    check_shelf(h, (lots / "3_4.lotheader").read_bytes())
    assert (lots / "3_5.lotheader").read_bytes() == only_near
    assert os.stat(lots / "3_5.lotheader").st_mtime_ns == old
    PASSED.append("synthetic: props_sgf_01_2/_260/_26x/xprops untouched, near-miss header not rewritten")

    shelf = load("remap_sgf_shelves_locked", SHELF)
    (lots / "3_4.lotheader").write_bytes(h)
    real = shelf.os.replace

    def deny(src, dst):
        if Path(dst).parent == lots:
            raise PermissionError("in use")
        return real(src, dst)
    shelf.os.replace = deny
    try:
        rc, out = call_main(shelf, "--lots", lots, "--backup-dir", tmp / "c")
    finally:
        shelf.os.replace = real
    assert rc == 1 and "LOCKED   3_4" in out, out
    assert (lots / "3_4.lotheader").read_bytes() == h
    assert not [p for p in lots.iterdir() if p.name.endswith(".tmp")]
    PASSED.append("synthetic: locked header skipped, temp removed, exit 1")


def main() -> int:
    tests = [test_synthetic_room_only, test_resume, test_write_pack_guard, test_synthetic_shelves]
    have = SAMPLES is not None and all(
        (SAMPLES / f"{c}.lotheader").exists() and (SAMPLES / f"world_{c}.lotpack").exists()
        for c in SAMPLE_CELLS)
    if have:
        tests = [test_samples_room_only, test_samples_shelves] + tests
    else:
        print(f"samples not found in {SAMPLES}; running synthetic cases only")
    failed = 0
    for t in tests:
        with tempfile.TemporaryDirectory(prefix="lot_tools_") as d:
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
