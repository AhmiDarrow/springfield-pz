"""Remove home rooms that have no building under them (ghost rooms).

    py -3 -I tools/drop_ghost_rooms.py --plan            find them, write output/fix/ghost_plan.json
    py -3 -I tools/drop_ghost_rooms.py --apply           write into a copy (output/restamp/lots) and check it
    py -3 -I tools/drop_ghost_rooms.py --apply --live    write into the Workshop map (backups first)

When the house restamp replaced a house it kept some of the old house's room
records: a living room, kitchen or bedroom lying over bare lawn, or floating
where an upper floor was. In game that lawn counts as indoors. Vanilla has
1.5 such home rooms per 1,000 rooms; Springfield had 13.4 (32,955).

A room is a ghost when its name is a home room's (living room, bedroom,
kitchen, bathroom, hall, dining room, closet, laundry, office, den), fewer
than a third of ALL its squares carry an indoor floor, and none of its
squares carries a wall, door or window. Every square counts, including those
its rectangles reach into neighbouring cells. Garages, carports and
"emptyoutside" rooms are never ghosts: vanilla lays those on open ground.

Removing one only edits room data: its record goes, the rooms after it are
renumbered, its squares lose their room number, and a building left with no
rooms goes too. No tile changes. Every written cell is read back and checked.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_rooms as ar  # noqa: E402
import audit_map as am  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "output" / "fix" / "ghost_plan.json"
NONE = 0xFFFFFFFF
HOME = {"bedroom", "kidsbedroom", "livingroom", "kitchen", "bathroom", "hall", "diningroom", "closet",
        "laundry", "office", "den",
        # sheds tools/polish_house_lots.py added to yards: 6,168 over bare lawn, none in vanilla
        "shed"}


def plan_cell(args):
    folder, cx, cy = args
    am.kind_of("walls_exterior_house_01_0")
    W = ar.Window(folder, cx, cy)
    if (cx, cy) not in W.cells:
        return None
    h, _sq = W.cells[(cx, cy)]
    ghosts = []
    for ri, r in enumerate(h["rooms"]):
        if r["z"] < 0 or r["name"] not in HOME:
            continue
        squares = [(cx * 256 + x, cy * 256 + y) for x, y in p.cells_of(r["rects"])]
        if not squares:
            continue
        indoor = ghost_test([W.tiles(X, Y, r["z"]) for X, Y in squares])
        if indoor is not None:
            ghosts.append({"room": ri, "name": r["name"], "z": r["z"], "squares": len(squares), "indoor": indoor})
    return {"cell": [cx, cy], "ghosts": ghosts}


def ghost_test(stacks: list) -> int | None:
    """A home room's squares' tile stacks: its indoor-floor count if it is a ghost (under a
    third indoor floor, no wall, door or window on any square), else None. Shared with the
    library cutters (vanilla_houses.py), which leave out a design that holds one."""
    indoor = walls = 0
    for ts in stacks:
        if ts and ar.indoor_floor(ts[0]):
            indoor += 1
        if any(am.kind_of(t) == "wall" for t in ts):
            walls += 1
    return indoor if indoor < len(stacks) / 3 and walls == 0 else None


def drop(h, sq, gone: set[int]) -> dict:
    """Remove rooms `gone` from one cell's header and pack, renumbering the rest."""
    remap, nxt = {}, 0
    for i in range(len(h["rooms"])):
        if i not in gone:
            remap[i] = nxt
            nxt += 1
    cleared = 0
    for key, v in sq.items():
        if v and v[0] != NONE:
            if v[0] in gone:
                v[0] = NONE
                cleared += 1
            else:
                v[0] = remap[v[0]]
    h["rooms"] = [r for i, r in enumerate(h["rooms"]) if i not in gone]
    before = len(h["buildings"])
    h["buildings"] = [ids for ids in ([remap[i] for i in b if i not in gone] for b in h["buildings"]) if ids]
    return {"rooms": len(gone), "squares_unmarked": cleared, "buildings_dropped": before - len(h["buildings"])}


def apply_cell(args):
    folder, cx, cy, rooms, backup = args
    hn, pn = f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"
    h = p.read_header(folder / hn)
    sq = p.read_pack(folder / pn, h["lo"], h["hi"])
    version = sq.pop("__version__")
    names_before = [(r["name"], r["z"], r["rects"]) for i, r in enumerate(h["rooms"]) if i not in set(rooms)]
    tiles_before = {k: v[1:] for k, v in sq.items() if v}
    stats = drop(h, sq, set(rooms))
    # Nothing but room data may change: the kept rooms in order, and every tile.
    if [(r["name"], r["z"], r["rects"]) for r in h["rooms"]] != names_before:
        return (cx, cy, "kept rooms changed", stats)
    if {k: v[1:] for k, v in sq.items() if v} != tiles_before:
        return (cx, cy, "tiles changed", stats)
    if backup:
        backup.mkdir(parents=True, exist_ok=True)
        for name in (hn, pn):
            if not (backup / name).exists():
                shutil.copy2(folder / name, backup / name)
    p.save_bytes(folder / hn, p.write_header(h))
    p.write_pack(folder / pn, version, h["lo"], h["hi"], sq)
    bad = rl.verify_cell(folder, cx, cy)
    return (cx, cy, "; ".join(bad) if bad else "ok", stats)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="--plan, and exit 1 if there is any ghost room (a gate: the build made one)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args(argv)
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    if args.plan or args.check:
        am.known_sprites()
        cells = [tuple(map(int, hp.stem.split("_"))) for hp in sorted(p.LIVE.glob("*.lotheader"))]
        t0 = time.time()
        with Pool(args.processes) as pool:
            res = [r for r in pool.imap_unordered(plan_cell, [(p.LIVE, cx, cy) for cx, cy in cells], chunksize=8)
                   if r and r["ghosts"]]
        ghosts = [g for r in res for g in r["ghosts"]]
        PLAN.write_text(json.dumps({"cells": res}), encoding="utf-8")
        print(f"{len(ghosts)} ghost rooms in {len(res)} cells, {sum(g['squares'] for g in ghosts)} squares, "
              f"{time.time() - t0:.0f} s; {dict(Counter(g['name'] for g in ghosts).most_common(8))}; "
              f"levels {dict(Counter(g['z'] for g in ghosts))}")
        if args.check and ghosts:
            return 1
    elif args.apply:
        data = json.loads(PLAN.read_text(encoding="utf-8"))
        if args.live:
            if ar.am_running():
                raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
            dest, backup = p.LIVE, ROOT / "output" / "lot_backups" / f"ghosts_{time.strftime('%Y%m%d-%H%M%S')}"
        else:
            dest, backup = rl.COPY, None
            dest.mkdir(parents=True, exist_ok=True)
            for c in data["cells"]:
                for name in (f"{c['cell'][0]}_{c['cell'][1]}.lotheader", f"world_{c['cell'][0]}_{c['cell'][1]}.lotpack"):
                    shutil.copy2(p.LIVE / name, dest / name)
        work = [(dest, c["cell"][0], c["cell"][1], [g["room"] for g in c["ghosts"]], backup) for c in data["cells"]]
        with Pool(args.processes) as pool:
            results = list(pool.imap_unordered(apply_cell, work, chunksize=4))
        totals = Counter()
        for *_, s in results:
            totals.update(s)
        problems = {f"{a}_{b}": s for a, b, s, _ in results if s != "ok"}
        print(json.dumps({"dest": str(dest), "backup": str(backup) if backup else None, "cells": len(results),
                          **dict(totals), "problems": problems}))
        return 1 if problems else 0
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
