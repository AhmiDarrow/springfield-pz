"""Bare rooms get what their kind of room has; the mall's concourse gets seating islands.

Installed map 2026-11-25: of 275,219 rooms of 40 or more squares 10,265 held under two
pieces per hundred squares. Nearly all are hallways, which vanilla leaves bare too; the
rest are warehouses, garages, workshops, lobbies, storerooms, churches and shop floors.
Those get rows of their own pieces (RECIPES). The game fills a new shelf or crate from the
room's own loot table.

A piece is laid only where it and every square round it is bare floor in the same room, so
a clear square is left by every wall, door and fitting: no doorway or aisle can be closed,
and nothing is moved or taken away.

Concourse: in a building with a food court and a department store (the mall), each hall
gets planter and bench islands in its open floor, once.

    python tools/furnish_rooms.py <map folder>                          check: counts only
    python tools/furnish_rooms.py <map folder> --write --backup DIR [--jobs 6]
"""
from __future__ import annotations

import collections
import shutil
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402


def _run(sheet, *ids):
    """One piece: its tiles west to east."""
    return tuple(f"{sheet}_{i}" for i in ids)


SHELVES = _run("furniture_shelving_01", 26, 27)
SHOP_SHELF = _run("location_shop_generic_01", 62)
RACK = _run("location_shop_generic_01", 50, 51)
CRATE = _run("furniture_storage_02", 16)
PALLET, BRICKS = _run("construction_01", 5), _run("construction_01", 4)
BARREL = _run("industry_01", 23)
BENCH = _run("location_shop_mall_01", 34, 35)
CHAIR = _run("location_shop_mall_01", 40)
DECOR = _run("location_shop_mall_01", 47)
PLANTBED, PLANT = _run("vegetation_indoor_01", 8), _run("vegetation_indoor_01", 11)
PEW = _run("location_community_church_small_01", 51, 52, 53)
BENCHTOP = _run("location_business_machinery_01", 16, 17)
TOOLS = _run("location_business_machinery_01", 32)

STORE = (SHELVES, CRATE, SHELVES, CRATE, CRATE)
SHOP = (RACK, SHOP_SHELF, SHOP_SHELF, RACK)
# room name: (rows apart, squares between pieces along a row, the pieces in turn)
RECIPES = {
    "warehouse": (3, 1, (SHELVES, CRATE, PALLET, SHELVES, BARREL, BRICKS, CRATE)),
    "barn": (4, 2, (CRATE, PALLET, BARREL, CRATE)),
    "garage": (6, 4, (CRATE, BARREL, TOOLS, PALLET)),
    "mechanic": (5, 3, (BENCHTOP, TOOLS, BARREL, PALLET, CRATE)),
    "lobby": (5, 3, (BENCH, PLANT, BENCH, PLANTBED)),
    "church": (3, 1, (PEW,)),
    "library": (3, 1, (SHELVES,)),
    "clinic": (3, 1, (CHAIR, CHAIR, CHAIR, PLANT)),
    "storage": (3, 1, STORE),
    "departmentstorage": (3, 1, STORE),
    "giftstorestorage": (3, 1, STORE),
    "schoolstorage": (3, 1, STORE),
    "departmentstore": (3, 1, SHOP),
    "clothesstore": (3, 1, SHOP),
    "clothingstore": (3, 1, (RACK,)),
    "aesthetic": (3, 1, SHOP),
    "generalstore": (3, 1, (SHOP_SHELF,)),
    "toolstore": (3, 1, (SHOP_SHELF, CRATE)),
    "shoestore": (3, 1, (SHOP_SHELF,)),
    "sewingstore": (3, 1, (SHOP_SHELF,)),
}
CONCOURSE = (5, 6, (PLANTBED, BENCH, PLANT, BENCH, DECOR))
# what is not a piece standing in a room
SHELL = ("blends_", "floors_", "walls_", "fixtures_doors", "fixtures_windows", "overlay_", "roofs_", "ceilings_",
         "lighting_", "d_", "f_", "fixtures_stairs", "carpentry_02_5", "location_shop_mall_01_2", "fixtures_railings",
         "cave_sgf_01_", "industry_bunker", "fencing", "fixtures_escalators", "street_")
