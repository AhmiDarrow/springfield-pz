"""Give roomless buildings their rooms, from their own walls and furniture.

    py -3 -I tools/add_rooms.py --plan [--cells X_Y ...]   find rooms, write output/fix/rooms_plan.json
    py -3 -I tools/add_rooms.py --plan --list FILE         the same for the cells named in FILE, one per line
    py -3 -I tools/add_rooms.py --apply                    write the plan into a copy (output/restamp/lots)
    py -3 -I tools/add_rooms.py --apply --live             write it into the Workshop map (backups first)

KnoxMap left about 1,600 buildings with floors, furniture and walls but no
room definitions, and about 10,000 upper floors without rooms over ground
floors that have them (tools/audit_map.py). In game such a building has no
loot, no zombies inside and is not a building at all.

Plan (read only, in parallel): in each cell, every indoor floor square that
is in no room seeds a flood fill. A step to a neighbouring square is blocked
by a wall, door or window on the edge between them (the tiles' own WallN /
WallW / door / window flags). A fill that stays on indoor floor and closes
within MAX_ROOM squares is a room; one that reaches lawn, street, open
ground, an existing room or the edge of the 3 x 3 cell window is not. A
room is named from what stands in it (toilet or tub: bathroom; stove, fridge
or counters: kitchen; bed: bedroom; sofa or television: living room) and by
size otherwise. Rooms that touch, or stand above one another, are one
building.

Apply (one process per cell, each writing only its own cell): a room is
split at cell edges like tools/restamp_lots.py splits the vanilla houses it
stamps, its squares get the room's number in the pack, and each building gets
a building entry per cell. Every written cell is read back and checked.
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
import audit_map as am  # noqa: E402
import map_sense as ms  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "output" / "fix"
PLAN = FIX / "rooms_plan.json"
NONE = 0xFFFFFFFF
MAX_ROOM = 900
WEST = {"WallW", "DoorWallW", "WallWTrans", "windowW", "doorW", "doorFrW", "WallNW", "WallNWTrans"}
NORTH = {"WallN", "DoorWallN", "WallNTrans", "windowN", "doorN", "doorFrN", "WallNW", "WallNWTrans"}
OUTDOOR_FLOOR = ("blends_", "floors_exterior", "street_", "roofs_", "carpentry_02_05", "e_newgrass")
NAMES = (  # first match wins
    ("bathroom", ("fixtures_bathroom_01", "fixtures_bathroom_02")),
    ("kitchen", ("appliances_cooking", "appliances_refrigeration", "fixtures_counters", "fixtures_sinks")),
    ("bedroom", ("furniture_bedding",)),
    ("livingroom", ("furniture_seating_indoor", "appliances_television", "appliances_com", "recreational_")),
)


def indoor_floor(name: str) -> bool:
    return am.is_floor(name) and not name.startswith(OUTDOOR_FLOOR)


class Window:
    """The 3 x 3 cells round (cx, cy), in world tiles."""

    def __init__(self, folder: Path, cx: int, cy: int):
        self.cells = {}
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                c = am.load(folder, cx + dx, cy + dy)
                if c:
                    self.cells[(cx + dx, cy + dy)] = c
        self.roomed = set()
        for (ccx, ccy), (h, sq) in self.cells.items():
            for k, v in sq.items():
                if v and v[0] != NONE:
                    self.roomed.add((ccx * 256 + k[0], ccy * 256 + k[1], k[2]))
            for r in h["rooms"]:
                self.roomed.update((ccx * 256 + x, ccy * 256 + y, r["z"]) for x, y in p.cells_of(r["rects"]))
        self._tiles = {}

    def tiles(self, X: int, Y: int, z: int) -> list[str]:
        key = (X, Y, z)
        if key in self._tiles:
            return self._tiles[key]
        c = self.cells.get((X // 256, Y // 256))
        out = []
        if c:
            h, sq = c
            v = sq.get((X % 256, Y % 256, z))
            if v:
                out = [h["names"][i] for i in v[1:] if i < len(h["names"])]
        self._tiles[key] = out
        return out

    def inside(self, X: int, Y: int) -> bool:
        return (X // 256, Y // 256) in self.cells

    def edges(self, X: int, Y: int, z: int) -> set[str]:
        keys = set()
        for t in self.tiles(X, Y, z):
            keys |= am._PROPS.get(t, set()) if am._PROPS else set()
        return keys


def blocked(W: Window, a, b) -> bool:
    """A wall, door or window on the edge between neighbouring squares a and b."""
    (x, y, z), (X, Y, _) = a, b
    if X == x + 1:
        return bool(W.edges(X, Y, z) & WEST)
    if X == x - 1:
        return bool(W.edges(x, y, z) & WEST)
    if Y == y + 1:
        return bool(W.edges(X, Y, z) & NORTH)
    return bool(W.edges(x, y, z) & NORTH)


def name_room(W: Window, squares) -> str:
    found = Counter()
    for X, Y, z in squares:
        for t in W.tiles(X, Y, z):
            for name, prefixes in NAMES:
                if t.startswith(prefixes):
                    found[name] += 1
    for name, _ in NAMES:
        if found[name]:
            return name
    xs = {s[0] for s in squares}
    ys = {s[1] for s in squares}
    if len(squares) <= 4:
        return "closet"
    if min(len(xs), len(ys)) <= 2:
        return "hall"
    return "livingroom"


def plan_cell(args):
    folder, cx, cy = args
    W = Window(folder, cx, cy)
    if (cx, cy) not in W.cells:
        return []
    am.kind_of("walls_exterior_house_01_0")  # load tile properties in this process
    h, sq = W.cells[(cx, cy)]
    seen = set()
    rooms = []
    for (x, y, z), v in sorted(sq.items(), key=lambda kv: (kv[0][2], kv[0][1], kv[0][0])):
        if z < 0 or not v:
            continue
        S = (cx * 256 + x, cy * 256 + y, z)
        if S in seen or S in W.roomed:
            continue
        if not any(indoor_floor(t) for t in W.tiles(*S)[:1]):
            continue
        region, stack, ok = {S}, [S], True
        while stack and ok:
            cur = stack.pop()
            X, Y, Z = cur
            for nb in ((X + 1, Y, Z), (X - 1, Y, Z), (X, Y + 1, Z), (X, Y - 1, Z)):
                if nb in region or blocked(W, cur, nb):
                    continue
                if not W.inside(nb[0], nb[1]) or nb in W.roomed:
                    ok = False
                    break
                ts = W.tiles(*nb)
                if not ts or not indoor_floor(ts[0]):
                    ok = False
                    break
                region.add(nb)
                stack.append(nb)
                if len(region) > MAX_ROOM:
                    ok = False
                    break
        seen |= region
        if not ok:
            continue
        # Owned by the cell holding its first square, so each room is planned once.
        first = min(region, key=lambda s: (s[2], s[1], s[0]))
        if (first[0] // 256, first[1] // 256) != (cx, cy):
            continue
        rooms.append({"name": name_room(W, region), "z": z, "squares": sorted([s[0], s[1]] for s in region)})
    return rooms


def buildings(rooms: list) -> list[int]:
    """Building number per room: rooms that touch on a level, or overlap a level apart."""
    parent = list(range(len(rooms)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    owner = {}
    for i, r in enumerate(rooms):
        for x, y in r["squares"]:
            owner[(x, y, r["z"])] = i
    for i, r in enumerate(rooms):
        z = r["z"]
        for x, y in r["squares"]:
            for nb in ((x + 1, y, z), (x, y + 1, z), (x, y, z + 1), (x, y, z - 1)):
                j = owner.get(nb)
                if j is not None and find(j) != find(i):
                    parent[find(j)] = find(i)
    return [find(i) for i in range(len(rooms))]


def plan(folder: Path, cells: list, processes: int) -> dict:
    work = [(folder, cx, cy) for cx, cy in cells]
    with Pool(processes) as pool:
        rooms = [r for rs in pool.imap_unordered(plan_cell, work, chunksize=8) for r in rs]
    bid = buildings(rooms)
    for r, b in zip(rooms, bid):
        r["building"] = b
    stats = Counter(r["name"] for r in rooms)
    return {"rooms": rooms, "buildings": len(set(bid)), "by_name": dict(stats),
            "squares": sum(len(r["squares"]) for r in rooms)}


def apply_cell(args):
    folder, src, cx, cy, pieces, backup = args
    hp = src / f"{cx}_{cy}.lotheader"
    if not hp.exists():
        return (cx, cy, "missing", 0)
    h = p.read_header(hp)
    sq = p.read_pack(src / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    version = sq.pop("__version__")
    by_building = defaultdict(list)
    added = 0
    for piece in pieces:
        local = {(x - cx * 256, y - cy * 256) for x, y in piece["squares"]}
        rid = len(h["rooms"])
        h["rooms"].append({"name": piece["name"], "z": piece["z"], "rects": ms.rects_from(local), "objects": []})
        for x, y in local:
            v = sq.get((x, y, piece["z"]))
            if v:
                v[0] = rid
        by_building[piece["building"]].append(rid)
        added += 1
    for ids in by_building.values():
        h["buildings"].append(ids)
    hn, pn = f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"
    if backup:
        backup.mkdir(parents=True, exist_ok=True)
        for name in (hn, pn):
            if not (backup / name).exists():
                shutil.copy2(src / name, backup / name)
    p.save_bytes(folder / hn, p.write_header(h))
    p.write_pack(folder / pn, version, h["lo"], h["hi"], sq)
    bad = rl.verify_cell(folder, cx, cy)
    return (cx, cy, "; ".join(bad) if bad else "ok", added)


def apply(live: bool, processes: int) -> dict:
    data = json.loads(PLAN.read_text(encoding="utf-8"))
    per_cell = defaultdict(list)
    for r in data["rooms"]:
        split = defaultdict(list)
        for x, y in r["squares"]:
            split[(x // 256, y // 256)].append((x, y))
        for ck, squares in split.items():
            per_cell[ck].append({"name": r["name"], "z": r["z"], "squares": squares, "building": r["building"]})
    if live:
        if am_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest, backup = p.LIVE, ROOT / "output" / "lot_backups" / f"rooms_{time.strftime('%Y%m%d-%H%M%S')}"
    else:
        dest, backup = rl.COPY, None
        dest.mkdir(parents=True, exist_ok=True)
    work = []
    for (cx, cy), pieces in sorted(per_cell.items()):
        if not live:
            # The copy is a scratch area other tools write into: start from the live cell.
            for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
                shutil.copy2(p.LIVE / name, dest / name)
        work.append((dest, dest, cx, cy, pieces, backup))
    with Pool(processes) as pool:
        results = list(pool.imap_unordered(apply_cell, work, chunksize=4))
    problems = {f"{a}_{b}": s for a, b, s, _ in results if s != "ok"}
    return {"dest": str(dest), "backup": str(backup) if backup else None, "cells": len(results),
            "rooms_added": sum(r[3] for r in results), "problems": problems}


def am_running() -> bool:
    """True when the game is running and the target is the installed map. A working
    copy (SPRINGFIELD_LOTS outside the game folder) may be written while the game runs."""
    if not p.lots_target.in_game_folder(p.LIVE):
        return False
    import add_underground as ug
    return ug.pz_running()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--cells", nargs="+", metavar="X_Y")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args(argv)
    FIX.mkdir(parents=True, exist_ok=True)
    if args.plan:
        named = am.cell_args(args.cells, args.list)
        am.known_sprites()
        cells = (named if named is not None else
                 [tuple(map(int, hp.stem.split("_"))) for hp in sorted(p.LIVE.glob("*.lotheader"))])
        t0 = time.time()
        res = plan(p.LIVE, cells, args.processes)
        PLAN.write_text(json.dumps(res), encoding="utf-8")
        print(f"{len(res['rooms'])} rooms ({res['squares']} squares) in {res['buildings']} buildings "
              f"from {len(cells)} cells in {time.time() - t0:.0f} s; {res['by_name']}")
    elif args.apply:
        print(json.dumps(apply(args.live, args.processes)))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
