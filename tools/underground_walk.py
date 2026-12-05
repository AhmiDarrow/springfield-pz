"""Walk down from every stair that opens on the surface: how deep does each one reach?

    python tools/underground_walk.py <map folder> [--cells 226_173,...]     exit 1 if a way down stops short

A square is stood on when it holds a tile. A step to a neighbour on the same level is
barred by a wall on the edge between them (walls stand on a square's west or north
edge). A flight is three stair squares on the lower level: north stairs
(fixtures_stairs_01_8, 9, 10: bottom, middle, top) leave their top square to the north,
one level up; west stairs (0, 1, 2) leave it to the west. The square a flight comes up
on must exist, or the flight leads nowhere: tools/cave_walk.py counted any stair as a
way up, so a missing level between a mouth and its cave went unseen.

Per cell only: a mouth's own cell holds its stairs and the head of its cave.
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

TOP = {"fixtures_stairs_01_10": (0, -1), "fixtures_stairs_01_2": (-1, 0)}   # top piece: the way off it, upward
STAIRS = "fixtures_stairs_01_"
WEST = {"cave_sgf_01_3", "cave_sgf_01_16", "industry_bunker_01_24", "industry_01_0", "walls_commercial_01_48", "walls_commercial_01_64"}
NORTH = {"cave_sgf_01_4", "cave_sgf_01_17", "industry_bunker_01_25", "industry_01_1", "walls_commercial_01_49", "walls_commercial_01_65"}
BOTH = {"cave_sgf_01_5", "cave_sgf_01_18", "industry_bunker_01_26", "industry_01_2", "walls_commercial_01_50"}


def walk(header: dict, squares: dict) -> list[dict]:
    """One entry per flight that opens on the surface: where, and the lowest level reached."""
    names = header["names"]
    tiles = {k: {names[t] for t in v[1:]} for k, v in squares.items() if isinstance(k, tuple) and len(v) > 1}

    def barred(a, b) -> bool:
        (ax, ay, z), (bx, by, _) = a, b
        hi = a if (ax, ay) > (bx, by) else b                 # the square whose west/north edge is crossed
        t = tiles.get(hi, ())
        return bool(t & BOTH or t & (WEST if ax != bx else NORTH))

    def steps(k):
        x, y, z = k
        t = tiles[k]
        on_stair = any(n.startswith(STAIRS) for n in t)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (x + dx, y + dy, z)
            if n in tiles and not barred(k, n):
                yield n
            # onto a flight's top piece from the level above: the square below-and-beyond is the stair
            below = (x + dx, y + dy, z - 1)
            off = next((TOP[s] for s in tiles.get(below, ()) if s in TOP), None)
            if off == (-dx, -dy) and n not in tiles:
                yield below
        if on_stair:
            for s in t:
                if s in TOP:
                    up = (x + TOP[s][0], y + TOP[s][1], z + 1)
                    if up in tiles:
                        yield up

    ours = {(x, y, r["z"]) for r in header["rooms"] if r["z"] < 0 and r["name"].startswith("sgf_")
            for rx, ry, rw, rh in r["rects"] for x in range(rx, rx + rw) for y in range(ry, ry + rh)}
    out = []
    seen_tops = set()
    for k, t in sorted(tiles.items()):
        top = next((TOP[s] for s in t if s in TOP), None)
        if top is None or k[2] != -1:
            continue
        x, y, z = k
        if (x, y, 0) in tiles:                                # no opening over it
            continue
        start = (x + top[0], y + top[1], 0)
        if start not in tiles or k in seen_tops:
            continue
        seen_tops.add(k)
        seen, todo, low = {start}, deque([start]), 0
        while todo:
            cur = todo.popleft()
            low = min(low, cur[2])
            for n in steps(cur):
                if n not in seen and n[2] <= 0 and (n[2] < 0 or abs(n[0] - x) + abs(n[1] - y) < 6):
                    seen.add(n)
                    todo.append(n)
        if not any(s in ours for s in seen):                  # a house's own basement
            continue
        out.append({"top": k, "lowest": low, "squares": sum(1 for s in seen if s[2] < 0)})
    return out


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    only = set(args[args.index("--cells") + 1].split(",")) if "--cells" in args else None
    short = 0
    for head in sorted(folder.glob("*.lotheader")):
        if only is not None and head.stem not in only:
            continue
        header = p.read_header(head)
        if header["lo"] >= 0:
            continue
        squares = p.read_pack(folder / f"world_{head.stem}.lotpack", header["lo"], header["hi"])
        squares.pop("__version__")
        for e in walk(header, squares):
            stops = e["lowest"] > header["lo"]
            short += stops
            print(f"{head.stem} stair at {e['top'][:2]}: reaches level {e['lowest']} of {header['lo']}, "
                  f"{e['squares']} squares{'  STOPS SHORT' if stops else ''}")
    return 1 if short else 0


if __name__ == "__main__":
    sys.exit(main())
