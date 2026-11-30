"""Cut a playable Springfield Underground into the installed lots.

Public floor (z=-1): room-and-pillar cheese warehouse off the Kearney gate,
west of the real surface warehouse so the existing basement there is left
alone. Hidden floor (z=-2): an unmarked military bunker that is also full of
government cheese. The world map only gains the public name.

One cell, few rooms. Lot files are exported, edited, and compiled with
knoxlots. Chunkdata is not replaced. A new world is required to see it.
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
# The map folder, LOTS, is SPRINGFIELD_LOTS (tools/lots_target.py: required on the
# metro map; game folders and the main checkout refused). It is looked up when
# first used (module __getattr__ below), so modules borrowing code still import.


def _lots() -> Path:
    return lots_target.lots_dir()


def _lua_dst() -> Path | None:
    """The mod's copy of SpringfieldCheese.lua; None (skipped) without SPRINGFIELD_MOD
    on the metro map (sync_mod.py copies it)."""
    mod = lots_target.side_mod_dir()
    return (mod / "common" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldCheese.lua") if mod else None


def annotation_targets() -> list[Path]:
    """The worldmap-annotations.lua copies the map labels go into, in live tiles.
    Metro map: only the SPRINGFIELD_LOTS copy. The KnoxMap project's copy is in
    project tiles (place_metro.py shifts it into the live frame), so live labels
    must never go there. Old map: the KnoxMap output copy (already live) too."""
    out = [] if lots_target.is_metro() else [lots_target.knox_project() / "worldmap-annotations.lua"]
    return out + [_lots() / "worldmap-annotations.lua"]


def __getattr__(name: str):
    if name == "LOTS":
        return _lots()
    if name == "LUA_DST":
        return _lua_dst()
    if name == "ANN_INSTALLED":
        return _lots() / "worldmap-annotations.lua"
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# knoxlots.exe is built in the main checkout's KnoxMap; a worktree runs that one.
KNOXLOTS = next((k for k in (
    KNOX / "knoxlots.exe",
    lots_target.MAIN_CHECKOUT / "tools" / "knoxmap" / "KnoxMap" / "knoxlots.exe",
) if k.exists()), KNOX / "knoxlots.exe")
LUA_SRC = ROOT / "tools" / "SpringfieldCheese.lua"
LAYOUT = ROOT / "tools" / "underground_layout.json"
BACKUP = KNOX / "logs" / "underground_backup"
WORK = Path(tempfile.gettempdir()) / "sgf_underground"

# Cell that holds the Kearney gate (world 58064, 44332).
CX, CY = 226, 173
ORIGIN = (CX * 256, CY * 256)  # 57856, 44288
NONE = 0xFFFFFFFF
SIDE = 256

# Stay west of the existing z=-1 storage basement (local x 237-251).
X0, X1 = 112, 236
HEIGHT = 96
COLD_W = 22

FLOOR_W = "carpentry_02_056"
FLOOR_B = "floors_interior_tilesandwood_01_18"
WALL = {
    "W": "industry_01_000",
    "N": "industry_01_001",
    "NW": "industry_01_002",
    "SE": "industry_01_003",
    "WD": "industry_01_010",
    "ND": "industry_01_011",
}
DOOR = {"W": "fixtures_doors_01_000", "N": "fixtures_doors_01_001"}
FRAME = {"W": "fixtures_doors_frames_01_000", "N": "fixtures_doors_frames_01_001"}
STAIR = {
    "N": ("fixtures_stairs_01_010", "fixtures_stairs_01_009", "fixtures_stairs_01_008"),
    "W": ("fixtures_stairs_01_002", "fixtures_stairs_01_001", "fixtures_stairs_01_000"),
}
CRATE = "furniture_storage_02_016"
FRIDGE = "appliances_refrigeration_01_001"
LOCKER = "furniture_storage_02_009"
BED_A = "furniture_bedding_01_001"
BED_B = "furniture_bedding_01_000"
TABLE = "furniture_tables_low_01_003"
RADIO = "appliances_radio_01_000"
CABINET = "location_business_office_generic_01_017"
LIGHT = "lighting_indoor_01_000"
HOLE_PREFIXES = (
    "floors_", "blends_", "carpentry_02_", "vegetation_",
    "roofs_", "walls_exterior_roofs", "e_",
)
BLOCK_PREFIXES = (
    "walls_", "fixtures_doors", "fixtures_windows", "roofs_",
    "industry_01", "furniture_",
)

NOTE = (
    "Cold Zone lease, Kearney gate.\n"
    "East rooms: Kraft cheese. Those are on this lease.\n"
    "The other door in this office is not.\n"
    "What is past it is not on the yard log. Cheese, and the rest of that floor.\n"
    "Le Compte is the tenant gate. Do not put this room on a map."
)


def pz_running() -> bool:
    # A process that has exited but whose handle is still held stays in
    # tasklist with a few KB of memory. Only one holding real memory is the game.
    import csv
    import re as _re
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq ProjectZomboid64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, check=False,
    )
    for row in csv.reader((result.stdout or "").splitlines()):
        if len(row) >= 5 and row[0].lower().startswith("projectzomboid64"):
            kb = _re.sub(r"[^0-9]", "", row[4])
            if not kb or int(kb) > 1024:
                return True
    return False


def put_u32(buf: bytearray, value: int) -> None:
    buf += struct.pack("<I", value)


def put_i32(buf: bytearray, value: int) -> None:
    buf += struct.pack("<i", value)


class Cell:
    def __init__(self, cell_x, cell_y, min_z, max_z, names, rooms, buildings, zombie, squares):
        self.cell_x = cell_x
        self.cell_y = cell_y
        self.min_z = min_z
        self.max_z = max_z
        self.names = names
        self.rooms = rooms
        self.buildings = buildings
        self.zombie = zombie
        self.squares = squares  # (z, x, y) -> [room, [name indexes]]
        self._index = {name: i for i, name in enumerate(names)}

    def intern(self, name: str) -> int:
        found = self._index.get(name)
        if found is not None:
            return found
        self._index[name] = len(self.names)
        self.names.append(name)
        return self._index[name]

    def tiles_at(self, z: int, x: int, y: int) -> list[str]:
        square = self.squares.get((z, x, y))
        if not square:
            return []
        return [self.names[i] for i in square[1]]

    def ensure_z(self, z: int) -> None:
        self.min_z = min(self.min_z, z)
        self.max_z = max(self.max_z, z)

    def append_tile(self, z: int, x: int, y: int, name: str) -> None:
        index = self.intern(name)
        square = self.squares.get((z, x, y))
        if square is None:
            self.squares[(z, x, y)] = [NONE, [index]]
        else:
            square[1].append(index)

    def set_floor(self, z: int, x: int, y: int, name: str) -> None:
        if (z, x, y) in self.squares:
            raise SystemExit(f"refusing to floor an occupied square {z},{x},{y}")
        self.append_tile(z, x, y, name)

    def strip_surface(self, x: int, y: int) -> None:
        square = self.squares.get((0, x, y))
        if not square:
            return
        kept = [i for i in square[1] if not self.names[i].startswith(HOLE_PREFIXES)]
        if kept:
            square[1] = kept
        else:
            del self.squares[(0, x, y)]

    def write(self) -> bytes:
        out = bytearray(b"KCEL")
        levels = self.max_z - self.min_z + 1
        put_u32(out, 2 if self.min_z < 0 else 1)
        put_u32(out, self.cell_x)
        put_u32(out, self.cell_y)
        put_i32(out, self.min_z)
        put_u32(out, levels)
        put_u32(out, len(self.names))
        for name in self.names:
            raw = name.encode("utf-8")
            out += struct.pack("<H", len(raw)) + raw
        put_u32(out, len(self.rooms))
        for name, z, rects, objects in self.rooms:
            raw = name.encode("utf-8")
            out += struct.pack("<H", len(raw)) + raw
            put_i32(out, z)
            put_u32(out, len(rects))
            for rect in rects:
                for value in rect:
                    put_u32(out, value)
            put_u32(out, len(objects))
            for obj in objects:
                for value in obj:
                    put_u32(out, value)
        put_u32(out, len(self.buildings))
        for building in self.buildings:
            put_u32(out, len(building))
            for room in building:
                put_u32(out, room)
        if self.zombie is None:
            out.append(0)
        else:
            if len(self.zombie) != 1024:
                raise SystemExit("zombie intensity is not 1024 bytes")
            out.append(1)
            out += self.zombie
        run = 0

        def flush() -> None:
            nonlocal run
            if run:
                put_u32(out, NONE)
                put_u32(out, run)
                run = 0

        for z in range(self.min_z, self.max_z + 1):
            for y in range(SIDE):
                for x in range(SIDE):
                    square = self.squares.get((z, x, y))
                    if square is None:
                        run += 1
                        continue
                    flush()
                    room, tiles = square
                    put_u32(out, 1 + len(tiles))
                    put_u32(out, room)
                    for tile in tiles:
                        put_u32(out, tile)
        flush()
        return bytes(out)


def parse_kcell(data: bytes) -> Cell:
    if data[:4] != b"KCEL":
        raise SystemExit("not a kcell")
    i = 4
    _version, cell_x, cell_y = struct.unpack_from("<III", data, i)
    i += 12
    min_z, levels, nnames = struct.unpack_from("<iII", data, i)
    i += 12
    names = []
    for _ in range(nnames):
        n = struct.unpack_from("<H", data, i)[0]
        i += 2
        names.append(data[i:i + n].decode("utf-8"))
        i += n
    nrooms = struct.unpack_from("<I", data, i)[0]
    i += 4
    rooms = []
    for _ in range(nrooms):
        n = struct.unpack_from("<H", data, i)[0]
        i += 2
        name = data[i:i + n].decode("utf-8")
        i += n
        z, nrect = struct.unpack_from("<iI", data, i)
        i += 8
        rects = []
        for _r in range(nrect):
            rects.append(struct.unpack_from("<4I", data, i))
            i += 16
        nobj = struct.unpack_from("<I", data, i)[0]
        i += 4
        objects = [struct.unpack_from("<3I", data, i + 12 * k) for k in range(nobj)]
        i += nobj * 12
        rooms.append((name, z, rects, objects))
    nb = struct.unpack_from("<I", data, i)[0]
    i += 4
    buildings = []
    for _ in range(nb):
        k = struct.unpack_from("<I", data, i)[0]
        i += 4
        buildings.append(list(struct.unpack_from(f"<{k}I", data, i)))
        i += 4 * k
    flag = data[i]
    i += 1
    zombie = None
    if flag == 1:
        zombie = data[i:i + 1024]
        i += 1024
    elif flag != 0:
        raise SystemExit(f"zombie flag {flag}")
    total = levels * SIDE * SIDE
    squares = {}
    at = 0
    max_z = min_z + levels - 1
    while at < total:
        n = struct.unpack_from("<I", data, i)[0]
        i += 4
        if n == NONE:
            count = struct.unpack_from("<I", data, i)[0]
            i += 4
            if count < 1 or at + count > total:
                raise SystemExit(f"bad empty run {count} at {at}")
            at += count
            continue
        room = struct.unpack_from("<I", data, i)[0]
        i += 4
        tiles = []
        for _t in range(n - 1):
            tiles.append(struct.unpack_from("<I", data, i)[0])
            i += 4
        z = min_z + at // (SIDE * SIDE)
        rest = at % (SIDE * SIDE)
        y, x = divmod(rest, SIDE)
        squares[(z, x, y)] = [room, tiles]
        at += 1
    if i != len(data):
        raise SystemExit(f"{len(data) - i} trailing kcell bytes")
    return Cell(cell_x, cell_y, min_z, max_z, names, rooms, buildings, zombie, squares)


def blocked(names: list[str]) -> bool:
    return any(name.startswith(BLOCK_PREFIXES) for name in names)


def is_road(names: list[str]) -> bool:
    return any("street" in name or "location_road" in name for name in names)


def overlaps(a, b) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def plan(cell: Cell, anchor: tuple[int, int] | None = None) -> dict:
    """Pick the Kearney stair and the room rectangles in cell-local tiles.

    A rebuild passes the saved gate as anchor so the new hidden floor meets
    the stair that is already cut into the public floor.
    """
    best = None
    for sx in range(180, 212):
        for sy in range(38, 52):
            steps = [(sx, sy + 1), (sx, sy + 2), (sx, sy + 3)]
            watch = [(sx, sy), *steps, (sx - 1, sy + 1), (sx + 1, sy + 1)]
            if any(not (0 <= x < SIDE and 0 <= y < SIDE) for x, y in watch):
                continue
            if any(blocked(cell.tiles_at(0, x, y)) for x, y in watch):
                continue
            road_steps = sum(1 for x, y in steps if is_road(cell.tiles_at(0, x, y)))
            score = (road_steps, abs(sy - 44), abs(sx - 208))
            if best is None or score < best[0]:
                best = (score, sx, sy)
    if anchor is not None:
        sx, sy = anchor
        if not (0 <= sx < SIDE and 0 <= sy < SIDE):
            raise SystemExit(f"saved gate {sx},{sy} is outside the cell")
    elif best is None:
        raise SystemExit("no open Kearney landing west of the existing basement")
    else:
        _score, sx, sy = best
    y0 = sy + 1
    y1 = y0 + HEIGHT
    if y1 >= 250:
        raise SystemExit(f"warehouse runs off the cell, y1={y1}")
    cold_x = X1 - COLD_W
    if not (X0 + 40 < sx < cold_x - 2):
        raise SystemExit(f"stair x={sx} is not in the hall")

    oy0 = y1 - 14
    ox0 = X0 + 6
    ow, oh = 16, y1 - oy0
    ox1 = ox0 + ow
    stair_w = 8
    stair = (ox1, oy0, stair_w, oh)
    stair_x, stair_y = ox1, oy0 + 4
    office = (ox0, oy0, ow, oh)
    cold = []
    span = y1 - y0
    band = span // 3
    for i in range(3):
        yy = y0 + i * band
        hh = band if i < 2 else y1 - yy
        cold.append((cold_x, yy, X1 - cold_x, hh))
    hall = [
        (X0, y0, cold_x - X0, oy0 - y0),
        (X0, oy0, ox0 - X0, oh),
        (ox1 + stair_w, oy0, cold_x - (ox1 + stair_w), oh),
    ]
    # West gate: shoulder of the highway, north half of the hall, three-tile mouth.
    west = None
    for wy in range(y0 + 12, y0 + 36):
        watch = [(X0 - 1, wy), (X0, wy), (X0 + 1, wy), (X0 + 2, wy),
                 (X0, wy - 1), (X0, wy + 1)]
        if any(blocked(cell.tiles_at(0, x, y)) for x, y in watch):
            continue
        west = wy
        break
    if west is None:
        if anchor is None:
            raise SystemExit("no open west gate along the highway shoulder")
        # Hidden-floor rebuild does not recut the west gate.
        west = y0 + 12

    # The hidden floor is the whole warehouse footprint, plus room south of
    # the stair so the flight down lands inside it. East of x=236 is the
    # real basement and is not used.
    bunker_x = X0 + 4
    bunker_y = y0 + 3
    bunker_w = (X1 - 6) - bunker_x
    bunker_h = (y1 + 22) - bunker_y
    if bunker_x < 2 or bunker_y < 2 or bunker_x + bunker_w >= 250 or bunker_y + bunker_h >= 250:
        raise SystemExit("bunker does not fit in the cell")
    bunker = (bunker_x, bunker_y, bunker_w, bunker_h)
    # The kit room is the north-east block. The stair is on the south side.
    cut_w, cut_h = 42, 48
    arms = (bunker_x + bunker_w - cut_w, bunker_y, cut_w, cut_h)
    cheese = [
        (bunker_x, bunker_y, bunker_w - cut_w, bunker_h),
        (bunker_x + bunker_w - cut_w, bunker_y + cut_h, cut_w, bunker_h - cut_h),
    ]
    rooms_z1 = [("sgf_warehouse", hall), ("sgf_leaseoffice", [office]),
                ("sgf_stairwell", [stair]), ("sgf_cheesecold", cold)]
    rooms_z2 = [("sgf_cheesebunker", cheese), ("sgf_arms", [arms])]

    def assert_disjoint(groups):
        rects = [r for group in groups for r in group]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                if overlaps(a, b):
                    raise SystemExit(f"room overlap {a} {b}")

    assert_disjoint(rs for _n, rs in rooms_z1)
    assert_disjoint(rs for _n, rs in rooms_z2)
    # The stair steps have to land inside the bunker.
    for dx in (1, 2, 3):
        x, y = stair_x + dx, stair_y
        if not (bunker_x <= x < bunker_x + bunker_w and bunker_y <= y < bunker_y + bunker_h):
            raise SystemExit("down stair misses the bunker")
        if arms[0] <= x < arms[0] + arms[2] and arms[1] <= y < arms[1] + arms[3]:
            raise SystemExit("down stair lands in the arms room")

    def world(rect, z):
        x, y, w, h = rect
        return {"z": z, "x": x + ORIGIN[0], "y": y + ORIGIN[1], "w": w, "h": h}

    zones = []
    for name, rects in rooms_z1:
        for rect in rects:
            zones.append({"kind": name, **world(rect, -1)})
    for name, rects in rooms_z2:
        for rect in rects:
            zones.append({"kind": name, **world(rect, -2)})
    return {
        "sx": sx, "sy": sy, "west": west,
        "x0": X0, "x1": X1, "y0": y0, "y1": y1, "cold_x": cold_x,
        "office": office, "stair": stair, "stair_x": stair_x, "stair_y": stair_y,
        "cold": cold, "hall": hall, "bunker": bunker, "arms": arms, "cheese": cheese,
        "rooms_z1": [(n, rs) for n, rs in rooms_z1],
        "rooms_z2": [(n, rs) for n, rs in rooms_z2],
        "zones": zones,
        "gate_world": [sx + ORIGIN[0], sy + ORIGIN[1]],
        "cell": [CX, CY],
    }


def strip_level(cell: Cell, z: int) -> None:
    """Drop one level's squares and rooms. Other levels keep their room ids."""
    cell.squares = {key: value for key, value in cell.squares.items() if key[0] != z}
    keep = []
    old_to_new = {}
    for index, room in enumerate(cell.rooms):
        if room[1] == z:
            continue
        old_to_new[index] = len(keep)
        keep.append(room)
    cell.rooms = keep
    buildings = []
    for building in cell.buildings:
        kept_ids = [old_to_new[room] for room in building if room in old_to_new]
        if kept_ids:
            buildings.append(kept_ids)
    cell.buildings = buildings
    for square in cell.squares.values():
        room = square[0]
        if room in old_to_new:
            square[0] = old_to_new[room]