FLOORS = ("floors_", "blends_", "location_shop_mall_01_22", "location_shop_mall_01_23", "carpentry_02_5")
MIN_AREA = 40


def plan(cells: set, free: set, spec: tuple, seed: int) -> list:
    """[((x, y), tile)] for one room. `free`: the squares that are bare floor."""
    rows, gap, pieces = spec
    if not cells:
        return []
    y0, x0 = min(y for _x, y in cells), min(x for x, _y in cells)
    out, used, turn = [], set(), seed
    for y in sorted({y for _x, y in cells}):
        if (y - y0) % rows != 1:
            continue
        x = x0
        last = max(a for a, _b in cells)
        while x <= last:
            piece = pieces[turn % len(pieces)]
            spots = [(x + i, y) for i in range(len(piece))]
            ring = [(a + i, y + j) for a, _ in spots for i in (-1, 0, 1) for j in (-1, 0, 1)]
            if all(s in free and s in cells for s in ring) and not used.intersection(spots):
                out += list(zip(spots, piece))
                used.update(spots)
                turn += 1
                x += len(piece) + gap
            else:
                x += 1
    return out


def furnish(header: dict, squares: dict) -> collections.Counter:
    names = header["names"]
    lookup: dict = {}
    for i, n in enumerate(names):
        lookup.setdefault(n, i)
    owner = {i: b for b, ids in enumerate(header["buildings"]) for i in ids}
    kinds = collections.defaultdict(set)
    for i, room in enumerate(header["rooms"]):
        kinds[owner.get(i)].add(room["name"])
    malls = {b for b, k in kinds.items() if b is not None and "foodcourt" in k and "departmentstore" in k}
    done = collections.Counter()
    for i, room in enumerate(header["rooms"]):
        z, name = room["z"], room["name"]
        concourse = name == "hall" and owner.get(i) in malls
        spec = CONCOURSE if concourse else RECIPES.get(name)
        if spec is None or z < 0:
            continue
        cells = set(p.cells_of(room["rects"]))
        if len(cells) < MIN_AREA:
            continue
        floored, free, stuff = 0, set(), 0
        has_islands = False
        marks: set = set()
        for x, y in cells:
            v = squares.get((x, y, z))
            if not v or len(v) < 2:
                continue
            floored += 1
            tiles = [names[t] for t in v[1:]]
            stuff += sum(1 for t in tiles if not t.startswith(SHELL))
            has_islands |= PLANTBED[0] in tiles
            marks.update(tiles)
            if len(tiles) == 1 and tiles[0].startswith(FLOORS):
                free.add((x, y))
        if floored < len(cells) * 0.9:
            continue                       # part of the room lies in another cell: not judged
        if concourse:
            if has_islands:
                continue
        elif stuff * 100 >= 2 * len(cells) or marks & {t for piece in spec[2] for t in piece}:
            continue                       # furnished, by the build or by a run before
        laid = plan(cells, free, spec, min(cells)[0] + min(cells)[1])
        for (x, y), tile in laid:
            if tile not in lookup:
                lookup[tile] = len(names)
                names.append(tile)
            squares[(x, y, z)] = list(squares[(x, y, z)]) + [lookup[tile]]
        if laid:
            done["mall concourse" if concourse else name] += 1
            done["_pieces"] += len(laid)
    return done


FOUNTAIN = "location_community_park_01_48"
# the court, from its middle: the fountain, planters at the corners, a bench north and south
COURT = [((0, 0), FOUNTAIN)] + [((x, y), PLANTBED[0]) for x in (-2, 2) for y in (-2, 2)] + \
        [((i - 1, y), tile) for y in (-2, 2) for i, tile in enumerate(BENCH)]


