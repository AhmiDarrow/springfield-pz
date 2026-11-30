"""Vanilla Kentucky's barns as KnoxMap building files, for the metro's farms to stamp.

    py -3 -I tools/vanilla_barns.py            write output/vanilla_library/barns/
    py -3 -I tools/vanilla_barns.py --summary  say what is there

Reads the vanilla library (tools/vanilla_library.py, output/vanilla_library) and
writes every barn-type building in it - barn, farmstorage, stable,
producestorage, chickencoop, greenhouse rooms and nothing a person lives in - as
a .tbx that knoxbuild stamps in place of a generated barn (knoxbuild/farms.py,
build.py: the setting barn_library names this folder).

A .tbx is BuildingEd's building file, and knoxbuild's compile reads it the
way WorldEd does (knoxbuild/buildtiles.py). A vanilla barn is not drawn from
wall and roof rules: it is its tiles, so here every tile entry is left empty
(no walls, floors or roofs are generated) and each square's own tiles go in as
painted tile layers, bottom first - the floor, the walls, the doors, the hay,
the roof on the level above - exactly as the game's map holds them. Rooms come
from the room rectangles, by level, with the game's own names, so the game's
farm loot tables apply. Ground under the barn's walls outside its rooms (grass,
blends, trees, the yard's paving) is left to the map the barn is stamped on.

The vanilla library is built from the game's own files and is not in git; so is
this folder. index.json beside the .tbx files records each barn's size,
storeys, rooms and ground-floor footprint (rows of '#' and '.'), which the
build reads to fit a barn inside a footprint.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I leaves the script's folder out

LIB = Path(__file__).resolve().parents[1] / "output" / "vanilla_library"
OUT = LIB / "barns"
FARM_ROOMS = {"barn", "farmstorage", "stable", "horsebox", "chickencoop", "greenhouse",
              "producestorage", "kennels"}
# Rooms a barn may also have: the open-sided bays and pens round it.
SIDE_ROOMS = {"empty", "emptyoutside", "garagestorage"}
MAX_STOREYS = 2
MIN_FOOTPRINT = 24     # tiles of ground floor; smaller is a hutch, not a farm building
# Tiles of the ground outside the rooms, which belong to the map and not to the barn.
GROUND = ("blends_natural", "blends_grassoverlays", "blends_street", "floors_exterior_natural",
          "floors_exterior_street", "vegetation_", "e_", "f_", "d_", "jumbo_tree",
          "overlay_grime_floor", "street_", "trash_")
# BuildingEd's tile layers, bottom up, for the painted stacks.
LAYERS = ("Floor", "FloorOverlay", "FloorGrime", "FloorFurniture", "Walls", "WallTrim",
          "Walls2", "WallTrim2", "WallOverlay", "WallOverlay2", "WallGrime", "WallGrime2",
          "WallFurniture", "WallFurniture2", "Frames", "Doors", "Windows", "Curtains",
          "Furniture", "Furniture2", "Curtains2", "WallFurniture3", "WallFurniture4",
          "RoofCap", "RoofCap2", "Roof", "Roof2", "RoofTop")
# Room colours for BuildingEd only (it shows rooms by colour); the game never reads them.
COLOURS = {"barn": "150 100 50", "farmstorage": "120 90 40", "stable": "160 120 60",
           "horsebox": "160 120 80", "chickencoop": "200 180 90", "greenhouse": "90 170 90",
           "producestorage": "110 150 60", "kennels": "140 110 90", "empty": "128 128 128",
           "emptyoutside": "100 100 100", "garagestorage": "90 90 120"}


def is_ground(tile: str) -> bool:
    return tile.startswith(GROUND)


def barn_entries(index: list[dict]) -> list[dict]:
    out = []
    for e in index:
        if e.get("kind") != "barn":
            continue
        rooms = set(e.get("rooms") or {})
        if not rooms & FARM_ROOMS or rooms - FARM_ROOMS - SIDE_ROOMS:
            continue
        if not 1 <= int(e.get("storeys") or 1) <= MAX_STOREYS:
            continue
        if int(e.get("footprint") or 0) < MIN_FOOTPRINT:
            continue
        if e.get("lost_squares") != 0:
            continue      # the library could not hold all of it (vanilla_library.lost_squares)
        out.append(e)
    return out


def convert(e: dict, data: dict) -> tuple[str, dict] | None:
    """(.tbx text, index record) for one library barn, or None if it will not go."""
    bx, by, bw, bh = e["building"]
    rooms = data["rooms"]
    if any(r["z"] < 0 for r in rooms) or any(s[2] < 0 and s[4] for s in data["squares"]):
        return None                  # a cellar: not stamped
    room_at: dict[tuple[int, int, int], int] = {}
    for n, r in enumerate(rooms, 1):
        for x, y, w, h in r["rects"]:
            for i in range(w):
                for j in range(h):
                    X, Y = x + i - bx, y + j - by
                    if not (0 <= X < bw and 0 <= Y < bh):
                        return None  # a room outside its own building's box
                    room_at[(X, Y, r["z"])] = n
    levels = 1 + max(r["z"] for r in rooms)
    stacks: dict[tuple[int, int, int], list[str]] = {}
    top = levels
    for x, y, z, _r, tiles in data["squares"]:
        X, Y = x - bx, y - by
        if not (0 <= X <= bw and 0 <= Y <= bh) or not tiles:
            continue
        if z == 0 and (X, Y, 0) not in room_at:
            tiles = [t for t in tiles if not is_ground(t)]
        if not tiles:
            continue
        stacks[(X, Y, z)] = list(tiles)
        top = max(top, z)
    # Every storey, and the levels over the top one that carry its roof: a
    # vanilla barn's tall roof often climbs two levels.
    floors = max(levels, top) + 1
    if floors > levels + 2:
        return None                  # tiles far over the roof: not a barn we know
    names = sorted({t for tiles in stacks.values() for t in tiles})
    number = {t: i + 1 for i, t in enumerate(names)}
    out = [f'<?xml version="1.0" encoding="UTF-8"?>',
           f'<building version="4" width="{bw}" height="{bh}" ExteriorWall="0" '
           f'ExteriorWallTrim="0" Door="0" DoorFrame="0" Window="0" Curtains="0" '
           f'Shutters="0" Stairs="0" RoofCap="0" RoofSlope="0" RoofTop="0" GrimeWall="0">']
    if names:
        out.append(" <user_tiles>")
        out.extend(f"  <tile tile={quoteattr(t)}/>" for t in names)
        out.append(" </user_tiles>")
    out.append(" <used_tiles></used_tiles>")
    out.append(" <used_furniture></used_furniture>")
    for r in rooms:
        name = r["name"]
        out.append(f' <room Name={quoteattr(name)} InternalName={quoteattr(name)} '
                   f'Color="{COLOURS.get(name, "128 128 128")}" InteriorWall="0" '
                   f'InteriorWallTrim="0" Floor="0" GrimeFloor="0" GrimeWall="0" Ceiling="0"/>')
    for z in range(floors):
        out.append(" <floor>")
        grid = "\n".join(",".join(str(room_at.get((x, y, z), 0)) for x in range(bw))
                         for y in range(bh))
        out.append(f"  <rooms>\n{grid}\n</rooms>")
        depth = max((len(v) for (x, y, zz), v in stacks.items() if zz == z), default=0)
        for k in range(depth):
            rows = []
            for y in range(bh + 1):
                row = []
                for x in range(bw + 1):
                    tiles = stacks.get((x, y, z), [])
                    row.append(str(number[tiles[k]]) if k < len(tiles) else "0")
                rows.append(",".join(row))
            layer = LAYERS[k] if k < len(LAYERS) else f"Furniture{k}"
            out.append(f'  <tiles layer="{layer}">\n' + ",\n".join(rows) + "\n</tiles>")
        out.append(" </floor>")
    out.append("</building>")
    ground = ["".join("#" if (x, y, 0) in room_at else "." for x in range(bw))
              for y in range(bh)]
    record = {"file": f"{e['id']}.tbx", "width": bw, "height": bh, "storeys": levels,
              "rooms": dict(Counter(r["name"] for r in rooms)),
              "ground_tiles": sum(row.count("#") for row in ground), "ground": ground}
    return "\n".join(out) + "\n", record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--library", type=Path, default=LIB)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args(argv)
    if args.summary:
        idx = json.loads((args.out / "index.json").read_text(encoding="utf-8"))
        sizes = sorted(r["ground_tiles"] for r in idx["barns"].values())
        print(f"{len(sizes)} barns, ground floor {sizes[0]}..{sizes[-1]} tiles, "
              f"median {sizes[len(sizes) // 2]}")
        print(Counter(r["storeys"] for r in idx["barns"].values()))
        return 0
    index = json.loads((args.library / "index.json").read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("*.tbx"):
        old.unlink()
    made, skipped = {}, Counter()
    for e in barn_entries(index):
        path = args.library / "entries" / f"{e['id']}.json.gz"
        try:
            data = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
        except (OSError, ValueError):
            skipped["unreadable"] += 1
            continue
        from vanilla_houses import ghost_room  # noqa: E402 (vanilla_houses imports this module)
        if ghost_room(data):        # a shed on bare ground, as vanilla_houses leaves out
            skipped["ghost room"] += 1
            continue
        got = convert(e, data)
        if got is None:
            skipped["shape"] += 1
            continue
        text, record = got
        (args.out / record["file"]).write_text(text, encoding="utf-8", newline="\n")
        made[e["id"]] = record
    (args.out / "index.json").write_text(json.dumps(
        {"version": 1, "source": str(args.library), "barns": made}, indent=1),
        encoding="utf-8")
    print(f"{len(made)} barns written to {args.out}; skipped {dict(skipped)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
