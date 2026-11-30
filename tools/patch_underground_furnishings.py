"""Dress existing Springfield underground cells and stage verified map patches."""
import argparse
from collections import Counter, deque
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import polish_house_lots as lot
import polish_underground as underground
import underground_walk as walk

CHAIR = "furniture_seating_indoor_01_50"
CRATE, TABLE, FRIDGE = underground.CRATE, underground.TABLE, underground.FRIDGE
LOCKER, CABINET, RADIO = underground.LOCKER, underground.CABINET, underground.RADIO
LAMP = underground.HUNG_LAMP
FLOORS = {*underground.FLOORS["mine"], *underground.FLOORS["cave"],
          "floors_interior_tilesandwood_01_18"}
EDGES = walk.WEST | walk.NORTH | walk.BOTH
LANDMARKS = {
    "sgf_breach", "sgf_cavern", "sgf_cavernmouth", "sgf_quarryshaft",
    "sgf_sequiotacave", "sgf_wilsoncave", "sgf_winokacave",
}
FACILITIES = {
    "sgf_leaseoffice": (CABINET, TABLE, CHAIR, RADIO),
    "sgf_stairwell": (LAMP,),
    "sgf_lecompte": (TABLE, CHAIR, CABINET, LAMP),
    "sgf_arms": (TABLE, CHAIR, CHAIR),
    "sgf_sealed": (CRATE, LOCKER, TABLE, CHAIR),
    "sgf_lab": (TABLE, CABINET, CHAIR, FRIDGE, RADIO, LAMP),
    "sgf_cages": (LOCKER, TABLE, CHAIR, LAMP),
    "sgf_albinolab": (TABLE, CHAIR, CABINET, LAMP),
}
STEEL_SHELF = "furniture_shelving_01_29"
MEDICAL_DRAWERS = "location_community_medical_01_36"
INDUSTRIAL_SINK = "fixtures_sinks_01_17"
MESS_TABLE = "furniture_tables_high_01_14"
CARDINAL = ((-1, 0), (1, 0), (0, -1), (0, 1))
# Existing objects that stand on floor and can block a pedestrian.
NONBLOCKING = {LAMP, "lighting_indoor_01_0"}


