"""Buildings a player would call broken: slivers, thin arms, mazes and spirals,
rooms with no way in, rooms walled off from the building, absurd proportions.

Reads the lot headers (rooms, buildings) and the packs (walls, doors), one level of
one building at a time:

  sliver      the level's footprint is at most 3 squares across and 12 or more long
  arm         a part of the footprint at most 3 squares wide and 10 or more long that
              sticks out of a building at least 6 x 6 (a corridor between two wings
              is not an arm: both of its ends touch the body)
  doorless    a room of 4 or more squares with no door, opening or stairs to anything
  unreachable a room no walk from the building's outer doors (or its stairs) reaches
  maze        squares whose shortest walk from the nearest way in is more than 3.5
              times the straight distance and more than 40 squares, on 10% or more of
              the level (a spiral or a maze; vanilla stays under 2.5)
  aspect      a room that is not a hall, at least 30 squares, more than 8 times as long
              as it is wide

    python tools/building_sanity.py MAP [--cells X_Y,...] [--jobs 8] [--json OUT]

Vanilla (Louisville, West Point, Muldraugh) is the yardstick: tests/test_building_sanity.py.
Exit 1 when anything is flagged.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import rebuild_big_buildings as r  # noqa: E402

CELL = 256
HALLS = ("hall", "corridor", "hallway")
# Rooms the game itself leaves open or reaches another way (vanilla has thousands of them):
# porches, balconies, lift shafts, attics, shells and ruins.
LOOSE = ("empty", "elevator", "attic", "derelict", "construction", "garbage", "catwalk", "traincar",
         "outside", "balcony", "porch", "roof",
         "sgf_")         # Springfield's own dug levels: caves, the Underground's tunnels (made that way)
DOOR_KEYS = ("DoorWallW", "DoorWallN", "doorW", "doorN", "doorFrW", "doorFrN")
OPEN_KEYS = ("WallWTrans", "WallNTrans")      # railings, low walls: see-through, still walls


def edge_info(tiles, props):
    """{'W': 'wall'|'door', 'N': ...} for one square's west and north edges."""
    out = {}
    for t in tiles:
        q = props.get(t, {})
        e = r.edges_of(t, props)
        if not e:
            continue
        kind = "door" if any(k in q for k in DOOR_KEYS) else "wall"
        for side in e:
            if out.get(side) != "door":
                out[side] = kind
    return out


def core(F, k):
    """Squares whose k x k block (anchored at them) lies inside F, opened back out."""
    anchors = {(x, y) for x, y in F if all((x + i, y + j) in F for i in range(k) for j in range(k))}
    return {(x + i, y + j) for x, y in anchors for i in range(k) for j in range(k)}


def components(S):
    S = set(S)
    out = []
    while S:
        seed = S.pop()
        comp, todo = {seed}, [seed]
        while todo:
            x, y = todo.pop()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in S:
                    S.discard(n)
                    comp.add(n)
                    todo.append(n)
        out.append(comp)
    return out


def walk(get, F, owner, props, below=None):
    """(entries, {square: walking distance from the nearest entry}, {room: rooms it opens onto})."""
    edges = {}
    for x, y in F | {(x + 1, y) for x, y in F} | {(x, y + 1) for x, y in F}:
        edges[(x, y)] = edge_info(get(x, y), props)

    def step(a, b):
        """'open' / 'door' / None (walled) between neighbouring squares a and b."""
        sq, e = r.edge_between(a, b)
        k = edges.get(sq, {}).get(e)
        return "open" if k is None else ("door" if k == "door" else None)

    entries = set()
    room_links = collections.defaultdict(set)
    stairs = set()
    for c in F:
        if any(r.kind_of(t, props) == "stairs" for t in get(*c)):
            stairs.add(c)
    for x, y in F:
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            s = step((x, y), n)
            if s is None:
                continue
            if n not in F:
                if s == "door":
                    entries.add((x, y))
                elif s == "open" and get(*n):
                    entries.add((x, y))       # an open side (a garage mouth, a dock)
                continue
            if owner.get(n) != owner.get((x, y)):
                room_links[owner[(x, y)]].add(owner[n])
    entries |= stairs
    if below is not None:
        # a stair from below comes up in the room or beside it: the stair well itself is
        # often no room's square (a gap in the rects), the landing is
        near = F | {(x + a, y + b) for x, y in F for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))}
        down = {(x, y) for x, y in near if any(r.kind_of(t, props) == "stairs" for t in below(x, y))}
        for x, y in down:
            for a in (-2, -1, 0, 1, 2):
                for b in (-2, -1, 0, 1, 2):
                    if (x + a, y + b) in F:
                        entries.add((x + a, y + b))
    dist = {}
    todo = collections.deque()
    for e in entries:
        dist[e] = 0
        todo.append(e)
    while todo:
        c = todo.popleft()
        x, y = c
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in F and n not in dist and step(c, n) is not None:
                dist[n] = dist[c] + 1
                todo.append(n)
    return entries, dist, room_links