def paint(cell: Cell, layout: dict, hidden_only: bool = False) -> None:
    original = set(cell.squares)
    cell.ensure_z(-2)
    x0, x1 = layout["x0"], layout["x1"]
    y0, y1 = layout["y0"], layout["y1"]
    sx, sy = layout["sx"], layout["sy"]
    wy = layout["west"]
    stair_x, stair_y = layout["stair_x"], layout["stair_y"]
    cold_x = layout["cold_x"]

    # Occupied basement squares in the footprint are a hard stop.
    # x1 is the east wall itself. The next tile (x1+1) is the real basement
    # and is not painted. A hidden-floor rebuild leaves the public floor.
    if not hidden_only:
        for y in range(y0, y1 + 2):
            for x in range(x0 - 1, x1 + 1):
                if (-1, x, y) in original:
                    raise SystemExit(f"existing basement at local {x},{y}")

        surface_holes = {(sx, sy + 1), (sx, sy + 2), (sx, sy + 3),
                         (x0, wy), (x0 + 1, wy), (x0 + 2, wy)}
        for x, y in surface_holes:
            if blocked(cell.tiles_at(0, x, y)):
                raise SystemExit(f"stair hole is walled at {x},{y}")
            cell.strip_surface(x, y)

    down_holes = {(stair_x + 1, stair_y), (stair_x + 2, stair_y), (stair_x + 3, stair_y)}

    def floors(z, rects, tile, holes):
        for x, y, w, h in rects:
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    if (xx, yy) in holes:
                        continue
                    cell.set_floor(z, xx, yy, tile)

    z1_rects = [r for _n, rs in layout["rooms_z1"] for r in rs]
    z2_rects = [r for _n, rs in layout["rooms_z2"] for r in rs]
    if not hidden_only:
        floors(-1, z1_rects, FLOOR_W, down_holes)
    floors(-2, z2_rects, FLOOR_B, set())

    edges = set()
    doors = set()
    gaps = set()

    def add_edges(z, rects):
        for x, y, w, h in rects:
            for yy in range(y, y + h):
                edges.add((z, x, yy, "W"))
                edges.add((z, x + w, yy, "W"))
            for xx in range(x, x + w):
                edges.add((z, xx, y, "N"))
                edges.add((z, xx, y + h, "N"))

    if not hidden_only:
        add_edges(-1, z1_rects)
    add_edges(-2, z2_rects)

    # Mouths. North stair descends south; west stair descends east.
    if not hidden_only:
        for dx in (-1, 0, 1):
            gaps.add((-1, sx + dx, y0, "N"))
        for dy in (-1, 0, 1):
            gaps.add((-1, x0, wy + dy, "W"))

        # Lease door, north side of the office. The other door is into the stairwell.
        ox, oy, ow, oh = layout["office"]
        doors.add((-1, ox + ow // 2, oy, "N"))
        doors.add((-1, stair_x, stair_y, "W"))
        for i, (cx, cy, cw, ch) in enumerate(layout["cold"]):
            doors.add((-1, cx, cy + max(2, ch // 2), "W"))
    ax, ay, aw, ah = layout["arms"]
    doors.add((-2, ax + aw // 2, ay + ah, "N"))

    # Pillars in the hall, clear of the gates and the office.
    pillars = []
    ox, oy, ow, oh = layout["office"]
    if not hidden_only:
        for py in range(y0 + 10, oy - 8, 12):
            for px in range(x0 + 10, cold_x - 8, 14):
                if abs(px - sx) < 6 and abs(py - y0) < 8:
                    continue
                if abs(px - x0) < 8 and abs(py - wy) < 6:
                    continue
                pillars.append((px, py))
                for dx in (0, 1):
                    edges.add((-1, px + dx, py, "N"))
                    edges.add((-1, px + dx, py + 2, "N"))
                for dy in (0, 1):
                    edges.add((-1, px, py + dy, "W"))
                    edges.add((-1, px + 2, py + dy, "W"))

    # The two cheese rects share an edge. That edge is not a wall.
    cheese_x = layout["arms"][0]
    cheese_y0 = layout["arms"][1] + layout["arms"][3]
    cheese_y1 = layout["bunker"][1] + layout["bunker"][3]
    for y in range(cheese_y0, cheese_y1):
        edges.discard((-2, cheese_x, y, "W"))

    for gap in gaps:
        edges.discard(gap)
    for door in doors:
        edges.add(door)

    lights = set()
    if not hidden_only:
        for x in range(x0 + 4, cold_x, 12):
            lights.add((-1, x, y0))
    bx, by, bw, bh = layout["bunker"]
    for x in range(bx + 4, bx + bw - 20, 10):
        lights.add((-2, x, by))
    for x in range(ax + 2, ax + aw - 2, 4):
        lights.add((-2, x, ay))

    by_square = {}
    door_at = {}
    for z, x, y, direction in edges:
        by_square.setdefault((z, x, y), set()).add(direction)
        if (z, x, y, direction) in doors:
            door_at.setdefault((z, x, y), set()).add(direction)

    for (z, x, y), dirs in by_square.items():
        if (z, x, y) in original:
            raise SystemExit(f"wall would overwrite {z},{x},{y}")
        north, west = "N" in dirs, "W" in dirs
        north_door = "N" in door_at.get((z, x, y), ())
        west_door = "W" in door_at.get((z, x, y), ())
        if north and west and not north_door and not west_door:
            cell.append_tile(z, x, y, WALL["NW"])
        else:
            if north:
                cell.append_tile(z, x, y, WALL["ND"] if north_door else WALL["N"])
                if north_door:
                    cell.append_tile(z, x, y, FRAME["N"])
                    cell.append_tile(z, x, y, DOOR["N"])
            if west:
                cell.append_tile(z, x, y, WALL["WD"] if west_door else WALL["W"])
                if west_door:
                    cell.append_tile(z, x, y, FRAME["W"])
                    cell.append_tile(z, x, y, DOOR["W"])
        if north and not north_door and (z, x, y) in lights:
            cell.append_tile(z, x, y, LIGHT)

    # Corner posts where a west wall and a north wall meet on an empty square.
    candidates = set()
    for z, x, y, _d in edges:
        candidates.add((z, x + 1, y))
        candidates.add((z, x, y + 1))
    for z, x, y in candidates:
        if (z, x, y) in by_square or (z, x, y) in original:
            continue
        if (z, x, y - 1, "W") in edges and (z, x - 1, y, "N") in edges:
            cell.append_tile(z, x, y, WALL["SE"])

    def lay_stair(z, x, y, facing):
        # Landing (x, y) keeps its floor. The three steps run south (N) or east (W).
        if facing == "N":
            spots = [(x, y + 1 + i) for i in range(3)]
        else:
            spots = [(x + 1 + i, y) for i in range(3)]
        for i, (tx, ty) in enumerate(spots):
            cell.append_tile(z, tx, ty, STAIR[facing][i])

    if not hidden_only:
        # North flight: landing is the surface square (sx, sy); steps start at y0.
        lay_stair(-1, sx, sy, "N")
        # West flight: landing is the surface square (x0-1, wy).
        lay_stair(-1, x0 - 1, wy, "W")
    # Down flight inside the stairwell: landing keeps its floor, steps go east.
    lay_stair(-2, stair_x, stair_y, "W")

    occupied = set(down_holes)
    occupied.update((sx, y0 + i) for i in range(4))
    occupied.update((x0 + i, wy) for i in range(4))
    for px, py in pillars:
        for dy in range(3):
            for dx in range(3):
                occupied.add((px + dx, py + dy))

    def free(z, x, y, extra):
        if (x, y) in extra:
            return False
        square = cell.squares.get((z, x, y))
        if not square:
            return False
        # Floor only, so far. Walls and doors already appended, so a bare floor
        # square has exactly one tile.
        return len(square[1]) == 1

    placed = {"crate": 0, "fridge": 0, "locker": 0, "prop": 0}

    def put(z, x, y, tile, kind, extra):
        if placed[kind] < 0:
            return False
        if not free(z, x, y, extra):
            return False
        cell.append_tile(z, x, y, tile)
        extra.add((x, y))
        placed[kind] += 1
        return True

    if not hidden_only:
        # Sparse commercial crates in the hall.
        hall_block = set(occupied)
        for y in range(y0 + 8, oy, 16):
            for x in range(x0 + 8, cold_x - 4, 18):
                if placed["crate"] >= 14:
                    break
                put(-1, x, y, CRATE, "crate", hall_block)

        # Cold rooms: fridges and a few crates.
        cold_block = set()
        for cx, cy, cw, ch in layout["cold"]:
            n_fridge = 0
            for y in range(cy + 2, cy + ch - 1, 3):
                if n_fridge >= 4:
                    break
                if put(-1, cx + 2, y, FRIDGE, "fridge", cold_block):
                    n_fridge += 1
            put(-1, cx + cw - 4, cy + ch // 2, CRATE, "crate", cold_block)
            put(-1, cx + cw - 4, cy + ch // 2 + 2, CRATE, "crate", cold_block)

        # Office: the lease, and nothing that looks like an armoury.
        put(-1, ox + 2, oy + 2, CABINET, "prop", set())
        put(-1, ox + 6, oy + 5, TABLE, "prop", set())

    # Hidden floor: cheese through the hall, kits in the north-east room.
    bunker_block = set()
    ax, ay, aw, ah = layout["arms"]
    # Keep the kit-room door and a tile either side of it clear of crates.
    door_x = ax + aw // 2
    door_y = ay + ah
    for dx in (-1, 0, 1):
        bunker_block.add((door_x + dx, door_y - 1))
        bunker_block.add((door_x + dx, door_y))
        bunker_block.add((door_x + dx, door_y + 1))
    for y in range(by + 4, by + bh - 3, 7):
        for x in range(bx + 4, bx + bw - 4, 7):
            if placed["crate"] >= 100:
                break
            if ax <= x < ax + aw and ay <= y < ay + ah:
                continue
            put(-2, x, y, CRATE, "crate", bunker_block)
    fridge_stop = ax - 3
    for i, x in enumerate(range(bx + 3, fridge_stop, 5)):
        if i >= 16:
            break
        put(-2, x, by + 2, FRIDGE, "fridge", bunker_block)

    # Bunks in the south-west. The stair is on the south side, clear of these.
    for row, y in enumerate(range(by + bh - 16, by + bh - 4, 4)):
        for col, x in enumerate(range(bx + 3, bx + 28, 4)):
            if row * 6 + col >= 8:
                break
            if free(-2, x, y, bunker_block) and free(-2, x, y + 1, bunker_block):
                cell.append_tile(-2, x, y, BED_A)
                cell.append_tile(-2, x, y + 1, BED_B)
                bunker_block.add((x, y))
                bunker_block.add((x, y + 1))

    arms_block = set()
    put(-2, ax + 4, ay + ah - 6, TABLE, "prop", arms_block)
    put(-2, ax + 5, ay + ah - 6, RADIO, "prop", arms_block)
    for y in range(ay + 2, ay + ah - 3, 2):
        for x in range(ax + 2, ax + aw - 2, 3):
            if placed["locker"] >= 64:
                break
            put(-2, x, y, LOCKER, "locker", arms_block)
    # Ammo crates along the east wall of the kit room. The hall crates stay cheese.
    ammo = 0
    for y in range(ay + 4, ay + ah - 8, 3):
        if ammo >= 16:
            break
        if put(-2, ax + aw - 4, y, CRATE, "crate", arms_block):
            ammo += 1

    # Rooms. One building, separate from whatever house sits upstairs.
    start = len(cell.rooms)
    if not hidden_only:
        for name, rects in layout["rooms_z1"]:
            cell.rooms.append((name, -1, [tuple(r) for r in rects], []))
    for name, rects in layout["rooms_z2"]:
        cell.rooms.append((name, -2, [tuple(r) for r in rects], []))
    cell.buildings.append(list(range(start, len(cell.rooms))))
    layout["counts"] = placed
    layout["pillars"] = len(pillars)


def world_of(rect) -> tuple[int, int, int, int]:
    x, y, w, h = rect
    return (x + ORIGIN[0], y + ORIGIN[1], w, h)


def lua_text(layout: dict) -> str:
    zones = layout["zones"]
    lines = ["local ZONES = {"]
    for zone in zones:
        lines.append(
            "  {{kind = \"{kind}\", z = {z}, x = {x}, y = {y}, w = {w}, h = {h}}},".format(**zone)
        )
    lines.append("}")
    body = "\n".join(lines)
    return f"""-- Springfield Underground. Public warehouse and the unmarked floor under it.
-- Fills containers once, when the game rolls them. The square must sit in a
-- baked underground rectangle. A room name on its own is not enough, so a
-- downtown room cannot pick up this loot.

if SpringfieldUnderground and SpringfieldUnderground.wired then return end
SpringfieldUnderground = SpringfieldUnderground or {{}}
SpringfieldUnderground.wired = true

{body}

local ROOMS = {{
  sgf_warehouse = "sgf_warehouse",
  sgf_cheesecold = "sgf_cheesecold",
  sgf_leaseoffice = "sgf_leaseoffice",
  sgf_cheesebunker = "sgf_cheesebunker",
  sgf_arms = "sgf_arms",
}}

local SKIP = {{
  floor = true, inventorymale = true, inventoryfemale = true,
}}

local LOCKERS = {{
  -- the game's sprite names carry no leading zeros (the map's did; tools/unpad_names.py)
  furniture_storage_02_8 = true,
  furniture_storage_02_9 = true,
  furniture_storage_02_10 = true,
  furniture_storage_02_11 = true,
}}

local KITS = {{
  {{"Base.AssaultRifle2", "Base.M14Clip", "Base.M14Clip", "Base.308Box",
    "Base.Vest_BulletArmy", "Base.Jacket_ArmyCamoGreen"}},
  {{"Base.AssaultRifle", "Base.556Clip", "Base.556Clip", "Base.556Box",
    "Base.Vest_BulletArmy", "Base.Hat_Army"}},
  {{"Base.Shotgun", "Base.ShotgunShellsBox", "Base.ShotgunShellsBox", "Base.Shoes_ArmyBoots"}},
  {{"Base.Pistol", "Base.9mmClip", "Base.9mmClip", "Base.Bullets9mmBox",
    "Base.HolsterSimple_Green"}},
  {{"Base.HuntingKnife", "Base.Bag_ALICEpack_Army", "Base.CanteenMilitaryFull",
    "Base.FirstAidKit"}},
  {{"Base.AssaultRifle", "Base.556Box", "Base.556Box", "Base.Trousers_ArmyService",
    "Base.FlashLight_AngleHead_Army"}},
  {{"Base.HuntingRifle", "Base.x2Scope", "Base.308Box", "Base.308Box",
    "Base.Vest_BulletArmy", "Base.Hat_Army"}},
}}

local TOOLS = {{"Base.Hammer", "Base.Crowbar", "Base.Screwdriver", "Base.PipeWrench"}}

local NOTE = [[{NOTE}]]

local function addN(container, fullType, n)
  for _ = 1, n do
    container:AddItem(fullType)
  end
end

local function squareOf(container)
  if container == nil or type(container) ~= "userdata" then return nil end
  local ok, square = pcall(function()
    local parent = container:getParent()
    return parent and parent:getSquare() or nil
  end)
  if ok then return square end
  return nil
end

local function zoneAt(x, y, z)
  for i = 1, #ZONES do
    local r = ZONES[i]
    if z == r.z and x >= r.x and x < r.x + r.w and y >= r.y and y < r.y + r.h then
      return r.kind
    end
  end
  return nil
end

local function spriteIsLocker(square)
  local ok, objects = pcall(function() return square:getObjects() end)
  if not ok or not objects then return false end
  for i = 0, objects:size() - 1 do
    local spriteOk, name = pcall(function()
      local sprite = objects:get(i):getSprite()
      return sprite and sprite:getName() or nil
    end)
    if spriteOk and name and LOCKERS[name] then return true end
  end
  return false
end

local function isFridge(container)
  local ok, kind = pcall(function() return container:getType() end)
  return ok and kind == "fridge"
end

local function onFill(roomName, _containerType, container)
  -- Room name alone is not enough. The square has to sit in a baked rectangle.
  local square = squareOf(container)
  if not square then return end
  local kind = zoneAt(square:getX(), square:getY(), square:getZ())
  if not kind then return end
  local named = ROOMS[roomName or ""]
  if named and named ~= kind then return end
  local okType, ctype = pcall(function() return container:getType() end)
  if okType and ctype and SKIP[ctype] then return end

  local x, y, z = square:getX(), square:getY(), square:getZ()
  local filled = ModData.getOrCreate("SpringfieldUndergroundCheese")
  local key = x .. ":" .. y .. ":" .. z
  -- Public stock is tracked per compartment. A fridge and freezer can
  -- occupy the same square, and older saves used a single key for both.
  if kind == "sgf_warehouse" or kind == "sgf_cheesecold" then
    local processed, blocks
    if ctype == "cardboardbox" then
      processed, blocks = 32, 16
    elseif kind == "sgf_cheesecold" and (ctype == "fridge" or ctype == "freezer") then
      processed, blocks = 12, 24
    else
      return
    end
    local stockKey = "public-stock:" .. key .. ":" .. ctype
    if filled[stockKey] then return end
    addN(container, "Base.Processedcheese", processed)
    addN(container, "Base.Cheese", blocks)
    filled[stockKey] = true
    return
  end
  if filled[key] then return end

  if kind == "sgf_leaseoffice" then
    local notebook = container:AddItem("Base.Notebook")
    if notebook then
      pcall(function()
        notebook:setName("Cold Zone lease")
        notebook:setCustomName(true)
        notebook:addPage(1, NOTE)
      end)
    end
    container:AddItem("Base.Processedcheese")
  elseif kind == "sgf_arms" then
    if spriteIsLocker(square) then
      local kit = KITS[(x + y) % #KITS + 1]
      for i = 1, #kit do
        container:AddItem(kit[i])
      end
      addN(container, "Base.Processedcheese", 4)
      if not filled.note then
        filled.note = true
        local notebook = container:AddItem("Base.Notebook")
        if notebook then
          pcall(function()
            notebook:setName("yard count")
            notebook:setCustomName(true)
            notebook:addPage(1, "Counted the lease floor. The count down here is not that count. Rifles in the lockers. Cheese in the lockers. Do not write this in the office book.")
          end)
        end
      end
    else
      addN(container, "Base.308Box", 2)
      addN(container, "Base.556Box", 2)
      addN(container, "Base.ShotgunShellsBox", 2)
      addN(container, "Base.Bullets9mmBox", 1)
      addN(container, "Base.Processedcheese", 2)
    end
  elseif kind == "sgf_cheesebunker" then
    if isFridge(container) then
      addN(container, "Base.Processedcheese", 8)
      addN(container, "Base.Cheese", 6)
    else
      addN(container, "Base.Processedcheese", 12)
      addN(container, "Base.Cheese", 4)
    end
  else
    return
  end
  filled[key] = true
end

Events.OnFillContainer.Add(onFill)

-- The dead of the bunker, block by block as each block's squares load. One call
-- for every room at the first loaded square placed about 20 of 240 (test server,
-- 2026-11-23: 220 "No IsoSquare selected. Cannot spawn" in one frame): the game
-- drops each zombie whose square is not loaded, and raises no error.
local BLOCK = 32

local function bunkerLoaded(x, y)
  return getCell():getGridSquare(x, y, -2) ~= nil
end

local function spawnHorde()
  local data = ModData.getOrCreate("SpringfieldBunkerHorde")
  if data.done then return end  -- a world from before the blocks keeps what it got
  data.blocks = data.blocks or {{}}
  local outfits = {{ "ArmyCamoGreen", "ArmyCamoDesert", "ArmyServiceUniform" }}
  local left = false
  for i = 1, #ZONES do
    local r = ZONES[i]
    if r.z == -2 and r.w > 6 and r.h > 6 then
      local x1, y1, x2, y2 = r.x + 2, r.y + 2, r.x + r.w - 3, r.y + r.h - 3
      local room = math.min(120, math.max(12, math.floor((r.w * r.h) / 40)))
      local area = (x2 - x1 + 1) * (y2 - y1 + 1)
      for bx = x1, x2, BLOCK do
        for by = y1, y2, BLOCK do
          local key = bx .. "," .. by
          if not data.blocks[key] then
            local ex, ey = math.min(bx + BLOCK - 1, x2), math.min(by + BLOCK - 1, y2)
            if bunkerLoaded(bx, by) and bunkerLoaded(ex, by) and bunkerLoaded(bx, ey) and bunkerLoaded(ex, ey) then
              local count = math.floor(room * (ex - bx + 1) * (ey - by + 1) / area + 0.5)
              local ok = count < 1 or pcall(addZombiesInOutfitArea, bx, by, ex, ey, -2, count, outfits[(i % #outfits) + 1], 15)
              if not ok and not data.warned then
                data.warned = true
                print("SpringfieldMO: bunker horde did not spawn")
              end
              data.blocks[key] = true
            else
              left = true
            end
          end
        end
      end
    end
  end
  if not left then data.done = true end
end

Events.EveryOneMinute.Add(spawnHorde)
"""


def annotation_block(x: int, y: int) -> str:
    return (
        f'\tsymbol = symbolsAPI:addUntranslatedText("Springfield Underground", "text-building", {x}, {y})\n'
        "\tsymbol:setRGBA(0.000, 0.000, 0.000, 0.000)\n"
        "\tsymbol:setScale(0.600)\n"
        "\tsymbol:setAnchor(0.50, 0.50)\n"
        "\tsymbol:setRotation(0.0)\n"
        "\tsymbol:setMatchPerspective(true)\n"
        "\tsymbol:setApplyZoom(true)\n"
        "\tsymbol:setMinZoom(0.00)\n"
        "\tsymbol:setMaxZoom(24.00)\n"
        "\tsymbol:setUserDefined(false)\n"
    )


def patch_annotations(path: Path, x: int, y: int) -> None:
    """Add the public label at one gate. A second gate gets a second symbol."""
    if not path.exists():   # no KnoxMap output copy (a worktree, or the metro project not generated)
        return
    text = path.read_text(encoding="utf-8")
    token = f'"Springfield Underground", "text-building", {x}, {y})'
    if token in text:
        return
    marker = "\nend"
    idx = text.rfind(marker)
    if idx < 0:
        raise SystemExit(f"{path} does not end in a way the label can be inserted")
    path.write_text(text[:idx] + "\n" + annotation_block(x, y) + text[idx:], encoding="utf-8")


def label_gate(x: int, y: int) -> None:
    """The public label at a gate (live tiles x, y), in every annotations copy that
    is in live tiles (annotation_targets: on the metro map only SPRINGFIELD_LOTS)."""
    for path in annotation_targets():
        patch_annotations(path, x, y)


# Le Compte gate. Local to cell CX; x may run past 255 into cells CX+1 and CX+2.
# The stair descends south, on the grass just west of Le Compte Road.
LECOMPTE_DOOR = (160, 141)
LEG_X, LEG_Y, LEG_W, LEG_H = 158, 142, 5, 51   # y 142..192
TUNNEL_X, TUNNEL_Y, TUNNEL_W, TUNNEL_H = 163, 188, 444, 5  # x 163..606
STAIR_X, STAIR_Y = 602, 187  # landing; steps are the next three tiles south
LECOMPTE_WORLD = (ORIGIN[0] + STAIR_X, ORIGIN[1] + STAIR_Y)


def _cell_local(x66: int) -> tuple[int, int]:
    world_x = ORIGIN[0] + x66
    cx = world_x // 256
    return cx, world_x - cx * 256


def ensure_lecompte(dry: bool) -> None:
    """Third gate: Le Compte Road, joined to the warehouse by a z=-1 tunnel."""
    header = _lots() / f"{CX}_{CY}.lotheader"
    if b"sgf_lecompte" in header.read_bytes():
        label_gate(*LECOMPTE_WORLD)
        print(f"Le Compte gate already in at {LECOMPTE_WORLD[0]},{LECOMPTE_WORLD[1]}")
        return
    cells_xy = [(CX, CY), (CX + 1, CY), (CX + 2, CY)]
    if WORK.exists():
        shutil.rmtree(WORK)
    orig = WORK / "orig"
    src = WORK / "src"
    orig.mkdir(parents=True)
    for cx, cy in cells_xy:
        for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
            shutil.copy2(_lots() / name, orig / name)
    subprocess.run([str(KNOXLOTS), "export", str(orig), str(src), "--keep-zombie"], check=True)
    if not dry:
        text = (src / "source.txt").read_text(encoding="utf-8")
        lines = []
        for line in text.splitlines():
            if line.startswith("origin_x"):
                lines.append("origin_x = 0")
            elif line.startswith("origin_y"):
                lines.append("origin_y = 0")
            else:
                lines.append(line)
        (src / "source.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        roundtrip = WORK / "roundtrip"
        subprocess.run([str(KNOXLOTS), "compile", str(src), str(roundtrip), "--threads", "1"], check=True)
        result = subprocess.run(
            [str(KNOXLOTS), "compare", str(orig), str(roundtrip)],
            capture_output=True, text=True, check=False,
        )
        print(result.stdout.strip())
        if result.returncode != 0:
            print(result.stderr)
            raise SystemExit("round-trip before the Le Compte tunnel was not identical")
    cells = {}
    for cx, cy in cells_xy:
        cells[cx] = parse_kcell((src / f"cell_{cx}_{cy}.kcell").read_bytes())
    door_names = cells[CX].tiles_at(-1, LECOMPTE_DOOR[0], LECOMPTE_DOOR[1])
    print(f"south-wall door square {LECOMPTE_DOOR} tiles {door_names}")
    stair_cell, stair_lx = _cell_local(STAIR_X)
    print(f"Le Compte landing world {LECOMPTE_WORLD[0]},{LECOMPTE_WORLD[1]} "
          f"cell {stair_cell} local {stair_lx},{STAIR_Y} "
          f"tiles {cells[stair_cell].tiles_at(0, stair_lx, STAIR_Y)}")
    if dry:
        print("dry-run; Le Compte tunnel not written")
        return
    _paint_lecompte(cells)
    out = WORK / "out"
    for cx, cell in cells.items():
        (src / f"cell_{cx}_{CY}.kcell").write_bytes(cell.write())
    subprocess.run([str(KNOXLOTS), "compile", str(src), str(out), "--threads", "1"], check=True)
    compiled = (out / f"{CX}_{CY}.lotheader").read_bytes()
    if b"sgf_lecompte\n" not in compiled or b"fixtures_stairs_01_010\n" not in compiled:
        raise SystemExit("Le Compte tunnel did not land in the compiled header")
    BACKUP.mkdir(parents=True, exist_ok=True)
    for cx, _cy in cells_xy:
        for name in (f"{cx}_{CY}.lotheader", f"world_{cx}_{CY}.lotpack"):
            pristine = BACKUP / f"{name}.pristine"
            if not pristine.exists():
                shutil.copy2(_lots() / name, pristine)
            shutil.copy2(out / name, _lots() / name)
    label_gate(*LECOMPTE_WORLD)
    print(f"Le Compte gate installed at {LECOMPTE_WORLD[0]},{LECOMPTE_WORLD[1]}")


def _paint_lecompte(cells: dict[int, Cell]) -> None:
    home = cells[CX]
    original = {cx: set(cell.squares) for cx, cell in cells.items()}
    for cell in cells.values():
        cell.ensure_z(-1)

    def at(x66: int, y: int) -> tuple[Cell, int, int]:
        cx, lx = _cell_local(x66)
        if cx not in cells:
            raise SystemExit(f"tunnel leaves the prepared cells at {x66},{y}")
        return cells[cx], lx, y

    def paint_floor(x66: int, y: int) -> None:
        cell, lx, ly = at(x66, y)
        if (-1, lx, ly) in original[cell.cell_x]:
            raise SystemExit(f"tunnel would cover an existing basement at {cell.cell_x} local {lx},{ly}")
        cell.set_floor(-1, lx, ly, FLOOR_W)

    for y in range(LEG_Y, LEG_Y + LEG_H):
        for x in range(LEG_X, LEG_X + LEG_W):
            paint_floor(x, y)
    for y in range(TUNNEL_Y, TUNNEL_Y + TUNNEL_H):
        for x in range(TUNNEL_X, TUNNEL_X + TUNNEL_W):
            paint_floor(x, y)

    def wall(x66: int, y: int, kind: str) -> None:
        cell, lx, ly = at(x66, y)
        if (-1, lx, ly) in original[cell.cell_x] and kind != "door":
            raise SystemExit(f"wall would cover {cell.cell_x} local {lx},{ly}")
        cell.append_tile(-1, lx, ly, WALL[kind])

    for y in range(LEG_Y, TUNNEL_Y):
        wall(LEG_X, y, "W")
        wall(LEG_X + LEG_W, y, "W")
    for x in range(LEG_X, LEG_X + LEG_W):
        wall(x, LEG_Y + LEG_H, "N")
    gap = {STAIR_X - 1, STAIR_X, STAIR_X + 1}
    for x in range(TUNNEL_X, TUNNEL_X + TUNNEL_W):
        if x not in gap:
            wall(x, TUNNEL_Y, "N")
        wall(x, TUNNEL_Y + TUNNEL_H, "N")
    for y in range(TUNNEL_Y, TUNNEL_Y + TUNNEL_H):
        wall(TUNNEL_X + TUNNEL_W, y, "W")
    # Lights on the tunnel's north wall, clear of the stair mouth.
    for x in range(TUNNEL_X + 8, TUNNEL_X + TUNNEL_W - 4, 16):
        if x in gap:
            continue
        cell, lx, ly = at(x, TUNNEL_Y)
        cell.append_tile(-1, lx, ly, LIGHT)

    # South door of the warehouse, already a wall square from the first inject.
    dx, dy = LECOMPTE_DOOR
    square = home.squares.get((-1, dx, dy))
    if square is None or WALL["N"] not in home.tiles_at(-1, dx, dy):
        raise SystemExit(f"warehouse south wall missing at {dx},{dy}: {home.tiles_at(-1, dx, dy)}")
    kept = []
    for index in square[1]:
        if home.names[index] == WALL["N"]:
            continue
        kept.append(index)
    floor = home.intern(FLOOR_W)
    if floor not in kept:
        kept.insert(0, floor)
    for name in (WALL["ND"], FRAME["N"], DOOR["N"]):
        kept.append(home.intern(name))
    square[1] = kept

    # Surface holes and the south flight. Landing stays grass.
    stair_cell, stair_lx = _cell_local(STAIR_X)
    surface = cells[stair_cell]
    for i in range(3):
        ly = STAIR_Y + 1 + i
        if blocked(surface.tiles_at(0, stair_lx, ly)):
            raise SystemExit(f"Le Compte stair is walled at {stair_lx},{ly}")
        surface.strip_surface(stair_lx, ly)
        # The step is inside the tunnel, so the floor is already there.
        step_x = STAIR_X
        cell, lx, sy = at(step_x, ly)
        cell.append_tile(-1, lx, sy, STAIR["N"][i])

    south_rect = (LEG_X, LEG_Y, LEG_W, LEG_H)
    east_rect = (TUNNEL_X, TUNNEL_Y, TUNNEL_W, TUNNEL_H)
    home.rooms.append(("sgf_lecompte", -1, [south_rect, east_rect], []))
    new_index = len(home.rooms) - 1
    attached = False
    for building in home.buildings:
        if any(home.rooms[i][0] == "sgf_warehouse" for i in building):
            building.append(new_index)
            attached = True
            break
    if not attached:
        home.buildings.append([new_index])


def write_side_files(layout: dict) -> None:
    # JSON-friendly copy (tuples already plain via zones).
    payload = {
        "cell": layout["cell"],
        "gate_world": layout["gate_world"],
        "zones": layout["zones"],
        "counts": layout.get("counts", {}),
        "pillars": layout.get("pillars", 0),
    }
    LAYOUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    text = lua_text(layout)
    LUA_SRC.write_text(text, encoding="utf-8")
    lua_dst = _lua_dst()
    if lua_dst is not None:
        lua_dst.parent.mkdir(parents=True, exist_ok=True)
        lua_dst.write_text(text, encoding="utf-8")
    gx, gy = layout["gate_world"]
    label_gate(gx, gy)


def already_injected() -> bool:
    header = _lots() / f"{CX}_{CY}.lotheader"
    if not header.exists():
        return False
    return b"sgf_cheesebunker" in header.read_bytes()


def export_cell() -> Cell:
    if WORK.exists():
        shutil.rmtree(WORK)
    orig = WORK / "orig"
    src = WORK / "src"
    orig.mkdir(parents=True)
    for name in (f"{CX}_{CY}.lotheader", f"world_{CX}_{CY}.lotpack"):
        shutil.copy2(_lots() / name, orig / name)
    subprocess.run(
        [str(KNOXLOTS), "export", str(orig), str(src), "--keep-zombie"],
        check=True,
    )
    return parse_kcell((src / f"cell_{CX}_{CY}.kcell").read_bytes())


def prove_roundtrip() -> None:
    src = WORK / "src"
    out = WORK / "roundtrip"
    text = (src / "source.txt").read_text(encoding="utf-8")
    lines = []
    for line in text.splitlines():
        if line.startswith("origin_x"):
            lines.append("origin_x = 0")
        elif line.startswith("origin_y"):
            lines.append("origin_y = 0")
        else:
            lines.append(line)
    (src / "source.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(
        [str(KNOXLOTS), "compile", str(src), str(out), "--threads", "1"],
        check=True,
    )
    result = subprocess.run(
        [str(KNOXLOTS), "compare", str(WORK / "orig"), str(out)],
        capture_output=True, text=True, check=False,
    )
    print(result.stdout.strip())
    if result.returncode != 0:
        print(result.stderr)
        raise SystemExit("round-trip of the untouched cell was not identical; no tiles written")


def compile_and_install(cell: Cell) -> None:
    src = WORK / "src"
    out = WORK / "out"
    (src / f"cell_{CX}_{CY}.kcell").write_bytes(cell.write())
    subprocess.run(
        [str(KNOXLOTS), "compile", str(src), str(out), "--threads", "1"],
        check=True,
    )
    header = (out / f"{CX}_{CY}.lotheader").read_bytes()
    for needle in (
        b"sgf_cheesebunker\n",
        b"sgf_arms\n",
        b"sgf_warehouse\n",
        b"sgf_cheesecold\n",
        b"sgf_leaseoffice\n",
        b"fixtures_stairs_01_008\n",
        b"fixtures_stairs_01_002\n",
        b"furniture_storage_02_009\n",
        b"furniture_storage_02_016\n",
    ):
        if needle not in header:
            raise SystemExit(f"compiled header is missing {needle!r}")
    if pz_running():
        print("ProjectZomboid64 is running; compiled cell left in temp")
        raise SystemExit(3)
    BACKUP.mkdir(parents=True, exist_ok=True)
    for name in (f"{CX}_{CY}.lotheader", f"world_{CX}_{CY}.lotpack"):
        pristine = BACKUP / f"{name}.pristine"
        if not pristine.exists():
            shutil.copy2(_lots() / name, pristine)
        shutil.copy2(out / name, _lots() / name)
    # chunkdata stays the original. The compiler's blank one is not installed.


def main() -> None:
    dry = "--dry-run" in sys.argv
    if not dry and pz_running():
        print("ProjectZomboid64 is running; leaving the lots alone")
        raise SystemExit(3)
    rebuild = "--rebuild-bunker" in sys.argv
    if already_injected() and not rebuild:
        if LAYOUT.exists() and not dry:
            write_side_files(json.loads(LAYOUT.read_text(encoding="utf-8")))
        print(f"sgf_cheesebunker already in cell {CX},{CY}")
        ensure_lecompte(dry)
        return
    for name in (f"{CX}_{CY}.lotheader", f"world_{CX}_{CY}.lotpack"):
        if not (_lots() / name).exists():
            raise SystemExit(f"missing {_lots() / name}")
    cell = export_cell()
    if not dry:
        prove_roundtrip()
    anchor = None
    if rebuild:
        if not LAYOUT.exists():
            raise SystemExit("rebuild needs underground_layout.json for the Kearney gate")
        saved = json.loads(LAYOUT.read_text(encoding="utf-8"))
        gx, gy = saved["gate_world"]
        anchor = (int(gx) - ORIGIN[0], int(gy) - ORIGIN[1])
        foreign = sorted({
            room[0] for room in cell.rooms
            if room[1] <= -2 and room[0] not in ("sgf_cheesebunker", "sgf_arms")
        })
        if foreign:
            raise SystemExit("refusing to clear z<=-2; other rooms: " + ", ".join(foreign))
        strip_level(cell, -2)
    layout = plan(cell, anchor)
    gx, gy = layout["gate_world"]
    print(f"gate world {gx},{gy}  local stair {layout['sx']},{layout['sy']}  west y {layout['west']}")
    print(f"warehouse local x {layout['x0']}-{layout['x1']} y {layout['y0']}-{layout['y1']}")
    print(f"bunker local {layout['bunker']} arms {layout['arms']}")
    print(f"landing tiles {cell.tiles_at(0, layout['sx'], layout['sy'])}")
    if dry:
        print("dry-run; lots not modified")
        return
    paint(cell, layout, hidden_only=rebuild)
    print(f"painted counts {layout['counts']} pillars {layout['pillars']}")
    if pz_running():
        print("ProjectZomboid64 started during the rebuild; lots not installed")
        raise SystemExit(3)
    compile_and_install(cell)
    write_side_files(layout)
    print(f"installed cell {CX}_{CY}; lua {_lua_dst()}")
    ensure_lecompte(dry)
    print("chunkdata was not replaced; in-game walk was not run")


if __name__ == "__main__":
    main()
