"""Fewer street lights where a cell is crowded with them.

Vanilla stands about 16 whole lights in a cell that has any; the installed map stood about
28 (METRO_HANDOFF item 11; the owner, 2026-11-23: "sometimes like 10 in a row like a
fence"; asked for the thinning 2026-11-25). In a cell with more than MOST, lights are kept
greedily with a clear distance between them, the distance widened until no more than MOST
are left. A light is its pole (lighting_outdoor_01_16 or _17) and the head on the level
above; only those two tiles come off. A second run finds nothing.

    python tools/thin_lights.py <map folder>                          check: counts only
    python tools/thin_lights.py <map folder> --write --backup DIR [--jobs 6]
"""
from __future__ import annotations

import collections
import shutil
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

POLES = ("lighting_outdoor_01_16", "lighting_outdoor_01_17")
HEADS = tuple(f"lighting_outdoor_01_{i}" for i in (8, 9, 10, 11, 12, 13, 14, 15, 18, 19))
MOST = 18
GAPS = (14, 18, 22, 26, 30, 36, 44, 56)


def keep(poles: list) -> set:
    """The lights that stay, of [(x, y)]."""
    if len(poles) <= MOST:
        return set(poles)
    order = sorted(poles, key=lambda q: ((q[0] * 73856093) ^ (q[1] * 19349663)) & 0x7FFFFFFF)
    kept: list = []
    for gap in GAPS:
        kept = []
        for x, y in order:
            if all((x - a) ** 2 + (y - b) ** 2 >= gap * gap for a, b in kept):
                kept.append((x, y))
        if len(kept) <= MOST:
            break
    return set(kept)


def thin(header: dict, squares: dict) -> tuple[int, int]:
    """Returns (lights before, lights taken out)."""
    names = header["names"]
    poles_ids = {i for i, n in enumerate(names) if n in POLES}
    heads_ids = {i for i, n in enumerate(names) if n in HEADS}
    poles = [(k[0], k[1]) for k, v in squares.items()
             if isinstance(k, tuple) and k[2] == 0 and any(t in poles_ids for t in v[1:])]
    gone = sorted(set(poles) - keep(poles))
    for x, y in gone:
        for z, ids in ((0, poles_ids), (1, heads_ids)):
            v = squares.get((x, y, z))
            if not v:
                continue
            rest = [v[0]] + [t for t in v[1:] if t not in ids]
            if len(rest) > 1:
                squares[(x, y, z)] = rest
            else:
                del squares[(x, y, z)]
    return len(poles), len(gone)


def do_cell(job) -> collections.Counter:
    folder, stem, write, backup = job
    head, pack = Path(folder) / f"{stem}.lotheader", Path(folder) / f"world_{stem}.lotpack"
    data = head.read_bytes()
    if not any(n.encode() + b"\n" in data for n in POLES):
        return collections.Counter()
    header = p.read_header(head)
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    before, gone = thin(header, squares)
    c = collections.Counter(lit=bool(before), lights=before, gone=gone, cells=bool(gone))
    if gone and write:
        out = Path(backup)
        out.mkdir(parents=True, exist_ok=True)
        for f in (head, pack):
            if not (out / f.name).exists():
                shutil.copy2(f, out / f.name)
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / pack.name
            p.write_pack(new, version, header["lo"], header["hi"], squares)
            pack.write_bytes(new.read_bytes())            # in place: the test server's copy is a hard link
    return c


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = args[args.index("--backup") + 1] if "--backup" in args else None
    if write and backup is None:
        print("thin_lights: --write needs --backup DIR")
        return 2
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 6
    work = [(str(folder), f.stem, write, backup) for f in sorted(folder.glob("*.lotheader"))]
    total: collections.Counter = collections.Counter()
    with Pool(jobs) as pool:
        for got in pool.imap_unordered(do_cell, work, chunksize=20):
            total.update(got)
    lit = max(1, total["lit"])
    print(f"thin_lights: {total['lights']} lights in {total['lit']} lit cells ({total['lights'] / lit:.1f} a cell); "
          f"{total['gone']} {'taken out' if write else 'to take out'} of {total['cells']} crowded cells, "
          f"leaving {(total['lights'] - total['gone']) / lit:.1f} a cell")
    return 0 if write or not total["gone"] else 1


if __name__ == "__main__":
    sys.exit(main())
