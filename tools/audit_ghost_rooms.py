"""Rooms with no building under them: room records over lawn, street or nothing.

    py -3 -I tools/audit_ghost_rooms.py [--lots DIR] [--cells X_Y ...]

A room is a ghost when fewer than a third of its squares (inside its own
cell) carry an indoor floor and none of them carries a wall, door or window.
In game the lawn under a ghost room counts as indoors: zombies spawn there as
in a building, rain and light treat it as a room. Writes
output/audit/ghost_rooms.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_rooms as ar  # noqa: E402
import audit_map as am  # noqa: E402
import polish_house_lots as p  # noqa: E402
import lots_target  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "output" / "audit"


def scan(args):
    folder, cx, cy = args
    c = am.load(folder, cx, cy)
    if not c:
        return None
    am.kind_of("walls_exterior_house_01_0")
    h, sq = c
    names = h["names"]
    ghosts = []
    for ri, r in enumerate(h["rooms"]):
        if r["z"] < 0:
            continue
        cells = [(x, y) for x, y in p.cells_of(r["rects"]) if 0 <= x < 256 and 0 <= y < 256]
        if not cells:
            continue
        indoor = walls = 0
        for x, y in cells:
            v = sq.get((x, y, r["z"]))
            ts = [names[i] for i in v[1:] if i < len(names)] if v else []
            if ts and ar.indoor_floor(ts[0]):
                indoor += 1
            if any(am.kind_of(t) == "wall" for t in ts):
                walls += 1
        if indoor < len(cells) / 3 and walls == 0:
            ghosts.append({"room": ri, "name": r["name"], "z": r["z"], "squares": len(cells),
                           "indoor": indoor, "x": cx * 256 + cells[0][0], "y": cy * 256 + cells[0][1]})
    return {"cell": [cx, cy], "rooms": len(h["rooms"]), "ghosts": ghosts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="default: SPRINGFIELD_LOTS")
    ap.add_argument("--cells", nargs="+")
    ap.add_argument("--out", default="ghost_rooms.json")
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()
    cells = ([tuple(map(int, c.split("_"))) for c in args.cells] if args.cells else
             [tuple(map(int, hp.stem.split("_"))) for hp in sorted(args.lots.glob("*.lotheader"))])
    with Pool(6) as pool:
        res = [r for r in pool.imap_unordered(scan, [(args.lots, cx, cy) for cx, cy in cells], chunksize=8) if r]
    ghosts = [g for r in res for g in r["ghosts"]]
    rooms = sum(r["rooms"] for r in res)
    out = {"cells": len(res), "rooms": rooms, "ghost_rooms": len(ghosts),
           "ghost_squares": sum(g["squares"] for g in ghosts),
           "by_name": dict(Counter(g["name"] for g in ghosts).most_common(15)),
           "by_level": dict(Counter(g["z"] for g in ghosts)), "ghosts": ghosts}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / args.out).write_text(json.dumps(out), encoding="utf-8")
    print({k: v for k, v in out.items() if k != "ghosts"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
