"""Give every square at most one room: trim rooms that overlap another room.

    py -3 -I tools/trim_room_overlaps.py              trim in SPRINGFIELD_LOTS (backups first), check each cell

tools/polish_house_lots.py stamped sheds and garages into yards, some over a
neighbouring house's room rectangles; the game then logs "duplicate
RoomDef.metaID" where two rooms start on one square. For each square two
rooms of one cell claim, the room the pack marks the square with keeps it
(its tiles stand there); without a mark, the earlier room keeps it. The other
room's rectangles are recomputed without the square; a room left with none is
removed (rooms after it renumbered, an empty building dropped). Only room data
changes: every cell is checked to hold the same tiles, then read back.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_rooms as ar  # noqa: E402
import drop_ghost_rooms as dg  # noqa: E402
import map_sense as ms  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NONE = 0xFFFFFFFF


def trim_cell(args):
    folder, cx, cy, backup = args
    hn, pn = f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"
    h = p.read_header(folder / hn)
    claims = defaultdict(list)
    for ri, r in enumerate(h["rooms"]):
        for x, y in p.cells_of(r["rects"]):
            claims[(x, y, r["z"])].append(ri)
    disputed = {k: v for k, v in claims.items() if len(v) > 1}
    if not disputed:
        return None
    sq = p.read_pack(folder / pn, h["lo"], h["hi"])
    version = sq.pop("__version__")
    tiles_before = {k: v[1:] for k, v in sq.items() if v}
    lose = defaultdict(set)
    for key, rooms in disputed.items():
        v = sq.get(key)
        keeper = v[0] if v and v[0] in rooms else min(rooms)
        for ri in rooms:
            if ri != keeper:
                lose[ri].add(key[:2])
    emptied = set()
    for ri, squares in lose.items():
        r = h["rooms"][ri]
        rest = p.cells_of(r["rects"]) - squares
        if rest:
            r["rects"] = ms.rects_from(rest)
        else:
            emptied.add(ri)
        for x, y in squares:
            v = sq.get((x, y, r["z"]))
            if v and v[0] == ri:
                v[0] = NONE
    stats = {"squares": len(disputed), "rooms_trimmed": len(lose) - len(emptied), "rooms_removed": len(emptied)}
    if emptied:
        stats.update({k: v for k, v in dg.drop(h, sq, emptied).items() if k == "buildings_dropped"})
    if {k: v[1:] for k, v in sq.items() if v} != tiles_before:
        return (cx, cy, "tiles changed", stats)
    left = Counter()
    for ri, r in enumerate(h["rooms"]):
        for x, y in p.cells_of(r["rects"]):
            left[(x, y, r["z"])] += 1
    if any(n > 1 for n in left.values()):
        return (cx, cy, "overlap left", stats)
    if backup:
        backup.mkdir(parents=True, exist_ok=True)
        for name in (hn, pn):
            if not (backup / name).exists():
                shutil.copy2(folder / name, backup / name)
    p.save_bytes(folder / hn, p.write_header(h))
    p.write_pack(folder / pn, version, h["lo"], h["hi"], sq)
    bad = rl.verify_cell(folder, cx, cy)
    return (cx, cy, "; ".join(bad) if bad else "ok", stats)


def main() -> int:
    if ar.am_running():
        raise SystemExit("ProjectZomboid64 is running and the target is the installed map; refusing")
    backup = ROOT / "output" / "lot_backups" / f"overlaps_{time.strftime('%Y%m%d-%H%M%S')}"
    cells = [tuple(map(int, hp.stem.split("_"))) for hp in sorted(p.LIVE.glob("*.lotheader"))]
    import os
    with Pool(int(os.environ.get("SPRINGFIELD_PROCS", "6"))) as pool:   # post_metro sets 4
        results = [r for r in pool.imap_unordered(trim_cell, [(p.LIVE, cx, cy, backup) for cx, cy in cells],
                                                  chunksize=16) if r]
    totals = Counter()
    for *_, s in results:
        totals.update(s)
    problems = {f"{a}_{b}": s for a, b, s, _ in results if s != "ok"}
    print(json.dumps({"target": str(p.LIVE), "cells": len(results), **dict(totals), "problems": problems}))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
