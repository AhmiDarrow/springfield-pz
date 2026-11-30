"""Five secret ways into the caves, from the basements of five houses on a pentagram.

    py -3 -I tools/add_breaches.py --plan     work out all five, draw them, write nothing
    py -3 -I tools/add_breaches.py --write    build them into the live Workshop map

Lore: five ordinary houses stand at the points of a five-pointed star laid
over Springfield (tools/pentagram.py, output/restamp/pentagram.json). Each
has a cellar with one wall broken out into a rough rock pocket, and a stair
in the pocket down to a passage that wanders to the cave network at z=-3.
The real entrances stay as they are; these are the other ways in.

Built the way the network is (add_underground / add_cave_links /
add_deep_leg): bunker floor and walls in the cellar, cave floor
(carpentry_02_056) and rock walls (industry_01_000/001/002) in the pocket
and passage, the passage radius squeezing and opening like the legs, and the
network's scratched floor marks with a bulb. Rooms are sgf_breach (cellar
and pocket, z=-1) and sgf_caveleg (passage, z=-3), so every sgf_ protection
covers them, and a house over an sgf_ room is never restamped.

Nothing is written over anything: the cellar, pocket and passage only take
squares that are empty on their level, and the passage stops where it meets
the network's own floor.
"""
from __future__ import annotations

import json
import math
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "restamp"
NONE = 0xFFFFFFFF
SIDE = 256
FLOOR_CAVE = "carpentry_02_056"
FLOOR_CELLAR = "floors_interior_tilesandwood_01_18"
WALL = {"W": "industry_01_000", "N": "industry_01_001", "NW": "industry_01_002"}
STAIR_N = ("fixtures_stairs_01_010", "fixtures_stairs_01_009", "fixtures_stairs_01_008")
LIGHT = "lighting_indoor_01_000"
CRATE = "furniture_storage_02_016"
RUBBLE = ("d_generic_1_12", "d_generic_1_11", "d_generic_1_15", "d_generic_1_8", "d_trash_1_1",
          "damaged_objects_01_14")
WALKABLE = ("floors_", "carpentry_02_", "blends_", "fixtures_stairs_")
# The network's own scratched marks (add_cave_links PATTERNS["star"] etc).
STAR = {(0, -2), (-1, -1), (1, -1), (-2, 0), (0, 0), (2, 0), (-1, 1), (1, 1), (-2, 2), (2, 2), (0, 3), (1, 4)}
CITY = (160, 156, 241, 237)


