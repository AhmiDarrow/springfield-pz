"""Take down the free-standing sliver buildings: KnoxMap turned thin OpenStreetMap shapes
(a covered walkway, a fence line traced as a building, a row-house strip clipped to two
squares) into whole buildings two or three squares wide and a dozen to a hundred long,
with walls, a roof, rooms and loot. No vanilla building is shaped like that.

A building goes when its lowest level above ground is a sliver (at most 3 squares across,
12 or more long, tools/building_sanity.py's rule) and no other building (in this cell or
the next) comes within a square of it: a sliver against another building is that
building's passage and is left to tools/rebuild_big_buildings.py. Springfield's own dug
levels (sgf_ rooms) are never touched; a sliver's own basement goes with it (its stairs
would lead nowhere).

What goes: every tile on the building's squares on every level above ground, the walls
it stood on its east and south neighbours, the roof over it, its rooms (renumbered as
tools/drop_ghost_rooms.py does). The ground floor's squares get the grass around them.

    python tools/demolish_slivers.py MAP                    list them (exit 1 if any)
    python tools/demolish_slivers.py MAP --write --backup DIR [--jobs 6]
"""
from __future__ import annotations

import argparse
import collections
import json
import shutil
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import rebuild_big_buildings as r  # noqa: E402

CELL = 256
NONE = 0xFFFFFFFF
OUTBUILDINGS = {"shed", "barn", "garage", "farmstorage", "garagestorage", "emptyoutside"}


def is_sliver(F: set) -> bool:
    xs = [x for x, _ in F]
    ys = [y for _, y in F]
    w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    return len(F) >= 24 and min(w, h) <= 3 and max(w, h) >= 12


def footprints(header) -> dict:
    """{building: {z: squares}}"""
    rooms = header["rooms"]
    out = collections.defaultdict(lambda: collections.defaultdict(set))
    for b, ids in enumerate(header["buildings"]):
        for i in ids:
            if i < len(rooms):
                out[b][rooms[i]["z"]] |= r.cells_of(rooms[i]["rects"])
    return out


