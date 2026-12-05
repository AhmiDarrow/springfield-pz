"""Close the one-square holes where a road crosses (or runs along) a cell seam.

The installed map has ground squares with no tiles at all on the outer row or
column of many cells, right where a street runs across the cell edge. Build 42
fills an empty square with generated ground (grass, dirt, sometimes a tree),
so every such street gets a strip of grass across it at the seam.

A seam square is filled when it has no tiles at ground level, the square just
inside it (same cell) is street, and the street carries on across the seam
(the square across it, or the one after that, is street). It gets the inside
square's street floor, which the cell already names, so headers are not
touched; traffic lines and overlays are not copied (they would not line up).
Nothing else changes, and a second run finds nothing.

    python tools/fix_road_seams.py MAP --check [--jobs 6]
    python tools/fix_road_seams.py MAP --write --backup DIR [--jobs 6]

--write backs each pack up to DIR before replacing it (temp file, then
os.replace) and reads it back to verify.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROAD = ("blends_street", "floors_exterior_street")
OUTDOOR = 0xFFFFFFFF
N = 256
SIDES = {  # side: (edge square, inside square) for position i along the side
    "w": (lambda i: (0, i), lambda i: (1, i)),
    "e": (lambda i: (N - 1, i), lambda i: (N - 2, i)),
    "n": (lambda i: (i, 0), lambda i: (i, 1)),
    "s": (lambda i: (i, N - 1), lambda i: (i, N - 2)),
}
ACROSS = {"w": ((-1, 0), "e"), "e": ((1, 0), "w"), "n": ((0, -1), "s"), "s": ((0, 1), "n")}


def is_road(names: list, vals) -> bool:
    return bool(vals) and len(vals) > 1 and names[vals[1]].startswith(ROAD)


def load(folder: Path, cell: str):
    h = p.read_header(folder / f"{cell}.lotheader")
    return h, p.read_pack(folder / f"world_{cell}.lotpack", h["lo"], h["hi"])


def edge_bits(folder: Path, cell: str) -> dict:
    """'0'/'1'/'.' strings per side: '.' empty, '1' street, '0' anything else; for the
    edge square (side) and the one inside it (side + 'i')."""
    h, sq = load(folder, cell)
    names = h["names"]

    def flag(xy):
        v = sq.get((xy[0], xy[1], 0))
        if not v or len(v) < 2:
            return "."
        return "1" if is_road(names, v) else "0"
    out = {"cell": cell}
    for side, (edge, inside) in SIDES.items():
        out[side] = "".join(flag(edge(i)) for i in range(N))
        out[side + "i"] = "".join(flag(inside(i)) for i in range(N))
    return out


def plan(bits: dict, edges: dict) -> list:
    """[(x, y, side)] seam squares of this cell to fill, from its own and its
    neighbours' edge bits."""
    x, y = map(int, bits["cell"].split("_"))
    fills = []
    for side, (edge, _inside) in SIDES.items():
        (dx, dy), other = ACROSS[side]
        nb = edges.get(f"{x + dx}_{y + dy}")
        if nb is None:
            continue
        for i in range(N):
            if bits[side][i] != "." or bits[side + "i"][i] != "1":
                continue
            if nb[other][i] == "1" or (nb[other][i] == "." and nb[other + "i"][i] == "1"):
                fills.append((*edge(i), side))
    return fills


def apply(folder: Path, cell: str, fills: list, write: bool, backup: Path | None) -> int:
    h, sq = load(folder, cell)
    version = sq.pop("__version__")
    done = 0
    for x, y, side in fills:
        if sq.get((x, y, 0)) and len(sq[(x, y, 0)]) > 1:
            continue
        ix, iy = SIDES[side][1](x if side in "ns" else y)
        inside = sq.get((ix, iy, 0))
        if not is_road(h["names"], inside):
            continue
        sq[(x, y, 0)] = [OUTDOOR, inside[1]]
        done += 1
    if write and done:
        pack = folder / f"world_{cell}.lotpack"
        backup.mkdir(parents=True, exist_ok=True)
        if not (backup / pack.name).exists():
            shutil.copy2(pack, backup / pack.name)
        p.write_pack(pack, version, h["lo"], h["hi"], sq)
        again = p.read_pack(pack, h["lo"], h["hi"])
        for x, y, _s in fills:
            assert again.get((x, y, 0)) == sq.get((x, y, 0)), (cell, x, y)
    return done


def _edges(job):
    folder, cell = job
    try:
        return edge_bits(Path(folder), cell)
    except (OSError, SystemExit) as e:
        return {"cell": cell, "err": str(e)[:200]}


def _apply(job):
    folder, cell, fills, write, backup = job
    return cell, apply(Path(folder), cell, fills, write, Path(backup) if backup else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("map", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--report", type=Path, help="JSON list of [cell, x, y] filled (or to fill)")
    a = ap.parse_args(argv)
    if a.write == a.check:
        ap.error("pass exactly one of --check / --write")
    if a.write and a.backup is None:
        ap.error("--write needs --backup DIR")
    t0 = time.time()
    cells = sorted(q.stem for q in a.map.glob("*.lotheader"))
    with ProcessPoolExecutor(a.jobs) as ex:
        edges = {}
        bad = 0
        for r in ex.map(_edges, [(str(a.map), c) for c in cells], chunksize=16):
            if "err" in r:
                bad += 1
                print("unreadable", r["cell"], r["err"])
            else:
                edges[r["cell"]] = r
        plans = {c: f for c in edges if (f := plan(edges[c], edges))}
        total = sum(len(f) for f in plans.values())
        print(f"fix_road_seams: {total} seam squares in {len(plans)} of {len(edges)} cells "
              f"({bad} unreadable, {time.time() - t0:.0f}s)")
        if a.report:
            a.report.write_text(json.dumps([[c, x, y] for c, f in sorted(plans.items()) for x, y, _ in f]))
        if a.write and plans:
            jobs = [(str(a.map), c, f, True, str(a.backup)) for c, f in sorted(plans.items())]
            filled = sum(n for _c, n in ex.map(_apply, jobs, chunksize=4))
            print(f"filled {filled} squares in {len(plans)} packs; originals in {a.backup} ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
