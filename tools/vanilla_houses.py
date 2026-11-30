"""Vanilla Kentucky's detached houses as KnoxMap building files, for the metro's house plots.

    py -3 -I tools/vanilla_houses.py            write output/vanilla_library/houses/
    py -3 -I tools/vanilla_houses.py --summary  say what is there

The same cut as tools/vanilla_barns.py (its convert() writes the .tbx: the
game's own tiles, rooms by level, no cellars), for the library's houses: kind
"house" with a bedroom, a kitchen and a bathroom, one or two storeys. Each
record also keeps `front`, the side the house faces (N/E/S/W, from the
library), so knoxbuild stamps it only on a plot whose street is on that side
(build.py, setting house_library). Not in git, like the library.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vanilla_barns import LIB, convert  # noqa: E402

OUT = LIB / "houses"
NEEDS = {"bedroom", "kitchen", "bathroom"}
# A home's rooms only: vanilla's "house" kind also holds flats over a bar, a shop or
# a restaurant, and apartment lobbies, which are not a detached house.
HOME_ROOMS = NEEDS | {"kidsbedroom", "bedroom4", "livingroom", "diningroom", "closet", "hall",
                      "hallway", "corridor", "laundry", "garage", "garagestorage", "office",
                      "storage", "attic", "sewingroom", "musicroom", "gym", "library",
                      "empty", "emptyoutside", "shed", "greenhouse"}
MAX_STOREYS = 2
MIN_FOOTPRINT = 30     # tiles of ground floor; smaller is a shack, not a house
SIDES = {"N", "E", "S", "W"}


def house_entries(index: list[dict]) -> list[dict]:
    # lost_squares: the library could not hold all of it (vanilla_library.lost_squares);
    # an entry from before that count has none and is not taken.
    return [e for e in index
            if e.get("kind") == "house" and e.get("front") in SIDES
            and NEEDS <= set(e.get("rooms") or {}) <= HOME_ROOMS
            and e.get("lost_squares") == 0
            and int(e.get("footprint") or 0) >= MIN_FOOTPRINT]


# As audit_metro_sections' SHELL_MIN_RUN: this many edge squares in a row with no wall,
# door or window is an open side (a porch with railings only), which stamped on a
# plot reads as a house with a wall missing.
OPEN_RUN = 6


def open_side(data: dict) -> bool:
    """True when a room level's outline has OPEN_RUN squares in a row with no wall,
    door or window on that side. North and west walls stand on the room's own
    square, south and east ones on the square beyond it (as the game draws them)."""
    import audit_map as am
    tiles = {(x, y, z): t for x, y, z, _r, t in data["squares"]}
    levels: dict = {}
    for r in data["rooms"]:
        for x, y, w, h in r["rects"]:
            levels.setdefault(r["z"], set()).update(
                (x + i, y + j) for i in range(w) for j in range(h))
    walled = lambda k: any(am.kind_of(t) == "wall" for t in tiles.get(k, ()))  # noqa: E731
    for z, own in levels.items():
        sides = {"N": [], "S": [], "W": [], "E": []}
        for x, y in own:
            if (x, y - 1) not in own:
                sides["N"].append((y, x, walled((x, y, z))))
            if (x, y + 1) not in own:
                sides["S"].append((y, x, walled((x, y + 1, z))))
            if (x - 1, y) not in own:
                sides["W"].append((x, y, walled((x, y, z))))
            if (x + 1, y) not in own:
                sides["E"].append((x, y, walled((x + 1, y, z))))
        for edge in sides.values():
            run, prev = 0, None
            for line, pos, ok in sorted(edge):
                if ok:
                    run, prev = 0, None
                    continue
                run = run + 1 if prev == (line, pos - 1) else 1
                prev = (line, pos)
                if run >= OPEN_RUN:
                    return True
    return False


def ghost_room(data: dict) -> bool:
    """True when the design holds a ghost room (drop_ghost_rooms.ghost_test): a home room
    on bare ground or floating, no wall about it. Vanilla has 322; a design that holds
    one, stamped on hundreds of plots, gave the proof map more than vanilla's rate."""
    import drop_ghost_rooms as dg
    tiles = {(x, y, z): t for x, y, z, _r, t in data["squares"]}
    for r in data["rooms"]:
        if r["z"] < 0 or r["name"] not in dg.HOME:
            continue
        cells = [(x + i, y + j) for x, y, w, h in r["rects"] for i in range(w) for j in range(h)]
        if cells and dg.ghost_test([tiles.get((x, y, r["z"]), []) for x, y in cells]) is not None:
            return True
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--library", type=Path, default=LIB)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args(argv)
    if args.summary:
        idx = json.loads((args.out / "index.json").read_text(encoding="utf-8"))
        recs = idx["houses"].values()
        sizes = sorted(r["ground_tiles"] for r in recs)
        print(f"{len(sizes)} houses, ground floor {sizes[0]}..{sizes[-1]} tiles, "
              f"median {sizes[len(sizes) // 2]}")
        print("storeys", dict(Counter(r["storeys"] for r in recs)))
        print("front", dict(Counter(r["front"] for r in recs)))
        return 0
    index = json.loads((args.library / "index.json").read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("*.tbx"):
        old.unlink()
    made, skipped = {}, Counter()
    for e in house_entries(index):
        path = args.library / "entries" / f"{e['id']}.json.gz"
        try:
            data = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
        except (OSError, ValueError):
            skipped["unreadable"] += 1
            continue
        if open_side(data):
            skipped["open side"] += 1
            continue
        if ghost_room(data):
            skipped["ghost room"] += 1
            continue
        got = convert(e, data)
        if got is None:
            skipped["shape"] += 1
            continue
        text, record = got
        if record["storeys"] > MAX_STOREYS:
            skipped["storeys"] += 1
            continue
        record["front"] = e["front"]
        (args.out / record["file"]).write_text(text, encoding="utf-8", newline="\n")
        made[e["id"]] = record
    (args.out / "index.json").write_text(json.dumps(
        {"version": 1, "source": str(args.library), "houses": made}, indent=1),
        encoding="utf-8")
    print(f"{len(made)} houses written to {args.out}; skipped {dict(skipped)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
