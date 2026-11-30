"""Turn the cave legs into natural caverns: chambers, weaving passages, crawlways, camps.

    py -3 -I tools/cave_caverns.py --plan     carve and dress in memory, draw a map, write nothing
    py -3 -I tools/cave_caverns.py --write    build into the live Workshop map

The legs (sgf_caveleg at z=-3) were long single passages. This adds, along
every leg:
  * chambers about every SPACING tiles: an irregular blob of overlapping
    rounded lobes, set off to one side of the leg and joined to it by its
    own short winding passage; from small grottos to halls ~20 tiles across;
  * weaving: some chambers get a second winding passage on to the next
    chamber, so there are parallel ways and loops;
  * crawlways: narrow dead-end squeezes off chambers, ending in a grotto;
  * life: about one chamber in four holds a camp lifted whole from vanilla's
    own campsites (tools/vanilla_camps.py) with candles around it; trash
    and debris everywhere, a bloodstain here and there.
Same rock walls (industry_01_000/001/002) and cave floor (carpentry_02_056)
as the legs. New squares go only where the level is empty, joining the
network by opening its edge walls, never over anything. Rooms are
sgf_cavern (chambers) and sgf_caveleg (passages): every sgf_ protection
covers them. Deterministic: a rerun of --plan gives the same caves.
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_breaches as ab  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "restamp"
Z = -3
SPACING = 90
CANDLES = ("constructedobjects_01_0", "constructedobjects_01_1")
TRASH = ("d_trash_1_1", "d_trash_1_3", "d_trash_1_9", "d_trash_1_11", "d_trash_1_12", "d_trash_1_21",
         "d_trash_1_24", "d_trash_1_25", "d_generic_1_8", "d_generic_1_11", "d_generic_1_12", "d_generic_1_15",
         "damaged_objects_01_14", "damaged_objects_01_26", "brokenglass_1_1")
BLOOD = ("overlay_blood_floor_01_0", "overlay_blood_floor_01_1", "overlay_blood_floor_01_2", "overlay_blood_floor_01_3")
CAMP_OK = ("camping_", "carpentry_", "crafted_", "trash_01", "d_trash", "furniture_seating_outdoor",
           "furniture_tables", "furniture_storage", "constructedobjects", "overlay_grime_floor",
           "appliances_cooking", "furniture_seating_indoor", "boulders")


def h(*vals) -> float:
    """Deterministic 0..1 from integers."""
    x = 0
    for v in vals:
        x = (x * 1000003 + int(v) * 2654435761 + 0x9E3779B9) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return x / 0xFFFFFFFF


def camps() -> list:
    raw = json.loads((OUT / "vanilla_camps.json").read_text())
    good = []
    for c in raw:
        w, hh = c["size"]
        if w > 9 or hh > 9:
            continue
        if all(t.startswith(CAMP_OK) for _, _, ts in c["squares"] for t in ts):
            if any(t.startswith(("camping_", "carpentry_02_7")) for _, _, ts in c["squares"] for t in ts):
                good.append(c)
    return good


def legs() -> list:
    pts = json.loads((OUT / "cave_squares.json").read_text())
    return [(x, y) for x, y, z in pts if z == Z]


def blob(cx, cy, size, seed) -> set:
    out: set = set()
    lobes = 3 + int(h(seed, 1) * 4)
    for k in range(lobes):
        ang = h(seed, 10 + k) * math.tau
        d = h(seed, 20 + k) * size * 0.75
        r = size * (0.45 + 0.4 * h(seed, 30 + k))
        ab.disk(int(round(cx + math.cos(ang) * d)), int(round(cy + math.sin(ang) * d)), r, out)
    ab.disk(int(cx), int(cy), size * 0.55, out)
    return out


def passage(a, b, seed, scale=0.75) -> set:
    path = ab.wander(a[0], a[1], b[0], b[1], seed)
    out: set = set()
    dist = 0.0
    for i, (x, y) in enumerate(path):
        if i:
            dist += math.hypot(x - path[i - 1][0], y - path[i - 1][1])
        ab.disk(int(round(x)), int(round(y)), max(1.15, ab.cave_radius(dist, seed % 89) * scale), out)
    return out


def leg_normal(leg_set: set, x, y):
    near = [(a, b) for a in range(x - 14, x + 15, 2) for b in range(y - 14, y + 15, 2) if (a, b) in leg_set]
    if len(near) < 3:
        return (1.0, 0.0)
    mx = sum(a for a, _ in near) / len(near)
    my = sum(b for _, b in near) / len(near)
    sxx = sum((a - mx) ** 2 for a, _ in near)
    syy = sum((b - my) ** 2 for _, b in near)
    sxy = sum((a - mx) * (b - my) for a, b in near)
    ang = 0.5 * math.atan2(2 * sxy, sxx - syy)          # along the leg
    return (-math.sin(ang), math.cos(ang))               # across it


def strand(a, b, bulge, seed, scale=0.8) -> set:
    """A passage that bows out from a to b and comes back: a quadratic curve
    with its control point pushed `bulge` tiles to one side, plus wobble."""
    ax, ay = a
    bx, by = b
    length = math.hypot(bx - ax, by - ay) or 1.0
    px, py = -(by - ay) / length, (bx - ax) / length
    cx, cy = (ax + bx) / 2 + px * bulge, (ay + by) / 2 + py * bulge
    steps = int(length * 1.6) + 2
    out: set = set()
    dist = 0.0
    prev = None
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * ax + 2 * (1 - t) * t * cx + t * t * bx
        y = (1 - t) ** 2 * ay + 2 * (1 - t) * t * cy + t * t * by
        wob = math.sin(t * math.tau * (2 + 3 * h(seed, 1)) + h(seed, 2) * 6) * 4 * math.sin(math.pi * t)
        x += px * wob
        y += py * wob
        if prev:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        ab.disk(int(round(x)), int(round(y)), max(1.15, ab.cave_radius(dist, seed % 89) * scale), out)
    return out


def plan(W: ab.World) -> dict:
    leg = legs()
    leg_set = set(leg)
    sites = {}
    for x, y in leg:
        g = (x // SPACING, y // SPACING)
        if g not in sites or h(x, y) < h(*sites[g]):
            sites[g] = (x, y)
    sites = sorted(sites.values())
    chambers, links, crawls = [], [], []
    # Rough walls: an alcove every so often along every leg.
    alcoves: set = set()
    for x, y in leg:
        if h(x, y, 41) < 0.0016:
            nx, ny = leg_normal(leg_set, x, y)
            side = 1 if h(x, y, 42) < 0.5 else -1
            d = 3 + h(x, y, 43) * 3
            ab.disk(int(x + nx * side * d), int(y + ny * side * d), 2 + h(x, y, 44) * 2.5, alcoves)
    links.append(alcoves)
    for n, (x, y) in enumerate(sites):
        seed = int(h(x, y, 7) * 1e9)
        nx, ny = leg_normal(leg_set, x, y)
        side = 1 if h(seed, 2) < 0.5 else -1
        on_leg = h(seed, 13) < 0.3                  # the leg itself swells into a room
        off = 0 if on_leg else 10 + h(seed, 3) * 18
        size = 5 + h(seed, 4) ** 1.8 * 11           # mostly middling, a few big halls
        if h(seed, 14) < 0.06:
            size = 18 + h(seed, 15) * 10              # a great hall, 35-55 tiles across
            on_leg = True
            off = 0
        cx, cy = x + nx * side * off, y + ny * side * off
        shape = blob(cx, cy, size, seed)
        if not on_leg:
            shape |= passage((x, y), (cx, cy), seed + 1, 0.6)
        chambers.append({"site": (x, y), "centre": (cx, cy), "size": size, "squares": shape, "seed": seed})
        if h(seed, 5) < 0.4:                      # a crawlway off the chamber, ending in a grotto
            ang = h(seed, 6) * math.tau
            ln = 20 + h(seed, 8) * 45
            ex, ey = cx + math.cos(ang) * ln, cy + math.sin(ang) * ln
            cw = passage((cx, cy), (ex, ey), seed + 2, 0.45)
            ab.disk(int(ex), int(ey), 2.6, cw)
            crawls.append(cw)
    # Braids: between neighbouring sites on a leg, a second strand bows out
    # 25-60 tiles to one side and comes back, so there are two or three ways
    # through instead of one tube.
    for i, (x, y) in enumerate(sites):
        seed = int(h(x, y, 17) * 1e9)
        if h(seed, 1) > 0.6:
            continue
        near = [s for s in sites if 110 < math.hypot(s[0] - x, s[1] - y) < 280]
        if not near:
            continue
        b = min(near, key=lambda s: math.hypot(s[0] - x, s[1] - y))
        bulge = (25 + h(seed, 2) * 35) * (1 if h(seed, 3) < 0.5 else -1)
        links.append(strand((x, y), b, bulge, seed))
    # Weaving: a second way on from a chamber to a nearby chamber.
    for i, a in enumerate(chambers):
        if h(a["seed"], 9) > 0.35:
            continue
        best = None
        for b in chambers[i + 1:i + 12]:
            d = math.hypot(b["centre"][0] - a["centre"][0], b["centre"][1] - a["centre"][1])
            if 60 < d < 320 and (best is None or d < best[0]):
                best = (d, b)
        if best:
            links.append(passage(a["centre"], best[1]["centre"], a["seed"] + 3, 0.7))
    return {"chambers": chambers, "links": links, "crawls": crawls}


def carve(W: ab.World, squares: set) -> set:
    """The squares that are free to carve: empty, or only a leg's edge wall."""
    fresh = set()
    for x, y in squares:
        if not ab.allowed(x, y):
            continue
        ts = W.tiles(x, y, Z)
        if not ts or all(t.startswith("industry_01_0") for t in ts):
            fresh.add((x, y))
    return fresh


