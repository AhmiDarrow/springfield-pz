"""A second pass over lots so streets, doors, and houses read as places.

Glued town houses are split into the dwellings you can walk between: rooms
join when they share a door, or an opening at least two tiles wide. A solid
wall is a property line. Where two kitchens meet along that line, one tile
comes out for a grass yard, taken from closets and the deeper side, never
from a kitchen or a bathroom, and never from a bedroom that would drop
under four tiles. Closets then join the bedroom they touch. Halls and
dining rooms join the living room.

A house with no door toward a street gets one on that side. A one-tile road
with an open shoulder gets a second lane. That lane stays off the tiles next
to a house, and it does not pave the grass already sitting between two roads.

    py -3 tools/map_sense.py --check 4 10
    py -3 tools/map_sense.py --towns
    py -3 tools/map_sense.py --city
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import polish_house_lots as p  # noqa: E402

GRASS = "blends_natural_01_37"
INTO = {
    "closet": "bedroom",
    "kidsbedroom": "bedroom",
    "hall": "livingroom",
    "dining": "livingroom",
    "diningroom": "livingroom",
    "office": "livingroom",
    "laundry": "kitchen",
}
DROP = ("furniture_storage", "furniture_shelving_", "carpentry_", "trash_")
# Basic wooden house door. Frame 0 / door 0 face west. Frame 1 / door 1 face north.
DOOR = {
    "N": ("fixtures_doors_frames_01_1", "fixtures_doors_02_1"),
    "W": ("fixtures_doors_frames_01_0", "fixtures_doors_02_0"),
}
KEEP_NAMES = {"livingroom", "dining", "diningroom", "bedroom", "kidsbedroom"}
YARD_NAMES = {"closet", "hall", "office", "laundry"}
PREFER_DOOR = ("livingroom", "kitchen", "diningroom", "dining", "hall", "bedroom", "kidsbedroom")


def rects_from(cells: set[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    if not cells:
        return []
    by_y: dict[int, list[int]] = {}
    for x, y in cells:
        by_y.setdefault(y, []).append(x)
    runs = []
    for y, xs in by_y.items():
        xs = sorted(set(xs))
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            runs.append((start, y, prev - start + 1))
            start = prev = x
        runs.append((start, y, prev - start + 1))
    runs.sort()
    used = set()
    rects = []
    for i, (x, y, w) in enumerate(runs):
        if i in used:
            continue
        h = 1
        while True:
            nxt = (x, y + h, w)
            found = next((j for j, r in enumerate(runs) if j not in used and r == nxt), None)
            if found is None:
                break
            used.add(found)
            h += 1
        used.add(i)
        rects.append((x, y, w, h))
    # cells_of ignores a rect bigger than 80. Cut those so a later pass still sees the room.
    boxed = []
    for x, y, w, h in rects:
        for x0 in range(x, x + w, 80):
            for y0 in range(y, y + h, 80):
                boxed.append((x0, y0, min(80, x + w - x0), min(80, y + h - y0)))
    return boxed


def bbox(cells: set[tuple[int, int]]):
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    return min(xs), min(ys), max(xs), max(ys)


def tile_names(vals, names) -> list[str]:
    if not vals:
        return []
    return [names[i] for i in vals[1:] if i < len(names)]


def is_road_tile(tiles: list[str]) -> bool:
    return any(t.startswith("blends_street") or t.startswith("location_road") for t in tiles)


def road_set(squares, names) -> set[tuple[int, int]]:
    out = set()
    for (x, y, z), vals in squares.items():
        if z == 0 and isinstance(vals, list) and is_road_tile(tile_names(vals, names)):
            if not any(t.startswith("walls_exterior") for t in tile_names(vals, names)):
                out.add((x, y))
    return out


def house_parts(header):
    """Yield (building index list, room dicts) for ordinary houses."""
    for ids in header["buildings"]:
        parts = []
        kinds = set()
        for i in ids:
            if not (0 <= i < len(header["rooms"])):
                continue
            room = header["rooms"][i]
            if room["z"] != 0 or room["name"].startswith("empty"):
                continue
            cells = p.cells_of(room["rects"])
            if not cells:
                continue
            kinds.add(room["name"])
            parts.append({"i": i, "name": room["name"], "cells": set(cells), "room": room})
        ground = set()
        for part in parts:
            if part["name"] not in ("shed", "garage", "garagestorage"):
                ground |= part["cells"]
        if "bedroom" in kinds and "kitchen" in kinds and ground and len(ground) <= 1500:
            yield ids, [part for part in parts if part["name"] not in ("shed", "garage", "garagestorage")]


def _neighbors(x, y):
    return ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))


def _touch_count(a: set, b: set) -> int:
    n = 0
    for x, y in a:
        for nb in _neighbors(x, y):
            if nb in b:
                n += 1
    return n


def _classify(squares, names, flags, tile, side) -> str:
    vals = squares.get((tile[0], tile[1], 0))
    if not vals:
        return "missing"
    door = wall = False
    for idx in vals[1:]:
        if idx >= len(names):
            continue
        name = names[idx]
        if flags.get(name) != side:
            continue
        if name.startswith("fixtures_doors"):
            door = True
        elif name.startswith("walls_"):
            wall = True
    if door:
        return "door"
    if wall:
        return "wall"
    return "open"


def _shared_kinds(squares, names, flags, a: set, b: set) -> Counter:
    kinds: Counter = Counter()
    for x, y in a:
        if (x, y + 1) in b:
            kinds[_classify(squares, names, flags, (x, y + 1), "N")] += 1
        elif (x, y - 1) in b:
            kinds[_classify(squares, names, flags, (x, y), "N")] += 1
        elif (x + 1, y) in b:
            kinds[_classify(squares, names, flags, (x + 1, y), "W")] += 1
        elif (x - 1, y) in b:
            kinds[_classify(squares, names, flags, (x, y), "W")] += 1
    return kinds


def _comp_cells(comp) -> set:
    cells = set()
    for part in comp:
        cells |= part["cells"]
    return cells


def dwellings(parts, squares, names, flags):
    """Rooms you can walk between, then any closet left outside joins the house it touches."""
    parent = list(range(len(parts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(parts):
        for j in range(i + 1, len(parts)):
            kinds = _shared_kinds(squares, names, flags, a["cells"], parts[j]["cells"])
            if kinds["door"] or kinds["open"] >= 2:
                parent[find(j)] = find(i)
    groups: dict[int, list] = {}
    for i, part in enumerate(parts):
        groups.setdefault(find(i), []).append(part)
    comps = list(groups.values())
    changed = True
    while changed:
        changed = False
        kitchens = [c for c in comps if any(part["name"] == "kitchen" for part in c)]
        if not kitchens:
            break
        still = []
        for comp in comps:
            if any(part["name"] == "kitchen" for part in comp):
                continue
            cells = _comp_cells(comp)
            best = None
            for host in kitchens:
                n = _touch_count(cells, _comp_cells(host))
                if n and (best is None or n > best[0]):
                    best = (n, host)
            if best:
                best[1].extend(comp)
                changed = True
            else:
                still.append(comp)
        comps = kitchens + still
    return comps


def _has_exterior(vals, names, flags, side: str) -> bool:
    for idx in vals[1:]:
        if idx >= len(names):
            continue
        name = names[idx]
        if flags.get(name) == side and name.startswith("walls_exterior") and "roof" not in name:
            return True
    return False


def _strip_interior(vals, names, flags, side: str) -> int:
    keep = [vals[0]]
    removed = 0
    for idx in vals[1:]:
        if idx >= len(names):
            keep.append(idx)
            continue
        name = names[idx]
        if flags.get(name) == side and (
            name.startswith("walls_interior_") or name.startswith("fixtures_doors_")
        ):
            removed += 1
            continue
        keep.append(idx)
    if removed:
        vals[:] = keep
    return removed


def _ensure_wall(squares, names, lookup, flags, x, y, z, wall, side, create: bool) -> None:
    if not (0 <= x <= 255 and 0 <= y <= 255):
        return
    row = squares.get((x, y, z))
    if row is None:
        if create:
            squares[(x, y, z)] = [p.NONE_ROOM, p._idx(names, lookup, wall)]
        return
    if _has_exterior(row, names, flags, side):
        return
    row.append(p._idx(names, lookup, wall))


def _apply_gap(squares, names, lookup, flags, removed, kept, lo, hi) -> None:
    grass = p._idx(names, lookup, GRASS)
    wood_n = p.WOOD_N
    wood_w = p.WOOD_W
    for x, y in removed:
        for z in range(lo, hi + 1):
            if z == 0:
                squares[(x, y, 0)] = [p.NONE_ROOM, grass]
            else:
                squares.pop((x, y, z), None)
        # South wall of the northern house sits on this yard tile. East wall too.
        if (x, y - 1) in kept:
            _ensure_wall(squares, names, lookup, flags, x, y, 0, wood_n, "N", False)
            for z in range(lo, hi + 1):
                if z != 0 and squares.get((x, y - 1, z)):
                    _ensure_wall(squares, names, lookup, flags, x, y, z, wood_n, "N", True)
        if (x - 1, y) in kept:
            _ensure_wall(squares, names, lookup, flags, x, y, 0, wood_w, "W", False)
            for z in range(lo, hi + 1):
                if z != 0 and squares.get((x - 1, y, z)):
                    _ensure_wall(squares, names, lookup, flags, x, y, z, wood_w, "W", True)
        if (x, y + 1) in kept:
            for z in range(lo, hi + 1):
                row = squares.get((x, y + 1, z))
                if not row:
                    continue
                _strip_interior(row, names, flags, "N")
                _ensure_wall(squares, names, lookup, flags, x, y + 1, z, wood_n, "N", False)
        if (x + 1, y) in kept:
            for z in range(lo, hi + 1):
                row = squares.get((x + 1, y, z))
                if not row:
                    continue
                _strip_interior(row, names, flags, "W")
                _ensure_wall(squares, names, lookup, flags, x + 1, y, z, wood_w, "W", False)


def _precious(squares, names, x, y, lo, hi) -> bool:
    """Beds and stairs stay. A yard does not cut through them."""
    for z in range(lo, hi + 1):
        for name in tile_names(squares.get((x, y, z)), names):
            if name.startswith(("fixtures_stairs", "furniture_bedding", "furniture_seating")):
                return True
    return False


def _edge_victims(donor, other: set, squares, names, lo, hi) -> set:
    victims = []
    for part in donor:
        edge = [
            c
            for c in part["cells"]
            if any(nb in other for nb in _neighbors(*c))
            and not _precious(squares, names, c[0], c[1], lo, hi)
        ]
        if not edge:
            continue
        if part["name"] in ("kitchen", "bathroom"):
            continue
        if part["name"] in YARD_NAMES:
            spare = len(part["cells"])
        else:
            spare = len(part["cells"]) - 4
        # Take the whole shared edge or leave it. A partial cut leaves a one-tile finger.
        if spare < len(edge):
            continue
        victims.extend(edge)
    return set(victims)


def _punch_upper(header, ids, removed) -> None:
    if not removed:
        return
    idset = set(ids)
    for i, room in enumerate(header["rooms"]):
        if i not in idset or room["z"] == 0 or not room["rects"]:
            continue
        cells = p.cells_of(room["rects"])
        if not (cells & removed):
            continue
        cells -= removed
        room["rects"] = rects_from(cells)
        if not cells and i in ids:
            ids.remove(i)


def carve_yards(comps, squares, names, lookup, flags, header, ids, stats) -> None:
    rich = [c for c in comps if any(part["name"] == "kitchen" for part in c)]
    removed_all = set()
    for i, left in enumerate(rich):
        for right in rich[i + 1:]:
            lc, rc = _comp_cells(left), _comp_cells(right)
            if _touch_count(lc, rc) < 3:
                continue
            options = (
                (left, _edge_victims(left, rc, squares, names, header["lo"], header["hi"])),
                (right, _edge_victims(right, lc, squares, names, header["lo"], header["hi"])),
            )
            donor, victims = max(options, key=lambda item: len(item[1]))
            if len(victims) < 3:
                continue
            for part in donor:
                part["cells"] -= victims
            kept = set()
            for comp in comps:
                kept |= _comp_cells(comp)
            _apply_gap(squares, names, lookup, flags, victims, kept, header["lo"], header["hi"])
            removed_all |= victims
            stats["cuts"] += len(victims)
    for comp in comps:
        for part in comp:
            part["room"]["rects"] = rects_from(part["cells"])
            if not part["cells"] and part["i"] in ids:
                ids.remove(part["i"])
    _punch_upper(header, ids, removed_all)


def _touches(a: set, b: set) -> bool:
    return _touch_count(a, b) > 0


def _open_shared(squares, names, flags, a: set, b: set, z: int) -> int:
    removed = 0
    for x, y in a:
        if (x, y + 1) in b:
            tile, side = (x, y + 1), "N"
        elif (x, y - 1) in b:
            tile, side = (x, y), "N"
        elif (x + 1, y) in b:
            tile, side = (x + 1, y), "W"
        elif (x - 1, y) in b:
            tile, side = (x, y), "W"
        else:
            continue
        vals = squares.get((tile[0], tile[1], z))
        if vals:
            removed += _strip_interior(vals, names, flags, side)
    return removed


def _drop_clutter(squares, names, cells, z: int) -> int:
    removed = 0
    for x, y in cells:
        vals = squares.get((x, y, z))
        if not vals:
            continue
        keep = [vals[0]]
        for idx in vals[1:]:
            if idx < len(names) and names[idx].startswith(DROP):
                removed += 1
                continue
            keep.append(idx)
        vals[:] = keep
    return removed


def dissolve(parts, squares, names, flags, ids, stats) -> None:
    for _pass in range(2):
        for part in list(parts):
            if not part["cells"] or part["name"] not in INTO:
                continue
            want = INTO[part["name"]]
            hosts = [
                other
                for other in parts
                if other["name"] == want and other["cells"] and _touches(part["cells"], other["cells"])
            ]
            if not hosts and part["name"] == "closet":
                hosts = [
                    other
                    for other in parts
                    if other["name"] in ("kitchen", "livingroom", "bedroom")
                    and other["cells"]
                    and _touches(part["cells"], other["cells"])
                ]
            # A dining room or hall with no living room beside it still belongs
            # to the kitchen it shares a wall with.
            if not hosts and part["name"] in ("dining", "diningroom", "hall"):
                hosts = [
                    other
                    for other in parts
                    if other["name"] == "kitchen" and other["cells"] and _touches(part["cells"], other["cells"])
                ]
            if not hosts:
                continue
            host = max(hosts, key=lambda other: len(other["cells"]))
            stats["walls"] += _open_shared(squares, names, flags, part["cells"], host["cells"], 0)
            if part["name"] in ("closet", "hall", "office", "laundry"):
                stats["clutter"] += _drop_clutter(squares, names, part["cells"], 0)
            for x, y in part["cells"]:
                vals = squares.get((x, y, 0))
                if vals:
                    vals[0] = host["i"]
            host["cells"] |= part["cells"]
            host["room"]["rects"] = rects_from(host["cells"])
            part["cells"] = set()
            part["room"]["rects"] = []
            if part["i"] in ids:
                ids.remove(part["i"])
            stats["merged"] += 1


def _has_street_door(cells, squares, names, road) -> bool:
    outside = set()
    for x, y in cells:
        for nb in _neighbors(x, y):
            if nb not in cells:
                outside.add(nb)
    for x, y in cells | outside:
        vals = squares.get((x, y, 0))
        if not vals:
            continue
        tiles = tile_names(vals, names)
        if not any(t.startswith("fixtures_doors") for t in tiles):
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + dx, y + dy) in cells and (x, y) in cells:
                continue
            for step in range(1, 4):
                n = (x + dx * step, y + dy * step)
                if n in cells:
                    break
                if n in road:
                    return True
    return False


def _road_dir(cells, road):
    x0, y0, x1, y1 = bbox(cells)
    best = None
    for dist in range(1, 14):
        for x in range(x0, x1 + 1):
            if (x, y0 - dist) in road and (best is None or dist < best[0]):
                best = (dist, "N")
            if (x, y1 + dist) in road and (best is None or dist < best[0]):
                best = (dist, "S")
        for y in range(y0, y1 + 1):
            if (x0 - dist, y) in road and (best is None or dist < best[0]):
                best = (dist, "W")
            if (x1 + dist, y) in road and (best is None or dist < best[0]):
                best = (dist, "E")
        if best and best[0] == dist:
            break
    return best


def _swap_door(vals, names, flags, lookup, side: str) -> bool:
    if any(
        idx < len(names) and names[idx].startswith("fixtures_doors")
        for idx in vals[1:]
    ):
        return False
    frame, door = DOOR[side]
    keep = [vals[0]]
    removed = False
    for idx in vals[1:]:
        if idx < len(names):
            name = names[idx]
            same = flags.get(name) == side
            if same and name.startswith("walls_exterior") and "roof" not in name and "garage" not in name:
                removed = True
                continue
            if same and name.startswith("fixtures_windows"):
                continue
        keep.append(idx)
    if not removed:
        return False
    keep.append(p._idx(names, lookup, frame))
    keep.append(p._idx(names, lookup, door))
    vals[:] = keep
    return True


def _room_at(parts, tile):
    for part in parts:
        if tile in part["cells"]:
            return part["name"]
    return ""


def street_one(parts, squares, names, lookup, flags, road, owner, stats) -> None:
    cells = _comp_cells(parts)
    if not cells or _has_street_door(cells, squares, names, road):
        return
    found = _road_dir(cells, road)
    if not found or found[0] > 12:
        return
    direction = found[1]
    x0, y0, x1, y1 = bbox(cells)
    if direction == "N":
        face = [c for c in cells if c[1] == y0 and (c[0], c[1] - 1) not in owner]
        side = "N"
    elif direction == "W":
        face = [c for c in cells if c[0] == x0 and (c[0] - 1, c[1]) not in owner]
        side = "W"
    elif direction == "S":
        face = [(x, y1 + 1) for x, y in cells if y == y1 and (x, y1 + 1) not in owner]
        side = "N"
    else:
        face = [(x1 + 1, y) for x, y in cells if x == x1 and (x1 + 1, y) not in owner]
        side = "W"
    if not face:
        return

    def rank(tile):
        if direction == "S":
            inside = (tile[0], tile[1] - 1)
        elif direction == "E":
            inside = (tile[0] - 1, tile[1])
        else:
            inside = tile
        name = _room_at(parts, inside)
        if name == "bathroom":
            return 9
        if name in PREFER_DOOR:
            return PREFER_DOOR.index(name)
        return 8

    face.sort(key=lambda c: (rank(c), c[0], c[1]))
    best_rank = rank(face[0])
    best = [c for c in face if rank(c) == best_rank]
    tile = best[len(best) // 2]
    if not (0 <= tile[0] <= 255 and 0 <= tile[1] <= 255):
        return
    if tile in owner and tile not in cells:
        return
    vals = squares.get((tile[0], tile[1], 0))
    if not vals:
        return
    if _swap_door(vals, names, flags, lookup, side):
        stats["doors"] += 1


def _owners_near(owner, x, y) -> set:
    ids = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            bid = owner.get((x + dx, y + dy))
            if bid is not None:
                ids.add(bid)
    return ids


def _free_shoulder(squares, names, owner, x, y) -> bool:
    if not (0 <= x <= 255 and 0 <= y <= 255) or (x, y) in owner:
        return False
    if _owners_near(owner, x, y):
        return False
    vals = squares.get((x, y, 0))
    if not vals or vals[0] != p.NONE_ROOM:
        return False
    tiles = tile_names(vals, names)
    if any(t.startswith(("walls_", "vegetation_", "fixtures_")) or is_road_tile([t]) for t in tiles):
        return False
    return True


def _copy_street(squares, names, lookup, src, dst) -> bool:
    src_vals = squares.get((src[0], src[1], 0))
    dst_vals = squares.get((dst[0], dst[1], 0))
    if not src_vals or not dst_vals or dst_vals[0] != p.NONE_ROOM:
        return False
    street = None
    for name in tile_names(src_vals, names):
        if name.startswith("blends_street") or name.startswith("location_road"):
            street = name
            break
    if not street:
        return False
    keep = [p.NONE_ROOM]
    for idx in dst_vals[1:]:
        if idx >= len(names):
            keep.append(idx)
            continue
        name = names[idx]
        if name.startswith(("blends_natural", "floors_", "blends_grass")):
            continue
        keep.append(idx)
    keep.append(p._idx(names, lookup, street))
    dst_vals[:] = keep
    return True


def roads(squares, names, lookup, owner, stats) -> None:
    road = road_set(squares, names)
    # Grass between two street rows is a verge, not a hole. Filling those
    # paved whole fields on the Willard test (about 1900 tiles in one cell).
    for x, y in list(road):
        # Both neighbours, not one. A lane added beside a road has only one
        # road neighbour, and treating that as a new one-tile road made the
        # next pass pave another lane.
        ew = (x - 1, y) in road and (x + 1, y) in road
        ns = (x, y - 1) in road and (x, y + 1) in road
        if ew and ns:
            continue
        if ew and (x, y - 1) not in road and (x, y + 1) not in road:
            for ny in (y + 1, y - 1):
                # Do not pave the grass that already separates two roads.
                if (x, ny + (ny - y)) in road:
                    continue
                if _free_shoulder(squares, names, owner, x, ny) and _copy_street(
                    squares, names, lookup, (x, y), (x, ny)
                ):
                    road.add((x, ny))
                    stats["widened"] += 1
                    break
        elif ns and (x - 1, y) not in road and (x + 1, y) not in road:
            for nx in (x + 1, x - 1):
                if (nx + (nx - x), y) in road:
                    continue
                if _free_shoulder(squares, names, owner, nx, y) and _copy_street(
                    squares, names, lookup, (x, y), (nx, y)
                ):
                    road.add((nx, y))
                    stats["widened"] += 1
                    break


def _owner_map(header) -> dict[tuple[int, int], int]:
    owner = {}
    for bi, ids in enumerate(header["buildings"]):
        for i in ids:
            if not (0 <= i < len(header["rooms"])):
                continue
            room = header["rooms"][i]
            if room["z"] != 0 or room["name"].startswith("empty"):
                continue
            for cell in p.cells_of(room["rects"]):
                owner[cell] = bi
    return owner


def _lift_zombies(header, stats) -> None:
    """Occupied chunks that were quieter than a vanilla town street come up to
    that level. Empty ground stays empty. A second pass changes nothing."""
    raw = header.get("chunks")
    if not isinstance(raw, bytearray) or len(raw) != 1024:
        return
    changed = 0
    for i, value in enumerate(raw):
        if value <= 0 or value >= 4:
            continue
        raw[i] = 4
        changed += 1
    if changed:
        stats["zombies"] = changed


def _kitchen_cells(header) -> set:
    cells = set()
    for room in header["rooms"]:
        if room["z"] == 0 and room["name"] == "kitchen":
            cells |= p.cells_of(room["rects"])
    return cells


def process(folder: Path, cx: int, cy: int, flags) -> dict:
    stats = Counter()
    head = folder / f"{cx}_{cy}.lotheader"
    pack = folder / f"world_{cx}_{cy}.lotpack"
    if not head.exists() or not pack.exists():
        return stats
    if pack.stat().st_size > 30_000_000:
        header = p.read_header(head)
        _lift_zombies(header, stats)
        if stats["zombies"]:
            try:
                p.save_bytes(head, p.write_header(header))
                stats["wrote"] = 1
            except PermissionError:
                stats["locked"] = 1
        return stats
    header = p.read_header(head)
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}
    before = _kitchen_cells(header)
    for ids, parts in house_parts(header):
        comps = dwellings(parts, squares, names, flags)
        if sum(1 for comp in comps if any(part["name"] == "kitchen" for part in comp)) >= 2:
            stats["split"] += 1
        carve_yards(comps, squares, names, lookup, flags, header, ids, stats)
        for comp in comps:
            dissolve(comp, squares, names, flags, ids, stats)
    if not before <= _kitchen_cells(header):
        stats["kitchen_lost"] = len(before - _kitchen_cells(header))
        return stats
    owner = _owner_map(header)
    road = road_set(squares, names)
    for _ids, parts in house_parts(header):
        for comp in dwellings(parts, squares, names, flags):
            if any(part["name"] in ("kitchen", "bedroom") for part in comp):
                street_one(comp, squares, names, lookup, flags, road, owner, stats)
    roads(squares, names, lookup, owner, stats)
    _lift_zombies(header, stats)
    if any(stats[k] for k in ("cuts", "merged", "doors", "gaps", "widened", "walls", "clutter", "zombies")):
        old = head.read_bytes()
        try:
            p.save_bytes(head, p.write_header(header))
            p.write_pack(pack, version, header["lo"], header["hi"], squares)
            stats["wrote"] = 1
        except PermissionError:
            try:
                head.write_bytes(old)
            except PermissionError:
                pass
            stats["locked"] = 1
        except Exception:
            try:
                head.write_bytes(old)
            except PermissionError:
                pass
            raise
    return stats


def run(cells, flags, label: str) -> None:
    totals = Counter()
    t0 = time.time()
    for n, (cx, cy) in enumerate(cells, 1):
        stats = process(p.LIVE, cx, cy, flags)
        totals.update(stats)
        if n % 25 == 0 or n == len(cells):
            print(
                f"{label} {n}/{len(cells)} cuts {totals['cuts']} merged {totals['merged']} "
                f"doors {totals['doors']} gaps {totals['gaps']} widened {totals['widened']} "
                f"split {totals['split']} zombies {totals['zombies']} wrote {totals['wrote']} "
                f"locked {totals['locked']} kitchen_lost {totals['kitchen_lost']} {time.time() - t0:.0f}s",
                flush=True,
            )
    print(
        f"{label} DONE cuts {totals['cuts']} merged {totals['merged']} doors {totals['doors']} "
        f"gaps {totals['gaps']} widened {totals['widened']} split {totals['split']} "
        f"zombies {totals['zombies']} wrote {totals['wrote']} locked {totals['locked']} "
        f"kitchen_lost {totals['kitchen_lost']}",
        flush=True,
    )


def _draw(header, squares, names, cells) -> None:
    if not cells:
        print("draw empty")
        return
    x0, y0, x1, y1 = bbox(cells)
    x0, y0 = max(0, x0 - 1), max(0, y0 - 1)
    x1, y1 = min(255, x1 + 1), min(255, y1 + 1)
    mark = {
        "kitchen": "K",
        "bedroom": "B",
        "livingroom": "L",
        "bathroom": "b",
        "diningroom": "D",
        "dining": "D",
        "hall": "h",
        "closet": "c",
        "kidsbedroom": "k",
        "office": "o",
        "laundry": "y",
    }
    owner = {}
    for i, room in enumerate(header["rooms"]):
        if room["z"] != 0:
            continue
        for cell in p.cells_of(room["rects"]):
            owner[cell] = room["name"]
    print(f"map {x0},{y0} .. {x1},{y1}")
    for y in range(y0, y1 + 1):
        row = []
        for x in range(x0, x1 + 1):
            vals = squares.get((x, y, 0))
            tiles = tile_names(vals, names) if vals else []
            if any(t.startswith("fixtures_doors") for t in tiles):
                row.append("@")
            elif (x, y) in owner:
                row.append(mark.get(owner[(x, y)], "+"))
            elif is_road_tile(tiles):
                row.append("=")
            elif any(t == GRASS or t.startswith("blends_natural") for t in tiles):
                row.append(".")
            elif vals:
                row.append(",")
            else:
                row.append(" ")
        print(f"{y:3} {''.join(row)}")


def _focus_cells(header) -> set:
    best = None
    for ids in header["buildings"]:
        cells = set()
        kits = 0
        for i in ids:
            room = header["rooms"][i]
            if room["z"] != 0:
                continue
            got = p.cells_of(room["rects"])
            cells |= got
            if room["name"] == "kitchen":
                kits += 1
        if kits >= 2 and cells and (best is None or len(cells) > len(best)):
            best = cells
    return best or set()


def check(cx: int, cy: int, flags) -> None:
    live_header = p.read_header(p.LIVE / f"{cx}_{cy}.lotheader")
    before_kits = _kitchen_cells(live_header)
    focus = _focus_cells(live_header)
    tmp = Path(tempfile.mkdtemp(prefix="sgf_sense_"))
    shutil.copy(p.LIVE / f"{cx}_{cy}.lotheader", tmp / f"{cx}_{cy}.lotheader")
    shutil.copy(p.LIVE / f"world_{cx}_{cy}.lotpack", tmp / f"world_{cx}_{cy}.lotpack")
    stats = process(tmp, cx, cy, flags)
    print("stats", dict(stats), "copy", tmp)
    header = p.read_header(tmp / f"{cx}_{cy}.lotheader")
    squares = p.read_pack(tmp / f"world_{cx}_{cy}.lotpack", header["lo"], header["hi"])
    squares.pop("__version__", None)
    names = header["names"]
    bad = 0
    for vals in squares.values():
        if isinstance(vals, list):
            bad += sum(1 for i in vals[1:] if i != p.NONE_ROOM and i >= len(names))
    kinds = Counter(room["name"] for room in header["rooms"] if room["z"] == 0 and room["rects"])
    after = _kitchen_cells(header)
    print("badidx", bad)
    print("kitchens", len(before_kits), "->", len(after), "lost", len(before_kits - after))
    print(
        "rooms",
        {
            k: kinds[k]
            for k in (
                "bedroom",
                "kitchen",
                "livingroom",
                "bathroom",
                "closet",
                "hall",
                "diningroom",
                "shed",
                "garage",
            )
            if kinds[k]
        },
    )
    _draw(header, squares, names, focus)
    if len(header["buildings"]) > 19:
        cells = set()
        for i in header["buildings"][19]:
            room = header["rooms"][i]
            if room["z"] == 0:
                cells |= p.cells_of(room["rects"])
        print("building 19")
        _draw(header, squares, names, cells)
    if bad or not before_kits <= after:
        raise SystemExit("check failed")


def main() -> int:
    flags = p.load_flags()
    for side, (frame, door) in DOOR.items():
        if flags.get(frame) != side or flags.get(door) != side:
            raise SystemExit(f"door pair {frame} {door} is not side {side}")
    print("doors", DOOR["N"], DOOR["W"], flush=True)
    args = sys.argv[1:]
    if args[:1] == ["--check"] and len(args) == 3:
        check(int(args[1]), int(args[2]), flags)
        return 0
    if args == ["--towns"]:
        cells = []
        for rect in p.sat_rects().values():
            cells.extend(p.cells_of_rect(rect))
        run(cells, flags, "towns pass 1")
        run(cells, flags, "towns pass 2")
        print("towns DONE", flush=True)
        return 0
    if args == ["--city"]:
        cells = p.city_cells(p.sat_rects())
        run(cells, flags, "city pass 1")
        run(cells, flags, "city pass 2")
        print("city DONE", flush=True)
        return 0
    print("use --check x y, --towns, or --city")
    return 1


if __name__ == "__main__":
    sys.exit(main())
