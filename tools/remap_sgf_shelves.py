"""Swap the hand-drawn props_sgf_01 shelf for the vanilla bookshelf.

Only lotheader name tables change: each props_sgf_01_26..29 entry is renamed
to the vanilla furniture_shelving_01 sprite with the same facing. Lotpacks
store indexes into that table, so they are not touched. Duplicate names in a
table are fine (two indexes then point at the same sprite). Everything after
the name table is kept byte for byte. Each changed header is verified in
memory, backed up outside the map folder, written to a temp file and swapped
in with os.replace.

    python3 tools/remap_sgf_shelves.py --check
    python3 tools/remap_sgf_shelves.py
    python3 tools/remap_sgf_shelves.py --lots DIR_A --lots DIR_B --max-seconds 240

Exit codes: 0 done, nothing wrong; 1 headers still hold source names
(--check) or a cell failed (verify, locked, unreadable, missing); 2 refused
(game running, bad arguments); 3 stopped early by --max-seconds with no
failure (resume with the printed --start-after).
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
from collections import Counter
from pathlib import Path

# props_sgf_01 sheet: shelf at 26..29 in W, N, E, S order.
# Vanilla bookshelf (unpadded, as this map stores vanilla names): N=40 W=41 E=42 S=43.
MAP = {
    "props_sgf_01_26": "furniture_shelving_01_41",  # W
    "props_sgf_01_27": "furniture_shelving_01_40",  # N
    "props_sgf_01_28": "furniture_shelving_01_42",  # E
    "props_sgf_01_29": "furniture_shelving_01_43",  # S
}
QUICK = b"props_sgf_01_2"  # every source name contains this

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402



def __getattr__(name: str):
    # DEFAULT_LOTS (SPRINGFIELD_LOTS, guarded by tools/lots_target.py) is looked up
    # when used, not on import.
    if name == "DEFAULT_LOTS":
        return lots_target.lots_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "shelves"
PROGRESS_EVERY = 500
CELL_RE = re.compile(r"^(?:world_)?(\d+)_(\d+)(?:\.lotheader|\.lotpack)?$")
HEADER_RE = re.compile(r"^(\d+)_(\d+)\.lotheader$")


class HeaderError(Exception):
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


def parse_loth(data: bytes):
    """(version, names, suffix). Names decoded latin-1 so any byte round-trips."""
    if data[:4] != b"LOTH":
        raise HeaderError(f"bad magic {data[:4]!r}")
    if len(data) < 12:
        raise HeaderError("truncated header")
    version, n = struct.unpack_from("<2I", data, 4)
    i = 12
    names = []
    for _ in range(n):
        j = data.find(b"\n", i)
        if j < 0:
            raise HeaderError("name table runs past the end")
        names.append(data[i:j].decode("latin-1"))
        i = j + 1
    return version, names, data[i:]


def build_loth(version: int, names: list[str], suffix: bytes) -> bytes:
    out = bytearray(b"LOTH")
    out += struct.pack("<2I", version, len(names))
    for name in names:
        out += name.encode("latin-1") + b"\n"
    out += suffix
    return bytes(out)


def remap_bytes(data: bytes):
    """(new_bytes or None, Counter of renamed source names)."""
    if QUICK not in data:
        return None, Counter()
    version, names, suffix = parse_loth(data)
    hits = Counter(n for n in names if n in MAP)
    if not hits:
        return None, hits
    new_names = [MAP.get(n, n) for n in names]
    return build_loth(version, new_names, suffix), hits


def verify(old: bytes, new: bytes) -> str | None:
    try:
        v0, n0, s0 = parse_loth(old)
        v1, n1, s1 = parse_loth(new)
    except HeaderError as exc:
        return f"re-parse failed: {exc}"
    if new[:4] != b"LOTH" or v1 != v0:
        return "magic or version changed"
    if len(n1) != len(n0):
        return f"name count {len(n0)} -> {len(n1)}"
    if s1 != s0:
        return "bytes after the name table changed"
    for i, (a, b) in enumerate(zip(n0, n1)):
        if b in MAP:
            return f"source name {b} left at index {i}"
        if a in MAP:
            if b != MAP[a]:
                return f"index {i}: {a} -> {b}, expected {MAP[a]}"
        elif a != b:
            return f"index {i}: {a} changed to {b}"
    return None


def parse_cell(name: str) -> tuple[int, int]:
    m = CELL_RE.match(name.strip())
    if not m:
        raise SystemExit(f"not a cell name: {name!r}")
    return int(m.group(1)), int(m.group(2))


def parse_resume(token: str, nfolders: int) -> tuple[int, tuple[int, int]]:
    """'X_Y' (first folder) or 'N:X_Y' (folder N, 1-based)."""
    if ":" in token:
        k, _, cell = token.partition(":")
        if not k.isdigit() or not 1 <= int(k) <= nfolders:
            raise SystemExit(f"bad --start-after {token!r}")
        return int(k) - 1, parse_cell(cell)
    return 0, parse_cell(token)


def work_list(args) -> list[tuple[int, tuple[int, int]]]:
    names: list[str] = []
    if args.cells:
        names += args.cells
    if args.list:
        for line in Path(args.list).read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                names.append(line.strip())
    work = []
    for k, lots in enumerate(args.lots):
        if names:
            cells = {parse_cell(n) for n in names}
        else:
            cells = set()
            for p in lots.glob("*_*.lotheader"):
                m = HEADER_RE.match(p.name)
                if m:
                    cells.add((int(m.group(1)), int(m.group(2))))
        work += [(k, c) for c in sorted(cells)]
    if args.start_after:
        after = parse_resume(args.start_after, len(args.lots))
        work = [w for w in work if w > after]
    return work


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
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / path.name
    if dest.exists():
        return dest, False
    tmp = backup_dir / f".{path.name}.{os.getpid()}.tmp"
    shutil.copy2(path, tmp)
    os.replace(tmp, dest)
    return dest, True


def process(k: int, cell, args, stats, totals: Counter) -> None:
    lots = args.lots[k]
    label = f"{cell[0]}_{cell[1]}" if len(args.lots) == 1 else f"{k + 1}:{cell[0]}_{cell[1]}"
    path = lots / f"{cell[0]}_{cell[1]}.lotheader"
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
    try:
        new, hits = remap_bytes(data)
    except HeaderError as exc:
        print(f"ERROR    {label}: {exc}")
        stats["error"] += 1
        return
    if new is None:
        stats["clean"] += 1
        return
    if args.check:
        stats["offending"] += 1
        totals.update(hits)
        print(f"HAS      {label}: " + ", ".join(f"{n} x{c}" for n, c in sorted(hits.items())))
        return
    problem = verify(data, new)
    if problem:
        print(f"VERIFY   {label}: {problem}; not written")
        stats["verify"] += 1
        return
    try:
        dest, made = backup(path, args.backup_dirs[k])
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
    stats["remapped"] += 1
    totals.update(hits)
    note = "" if made else " (existing backup kept)"
    print(f"REMAP    {label}: " + ", ".join(f"{n}->{MAP[n]}" + (f" x{c}" if c > 1 else "")
                                           for n, c in sorted(hits.items())) + note)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, action="append",
                    help="map folder with X_Y.lotheader (repeatable; default SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; count headers with source names")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP,
                    help="backup base; each --lots folder gets a subfolder named after it")
    ap.add_argument("--max-seconds", type=float, default=None,
                    help="stop cleanly after this long (at least one cell per call)")
    ap.add_argument("--start-after", metavar="[N:]X_Y",
                    help="resume after this cell; N = 1-based --lots index when several")
    ap.add_argument("--force", action="store_true", help="skip the game-running refusal")
    args = ap.parse_args(argv)
    args.lots = args.lots or [lots_target.lots_dir()]
    for _lots in args.lots:
        lots_target.guard(_lots)   # explicit folders are refused in the game folders too

    for lots in args.lots:
        if not lots.is_dir():
            print(f"no such folder: {lots}")
            return 2
    args.backup_dirs = [args.backup_dir / lots.resolve().name for lots in args.lots]
    if len({str(b.resolve()) for b in args.backup_dirs}) != len(args.backup_dirs):
        print("two --lots folders share a name, so their backups would collide; run them separately")
        return 2
    if not args.check:
        for lots, bdir in zip(args.lots, args.backup_dirs):
            for other in args.lots:
                if inside(bdir, other):
                    print(f"backup dir {bdir} is inside map folder {other}; refusing")
                    return 2
        if os.name == "nt" and not args.force and pz_running():
            print("ProjectZomboid64 is running; refusing to modify headers (use --force to override)")
            return 2
    work = work_list(args)
    mode = "check" if args.check else "remap"
    print(f"{mode}: {len(work)} headers in " + "; ".join(str(p) for p in args.lots))
    stats = dict(clean=0, offending=0, remapped=0, verify=0, locked=0, error=0, missing=0)
    totals: Counter = Counter()
    t0 = time.monotonic()
    done = 0
    last = None
    stopped = False
    for k, cell in work:
        if args.max_seconds is not None and done and time.monotonic() - t0 >= args.max_seconds:
            stopped = True
            break
        process(k, cell, args, stats, totals)
        done += 1
        last = (k, cell)
        if done % PROGRESS_EVERY == 0:
            print(f"progress: {done}/{len(work)} headers, {time.monotonic() - t0:.1f}s", flush=True)
    elapsed = time.monotonic() - t0
    names = ", ".join(f"{n} x{totals[n]}" for n in MAP if totals[n]) or "none"
    if args.check:
        print(f"summary: {done} headers scanned in {elapsed:.2f}s, {stats['offending']} with source names "
              f"({names}), {stats['clean']} clean, {stats['error']} unreadable, {stats['missing']} missing")
    else:
        print(f"summary: {done} headers in {elapsed:.2f}s, {stats['remapped']} remapped ({names}), "
              f"{stats['clean']} clean, {stats['verify']} verify failures, {stats['locked']} locked, "
              f"{stats['error']} errors, {stats['missing']} missing")
    if stopped:
        k, cell = last
        token = f"{cell[0]}_{cell[1]}" if len(args.lots) == 1 else f"{k + 1}:{cell[0]}_{cell[1]}"
        print(f"STOPPED: time limit after {done} of {len(work)} headers; resume with --start-after {token}")
    failed = stats["offending"] + stats["verify"] + stats["locked"] + stats["error"] + stats["missing"]
    if failed:
        return 1
    return 3 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