class World:
    """Lot cells loaded on demand, edited square by square, written together."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.cells: dict = {}

    def cell(self, ck):
        if ck not in self.cells:
            hp = self.folder / f"{ck[0]}_{ck[1]}.lotheader"
            if not hp.exists():
                self.cells[ck] = None
            else:
                h = p.read_header(hp)
                sq = p.read_pack(self.folder / f"world_{ck[0]}_{ck[1]}.lotpack", h["lo"], h["hi"])
                ver = sq.pop("__version__")
                self.cells[ck] = {"h": h, "sq": sq, "ver": ver,
                                  "lookup": {n: i for i, n in enumerate(h["names"])},
                                  "rooms": [], "changed": False}
        return self.cells[ck]

    def tiles(self, X, Y, z) -> list[str]:
        c = self.cell((X // SIDE, Y // SIDE))
        if not c:
            return []
        v = c["sq"].get((X % SIDE, Y % SIDE, z))
        return [c["h"]["names"][i] for i in v[1:]] if v else []

    def _idx(self, c, t):
        if t not in c["lookup"]:
            c["lookup"][t] = len(c["h"]["names"])
            c["h"]["names"].append(t)
        return c["lookup"][t]

    def put(self, X, Y, z, tiles: list[str], room=NONE) -> None:
        c = self.cell((X // SIDE, Y // SIDE))
        c["sq"][(X % SIDE, Y % SIDE, z)] = [room] + [self._idx(c, t) for t in tiles]
        c["h"]["lo"] = min(c["h"]["lo"], z)
        c["changed"] = True

    def add(self, X, Y, z, tile: str) -> None:
        c = self.cell((X // SIDE, Y // SIDE))
        v = c["sq"].get((X % SIDE, Y % SIDE, z))
        if not v:
            self.put(X, Y, z, [tile])
            return
        v.append(self._idx(c, tile))
        c["changed"] = True

    def punch(self, X, Y, z) -> None:
        c = self.cell((X // SIDE, Y // SIDE))
        c["sq"].pop((X % SIDE, Y % SIDE, z), None)
        c["changed"] = True

    def room(self, name: str, z: int, squares: set) -> None:
        """One building per cell holding the rooms of these squares."""
        by: dict = {}
        for X, Y in squares:
            by.setdefault((X // SIDE, Y // SIDE), set()).add((X % SIDE, Y % SIDE))
        for ck, local in by.items():
            c = self.cell(ck)
            rects = runs(local)
            ids = []
            for start in range(0, len(rects), 80):
                rid = len(c["h"]["rooms"])
                ids.append(rid)
                chunk = rects[start:start + 80]
                c["h"]["rooms"].append({"name": name, "z": z, "rects": chunk, "objects": []})
                for x, y, w, hh in chunk:
                    for i in range(w):
                        for j in range(hh):
                            v = c["sq"].get((x + i, y + j, z))
                            if v:
                                v[0] = rid
            c["h"]["buildings"].append(ids)
            c["changed"] = True

    def strip_wall(self, X, Y, z, side: str) -> None:
        """Take the side ('W' or 'N') off a rock wall on this square."""
        c = self.cell((X // SIDE, Y // SIDE))
        v = c["sq"].get((X % SIDE, Y % SIDE, z))
        if not v:
            return
        names = c["h"]["names"]
        out = [v[0]]
        for t in v[1:]:
            n = names[t]
            if n == WALL["NW"]:
                out.append(self._idx(c, WALL["N"] if side == "W" else WALL["W"]))
            elif (n == WALL["W"] and side == "W") or (n == WALL["N"] and side == "N"):
                continue
            else:
                out.append(t)
        c["sq"][(X % SIDE, Y % SIDE, z)] = out
        c["changed"] = True

    def write(self, backup: Path | None) -> list:
        written = []
        for ck, c in self.cells.items():
            if not c or not c["changed"]:
                continue
            hn, pn = f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"
            if backup:
                for n in (hn, pn):
                    shutil.copy2(self.folder / n, backup / n)
            p.save_bytes(self.folder / hn, p.write_header(c["h"]))
            p.write_pack(self.folder / pn, c["ver"], c["h"]["lo"], c["h"]["hi"], c["sq"])
            written.append(ck)
        return written


def runs(tiles: set) -> list:
    by_y: dict = {}
    for x, y in tiles:
        by_y.setdefault(y, []).append(x)
    rects = []
    for y, xs in sorted(by_y.items()):
        xs = sorted(set(xs))
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            rects.append((start, y, prev - start + 1, 1))
            start = prev = x
        rects.append((start, y, prev - start + 1, 1))
    return rects


def allowed(X, Y) -> bool:
    cx, cy = X // SIDE, Y // SIDE
    if not (CITY[0] <= cx <= CITY[2] and CITY[1] <= cy <= CITY[3]):
        return False
    if cx == 226 and cy == 173 and X % SIDE >= 160:
        return False  # the sealed wing and the lab
    return True


def walkable(W: World, X, Y, z) -> bool:
    return any(t.startswith(WALKABLE) for t in W.tiles(X, Y, z))


def floor_only(W: World, X, Y, z) -> bool:
    ts = W.tiles(X, Y, z)
    return bool(ts) and all(t.startswith(("floors_", "blends_", "carpentry_02_")) for t in ts)


def cave_radius(dist: float, seed: float) -> float:
    squeeze = math.sin(dist / 17.0 + seed)
    chamber = math.sin(dist / 41.0 + seed * 0.37)
    radius = 2.35 + 0.95 * chamber + 0.35 * squeeze
    if squeeze > 0.86:
        radius = 1.15
    elif chamber > 0.92:
        radius = 4.2
    return max(1.15, min(4.4, radius))


def disk(X, Y, radius, into: set) -> None:
    ir = int(math.ceil(radius))
    for dy in range(-ir, ir + 1):
        for dx in range(-ir, ir + 1):
            if dx * dx + dy * dy <= radius * radius + 0.01 and allowed(X + dx, Y + dy):
                into.add((X + dx, Y + dy))


def wander(x0, y0, x1, y1, seed) -> list:
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    steps = max(1, int(round(length)))
    px, py = -dy / length, dx / length
    waves = max(2.0, length / 650.0)
    # The legs swing up to 58 tiles either side over kilometres; a short
    # passage swings in proportion, or a 50-tile run would loop for 400.
    swing = min(1.0, length / 650.0)
    acc, raw = 0.0, []
    for i in range(steps + 1):
        unit = ((i * 1103515245 + seed * 12345) & 0x7FFFFFFF) / 0x7FFFFFFF
        acc = acc * 0.86 + (unit * 2 - 1) * 0.14
        raw.append(acc)
    pts = []
    for i in range(steps + 1):
        t = i / steps
        env = math.sin(math.pi * t)
        ang = 0.0 if length < 48 else swing * env * (58 * math.sin(2 * math.pi * t * waves)
                                                     + 22 * math.sin(2 * math.pi * t * waves * 2.35 + 0.7)
                                                     + 8 * raw[i])
        lx, ly = x0 + dx * t, y0 + dy * t
        x, y = lx, ly
        for scale in (1.0, 0.7, 0.4, 0.15, 0.0):
            x, y = lx + px * ang * scale, ly + py * ang * scale
            if allowed(int(round(x)), int(round(y))):
                break
        pts.append((x, y))
    dense = [pts[0]]
    for x, y in pts[1:]:
        x0_, y0_ = dense[-1]
        span = max(abs(x - x0_), abs(y - y0_))
        n = max(1, int(math.ceil(span)))
        for s in range(1, n + 1):
            dense.append((x0_ + (x - x0_) * s / n, y0_ + (y - y0_) * s / n))
    return dense


def bridge(tiles: set) -> None:
    for _ in range(4):
        extra = []
        for x, y in tiles:
            for dx, dy in ((1, 1), (1, -1)):
                if (x + dx, y + dy) in tiles and (x + dx, y) not in tiles and (x, y + dy) not in tiles:
                    extra.append((x + dx, y) if allowed(x + dx, y) else (x, y + dy))
        if not extra:
            return
        tiles.update(extra)


def walls(W: World, z: int, floors: set, open_set: set) -> None:
    """Rock on every edge between a new floor and solid ground (walls sit on
    a square's north and west edges; an east or south wall goes on the next
    square, unless that square is already open)."""
    edges: dict = {}
    for X, Y in floors:
        for (nx, ny), (ex, ey, d) in (((X - 1, Y), (X, Y, "W")), ((X, Y - 1), (X, Y, "N")),
                                      ((X + 1, Y), (X + 1, Y, "W")), ((X, Y + 1), (X, Y + 1, "N"))):
            if (nx, ny) in open_set:
                continue
            if (ex, ey) != (X, Y) and (ex, ey) in open_set:
                continue
            edges.setdefault((ex, ey), set()).add(d)
    for (X, Y), dirs in edges.items():
        W.add(X, Y, z, WALL["NW"] if dirs == {"N", "W"} else WALL["N"] if "N" in dirs else WALL["W"])


def house_at(W: World, hx: int, hy: int):
    """The house building nearest a point: its ground squares, world tiles."""
    best = None
    for cx in range(hx // SIDE - 1, hx // SIDE + 2):
        for cy in range(hy // SIDE - 1, hy // SIDE + 2):
            c = W.cell((cx, cy))
            if not c:
                continue
            h = c["h"]
            for ids in h["buildings"]:
                rs = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
                if "bedroom" not in {r["name"] for r in rs}:
                    continue
                g = {(cx * SIDE + x, cy * SIDE + y) for r in rs if r["z"] == 0 for x, y in p.cells_of(r["rects"])}
                if not g:
                    continue
                mx = sum(a for a, _ in g) / len(g)
                my = sum(b for _, b in g) / len(g)
                d = math.hypot(mx - hx, my - hy)
                if best is None or d < best[0]:
                    best = (d, g)
    return best[1] if best else None


def plan_point(W: World, point: dict, n: int, houses: list) -> dict | None:
    """The house the star picked, else the other houses within 200 tiles of
    the star point, those nearest a cave first, until one has room."""
    sx, sy = point["star"]
    caves = point["_caves"]
    tried = [tuple(point["house"])]
    others = sorted((h for h in houses if math.hypot(h[0] - sx, h[1] - sy) <= 200),
                    key=lambda h: min((c[0] - h[0]) ** 2 + (c[1] - h[1]) ** 2 for c in caves[::40]))
    for h in tried + [(int(h[0]), int(h[1])) for h in others[:25]]:
        b = plan_one(W, dict(point, house=[h[0], h[1]]), n)
        if b:
            return b
    return None


def plan_one(W: World, point: dict, n: int) -> dict | None:
    hx, hy = point["house"]
    ground = house_at(W, hx, hy)
    if not ground:
        return None
    # A stair column: landing + three squares of bare floor in the house, the
    # cellar below (7 x 8 around it) empty and inside one cell.
    for sx, sy in sorted(ground, key=lambda c: math.hypot(c[0] - hx, c[1] - hy)):
        col = [(sx, sy + i) for i in range(4)]
        if not all(c in ground and floor_only(W, c[0], c[1], 0) for c in col):
            continue
        cellar = {(x, y) for x in range(sx - 3, sx + 4) for y in range(sy - 1, sy + 7)}
        if any(W.tiles(x, y, -1) for x, y in cellar):
            continue
        if len({(x // SIDE, y // SIDE) for x, y in cellar}) > 1:
            continue
        break
    else:
        return None
    # The breach faces the network: the nearest walkable cave square at z=-3.
    caves = point["_caves"]
    tx, ty = min(caves, key=lambda c: (c[0] - sx) ** 2 + (c[1] - sy) ** 2)
    dx, dy = tx - sx, ty - sy
    side = ("E" if dx > 0 else "W") if abs(dx) >= abs(dy) else ("S" if dy > 0 else "N")
    x0, x1, y0, y1 = sx - 3, sx + 3, sy - 1, sy + 6
    # Pocket: a rough bulge just past the broken wall, big enough for the
    # stair down (1 x 4) and a step either side.
    if side == "E":
        gap = [(x1 + 1, sy + 2), (x1 + 1, sy + 3)]
        ps = (x1 + 4, sy + 1)
    elif side == "W":
        gap = [(x0 - 1, sy + 2), (x0 - 1, sy + 3)]
        ps = (x0 - 4, sy + 1)
    elif side == "S":
        gap = [(sx + 1, y1 + 1), (sx + 2, y1 + 1)]
        ps = (sx + 2, y1 + 3)
    else:
        gap = [(sx + 1, y0 - 1), (sx + 2, y0 - 1)]
        ps = (sx + 2, y0 - 7)
    pocket: set = set(gap)
    disk(ps[0], ps[1] + 2, 3.2, pocket)
    pocket |= {(ps[0] + ddx, ps[1] + i) for i in range(5) for ddx in (-1, 0, 1)}
    # The connecting squares between the gap and the pocket.
    gx, gy = gap[0]
    for i in range(6):
        for (ax, ay) in gap:
            pocket.add((ax + (i if side == "E" else -i if side == "W" else 0),
                        ay + (i if side == "S" else -i if side == "N" else 0)))
    pocket -= cellar
    if any(W.tiles(x, y, -1) for x, y in pocket) or not all(allowed(x, y) for x, y in pocket):
        return None
    down = (ps[0], ps[1])                       # landing at z=-1; stair below runs south
    foot = (ps[0], ps[1] + 3)                   # bottom of the stair at z=-3
    seed = 9000 + n * 131
    path = wander(foot[0], foot[1], tx, ty, seed) if math.hypot(tx - foot[0], ty - foot[1]) > 2 else [foot]
    lengths = [0.0]
    for i in range(1, len(path)):
        lengths.append(lengths[-1] + math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]))
    tunnel: set = set()
    for i, (x, y) in enumerate(path):
        disk(int(round(x)), int(round(y)), cave_radius(lengths[i], seed % 97), tunnel)
    tunnel |= {(down[0] + ddx, down[1] + i) for i in range(5) for ddx in (-1, 0, 1)}
    bridge(tunnel)
    # Where the passage meets the network: the network's own floor stays as
    # it is; a square holding only its rock wall (the edge of a leg) becomes
    # passage, so the two join. Anything else already there is left alone.
    fresh = set()
    for x, y in tunnel:
        ts = W.tiles(x, y, -3)
        if not ts or all(t.startswith("industry_01_0") for t in ts):
            fresh.add((x, y))
    joins = {(x + a, y + b) for x, y in fresh for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))
             if (x + a, y + b) not in fresh and walkable(W, x + a, y + b, -3)}
    if not joins:
        return None
    marks = []
    last = len(path) - 1
    if last > 40:
        for frac in (0.25, 0.5, 0.75):
            mx, my = path[int(frac * last)]
            marks.append((int(round(mx)), int(round(my))))
    return {"house": [hx, hy], "stair": [sx, sy], "cellar": sorted(cellar), "pocket": sorted(pocket),
            "gap": gap, "down": list(down), "tunnel": sorted(fresh), "marks": marks, "target": [tx, ty],
            "side": side, "length": round(lengths[-1])}


def build(W: World, b: dict, n: int) -> None:
    sx, sy = b["stair"]
    cellar = {tuple(c) for c in b["cellar"]}
    pocket = {tuple(c) for c in b["pocket"]}
    gap = {tuple(c) for c in b["gap"]}
    tunnel = {tuple(c) for c in b["tunnel"]}
    dx_, dy_ = b["down"]
    # House floor opens above the stair; the stair climbs north to the landing.
    for i in (1, 2, 3):
        W.punch(sx, sy + i, 0)
    for x, y in cellar:
        W.put(x, y, -1, [FLOOR_CELLAR])
    for i in range(3):
        W.add(sx, sy + 1 + i, -1, STAIR_N[i])
    for x, y in pocket:
        W.put(x, y, -1, [FLOOR_CAVE])
    # The pocket's stair goes down to z=-3; its floor at -1 opens above it.
    shaft = {(dx_, dy_ + i) for i in (1, 2, 3)}
    for x, y in shaft:
        W.punch(x, y, -1)
    # Cellar and pocket walls against both together: where the pocket meets
    # the cellar there is no wall, and that is the breach.
    walls(W, -1, cellar | (pocket - shaft), cellar | pocket)
    # The broken-out wall: the cellar wall on the gap stays open, with rubble.
    for i, (x, y) in enumerate(sorted(gap)):
        W.add(x, y, -1, RUBBLE[(n + i) % len(RUBBLE)])
    for i, (x, y) in enumerate(sorted(pocket)[:6:2]):
        W.add(x, y, -1, RUBBLE[(n + i + 2) % len(RUBBLE)])
    W.add(sx + 2, sy + 5, -1, CRATE)
    W.add(sx - 2, sy + 2, -1, LIGHT)
    # The passage at z=-3.
    for x, y in tunnel:
        W.put(x, y, -3, [FLOOR_CAVE])
    for i in range(3):
        W.add(dx_, dy_ + 1 + i, -3, STAIR_N[i]) if (dx_, dy_ + 1 + i) in tunnel else None
    # Open the network's wall where the passage joins it.
    for x, y in tunnel:
        for ax, ay in ((1, 0), (0, 1)):
            nb = (x + ax, y + ay)
            if nb not in tunnel and walkable(W, nb[0], nb[1], -3):
                W.strip_wall(nb[0], nb[1], -3, "W" if ax else "N")
        for ax, ay, side in ((-1, 0, "W"), (0, -1, "N")):
            nb = (x + ax, y + ay)
            if nb not in tunnel and walkable(W, nb[0], nb[1], -3):
                W.strip_wall(x, y, -3, side)
    open_m3 = tunnel | {(x + ax, y + ay) for x, y in tunnel for ax, ay in ((1, 0), (-1, 0), (0, 1), (0, -1))
                        if walkable(W, x + ax, y + ay, -3)}
    walls(W, -3, tunnel, open_m3)
    for mx, my in b["marks"]:
        hit = 0
        for ox, oy in STAR:
            if (mx + ox, my + oy) in tunnel:
                W.put(mx + ox, my + oy, -3, [FLOOR_CELLAR] + [t for t in W.tiles(mx + ox, my + oy, -3)
                                                               if not t.startswith(("floors_", "carpentry_02_"))])
                hit += 1
        if hit >= 5 and (mx, my) in tunnel:
            W.add(mx, my, -3, LIGHT)
    W.room("sgf_breach", -1, cellar | pocket)
    W.room("sgf_caveleg", -3, tunnel)


def main(argv: list[str]) -> int:
    write = "--write" in argv
    star = json.loads((OUT / "pentagram.json").read_text())
    caves3 = [(x, y) for x, y, z in json.loads((OUT / "cave_squares.json").read_text()) if z == -3]
    if write:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("Project Zomboid is running; nothing written")
    W = World(p.LIVE)
    import pentagram  # its cache is {"key", "points"} now, not a bare list (full post run 2026-11-22)
    houses = pentagram.houses(p.LIVE).tolist()
    plans = []
    for n, pt in enumerate(star["points"]):
        pt["_caves"] = caves3
        b = plan_point(W, pt, n, houses)
        if b is None:
            print(f"point {n} {pt['cell']}: no stair column or cellar space found")
            return 1
        plans.append(b)
        print(f"point {n} cell {pt['cell']}: stair {b['stair']}, breach {b['side']}, "
              f"passage {b['length']} tiles ({len(b['tunnel'])} new squares) to {b['target']}")
    (OUT / "breaches.json").write_text(json.dumps(plans))
    if not write:
        return 0
    for n, b in enumerate(plans):
        build(W, b, n)
    backup = ROOT / "output" / "lot_backups" / ("breaches_" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(parents=True)
    written = W.write(backup)
    import restamp_lots as rl
    bad = {ck: rl.verify_cell(p.LIVE, *ck) for ck in written}
    bad = {k: v for k, v in bad.items() if v}
    print(f"wrote {len(written)} cells, backup {backup}, problems: {bad or 'none'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
