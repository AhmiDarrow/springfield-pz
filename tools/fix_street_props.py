"""Take street furniture off the carriageway: benches, bins, dumpsters and street lights
standing on a street or drive square are moved to the nearest free sidewalk or verge
square (street lights to the curb, so their arm still reaches over the road), or
removed when there is no sensible spot.

    python tools/fix_street_props.py LOTS [--write] [--jobs N] [--cells A_B,...] [--report FILE]

Why. The KnoxMap renderer and street_life put their props by the kerb, but later passes
narrowed, widened and re-paved streets (narrow_roads, dry_paving, the metro remap), and
props that stood on a verge ended up in the lane: Joe found park benches, trash cans and
street lights out in the streets. This pass is the last word on it, and street_life's
own placement never chooses a road or drive square.

The ground is classed with street_life.Ground (streets, drives, car parks, walks, verges).
A prop is one tile or a connected run of squares holding tiles of the same kind (a bench
or dumpster is two squares); a street light is its pole and the head on the level above.
A move is a translation of the whole prop by up to MOVE squares onto squares that are
natural ground or walk, not a curb, a room, a door's clearance, covered from above, a
cell's edge band, nor holding anything but their floor and ground overlays; a street
light keeps SPACING squares from any other pole. Deterministic (the nearest offset in a
fixed order) and idempotent: a second run finds nothing on the road.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import street_life as sl  # noqa: E402

MOVE = 8
SPACING = 4
CELL = 256

BENCH_TILES = {f"furniture_seating_outdoor_01_{i}" for i in range(0, 64)}
DUMPSTER_TILES = set(sl.DUMPSTER_TILES)
BIN_TILES = {f"trashcontainers_01_{i}" for i in range(0, 64)} - DUMPSTER_TILES
POLES = set(sl.POLES)
HEADS = set(sl.POLE_HEADS)
LANE = 1            # asphalt on or beside a painted line is in a lane (wider would take car-park rows)
SIDEWALK = {f"blends_street_01_{i}" for i in range(48, 56)}   # vanilla's sidewalk blends, not asphalt
# where each kind may not stand: carriageway always; drives too for the small things
KIND_DRIVE = {"bench": True, "bin": True, "streetlight": True, "dumpster": False}


def kind_of(name: str) -> str | None:
    if name in POLES:
        return "streetlight"
    if name in DUMPSTER_TILES:
        return "dumpster"
    if name in BENCH_TILES:
        return "bench"
    if name in BIN_TILES:
        return "bin"
    return None


def offsets(r: int = None) -> list[tuple[int, int]]:
    r = r or MOVE
    out = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if (dx, dy) != (0, 0)]
    out.sort(key=lambda d: (max(abs(d[0]), abs(d[1])), abs(d[0]) + abs(d[1]), d))
    return out


OFFSETS = offsets()


def fix_cell(job: dict) -> dict:
    folder, stem, write = Path(job["lots"]), job["cell"], job["write"]
    sl.load_wall_sides()
    hp, pp = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    h = p.read_header(hp)
    names = h["names"]
    kinds = {i: kind_of(n) for i, n in enumerate(names)}
    kinds = {i: k for i, k in kinds.items() if k}
    stats = {"cell": stem, "moved": Counter(), "removed": Counter()}
    if not kinds:
        return stats
    sq = p.read_pack(pp, h["lo"], h["hi"])
    version = sq.pop("__version__", None)
    ck = tuple(map(int, stem.split("_")))
    G = sl.Ground(h, sq, ck)
    heads = {i for i, n in enumerate(names) if n in HEADS}
    tl = {i for i, n in enumerate(names) if n.startswith("street_trafficlines")}
    asph_id = {i for i, n in enumerate(names) if n.startswith(sl.ASPHALT) and n not in SIDEWALK}
    lines = np.zeros((CELL, CELL), bool)
    asph = np.zeros((CELL, CELL), bool)
    for (x, y, z), v in sq.items():
        if z == 0 and len(v) > 1:
            if v[1] in asph_id:
                asph[y, x] = True
            if any(t in tl for t in v[1:]):
                lines[y, x] = True
    lane_lines = asph & sl.grow(lines, LANE)
    lane = lane_lines | (asph & (G.g == sl.ROAD))
    drive = asph & (G.g == sl.DRIVE)
    # prop squares by kind
    at: dict[tuple[int, int], dict[str, list[int]]] = {}
    for (x, y, z), v in sq.items():
        if z != 0 or len(v) < 2:
            continue
        for t in v[1:]:
            k = kinds.get(t)
            if k:
                at.setdefault((x, y), {}).setdefault(k, []).append(t)
    seen = set()
    groups = []
    for (x, y), ks in sorted(at.items()):
        for k in ks:
            if ((x, y), k) in seen:
                continue
            comp, stack = [], [(x, y)]
            seen.add(((x, y), k))
            while stack:
                a = stack.pop()
                comp.append(a)
                if k in ("streetlight", "bin"):
                    continue          # one square each
                for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    b = (a[0] + d[0], a[1] + d[1])
                    if k in at.get(b, {}) and (b, k) not in seen:
                        seen.add((b, k))
                        stack.append(b)
            in_lane = lane_lines if k == "dumpster" else lane   # dumpsters belong in alleys
            if any(in_lane[b[1], b[0]] or (KIND_DRIVE[k] and drive[b[1], b[0]]) for b in comp):
                groups.append((k, sorted(comp)))
    if not groups:
        return stats
    poles = {b for b, ks in at.items() if "streetlight" in ks}
    taken = set()
    near_road = sl.grow(G.g == sl.ROAD, 1)
    curb = (G.fl & sl.CURB) > 0
    # the walk behind a curb is sometimes paved with asphalt blends: off the lane, not a drive, beside a curb
    kerbwalk = asph & ~lane & ~drive & ~curb & sl.grow(curb, 1) & (G.g != sl.ROAD) & (G.g != sl.ROOM)
    curbside = (sl.grow(curb, 1) | (sl.grow(asph, 1) & ~asph)) & ~curb

    def reason(x, y, k, own):
        if not (sl.EDGE <= x < CELL - sl.EDGE and sl.EDGE <= y < CELL - sl.EDGE):
            return "edge"
        if (x, y) in taken:
            return "taken"
        if (asph[y, x] and not kerbwalk[y, x]) or lane[y, x]:
            return "asphalt"
        if G.g[y, x] in (sl.ROOM, sl.WATER, sl.NOSQ, sl.FLOOR) and not kerbwalk[y, x]:
            return "room/water/none"
        f = int(G.fl[y, x])
        for nm_, bit in (("curb", sl.CURB), ("door", sl.DOORZ | sl.DOOR), ("cover", sl.COVER), ("tree", sl.TREE), ("wall", sl.WALLED)):
            if f & bit:
                return nm_
        if f & sl.BUSY and (x, y) not in own:
            return "busy"
        if k == "streetlight":
            if not curbside[y, x]:
                return "not-curb"
            if sq.get((x, y, 1)) and len(sq[(x, y, 1)]) > 1:
                return "above"
            if any(abs(px - x) <= SPACING and abs(py - y) <= SPACING for px, py in poles if (px, py) not in own):
                return "pole-near"
        return "ok"

    def free(x, y, k, own):
        if not (sl.EDGE <= x < CELL - sl.EDGE and sl.EDGE <= y < CELL - sl.EDGE):
            return False
        if (x, y) in taken:
            return False
        if (asph[y, x] and not kerbwalk[y, x]) or lane[y, x] or (G.g[y, x] in (sl.ROOM, sl.WATER, sl.NOSQ, sl.FLOOR) and not kerbwalk[y, x]):
            return False
        f = int(G.fl[y, x])
        if f & (sl.CURB | sl.DOORZ | sl.DOOR | sl.COVER | sl.TREE | sl.WALLED):
            return False
        if f & sl.BUSY and (x, y) not in own:
            return False
        if k == "streetlight":
            if not curbside[y, x]:
                return False      # a street light stands at the curb, never back on the walk
            if sq.get((x, y, 1)) and len(sq[(x, y, 1)]) > 1:
                return False
            if any(abs(px - x) <= SPACING and abs(py - y) <= SPACING for px, py in poles if (px, py) not in own):
                return False
        return True

    for k, comp in groups:
        own = set(comp)
        cands = OFFSETS
        if k == "streetlight":   # at the curb: next to the road first
            cands = sorted(OFFSETS, key=lambda d: (not near_road[comp[0][1] + d[1], comp[0][0] + d[0]]
                                                   if 0 <= comp[0][0] + d[0] < CELL and 0 <= comp[0][1] + d[1] < CELL else True,
                                                   max(abs(d[0]), abs(d[1]))))
        dest = None
        for dx, dy in cands:
            if all(free(x + dx, y + dy, k, own) for x, y in comp):
                dest = (dx, dy)
                break
        moved_tiles = {}
        for x, y in comp:
            v = sq[(x, y, 0)]
            mine = [t for t in v[1:] if kinds.get(t) == k]
            sq[(x, y, 0)] = [v[0]] + [t for t in v[1:] if kinds.get(t) != k]
            moved_tiles[(x, y, 0)] = mine
            if k == "streetlight":
                up = sq.get((x, y, 1))
                if up and len(up) > 1:
                    hs = [t for t in up[1:] if t in heads]
                    sq[(x, y, 1)] = [up[0]] + [t for t in up[1:] if t not in heads]
                    if hs:
                        moved_tiles[(x, y, 1)] = hs
        if dest is None:
            stats["removed"][k] += 1
            if job.get("debug"):
                why = Counter()
                for dx, dy in offsets(8):
                    for x, y in comp:
                        why[reason(x + dx, y + dy, k, own)] += 1
                stats.setdefault("gone", []).append((k, ck[0] * CELL + comp[0][0], ck[1] * CELL + comp[0][1], dict(why)))
            continue
        dx, dy = dest
        for (x, y, z), ts in moved_tiles.items():
            key = (x + dx, y + dy, z)
            v = sq.get(key)
            if not v or len(v) < 2:
                v = [v[0] if v else sl.NONE]
                if z > 0:
                    v = [sl.NONE]
            sq[key] = list(v) + ts
            taken.add((x + dx, y + dy))
        if k == "streetlight":
            poles -= own
            poles.add((comp[0][0] + dx, comp[0][1] + dy))
        stats["moved"][k] += 1
    if write:
        if h["lo"] > 0 or h["hi"] < 1:
            pass
        p.write_pack(pp, version, h["lo"], h["hi"], sq)
    return stats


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
    moved, removed, cells, rep = Counter(), Counter(), 0, []
    with ProcessPoolExecutor(a.jobs) as ex:
        for st in ex.map(fix_cell, jobs, chunksize=16):
            if st["moved"] or st["removed"]:
                cells += 1
                moved.update(st["moved"])
                removed.update(st["removed"])
                rep.append({"cell": st["cell"], "moved": dict(st["moved"]), "removed": dict(st["removed"])})
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=0))
    print(f"fix_street_props: {cells} cells {'written' if a.write else 'to change'}; moved {dict(moved)}; removed {dict(removed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