def build(W: ab.World, pl: dict, dry: bool) -> dict:
    stats = Counter()
    chamber_sq: set = set()
    passage_sq: set = set()
    for c in pl["chambers"]:
        f = carve(W, c["squares"])
        c["fresh"] = f
        chamber_sq |= f
    for s in pl["links"] + pl["crawls"]:
        passage_sq |= carve(W, s)
    passage_sq -= chamber_sq
    fresh = chamber_sq | passage_sq
    stats["chamber_squares"] = len(chamber_sq)
    stats["passage_squares"] = len(passage_sq)
    stats["chambers"] = len(pl["chambers"])
    stats["links"] = len(pl["links"])
    stats["crawls"] = len(pl["crawls"])
    if dry:
        return stats
    for x, y in fresh:
        W.put(x, y, Z, [ab.FLOOR_CAVE])
    for x, y in fresh:
        for ax, ay in ((1, 0), (0, 1)):
            nb = (x + ax, y + ay)
            if nb not in fresh and ab.walkable(W, nb[0], nb[1], Z):
                W.strip_wall(nb[0], nb[1], Z, "W" if ax else "N")
        for ax, ay, side in ((-1, 0, "W"), (0, -1, "N")):
            nb = (x + ax, y + ay)
            if nb not in fresh and ab.walkable(W, nb[0], nb[1], Z):
                W.strip_wall(x, y, Z, side)
    open_set = fresh | {(x + a, y + b) for x, y in fresh for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))
                        if ab.walkable(W, x + a, y + b, Z)}
    ab.walls(W, Z, fresh, open_set)
    # Life: camps, candles, trash, blood.
    templates = camps()
    for c in pl["chambers"]:
        f = c["fresh"]
        if len(f) < 60:
            continue
        interior = {s for s in f if all((s[0] + a, s[1] + b) in f for a in (-1, 0, 1) for b in (-1, 0, 1))}
        if h(c["seed"], 11) < 0.27 and templates:
            t = templates[int(h(c["seed"], 12) * len(templates))]
            cx, cy = int(c["centre"][0]), int(c["centre"][1])
            placed = False
            for dx, dy in sorted(((a, b) for a in range(-6, 7) for b in range(-6, 7)), key=lambda d: abs(d[0]) + abs(d[1])):
                ox, oy = cx + dx - t["size"][0] // 2, cy + dy - t["size"][1] // 2
                if all((ox + x, oy + y) in interior for x, y, _ in t["squares"]):
                    for x, y, ts in t["squares"]:
                        for tile in ts:
                            W.add(ox + x, oy + y, Z, tile)
                    ring = [(ox + x + a, oy + y + b) for x, y, _ in t["squares"] for a, b in ((2, 0), (-2, 0), (0, 2), (0, -2))]
                    for k, (x, y) in enumerate(ring):
                        if (x, y) in interior and h(x, y, 3) < 0.12:
                            W.add(x, y, Z, CANDLES[k % 2])
                            stats["candles"] += 1
                    stats["camps"] += 1
                    placed = True
                    break
            if not placed:
                stats["camp_no_room"] += 1
        for x, y in f:
            r = h(x, y, 5)
            if r < 0.035:
                W.add(x, y, Z, TRASH[int(h(x, y, 6) * len(TRASH))])
                stats["trash"] += 1
            elif r < 0.039:
                W.add(x, y, Z, BLOOD[int(h(x, y, 7) * len(BLOOD))])
                stats["blood"] += 1
    for x, y in passage_sq:
        if h(x, y, 8) < 0.02:
            W.add(x, y, Z, TRASH[int(h(x, y, 9) * len(TRASH))])
            stats["trash"] += 1
    W.room("sgf_cavern", Z, chamber_sq)
    W.room("sgf_caveleg", Z, passage_sq)
    return stats