def check_level(get, F, owner, names, props, below=None):
    """Findings for one level. get(x, y) -> tiles; F footprint; owner square -> room index;
    below(x, y) -> the tiles one level down (stairs arrive from there)."""
    found = []
    xs = [x for x, _ in F]
    ys = [y for _, y in F]
    w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    if len(F) >= 24 and min(w, h) <= 3 and max(w, h) >= 12:
        found.append(("sliver", f"{w}x{h}"))
    body = core(F, 6)
    if body:
        for comp in components(F - body):
            cx = [x for x, _ in comp]
            cy = [y for _, y in comp]
            cw, ch = max(cx) - min(cx) + 1, max(cy) - min(cy) + 1
            if len(comp) < 10 or max(cw, ch) < 10 or core(comp, 4):
                continue
            loose = sum(1 for c in comp if names.get(owner.get(c), "").startswith(HALLS + LOOSE))
            if loose >= 0.5 * len(comp):
                continue                                  # a corridor or a porch, not a room
            touch = {n for x, y in comp for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if n in body}
            if len(components(touch)) >= 2:
                continue                                  # joins two parts of the body: a corridor
            found.append(("arm", f"{cw}x{ch} at {min(cx)},{min(cy)}"))
    entries, dist, room_links = walk(get, F, owner, props, below)
    rooms = collections.defaultdict(set)
    for c, i in owner.items():
        if c in F:
            rooms[i].add(c)
    for i, sqs in rooms.items():
        if len(sqs) < 4:
            continue
        name = names[i]
        if name.startswith(LOOSE):
            continue
        if not room_links[i] and not (sqs & entries):
            found.append(("doorless", f"{name} {len(sqs)}sq"))
        elif entries and not (sqs & set(dist)):
            found.append(("unreachable", f"{name} {len(sqs)}sq"))
        rx = [x for x, _ in sqs]
        ry = [y for _, y in sqs]
        rw, rh = max(rx) - min(rx) + 1, max(ry) - min(ry) + 1
        thick = len(sqs) / max(rw, rh)
        if not name.startswith(HALLS) and len(sqs) >= 30 and max(rw, rh) > 8 * max(1.0, thick):
            found.append(("aspect", f"{name} {rw}x{rh}"))
    if entries and len(F) >= 60:
        bad = 0
        ent = list(entries)
        for c, d in dist.items():
            if d <= 40:
                continue
            straight = min(abs(c[0] - e[0]) + abs(c[1] - e[1]) for e in ent)
            if d > 3.5 * max(1, straight):
                bad += 1
        if bad >= 0.10 * len(F):
            found.append(("maze", f"{bad}/{len(F)} squares"))
    pw = patchwork({i: (names[i], len(sqs)) for i, sqs in rooms.items()}, len(F))
    if pw:
        found.append(("patchwork", pw))
    return found


RESIDENTIAL = ("bedroom", "kidsbedroom", "livingroom", "kitchen", "bathroom", "laundry", "closet",
               "diningroom", "motelroom")
