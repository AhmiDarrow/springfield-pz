"""Clear roomless building pieces, floating roofs and KnoxMap's credit lettering.

    py -3 -I tools/clear_orphans.py --plan             read output/audit/audit.json, write output/fix/clear_plan.json
    py -3 -I tools/clear_orphans.py --apply            write the plan into a copy (output/restamp/lots)
    py -3 -I tools/clear_orphans.py --apply --live     write it into the Workshop map (backups first)

Run tools/audit_map.py first; its groups are the work list.

What goes (every flagged group, beside a building or not):
  shell, fragment   walls, doors, windows, roofs, furniture and indoor floors
                    on and round the group, and the roofs above it; on the
                    ground the floor becomes the cell's own lawn. Indoor floor
                    joined to the cleared squares goes with it, so no bare slab
                    is left. Trees, fences, streets, sidewalks and curbs stay.
  roof              a roof patch with nothing built under it
  credit            the asphalt letters, back to lawn

What stays:
  - any square in a room, and any square within one tile of a room on the
    same level or within one tile of a room one or two levels down (a real
    building's own east and south walls, and its roof)
  - an upper-floor group standing on rooms: that is a real building's upper
    storey, and taking it off would leave its roof in the air
  - anything below ground (caves, bunker, basements)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_rooms as ar  # noqa: E402
import audit_map as am  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "output" / "audit" / "audit.json"
PLAN = ROOT / "output" / "fix" / "clear_plan.json"
KEEP = ("vegetation_", "e_", "jumbo_tree", "fencing_", "street_", "lighting_outdoor", "blends_grassoverlays",
        "location_community_park", "furniture_seating_outdoor", "d_streetcracks", "overlay_blood",
        # Springfield's own sheets: landmark signs, posters, mall signs, the Square
        "signs_sgf", "props_sgf", "mallsigns_sgf", "square_sgf",
        # rail lines, sewers, quarry and cave rock: never part of a house
        "industry_", "location_sewer")
NONE = 0xFFFFFFFF
SLAB = 2000      # most indoor floor squares cleared with one group
# A roomless area this big is a real site (a factory, a warehouse, a shopping
# centre), not a broken house: it is held back and listed in
# output/fix/rebuild_sites.json for a proper rebuild.
SITE = 2000
REBUILD = ROOT / "output" / "fix" / "rebuild_sites.json"
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"


def lettering_bitmap():
    """KnoxMap's own credit layout (knoxbuild/credit_ground.py): KNOXMAP over BY ..., 17 x 54."""
    sys.path.insert(0, str(KNOX))
    from knoxbuild import credit_ground as cg
    return cg.render(cg.LAYOUTS[0])


def protected(W: ar.Window, X: int, Y: int, z: int) -> bool:
    """In a room, beside one, or above or near a room on any lower level."""
    return guarded(W.roomed, X, Y, z)


def guarded(roomed, X: int, Y: int, z: int) -> bool:
    """The protection rule, on any set of room squares in one frame: a room square;
    within one tile of a room on the same level; within three tiles of a room on any
    level below (a building's upper floors, its roof and the eaves past its walls)."""
    if (X, Y, z) in roomed:
        return True
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if (X + dx, Y + dy, z) in roomed:
                return True
    for zz in range(z - 1, -1, -1):
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                if (X + dx, Y + dy, zz) in roomed:
                    return True
    return False


def clearable(t: str) -> bool:
    """A building piece, furniture or indoor floor. Fences (climbable walls), outdoor
    ground, plants, street things and Springfield's own pieces never are."""
    if t.startswith(KEEP) or (am.is_floor(t) and not ar.indoor_floor(t)):
        return False
    am.kind_of("walls_exterior_house_01_0")
    return not (am._PROPS.get(t, set()) & am.HOP)


def plan_cell(args):
    """Every flagged group whose middle is in this cell, with one 3 x 3 window."""
    folder, cx, cy, groups = args
    am.kind_of("walls_exterior_house_01_0")
    W = ar.Window(folder, cx, cy)
    return [plan_group(W, g) for g in groups]


