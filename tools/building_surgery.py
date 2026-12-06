"""Small repairs to buildings the big-building rebuild leaves alone.

  * strip rooms: a room at most 3 squares deep and more than 8 times as long (a
    "storage" 3 x 29 down one side of a shop, a "garage" 25 x 3) is shared out to
    the rooms beside it: each stretch joins the room it backs onto, the wall
    between them comes out, and a wall goes in where two rooms now meet;
  * rooms no walk reaches (a bathroom behind a bedroom with no door between, a
    flat cut off from the stair) get a door to a neighbour that is reached.

Used by tools/rebuild_big_buildings.py per building level; tools/building_sanity.py
says which levels need it.
"""
from __future__ import annotations

import collections

import building_sanity as bs
import rebuild_big_buildings as r

THIN = 3


def _dims(sqs):
    xs = [x for x, _ in sqs]
    ys = [y for _, y in sqs]
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def is_strip(name: str, sqs: set) -> bool:
    if name.startswith(bs.HALLS + bs.LOOSE) or len(sqs) < 30:
        return False
    _x, _y, w, h = _dims(sqs)
    thick = len(sqs) / max(w, h)
    return min(w, h) <= THIN and max(w, h) > 8 * max(1.0, thick)


def remove_edge(level: r.Level, sq, e) -> bool:
    """Take the wall (door, window) off one edge. True when something came out."""
    x, y = sq
    here = level.tiles(x, y)
    if not here:
        return False
    keep, hit = [], False
    for t in here:
        k = r.kind_of(t, level.props)
        q = level.props.get(t, {})
        if k == "wall" and e in r.edges_of(t, level.props):
            hit = True
            if "WallNW" in q or "WallNWTrans" in q:
                other = q.get("CornerNorthWall") if e == "W" else q.get("CornerWestWall")
                if other:
                    keep.append(other)
            continue
        if k == "keep" and t.startswith("fixtures_doors") and e in r.edges_of(t, level.props):
            hit = True
            continue
        if k == "attached":
            dx, dy, ae = r.attached_edge(t, level.props)
            if (dx, dy, ae) == (0, 0, e):
                continue
        keep.append(t)
    if hit:
        level.setv(x, y, keep)
    # things hung from the other side (attachedE / attachedS on the neighbour)
    nx, ny = (x - 1, y) if e == "W" else (x, y - 1)
    there = level.tiles(nx, ny)
    if there:
        drop = [t for t in there if r.kind_of(t, level.props) == "attached"
                and r.attached_edge(t, level.props) == ((1, 0, "W") if e == "W" else (0, 1, "N"))]
        if drop:
            level.setv(nx, ny, [t for t in there if t not in drop])
    return hit


def has_edge(level: r.Level, sq, e) -> bool:
    return any(e in r.edges_of(t, level.props) for t in level.tiles(*sq))


def merge_strips(level: r.Level, owner: dict, names: dict) -> dict:
    """Share out strip rooms. Returns {room: squares} for every room whose squares changed
    (or whose name did: a free-standing narrow wing becomes a hall)."""
    rooms = collections.defaultdict(set)
    for c, i in owner.items():
        if c in level.F:
            rooms[i].add(c)
    changed = {}
    for s_id in sorted(rooms):
        sqs = rooms[s_id]
        if not sqs or not is_strip(names[s_id], sqs):
            continue
        x0, y0, w, h = _dims(sqs)
        along_x = w >= h
        # each line across the strip joins the room it backs onto (inside the building)
        give = {}
        for a in (range(x0, x0 + w) if along_x else range(y0, y0 + h)):
            line = sorted(c for c in sqs if (c[0] if along_x else c[1]) == a)
            if not line:
                continue
            lo, hi = line[0], line[-1]
            cands = []
            for c, n in ((lo, (lo[0], lo[1] - 1) if along_x else (lo[0] - 1, lo[1])),
                         (hi, (hi[0], hi[1] + 1) if along_x else (hi[0] + 1, hi[1]))):
                j = owner.get(n)
                if n in level.F and j is not None and j != s_id and not names[j].startswith(bs.LOOSE) \
                        and not any(r.kind_of(t, level.props) == "stairs" for t in level.tiles(*n)):
                    cands.append((j, c, n))
            if cands:
                give[a] = cands[0]
        if not give:
            # a free-standing narrow wing of the footprint: a passage, cleared
            names[s_id] = "hall"
            for c in sqs:
                here = level.tiles(*c)
                keep = [t for t in here if r.kind_of(t, level.props) != "furniture"]
                if keep != here:
                    level.setv(*c, keep)
            changed[s_id] = set(sqs)
            continue
        mostly = len(give) >= 0.6 * (w if along_x else h)
        # lines with a room behind them join it; the rest join the nearest stretch when
        # that is most of the strip, or stay behind as a passage
        new_owner = {}
        for a, (j, _c, _n) in give.items():
            for c in sqs:
                if (c[0] if along_x else c[1]) == a:
                    new_owner[c] = j
        left = {c for c in sqs if c not in new_owner}
        if mostly:
            for c in left:
                a = c[0] if along_x else c[1]
                near = min(give, key=lambda b: abs(b - a))
                new_owner[c] = give[near][0]
            left = set()
        # walls: out between each stretch and its room, in where two rooms now meet
        for c, j in new_owner.items():
            for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
                if n not in level.F:
                    continue
                k = new_owner.get(n, owner.get(n))
                sq, e = r.edge_between(c, n)
                if k == j:
                    remove_edge(level, sq, e)
                elif n in new_owner and not has_edge(level, sq, e):
                    level.wall(sq[0], sq[1], e)
        for c, j in new_owner.items():
            owner[c] = j
            rooms[j].add(c)
            changed[j] = rooms[j]
        rooms[s_id] = left
        changed[s_id] = left
        if left:
            names[s_id] = "hall"            # what is left runs along the outside: a passage
            for c in left:
                here = level.tiles(*c)
                keep = [t for t in here if r.kind_of(t, level.props) != "furniture"]
                if keep != here:
                    level.setv(*c, keep)
    return changed


