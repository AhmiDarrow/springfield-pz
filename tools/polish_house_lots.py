"""Open one-tile halls into the living room and clear blocked floor pockets.

Satellite houses are cut by a one-tile hall. Vanilla halls are wider, and a
player cannot step around anything in that strip. The wall between that hall
and the living room (or dining room) comes out, so the strip is part of the
room. Bedroom and bathroom doors stay. A shelf or crate that seals a bare
tile off from the door comes out. Beds, baths, toilets and fridges stay.

Sheds are a separate pass (--sheds) and only land where a clear yard pad
exists. The stamp is a real outbuilding copied from the vanilla map.

    py -3 tools/polish_house_lots.py --check 4 10
    py -3 tools/polish_house_lots.py --towns
    py -3 tools/polish_house_lots.py --city
"""
from __future__ import annotations

import json
import os
import struct
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# The map every lot tool reads and writes, p.LIVE, is SPRINGFIELD_LOTS
# (tools/lots_target.py). It is looked up when first used, not on import: on the
# metro map an unset SPRINGFIELD_LOTS, a game folder or the main checkout is
# refused (SystemExit) by the tool that touches the lots, while modules that
# only borrow functions from here still import.


def live() -> Path:
    """The map folder (SPRINGFIELD_LOTS), guarded by lots_target."""
    return lots_target.lots_dir()


def __getattr__(name: str):
    if name == "LIVE":
        return live()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


VANILLA = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\maps"
    r"\Muldraugh, KY"
)
TILES = Path(os.environ.get("SPRINGFIELD_TILEDEFS") or (
    r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media"
    r"\tile_definitions\newtiledefinitions.tiles.txt"
))   # SPRINGFIELD_TILEDEFS: the game installed elsewhere (or a Linux test box)
SAT = ROOT / "bounds" / "satellites.json"   # the old stitched map only; towns come from lots_target
SHIFT = lots_target.CITY_SHIFT_CELLS        # city canvas cell 0,0 is live cell 160,156 in both maps
CELL = 256
CHUNKS = 32
CHUNK = 8
SKIP = 0xFFFFFFFF
PUBLIC = {"livingroom", "diningroom", "dining"}
# One-tile clutter. Multi-tile beds and counters are left whole.
POCKET_PREFIXES = (
    "furniture_shelving_",
    "carpentry_",
    "trash_",
    "recreational_",
)
BLOCK_PREFIXES = (
    "furniture_bedding",
    "furniture_seating",
    "furniture_tables",
    "furniture_storage",
    "furniture_shelving",
    "appliances_",
    "fixtures_bathroom",
    "fixtures_sinks",
    "fixtures_counters",
    "carpentry_",
    "recreational_",
    "trash_",
)
WEST = {"WallW", "DoorWallW", "WallWTrans", "windowW", "doorW", "doorFrW", "attachedW"}
NORTH = {"WallN", "DoorWallN", "WallNTrans", "windowN", "doorN", "doorFrN", "attachedN"}
EDGE_PREFIXES = (
    "walls_interior_",
    "fixtures_doors_",
    "fixtures_windows_",
    "walls_decoration_",
    "walls_detailing_",
)


def _line(data: bytes, pos: int) -> tuple[str, int]:
    end = data.index(b"\n", pos)
    return data[pos:end].decode("latin-1"), end + 1


def read_header(path: Path):
    data = path.read_bytes()
    if data[:4] != b"LOTH":
        raise SystemExit(f"not a lot header: {path}")
    pos = 4
    version = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    count = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    names = []
    for _ in range(count):
        name, pos = _line(data, pos)
        names.append(name)
    field_a, field_b, lo, hi = struct.unpack_from("<2I2i", data, pos)
    pos += 16
    nrooms = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    rooms = []
    for _ in range(nrooms):
        name, pos = _line(data, pos)
        z = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        nrect = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        rects = []
        for _ in range(nrect):
            rects.append(struct.unpack_from("<4I", data, pos))
            pos += 16
        nobj = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        objects = []
        for _ in range(nobj):
            objects.append(struct.unpack_from("<3I", data, pos))
            pos += 12
        rooms.append({"name": name, "z": z, "rects": rects, "objects": objects})
    nb = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    buildings = []
    for _ in range(nb):
        k = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        ids = list(struct.unpack_from(f"<{k}I", data, pos))
        pos += 4 * k
        buildings.append(ids)
    if len(data) - pos != 1024:
        raise SystemExit(f"{path} tail {len(data) - pos}, expected 1024")
    return {
        "version": version,
        "names": names,
        "field_a": field_a,
        "field_b": field_b,
        "lo": lo,
        "hi": hi,
        "rooms": rooms,
        "buildings": buildings,
        "chunks": bytearray(data[pos:]),
    }


