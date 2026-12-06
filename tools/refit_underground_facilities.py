"""Refurnish Springfield's installed underground facilities without rebuilding the map."""

import argparse
from collections import Counter, deque
from pathlib import Path

import partition_underground_facilities as partitions
import patch_underground_furnishings as earlier
import polish_house_lots as lot
import polish_underground as underground
import underground_walk as walk


def sprite(sheet, index):
    return f"{sheet}_{index}"


def medical(index):
    return sprite("location_community_medical_01", index)


def table(index):
    return sprite("furniture_tables_high_01", index)


def military(index):
    return sprite("location_military_generic_01", index)


BED_HEAD, BED_FOOT = underground.BED
CRATE, LOCKER, FRIDGE = earlier.CRATE, earlier.LOCKER, earlier.FRIDGE
CHAIR_S = earlier.CHAIR
CHAIR_N = "furniture_seating_indoor_01_51"
MILITARY_LOCKER = military(22)
SINK = earlier.INDUSTRIAL_SINK
TERMINAL = "appliances_com_01_54"
MICROSCOPE = medical(139)
WORKBENCH = medical(51)
CABINET = medical(39)
SINK_BENCH = (WORKBENCH, SINK)
STOVE = "appliances_cooking_01_55"
ROOM_FLOORS = {"sgf_lab": 26, "sgf_cages": 15, "sgf_sealed": 14, "sgf_albinolab": 26}
BAY_FLOORS = (18, 29, 28, 14, 26, 39)
FINISHES = {sprite("floors_interior_tilesandwood_01", i) for i in (*BAY_FLOORS, *ROOM_FLOORS.values())}
WALKABLE_FLOORS = earlier.FLOORS | FINISHES
WALL_NAMES = walk.NORTH | walk.WEST | walk.BOTH | {wall["se"] for wall in underground.WALLS.values()}
DOOR_NAMES = set(partitions.DOORWAY.values()) | set(partitions.STEEL_DOOR.values())

BUNKER = "sgf_cheesebunker"
FACILITIES = {"sgf_lab", "sgf_cages", "sgf_sealed", "sgf_albinolab", "sgf_arms",
              "sgf_leaseoffice", "sgf_lecompte", *earlier.LANDMARKS} - {"sgf_cavern"}
REFIT_ROOMS = {BUNKER, *FACILITIES}
OLD_FURNITURE = {
    earlier.TABLE, earlier.CHAIR, earlier.CABINET, earlier.RADIO, earlier.STEEL_SHELF,
    earlier.MEDICAL_DRAWERS, earlier.INDUSTRIAL_SINK, earlier.MESS_TABLE,
    FRIDGE, LOCKER, BED_HEAD, BED_FOOT,
}
NEW_FURNITURE = {
    CHAIR_N, MILITARY_LOCKER, TERMINAL, MICROSCOPE, WORKBENCH, CABINET, STOVE,
    medical(24), medical(72), medical(73), medical(116), medical(117),
    table(30), table(31), table(50), table(51), military(0), military(22),
    "fixtures_bathroom_01_31", "fixtures_bathroom_01_1",
}
EXISTING_TO_KEEP = {
    BUNKER: {CRATE},
    "sgf_arms": {CRATE, LOCKER},
    "sgf_leaseoffice": {CRATE, earlier.CABINET},
}


def orthogonal(key):
    x, y, z = key
    return [(x + dx, y + dy, z) for dx, dy in earlier.CARDINAL]


