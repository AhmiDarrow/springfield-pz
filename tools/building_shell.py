"""Every building has its walls: a map-wide audit of building shells, and the conservative fixes.

    python tools/building_shell.py LOTS [--write] [--jobs N] [--cells A_B,...] [--report FILE]

Joe (2026-12-06): "keep polishing building interiors, making sure every building has walls".
Per cell, per building and level (z >= 0: nothing underground is read or changed, so the cheese
bunker -> military bunker -> labs chain, the caves and the breaches stay exactly as they are;
sgf_* rooms are skipped wherever they are), from the header's rooms and the pack's tiles:

  gap         an edge between a room square and a square outside the building with no wall,
              door, window or frame on it (an edge belongs to the square east or south of it:
              a west wall stands on the square, an east one on the square to its east)
  floorless   a room square with no tile at all (not over a stair: stair wells stay open)
  duplicate   the same sprite twice on one square
  bed_in_wet  bed pieces in a kitchen or bathroom
  stair_up    a stair's top piece whose landing square on the level above does not exist
  no_roof     a top-level room square with nothing over it (counted only: flat roofs, terraces)
  bare_room   a room of 6 or more squares holding nothing but floor, walls, doors, windows and
              lights (counted only: halls and closets are bare in vanilla too)

Fixed (--write):
  gap         closed with the building level's own commonest plain wall of that orientation,
              only on levels whose perimeter is already at least SHELL_MIN walled (an open
              pavilion, carport, gazebo, porch or a ruin is not a building with holes) and never
              on a room meant to be open (OPEN_ROOMS). A wall on an outside square that has no
              ground gets the square's ground too (vanilla dark grass at level 0).
  floorless   floored with the room's commonest floor, when under a third of the room lacks one
  duplicate   the second copy removed
  bed_in_wet  the bed pieces removed
Idempotent: a rerun finds nothing it would change.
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

CELL = 256
NONE = 0xFFFFFFFF
SHELL_MIN = 0.7
MAX_RUN = 3
OPEN_ROOMS = ("carport", "gazebo", "pavilion", "porch", "deck", "patio", "parkinglot", "parking", "outdoor",
              "garden", "yard", "field", "farm", "campsite", "camp", "pool", "tent", "shelter", "bandstand",
              "stage", "bleachers", "barn", "stable", "garage", "hangar", "warehouse", "loading", "firestation", "carwash", "gasstation", "storageunit", "shed", "dock", "pier", "ruin", "burnt", "construction", "lot", "empty")
WALL_KEYS = ("WallW", "WallN", "WallNW", "DoorWallW", "DoorWallN", "WindowW", "WindowN", "doorW", "doorN",
             "doorFrW", "doorFrN", "windowW", "windowN", "WallWTrans", "WallNTrans", "WallNWTrans")
GROUND = "blends_natural_01_16"
LIGHTS = ("lighting_indoor", "lighting_outdoor")
_P = None


def props():
    global _P
    if _P is None:
        _P = r.tile_props()
    return _P


def open_room(name: str) -> bool:
    n = (name or "").lower()
    return n.startswith("sgf") or any(k in n for k in OPEN_ROOMS)


def fix_cell(job: dict) -> dict:
    folder, stem, write = Path(job["lots"]), job["cell"], job["write"]
    P = props()
    hp, pp = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    h = p.read_header(hp)
    names = h["names"]
    found, fixed = Counter(), Counter()
    worst = []
    spots = []
    sq = p.read_pack(pp, h["lo"], h["hi"])
    version = sq.pop("__version__", None)
    lookup = {n: i for i, n in enumerate(names)}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(names)
            names.append(t)
        return lookup[t]
    edge = {}
    plain = {}
    for i, n in enumerate(names):
        q = P.get(n)
        if q and any(k in q for k in WALL_KEYS):
            edge[i] = r.edges_of(n, P)
            if ("WallW" in q) != ("WallN" in q) and not any(k in q for k in WALL_KEYS[3:]) and "WallNW" not in q:
                plain[i] = "W" if "WallW" in q else "N"
    stairs = {i for i, n in enumerate(names) if n.startswith("fixtures_stairs")}
    beds = {i for i, n in enumerate(names) if n.startswith("furniture_bedding")}
    tops = {i: d for i, n in enumerate(names) for k, d in (("fixtures_stairs_01_10", (0, -1)), ("fixtures_stairs_01_2", (-1, 0))) if n == k}
    rooms = h["rooms"]
    changed = False
    # duplicates (everywhere above ground)
    for k, v in list(sq.items()):
        if k[2] < 0 or len(v) < 3:
            continue
        t = v[1:]
        if len(t) != len(set(t)):
            seen, out = set(), [v[0]]
            for x in t:
                if x in seen:
                    continue
                seen.add(x)
                out.append(x)
            found["duplicate"] += len(t) - len(set(t))
            if write:
                sq[k] = out
                fixed["duplicate"] += len(t) - len(set(t))
                changed = True
    # stairs to nowhere (upward)
    for (x, y, z), v in sq.items():
        if z < 0:
            continue
        for t in v[1:]:
            if t in tops:
                dx, dy = tops[t]
                up = sq.get((x + dx, y + dy, z + 1))
                if not up or len(up) < 2:
                    found["stair_up"] += 1
    for b, rids in enumerate(h["buildings"]):
        byz = defaultdict(list)
        for i in rids:
            if i < len(rooms) and rooms[i]["z"] >= 0:
                byz[rooms[i]["z"]].append(i)
        if not byz:
            continue
        top = max(byz)
        for z, rs in sorted(byz.items()):
            owner = {}
            for i in rs:
                for xy in r.cells_of(rooms[i]["rects"]):
                    owner[xy] = i
            mine = {xy: i for xy, i in owner.items() if 0 <= xy[0] < CELL and 0 <= xy[1] < CELL}
            if not mine:
                continue
            # rooms: floors, beds, bare
            by_room = defaultdict(list)
            for xy, i in mine.items():
                by_room[i].append(xy)
            for i, cells in by_room.items():
                rn = (rooms[i].get("name") or "").lower()
                if rn.startswith("sgf"):
                    continue
                holes, floors, things = [], Counter(), 0
                for x, y in cells:
                    v = sq.get((x, y, z))
                    if not v or len(v) < 2:
                        below = sq.get((x, y, z - 1))
                        if not (below and any(t in stairs for t in below[1:])):
                            holes.append((x, y))
                        continue
                    floors[v[1]] += 1
                    for t in v[2:]:
                        n = names[t]
                        if t not in edge and not n.startswith(LIGHTS) and not n.startswith(("floors_", "blends_", "overlay_")):
                            things += 1
                    if z == top and not sq.get((x, y, z + 1)):
                        found["no_roof"] += 1
                if holes:
                    found["floorless"] += len(holes)
                    if write and floors and len(holes) < len(cells) / 3:
                        f0 = floors.most_common(1)[0][0]
                        for x, y in holes:
                            sq[(x, y, z)] = [i, f0]
                        fixed["floorless"] += len(holes)
                        changed = True
                if len(cells) >= 6 and things == 0 and not open_room(rn):
                    found["bare_room"] += 1
                if rn in ("kitchen", "bathroom") or "kitchen" in rn or "bathroom" in rn:
                    n_bed = sum(1 for x, y in cells for t in (sq.get((x, y, z)) or [0])[1:] if t in beds and sq[(x, y, z)][0] == i)
                    if n_bed:
                        found["bed_in_wet"] += 1
                        if write:
                            for x, y in cells:
                                v = sq.get((x, y, z))
                                if v and v[0] == i and any(t in beds for t in v[1:]):
                                    sq[(x, y, z)] = [v[0]] + [t for t in v[1:] if t not in beds]
                            fixed["bed_in_wet"] += 1
                            changed = True
            # perimeter
            gaps, covered, wall_use, doors = [], 0, {"W": Counter(), "N": Counter()}, 0
            have = set()
            for (x, y), i in mine.items():
                if open_room(rooms[i].get("name")):
                    continue
                for dx, dy, at, e in ((-1, 0, (x, y), "W"), (0, -1, (x, y), "N"), (1, 0, (x + 1, y), "W"), (0, 1, (x, y + 1), "N")):
                    nb = (x + dx, y + dy)
                    if nb in owner:
                        continue
                    if not (0 <= nb[0] < CELL and 0 <= nb[1] < CELL):
                        continue          # the outside square is another cell's: decided there
                    if any(t in stairs for z2 in (z, z - 1) for t in (sq.get((nb[0], nb[1], z2)) or [0])[1:]):
                        continue          # a stair well: open on purpose
                    v = sq.get((at[0], at[1], z))
                    hit = [t for t in (v[1:] if v else []) if e in edge.get(t, ())]
                    if hit:
                        covered += 1
                        for t in hit:
                            if plain.get(t) == e:
                                wall_use[e][t] += 1
                            elif "oor" in names[t]:
                                doors += 1
                    else:
                        gaps.append((at, e))

            def walled(at, e):
                v = sq.get((at[0], at[1], z))
                return bool(v) and any(e in edge.get(t, ()) for t in v[1:])
            total = covered + len(gaps)
            if gaps:
                found["gap"] += len(gaps)
                share = covered / total if total else 0
                ok = share >= SHELL_MIN and wall_use["W"] and wall_use["N"] and (z > 0 or doors)
                # only holes in a straight wall line: walled on both ends, at most MAX_RUN long
                gset = set(gaps)
                close = []
                for (ax, ay), e in gaps:
                    step = (0, 1) if e == "W" else (1, 0)
                    if (((ax - step[0], ay - step[1]), e)) in gset:
                        continue  # not a run start
                    run = [(ax, ay)]
                    while ((run[-1][0] + step[0], run[-1][1] + step[1]), e) in gset:
                        run.append((run[-1][0] + step[0], run[-1][1] + step[1]))
                    before = (ax - step[0], ay - step[1])
                    after = (run[-1][0] + step[0], run[-1][1] + step[1])
                    if open_room(rooms[mine[(ax, ay)] if (ax, ay) in mine else owner.get((ax - (e == 'W'), ay - (e == 'N')), 0)].get('name')):
                        continue
                    if len(run) <= MAX_RUN and walled(before, e) and walled(after, e):
                        close += [(c, e) for c in run]
                n_close = len(close) if ok else 0
                found["gap_closable"] += n_close
                found["gap_left_open"] += len(gaps) - n_close
                worst.append((len(gaps), stem, b, z, round(share, 2), n_close))
                if write and n_close:
                    pick = {e: wall_use[e].most_common(1)[0][0] for e in "WN"}
                    for (ax, ay), e in close:
                        key = (ax, ay, z)
                        v = sq.get(key)
                        if not v or len(v) < 2:
                            v = [NONE] + ([idx(GROUND)] if z == 0 else [])
                        sq[key] = list(v) + [pick[e]]
                    fixed["gap"] += n_close
                    cx, cy = map(int, stem.split("_"))
                    spots.append((n_close, cx * CELL + close[0][0][0], cy * CELL + close[0][0][1], z, b))
                    changed = True
    if write and changed:
        h["names"] = names
        p.save_bytes(hp, p.write_header(h))
        p.write_pack(pp, version, h["lo"], h["hi"], sq)
    worst.sort(reverse=True)
    return {"cell": stem, "found": found, "fixed": fixed, "worst": worst[:5], "spots": spots, "changed": changed}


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
    found, fixed, worst, by_cell, cells, spots = Counter(), Counter(), [], {}, 0, []
    with ProcessPoolExecutor(a.jobs) as ex:
        for s in ex.map(fix_cell, jobs, chunksize=16):
            found.update(s["found"])
            fixed.update(s["fixed"])
            worst += s["worst"]
            spots += s["spots"]
            cells += s["changed"]
            if s["found"]:
                by_cell[s["cell"]] = dict(s["found"])
    worst.sort(reverse=True)
    if a.report:
        Path(a.report).write_text(json.dumps({"found": found, "fixed": fixed, "worst": worst[:200], "by_cell": by_cell, "spots": sorted(spots, reverse=True)}))
    print(f"building_shell: {cells} cells {'written' if a.write else 'to change'}; found {dict(found)}; fixed {dict(fixed)}")
    print("worst levels (gaps, cell, building, z, walled share, closable):", worst[:10])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