def write_header(header: dict) -> bytes:
    out = bytearray()
    out += b"LOTH"
    out += struct.pack("<I", header["version"])
    out += struct.pack("<I", len(header["names"]))
    for name in header["names"]:
        out += name.encode("latin-1") + b"\n"
    out += struct.pack("<2I2i", header["field_a"], header["field_b"], header["lo"], header["hi"])
    out += struct.pack("<I", len(header["rooms"]))
    for room in header["rooms"]:
        out += room["name"].encode("latin-1") + b"\n"
        out += struct.pack("<i", room["z"])
        out += struct.pack("<I", len(room["rects"]))
        for rect in room["rects"]:
            out += struct.pack("<4I", *rect)
        out += struct.pack("<I", len(room["objects"]))
        for obj in room["objects"]:
            out += struct.pack("<3I", *obj)
    out += struct.pack("<I", len(header["buildings"]))
    for ids in header["buildings"]:
        out += struct.pack("<I", len(ids))
        if ids:
            out += struct.pack(f"<{len(ids)}I", *ids)
    out += header["chunks"]
    return bytes(out)


def parse_chunk(buf: bytes) -> list:
    recs = []
    p = 0
    nbuf = len(buf)
    while p + 4 <= nbuf:
        n = struct.unpack_from("<I", buf, p)[0]
        p += 4
        if n == SKIP:
            count = struct.unpack_from("<I", buf, p)[0]
            p += 4
            recs.append(count)
        else:
            if p + 4 * n > nbuf:
                raise SystemExit("square runs past its chunk")
            vals = list(struct.unpack_from(f"<{n}I", buf, p))
            p += 4 * n
            recs.append(vals)
    return recs


def read_pack(path: Path, lo: int, hi: int) -> dict[tuple[int, int, int], list[int]]:
    data = path.read_bytes()
    if data[:4] != b"LOTP":
        raise SystemExit(f"not a lot pack: {path}")
    version, count = struct.unpack_from("<2I", data, 4)
    if count != CHUNKS * CHUNKS:
        raise SystemExit(f"{path} has {count} chunks")
    offs = struct.unpack_from(f"<{count}Q", data, 12)
    levels = hi - lo + 1
    squares: dict[tuple[int, int, int], list[int]] = {}
    end = len(data)
    for cx in range(CHUNKS):
        for cy in range(CHUNKS):
            i = cx * CHUNKS + cy
            a = offs[i]
            b = offs[i + 1] if i + 1 < count else end
            if a >= end or b > end or a >= b:
                continue
            grid: list = []
            for rec in parse_chunk(data[a:b]):
                if isinstance(rec, int):
                    grid.extend([None] * rec)
                else:
                    grid.append(rec)
            for idx, vals in enumerate(grid):
                if vals is None:
                    continue
                z = lo + idx // 64
                rest = idx % 64
                x = cx * CHUNK + rest // CHUNK
                y = cy * CHUNK + rest % CHUNK
                if lo <= z <= hi:
                    squares[(x, y, z)] = vals
    squares["__version__"] = version  # type: ignore[index]
    return squares