def others_near(folder: Path, ox, oy, b, F: set, z: int, own_fp: dict) -> bool:
    """Another building's room square within one square of F at level z (this cell or a neighbour)."""
    ring = {(x + i, y + j) for x, y in F for i in (-1, 0, 1) for j in (-1, 0, 1)}
    for bb, fp in own_fp.items():
        if bb != b and fp.get(z, set()) & ring:
            return True
    off = {(x // CELL, y // CELL) for x, y in ring if not (0 <= x < CELL and 0 <= y < CELL)}
    for dx, dy in off:
        hp = folder / f"{ox + dx}_{oy + dy}.lotheader"
        if not hp.is_file():
            continue
        fp = footprints(p.read_header(hp))
        local = {(x - dx * CELL, y - dy * CELL) for x, y in ring}
        for _bb, f in fp.items():
            if f.get(z, set()) & local:
                return True
    return False


def find(job):
    folder, stem = job
    folder = Path(folder)
    h = p.read_header(folder / f"{stem}.lotheader")
    ox, oy = (int(v) for v in stem.split("_"))
    rooms = h["rooms"]
    fp = footprints(h)
    out = []
    for b, levels in fp.items():
        names = {rooms[i]["name"] for i in h["buildings"][b] if i < len(rooms)}
        if any(n.startswith("sgf_") for n in names):
            continue
        up = sorted(z for z in levels if z >= 0)
        if not up:
            continue
        z0 = up[0]
        F = levels[z0]
        if not is_sliver(F) or others_near(folder, ox, oy, b, F, z0, fp):
            continue
        xs = [x for x, _ in F]
        ys = [y for _, y in F]
        if names <= OUTBUILDINGS and max(max(xs) - min(xs), max(ys) - min(ys)) + 1 <= 20:
            continue                     # a lean-to shed or a loafing shed: narrow is what they are
        out.append(dict(cell=stem, building=b, x=ox * CELL + min(xs), y=oy * CELL + min(ys),
                        w=max(xs) - min(xs) + 1, h=max(ys) - min(ys) + 1, levels=up,
                        basement=any(z < 0 for z in levels), rooms=sorted(names)))
    return stem, out


def rooms_z(h, i):
    return h["rooms"][i]["z"] if i < len(h["rooms"]) else -99


def demolish(job):
    folder, stem, found, backup = job
    import drop_ghost_rooms as dg
    import restamp_lots as rl
    folder = Path(folder)
    hp, pp = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    h = p.read_header(hp)
    sq = p.read_pack(pp, h["lo"], h["hi"])
    version = sq.pop("__version__")
    props = r.tile_props()
    names = h["names"]
    fp = footprints(h)
    grass = collections.Counter(v[1] for (x, y, z), v in sq.items()
                                if z == 0 and v and len(v) == 2 and v[0] == NONE
                                and names[v[1]].startswith("blends_natural_01"))
    if not grass:
        if "blends_natural_01_21" not in names:
            names.append("blends_natural_01_21")
        grass[names.index("blends_natural_01_21")] = 1
    ground = grass.most_common(1)[0][0]
    gone_rooms = set()
    for f in found:
        b = f["building"]
        gone_rooms |= {i for i in h["buildings"][b] if i < len(h["rooms"])}
        for z, F in fp[b].items():
            if z < 0:
                for x, y in F:
                    if (x, y, z) in sq:
                        sq[(x, y, z)] = []
        allF = set()
        for z in f["levels"]:
            allF |= fp[b][z]
        ring = {(x + 1, y) for x, y in allF} | {(x, y + 1) for x, y in allF} | {(x + 1, y + 1) for x, y in allF}
        ring -= allF
        for x, y in allF:
            for z in range(0, h["hi"] + 1):
                if z == 0:
                    if (x, y, 0) in sq:
                        sq[(x, y, 0)] = [NONE, ground]
                elif (x, y, z) in sq:
                    sq[(x, y, z)] = []
        for x, y in ring:
            if not (0 <= x < CELL and 0 <= y < CELL):
                continue
            for z in range(0, h["hi"] + 1):
                v = sq.get((x, y, z))
                if not v:
                    continue
                if z >= 1 and v[0] == NONE:
                    sq[(x, y, z)] = []                      # the roof's and the walls' edge squares
                    continue
                keep = [t for t in v[1:] if not r.edges_of(names[t], props)]
                if len(keep) != len(v) - 1:
                    sq[(x, y, z)] = [v[0]] + keep if keep else ([v[0], ground] if z == 0 else [])
    if backup:
        bdir = Path(backup)
        bdir.mkdir(parents=True, exist_ok=True)
        for src in (hp, pp):
            if not (bdir / src.name).exists():
                shutil.copy2(src, bdir / src.name)
    dg.drop(h, sq, gone_rooms)
    p.save_bytes(hp, p.write_header(h))
    p.write_pack(pp, version, h["lo"], h["hi"], sq)
    bad = rl.verify_cell(folder, *(int(v) for v in stem.split("_")))
    return stem, len(found), len(gone_rooms), bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("map", type=Path)
    ap.add_argument("--cells", default="")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args(argv)
    if a.write and not a.backup:
        print("demolish_slivers: --write needs --backup DIR")
        return 2
    stems = sorted(f.stem for f in a.map.glob("*.lotheader"))
    if a.cells:
        want = set(a.cells.split(","))
        stems = [s for s in stems if s in want]
    found = {}
    with Pool(a.jobs) as pool:
        for stem, out in pool.imap_unordered(find, [(str(a.map), s) for s in stems], chunksize=16):
            if out:
                found[stem] = out
    allf = [f for v in found.values() for f in v]
    if a.json:
        a.json.write_text(json.dumps(allf, indent=1), encoding="utf-8")
    print(f"demolish_slivers: {len(allf)} free-standing sliver buildings in {len(found)} cells "
          f"({sum(1 for f in allf if len(f['levels']) > 1)} of several storeys, "
          f"{sum(1 for f in allf if f['basement'])} with a basement)")
    if not a.write:
        return 1 if allf else 0
    bad = 0
    with Pool(a.jobs) as pool:
        jobs = [(str(a.map), s, v, str(a.backup)) for s, v in sorted(found.items())]
        for stem, n, nr, problems in pool.imap_unordered(demolish, jobs):
            if problems:
                bad += 1
                print(f"  {stem}: {'; '.join(problems)}")
    print(f"demolish_slivers: written; {bad} cells with problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