def plan_group(W: ar.Window, g: dict) -> dict:
    z0 = g["z"]
    if g["kind"] in ("shell", "fragment") and z0 > 0:
        mx, my = (g["x0"] + g["x1"]) // 2, (g["y0"] + g["y1"]) // 2
        if any((mx, my, z) in W.roomed for z in range(z0)):
            return {"skip": "upper storey of a building with rooms"}
    if g["kind"] == "roof":
        for X in range(g["x0"], g["x1"] + 1):
            for Y in range(g["y0"], g["y1"] + 1):
                for z in range(z0 - 1, -1, -1):
                    if any(am.kind_of(t) or (am.is_floor(t) and z > 0) or t.startswith("floors_interior")
                           for t in W.tiles(X, Y, z)):
                        return {"skip": "roof on a building"}
    ground, up = set(), set()
    top = max(z0 + 4, 8)
    for X in range(g["x0"] - 1, g["x1"] + 2):
        for Y in range(g["y0"] - 1, g["y1"] + 2):
            if not W.inside(X, Y):
                continue
            for z in range(z0, top):
                ts = W.tiles(X, Y, z)
                if not ts or protected(W, X, Y, z):
                    continue
                if z == 0:
                    if any(clearable(t) for t in ts):
                        ground.add((X, Y))
                elif g["kind"] != "roof" or any(t.startswith(("roofs_", "walls_exterior_roofs")) for t in ts):
                    up.add((X, Y, z))
    # Indoor floor joined to what is cleared on the ground goes too: no bare slab.
    stack = list(ground)
    while stack and len(ground) < SLAB:
        X, Y = stack.pop()
        for nb in ((X + 1, Y), (X - 1, Y), (X, Y + 1), (X, Y - 1)):
            if nb in ground or not W.inside(*nb) or protected(W, nb[0], nb[1], 0):
                continue
            ts = W.tiles(nb[0], nb[1], 0)
            if ts and ar.indoor_floor(ts[0]):
                ground.add(nb)
                stack.append(nb)
    return {"kind": g["kind"], "ground": sorted(ground), "up": sorted(up)}