def open_doors(level: r.Level, owner: dict, names: dict, below=None, limit=40) -> int:
    """Doors for rooms no walk reaches, and for rooms with no door at all (also on a level
    the walk cannot enter: an upper floor whose stair belongs to the building next door).
    A door wants a free square on both sides; when furniture is all that stands in the way,
    the furniture (and the rest of the same piece) makes room. Returns doors put in."""
    get = level.tiles
    rooms = collections.defaultdict(set)
    for c, i in owner.items():
        if c in level.F:
            rooms[i].add(c)
    made = 0
    for _ in range(limit):
        entries, dist, links = bs.walk(get, level.F, owner, level.props, below)
        if entries:
            reached = {owner[c] for c in dist if c in owner}
            lost = [i for i, sqs in rooms.items() if len(sqs) >= 4 and i not in reached
                    and not names[i].startswith(bs.LOOSE)]
            target = dist
        else:
            lost = []
            target = level.F
        doorless = [i for i, sqs in rooms.items() if len(sqs) >= 4 and not links[i]
                    and not (sqs & entries) and not names[i].startswith(bs.LOOSE)]
        lost = lost + [i for i in doorless if i not in lost]
        if not lost:
            return made
        best = None
        for loose in (False, True):
            for i in sorted(lost, key=lambda i: -len(rooms[i])):
                pairs = _door_pairs(level, owner, rooms[i], i, target, loose)
                if pairs:
                    hall = [q for q in pairs if names.get(owner.get(q[1]), "").startswith(bs.HALLS)]
                    pairs = hall or pairs
                    mx = sum(c[0] for c, *_ in pairs) / len(pairs)
                    my = sum(c[1] for c, *_ in pairs) / len(pairs)
                    best = min(pairs, key=lambda p: (abs(p[0][0] - mx) + abs(p[0][1] - my), p[0]))
                    break
            if best:
                break
        if best is None and level.z == 0:
            best = _outer_door(level, rooms[lost[0]] if lost else set())
        if best is None:
            return made
        c, n, sq, e = best
        for q in (c, n):
            _clear_furniture(level, q)
        remove_edge(level, sq, e)
        level.wall(sq[0], sq[1], e, door=True)
        made += 1
    return made


def _door_pairs(level, owner, sqs, i, target, loose):
    pairs = []
    for c in sqs:
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if n in target and n in level.F and owner.get(n) != i:
                sq, e = r.edge_between(c, n)
                if not has_edge(level, sq, e):
                    continue
                ok = _passable if not loose else _clearable
                if not (ok(level, c) and ok(level, n)):
                    continue
                if any(level.is_door(t) or "WindowW" in level.props.get(t, {}) or
                       "WindowN" in level.props.get(t, {}) for t in level.tiles(*sq)
                       if e in r.edges_of(t, level.props)):
                    continue
                pairs.append((c, n, sq, e))
    return pairs


def _clearable(level: r.Level, c) -> bool:
    """Free, or only furniture in the way (never stairs)."""
    return not any(r.kind_of(t, level.props) == "stairs" for t in level.tiles(*c))


def _sheet(t):
    return t.rsplit("_", 1)[0]


def _clear_furniture(level: r.Level, c, depth=3) -> None:
    """Take the furniture off a square, with the squares of the same piece (same sheet,
    next door) so no half bed or half counter is left."""
    here = level.tiles(*c)
    gone = {_sheet(t) for t in here if r.kind_of(t, level.props) == "furniture"}
    if not gone:
        return
    level.setv(c[0], c[1], [t for t in here if r.kind_of(t, level.props) != "furniture"])
    if depth:
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if n in level.F and any(r.kind_of(t, level.props) == "furniture" and _sheet(t) in gone
                                    for t in level.tiles(*n)):
                _clear_furniture(level, n, depth - 1)


def _passable(level: r.Level, c) -> bool:
    for t in level.tiles(*c):
        k = r.kind_of(t, level.props)
        if k in ("furniture", "stairs"):
            return False
    return True


def _outer_door(level: r.Level, sqs: set):
    """A door in an outer wall of a ground-floor room nothing inside reaches."""
    pairs = []
    for c in sqs:
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if n in level.F or not level.tiles(*n):
                continue
            sq, e = r.edge_between(c, n)
            if has_edge(level, sq, e) and _passable(level, c) and _passable(level, n) and not any(
                    level.is_door(t) or "WindowW" in level.props.get(t, {}) or "WindowN" in level.props.get(t, {})
                    for t in level.tiles(*sq) if e in r.edges_of(t, level.props)):
                pairs.append((c, n, sq, e))
    if not pairs:
        return None
    mx = sum(c[0] for c, *_ in pairs) / len(pairs)
    my = sum(c[1] for c, *_ in pairs) / len(pairs)
    return min(pairs, key=lambda p: (abs(p[0][0] - mx) + abs(p[0][1] - my), p[0]))