def dress(header, squares, cell):
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    protected = set()
    additions = {}
    stats = Counter()
    pockets = {}

    def tiles(key):
        return [names[t] for t in squares.get(key, ())[1:]]

    for (x, y, z), values in squares.items():
        if not any(names[t].startswith(("fixtures_stairs_", "fixtures_doors_")) for t in values[1:]):
            continue
        for floor in (z, z + 1):
            if floor < 0:
                protected.update((x + dx, y + dy, floor) for dx in range(-2, 3) for dy in range(-2, 3))

    def passable(key):
        floor, *props = tiles(key) or [None]
        return floor in FLOORS and all(p in EDGES or p in NONBLOCKING for p in props)

    def adjacent(key):
        x, y, z = key
        for dx, dy in CARDINAL:
            nxt = x + dx, y + dy, z
            blockers = set(tiles(max(key, nxt)))
            if passable(nxt) and not blockers & (walk.BOTH | (walk.WEST if dx else walk.NORTH)):
                yield nxt

    def has_detour(key):
        # Removing a square preserves routes if its accessible neighbors can
        # still reach one another using a short detour on the same level.
        neighbors = set(adjacent(key))
        if len(neighbors) < 2:
            return False
        x, y, _ = key
        start = min(neighbors)
        seen = {key, start}
        queue = deque([start])
        while queue and neighbors - seen:
            for nxt in adjacent(queue.popleft()):
                if nxt in seen or max(abs(nxt[0] - x), abs(nxt[1] - y)) > 4:
                    continue
                seen.add(nxt)
                queue.append(nxt)
        return neighbors <= seen

    def place(key, tile, room):
        existing = tiles(key)
        if existing and existing[0] in FLOORS and existing[1:] == [tile]:
            return True
        if key in protected or len(existing) != 1 or existing[0] not in FLOORS:
            return False
        if tile not in NONBLOCKING and not has_detour(key):
            return False
        lot._put(squares, names, lookup, *key, squares[key][0], [tile], replace=False)
        additions[key] = tile
        stats[room] += 1
        return True

    for room in header["rooms"]:
        kind, z = room["name"], room["z"]
        if z >= 0 or not kind.startswith("sgf_"):
            continue
        stats.setdefault(kind, 0)
        for x, y, width, height in room["rects"]:
            if kind in {"sgf_warehouse", "sgf_cheesecold"}:
                spacing = 9 if kind == "sgf_warehouse" else 7
                for dy in range(4, height - 3, spacing):
                    for dx in range(4, width - 3):
                        # Three-crate pallets with gaps, plus wider cross aisles.
                        if dx % 6 in (0, 1, 2) and abs(dx - width // 2) > 2:
                            place((x + dx, y + dy, z), CRATE, kind)
                            if kind == "sgf_warehouse" and height >= 24:
                                place((x + dx, y + dy + 1, z), CRATE, kind)
                # Fill the warehouse with pallet-sized groups between the
                # original rows. Leave a central lane in each storage room.
                for dy in range(3, height - 3):
                    if dy % 6 not in (2, 3, 4) or abs(dy - height // 2) <= 2:
                        continue
                    for dx in range(3, width - 3):
                        if dx % 7 not in (2, 3, 4, 5) or abs(dx - width // 2) <= 2:
                            continue
                        key = x + dx, y + dy, z
                        # Leave an aisle-facing side on every adjacent box.
                        neighbors = [(key[0] + ox, key[1] + oy, z) for ox, oy in CARDINAL]
                        if all(any(nxt != key for nxt in adjacent(box))
                               for box in neighbors if CRATE in tiles(box)):
                            place(key, CRATE, kind)
                # Pack the remaining floor around two-tile cross aisles.
                # Fill paired rows first, then use any surplus aisle squares.
                rows = sorted(range(1, height - 1), key=lambda row: (row % 4 in (0, 3), row))
                for dy in rows:
                    if height // 2 - 1 <= dy <= height // 2:
                        continue
                    for dx in range(1, width - 1):
                        if width // 2 - 1 <= dx <= width // 2:
                            continue
                        key = x + dx, y + dy, z
                        if key in protected or len(tiles(key)) != 1:
                            continue
                        neighbors = [(key[0] + ox, key[1] + oy, z) for ox, oy in CARDINAL]
                        if all(any(nxt != key for nxt in adjacent(prop))
                               for prop in neighbors if {CRATE, FRIDGE} & set(tiles(prop))):
                            place(key, CRATE, kind)
            elif kind == "sgf_cheesebunker":
                aisle = width // 2
                for band in range(0, height - 8, underground.BAND):
                    for start, stop in ((4, aisle - 5), (aisle + 5, width - 4)):
                        theme = (CRATE, LOCKER, CHAIR, CABINET)[(band // underground.BAND + (start > 4)) % 4]
                        for dx in range(start, stop, 4):
                            place((x + dx, y + band + 5, z), theme, kind)
                            second_row = band + (6 if theme == CHAIR else 12)
                            if second_row < height - 2:
                                place((x + dx, y + second_row, z), TABLE if theme == CHAIR else theme, kind)
                        # Small stations along the back half of each bay.
                        for dx in range(start + 1, stop, 7):
                            dy = band + 9
                            if dy + 1 >= height - 2:
                                continue
                            station = (STEEL_SHELF, LOCKER, MESS_TABLE, TABLE)[
                                (band // underground.BAND + (start > 4)) % 4]
                            if place((x + dx, y + dy, z), station, kind) and station in (MESS_TABLE, TABLE):
                                place((x + dx, y + dy + 1, z), CHAIR, kind)
            if kind in FACILITIES:
                props = FACILITIES[kind]
                for row in range(3, height - 2, 5):
                    for col in range(2, width - 2, 3):
                        tile = props[((row - 3) // 5 + (col - 2) // 3) % len(props)]
                        place((x + col, y + row, z), tile, kind)
            if kind == "sgf_lab":
                # Perimeter instruments and drawers around paired workstations.
                for dy in range(3, height - 2, 4):
                    place((x + 2, y + dy, z), MEDICAL_DRAWERS, kind)
                    place((x + width - 3, y + dy, z), STEEL_SHELF, kind)
                for dx in range(5, width - 4, 4):
                    for dy in range(5, height - 2, 5):
                        if place((x + dx, y + dy, z), TABLE, kind):
                            place((x + dx, y + dy - 1, z), CHAIR, kind)
                place((x + width - 3, y + height - 3, z), INDUSTRIAL_SINK, kind)
            elif kind == "sgf_cages":
                # Keep the center clear for passage between observation stations.
                for dy in range(3, height - 2, 5):
                    for dx in (2, width - 3):
                        place((x + dx, y + dy, z), LOCKER, kind)
                    for dx in (5, width - 6):
                        if place((x + dx, y + dy, z), TABLE, kind):
                            place((x + dx, y + dy - 1, z), CHAIR, kind)
                place((x + 2, y + height - 3, z), INDUSTRIAL_SINK, kind)
            elif kind == "sgf_sealed":
                for dy in range(2, height - 2, 3):
                    for dx in (2, 3, width - 4, width - 3):
                        place((x + dx, y + dy, z), STEEL_SHELF if dx in (2, width - 3) else CRATE, kind)
            elif kind in LANDMARKS or (kind.startswith(("sgf_caveleg", "sgf_deepleg", "sgf_leg_"))
                                      and underground.mix(*cell) % 5 == 0):
                # Caves use horizontal strips to encode irregular rooms.
                # Group their individual floor squares before choosing a pocket.
                size = 48 if kind in LANDMARKS else 96
                for px in range(max(x, 2), min(x + width, 254)):
                    for py in range(max(y, 2), min(y + height, 254)):
                        key = (px // size, py // size, z, kind)
                        pockets.setdefault(key, set()).add((px, py, z))

    for (_, _, _, kind), floor in sorted(pockets.items()):
        def preference(key):
            return CRATE not in tiles(key), underground.mix(*key[:2]), key

        candidates = sorted(floor, key=preference)
        for x, y, z in candidates:
            key = x, y, z
            # Select a pocket with room on both sides of the crate.
            if CRATE not in tiles(key) and sum(passable((x + dx, y + dy, z)) for dx, dy in CARDINAL) < 3:
                continue
            if not place(key, CRATE, kind):
                continue
            neighbors = [(x + dx, y + dy, z) for dx, dy in CARDINAL]
            if not any(LAMP in tiles(nxt) for nxt in neighbors):
                for nxt in neighbors:
                    if nxt in floor and place(nxt, LAMP, kind):
                        break
            break
    return additions, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--cells", help="limit staging to these comma-separated cell names")
    args = parser.parse_args()
    if args.source.resolve() == args.stage.resolve():
        parser.error("stage must be separate from source")
    args.stage.mkdir(parents=True, exist_ok=True)
    if any(args.stage.iterdir()):
        parser.error("stage must be empty")
    counts = Counter()
    reviewed = changed = stairs = 0
    selected = args.cells.split(",") if args.cells else None
    headers = (args.source / f"{cell}.lotheader" for cell in selected) if selected else args.source.glob("*.lotheader")
    for head in sorted(headers):
        if b"sgf_" not in head.read_bytes():
            continue
        header = lot.read_header(head)
        if not any(r["z"] < 0 and r["name"].startswith("sgf_") for r in header["rooms"]):
            continue
        reviewed += 1
        pack = args.source / f"world_{head.stem}.lotpack"
        squares = lot.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        cell = tuple(map(int, head.stem.split("_")))
        names = header["names"]
        has_surface_stair = any(z == -1 and any(names[t] in walk.TOP for t in values[1:])
                                for (_, _, z), values in squares.items())
        baseline = walk.walk(header, squares) if has_surface_stair else []
        additions, stats = dress(header, squares, cell)
        counts.update(stats)
        if baseline:
            # Exercise the stair walker with the newly placed furniture
            # treated as solid for this check.
            obstructed = {k: v for k, v in squares.items() if k not in additions or additions[k] == LAMP}
            verified = walk.walk(header, obstructed)
            assert [(e["top"], e["lowest"]) for e in verified] == [
                (e["top"], e["lowest"]) for e in baseline], (head, verified)
            stairs += len(verified)
        if not additions:
            continue
        changed += 1
        assert all(len(squares[key]) == 3 and key[2] < 0 for key in additions)
        assert not dress(header, squares, cell)[0], f"Patch would change {head.stem} on a second run"
        out_head, out_pack = args.stage / head.name, args.stage / pack.name
        out_head.write_bytes(lot.write_header(header))
        lot.write_pack(out_pack, version, header["lo"], header["hi"], squares)
        assert lot.read_header(out_head) == header, out_head
        reread = lot.read_pack(out_pack, header["lo"], header["hi"])
        assert reread.pop("__version__") == version and reread == squares, out_pack
    print(f"Reviewed {reviewed} underground cells, staged {changed}, checked {stairs} surface stairs.")
    for room, count in sorted(counts.items()):
        print(f"{room}: {count}")
    print(f"Total added: {counts.total()}")


if __name__ == "__main__":
    main()