class Facility:
    def __init__(self, header, squares):
        self.squares = squares
        self.names = header["names"]
        self.index = {name: i for i, name in enumerate(self.names)}
        self.protected = set()
        self.placed = Counter()
        for (x, y, z), values in squares.items():
            if z >= 0:
                continue
            tiles = {self.names[i] for i in values[1:]}
            if tiles & DOOR_NAMES:
                for edge, door in partitions.STEEL_DOOR.items():
                    if door in tiles:
                        dx, dy = partitions.EDGE[edge]
                        self.protected.update(((x, y, z), (x + dx, y + dy, z)))
                continue
            if any(t.startswith(("fixtures_stairs_", "fixtures_doors_"))
                   or t in {"industry_01_10", "industry_01_11"} for t in tiles):
                for level in (z, z + 1):
                    self.protected.update((x + dx, y + dy, level)
                                          for dx in range(-2, 3) for dy in range(-2, 3))

    def tiles(self, key):
        return [self.names[t] for t in self.squares.get(key, ())[1:]]

    def walkable(self, key):
        floor, *props = self.tiles(key) or [None]
        return floor in WALKABLE_FLOORS and all(p in WALL_NAMES or p in DOOR_NAMES or p in earlier.NONBLOCKING for p in props)

    def neighbors(self, key, blocked):
        for dest in orthogonal(key):
            if dest in blocked or not self.walkable(dest):
                continue
            edge = walk.WEST if key[0] != dest[0] else walk.NORTH
            if not (edge | walk.BOTH).intersection(self.tiles(max(key, dest))):
                yield dest

    def place(self, kind, rect, z, x, y, pieces):
        rx, ry, rw, rh = rect
        objects = {(x + dx, y + dy, z): stack for dx, dy, *stack in pieces}
        if any(not (rx <= key[0] < rx + rw and ry <= key[1] < ry + rh)
               or key in self.protected or not self.walkable(key)
               or any(p not in earlier.NONBLOCKING for p in self.tiles(key)[1:])
               for key in objects):
            return False

        # Keep routes through the room intact even for multi-square furniture.
        blocked = set(objects)
        exits = {dest for key in blocked for dest in self.neighbors(key, blocked)}
        if len(exits) < 2:
            return False
        queue = deque([min(exits)])
        reached = set(queue)
        while queue and not exits <= reached:
            for dest in self.neighbors(queue.popleft(), blocked):
                if dest not in reached and abs(dest[0] - x) <= 7 and abs(dest[1] - y) <= 7:
                    reached.add(dest)
                    queue.append(dest)
        if not exits <= reached:
            return False

        for key, stack in objects.items():
            lot._put(self.squares, self.names, self.index, *key, self.squares[key][0], stack, replace=False)
        self.placed[kind] += sum(map(len, objects.values()))
        return True

    def finish_floor(self, rect, z, tile):
        x, y, w, h = rect
        name = sprite("floors_interior_tilesandwood_01", tile)
        for px in range(x, x + w):
            for py in range(y, y + h):
                key = px, py, z
                stack = self.tiles(key)
                if stack and stack[0] in FINISHES and key not in self.protected:
                    value = self.squares[key]
                    self.squares[key] = [value[0], lot._idx(self.names, self.index, name), *value[2:]]

    def remove_prior_layout(self, kind, rect, z):
        removable = (OLD_FURNITURE | NEW_FURNITURE) - EXISTING_TO_KEEP.get(kind, set())
        x, y, w, h = rect
        for px in range(x, x + w):
            for py in range(y, y + h):
                key = px, py, z
                if self.tiles(key) and self.tiles(key)[0] in WALKABLE_FLOORS:
                    value = self.squares[key]
                    self.squares[key] = value[:2] + [i for i in value[2:] if self.names[i] not in removable]


# Coordinates within each group are tile offsets. Keep paired beds and tables
# intact and put tabletop instruments on the same square as their surface.
BERTH = ((0, 0, BED_HEAD), (0, 1, BED_FOOT), (1, 0, LOCKER))
EXAM = ((0, 0, medical(73)), (0, 1, medical(72)), (1, 0, medical(24)))
DESK = ((0, 0, table(30), TERMINAL), (1, 0, table(31)), (0, 1, CHAIR_N))
DINING = ((0, 0, table(50)), (1, 0, table(51)), (0, 1, CHAIR_N), (1, -1, CHAIR_S))
BENCH = ((0, 0, table(50), MICROSCOPE), (1, 0, table(51)), (0, 1, CHAIR_N))
EQUIPMENT = ((0, 0, medical(116)), (1, 0, medical(117)))
WASH = ((0, 0, *SINK_BENCH), (1, 0, CABINET))
GALLEY = ((0, 0, FRIDGE), (1, 0, STOVE), (2, 0, WORKBENCH))
STORAGE = ((0, 0, MILITARY_LOCKER), (1, 0, military(0)), (2, 0, military(0)))
HYGIENE = ((0, 0, "fixtures_bathroom_01_31"), (2, 0, "fixtures_bathroom_01_1"))
COMMAND_BRIEFING = ((0, 0, table(50)), (1, 0, table(51)), (0, 1, CHAIR_N), (0, -1, CHAIR_S))


