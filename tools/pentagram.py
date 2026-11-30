"""Lay a pentagram across Springfield whose five points sit on houses near the caves.

    py -3 -I tools/pentagram.py          search, write output/restamp/pentagram.json, draw it

Lore: five ordinary houses, one at each point of a five-pointed star laid
over the city, each with a basement whose wall has given way into the cave
system. Nobody sees the pattern until they mark all five on a map.

The star is regular. Its centre, radius and turn are searched so that each
point lands on a house (within POINT_SLACK tiles) and each of those houses
is as close as it can be to a cave passage (the sgf_ rooms below ground),
so the breach tunnels stay short. Houses come from the live lot headers:
buildings with a bedroom, two storeys or less, and no sgf_ room.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import wealth  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "restamp"
CAVES = OUT / "cave_squares.json"
POINT_SLACK = 200          # a point may move this far to land on a house
MAX_TUNNEL = 6000          # longest breach passage considered, in tiles
# The star spans the city: centred on the middle of the city cells, at
# least MIN_RADIUS tiles to each point (the city is about 21,000 tiles across).
CENTRE = (51369, 50411)
MIN_RADIUS = 5500
CITY = (160 * 256, 156 * 256, 242 * 256, 238 * 256)   # live city cells 160..241, 156..237


HOUSE_CACHE = OUT / "house_points.json"
CACHE_FORMAT = 2


def city_headers(folder: Path) -> list[Path]:
    """The lot headers of the city cells (lots_target.CITY_CELLS, inclusive), sorted.
    The star lies inside CITY, so the towns' and the country's cells of a metro
    map (about three quarters of its 24,940) are never read."""
    x0, y0, x1, y1 = p.lots_target.CITY_CELLS
    out = []
    for hp in Path(folder).glob("*.lotheader"):
        a, _, b = hp.stem.partition("_")
        if not (a.lstrip("-").isdigit() and b.lstrip("-").isdigit()):
            continue
        cx, cy = int(a), int(b)
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            out.append(hp)
    return sorted(out)


def cache_key(folder: Path, headers: list[Path]) -> dict:
    """What the cached house points were read from: the lots folder and every city
    header's name, size and time. Another map, a regenerated map or any edited
    header gives another key, so an old map's points are never reused."""
    digest = hashlib.sha256()
    for hp in headers:
        st = hp.stat()
        digest.update(f"{hp.name}:{st.st_size}:{st.st_mtime_ns};".encode())
    return {"format": CACHE_FORMAT, "lots": str(Path(folder).resolve()).lower(),
            "cells": list(p.lots_target.CITY_CELLS), "headers": len(headers),
            "digest": digest.hexdigest()}


def houses(folder: Path | None = None, cache: Path | None = None) -> np.ndarray:
    """[x, y, cell x, cell y] of every house the star may land on, in the city cells.
    Cached in house_points.json under cache_key(); a cache with another key, or
    the first format (a bare list, no key), is read again from the lots."""
    folder = Path(folder) if folder is not None else p.LIVE
    cache = cache or HOUSE_CACHE
    headers = city_headers(folder)
    key = cache_key(folder, headers)
    if cache.exists():
        try:
            data = json.loads(cache.read_text())
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("key") == key:
            return np.array(data["points"], dtype=float).reshape(-1, 4)
    pts = []
    for hp in headers:
        cx, cy = map(int, hp.stem.split("_"))
        h = p.read_header(hp)
        for ids in h["buildings"]:
            rs = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
            names = {r["name"] for r in rs}
            if "bedroom" not in names or any(n.startswith("sgf_") for n in names):
                continue
            if len({r["z"] for r in rs if r["z"] >= 0}) > 2:
                continue
            cells = [c for r in rs if r["z"] == 0 for c in p.cells_of(r["rects"])]
            if len(cells) < 40 or len(cells) > 400:
                continue
            x = sum(c[0] for c in cells) / len(cells) + cx * 256
            y = sum(c[1] for c in cells) / len(cells) + cy * 256
            pts.append([round(x, 1), round(y, 1), cx, cy])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"key": key, "points": pts}))
    return np.array(pts, dtype=float).reshape(-1, 4)


