"""No chunk that holds a roof, a storey or a cave may have an empty ground square.

The game grows every 8x8 chunk that has an empty level-0 square (with nothing under it) as
wilderness, and that path opens with chunk.setMinMaxLevel(0, 0) (WorldGenChunk.genRandomChunk),
which clears every other level of the chunk: the roof and the floors above, the cave below.
The map as packed on 2026-11-22 left plain ground out square by square, so the game cleared
939,413 chunks, part of 212,279 of its 223,127 buildings (vanilla: 1 chunk). In the game:
roofs and upper floors missing in 8x8 blocks, rooms open to the sky.

A second defect of the same packing: an empty ground square with tiles UNDER it is not empty to
the game, so nothing grows there and a yard above a basement or cave stands open down to it
(2,697,920 squares in 1,661 cells). Those are put back only where the export holds a square:
an opening the map had before packing stays one.

    py -3 -I tools/whole_chunks.py DIR [--ground DIR2]       count both, exit 1 if any to mend
    py -3 -I tools/whole_chunks.py DIR --write --ground DIR2 [--jobs N]

--write puts the missing ground squares back from DIR2: one <cell>.gnd per cell, the level-0
squares of the same chunks in the map as it was before packing (written on the hub by
hub_export_ground.py: zlib of a JSON line {"names", "chunks"} and records x, y, n, n 16-bit
tile indexes). A square the export does not hold gets plain dark grass. Squares that are
there are not touched; a chunk with no other level is left to the game as before.
tools/pack_ground.py keeps these chunks whole from now on (its `levels` rule).
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import zlib
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF
GRASS = ("blends_natural_01_16", "blends_natural_01_21", "blends_natural_01_22", "blends_natural_01_23")


def full(v) -> bool:
    return bool(v) and len(v) > 1


def needs(squares: dict) -> dict:
    """{(chunk x, chunk y): [(x, y), ...]}: the empty ground squares, as the game counts them
    (IsoChunk.hasEmptySquaresOnLevelZero: empty, and no square with tiles under it), of every
    chunk that holds a square with tiles on another level."""
    chunks, under = set(), set()
    for (x, y, z), v in squares.items():
        if z != 0 and full(v):
            chunks.add((x >> 3, y >> 3))
            if z < 0:
                under.add((x, y))
    out = {}
    for cx, cy in chunks:
        empty = [(x, y) for x in range(cx * 8, cx * 8 + 8) for y in range(cy * 8, cy * 8 + 8)
                 if not full(squares.get((x, y, 0))) and (x, y) not in under]
        if empty:
            out[(cx, cy)] = empty
    return out


def open_above(squares: dict) -> list:
    """[(x, y), ...]: the empty ground squares with tiles under them. The game does not count them
    as empty (so needs() does not either) and grows nothing there: where plain ground was left out
    above a basement or a cave, the yard stands open down to it."""
    return sorted({(x, y) for (x, y, z), v in squares.items()
                   if z < 0 and full(v) and not full(squares.get((x, y, 0)))})


def read_ground(path: Path) -> dict:
    """{(x, y): [tile names]} from a .gnd file; {} when there is none."""
    if not path.is_file():
        return {}
    data = zlib.decompress(path.read_bytes())
    end = data.index(b"\n")
    names = json.loads(data[:end])["names"]
    out, pos = {}, end + 1
    while pos < len(data):
        x, y, n = struct.unpack_from("<3B", data, pos)
        idx = struct.unpack_from(f"<{n}H", data, pos + 3)
        out[(x, y)] = [names[i] for i in idx]
        pos += 3 + 2 * n
    return out


def do_cell(job) -> Counter:
    folder, label, ground_dir, write = job
    folder = Path(folder)
    head, pack = folder / f"{label}.lotheader", folder / f"world_{label}.lotpack"
    header = p.read_header(head)
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    want = needs(squares)
    holes = open_above(squares)
    c = Counter(chunks=len(want), squares=sum(len(v) for v in want.values()), open=len(holes))
    if not (want or holes) or not ground_dir:
        return c
    ground = read_ground(Path(ground_dir) / f"{label}.gnd")
    holes = [k for k in holes if ground.get(k)]         # an opening the map had before packing stays one
    c["open_had_ground"] = len(holes)
    if not write or not (want or holes):
        return c
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    count = len(names)

    def put(x: int, y: int, tiles: list) -> None:
        idx = []
        for t in tiles:
            i = lookup.get(t)
            if i is None:
                i = lookup[t] = len(names)
                names.append(t)
            idx.append(i)
        squares[(x, y, 0)] = [NONE, *idx]

    for empty in want.values():
        for x, y in empty:
            tiles = ground.get((x, y))
            if not tiles:
                tiles = [GRASS[(x * 7 + y * 13) % len(GRASS)]]
                c["grass_made"] += 1
            put(x, y, tiles)
    for x, y in holes:
        put(x, y, ground[(x, y)])
    if needs(squares):
        raise SystemExit(f"{label}: chunks still not whole after the fill")
    new_pack, new_head = pack.with_suffix(".lotpack.new"), head.with_suffix(".lotheader.new")
    p.write_pack(new_pack, version, header["lo"], header["hi"], squares)
    back = p.read_pack(new_pack, header["lo"], header["hi"])
    back.pop("__version__")
    if {k: v for k, v in back.items() if full(v)} != {k: v for k, v in squares.items() if full(v)}:
        new_pack.unlink()
        raise SystemExit(f"{pack} did not read back as written; left as it was")
    if len(names) != count:
        new_head.write_bytes(p.write_header(header))
        os.replace(new_head, head)          # the header first: more names than the old pack uses harm nothing
    os.replace(new_pack, pack)
    c["cells_written"] += 1
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lots", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--ground", type=Path, help="with --write: the folder of <cell>.gnd files")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    if a.write and not (a.ground and a.ground.is_dir()):
        print("REFUSED: --write needs --ground DIR (the ground as it was before packing)")
        return 2
    labels = sorted(f.stem for f in a.lots.glob("*.lotheader") if (a.lots / f"world_{f.stem}.lotpack").is_file())
    jobs = [(str(a.lots), lb, str(a.ground) if a.ground else "", a.write) for lb in labels]
    tot = Counter()
    if a.jobs > 1 and len(jobs) > 1:
        with Pool(a.jobs) as pool:
            for c in pool.imap_unordered(do_cell, jobs, chunksize=8):
                tot.update(c)
    else:
        for j in jobs:
            tot.update(do_cell(j))
    if a.write:
        print(f"{tot['squares']} ground squares put back in {tot['chunks']} chunks of {tot['cells_written']} cells "
              f"({tot['grass_made']} of them plain grass the export did not hold); "
              f"{tot['open_had_ground']} of {tot['open']} open squares above a basement or cave closed")
        return 0
    print(f"{tot['chunks']} chunks with a roof, storey or cave have an empty ground square "
          f"({tot['squares']} squares): the game clears them")
    print(f"{tot['open']} ground squares are open above a basement or cave"
          + (f"; {tot['open_had_ground']} of them had ground before packing" if a.ground else
             " (--ground DIR tells which had ground before packing)"))
    return 1 if tot["chunks"] or tot["open_had_ground"] else 0


if __name__ == "__main__":
    sys.exit(main())