def draw(pl: dict, path: Path) -> None:
    from PIL import Image, ImageDraw
    s = 0.04
    ox, oy, pw, ph = p.lots_target.picture_origin()   # the map's northwest corner and size
    img = Image.new("RGB", (int(pw * s), int(ph * s)), (245, 242, 235))
    d = ImageDraw.Draw(img)
    for x, y in legs()[::4]:
        d.point(((x - ox) * s, (y - oy) * s), fill=(90, 70, 140))
    for c in pl["chambers"]:
        x, y = c["centre"][0] - ox, c["centre"][1] - oy
        r = max(1.5, c["size"] * s * 2)
        d.ellipse([x * s - r, y * s - r, x * s + r, y * s + r], fill=(200, 120, 40))
    img.save(path)


def main(argv: list[str]) -> int:
    write = "--write" in argv
    if write:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("Project Zomboid is running; nothing written")
    W = ab.World(p.LIVE)
    t0 = time.time()
    pl = plan(W)
    stats = build(W, pl, dry=not write)
    draw(pl, OUT / "caverns.png")
    print(json.dumps(dict(stats)), f"{time.time() - t0:.0f}s")
    if not write:
        return 0
    backup = ROOT / "output" / "lot_backups" / ("caverns_" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(parents=True)
    written = W.write(backup)
    import restamp_lots as rl
    bad = {ck: rl.verify_cell(p.LIVE, *ck) for ck in written}
    bad = {k: v for k, v in bad.items() if v}
    print(f"wrote {len(written)} cells, backup {backup}, problems: {bad or 'none'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