def grid_nearest(points: np.ndarray, queries: np.ndarray, size: int = 128) -> tuple[np.ndarray, np.ndarray]:
    """Distance from each query to its nearest point, and that point's index."""
    buckets: dict = {}
    for i, (x, y) in enumerate(points[:, :2]):
        buckets.setdefault((int(x) // size, int(y) // size), []).append(i)
    dist = np.full(len(queries), np.inf)
    idx = np.full(len(queries), -1)
    for q, (x, y) in enumerate(queries):
        bx, by = int(x) // size, int(y) // size
        for ring in range(0, 40):
            cand = []
            for i in range(bx - ring, bx + ring + 1):
                for j in range(by - ring, by + ring + 1):
                    if ring and abs(i - bx) != ring and abs(j - by) != ring:
                        continue
                    cand += buckets.get((i, j), [])
            if cand:
                c = np.array(cand)
                d = np.hypot(points[c, 0] - x, points[c, 1] - y)
                k = int(np.argmin(d))
                if d[k] < dist[q]:
                    dist[q], idx[q] = d[k], c[k]
                if ring * size > dist[q]:
                    break
    return dist, idx


def star(cx: float, cy: float, r: float, turn: float) -> np.ndarray:
    return np.array([[cx + r * math.sin(math.radians(turn + 72 * i)),
                      cy - r * math.cos(math.radians(turn + 72 * i))] for i in range(5)])


def main() -> None:
    if not CAVES.exists():
        raise SystemExit(f"{CAVES} is missing: run tools/cave_squares.py first (after add_cave_links)")
    caves = np.array(json.loads(CAVES.read_text()), dtype=float)
    hs = houses()
    print(f"{len(caves)} cave squares, {len(hs)} houses")
    # Each house's tunnel: distance to the nearest cave square.
    tunnel, _ = grid_nearest(caves[::3], hs[:, :2])
    keep = tunnel < MAX_TUNNEL
    near_caves = hs[keep]
    near_tunnel = tunnel[keep]
    print(f"houses within {MAX_TUNNEL} tiles of a cave: {len(near_caves)}")
    # The best house within POINT_SLACK of any spot, by 64-tile bucket.
    buckets: dict = {}
    for j, (x, y) in enumerate(near_caves[:, :2]):
        buckets.setdefault((int(x) // 64, int(y) // 64), []).append(j)

    def pick(x, y):
        best_j, best_c = None, None
        reach = POINT_SLACK // 64 + 1
        for i in range(int(x) // 64 - reach, int(x) // 64 + reach + 1):
            for k in range(int(y) // 64 - reach, int(y) // 64 + reach + 1):
                for j in buckets.get((i, k), ()):
                    d = math.hypot(near_caves[j, 0] - x, near_caves[j, 1] - y)
                    if d <= POINT_SLACK:
                        c = near_tunnel[j] + 0.2 * d
                        if best_c is None or c < best_c:
                            best_j, best_c = j, c
        return best_j
    centre = CENTRE
    best = None
    for dx in range(-1500, 1501, 250):
        for dy in range(-1500, 1501, 250):
            for r in range(MIN_RADIUS, 9001, 250):
                for turn in range(0, 72, 2):
                    pts = star(centre[0] + dx, centre[1] + dy, r, turn)
                    if not all(CITY[0] < x < CITY[2] and CITY[1] < y < CITY[3] for x, y in pts):
                        continue
                    picks, cost = [], 0.0
                    for x, y in pts:
                        j = pick(x, y)
                        if j is None:
                            cost = None
                            break
                        picks.append(j)
                        cost += near_tunnel[j]
                    if cost is None:
                        continue
                    worst = max(near_tunnel[j] for j in picks)
                    score = cost + 2 * worst
                    if best is None or score < best[0]:
                        best = (score, (centre[0] + dx, centre[1] + dy, r, turn), picks, pts)
    if best is None:
        raise SystemExit("no star lands all five points near houses by the caves")
    score, (cx, cy, r, turn), picks, pts = best
    out = {"centre": [cx, cy], "radius": r, "turn": turn, "points": []}
    for i, j in enumerate(picks):
        x, y, hcx, hcy = near_caves[j]
        out["points"].append({"star": [round(pts[i][0]), round(pts[i][1])], "house": [round(x), round(y)],
                              "cell": [int(hcx), int(hcy)], "tunnel_tiles": round(float(near_tunnel[j])),
                              "tier": wealth.tier(int(x), int(y))})
    (OUT / "pentagram.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    draw(out, caves)


def draw(out, caves) -> None:
    from PIL import Image, ImageDraw
    s = 0.04
    ox, oy, pw, ph = p.lots_target.picture_origin()   # the map's northwest corner and size
    W, H = int(pw * s), int(ph * s)
    img = Image.new("RGB", (W, H), (245, 242, 235))
    d = ImageDraw.Draw(img)
    for x, y, z in caves[::7]:
        d.point(((x - ox) * s, (y - oy) * s), fill=(90, 70, 140) if z <= -3 else (150, 120, 200))
    pts = [((q["star"][0] - ox) * s, (q["star"][1] - oy) * s) for q in out["points"]]
    order = [0, 2, 4, 1, 3, 0]
    d.line([pts[i] for i in order], fill=(170, 20, 20), width=2)
    for q in out["points"]:
        x, y = (q["house"][0] - ox) * s, (q["house"][1] - oy) * s
        d.ellipse([x - 5, y - 5, x + 5, y + 5], outline=(0, 0, 0), width=2)
        d.text((x + 7, y - 6), f"{q['cell'][0]}_{q['cell'][1]} {q['tunnel_tiles']}t", fill=(0, 0, 0))
    img.save(OUT / "pentagram.png")


if __name__ == "__main__":
    main()
