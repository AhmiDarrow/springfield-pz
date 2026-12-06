"""Cap the densest buildings' containers at a vanilla-like density, keeping what makes each room.

    python tools/cap_containers.py LOTS [--write] [--jobs N] [--cells A_B,...] [--report FILE]

Measured 2026-12-05 (docs/OPTIMIZATION_20261205.md): our buildings hold 8.62 containers per 100
room squares, vanilla's 7.17; levels over 20 per 100 hold a fifth of all ours (vanilla: under a
tenth). Every container is a loot roll when its chunk first loads and a record in the save. Joe
approved capping the densest (2026-12-05).

A level is one building's rooms on one level (z >= 0; nothing underground is touched: the bunker,
armory, labs and caves chain stays as it is), at least MIN_SQUARES squares, wholly inside its cell.
A level over CAP containers per 100 squares loses its excess, taken in this order and by a hash of
the square: boxes and crates, then shelves and overhead cabinets, then counters, desks, filing
cabinets and side tables, then wardrobes, dressers, clothing racks, lockers and bins. A room
always keeps KEEP[type] of each type it had (its last counters, shelves, a wardrobe ...), and
nothing that defines a room is ever taken: fridges, freezers, stoves, ovens, microwaves, sinks
and dishwashers, washers and dryers, medicine cabinets, tills, display cases, vending machines,
military crates and lockers, tool cabinets, and a bedroom's wardrobes, dressers and side tables. Multi-square furniture (SpriteGridPos) is left whole.
Idempotent: a capped level is at or under the cap (or out of things it may take), so a rerun
takes nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import rebuild_big_buildings as r  # noqa: E402
import street_life as sl  # noqa: E402

CELL = 256
CAP = 12.0               # containers per 100 room squares
MIN_SQUARES = 200
ORDER = [("crate", "cardboardbox", "smallbox", "smallcrate"),
         ("shelves", "metal_shelves", "overhead", "shelvesmag"),
         ("counter", "desk", "filingcabinet", "sidetable"),
         ("wardrobe", "dresser", "clothingrack", "locker", "bin")]
RANK = {t: i for i, ts in enumerate(ORDER) for t in ts}
KEEP = {"counter": 4, "overhead": 2, "shelves": 2, "metal_shelves": 2, "shelvesmag": 1, "desk": 1,
        "filingcabinet": 1, "sidetable": 1, "wardrobe": 1, "dresser": 1, "clothingrack": 2, "locker": 2,
        "bin": 1, "crate": 1, "cardboardbox": 1, "smallbox": 1, "smallcrate": 1}
SALT = sl.salt_of("cap_containers")
BED_FURNITURE = {"wardrobe", "dresser", "sidetable"}    # a bedroom keeps all of its own
_KIND = None


def kinds() -> dict:
    global _KIND
    if _KIND is None:
        _KIND = {}
        for n, q in r.tile_props().items():
            if "container" in q:
                _KIND[n] = (q["container"], "SpriteGridPos" in q)
    return _KIND


def fix_cell(job: dict) -> dict:
    folder, stem, write = Path(job["lots"]), job["cell"], job["write"]
    hp, pp = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    h = p.read_header(hp)
    names = h["names"]
    K = kinds()
    ids = {i: K[n] for i, n in enumerate(names) if n in K}
    st = {"cell": stem, "levels": 0, "before": 0, "after": 0, "removed": Counter()}
    if not ids:
        return st
    rooms = h["rooms"]
    levels = []
    for b, rids in enumerate(h["buildings"]):
        byz = defaultdict(list)
        for i in rids:
            if i < len(rooms) and rooms[i]["z"] >= 0:
                byz[rooms[i]["z"]].append(i)
        for z, rs in byz.items():
            sqs = {}
            inside = True
            for i in rs:
                for xy in r.cells_of(rooms[i]["rects"]):
                    if not (0 <= xy[0] < CELL and 0 <= xy[1] < CELL):
                        inside = False
                    sqs[xy] = i
            if inside and len(sqs) >= MIN_SQUARES:
                levels.append((b, z, sqs))
    if not levels:
        return st
    sq = p.read_pack(pp, h["lo"], h["hi"])
    version = sq.pop("__version__", None)
    gx, gy = (int(v) * CELL for v in stem.split("_"))
    changed = False
    for b, z, sqs in levels:
        cont = []
        for (x, y), room in sqs.items():
            v = sq.get((x, y, z))
            if not v:
                continue
            for k, t in enumerate(v[1:]):
                if t in ids:
                    cont.append((x, y, t, room))
        n0 = len(cont)
        limit = int(CAP * len(sqs) / 100)
        if n0 <= limit:
            continue
        have = Counter((room, ids[t][0]) for x, y, t, room in cont)
        cands = [c for c in cont if ids[c[2]][0] in RANK and not ids[c[2]][1]
                 and not (ids[c[2]][0] in BED_FURNITURE and "bedroom" in rooms[c[3]].get("name", ""))]
        cands.sort(key=lambda c: (RANK[ids[c[2]][0]], sl.mix(gx + c[0], gy + c[1], z, c[2], SALT)))
        need = n0 - limit
        gone = 0
        for x, y, t, room in cands:
            if gone >= need:
                break
            typ = ids[t][0]
            if have[(room, typ)] <= KEEP.get(typ, 1):
                continue
            v = sq[(x, y, z)]
            k = v.index(t, 1)
            sq[(x, y, z)] = v[:k] + v[k + 1:]
            have[(room, typ)] -= 1
            st["removed"][typ] += 1
            gone += 1
        if gone:
            changed = True
            st["levels"] += 1
        st["before"] += n0
        st["after"] += n0 - gone
    if write and changed:
        p.write_pack(pp, version, h["lo"], h["hi"], sq)
    st["changed"] = changed
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lots")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cells")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    lots = Path(a.lots)
    stems = a.cells.split(",") if a.cells else sorted(f.stem for f in lots.glob("*.lotheader"))
    jobs = [{"lots": str(lots), "cell": s, "write": a.write} for s in stems if (lots / f"world_{s}.lotpack").exists()]
    removed, tot, rep = Counter(), Counter(), []
    with ProcessPoolExecutor(a.jobs) as ex:
        for s in ex.map(fix_cell, jobs, chunksize=16):
            if s.get("changed"):
                tot["cells"] += 1
                rep.append({"cell": s["cell"], "levels": s["levels"], "removed": dict(s["removed"])})
            tot["levels"] += s["levels"]
            removed.update(s["removed"])
    if a.report:
        Path(a.report).write_text(json.dumps(rep))
    print(f"cap_containers: {tot['cells']} cells {'written' if a.write else 'to change'}, {tot['levels']} levels over {CAP:g} per 100 "
          f"squares capped; removed {sum(removed.values())}: {dict(removed.most_common())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
