"""Walk the caves in the lot data: what can be reached from where.

    py -3 -I tools/cave_walk.py            report connected pieces of z=-3 cave

Loads every cell holding an sgf_ room at z=-3, takes every walkable square
there (floor, cave floor or stairs), and joins neighbours unless a wall
stands on the edge between them (walls sit on a square's north or west
edge). Prints the connected pieces by size, and which hold a way up (a
stair). A piece with no stair can only be walked into from another piece.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
Z = -3
WALK = ("floors_", "carpentry_02_", "blends_", "fixtures_stairs_")
WALL_W = ("industry_01_000", "industry_01_002")
WALL_N = ("industry_01_001", "industry_01_002")


def load() -> tuple[set, set, set, set]:
    walk, wall_w, wall_n, stairs = set(), set(), set(), set()
    for hp in p.LIVE.glob("*.lotheader"):
        data = hp.read_bytes()
        if b"sgf_" not in data:
            continue
        h = p.read_header(hp)
        if h["lo"] > Z:
            continue
        cx, cy = map(int, hp.stem.split("_"))
        sq = p.read_pack(p.LIVE / f"world_{hp.stem}.lotpack", h["lo"], h["hi"])
        sq.pop("__version__", None)
        names = h["names"]
        for (x, y, z), v in sq.items():
            if z != Z or not isinstance(v, list):
                continue
            ts = [names[i] for i in v[1:] if i < len(names)]
            X, Y = cx * 256 + x, cy * 256 + y
            if any(t.startswith(WALK) for t in ts):
                walk.add((X, Y))
            if any(t.startswith("fixtures_stairs") for t in ts):
                stairs.add((X, Y))
            if any(t in WALL_W for t in ts):
                wall_w.add((X, Y))
            if any(t in WALL_N for t in ts):
                wall_n.add((X, Y))
    return walk, wall_w, wall_n, stairs


def pieces(walk, wall_w, wall_n) -> list[set]:
    seen, out = set(), []
    for s in walk:
        if s in seen:
            continue
        comp, stack = {s}, [s]
        seen.add(s)
        while stack:
            x, y = stack.pop()
            for nx, ny, blocked in ((x + 1, y, (x + 1, y) in wall_w), (x - 1, y, (x, y) in wall_w),
                                    (x, y + 1, (x, y + 1) in wall_n), (x, y - 1, (x, y) in wall_n)):
                n = (nx, ny)
                if n in walk and n not in seen and not blocked:
                    seen.add(n)
                    comp.add(n)
                    stack.append(n)
        out.append(comp)
    return sorted(out, key=len, reverse=True)


def fix(comps, stairs) -> int:
    """Open the wall between each piece with no way up and a piece with one,
    where they touch across a single walled edge."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import add_breaches as ab
    import add_underground as ug
    if ug.pz_running():
        raise SystemExit("Project Zomboid is running; nothing written")
    big = set().union(*[c for c in comps if c & stairs])
    W = ab.World(p.LIVE)
    opened = 0
    for c in comps:
        if c & stairs:
            continue
        for x, y in c:
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if (nx, ny) not in big:
                    continue
                if nx == x + 1:
                    W.strip_wall(nx, ny, Z, "W")
                elif nx == x - 1:
                    W.strip_wall(x, y, Z, "W")
                elif ny == y + 1:
                    W.strip_wall(nx, ny, Z, "N")
                else:
                    W.strip_wall(x, y, Z, "N")
                opened += 1
    # Pieces that do not touch: cut a short passage through the rock (empty
    # squares, or squares holding only rock walls) to the nearest connected
    # cave, up to 16 tiles.
    cut: set = set()
    for c in comps:
        if c & stairs or any((x + a, y + b) in big for x, y in c for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            continue
        prev = {s: None for s in c}
        frontier = list(c)
        hit = None
        for _ in range(16):
            nxt = []
            for s in frontier:
                for n in ((s[0] + 1, s[1]), (s[0] - 1, s[1]), (s[0], s[1] + 1), (s[0], s[1] - 1)):
                    if n in prev:
                        continue
                    if n in big:
                        prev[n] = s
                        hit = n
                        break
                    ts = W.tiles(n[0], n[1], Z)
                    if ab.allowed(*n) and (not ts or all(t.startswith("industry_01_0") for t in ts)):
                        prev[n] = s
                        nxt.append(n)
                if hit:
                    break
            if hit or not nxt:
                break
            frontier = nxt
        if not hit:
            continue
        s = prev[hit]
        while s is not None and s not in c:
            cut.add(s)
            s = prev[s]
    for x, y in cut:
        W.put(x, y, Z, [ab.FLOOR_CAVE])
    joined = set(cut)
    for c in comps:
        joined |= c if not c & stairs else set()
    for x, y in cut:
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) in big or (nx, ny) in joined:
                if nx == x + 1:
                    W.strip_wall(nx, ny, Z, "W")
                elif nx == x - 1:
                    W.strip_wall(x, y, Z, "W")
                elif ny == y + 1:
                    W.strip_wall(nx, ny, Z, "N")
                else:
                    W.strip_wall(x, y, Z, "N")
    if cut:
        open_set = cut | {(x + a, y + b) for x, y in cut for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))
                          if ab.walkable(W, x + a, y + b, Z)}
        ab.walls(W, Z, cut, open_set)
        W.room("sgf_caveleg", Z, cut)
    opened += len(cut)
    import time
    backup = ROOT / "output" / "lot_backups" / ("cave_walk_" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(parents=True)
    W.write(backup)
    return opened


def main() -> None:
    walk, wall_w, wall_n, stairs = load()
    comps = pieces(walk, wall_w, wall_n)
    if "--fix" in sys.argv:
        print("walls opened:", fix(comps, stairs))
        walk, wall_w, wall_n, stairs = load()
        comps = pieces(walk, wall_w, wall_n)
    with_stair = [c for c in comps if c & stairs]
    no_stair = [c for c in comps if not c & stairs]
    print(f"walkable squares at z={Z}: {len(walk)}; connected pieces: {len(comps)}")
    print("largest pieces (squares, stairs in it):", [(len(c), len(c & stairs)) for c in comps[:12]])
    print(f"pieces with a way up: {len(with_stair)} holding {sum(map(len, with_stair))} squares")
    print(f"pieces with no way up: {len(no_stair)} holding {sum(map(len, no_stair))} squares; "
          f"sizes {Counter(min(len(c), 1000) // 50 * 50 for c in no_stair).most_common(8)}")
    json.dump([[list(sorted(c))[0], len(c)] for c in no_stair], open(ROOT / "output" / "restamp" / "cave_unreached.json", "w"))


if __name__ == "__main__":
    main()