def bunker_bays(place, finish, rect):
    x, y, w, h = rect
    center = w // 2
    finish((x + center - 1, y + 1, 2, h - 2), 28)
    # Off both sides of the existing four-tile main corridor.
    for band in range(0, h, underground.BAND):
        depth = min(underground.BAND, h - band)
        if depth < 8:
            continue
        for side, (start, stop) in enumerate(((3, center - 4), (center + 5, w - 2))):
            function = (band // underground.BAND + 3 * side) % 6
            finish((x + start - 1, y + band + 1, stop - start, depth - 2), BAY_FLOORS[function])
            primary, secondary, step = (
                (BERTH, BERTH, 4),
                (DESK, COMMAND_BRIEFING, 5),
                (DINING, DINING, 5),
                (STORAGE, STORAGE, 4),
                (EXAM, WASH, 5),
                (HYGIENE, WASH, 5),
            )[function]
            for col in range(start, stop - 2, step):
                if not place(x + col, y + band + 3, primary):
                    place(x + col, y + band + 4, primary)
                if depth >= 13 and not place(x + col, y + band + 11, secondary):
                    place(x + col, y + band + 12, secondary)
            if depth >= 14:
                for col in range(start + 1, stop - 3, 6):
                    if function == 2:
                        place(x + col, y + band + 14, GALLEY)
                    elif function != 5:
                        place(x + col, y + band + 14, ((0, 0, MILITARY_LOCKER), (1, 0, CABINET)))


def dress_room(facility, kind, rect, z):
    x, y, w, h = rect

    def place(px, py, group):
        return facility.place(kind, rect, z, px, py, group)

    if kind in ROOM_FLOORS:
        facility.finish_floor(rect, z, ROOM_FLOORS[kind])

    if kind == BUNKER:
        bunker_bays(place, lambda area, tile: facility.finish_floor(area, z, tile), rect)
    elif kind == "sgf_lab":
        facility.finish_floor((x + 6, y + 5, 3, h - 5), z, 28)
        # Wet bench and microscopy on the west. Diagnostic beds and monitoring on the east.
        for dx, dy, group in (
            (2, 3, BENCH), (2, 7, EQUIPMENT), (2, 11, WASH),
            (7, 4, BENCH), (7, 9, EQUIPMENT),
            (13, 3, EXAM), (13, 7, EXAM), (13, 11, DESK),
            (2, 13, ((0, 0, CABINET), (1, 0, FRIDGE))),
            (7, 12, ((0, 0, table(50), MICROSCOPE), (1, 0, table(51)))),
            (7, 2, ((0, 0, CABINET), (1, 0, MILITARY_LOCKER))),
            (11, 4, ((0, 0, CABINET),)), (11, 9, ((0, 0, MILITARY_LOCKER),)),
            (15, 13, ((0, 0, CABINET), (1, 0, MILITARY_LOCKER))),
        ):
            place(x + dx, y + dy, group)
    elif kind == "sgf_cages":
        facility.finish_floor((x + 6, y, 3, h), z, 28)
        # Leave the approach from the lab and the central observation aisle open.
        for dy in (3, 8, 13):
            place(x + 2, y + dy, EXAM)
            place(x + w - 5, y + dy, EXAM)
        for dy in (4, 10, 15):
            place(x + 5, y + dy, ((0, 0, CABINET),))
        place(x + w - 7, y + 11, DESK)
        place(x + w - 5, y + h - 3, WASH)
    elif kind == "sgf_sealed":
        facility.finish_floor((x + 6, y + 1, 6, h - 1), z, 26)
        # Three compact rooms: receiving, washdown, and clean-side stores.
        place(x + 2, y + 2, STORAGE)
        place(x + 2, y + h - 3, STORAGE)
        place(x + 7, y + 2, HYGIENE)
        place(x + 8, y + h - 3, WASH)
        place(x + 13, y + 2, STORAGE)
        place(x + 13, y + h - 3, ((0, 0, MILITARY_LOCKER), (1, 0, CABINET)))
    elif kind == "sgf_albinolab":
        place(x + 1, y + 5, BENCH)
        place(x + w - 2, y + 7, EXAM[:2])
        place(x + 1, y + h - 2, WASH)
        place(x + w - 2, y + h - 2, ((0, 0, CABINET),))
        place(x + 1, y + h - 4, ((0, 0, FRIDGE),))
    elif kind == "sgf_arms":
        facility.finish_floor((x + w // 2 - 1, y + 1, 3, h - 2), z, 28)
        # Retain the original kit lockers and boxes. Furnish inventory stations between them.
        for dy in range(5, h - 4, 8):
            for dx in range(4, w - 4, 10):
                place(x + dx, y + dy, DESK)
                place(x + dx + 4, y + dy + 3, STORAGE)
    elif kind == "sgf_leaseoffice":
        place(x + 3, y + 3, DESK)
        place(x + w - 5, y + 4, DESK)
        place(x + 3, y + h - 3, ((0, 0, CABINET), (2, 0, MILITARY_LOCKER)))
    elif kind == "sgf_lecompte":
        # Long tenant access runs get reference points along the edge.
        for dy in range(7, h - 5, 16):
            place(x + w - 2, y + dy, ((0, 0, MILITARY_LOCKER),))
        for dx in range(7, w - 5, 22):
            place(x + dx, y + h - 2, ((0, 0, MILITARY_LOCKER),))
    elif w >= 6 and h >= 8:
        # Utility stops at cellar and cave approaches. Never fill the descent.
        place(x + 1, y + h - 3, ((0, 0, MILITARY_LOCKER),))
        place(x + w - 2, y + h - 3, ((0, 0, WORKBENCH),))


def refit(header, squares):
    facility = Facility(header, squares)
    for room in header["rooms"]:
        kind, z = room["name"], room["z"]
        if kind not in REFIT_ROOMS or z >= 0:
            continue
        for rect in room["rects"]:
            facility.remove_prior_layout(kind, rect, z)
            dress_room(facility, kind, rect, z)
        if kind == "sgf_breach":
            # These irregular cellars are encoded as one-row strips.
            for x, y, width, height in sorted(room["rects"]):
                if width >= 4:
                    facility.place(kind, (x, y, width, height), z, x + 1, y,
                                   ((0, 0, MILITARY_LOCKER),))
    return facility.placed


def stage_cell(source, stage, cell):
    head, pack = f"{cell}.lotheader", f"world_{cell}.lotpack"
    header = lot.read_header(source / head)
    squares = lot.read_pack(source / pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    old = {key: tuple(value) for key, value in squares.items()}
    original_routes = walk.walk(header, squares)
    entrances = [(entry["top"], entry["lowest"]) for entry in original_routes]
    # Derive structure before furniture so room layout respects the new walls.
    # Only the original stairs/landings are protected on both sides of wall construction.
    stairs_only = set()
    for (x, y, z), value in squares.items():
        if z < 0 and any(header["names"][i].startswith("fixtures_stairs_") for i in value[1:]):
            for level in (z, z + 1):
                stairs_only.update((x + dx, y + dy, level) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    architecture = partitions.layout(header, squares, stairs_only, WALKABLE_FLOORS)
    assert walk.walk(header, squares) == original_routes, f"Partition cuts off floor in {cell}"
    counts = refit(header, squares)
    counts.update(architecture)
    changed = {key for key in old if old[key] != tuple(squares[key])}
    assert old.keys() == squares.keys()
    for key in changed:
        assert key[2] < 0 and old[key][0] == squares[key][0]
        if old[key][1] != squares[key][1]:
            assert all(header["names"][i] in FINISHES for i in (old[key][1], squares[key][1]))
    if not changed:
        return False, counts
    blocked = {key for key in changed if any(
        header["names"][i] in (OLD_FURNITURE | NEW_FURNITURE) for i in squares[key][2:]
    ) and old[key][2:] != tuple(squares[key][2:])}
    verified = walk.walk(header, {key: value for key, value in squares.items() if key not in blocked})
    assert [(entry["top"], entry["lowest"]) for entry in verified] == entrances, cell
    stable = {key: tuple(value) for key, value in squares.items()}
    assert not partitions.layout(header, squares, stairs_only, WALKABLE_FLOORS)
    refit(header, squares)
    assert all(stable[key] == tuple(squares[key]) for key in stable), f"Refit is not repeatable for {cell}"
    (stage / head).write_bytes(lot.write_header(header))
    lot.write_pack(stage / pack, version, header["lo"], header["hi"], squares)
    verified = lot.read_pack(stage / pack, header["lo"], header["hi"])
    assert verified.pop("__version__") == version and verified == squares
    assert lot.read_header(stage / head) == header
    print(cell, len(changed), "squares refitted, stair routes checked:", len(entrances))
    return True, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--cells", required=True, help="comma-separated installed cell names")
    args = parser.parse_args()
    args.stage.mkdir(parents=True, exist_ok=True)
    if args.stage.resolve() == args.source.resolve() or any(args.stage.iterdir()):
        parser.error("stage must be an empty folder separate from source")
    totals = Counter()
    for cell in args.cells.split(","):
        changed, counts = stage_cell(args.source, args.stage, cell)
        if changed:
            totals.update(counts)
    for name, count in sorted(totals.items()):
        print(name, count)
    print("Furniture and architectural pieces placed:", totals.total())


if __name__ == "__main__":
    main()
