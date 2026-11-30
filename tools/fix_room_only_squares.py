"""Blank lotpack squares that hold a room id and no tiles.

The game reads a square record as: count; if count is -1 a skip length;
if count > 1 the room id and count - 1 tile indexes; if count is 1 (or 0)
nothing more. A record `1, roomId` therefore leaves the room id in the
stream, the loader takes it as the next count, the chunk desynchronises
and the game logs IndexOutOfBoundsException ... "Failed to load chunk".

This tool turns every count-0 and count-1 record into an empty square.
Chunks without such a record are copied byte for byte, and a pack without
one is not rewritten at all. Each repaired pack is verified in memory,
backed up outside the map folder, written to a temp file and swapped in
with os.replace.

    python3 tools/fix_room_only_squares.py --check
    python3 tools/fix_room_only_squares.py --cells 158_160 158_161
    python3 tools/fix_room_only_squares.py --max-seconds 240
    python3 tools/fix_room_only_squares.py --max-seconds 240 --start-after 41_77

Exit codes: 0 done, nothing wrong; 1 offending packs found (--check) or a
cell failed (verify, locked, unreadable, missing); 2 refused (game running,
bad arguments); 3 stopped early by --max-seconds with no failure (resume
with the printed --start-after).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402



def __getattr__(name: str):
    # DEFAULT_LOTS (SPRINGFIELD_LOTS, guarded by tools/lots_target.py) is looked up
    # when used, not on import.
    if name == "DEFAULT_LOTS":
        return lots_target.lots_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "room_only"
SKIP = 0xFFFFFFFF
CHUNKS = 32
CHUNK = 8
CELL = 256
PROGRESS_EVERY = 250
CELL_RE = re.compile(r"^(?:world_)?(\d+)_(\d+)(?:\.lotpack|\.lotheader)?$")


class PackError(Exception):
    pass


def pz_running() -> bool:
    # A process that has exited but whose handle is still held stays in
    # tasklist with a few KB of memory. Only one holding real memory is the game.
    import csv
    import re as _re
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq ProjectZomboid64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, check=False,
    )
    for row in csv.reader((result.stdout or "").splitlines()):
        if len(row) >= 5 and row[0].lower().startswith("projectzomboid64"):
            kb = _re.sub(r"[^0-9]", "", row[4])
            if not kb or int(kb) > 1024:
                return True
    return False


def _words(data: bytes):
    """The file as little-endian u32 words, indexable without struct calls."""
    if len(data) % 4:
        raise PackError(f"length {len(data)} is not a multiple of 4")
    if sys.byteorder == "little" and array("I").itemsize == 4:
        return memoryview(data).cast("I")
    arr = array("I")
    if arr.itemsize != 4:
        arr = array("L")
    arr.frombytes(data)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


def layout(data: bytes):
    """(version, count, words, ranges) where ranges[i] = (start, end) in words."""
    if data[:4] != b"LOTP":
        raise PackError(f"bad magic {data[:4]!r}")
    if len(data) < 12:
        raise PackError("truncated header")
    version, count = struct.unpack_from("<2I", data, 4)
    head = 12 + 8 * count
    if count == 0 or len(data) < head:
        raise PackError(f"chunk count {count} does not fit the file")
    offs = struct.unpack_from(f"<{count}Q", data, 12)
    if offs[0] != head:
        raise PackError(f"first chunk at {offs[0]}, expected {head}")
    ranges = []
    for i in range(count):
        a = offs[i]
        b = offs[i + 1] if i + 1 < count else len(data)
        if a % 4 or b % 4 or a > b or b > len(data):
            raise PackError(f"chunk {i} has bad byte range {a}..{b}")
        ranges.append((a // 4, b // 4))
    return version, count, _words(data), ranges


def scan_chunk(w, p: int, e: int, bad: list | None):
    """Walk one chunk. Returns squares covered. Appends (square, p) of
    count<2 records to `bad` when given. Raises PackError on overrun."""
    sq = 0
    while p < e:
        n = w[p]
        if n == SKIP:
            if p + 1 >= e:
                raise PackError("skip marker without a length at chunk end")
            sq += w[p + 1]
            p += 2
        else:
            if n < 2 and bad is not None:
                bad.append((sq, p))
            p += 1 + n
            sq += 1
    if p != e:
        raise PackError("record runs past its chunk")
    return sq


def scan_pack(data: bytes):
    """(version, count, words, ranges, bad) with bad = {chunk: [(square, wordpos)]}."""
    version, count, w, ranges = layout(data)
    bad: dict[int, list] = {}
    for i, (a, b) in enumerate(ranges):
        hits: list = []
        scan_chunk(w, a, b, hits)
        if hits:
            bad[i] = hits
    return version, count, w, ranges, bad


def decode_chunk(w, p: int, e: int) -> list:
    """Per-square list: None for empty, else the tuple of values (room, tiles...)."""
    out: list = []
    while p < e:
        n = w[p]
        if n == SKIP:
            if p + 1 >= e:
                raise PackError("skip marker without a length at chunk end")
            out.extend([None] * w[p + 1])
            p += 2
        else:
            if p + 1 + n > e:
                raise PackError("record runs past its chunk")
            out.append(tuple(w[p + 1:p + 1 + n]))
            p += 1 + n
    return out


def encode_chunk(squares: list) -> bytes:
    """Same encoding as polish_house_lots.write_pack, trailing skip included."""
    body = bytearray()
    run = 0
    for vals in squares:
        if vals is None:
            run += 1
            continue
        if run:
            body += struct.pack("<2I", SKIP, run)
            run = 0
        body += struct.pack("<I", len(vals))
        body += struct.pack(f"<{len(vals)}I", *vals)
    if run:
        body += struct.pack("<2I", SKIP, run)
    return bytes(body)


def repair_bytes(data: bytes):
    """(new_bytes or None, blanked, chunks_touched). None means nothing to do."""
    version, count, w, ranges, bad = scan_pack(data)
    if not bad:
        return None, 0, 0
    blanked = 0
    bodies = []
    for i, (a, b) in enumerate(ranges):
        if i not in bad:
            bodies.append(data[a * 4:b * 4])
            continue
        squares = decode_chunk(w, a, b)
        for k, vals in enumerate(squares):
            if vals is not None and len(vals) < 2:
                squares[k] = None
                blanked += 1
        bodies.append(encode_chunk(squares))
    head = 12 + 8 * count
    offs = []
    pos = head
    for body in bodies:
        offs.append(pos)
        pos += len(body)
    out = bytearray(b"LOTP")
    out += struct.pack("<2I", version, count)
    out += struct.pack(f"<{count}Q", *offs)
    for body in bodies:
        out += body
    return bytes(out), blanked, len(bad)


def verify(old: bytes, new: bytes) -> str | None:
    """None when `new` is `old` with only count<2 squares blanked."""
    try:
        v0, c0, w0, r0, _bad0 = scan_pack(old)
        v1, c1, w1, r1, bad1 = scan_pack(new)
    except PackError as exc:
        return f"re-parse failed: {exc}"
    if new[:4] != old[:4] or v1 != v0:
        return "magic or version changed"
    if c1 != c0:
        return f"chunk count {c0} -> {c1}"
    if bad1:
        return f"{sum(len(h) for h in bad1.values())} count<2 records left"
    for i in range(c0):
        (a0, b0), (a1, b1) = r0[i], r1[i]
        if old[a0 * 4:b0 * 4] == new[a1 * 4:b1 * 4]:
            continue
        s0 = decode_chunk(w0, a0, b0)
        s1 = decode_chunk(w1, a1, b1)
        if len(s0) != len(s1):
            return f"chunk {i}: {len(s0)} squares -> {len(s1)}"
        for k, (x, y) in enumerate(zip(s0, s1)):
            if x is not None and len(x) < 2:
                if y is not None:
                    return f"chunk {i} square {k}: not blanked"
            elif x != y:
                return f"chunk {i} square {k}: values changed"
    return None


def header_lo(path: Path):
    """Min level from the sibling lotheader, or None. Display only."""
    try:
        data = path.read_bytes()
        if data[:4] != b"LOTH":
            return None
        n = struct.unpack_from("<I", data, 8)[0]
        pos = 12
        for _ in range(n):
            pos = data.index(b"\n", pos) + 1
        return struct.unpack_from("<2I2i", data, pos)[2]
    except (OSError, ValueError, struct.error):
        return None


def describe(cell: tuple[int, int], bad: dict, lots: Path, limit: int = 4) -> str:
    lo = header_lo(lots / f"{cell[0]}_{cell[1]}.lotheader")
    parts = []
    for chunk, hits in sorted(bad.items()):
        cx, cy = divmod(chunk, CHUNKS)
        for sq, _p in hits:
            if len(parts) >= limit:
                break
            level, rest = divmod(sq, CHUNK * CHUNK)
            x = cell[0] * CELL + cx * CHUNK + rest // CHUNK
            y = cell[1] * CELL + cy * CHUNK + rest % CHUNK
            z = f" z={lo + level}" if lo is not None else ""
            parts.append(f"({x},{y}) level#{level}{z}")
    return ", ".join(parts)


def parse_cell(name: str) -> tuple[int, int]:
    m = CELL_RE.match(name.strip())
    if not m:
        raise SystemExit(f"not a cell name: {name!r}")
    return int(m.group(1)), int(m.group(2))


def cell_list(args) -> list[tuple[int, int]]:
    names: list[str] = []
    if args.cells:
        names += args.cells
    if args.list:
        for line in Path(args.list).read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                names.append(line.strip())
    if names:
        cells = {parse_cell(n) for n in names}
    else:
        cells = set()
        for p in args.lots.glob("world_*.lotpack"):
            m = CELL_RE.match(p.name)
            if m:
                cells.add((int(m.group(1)), int(m.group(2))))
    cells = sorted(cells)
    if args.start_after:
        after = parse_cell(args.start_after)
        cells = [c for c in cells if c > after]
    return cells


def inside(child: Path, parent: Path) -> bool:
    child, parent = child.resolve(), parent.resolve()
    return child == parent or parent in child.parents


def replace_file(path: Path, new: bytes, stat_before) -> str:
    """'ok', 'locked' or 'changed'. Never leaves the temp file behind."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        st = path.stat()
        if (st.st_size, st.st_mtime_ns) != (stat_before.st_size, stat_before.st_mtime_ns):
            tmp.unlink(missing_ok=True)
            return "changed"
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        return "locked"
    return "ok"