def fountain_court(header: dict, squares: dict) -> int:
    """One fountain court in the mall: in the clearest square of its ground-floor
    concourse nearest the middle, where a seven by seven of bare floor lies. Once."""
    names = header["names"]
    if FOUNTAIN in names:
        return 0
    owner = {i: b for b, ids in enumerate(header["buildings"]) for i in ids}
    kinds = collections.defaultdict(set)
    for i, room in enumerate(header["rooms"]):
        kinds[owner.get(i)].add(room["name"])
    free: dict = {}
    for i, room in enumerate(header["rooms"]):
        k = kinds[owner.get(i)]
        if room["z"] == 0 and room["name"] == "hall" and "foodcourt" in k and "departmentstore" in k:
            for x, y in p.cells_of(room["rects"]):
                v = squares.get((x, y, 0))
                if v and len(v) == 2 and names[v[1]].startswith(FLOORS):
                    free[(x, y)] = i
    if not free:
        return 0
    mx = sum(x for x, _ in free) / len(free)
    my = sum(y for _, y in free) / len(free)
    for x, y in sorted(free, key=lambda c: ((c[0] - mx) ** 2 + (c[1] - my) ** 2, c)):
        if all((x + i, y + j) in free for i in range(-3, 4) for j in range(-3, 4)):
            for (dx, dy), tile in COURT:
                if tile not in names:
                    names.append(tile)
                squares[(x + dx, y + dy, 0)] = list(squares[(x + dx, y + dy, 0)]) + [names.index(tile)]
            return len(COURT)
    return 0


TOILET = "fixtures_bathroom_01_7"        # its back to the south
SINK = "fixtures_sinks_01_15"            # hung on the west wall
HUNG_EAST = "fixtures_sinks_01_31"       # hangs on the wall east of its square


def floating_sinks(header: dict, squares: dict) -> int:
    """Wall-hung sinks standing in the middle of the malls' rest rooms, with no wall to
    hang on (seen with tools/iso_view.py): they come off. Returns how many."""
    names = header["names"]
    walls = {i for i, n in enumerate(names) if n.startswith("walls_")}
    owner = {i: b for b, ids in enumerate(header["buildings"]) for i in ids}
    kinds = collections.defaultdict(set)
    for i, room in enumerate(header["rooms"]):
        kinds[owner.get(i)].add(room["name"])
    gone = 0
    for i, room in enumerate(header["rooms"]):
        k = kinds[owner.get(i)]
        if room["name"] != "bathroom" or "foodcourt" not in k or "departmentstore" not in k:
            continue
        for x, y in p.cells_of(room["rects"]):
            v = squares.get((x, y, room["z"]))
            if not v or HUNG_EAST not in [names[t] for t in v[1:]]:
                continue
            if any(t in walls for t in squares.get((x + 1, y, room["z"]), [0])[1:]):
                continue
            squares[(x, y, room["z"])] = [v[0]] + [t for t in v[1:] if names[t] != HUNG_EAST]
            gone += 1
    return gone


