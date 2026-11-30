"""Lay Park Central Square into the lots the way it stood in July 1993.

    py -3 -I tools/build_square.py --plan          draw the plan, count tiles, write nothing
    py -3 -I tools/build_square.py --write         write to output/restamp/lots (a copy)
    py -3 -I tools/build_square.py --write --live  write into the Workshop map

The Square is Lawrence Halprin's plaza (built 1970-74, still in place in
1993; the 2008 redesign never replaced it). Its shapes come from
OpenStreetMap, saved in world tiles in tools/park_central_square_osm.json:

    sunken central plaza       brick, floors_exterior_tilesandstone_01_1
    other paving and paths     brick, floors_exterior_tilesandstone_01_2
    retaining walls, kerbs,    grey concrete, floors_exterior_tilesandstone_01_4
      steps
    grass terraces             blends_natural_01_16
    planting beds (scrub)      grass and ornamental bushes
    fountain basin             water, blends_natural_02_0, edged with the vanilla
                               stone balustrade (fencing_01_104..106), on the east side
    pavilion (northwest)       grey stone pad, corner posts, benches facing in
    trees, lamps               vanilla trees and round outdoor lamps where OSM has them
    flagpoles, sculpture,      three poles on the south edge, a dark steel abstract
      Civil War marker         piece in the southwest, a plaque by the fountain

Only squares inside the plaza outline (OSM way 298458667) that hold KnoxMap's
paving or ground are rewritten; streets, curbs and rooms are left alone. A
curb already on a square is kept. --live backs every changed cell up to
output/lot_backups/restamp/ and refuses while Project Zomboid is running.
Running it again lays the same plan over the same squares.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_square_props as sp  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

OSM = Path(__file__).resolve().parent / "park_central_square_osm.json"
CELL = (202, 185)  # the Square's east cell; the region covers 201..203 x 184..186
OUTLINE_ID = 298458667
NONE = 0xFFFFFFFF

PLAZA = "floors_exterior_tilesandstone_01_1"
PAVING = "floors_exterior_tilesandstone_01_2"
CONCRETE = "floors_exterior_tilesandstone_01_4"
PAD = "floors_exterior_tilesandstone_01_7"
GRASS = "blends_natural_01_16"
WATER = "blends_natural_02_0"
RAIL_N, RAIL_W, RAIL_NW = "fencing_01_104", "fencing_01_105", "fencing_01_106"
TREES = ("vegetation_trees_01_8", "vegetation_trees_01_9", "vegetation_trees_01_10", "vegetation_trees_01_11")
BUSHES = ("vegetation_ornamental_01_8", "vegetation_ornamental_01_9")
LAMP = "lighting_outdoor_01_24"
# Springfield's own pieces (tools/make_square_props.py, sheet square_sgf_01).
POST = sp.name("pav_post")
ROOF = sp.name("pav_roof")
SCULPTURE = sp.name("sculpture")
MARKER = sp.name("marker")
FLAGS = (sp.name("flag_mo"), sp.name("flag_us"), sp.name("flag_bare"))  # west to east, U.S. in the middle
LEDGE = {"high": sp.name("ledge_high"), "mid": sp.name("ledge_mid"), "low": sp.name("ledge_low"),
         "step": sp.name("ledge_step")}
# Halprin's ledges fill the narrow north arm of the basin and step down
# toward the open pool to the south: rows of world y, top to bottom.
LEDGE_ROWS = ((47537, "high"), (47540, "mid"), (47542, "step"), (47544, "low"))
# Two-tile park benches, as vanilla lays them (measured in Kentucky lots):
# facing south _0 then _1 eastward; east _3 then _2 southward; north _4, _5; west _7, _6.
BENCH = {"S": ("furniture_seating_outdoor_01_0", "furniture_seating_outdoor_01_1", (1, 0)),
         "E": ("furniture_seating_outdoor_01_3", "furniture_seating_outdoor_01_2", (0, 1)),
         "N": ("furniture_seating_outdoor_01_4", "furniture_seating_outdoor_01_5", (1, 0)),
         "W": ("furniture_seating_outdoor_01_7", "furniture_seating_outdoor_01_6", (0, 1))}
# Old ground KnoxMap put here; anything else on a square means leave it alone.
REPLACEABLE = ("floors_exterior_tilesandstone_01_", "blends_natural_01_", "fencing_01_40", "fencing_01_41",
               "fencing_01_42", "fencing_01_43", "e_newgrass", "blends_grassoverlays",
               # KnoxMap's stand-in for the OSM fountain node, in the middle of the basin
               "location_community_park_01_48",
               # what this tool lays, so a second run replaces its own work
               WATER, RAIL_N, RAIL_W, RAIL_NW, LAMP, sp.SHEET + "_") + TREES + BUSHES + tuple(
                   v for pair in BENCH.values() for v in pair[:2])
KEEP = ("street_curbs_",)


# ---------------------------------------------------------------- geometry

def inside(pt, poly) -> bool:
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def fill(poly) -> set[tuple[int, int]]:
    xs, ys = [a for a, _ in poly], [b for _, b in poly]
    return {(x, y) for x in range(int(min(xs)) - 1, int(max(xs)) + 2)
            for y in range(int(min(ys)) - 1, int(max(ys)) + 2) if inside((x + 0.5, y + 0.5), poly)}


def line(pts) -> set[tuple[int, int]]:
    out = set()
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        n = max(1, int(max(abs(x2 - x1), abs(y2 - y1)) * 2))
        for i in range(n + 1):
            t = i / n
            out.add((int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t)))
    return out


def tile(pt) -> tuple[int, int]:
    return int(pt[0]), int(pt[1])


# ---------------------------------------------------------------- plan

def layout() -> dict:
    """The Square in world tiles: a floor per tile and the objects on it."""
    data = json.loads(OSM.read_text(encoding="utf-8"))
    ways, nodes = data["ways"], data["nodes"]
    outline = next(w for w in ways if w["id"] == OUTLINE_ID)
    area = fill(outline["pts"])
    floor = {xy: PAVING for xy in area}
    objects: dict[tuple[int, int], list[str]] = {}

    def add(xy, name):
        if xy in area:
            objects.setdefault(xy, []).append(name)

    def tagged(**kw):
        return [w for w in ways if all(w["tags"].get(k) == v for k, v in kw.items())]

    for w in tagged(highway="pedestrian"):
        for xy in fill(w["pts"]) & area:
            floor[xy] = PLAZA
    for w in tagged(landuse="grass") + tagged(natural="scrub"):
        for xy in fill(w["pts"]) & area:
            floor[xy] = GRASS
    for w in tagged(natural="scrub"):
        for i, xy in enumerate(sorted(fill(w["pts"]) & area)):
            if i % 2 == 0:
                add(xy, BUSHES[(xy[0] + xy[1]) % 2])
    for kind in ("retaining_wall", "kerb", "wall"):
        for w in tagged(barrier=kind):
            for xy in line(w["pts"]) & area:
                floor[xy] = CONCRETE
    for w in tagged(highway="steps"):
        for xy in line(w["pts"]) & area:
            floor[xy] = CONCRETE
    water = set()
    for w in tagged(natural="water"):
        water |= fill(w["pts"]) & area
    for xy in water:
        floor[xy] = WATER
    arm_x = min((x for x, y in water if y <= LEDGE_ROWS[0][0]), default=None)
    for x, y in sorted(water):
        if arm_x is None or x < arm_x:
            continue
        for last, kind in LEDGE_ROWS:
            if y <= last:
                add((x, y), LEDGE[kind])
                break
    # Balustrade round the basin: a wall sits on a square's north or west edge.
    for x, y in water:
        n, wst = (x, y - 1) not in water, (x - 1, y) not in water
        if n and wst:
            add((x, y), RAIL_NW)
        elif n:
            add((x, y), RAIL_N)
        elif wst:
            add((x, y), RAIL_W)
        if (x, y + 1) not in water:
            add((x, y + 1), RAIL_N)
        if (x + 1, y) not in water:
            add((x + 1, y), RAIL_W)
    # Pavilion: stone pad, posts on its corners, a bench along each side facing in.
    pav = set()
    for w in tagged(building="roof"):
        pav |= fill(w["pts"]) & area
    if pav:
        x0, x1 = min(x for x, _ in pav), max(x for x, _ in pav)
        y0, y1 = min(y for _, y in pav), max(y for _, y in pav)
        for xy in pav:
            floor[xy] = PAD
        # The roof's outline is clipped, so a post goes on the pad tile nearest
        # each corner of its bounding box.
        corners = {min(pav, key=lambda t, c=c: (t[0] - c[0]) ** 2 + (t[1] - c[1]) ** 2)
                   for c in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))}
        mx, my = (x0 + x1) // 2, (y0 + y1) // 2
        for face, (bx, by) in (("S", (mx - 1, y0 + 1)), ("N", (mx - 1, y1 - 1)),
                               ("E", (x0 + 1, my - 1)), ("W", (x1 - 1, my - 1))):
            a, b, (dx, dy) = BENCH[face]
            if (bx, by) in pav and (bx + dx, by + dy) in pav:
                add((bx, by), a)
                add((bx + dx, by + dy), b)
        # The roof goes on last so it draws over the benches under it.
        for xy in sorted(pav):
            add(xy, POST if xy in corners else ROOF)
    flagpoles = sorted((n for n in nodes if n["tags"].get("man_made") == "flagpole"), key=lambda n: n["pt"][0])
    flag_of = {tile(n["pt"]): FLAGS[i % len(FLAGS)] for i, n in enumerate(flagpoles)}
    trees = lamps = 0
    for n in nodes:
        t, xy = n["tags"], tile(n["pt"])
        if xy not in area:
            continue
        if t.get("natural") == "tree" and floor.get(xy) not in (WATER,) and xy not in pav:
            add(xy, TREES[(xy[0] * 7 + xy[1] * 3) % 4])
            trees += 1
        elif t.get("highway") == "street_lamp" and floor.get(xy) != WATER:
            add(xy, LAMP)
            lamps += 1
        elif t.get("man_made") == "flagpole":
            add(xy, flag_of[xy])
        elif t.get("tourism") == "artwork":
            add(xy, SCULPTURE)
        elif t.get("name") == "Battle of Springfield":
            add(xy, MARKER)
    # Benches round the sunken plaza, facing in, every eighth step of its edge.
    plaza = {xy for xy, f in floor.items() if f == PLAZA}
    edge = sorted(xy for xy in plaza if any((xy[0] + dx, xy[1] + dy) not in plaza
                                            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))))
    cx = sum(x for x, _ in plaza) / max(1, len(plaza))
    cy = sum(y for _, y in plaza) / max(1, len(plaza))
    benches = 0
    for i, (x, y) in enumerate(edge):
        if i % 8 or objects.get((x, y)):
            continue
        dx, dy = cx - x, cy - y
        face = ("E" if dx > 0 else "W") if abs(dx) > abs(dy) else ("S" if dy > 0 else "N")
        a, b, (sx, sy) = BENCH[face]
        nxt = (x + sx, y + sy)
        if nxt in plaza and not objects.get(nxt):
            add((x, y), a)
            add(nxt, b)
            benches += 1
    return {"area": area, "floor": floor, "objects": objects, "water": water, "pavilion": pav,
            "counts": {"tiles": len(area), "trees": trees, "lamps": lamps, "benches": benches,
                       "water": len(water)}}


def plan(folder: Path | None = None) -> dict:
    L = layout()
    R = rl.Region(*CELL, folder or p.LIVE)
    put, skipped = {}, Counter()
    for (wx, wy) in sorted(L["area"]):
        X, Y = wx - R.ox, wy - R.oy
        ck, (x, y) = R.at(X, Y)
        c = R.cells.get(ck)
        if not c:
            skipped["no cell"] += 1
            continue
        v = c["sq"].get((x, y, 0))
        if v and v[0] != NONE:
            skipped["room"] += 1
            continue
        tiles = R.tiles(X, Y, 0)
        if rl.is_street(tiles):
            skipped["street"] += 1
            continue
        if any(not t.startswith(REPLACEABLE + KEEP) for t in tiles):
            skipped["something else"] += 1
            continue
        kept = [t for t in tiles if t.startswith(KEEP)]
        put[(X, Y)] = [L["floor"][(wx, wy)]] + L["objects"].get((wx, wy), []) + kept
    return {"R": R, "L": L, "put": put, "skipped": dict(skipped)}


def apply(res: dict) -> Counter:
    E = rl.Edits(res["R"])
    stats = Counter()
    for (X, Y), tiles in res["put"].items():
        E.put(X, Y, 0, NONE, tiles)
        stats[tiles[0]] += 1
        stats["objects"] += len(tiles) - 1
    stats.update(E.finish())
    res["changed"] = sorted(E.changed)
    return stats


COLOURS = {PLAZA: (176, 96, 70), PAVING: (196, 130, 100), CONCRETE: (150, 150, 146), PAD: (120, 122, 128),
           GRASS: (105, 160, 85), WATER: (60, 120, 200)}


def draw(res, path: Path, px: int = 8) -> None:
    L = res["L"]
    xs = [x for x, _ in L["area"]]
    ys = [y for _, y in L["area"]]
    x0, y0 = min(xs) - 2, min(ys) - 2
    img = Image.new("RGB", ((max(xs) - x0 + 3) * px, (max(ys) - y0 + 3) * px), (115, 115, 120))
    d = ImageDraw.Draw(img)
    R = res["R"]
    for (wx, wy) in L["area"]:
        X, Y = wx - R.ox, wy - R.oy
        col = COLOURS.get(L["floor"][(wx, wy)]) if (X, Y) in res["put"] else (40, 40, 44)
        d.rectangle([(wx - x0) * px, (wy - y0) * px, (wx - x0 + 1) * px - 1, (wy - y0 + 1) * px - 1], fill=col)
    for (wx, wy), objs in L["objects"].items():
        ox, oy = (wx - x0) * px, (wy - y0) * px
        for o in objs:
            if o in TREES:
                d.ellipse([ox, oy, ox + px - 1, oy + px - 1], fill=(30, 90, 40))
            elif o in BUSHES:
                d.ellipse([ox + 2, oy + 2, ox + px - 3, oy + px - 3], fill=(60, 120, 50))
            elif o == LAMP:
                d.rectangle([ox + 3, oy + 3, ox + 5, oy + 5], fill=(250, 220, 60))
            elif o in (RAIL_N, RAIL_NW):
                d.line([ox, oy, ox + px, oy], fill=(240, 240, 235), width=2)
            if o in (RAIL_W, RAIL_NW):
                d.line([ox, oy, ox, oy + px], fill=(240, 240, 235), width=2)
            elif o in FLAGS or o == POST:
                d.rectangle([ox + 3, oy, ox + 4, oy + px - 1], fill=(20, 20, 20))
            elif o == ROOF:
                d.rectangle([ox + 1, oy + 1, ox + px - 2, oy + px - 2], outline=(200, 200, 196))
            elif o in LEDGE.values():
                d.rectangle([ox + 1, oy + 1, ox + px - 2, oy + px - 2], fill=(214, 204, 176))
            elif o in (SCULPTURE, MARKER):
                d.rectangle([ox + 1, oy + 1, ox + px - 2, oy + px - 2], fill=(255, 80, 200))
            elif o.startswith("furniture_seating_outdoor"):
                d.rectangle([ox + 1, oy + 2, ox + px - 2, oy + px - 3], fill=(110, 70, 40))
    img.save(path)


def write(live: bool) -> dict:
    if live:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest = p.LIVE
    else:
        dest = rl.COPY
        dest.mkdir(parents=True, exist_ok=True)
    res = plan(dest)
    stats = apply(res)
    R = res["R"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    problems = {}
    for ck in res["changed"]:
        c = R.cells[ck]
        hn, pn = f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"
        if live:
            rl.BACKUP.mkdir(parents=True, exist_ok=True)
            for name in (hn, pn):
                if not (rl.BACKUP / f"{stamp}_square_{name}").exists():
                    shutil.copy2(p.LIVE / name, rl.BACKUP / f"{stamp}_square_{name}")
        p.save_bytes(dest / hn, p.write_header(c["h"]))
        p.write_pack(dest / pn, c["version"], c["h"]["lo"], c["h"]["hi"], c["sq"])
        bad = rl.verify_cell(dest, *ck)
        if bad:
            problems[f"{ck[0]}_{ck[1]}"] = bad
    return {"dest": str(dest), "changed": [f"{a}_{b}" for a, b in res["changed"]], **dict(stats),
            "skipped": res["skipped"], "layout": res["L"]["counts"], "problems": problems}


def main(argv: list[str]) -> None:
    rl.OUT.mkdir(parents=True, exist_ok=True)
    if argv[:1] == ["--plan"]:
        res = plan()
        draw(res, rl.OUT / "park_central_square.png")
        print(json.dumps({"rewrite": len(res["put"]), "skipped": res["skipped"], **res["L"]["counts"],
                          "picture": str(rl.OUT / "park_central_square.png")}))
    elif argv[:1] == ["--write"]:
        print(json.dumps(write(live="--live" in argv)))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
