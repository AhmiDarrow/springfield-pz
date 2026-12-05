"""Partition the built Springfield military levels while keeping their lot geometry."""

from collections import Counter

import polish_house_lots as lot
import polish_underground as underground

CONCRETE = underground.WALLS["bunker"]
GLASS = {"w": "walls_commercial_01_64", "n": "walls_commercial_01_65"}
DOORWAY = {"w": "walls_commercial_01_58", "n": "walls_commercial_01_59"}
STEEL_DOOR = {"w": "fixtures_doors_01_24", "n": "fixtures_doors_01_25"}
EDGE = {"w": (-1, 0), "n": (0, -1)}
PARTITIONED = {"sgf_cheesebunker", "sgf_arms", "sgf_lab", "sgf_cages", "sgf_sealed", "sgf_albinolab"}


def layout(header, squares, protected, floor_names):
    names = header["names"]
    ids = {name: index for index, name in enumerate(names)}
    counts = Counter()

    def tiles(key):
        return [names[i] for i in squares.get(key, ())[1:]]

    def fit(x, y, z, edge, style):
        key = x, y, z
        dx, dy = EDGE[edge]
        other = x + dx, y + dy, z
        stack = tiles(key)
        far = tiles(other)
        if not stack or not far or stack[0] not in floor_names or far[0] not in floor_names:
            return
        if key in protected or other in protected:
            return
        if (GLASS[edge] in stack or DOORWAY[edge] in stack
                or CONCRETE[edge] in stack or CONCRETE["nw"] in stack):
            return
        if any(t.startswith(("fixtures_stairs_", "fixtures_doors_", "industry_01_1")) for t in stack):
            return
        crossing = CONCRETE["n" if edge == "w" else "w"]
        if crossing in stack:
            if style == "wall":
                value = squares[key]
                pos = stack.index(crossing) + 1
                squares[key] = [*value[:pos], lot._idx(names, ids, CONCRETE["nw"]), *value[pos + 1:]]
                counts["concrete corner"] += 1
            return
        if any(t.startswith(("walls_", "cave_sgf_01_3", "cave_sgf_01_4", "cave_sgf_01_5")) for t in stack[1:]):
            return
        if style == "door" and any(t == "furniture_storage_02_16" for t in (*stack, *far)):
            return
        objects = {"wall": (CONCRETE[edge],), "window": (GLASS[edge],),
                   "door": (DOORWAY[edge], STEEL_DOOR[edge])}[style]
        value = squares[key]
        squares[key] = [*value[:2], *[lot._idx(names, ids, t) for t in objects], *value[2:]]
        counts[style] += 1

    def run(x, y, z, edge, length, doors=(), windows=(), gaps=()):
        for i in range(length):
            if i not in gaps:
                style = "door" if i in doors else "window" if i in windows else "wall"
                fit(x + (i if edge == "n" else 0), y + (i if edge == "w" else 0), z, edge, style)

    for room in header["rooms"]:
        kind, z = room["name"], room["z"]
        if kind not in PARTITIONED or z >= 0:
            continue
        for x, y, width, height in room["rects"]:
            if kind == "sgf_cheesebunker":
                mid = width // 2
                for band in range(0, height - 7, underground.BAND):
                    band_y = y + band
                    depth = min(underground.BAND, height - band)
                    for spine in (mid - 2, mid + 2):
                        # Keep the second leaf of the original two-wide entrance open.
                        fit(x + spine, band_y + 7, z, "w", "door")
                    for side, (left, right) in enumerate(((0, mid - 2), (mid + 2, width))):
                        role = (band // underground.BAND + 3 * side) % 6
                        if role == 3:
                            continue  # preserve the open cheese and supply vaults
                        segment = right - left
                        cuts = [left + segment // 2]
                        if segment >= 29 and role in {0, 4, 5}:
                            cuts = [left + segment // 3, left + 2 * segment // 3]
                        for cut in cuts:
                            run(x + cut, band_y, z, "w", depth, doors=(8,), gaps=(7,))
            elif kind == "sgf_arms":
                # Inventory, stores, and equipment inspection off a central lane.
                for py in (y + 15, y + 31):
                    run(x, py, z, "n", width, doors=(20,), gaps=(19, 21, 22))
            elif kind == "sgf_lab":
                # The stair anteroom opens onto a central spine. The west
                # benches and east diagnostic rooms have their own entrances.
                run(x + 6, y + 6, z, "w", 10, doors=(3, 8), windows=(5, 6))
                run(x + 9, y + 3, z, "w", 13, doors=(2, 8), windows=(3, 4, 6, 9, 10))
                run(x + 10, y + 8, z, "n", 8, doors=(4,))
            elif kind == "sgf_cages":
                # Six observation rooms off the central corridor.
                for col in (6, 9):
                    run(x + col, y, z, "w", height,
                        doors=(2, 8, 14), windows=(3, 4, 9, 10, 15, 16))
                for py in (y + 6, y + 12):
                    run(x, py, z, "n", 7)
                    run(x + 9, py, z, "n", 9)
            elif kind == "sgf_sealed":
                # Offset steel doors through two decontamination vestibules.
                run(x + 6, y, z, "w", height, doors=(4,))
                run(x + 12, y, z, "w", height, doors=(7,))
            elif kind == "sgf_albinolab":
                run(x + 1, y + 7, z, "n", width - 1, doors=(2,), windows=(3,))
    return counts