def mall_bathrooms(header: dict, squares: dict) -> int:
    """The malls' big rest rooms held one small cluster: a row of toilets along the south
    wall and a row of sinks along the west, two squares apart and two clear of any door.
    Returns the fittings set; a room that has them is left."""
    names = header["names"]
    owner = {i: b for b, ids in enumerate(header["buildings"]) for i in ids}
    kinds = collections.defaultdict(set)
    for i, room in enumerate(header["rooms"]):
        kinds[owner.get(i)].add(room["name"])
    total = 0
    for i, room in enumerate(header["rooms"]):
        k = kinds[owner.get(i)]
        if room["name"] != "bathroom" or "foodcourt" not in k or "departmentstore" not in k:
            continue
        z = room["z"]
        cells = set(p.cells_of(room["rects"]))
        if len(cells) < 80 or any(names[t] in (TOILET, SINK) for x, y in cells
                                  for t in squares.get((x, y, z), [0])[1:]):
            continue

        def tiles(x, y):
            v = squares.get((x, y, z))
            return [names[t] for t in v[1:]] if v else []

        def free(x, y, walls_ok):
            t = tiles(x, y)
            if not t or not t[0].startswith(FLOORS):
                return False
            if any(not (walls_ok and q.startswith("walls_")) for q in t[1:]):
                return False
            return not any(q.startswith("fixtures_doors") for dx in range(-2, 3) for dy in range(-2, 3)
                           for q in tiles(x + dx, y + dy))

        x0, x1 = min(x for x, _ in cells), max(x for x, _ in cells)
        y0, y1 = min(y for _, y in cells), max(y for _, y in cells)
        spots = [((x, y1), TOILET, False) for x in range(x0 + 2, x1, 2)]
        spots += [((x0, y), SINK, True) for y in range(y0 + 2, y1 - 2, 2)]
        for (x, y), tile, walls_ok in spots:
            if (x, y) in cells and free(x, y, walls_ok):
                if tile not in names:
                    names.append(tile)
                squares[(x, y, z)] = list(squares[(x, y, z)]) + [names.index(tile)]
                total += 1
    return total


def do_cell(job) -> collections.Counter:
    folder, stem, write, backup = job
    folder = Path(folder)
    head, pack = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    header = p.read_header(head)
    owner = {i: b for b, ids in enumerate(header["buildings"]) for i in ids}
    court = {owner.get(i) for i, r in enumerate(header["rooms"]) if r["name"] == "foodcourt"}
    if not any(r["z"] >= 0 and (r["name"] in RECIPES or (r["name"] == "hall" and owner.get(i) in court))
               and sum(w * h for _x, _y, w, h in r["rects"]) >= MIN_AREA for i, r in enumerate(header["rooms"])):
        return collections.Counter()
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    done = collections.Counter()
    pieces = fountain_court(header, squares)              # before the islands take the floor
    if pieces:
        done["fountain court"] += 1
        done["_pieces"] += pieces
    done.update(furnish(header, squares))
    loose = floating_sinks(header, squares)
    if loose:
        done["floating sinks off"] += loose
    fittings = mall_bathrooms(header, squares)
    if fittings:
        done["mall bathrooms"] += 1
        done["_pieces"] += fittings
    if done:
        done["_cells"] = 1
        if write:
            out = Path(backup)
            out.mkdir(parents=True, exist_ok=True)
            for f in (head, pack):
                if not (out / f.name).exists():
                    shutil.copy2(f, out / f.name)
            with tempfile.TemporaryDirectory() as tmp:
                new = Path(tmp) / pack.name
                p.write_pack(new, version, header["lo"], header["hi"], squares)
                pack.write_bytes(new.read_bytes())        # in place: the test server's copy is a hard link
            head.write_bytes(p.write_header(header))
    return done


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = args[args.index("--backup") + 1] if "--backup" in args else None
    if write and backup is None:
        print("furnish_rooms: --write needs --backup DIR")
        return 2
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 6
    stems = sorted(f.stem for f in folder.glob("*.lotheader"))
    if "--cells" in args:
        stems = args[args.index("--cells") + 1].split(",")
    work = [(str(folder), s, write, backup) for s in stems]
    total: collections.Counter = collections.Counter()
    if jobs > 1 and len(work) > 1:
        with Pool(jobs) as pool:
            for got in pool.imap_unordered(do_cell, work, chunksize=20):
                total.update(got)
    else:
        for job in work:
            total.update(do_cell(job))
    rooms = {k: v for k, v in total.items() if not k.startswith("_")}
    print(f"furnish_rooms: {sum(rooms.values())} rooms {'furnished' if write else 'to furnish'} with "
          f"{total['_pieces']} tiles in {total['_cells']} cells: "
          + ", ".join(f"{k} {v}" for k, v in sorted(rooms.items(), key=lambda kv: -kv[1])))
    return 0 if write or not rooms else 1


if __name__ == "__main__":
    sys.exit(main())
