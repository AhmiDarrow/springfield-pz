"""Wind the five local mouths into the z=-3 quarry leg.

Caverns, Sequiota, Winoka, Wilson's Creek, and the Albino lab each get a
second stair (z=-1 down to z=-3) and a cave: variable width, squeezes, side
pockets, and four crooked floor marks. Does not call add_underground.main.
Does not replace chunkdata. Skips a cell that already has sgf_caveleg.
Refuses to write lots while Project Zomboid is running.

The marks are the bunker floor tile set into the rough cave floor, one tile
off center, with a bulb on the pocket. Not a new tileset.
"""
from __future__ import annotations

import math
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_deep_leg as leg  # noqa: E402
import add_underground as ug  # noqa: E402

SIDE = 256
Z = -3
ROOM = "sgf_caveleg"
NEEDLE = b"sgf_caveleg\n"

# Post-rebase joins on the existing leg. Winoka stays west of the sealed wing.
JOINS = {
    "albino": (52864, 44437),
    "sequiota": (56704, 44437),
    "winoka": (57956, 44437),
    "wilson": (52048, 44437),
    "caverns": (52185, 43344),
}

# The Caverns mouth's cell: 178,153 on the old stitched map; on the metro map
# wherever the warp puts that real place (add_deep_leg.CAVERNS_MOUTH).
CAVERNS_CELL = (leg.CAVERNS_MOUTH[0] // SIDE, leg.CAVERNS_MOUTH[1] // SIDE)
CAVERNS_CHUNK = f"chunkdata_{CAVERNS_CELL[0]}_{CAVERNS_CELL[1]}.bin"
# Lot cells (inclusive) a tunnel may use: the city canvas, the Fantastic
# Caverns town box (metro_region.json world_box, or the old map's satellite),
# and the strip of cells under the Caverns box down to the city's top row, so
# the tunnel south from the mouth never crosses a forbidden row. On the old map
# the box touched the city (rows 150..155, city from 156) and the strip is
# empty; on the metro map the warp can leave a gap (e.g. box rows 149..154).
CITY_CELLS = ug.lots_target.CITY_CELLS
CAVERNS_BOX_CELLS = next(t.cells for t in ug.lots_target.towns(include_caverns=True) if t.caverns)
CAVERNS_CELLS = (CAVERNS_BOX_CELLS[0], CAVERNS_BOX_CELLS[1], CAVERNS_BOX_CELLS[2],
                 max(CAVERNS_BOX_CELLS[3], CITY_CELLS[1] - 1))
# The caverns tunnel runs south from the mouth to this row, inside the city's
# top cell row (city frame tile y 164), then turns east to its join.
CAVERNS_BEND_Y = CITY_CELLS[1] * SIDE + 164

MOUTHS = [
    ("caverns", "sgf_cavernmouth", *CAVERNS_CELL),
    ("sequiota", "sgf_sequiotacave", 221, 211),
    ("winoka", "sgf_winokacave", 226, 222),
    ("wilson", "sgf_wilsoncave", 162, 233),
    ("albino", "sgf_albinolab", 206, 158),
]

# Scratched marks. Each is a little wrong on purpose.
PATTERNS = {
    "star": {
        (0, -3), (-1, -1), (0, -1), (1, -1),
        (-3, 0), (-2, 0), (0, 0), (2, 0), (3, 0),
        (-1, 1), (1, 1), (-2, 2), (2, 2), (0, 3), (1, 4),
    },
    "eye": {
        (-2, -2), (-1, -2), (0, -2), (1, -2), (2, -2),
        (-3, -1), (3, -1), (-3, 0), (0, 0), (3, 0),
        (-3, 1), (3, 1), (-2, 2), (-1, 2), (0, 2), (1, 2), (2, 2), (2, 3),
    },
    "hook": {
        (-1, -2), (0, -2), (1, -2), (2, -2), (-1, -1),
        (-1, 0), (1, 0), (2, 0), (-1, 1), (-1, 2), (0, 2), (1, 2), (2, 3),
    },
    "fork": {
        (-2, -2), (0, -2), (2, -2), (-2, -1), (0, -1), (2, -1),
        (0, 0), (0, 1), (0, 2), (0, 3), (-1, 3),
    },
    "spiral": {
        (-2, -2), (-1, -2), (0, -2), (1, -2), (2, -2),
        (2, -1), (2, 0), (2, 1),
        (-2, -1), (-1, -1), (0, -1), (1, -1),
        (-2, 0), (-2, 1), (-1, 1), (0, 1), (0, 0),
    },
}
MARKS = {
    "caverns": ("star", "eye", "hook", "fork"),
    "sequiota": ("eye", "spiral", "star", "hook"),
    "winoka": ("hook", "fork", "spiral", "eye"),
    "wilson": ("fork", "star", "eye", "spiral"),
    "albino": ("spiral", "hook", "fork", "star"),
}
CROOK = ((1, 0), (0, 1), (-1, 1), (1, -1))


def log(msg: str) -> None:
    print(msg, flush=True)


def allowed(wx: int, wy: int) -> bool:
    if wx < 0 or wy < 0:
        return False
    cx, cy = wx // SIDE, wy // SIDE
    lx = wx % SIDE
    in_city = CITY_CELLS[0] <= cx <= CITY_CELLS[2] and CITY_CELLS[1] <= cy <= CITY_CELLS[3]
    in_caverns = CAVERNS_CELLS[0] <= cx <= CAVERNS_CELLS[2] and CAVERNS_CELLS[1] <= cy <= CAVERNS_CELLS[3]
    if not (in_city or in_caverns):
        return False
    # Sealed wing and the lab sit at local x >= 168 in the bunker cell.
    if cx == 226 and cy == 173 and lx >= 160:
        return False
    return True


def is_deepleg(wx: int, wy: int) -> bool:
    cx, cy = wx // SIDE, wy // SIDE
    lx, ly = wx % SIDE, wy % SIDE
    if cy == 173 and 203 <= cx <= 226 and 148 <= ly <= 151:
        if cx == 226 and lx >= 170:
            return False
        return True
    if cx == 203 and 170 <= cy <= 172 and 216 <= lx <= 219:
        return True
    if cx == 203 and cy == 173 and 216 <= lx <= 219 and ly < 148:
        return True
    if cx == 203 and cy == 169 and 216 <= lx <= 219 and 24 <= ly <= 255:
        return True
    return False


def room_rect(cell: ug.Cell, name: str):
    for rname, z, rects, _objects in cell.rooms:
        if rname == name and z == -1 and rects:
            return rects[0]
    return None


def choose_down(cell: ug.Cell, rect) -> tuple[int, int] | None:
    rx, ry, rw, rh = rect
    stair_xs = set()
    for y in range(ry, min(SIDE, ry + rh)):
        for x in range(rx, min(SIDE, rx + rw)):
            names = cell.tiles_at(-1, x, y)
            if any(n.startswith("fixtures_stairs_") for n in names):
                stair_xs.add(x)
    prefer = []
    if stair_xs:
        sx0 = sorted(stair_xs)[0]
        prefer.append((sx0 + 2, ry + 4))
        prefer.append((sx0 - 2, ry + 4))
        prefer.append((sx0 + 1, ry + 5))
    for x in range(rx + 1, rx + rw - 1):
        if x in stair_xs:
            continue
        prefer.append((x, ry + 4))
        prefer.append((x, ry + 3))
    seen = set()
    for sx, sy in prefer:
        if (sx, sy) in seen:
            continue
        seen.add((sx, sy))
        if not (rx + 1 <= sx < rx + rw - 1 and ry + 1 <= sy and sy + 3 < ry + rh):
            continue
        if sx in stair_xs:
            continue
        holes = [(sx, sy + 1), (sx, sy + 2), (sx, sy + 3)]
        if any(not (0 <= hx < SIDE and 0 <= hy < SIDE) for hx, hy in holes):
            continue
        if all(leg.floor_only(cell, -1, hx, hy) for hx, hy in holes):
            return sx, sy
    return None


def cave_radius(dist: float, seed: float) -> float:
    squeeze = math.sin(dist / 17.0 + seed)
    chamber = math.sin(dist / 41.0 + seed * 0.37)
    radius = 2.35 + 0.95 * chamber + 0.35 * squeeze
    if squeeze > 0.86:
        radius = 1.15
    elif chamber > 0.92:
        radius = 4.2
    return max(1.15, min(4.4, radius))


def disk(wx: int, wy: int, radius: float, into: set) -> None:
    ir = int(math.ceil(radius))
    limit = radius * radius + 0.01
    for dy in range(-ir, ir + 1):
        for dx in range(-ir, ir + 1):
            if dx * dx + dy * dy <= limit:
                x, y = wx + dx, wy + dy
                if allowed(x, y):
                    into.add((x, y))


def wander(x0: float, y0: float, x1: float, y1: float, seed: int) -> list[tuple[float, float]]:
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    steps = max(1, int(round(length)))
    px, py = -dy / length, dx / length
    waves = max(2.0, length / 650.0)
    acc = 0.0
    raw = []
    for i in range(steps + 1):
        unit = ((i * 1103515245 + seed * 12345) & 0x7FFFFFFF) / 0x7FFFFFFF
        acc = acc * 0.86 + (unit * 2 - 1) * 0.14
        raw.append(acc)
    points = []
    for i in range(steps + 1):
        t = i / steps
        env = math.sin(math.pi * t)
        ang = 0.0 if length < 48 else env * (
            58 * math.sin(2 * math.pi * t * waves)
            + 22 * math.sin(2 * math.pi * t * waves * 2.35 + 0.7)
            + 8 * raw[i]
        )
        lx = x0 + dx * t
        ly = y0 + dy * t
        x, y = lx, ly
        for scale in (1.0, 0.7, 0.4, 0.15, 0.0):
            x = lx + px * ang * scale
            y = ly + py * ang * scale
            if allowed(int(round(x)), int(round(y))):
                break
        points.append((x, y))
    return points


def pull_off_borders(carved: set) -> int:
    """Drop a border tile that does not open into another carved tile or the leg.

    One pass exposes the next border, so this repeats. A real crossing keeps
    both sides, because each side can see the other.
    """
    dropped = 0
    for _ in range(64):
        lose = []
        for wx, wy in carved:
            lx, ly = wx % SIDE, wy % SIDE
            if lx == 255 and (wx + 1, wy) not in carved and not is_deepleg(wx + 1, wy):
                lose.append((wx, wy))
            elif lx == 0 and (wx - 1, wy) not in carved and not is_deepleg(wx - 1, wy):
                lose.append((wx, wy))
            elif ly == 255 and (wx, wy + 1) not in carved and not is_deepleg(wx, wy + 1):
                lose.append((wx, wy))
            elif ly == 0 and (wx, wy - 1) not in carved and not is_deepleg(wx, wy - 1):
                lose.append((wx, wy))
        if not lose:
            return dropped
        carved.difference_update(lose)
        dropped += len(lose)
    raise SystemExit("cave border trim did not settle")


def reaches(join: tuple[int, int], tiles: set, start: tuple[int, int]) -> bool:
    jcx, jcy = join[0] // SIDE, join[1] // SIDE
    if not tiles:
        return False
    sx, sy = min(tiles, key=lambda p: abs(p[0] - start[0]) + abs(p[1] - start[1]))
    if abs(sx - start[0]) + abs(sy - start[1]) > 12:
        return False
    seen = {(sx, sy)}
    stack = [(sx, sy)]
    while stack:
        x, y = stack.pop()
        if (x // SIDE, y // SIDE) == (jcx, jcy):
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if is_deepleg(nx, ny):
                    return True
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (nx, ny) in tiles and (nx, ny) not in seen:
                seen.add((nx, ny))
                stack.append((nx, ny))
    return False


def densify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Fill steps the sine takes that are wider than one tile.

    A two-tile diagonal jump leaves only corner contact, and a person cannot
    walk that. Every sample after this is at most one tile from the last.
    """
    if not points:
        return []
    dense = [points[0]]
    for x, y in points[1:]:
        x0, y0 = dense[-1]
        span = max(abs(x - x0), abs(y - y0))
        steps = max(1, int(math.ceil(span)))
        for s in range(1, steps + 1):
            t = s / steps
            dense.append((x0 + (x - x0) * t, y0 + (y - y0) * t))
    return dense


def bridge(tiles: set) -> int:
    """Add the orthogonal corner where two cave tiles only touch on a diagonal."""
    added = 0
    for _ in range(4):
        extra = []
        for x, y in tiles:
            for dx, dy in ((1, 1), (1, -1)):
                if (x + dx, y + dy) not in tiles:
                    continue
                corner = (x + dx, y)
                other = (x, y + dy)
                if corner in tiles or other in tiles:
                    continue
                if allowed(*corner):
                    extra.append(corner)
                elif allowed(*other):
                    extra.append(other)
        if not extra:
            break
        before = len(tiles)
        tiles.update(extra)
        added += len(tiles) - before
    return added


def raster_path(points: list[tuple[float, float]], kinds: tuple[str, ...], seed: int, into: set, marks: list) -> None:
    points = densify(points)
    lengths = [0.0]
    for i in range(1, len(points)):
        step = math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1])
        lengths.append(lengths[-1] + step)
    grotto = {}
    last = len(points) - 1
    for k, frac in enumerate((0.22, 0.41, 0.63, 0.84)):
        grotto[min(last, max(0, int(round(frac * last))))] = (kinds[k], k)
    for i, (x, y) in enumerate(points):
        cx, cy = int(round(x)), int(round(y))
        disk(cx, cy, cave_radius(lengths[i], seed), into)
        if i not in grotto:
            continue
        kind, k = grotto[i]
        x0, y0 = points[max(0, i - 1)]
        x1, y1 = points[min(last, i + 1)]
        ddx, ddy = x1 - x0, y1 - y0
        dlen = math.hypot(ddx, ddy) or 1.0
        px, py = -ddy / dlen, ddx / dlen
        sx, sy = int(round(x + px * 5)), int(round(y + py * 5))
        if allowed(sx, sy):
            disk(sx, sy, 5.6, into)
            disk(int(round(x + px * 2.5)), int(round(y + py * 2.5)), 2.2, into)
            mark = (sx, sy)
        else:
            disk(cx, cy, 6.2, into)
            mark = (cx, cy)
        ox, oy = CROOK[k % 4]
        marks.append((mark[0], mark[1], kind, ox, oy))


def apron(join: tuple[int, int], approach: tuple[int, int], into: set) -> None:
    jx, jy = join
    ax, ay = approach[0] - jx, approach[1] - jy
    if abs(ax) >= abs(ay):
        sx = 1 if ax > 0 else -1
        sy = 0
    else:
        sx = 0
        sy = 1 if ay > 0 else -1
    x, y = jx, jy
    for _ in range(16):
        x += sx
        y += sy
        if not is_deepleg(x, y):
            break
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            tx, ty = x + dx, y + dy
            if allowed(tx, ty):
                into.add((tx, ty))


def anchors_for(name: str, start: tuple[int, int]) -> list[tuple[int, int]]:
    join = JOINS[name]
    sx, sy = start
    if name == "caverns":
        # South through the caverns block (and the strip under it) before the
        # turn east. A straight line toward the quarry leaves the allowed
        # cells while still north of the city.
        return [(sx, sy), (sx, CAVERNS_BEND_Y), join]
    if join[1] < sy - 32:
        # North stair comes out facing south. Step off, then bend back north.
        return [(sx, sy), (sx + 10, sy + 18), join]
    return [(sx, sy), join]


def build() -> tuple[dict, dict, list, set]:
    stairs = {}
    carved: dict[tuple[int, int], set] = {}
    marks: list = []
    stair_tiles: set = set()
    for name, room, cx, cy in MOUTHS:
        cell = leg.load_cell(cx, cy)
        rect = room_rect(cell, room)
        if rect is None:
            raise SystemExit(f"missing {room} in {cx},{cy}")
        down = choose_down(cell, rect)
        punch = down is not None
        if down is None:
            rx, ry, rw, _rh = rect
            down = (rx + rw // 2, ry + 4)
            log(f"no clear down column for {name}; carving anyway")
        sx, sy = down
        stairs[(cx, cy)] = (sx, sy, punch, room)
        start = (cx * SIDE + sx, cy * SIDE + sy + 3)
        for i in range(4):
            stair_tiles.add((start[0], cy * SIDE + sy + i))
        for dx in range(-2, 3):
            for dy in range(0, 6):
                pad = (cx * SIDE + sx + dx, cy * SIDE + sy + dy)
                if allowed(*pad):
                    carved.setdefault(name, set()).add(pad)
        pts: list[tuple[float, float]] = []
        chain = anchors_for(name, start)
        for seg, (a, b) in enumerate(zip(chain, chain[1:])):
            part = wander(a[0], a[1], b[0], b[1], seed=100 + seg * 17 + cx * 3 + cy)
            if pts:
                part = part[1:]
            pts.extend(part)
        link: set = set()
        raster_path(pts, MARKS[name], seed=cx * 13 + cy, into=link, marks=marks)
        apron(JOINS[name], (int(pts[-2][0]), int(pts[-2][1])), link)
        # The pad is part of this link, or the stair would sit off the cave.
        link |= carved[name]
        bridge(link)
        dropped = pull_off_borders(link)
        bridge(link)
        if not reaches(JOINS[name], link, start):
            raise SystemExit(f"{name} does not reach the quarry leg ({len(link)} tiles, trimmed {dropped})")
        carved[name] = link
        cells = {(x // SIDE, y // SIDE) for x, y in link}
        log(f"{name}: {len(link)} tiles, {len(cells)} cells, trimmed {dropped}, stair local {sx},{sy}")
    return carved, stairs, marks, stair_tiles


def merge_cells(carved: dict) -> dict[tuple[int, int], set]:
    by: dict[tuple[int, int], set] = {}
    for tiles in carved.values():
        for wx, wy in tiles:
            by.setdefault((wx // SIDE, wy // SIDE), set()).add((wx % SIDE, wy % SIDE))
    return by


def runs(tiles: set) -> list[tuple[int, int, int, int]]:
    by_y: dict[int, list[int]] = {}
    for x, y in tiles:
        by_y.setdefault(y, []).append(x)
    rects = []
    for y, xs in by_y.items():
        xs = sorted(set(xs))
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            rects.append((start, y, prev - start + 1, 1))
            start = prev = x
        rects.append((start, y, prev - start + 1, 1))
    return rects


def walkable(cell: ug.Cell, x: int, y: int) -> bool:
    names = cell.tiles_at(Z, x, y)
    return any(n.startswith(("floors_", "carpentry_02_", "blends_", "fixtures_stairs_")) for n in names)


def restamp(cell: ug.Cell, x: int, y: int) -> bool:
    square = cell.squares.get((Z, x, y))
    if not square:
        return False
    idx = cell.intern(ug.FLOOR_B)
    for i, tile_i in enumerate(square[1]):
        if cell.names[tile_i].startswith(("floors_", "carpentry_02_", "blends_")):
            square[1][i] = idx
            return True
    return False


def apply_marks(cell: ug.Cell, cx: int, cy: int, fresh: set, marks: list, stair_tiles: set) -> tuple[int, int]:
    stamped = 0
    lights = 0
    for wx, wy, kind, ox, oy in marks:
        n = 0
        for dx, dy in PATTERNS[kind]:
            x, y = wx + dx + ox, wy + dy + oy
            if (x, y) in stair_tiles:
                continue
            if x // SIDE != cx or y // SIDE != cy:
                continue
            lx, ly = x % SIDE, y % SIDE
            if (lx, ly) not in fresh:
                continue
            if restamp(cell, lx, ly):
                n += 1
        stamped += n
        if n < 5 or wx // SIDE != cx or wy // SIDE != cy:
            continue
        lx, ly = wx % SIDE, wy % SIDE
        if (lx, ly) in fresh and (wx, wy) not in stair_tiles:
            cell.append_tile(Z, lx, ly, ug.LIGHT)
            lights += 1
    return stamped, lights


def wall_edges(cx: int, cy: int, new_floors: set, existing_open: set, carved_world: set) -> set:
    edges = set()

    def open_at(wx: int, wy: int) -> bool:
        if (wx, wy) in carved_world or is_deepleg(wx, wy):
            return True
        if wx // SIDE == cx and wy // SIDE == cy:
            return (wx % SIDE, wy % SIDE) in existing_open
        return False

    for lx, ly in new_floors:
        wx, wy = cx * SIDE + lx, cy * SIDE + ly
        if lx > 0 and not open_at(wx - 1, wy):
            edges.add((Z, lx, ly, "W"))
        if ly > 0 and not open_at(wx, wy - 1):
            edges.add((Z, lx, ly, "N"))
        if lx + 1 < SIDE and not open_at(wx + 1, wy):
            # East wall sits on the empty square. Leave an existing square alone.
            if (lx + 1, ly) not in existing_open:
                edges.add((Z, lx + 1, ly, "W"))
        if ly + 1 < SIDE and not open_at(wx, wy + 1):
            if (lx, ly + 1) not in existing_open:
                edges.add((Z, lx, ly + 1, "N"))
    return edges


def paint_cell(cx: int, cy: int, local: set, stairs: dict, marks: list, stair_tiles: set, carved_world: set) -> None:
    cell = leg.load_cell(cx, cy)
    if leg.has_room(cell, ROOM):
        log(f"skip {cx},{cy}")
        return
    fresh = set()
    existing_open = {(x, y) for (z, x, y) in cell.squares if z == Z and walkable(cell, x, y)}
    cell.ensure_z(Z)
    for lx, ly in sorted(local):
        if (Z, lx, ly) in cell.squares:
            continue
        cell.set_floor(Z, lx, ly, ug.FLOOR_W)
        fresh.add((lx, ly))
    if not fresh:
        log(f"{cx},{cy} already open, no new floor")
        return
    if len(fresh) > 8000:
        raise SystemExit(f"cell {cx},{cy} cave is {len(fresh)} tiles, refusing")
    apply_marks(cell, cx, cy, fresh, marks, stair_tiles)
    leg.place_edges(cell, wall_edges(cx, cy, fresh, existing_open, carved_world))
    plan = stairs.get((cx, cy))
    if plan is not None:
        sx, sy, punch, _room = plan
        holes = [(sx, sy + 1), (sx, sy + 2), (sx, sy + 3)]
        if punch and all(leg.floor_only(cell, -1, hx, hy) for hx, hy in holes):
            for hx, hy in holes:
                leg.punch(cell, -1, hx, hy)
            for hx, hy in ((sx, sy), *holes):
                if (Z, hx, hy) not in cell.squares:
                    cell.set_floor(Z, hx, hy, ug.FLOOR_W)
                    fresh.add((hx, hy))
            leg.lay_stair(cell, Z, sx, sy, "N")
            log(f"down stair {cx},{cy} local {sx},{sy}")
        else:
            log(f"down stair skipped at {cx},{cy}")
    rects = runs(fresh)
    index = len(cell.rooms)
    # Same name, several rooms, if one room's rect list would get huge.
    step = 80
    indices = []
    for start in range(0, len(rects), step):
        chunk = rects[start:start + step]
        indices.append(len(cell.rooms))
        cell.rooms.append((ROOM, Z, chunk, []))
    cell.buildings.append(indices)
    if index != indices[0]:
        raise SystemExit("room index drifted")
    leg.install_cell(cell, cx, cy, NEEDLE)


def verify(chunk_mtime: float | None, chunk_size: int | None) -> None:
    checks = [
        (226, 173, (b"sgf_caveleg\n", b"sgf_cheesebunker\n", b"sgf_sealed\n", b"sgf_deepleg\n")),
        (203, 169, (b"sgf_caveleg\n", b"sgf_quarryshaft\n", b"sgf_deepleg\n")),
        (203, 173, (b"sgf_caveleg\n", b"sgf_deepleg\n")),
        (*CAVERNS_CELL, (b"sgf_caveleg\n", b"sgf_cavernmouth\n")),
        (221, 211, (b"sgf_caveleg\n", b"sgf_sequiotacave\n")),
        (226, 222, (b"sgf_caveleg\n", b"sgf_winokacave\n")),
        (162, 233, (b"sgf_caveleg\n", b"sgf_wilsoncave\n")),
        (206, 158, (b"sgf_caveleg\n", b"sgf_albinolab\n")),
        (206, 173, (b"sgf_caveleg\n", b"sgf_deepleg\n")),
        (221, 173, (b"sgf_caveleg\n", b"sgf_deepleg\n")),
    ]
    for cx, cy, needles in checks:
        header = (ug.LOTS / f"{cx}_{cy}.lotheader").read_bytes()
        missing = [n for n in needles if n not in header]
        if missing:
            raise SystemExit(f"{cx},{cy} missing {missing}")
        log(f"header {cx},{cy} {len(header)} bytes")
    bunker_chunk = ug.LOTS / "chunkdata_226_173.bin"
    if bunker_chunk.exists():
        raise SystemExit("chunkdata_226_173.bin appeared")
    cavern_chunk = ug.LOTS / CAVERNS_CHUNK
    if chunk_mtime is None:
        if cavern_chunk.exists():
            raise SystemExit(f"{CAVERNS_CHUNK} appeared")
    else:
        stat = cavern_chunk.stat()
        if stat.st_mtime != chunk_mtime or stat.st_size != chunk_size:
            raise SystemExit(f"{CAVERNS_CHUNK} was replaced")
    log("chunkdata left as it was")


def main() -> int:
    if ug.pz_running():
        log("ProjectZomboid64 is running; leaving the lots alone")
        return 3
    assert is_deepleg(*JOINS["albino"])
    assert is_deepleg(*JOINS["sequiota"])
    assert is_deepleg(*JOINS["winoka"])
    assert is_deepleg(*JOINS["wilson"])
    assert is_deepleg(*JOINS["caverns"])
    assert not is_deepleg(58048, 44420)
    assert not allowed(57856 + 168, 44288 + 149)
    started = time.time()
    carved, stairs, marks, stair_tiles = build()
    by_cell = merge_cells(carved)
    missing = []
    for cx, cy in by_cell:
        if not (ug.LOTS / f"{cx}_{cy}.lotheader").exists():
            missing.append((cx, cy))
    if missing:
        raise SystemExit(f"path left the lots: {missing[:16]}")
    carved_world = {tile for tiles in carved.values() for tile in tiles}
    cells = sorted(by_cell)
    n = len(cells)
    seconds = n * 0.5
    eta = datetime.now() + timedelta(seconds=seconds)
    log(f"{n} cells, about {seconds / 60:.1f} min, around {eta:%H:%M}")
    chunk = ug.LOTS / CAVERNS_CHUNK
    chunk_mtime = chunk.stat().st_mtime if chunk.exists() else None
    chunk_size = chunk.stat().st_size if chunk.exists() else None
    compile_started = time.time()
    for i, (cx, cy) in enumerate(cells, 1):
        paint_cell(cx, cy, by_cell[(cx, cy)], stairs, marks, stair_tiles, carved_world)
        if i == 1 or i % 15 == 0 or i == n:
            elapsed = time.time() - compile_started
            left = elapsed / i * (n - i)
            when = datetime.now() + timedelta(seconds=left)
            log(f"{i}/{n} about {left / 60:.1f} min left, around {when:%H:%M}")
    verify(chunk_mtime, chunk_size)
    log(f"ALL_CAVE_LINKS {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
