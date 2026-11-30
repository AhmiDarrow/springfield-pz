"""Write output/restamp/cave_squares.json: every cave square below ground.

    py -3 -I tools/cave_squares.py                 sgf_ squares at z < 0 (the caves)
    py -3 -I tools/cave_squares.py --all           every z < 0 square that holds a tile
    py -3 -I tools/cave_squares.py --processes 8   read the cells in 8 processes

pentagram.py, add_breaches.py and cave_caverns.py read this file; nothing
else wrote it. It is a list of [x, y, z] world tiles, sorted by (x, y, z), so
the same lots give the same file byte for byte.

Which squares: every square below ground (z < 0) that holds at least one
tile and lies in an sgf_ room (the Underground, the deep leg, the cave legs
and links, later the breaches and caverns). A metro map also has knoxbuild
basements under ordinary houses at z = -1; they are not caves, and with them
in the file every house with a basement would be "next to a cave" for
pentagram.py. --all takes every z < 0 square anyway.

Order in the post pipeline (output/metro/BUILD_PLAN.md section 8): after
add_underground, add_deep_leg and add_cave_links, and before pentagram (which
picks the five houses), add_breaches --write and cave_caverns --write. Run it
again after add_breaches if cave_caverns should grow along the breach
passages too (they are sgf_caveleg rooms at z = -3).

Read-only on the lots; writes only the json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "restamp" / "cave_squares.json"
SIDE = 256
NONE = 0xFFFFFFFF


def cell_squares(folder: str, stem: str, every: bool) -> list[list[int]]:
    """The [x, y, z] world squares below ground in one cell."""
    folder = Path(folder)
    hp = folder / f"{stem}.lotheader"
    data = hp.read_bytes()
    if not every and b"sgf_" not in data:
        return []
    h = p.read_header(hp)
    if h["lo"] >= 0:
        return []
    rooms = h["rooms"]
    cave_rooms = {i for i, r in enumerate(rooms) if r["z"] < 0 and r["name"].startswith("sgf_")}
    if not every and not cave_rooms:
        return []
    # The compiler and the cave tools leave a square's room id empty (0xFFFFFFFF); a room
    # is its header rects, as the game reads it (full post run 2026-11-22: none by id).
    in_cave = {(x + i, y + j, rooms[k]["z"]) for k in cave_rooms
               for x, y, w, hh in rooms[k]["rects"] for i in range(w) for j in range(hh)}
    pack = folder / f"world_{stem}.lotpack"
    if not pack.exists():
        return []
    sq = p.read_pack(pack, h["lo"], h["hi"])
    sq.pop("__version__", None)
    cx, cy = map(int, stem.split("_"))
    out = []
    for (x, y, z), v in sq.items():
        if z >= 0 or not isinstance(v, list) or len(v) < 2:
            continue
        if not every and v[0] not in cave_rooms and (x, y, z) not in in_cave:
            continue
        out.append([cx * SIDE + x, cy * SIDE + y, z])
    return out


def collect(folder: Path, every: bool = False, processes: int = 1) -> list[list[int]]:
    stems = sorted(hp.stem for hp in folder.glob("*.lotheader"))
    pts: list[list[int]] = []
    if processes <= 1 or len(stems) < 64:
        for stem in stems:
            pts.extend(cell_squares(str(folder), stem, every))
    else:
        with ProcessPoolExecutor(processes) as pool:
            for got in pool.map(cell_squares, [str(folder)] * len(stems), stems,
                                [every] * len(stems), chunksize=64):
                pts.extend(got)
    pts.sort()
    return pts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true", help="every z < 0 square, not only sgf_ rooms")
    ap.add_argument("--processes", type=int, default=min(8, os.cpu_count() or 1))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    folder = p.live()
    pts = collect(folder, every=args.all, processes=args.processes)
    if not pts:
        print(f"no squares below ground in {folder}; nothing written", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(pts, separators=(",", ":")))
    os.replace(tmp, args.out)
    levels = sorted({z for _, _, z in pts})
    print(f"{len(pts)} squares below ground (z {levels}) -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
