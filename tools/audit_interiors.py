"""Read-only interior triage for the metro. Reports coordinates for manual review.

Room rectangles often extend outside the header's own lot. Resolve each tile
using the pack where it actually lives. An unbroken perimeter with no visible
door is a candidate only: trapdoors, scripted transfers and alternate sprites
are not evaluated. The furniture heuristic intentionally ignores wall finishes.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_metro_sections as metro
import furnish_rooms
import lots_target
import polish_house_lots as lots

EXCLUDE = {
    "hall",
    "stairs",
    "stairwell",
    "elevator",
    "garage",
    "parkinggarage",
    "empty",
    "emptyoutside",
    "outside",
    "balcony",
    "porch",
    "carport",
    "patio",
    "corridor",
    "shed",
    "barn",
    "storage",
    "warehouse",
    "janitor",
    "closet",
    "utility",
    "garageStorage",
    "sgf_caveleg",
    "sgf_deepleg",
    "sgf_cavern",
}
FIT = (
    "bedroom",
    "livingroom",
    "kitchen",
    "office",
    "classroom",
    "restaurantdining",
    "bathroom",
    "motelroom",
    "hospitalroom",
    "library",
    "bar",
    "lobby",
    "hotelroom",
    "diningroom",
)
SHELL = furnish_rooms.SHELL + (
    "floor_",
    "carpentry_",
    "location_shop_generic_01_4",
    "trim_",
    "trash_",
    "grime_",
)
COLUMNS = ("check", "header", "room", "type", "x", "y", "z", "area", "fitted_tiles")


@lru_cache(maxsize=4)
def pack(folder, cx, cy):
    path = folder / f"{cx}_{cy}.lotheader"
    if not path.exists():
        return {}, []
    h = lots.read_header(path)
    data = lots.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    flags = []
    for n in h["names"]:
        bits = metro.classify(n)[0]
        if n.startswith(
            ("fixtures_doors", "walls_garage", "fixtures_stairs", "fixtures_escalators", "stairs_")
        ):
            bits |= 4
        if (metro._PROPS or {}).get(n, set()) & {"DoorWallW", "DoorWallN"}:
            bits |= 4
        if n.startswith(("fixtures_stairs", "stairs_", "fixtures_escalators")):
            bits |= 16
        if not n.startswith(SHELL):
            bits |= 8
        flags.append(bits)
    return data, flags


def examine(path):
    h = lots.read_header(path)
    cx, cy = map(int, path.stem.split("_"))
    stats = Counter(headers=1, rooms=len(h["rooms"]))
    results = []
    if not h["rooms"]:
        return stats, results
    folder = path.parent
    data, flags = pack(folder, cx, cy)

    def state(x, y, z):
        if 0 <= x < 256 and 0 <= y < 256:
            s, f = data, flags
        else:
            s, f = pack(folder, cx + x // 256, cy + y // 256)
        a = s.get((x % 256, y % 256, z))
        if not a:
            return 0
        bits = 0
        for idx in a[1:]:
            if idx < len(f):
                bits |= f[idx]
        return bits

    for ri, r in enumerate(h["rooms"]):
        n = r["name"]
        z = r["z"]
        if n in EXCLUDE or not r["rects"]:
            continue
        area = metro.rect_squares(r["rects"])
        if len(area) < 4:
            continue
        stats["checked"] += 1
        furnished = 0
        opening = False
        for x, y in area:
            b = state(x, y, z)
            if b & 8:
                furnished += 1
            # A door or staircase is a possible exit. North and west
            # boundaries live on this square, south and east on its neighbours.
            if not opening:
                opening = bool(
                    b & 4
                    or ((x - 1, y) not in area and not b & 2)
                    or ((x, y - 1) not in area and not b & 1)
                    or ((x + 1, y) not in area and state(x + 1, y, z) & 6 != 2)
                    or ((x, y + 1) not in area and state(x, y + 1, z) & 5 != 1)
                )
            if opening and furnished:
                break
        if not opening and any(state(x, y, z - 1) & 16 for x, y in area):
            opening = True
        kind = (
            "closed_perimeter"
            if not opening
            else "bare"
            if not furnished and len(area) >= 12 and (n in FIT or n.endswith("store"))
            else None
        )
        if kind:
            x, y = min(area)
            results.append((kind, path.stem, ri, n, cx * 256 + x, cy * 256 + y, z, len(area), furnished))
            stats[kind] += 1
    return stats, results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=5)
    args = p.parse_args()
    folder = lots_target.lots_dir()
    args.out.mkdir(parents=True, exist_ok=True)
    paths = sorted(folder.glob("*.lotheader"))
    total = Counter()
    with (args.out / "rooms.csv").open("w", encoding="utf8", newline="") as f, Pool(args.jobs) as pool:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for i, (stats, rows) in enumerate(pool.imap(examine, paths, chunksize=6), 1):
            total.update(stats)
            writer.writerows(rows)
            if i % 1000 == 0:
                print(i, dict(total), flush=True)
    print(dict(total))
    (args.out / "rooms.json").write_text(json.dumps(total, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