def backup(path: Path, backup_dir: Path) -> tuple[Path, bool]:
    """Copy `path` into backup_dir unless a backup of that name exists."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / path.name
    if dest.exists():
        return dest, False
    tmp = backup_dir / f".{path.name}.{os.getpid()}.tmp"
    shutil.copy2(path, tmp)
    os.replace(tmp, dest)
    return dest, True


def process(cell, args, stats) -> None:
    name = f"world_{cell[0]}_{cell[1]}.lotpack"
    label = f"{cell[0]}_{cell[1]}"
    path = args.lots / name
    try:
        st = path.stat()
        data = path.read_bytes()
    except FileNotFoundError:
        print(f"MISSING  {label}: {path}")
        stats["missing"] += 1
        return
    except OSError as exc:
        print(f"ERROR    {label}: cannot read ({exc})")
        stats["error"] += 1
        return
    if args.check:
        try:
            _v, _c, _w, _r, bad = scan_pack(data)
        except PackError as exc:
            print(f"ERROR    {label}: {exc}")
            stats["error"] += 1
            return
        if bad:
            n = sum(len(h) for h in bad.values())
            stats["offending"] += 1
            stats["records"] += n
            print(f"BAD      {label}: {n} count<2 records in {len(bad)} chunks; "
                  f"{describe(cell, bad, args.lots)}")
        else:
            stats["clean"] += 1
        return
    try:
        new, blanked, touched = repair_bytes(data)
    except PackError as exc:
        print(f"ERROR    {label}: {exc}; not written")
        stats["error"] += 1
        return
    if new is None:
        stats["clean"] += 1
        return
    problem = verify(data, new)
    if problem:
        print(f"VERIFY   {label}: {problem}; not written")
        stats["verify"] += 1
        return
    try:
        dest, made = backup(path, args.backup_dir)
    except OSError as exc:
        print(f"ERROR    {label}: backup failed ({exc}); not written")
        stats["error"] += 1
        return
    result = replace_file(path, new, st)
    if result == "locked":
        print(f"LOCKED   {label}: could not replace (in use?); skipped")
        stats["locked"] += 1
        return
    if result == "changed":
        print(f"CHANGED  {label}: file changed while working; skipped")
        stats["error"] += 1
        return
    if path.read_bytes() != new:
        print(f"ERROR    {label}: read-back differs after replace; backup at {dest}")
        stats["error"] += 1
        return
    stats["repaired"] += 1
    stats["records"] += blanked
    note = "" if made else " (existing backup kept)"
    print(f"FIXED    {label}: {blanked} records blanked in {touched} chunks{note}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="map folder with world_X_Y.lotpack (default: SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; list offending packs")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    ap.add_argument("--max-seconds", type=float, default=None,
                    help="stop cleanly after this long (at least one cell per call)")
    ap.add_argument("--start-after", metavar="X_Y", help="resume after this cell (sorted order)")
    ap.add_argument("--force", action="store_true", help="skip the game-running refusal")
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()

    if not args.lots.is_dir():
        print(f"no such folder: {args.lots}")
        return 2
    if not args.check:
        if inside(args.backup_dir, args.lots):
            print(f"backup dir {args.backup_dir} is inside the map folder; refusing")
            return 2
        if os.name == "nt" and not args.force and pz_running():
            print("ProjectZomboid64 is running; refusing to modify packs (use --force to override)")
            return 2
    cells = cell_list(args)
    mode = "check" if args.check else "repair"
    print(f"{mode}: {len(cells)} cells in {args.lots}")
    stats = dict(clean=0, offending=0, repaired=0, records=0, verify=0, locked=0, error=0, missing=0)
    t0 = time.monotonic()
    done = 0
    last = None
    stopped = False
    for cell in cells:
        if args.max_seconds is not None and done and time.monotonic() - t0 >= args.max_seconds:
            stopped = True
            break
        process(cell, args, stats)
        done += 1
        last = cell
        if done % PROGRESS_EVERY == 0:
            print(f"progress: {done}/{len(cells)} cells, {time.monotonic() - t0:.1f}s", flush=True)
    elapsed = time.monotonic() - t0
    if args.check:
        print(f"summary: {done} cells scanned in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['offending']} offending ({stats['records']} records), "
              f"{stats['error']} unreadable, {stats['missing']} missing")
    else:
        print(f"summary: {done} cells in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['repaired']} repaired ({stats['records']} records blanked), "
              f"{stats['verify']} verify failures, {stats['locked']} locked, "
              f"{stats['error']} errors, {stats['missing']} missing")
    if stopped:
        print(f"STOPPED: time limit after {done} of {len(cells)} cells; "
              f"resume with --start-after {last[0]}_{last[1]}")
    failed = stats["offending"] + stats["verify"] + stats["locked"] + stats["error"] + stats["missing"]
    if failed:
        return 1
    return 3 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