def save_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    try:
        os.replace(tmp, path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise


def write_pack(path: Path, version: int, lo: int, hi: int, squares: dict) -> None:
    levels = hi - lo + 1
    body = bytearray()
    header_len = 12 + 8 * CHUNKS * CHUNKS
    offs = []
    for cx in range(CHUNKS):
        for cy in range(CHUNKS):
            offs.append(header_len + len(body))
            run = 0
            for z in range(lo, hi + 1):
                for x in range(cx * CHUNK, cx * CHUNK + CHUNK):
                    for y in range(cy * CHUNK, cy * CHUNK + CHUNK):
                        vals = squares.get((x, y, z))
                        # A room id with no tiles is written as empty: the
                        # game does not read the room id of a count-1 record,
                        # so it would be taken as the next count.
                        if not vals or len(vals) < 2:
                            run += 1
                            continue
                        if run:
                            body += struct.pack("<2I", SKIP, run)
                            run = 0
                        body += struct.pack("<I", len(vals))
                        body += struct.pack(f"<{len(vals)}I", *vals)
            if run:
                body += struct.pack("<2I", SKIP, run)
    out = bytearray()
    out += b"LOTP"
    out += struct.pack("<2I", version, CHUNKS * CHUNKS)
    out += struct.pack(f"<{len(offs)}Q", *offs)
    out += body
    save_bytes(path, bytes(out))


def load_flags() -> dict[str, str]:
    """Sprite name -> 'W', 'N', or '' when it does not belong to one edge."""
    flags: dict[str, str] = {}
    file = None
    sizex = 8
    depth = 0
    in_tile = False
    xy = (0, 0)
    got: set[str] = set()
    for line in TILES.open(encoding="latin-1"):
        raw = line.strip()
        if raw.endswith("{") and raw[:-1].strip() in ("tileset", "tile", ""):
            # 'tile' and 'tileset' lines are 'tile' then '{' on the next line
            pass
        if raw == "{":
            depth += 1
            if depth == 2:
                in_tile = True
                got = set()
                xy = (0, 0)
            continue
        if raw == "}":
            if in_tile and file and depth == 2:
                side = ""
                if got & WEST and not (got & NORTH):
                    side = "W"
                elif got & NORTH and not (got & WEST):
                    side = "N"
                x, y = xy
                flags[f"{file}_{x + y * sizex}"] = side
                in_tile = False
            depth -= 1
            continue
        if not raw or raw.startswith("//"):
            continue
        key, _, value = raw.partition("=")
        key = key.strip()
        value = value.strip()
        if depth == 1 and key == "file":
            file = value
        elif depth == 1 and key == "size":
            sizex = int(value.split(",")[0])
        elif in_tile and key == "xy":
            xs, ys = value.split(",")
            xy = (int(xs), int(ys))
        elif in_tile and key in WEST | NORTH:
            got.add(key)
    return flags


def cells_of(rects) -> set[tuple[int, int]]:
    out = set()
    for x, y, w, h in rects:
        if w <= 0 or h <= 0 or w > 80 or h > 80:
            continue
        for dx in range(w):
            for dy in range(h):
                out.add((x + dx, y + dy))
    return out


def _blocks(name: str) -> bool:
    low = name.lower()
    if any(bit in low for bit in ("rug", "curtain", "blinds", "painting", "sign")):
        return False
    return name.startswith(BLOCK_PREFIXES)


def _pocket(name: str) -> bool:
    return name.startswith(POCKET_PREFIXES)


def _strip_edge(vals: list[int], names: list[str], flags: dict[str, str], side: str) -> int:
    """Drop interior-wall and door sprites that sit on `side` of this square."""
    keep = [vals[0]]
    removed = 0
    for idx in vals[1:]:
        if idx >= len(names):
            keep.append(idx)
            continue
        name = names[idx]
        if flags.get(name) == side and name.startswith(EDGE_PREFIXES) and not name.startswith("walls_exterior"):
            removed += 1
            continue
        keep.append(idx)
    if removed:
        vals[:] = keep
    return removed


def _open_run(squares, names, flags, z, run, side, stats) -> int:
    """`run` is hall tiles. `side` is E W S N: the public room sits that way."""
    removed = 0
    step = {"E": (1, 0), "W": (-1, 0), "S": (0, 1), "N": (0, -1)}[side]
    # The wall between the hall and the neighbour is the west edge of the
    # eastern tile, or the north edge of the southern tile.
    owner_on_hall = side in ("W", "N")
    edge = "W" if side in ("E", "W") else "N"
    for x, y in run:
        ox, oy = (x, y) if owner_on_hall else (x + step[0], y + step[1])
        vals = squares.get((ox, oy, z))
        if not vals:
            continue
        removed += _strip_edge(vals, names, flags, edge)
    if removed:
        stats["walls"] += removed
        stats["runs"] += 1
    return removed


def _runs(hall: set[tuple[int, int]], name_at, side: str) -> list[list[tuple[int, int]]]:
    step = {"E": (1, 0), "W": (-1, 0), "S": (0, 1), "N": (0, -1)}[side]
    good = []
    for x, y in hall:
        nx, ny = x + step[0], y + step[1]
        bx, by = x - step[0], y - step[1]
        # A two-tile hall is already wide enough to walk.
        if (bx, by) in hall:
            continue
        if name_at.get((nx, ny)) in PUBLIC:
            good.append((x, y))
    good_set = set(good)
    runs = []
    seen = set()
    along = (0, 1) if side in ("E", "W") else (1, 0)
    for x, y in sorted(good):
        if (x, y) in seen:
            continue
        run = [(x, y)]
        seen.add((x, y))
        cx, cy = x + along[0], y + along[1]
        while (cx, cy) in good_set and (cx, cy) not in seen:
            # The hall must stay one tile wide: the opposite side is not also hall.
            back = (-step[0], -step[1])
            bx, by = cx + back[0], cy + back[1]
            if (bx, by) in hall:
                break
            run.append((cx, cy))
            seen.add((cx, cy))
            cx += along[0]
            cy += along[1]
        # Walk backward too, for a start that was in the middle.
        cx, cy = x - along[0], y - along[1]
        while (cx, cy) in good_set and (cx, cy) not in seen:
            back = (-step[0], -step[1])
            bx, by = cx + back[0], cy + back[1]
            if (bx, by) in hall:
                break
            run.append((cx, cy))
            seen.add((cx, cy))
            cx -= along[0]
            cy -= along[1]
        if len(run) >= 2:
            runs.append(run)
    return runs


def open_halls(squares, names, flags, rooms, buildings, stats) -> None:
    for ids in buildings:
        parts = []
        for i in ids:
            if not (0 <= i < len(rooms)):
                continue
            room = rooms[i]
            if room["name"].startswith("empty"):
                continue
            cells = cells_of(room["rects"])
            if cells and len(cells) <= 400:
                parts.append((room["name"], room["z"], cells))
        if not any(n == "hall" for n, _z, _c in parts):
            continue
        if not any(n == "bedroom" for n, _z, _c in parts) or not any(n == "kitchen" for n, _z, _c in parts):
            continue
        by_z: dict[int, list] = {}
        for name, z, cells in parts:
            by_z.setdefault(z, []).append((name, cells))
        for z, group in by_z.items():
            name_at = {}
            halls = []
            for name, cells in group:
                for p in cells:
                    name_at[p] = name
                if name == "hall" and 2 <= len(cells) <= 16:
                    halls.append(cells)
            for hall in halls:
                best = None
                for side in ("E", "W", "S", "N"):
                    for run in _runs(hall, name_at, side):
                        score = (len(run), side == "E" or side == "S")
                        if best is None or score > best[0]:
                            best = (score, side, run)
                if best:
                    _open_run(squares, names, flags, z, best[2], best[1], stats)


def _reachable(cells, blocked, entries) -> set[tuple[int, int]]:
    free = cells - blocked
    start = [p for p in entries if p in free]
    if not start:
        start = [p for p in free if any((p[0] + dx, p[1] + dy) not in cells for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    seen = set(start)
    todo = list(start)
    while todo:
        x, y = todo.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in free and n not in seen:
                seen.add(n)
                todo.append(n)
    return seen


def clear_pockets(squares, names, rooms, buildings, stats) -> None:
    door_at = set()
    for (x, y, z), vals in squares.items():
        if not isinstance(vals, list):
            continue
        for idx in vals[1:]:
            if idx < len(names) and names[idx].startswith("fixtures_doors"):
                door_at.add((x, y, z))
                break
    for ids in buildings:
        parts = []
        kinds = set()
        for i in ids:
            if not (0 <= i < len(rooms)):
                continue
            room = rooms[i]
            if room["z"] < 0 or room["name"].startswith("empty"):
                continue
            cells = cells_of(room["rects"])
            if not cells or len(cells) > 400:
                continue
            parts.append((room["name"], room["z"], cells))
            kinds.add(room["name"])
        if "bedroom" not in kinds or "kitchen" not in kinds:
            continue
        for name, z, cells in parts:
            if name not in ("bedroom", "kitchen", "livingroom", "bathroom", "diningroom", "hall", "closet"):
                continue
            for _try in range(4):
                blocked = set()
                pocket_at = {}
                for x, y in cells:
                    vals = squares.get((x, y, z))
                    if not vals:
                        continue
                    here = []
                    blocks = False
                    for idx in vals[1:]:
                        if idx >= len(names):
                            continue
                        tile = names[idx]
                        if _blocks(tile):
                            blocks = True
                        if _pocket(tile):
                            here.append(idx)
                    if blocks:
                        blocked.add((x, y))
                    if here:
                        pocket_at[(x, y)] = here
                entries = set()
                for x, y in cells:
                    if (x, y, z) in door_at or any((x + dx, y + dy, z) in door_at for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                        entries.add((x, y))
                reached = _reachable(cells, blocked, entries)
                free = cells - blocked
                unreach = free - reached
                if not unreach:
                    break
                gates = []
                for x, y in pocket_at:
                    if (x, y) not in blocked:
                        continue
                    neigh = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    if any(n in reached for n in neigh) and any(n in unreach for n in neigh):
                        gates.append((x, y))
                if not gates:
                    break
                x, y = gates[0]
                vals = squares[(x, y, z)]
                drop = set(pocket_at[(x, y)])
                vals[:] = [vals[0]] + [i for i in vals[1:] if i not in drop]
                stats["pockets"] += 1


NONE_ROOM = 0xFFFFFFFF
WOOD_W = "walls_exterior_wooden_02_0"
WOOD_N = "walls_exterior_wooden_02_1"
WOOD_NW = "walls_exterior_wooden_02_2"
WOOD_SE = "walls_exterior_wooden_02_3"
SHED_FLOOR = "floors_interior_tilesandwood_01_0"
SHED_SHELF = "furniture_shelving_01_26"
GARAGE_DOOR_N = ("walls_garage_02_3", "walls_garage_02_4", "walls_garage_02_5")
SHED_DOOR = ("fixtures_doors_frames_01_38", "fixtures_doors_02_49")
# Roof copied off a 4 by 3 vanilla shed. The east sprites are the roof's west edge.
ROOF_ROW = {0: "roofs_30_06_29", 1: "roofs_30_06_97", 2: "roofs_30_06_0"}
ROOF_EAST = {0: "walls_exterior_roofs_30_03_13", 1: "walls_exterior_roofs_30_03_33", 2: "walls_exterior_roofs_30_03_0"}
CEILING = "ceilings_01_0"


def _idx(names: list[str], lookup: dict[str, int], tile: str) -> int:
    got = lookup.get(tile)
    if got is not None:
        return got
    lookup[tile] = len(names)
    names.append(tile)
    return lookup[tile]


def _solid_and_road(squares, names, rooms):
    solid = set()
    road = set()
    for room in rooms:
        if room["z"] != 0 or room["name"].startswith("empty"):
            continue
        solid |= cells_of(room["rects"])
    for (x, y, z), vals in squares.items():
        if not isinstance(vals, list):
            continue
        for idx in vals[1:]:
            if idx >= len(names):
                continue
            tile = names[idx]
            if tile.startswith(("walls_", "roofs_", "fixtures_doors", "vegetation_trees")):
                solid.add((x, y))
            if z == 0 and ("street" in tile or tile.startswith("blends_street")):
                road.add((x, y))
    return solid, road


def add_sheds(squares, header, stats) -> int:
    """A wooden shed or a one-car garage in a clear yard, door facing north."""
    if header["hi"] < 1:
        return 0
    names = header["names"]
    lookup = {name: i for i, name in enumerate(names)}
    rooms = header["rooms"]
    solid, road = _solid_and_road(squares, names, rooms)
    made = 0
    houses = []
    for ids in header["buildings"]:
        ground = set()
        kinds = set()
        for i in ids:
            room = rooms[i]
            if room["z"] != 0 or room["name"].startswith("empty"):
                continue
            cells = cells_of(room["rects"])
            if not cells or len(cells) > 500:
                continue
            kinds.add(room["name"])
            if room["name"] not in ("shed", "garage", "garagestorage"):
                ground |= cells
        if "bedroom" in kinds and "kitchen" in kinds and ground and len(ground) <= 400:
            houses.append(ground)
    for ground in houses:
        xs = [p[0] for p in ground]
        ys = [p[1] for p in ground]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        near_out = False
        for room in rooms:
            if room["z"] != 0 or room["name"] not in ("shed", "garage", "garagestorage"):
                continue
            for sx, sy in cells_of(room["rects"]):
                if x0 - 12 <= sx <= x1 + 12 and y0 - 12 <= sy <= y1 + 12:
                    near_out = True
                    break
            if near_out:
                break
        if near_out:
            continue
        spot = None
        for oy in range(y0 - 7, y1 + 2):
            for ox in range(x0 - 7, x1 + 2):
                if not _pad_clear(ox, oy, ground, solid, road, squares):
                    continue
                # Touching the yard, not a pad in the next field.
                if ox > x1 + 2 or oy > y1 + 2 or ox + 5 < x0 - 1 or oy + 4 < y0 - 1:
                    continue
                spot = (ox, oy)
                break
            if spot:
                break
        if spot is None:
            continue
        ox, oy = spot
        kind = "garage" if (ox * 13 + oy * 7) % 2 == 0 else "shed"
        _stamp(squares, names, lookup, ox, oy, kind, len(rooms))
        rooms.append({
            "name": kind,
            "z": 0,
            "rects": [(ox, oy, 4, 3)],
            "objects": [],
        })
        header["buildings"].append([len(rooms) - 1])
        for dx in range(5):
            for dy in range(4):
                solid.add((ox + dx, oy + dy))
        made += 1
    stats["sheds"] = made
    return made


def _pad_clear(ox, oy, house, solid, road, squares) -> bool:
    need = [(ox + dx, oy + dy) for dx in range(5) for dy in range(4)]
    need += [(ox + dx, oy - 1) for dx in range(1, 4)]
    grounded = 0
    for x, y in need:
        if not (0 <= x <= 255 and 0 <= y <= 255):
            return False
        if (x, y) in solid or (x, y) in road or (x, y) in house:
            return False
        if squares.get((x, y, 0)):
            grounded += 1
    # The door row has to open onto ground, and the floor needs ground under it.
    return grounded >= 12


def _put(squares, names, lookup, x, y, z, room, tiles, replace: bool) -> None:
    idxs = [_idx(names, lookup, tile) for tile in tiles]
    cur = squares.get((x, y, z))
    if replace or not cur:
        squares[(x, y, z)] = [room, *idxs]
        return
    have = set(cur[1:])
    for idx in idxs:
        if idx not in have:
            cur.append(idx)


def _stamp(squares, names, lookup, ox, oy, kind, room) -> None:
    for dy in range(3):
        for dx in range(4):
            tiles = [SHED_FLOOR]
            if dx == 0 and dy == 0:
                tiles.append(WOOD_NW)
            elif dx == 0:
                tiles.append(WOOD_W)
            elif dy == 0 and kind == "garage":
                tiles.append(GARAGE_DOOR_N[dx - 1])
            elif dy == 0 and dx == 2:
                tiles.extend(SHED_DOOR)
            elif dy == 0:
                tiles.append(WOOD_N)
            if dx == 3 and dy == 2:
                tiles.append(SHED_SHELF)
            _put(squares, names, lookup, ox + dx, oy + dy, 0, room, tiles, replace=True)
            _put(squares, names, lookup, ox + dx, oy + dy, 1, room,
                 [CEILING, ROOF_ROW[dy]], replace=True)
    for dy in range(3):
        _put(squares, names, lookup, ox + 4, oy + dy, 0, NONE_ROOM, [WOOD_W], replace=False)
        _put(squares, names, lookup, ox + 4, oy + dy, 1, NONE_ROOM, [ROOF_EAST[dy]], replace=False)
    for dx in range(4):
        _put(squares, names, lookup, ox + dx, oy + 3, 0, NONE_ROOM, [WOOD_N], replace=False)
    _put(squares, names, lookup, ox + 4, oy + 3, 0, NONE_ROOM, [WOOD_SE], replace=False)


def polish_cell(folder: Path, cx: int, cy: int, flags: dict[str, str], dry: bool) -> dict:
    stats = {"runs": 0, "walls": 0, "pockets": 0, "wrote": 0, "sheds": 0}
    head_path = folder / f"{cx}_{cy}.lotheader"
    pack_path = folder / f"world_{cx}_{cy}.lotpack"
    if not head_path.exists() or not pack_path.exists():
        return stats
    if pack_path.stat().st_size > 30_000_000:
        stats["skipped"] = 1
        return stats
    header = read_header(head_path)
    squares = read_pack(pack_path, header["lo"], header["hi"])
    version = squares.pop("__version__")
    before = stats["walls"] + stats["pockets"]
    open_halls(squares, header["names"], flags, header["rooms"], header["buildings"], stats)
    clear_pockets(squares, header["names"], header["rooms"], header["buildings"], stats)
    add_sheds(squares, header, stats)
    changed = stats["walls"] or stats["pockets"] or stats["sheds"]
    if not dry and changed:
        old_header = head_path.read_bytes() if stats["sheds"] else None
        try:
            if stats["sheds"]:
                save_bytes(head_path, write_header(header))
            write_pack(pack_path, version, header["lo"], header["hi"], squares)
            stats["wrote"] = 1
        except PermissionError:
            stats["locked"] = 1
            if old_header is not None:
                try:
                    head_path.write_bytes(old_header)
                except PermissionError:
                    stats["header_stuck"] = 1
    stats["changed"] = int(bool(changed))
    return stats


def sat_rects() -> dict[str, tuple[int, int, int, int]]:
    """{town title: (cx0, cy0, cx1, cy1)} inclusive live cells of the towns outside
    the city, Fantastic Caverns left out. tools/lots_target.py reads them from
    metro_region.json, or bounds/satellites.json on the old stitched map."""
    return lots_target.town_cell_rects(include_caverns=False)


def cells_of_rect(rect) -> list[tuple[int, int]]:
    x0, y0, x1, y1 = rect
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def city_cells(rects) -> list[tuple[int, int]]:
    skip = set()
    for rect in rects.values():
        skip.update(cells_of_rect(rect))
    # Fantastic Caverns are not city either.
    for town in lots_target.towns(include_caverns=True):
        if town.caverns:
            skip.update(cells_of_rect(town.cells))
    out = []
    for path in live().glob("*.lotheader"):
        stem = path.stem
        if "_" not in stem:
            continue
        xs, ys = stem.split("_", 1)
        if not (xs.lstrip("-").isdigit() and ys.lstrip("-").isdigit()):
            continue
        cell = (int(xs), int(ys))
        if cell not in skip:
            out.append(cell)
    return out


def run_cells(cells, flags, dry: bool, label: str) -> None:
    totals = Counter()
    t0 = time.time()
    for n, (cx, cy) in enumerate(cells, 1):
        stats = polish_cell(live(), cx, cy, flags, dry)
        for k, v in stats.items():
            totals[k] += v
        if n % 25 == 0 or n == len(cells):
            print(
                f"{label} {n}/{len(cells)} runs {totals['runs']} walls {totals['walls']} "
                f"pockets {totals['pockets']} sheds {totals['sheds']} wrote {totals['wrote']} locked {totals['locked']} "
                f"{time.time() - t0:.0f}s",
                flush=True,
            )
    print(
        f"{label} DONE cells {len(cells)} halls {totals['runs']} wall-sprites {totals['walls']} "
        f"clutter {totals['pockets']} sheds {totals['sheds']} files {totals['wrote']} locked {totals['locked']}",
        flush=True,
    )


def describe(folder: Path, cx: int, cy: int) -> None:
    header = read_header(folder / f"{cx}_{cy}.lotheader")
    squares = read_pack(folder / f"world_{cx}_{cy}.lotpack", header["lo"], header["hi"])
    squares.pop("__version__", None)
    shown = 0
    for ids in header["buildings"]:
        parts = []
        kinds = set()
        for i in ids:
            room = header["rooms"][i]
            if room["z"] != 0 or room["name"].startswith("empty"):
                continue
            cells = cells_of(room["rects"])
            if cells and len(cells) < 200:
                parts.append((room["name"], cells))
                kinds.add(room["name"])
        if "hall" not in kinds or "livingroom" not in kinds:
            continue
        ground = set()
        name_at = {}
        for name, cells in parts:
            ground |= cells
            for p in cells:
                name_at[p] = name[:1]
        if len(ground) < 30 or len(ground) > 160:
            continue
        xs = [p[0] for p in ground]
        ys = [p[1] for p in ground]
        print(f"\n{cx}_{cy}")
        for y in range(min(ys), max(ys) + 1):
            print("".join(name_at.get((x, y), " ") for x in range(min(xs), max(xs) + 1)))
        hall = next(c for n, c in parts if n == "hall")
        print(" hall edge sprites:")
        for x, y in sorted(hall):
            for dx, dy, label in ((1, 0, "E"), (-1, 0, "W"), (0, 1, "S"), (0, -1, "N")):
                p = (x + dx, y + dy)
                if name_at.get(p) not in ("l", "d"):
                    continue
                vals = squares.get((p[0], p[1], 0), [])
                tiles = [header["names"][i] for i in vals[1:] if i < len(header["names"])]
                walls = [t for t in tiles if t.startswith("walls_") or t.startswith("fixtures_doors") or t.startswith("fixtures_windows")]
                print(f"  hall {x},{y} {label} {p} {walls}")
        shown += 1
        if shown >= 2:
            return


def main(argv: list[str]) -> None:
    flags = load_flags()
    expect = {
        "walls_interior_house_03_0": "W",
        "walls_interior_house_03_1": "N",
        "walls_interior_house_03_10": "W",
        "walls_interior_house_03_11": "N",
        "walls_interior_house_03_48": "W",
        "fixtures_doors_01_0": "W",
        "fixtures_doors_01_1": "N",
    }
    bad = {name: flags.get(name) for name, side in expect.items() if flags.get(name) != side}
    if bad:
        raise SystemExit(f"tile flags wrong: {bad}")
    west = sum(1 for v in flags.values() if v == "W")
    north = sum(1 for v in flags.values() if v == "N")
    print(f"tile edges west {west} north {north}", flush=True)
    if "--check" in argv:
        i = argv.index("--check")
        cx, cy = int(argv[i + 1]), int(argv[i + 2])
        # Edit a copy so the live map stays put until the picture looks right.
        import shutil
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="sgf_polish_"))
        for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
            shutil.copy(live() / name, tmp / name)
        print("before:")
        describe(tmp, cx, cy)
        stats = polish_cell(tmp, cx, cy, flags, dry=False)
        print("stats", stats)
        print("after:")
        describe(tmp, cx, cy)
        # Round-trip the edited pack and the header.
        header = read_header(tmp / f"{cx}_{cy}.lotheader")
        again = write_header(header)
        if again != (tmp / f"{cx}_{cy}.lotheader").read_bytes():
            raise SystemExit("header round-trip changed bytes")
        print("header round-trip ok", tmp)
        return
    rects = sat_rects()
    dry = "--dry" in argv
    if "--towns" in argv:
        cells = []
        for rect in rects.values():
            cells.extend(cells_of_rect(rect))
        run_cells(cells, flags, dry, "towns")
        return
    if "--city" in argv:
        run_cells(city_cells(rects), flags, dry, "city")
        return
    if "--cell" in argv:
        i = argv.index("--cell")
        stats = polish_cell(live(), int(argv[i + 1]), int(argv[i + 2]), flags, dry)
        print(stats)
        return
    print("use --check x y, --towns, --city, or --cell x y")


if __name__ == "__main__":
    main(sys.argv[1:])