HAND_BUILT = ("sgf_", "foodcourt", "departmentstore")


def patchwork(rooms, total):
    """KnoxMap's cut-up floor: a big non-residential level of 20 or more rooms whose halls
    are a scatter of pieces (5 or more hall rooms, or 3 or more dead-end hall nooks under
    40 squares) - the winding spine with stubs off it a player reads as a spiral. Vanilla
    has it on 11% of such levels (hospitals, the prison); KnoxMap on 23%.
    rooms: {id: (name, squares)}. Returns a description or None."""
    if len(rooms) < 20 or total < 600:
        return None
    names = [n for n, _a in rooms.values()]
    if any(n.startswith(HAND_BUILT) for n in names) or "storageunit" in names:
        return None                  # hand-built, or rebuilt rows of storage units (halls in pieces by design)
    if sum(a for n, a in rooms.values() if n in RESIDENTIAL) > 0.5 * total:
        return None
    halls = [a for n, a in rooms.values() if n.startswith(HALLS) and a >= 8]    # a corner offcut is no nook
    nooks = sum(1 for a in halls if a < 40)
    if halls and max(halls) >= 0.8 * sum(halls):
        return None                  # one corridor system with offcuts (cell edges, bare squares): a plan
    if len(halls) >= 5 or nooks >= 3:
        return f"{len(halls)} hall pieces ({nooks} nooks) among {len(rooms)} rooms"
    return None


def check_cell(job):
    folder, stem = job
    folder = Path(folder)
    header = p.read_header(folder / f"{stem}.lotheader")
    ox, oy = (int(v) for v in stem.split("_"))
    props = r.tile_props()
    packs = r.Packs(folder, keep=9)
    rooms = header["rooms"]
    out = []
    for b, ids in enumerate(header["buildings"]):
        byz = collections.defaultdict(list)
        for i in ids:
            if i < len(rooms):
                byz[rooms[i]["z"]].append(i)
        for z, rids in sorted(byz.items()):
            owner = {}
            for i in rids:
                for c in r.cells_of(rooms[i]["rects"]):
                    owner[c] = i
            F = {c for c in owner if packs.get(ox, oy, c[0], c[1], z)}
            if len(F) < 12:
                continue
            names = {i: rooms[i]["name"] for i in rids}
            found = check_level(lambda x, y: packs.get(ox, oy, x, y, z) or [], F, owner, names, props,
                                lambda x, y: packs.get(ox, oy, x, y, z - 1) or [])
            if found:
                xs = [x for x, _ in F]
                ys = [y for _, y in F]
                out.append(dict(cell=stem, building=b, z=z, x=ox * CELL + min(xs), y=oy * CELL + min(ys),
                                w=max(xs) - min(xs) + 1, h=max(ys) - min(ys) + 1, squares=len(F),
                                rooms=len(rids), kinds=sorted({k for k, _ in found}),
                                found=[f"{k}: {d}" for k, d in found][:12]))
    return stem, out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("map", type=Path)
    ap.add_argument("--cells", default="")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    stems = sorted(f.stem for f in a.map.glob("*.lotheader") if (a.map / f"world_{f.stem}.lotpack").is_file())
    if a.cells:
        want = set(a.cells.split(","))
        stems = [s for s in stems if s in want]
    jobs = [(str(a.map), s) for s in stems]
    results = []
    if a.jobs > 1 and len(jobs) > 1:
        with Pool(a.jobs) as pool:
            for _s, out in pool.imap_unordered(check_cell, jobs, chunksize=8):
                results += out
    else:
        for j in jobs:
            results += check_cell(j)[1]
    results.sort(key=lambda d: (d["cell"], d["building"], d["z"]))
    kinds = collections.Counter(k for d in results for k in d["kinds"])
    print(f"building_sanity: {len(stems)} cells, {len(results)} building levels flagged: "
          + (", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "none"))
    if a.json:
        a.json.write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 1 if results else 0


if __name__ == "__main__":
    sys.exit(main())