def plan(processes: int) -> dict:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    by_cell = defaultdict(list)
    for g in audit["orphan_groups"]:
        by_cell[(((g["x0"] + g["x1"]) // 2) // 256, ((g["y0"] + g["y1"]) // 2) // 256)].append(g)
    work = [(p.LIVE, cx, cy, gs) for (cx, cy), gs in by_cell.items()]
    with Pool(processes) as pool:
        out = list(pool.imap(plan_cell, work, chunksize=4))
    groups = [g for _, _, _, gs in work for g in gs]
    results = [r for rs in out for r in rs]
    ground, up = set(), set()
    stats = Counter()
    for g, r in zip(groups, results):
        if "skip" in r:
            stats["kept: " + r["skip"]] += 1
            continue
        stats[f"cleared {g['kind']}"] += 1
        ground.update(map(tuple, r["ground"]))
        up.update(map(tuple, r["up"]))
    # Large roomless sites are held back whole, ground and the levels above them.
    seen, sites = set(), []
    for s in sorted(ground):
        if s in seen:
            continue
        comp, stack = [s], [s]
        seen.add(s)
        while stack:
            x, y = stack.pop()
            for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if nb in ground and nb not in seen:
                    seen.add(nb)
                    comp.append(nb)
                    stack.append(nb)
        if len(comp) >= SITE:
            xs = [c[0] for c in comp]
            ys = [c[1] for c in comp]
            sites.append({"squares": len(comp), "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)})
            ground.difference_update(comp)
    for site in sites:
        up = {u for u in up if not (site["x0"] - 3 <= u[0] <= site["x1"] + 3 and site["y0"] - 3 <= u[1] <= site["y1"] + 3)}
    stats["kept: large site, for rebuild"] = len(sites)
    REBUILD.write_text(json.dumps(sites, indent=1), encoding="utf-8")
    # Only the letters' own squares: KNOXMAP's top-left is the layout's top-left.
    bitmap = lettering_bitmap()
    lettering = set()
    for c in audit["credit"]:
        for dy, dx in zip(*bitmap.nonzero()):
            lettering.add((c["x"] + int(dx), c["y"] + int(dy)))
    ring = set()
    for c in audit["credit"]:
        h_, w_ = bitmap.shape
        for X in range(c["x"] - 1, c["x"] + w_ + 1):
            for Y in range(c["y"] - 1, c["y"] + h_ + 1):
                if (X, Y) not in lettering:
                    ring.add((X, Y))
    return {"ground": sorted(ground), "up": sorted(up), "lettering": sorted(lettering),
            "lettering_ring": sorted(ring), "stats": dict(stats)}


def apply_cell(args):
    folder, cx, cy, ops, backup = args
    hp = folder / f"{cx}_{cy}.lotheader"
    h = p.read_header(hp)
    sq = p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    version = sq.pop("__version__")
    names = h["names"]
    lookup = {n: i for i, n in enumerate(names)}
    grass = Counter()
    for (x, y, z), v in sq.items():
        if z == 0 and v and len(v) > 1 and v[1] < len(names) and names[v[1]].startswith("blends_natural_01"):
            grass[v[1]] += 1
    if grass:
        lawn = grass.most_common(1)[0][0]
    else:
        lawn = lookup.get("blends_natural_01_16")
        if lawn is None:
            names.append("blends_natural_01_16")
            lawn = len(names) - 1
    am.kind_of("walls_exterior_house_01_0")
    # The last word on protection is this cell's: its own rooms and every room
    # rectangle its eight neighbours reach into it with (the planner's window
    # was centred on each group's cell and could miss rooms two cells away).
    roomed = {k for k, v in sq.items() if v and v[0] != NONE}
    roomed |= set(am.room_squares(p.LIVE, cx, cy, p.read_header(p.LIVE / f"{cx}_{cy}.lotheader")))
    done = Counter()
    for x, y in ops["ground"]:
        v = sq.get((x, y, 0))
        if not v:
            continue
        if guarded(roomed, x, y, 0):
            done["ground kept: near a room"] += 1
            continue
        if any(names[i].startswith("fixtures_stairs") for i in v[1:] if i < len(names)) \
                and any(sq.get((x, y, z)) for z in range(-1, h["lo"] - 1, -1)):
            done["ground kept: stairs down"] += 1
            continue
        keep = [i for i in v[1:] if i < len(names) and not clearable(names[i])]
        if not any(am.is_floor(names[i]) for i in keep):
            keep = [lawn] + keep          # every outdoor floor tile stays, in its order
        sq[(x, y, 0)] = [v[0]] + keep
        done["ground"] += 1
    for x, y, z in ops["up"]:
        if guarded(roomed, x, y, z):
            done["up kept: over or near a room"] += 1
            continue
        if sq.pop((x, y, z), None) is not None:
            done["up"] += 1
    for x, y in ops["lettering"]:
        v = sq.get((x, y, 0))
        if not v or len(v) < 2 or v[1] >= len(names) or not names[v[1]].startswith(am.STREET):
            continue
        rest = [i for i in v[2:] if i < len(names) and not names[i].startswith(("blends_street", "street_"))]
        sq[(x, y, 0)] = [v[0], lawn] + rest
        done["lettering"] += 1
    letters = set(ops["lettering"])
    for x, y in ops["lettering_ring"]:
        v = sq.get((x, y, 0))
        if not v or not any(names[i].startswith("street_curbs") for i in v[1:] if i < len(names)):
            continue
        street_beside = False
        for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            w = sq.get((nb[0], nb[1], 0))
            if nb not in letters and w and any(names[i].startswith("blends_street") for i in w[1:] if i < len(names)):
                street_beside = True
        if not street_beside:
            sq[(x, y, 0)] = [v[0]] + [i for i in v[1:] if i >= len(names) or not names[i].startswith("street_curbs")]
            done["lettering curbs"] += 1
    hn, pn = f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"
    if backup:
        backup.mkdir(parents=True, exist_ok=True)
        for name in (hn, pn):
            if not (backup / name).exists():
                shutil.copy2(folder / name, backup / name)
    p.save_bytes(folder / hn, p.write_header(h))
    p.write_pack(folder / pn, version, h["lo"], h["hi"], sq)
    bad = rl.verify_cell(folder, cx, cy)
    return (cx, cy, "; ".join(bad) if bad else "ok", dict(done))


def apply(live: bool, processes: int) -> dict:
    data = json.loads(PLAN.read_text(encoding="utf-8"))
    per = defaultdict(lambda: {"ground": [], "up": [], "lettering": [], "lettering_ring": []})
    for X, Y in data["ground"]:
        per[(X // 256, Y // 256)]["ground"].append((X % 256, Y % 256))
    for X, Y, z in data["up"]:
        per[(X // 256, Y // 256)]["up"].append((X % 256, Y % 256, z))
    for X, Y in data["lettering"]:
        per[(X // 256, Y // 256)]["lettering"].append((X % 256, Y % 256))
    for X, Y in data.get("lettering_ring", []):
        per[(X // 256, Y // 256)]["lettering_ring"].append((X % 256, Y % 256))
    if live:
        if ar.am_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest, backup = p.LIVE, ROOT / "output" / "lot_backups" / f"clear_{time.strftime('%Y%m%d-%H%M%S')}"
    else:
        dest, backup = rl.COPY, None
        dest.mkdir(parents=True, exist_ok=True)
        for cx, cy in per:
            for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
                shutil.copy2(p.LIVE / name, dest / name)
    work = [(dest, cx, cy, ops, backup) for (cx, cy), ops in sorted(per.items())]
    with Pool(processes) as pool:
        results = list(pool.imap_unordered(apply_cell, work, chunksize=4))
    totals = Counter()
    for *_, d in results:
        totals.update(d)
    return {"dest": str(dest), "backup": str(backup) if backup else None, "cells": len(results),
            "squares": dict(totals), "problems": {f"{a}_{b}": s for a, b, s, _ in results if s != "ok"}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args(argv)
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    if args.plan:
        am.known_sprites()
        t0 = time.time()
        res = plan(args.processes)
        PLAN.write_text(json.dumps(res), encoding="utf-8")
        print(f"plan in {time.time() - t0:.0f} s: ground {len(res['ground'])}, upper {len(res['up'])}, "
              f"lettering {len(res['lettering'])}; {res['stats']}")
    elif args.apply:
        print(json.dumps(apply(args.live, args.processes)))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
