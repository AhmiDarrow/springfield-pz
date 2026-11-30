"""Curb the streets and lay sidewalks the way vanilla does.

    py -3 -I tools/curbs_sidewalks.py --plan 39 40          count what would change, draw it
    py -3 -I tools/curbs_sidewalks.py --write 39 40         write to output/restamp/lots
    py -3 -I tools/curbs_sidewalks.py --write 39 40 --live  write into the Workshop map

Run it after restamp_lots.py on the same cell, so the new driveways get their
curb cuts. Like restamp_lots, --write without --live only touches the copy in
output/restamp/lots/, and --live backs up and refuses while the game runs.

Measured on vanilla Kentucky (street_curbs_01, 40 cells):
    road edge on the east  (road to the W)  curb 11 on the last asphalt square
    road edge on the south (road to the N)  curb 10 on the last asphalt square
    road edge on the west  (road to the E)  curb 9 on the ground square beside it
    road edge on the north (road to the S)  curb 8 on the ground square beside it
    ground with road to the S and E          curb 0 (outer corner)
Behind a curb: no walk 60%, one tile 28%, two 7%. The walk is
floors_exterior_tilesandstone_01_3, and the curb is laid over it.

Here: curbs on named streets (streets.xml) and wide lanes, never on drives or
car parks (they are asphalt too, so a drive gets its curb cut by itself), and
only in built-up cells (CURB_BUILDINGS buildings in the 3x3 block). A one-tile
walk goes on bare ground beside the street in denser blocks (WALK_BUILDINGS).
A square that already carries a curb is left alone, as is anything in a room,
under an sgf_ room, or holding a wall, fence or furniture.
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
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

CURB = {"E": "street_curbs_01_11", "S": "street_curbs_01_10", "W": "street_curbs_01_9",
        "N": "street_curbs_01_8", "NW_OUTER": "street_curbs_01_0"}
WALK = "floors_exterior_tilesandstone_01_3"
CURB_BUILDINGS = 200    # buildings in the 3x3 block before its streets get curbs
WALK_BUILDINGS = 600   # ... and before they get a sidewalk
NONE = 0xFFFFFFFF


def plan(cx: int, cy: int, folder: Path | None = None) -> dict:
    R = rl.Region(cx, cy, folder or p.LIVE)
    asphalt = set()
    roomed = set()
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        names = c["names"]
        for (x, y, z), v in c["sq"].items():
            if z != 0 or not v:
                continue
            if v[0] != NONE:
                roomed.add((bx + x, by + y))
            if rl.is_street([names[i] for i in v[1:] if i < len(names)]):
                asphalt.add((bx + x, by + y))
        for r in c["h"]["rooms"]:
            if r["z"] == 0 or r["name"].startswith("sgf_"):
                roomed |= {(bx + x, by + y) for x, y in p.cells_of(r["rects"])}
    nb = sum(len(c["h"]["buildings"]) for c in R.cells.values())
    named = rl.street_band(R.ox, R.oy, R.cells.keys())
    # An unnamed lane must be street width (5x5 of asphalt): KnoxMap's long
    # dead-end drives are 3-4 wide and get no curbs.
    span = range(-2, 3)
    core = {(x, y) for (x, y) in asphalt
            if all((x + dx, y + dy) in asphalt for dx in span for dy in span)}
    wide = {(x + dx, y + dy) for (x, y) in core for dx in span for dy in span} & asphalt
    lanes = set().union(*[c for c in rl.components(wide) if len(c) >= 60]) if wide else set()
    # A street square is asphalt on a named street or a long wide lane.
    street = (named & asphalt) | lanes
    curbs, walks = {}, set()
    if nb >= CURB_BUILDINGS:
        for X in range(256, 512):
            for Y in range(256, 512):
                tiles = R.tiles(X, Y, 0)
                if not tiles or any(t.startswith("street_curbs") for t in tiles) or (X, Y) in roomed:
                    continue
                if (X, Y) in street:
                    sides = [s for s, (dx, dy) in (("E", (1, 0)), ("S", (0, 1)))
                             if (X + dx, Y + dy) not in asphalt and R.tiles(X + dx, Y + dy, 0)]
                    if sides:
                        curbs[(X, Y)] = [CURB[s] for s in sides]
                    continue
                if (X, Y) in asphalt:
                    continue  # a drive or a car park: the curb cut
                if not all(rl.is_bare([t]) or t.startswith("floors_exterior_tilesandstone") for t in tiles):
                    continue  # a wall, fence, tree or furniture stands here
                east, south = (X + 1, Y) in street, (X, Y + 1) in street
                if east and south:
                    curbs[(X, Y)] = [CURB["NW_OUTER"]]
                elif east:
                    curbs[(X, Y)] = [CURB["W"]]
                elif south:
                    curbs[(X, Y)] = [CURB["N"]]
                beside = any((X + dx, Y + dy) in street for dx, dy in rl.SIDES.values())
                if beside and nb >= WALK_BUILDINGS and rl.is_bare(tiles):
                    walks.add((X, Y))
    return {"R": R, "cell": (cx, cy), "curbs": curbs, "walks": walks, "buildings": nb,
            "street": street, "asphalt": asphalt}


def apply(res: dict) -> Counter:
    R = res["R"]
    E = rl.Edits(R)
    stats = Counter()
    for (X, Y) in res["walks"]:
        tiles = R.tiles(X, Y, 0)
        rest = [t for t in tiles if not t.startswith(("blends_natural_", "blends_grassoverlays", "e_newgrass"))]
        E.put(X, Y, 0, NONE, [WALK] + rest + res["curbs"].get((X, Y), []))
        stats["walk"] += 1
    for (X, Y), add in res["curbs"].items():
        if (X, Y) in res["walks"]:
            stats["curb"] += len(add)
            continue
        ck, (x, y) = R.at(X, Y)
        v = R.cells[ck]["sq"].get((x, y, 0))
        E.put(X, Y, 0, v[0] if v else NONE, R.tiles(X, Y, 0) + add)
        stats["curb"] += len(add)
    res["changed"] = sorted(E.changed)
    return stats


def draw(res, path: Path, px: int = 3) -> None:
    R = res["R"]
    img = Image.new("RGB", (256 * px, 256 * px), "white")
    d = ImageDraw.Draw(img)
    for X in range(256, 512):
        for Y in range(256, 512):
            col = None
            if (X, Y) in res["curbs"]:
                col = (20, 20, 20)
            elif (X, Y) in res["walks"]:
                col = (200, 200, 195)
            elif (X, Y) in res["street"]:
                col = (110, 110, 115)
            elif (X, Y) in res["asphalt"]:
                col = (150, 140, 120)
            elif R.tiles(X, Y, 0):
                col = (120, 170, 100)
            if col:
                x, y = (X - 256) * px, (Y - 256) * px
                d.rectangle([x, y, x + px - 1, y + px - 1], fill=col)
    img.save(path)


def write(cx: int, cy: int, live: bool, backup: bool = True, backup_dir: Path | None = None) -> dict:
    """backup_dir: as restamp_lots.write, each changed cell copied once per run."""
    if live:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest = p.LIVE
    else:
        dest = rl.COPY
        dest.mkdir(parents=True, exist_ok=True)
    res = plan(cx, cy, dest)
    stats = apply(res)
    R = res["R"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    problems = {}
    for ck in res["changed"]:
        c = R.cells[ck]
        hn, pn = f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"
        if live and backup:
            rl.BACKUP.mkdir(parents=True, exist_ok=True)
            for name in (hn, pn):
                if not (rl.BACKUP / f"{stamp}_curbs_{name}").exists():
                    shutil.copy2(p.LIVE / name, rl.BACKUP / f"{stamp}_curbs_{name}")
        if live and backup_dir is not None:
            rl.backup_first_touch(p.LIVE, Path(backup_dir), ck)
        p.save_bytes(dest / hn, p.write_header(c["h"]))
        p.write_pack(dest / pn, c["version"], c["h"]["lo"], c["h"]["hi"], c["sq"])
        bad = rl.verify_cell(dest, *ck)
        if bad:
            problems[f"{ck[0]}_{ck[1]}"] = bad
    return {"cell": [cx, cy], "dest": str(dest), "changed": [f"{a}_{b}" for a, b in res["changed"]],
            **dict(stats), "buildings_in_block": res["buildings"], "problems": problems}


def main(argv: list[str]) -> None:
    if len(argv) >= 3 and argv[0] in ("--plan", "--write"):
        cx, cy = int(argv[1]), int(argv[2])
        rl.OUT.mkdir(parents=True, exist_ok=True)
        if argv[0] == "--plan":
            res = plan(cx, cy)
            draw(res, rl.OUT / f"curbs_{cx}_{cy}.png")
            print(json.dumps({"cell": [cx, cy], "curb_squares": len(res["curbs"]), "walk_squares": len(res["walks"]),
                              "buildings_in_block": res["buildings"]}))
        else:
            print(json.dumps(write(cx, cy, live="--live" in argv)))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
