"""A whole map as cell sources for `knoxlots compile`: ground, edge blends, buildings, tables.

    python tools/map_source.py <map folder> <out folder> [--seed N] [--worlded-seams]

The map folder is what KnoxMap writes: <name>.bmp, <name>_veg.bmp, <name>.pzw, buildings/*.tbx
and <name>_ZombieSpawnMap.bmp. For every 256-tile cell this makes the terrain tiles (Rules.txt,
Blends.txt), puts the buildings on them, and writes the room and building tables of the header.

How buildings go onto the ground (see merge_stack): a square with a room has the building's
tiles and none of the ground's; any other square keeps its ground and gets the building's tiles
on top (an outer wall stands on grass).
"""
from __future__ import annotations

import os
import re
import shutil
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import knoxlog  # noqa: E402
import knoxstop  # noqa: E402
from knoxbuild import bitmaps  # noqa: E402
from knoxbuild.blends import blend_layers, load_blends  # noqa: E402
from knoxbuild.buildheader import cell_tables, placed_rooms  # noqa: E402
from knoxbuild.buildtiles import compose_lots, parse_tbx, parse_tbx_rooms, tile_name  # noqa: E402
from knoxbuild.kcell import SIDE, cell_source  # noqa: E402
from knoxbuild.rules import load_rules  # noqa: E402
from knoxbuild.terrain import Palette, ground_layers, stack_order  # noqa: E402
from tools.terrain_source import ORIGIN_X, project_origin, rules_path  # noqa: E402


def _read_text(path: str) -> str:
    """A text file's contents, with the file closed (see tools/building_stats._read)."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_lots(project: str):
    """[(name, tx, ty, base level, width, height)] in project order, with world tile positions."""
    name = os.path.basename(os.path.normpath(project))
    lots, cell = [], None
    for line in _read_text(os.path.join(project, f"{name}.pzw")).splitlines():
        m = re.match(r'\s*<cell x="(\d+)" y="(\d+)"', line)
        if m:
            cell = (int(m[1]), int(m[2]))
        m = re.search(r'<lot x="(\d+)" y="(\d+)" level="(-?\d+)" width="(\d+)" height="(\d+)" '
                      r'map="buildings/([^"]+)\.tbx"', line)
        if m and cell:
            lots.append((m[6], cell[0] * 300 + int(m[1]), cell[1] * 300 + int(m[2]), int(m[3]),
                         int(m[4]), int(m[5])))
    return lots


def merge_stack(ground: list[str], building: list[str], has_room: bool) -> list[str]:
    """One square's tiles from its ground and its building's."""
    return building if has_room else ground + building


def _free_gb() -> float:
    from tools.compile_map import _free_memory_gb
    return _free_memory_gb() or 8.0      # unknown: assume enough for a few


# A row worker peaked near 600 MB on a 418-cell town (West_Union, 196 lots in its widest row).
GB_PER_ROW_WORKER = 1


MARGIN = 8     # tiles a building's output can reach past the lot the project gives it


def _row(project: str, out: str, cy: int, band: list[tuple], placed, seed: int, seams: bool,
         size: tuple[int, int], cols: tuple[int, int] | None = None) -> int:
    """Write the cell sources of one row of cells. `band` holds the lots that reach the row,
    (name, tx, ty, base level), in project order: a square's tiles depend only on the lots
    covering it, so these are all the row needs. `cols`, [x0, x1) in lot cells, writes only
    those cells of the row (a block: make_map_source's cell_cols)."""
    name = os.path.basename(os.path.normpath(project))
    land_path = os.path.join(project, f"{name}.bmp")
    veg_path = os.path.join(project, f"{name}_veg.bmp")
    w, h = size
    origin = project_origin(project)
    ox, oy = origin
    rules_file = rules_path()
    rules = load_rules(rules_file)
    blends = load_blends(os.path.join(os.path.dirname(rules_file), "Blends.txt"))
    parsed = [(parse_tbx(_read_text(os.path.join(project, "buildings", f"{t}.tbx"))),
               tx, ty, lv) for t, tx, ty, lv in band]
    world = compose_lots(parsed)
    room_squares = set()
    for b, tx, ty, base in parsed:
        for z, floor in enumerate(b.floors):
            for y, row in enumerate(floor.rooms):
                for x, v in enumerate(row):
                    if v > 0:
                        room_squares.add((tx + x, ty + y, base + z))
    del parsed
    pal = Palette()
    written = 0
    wy0 = cy * SIDE - oy
    y_lo, y_hi = max(wy0 - 1, 0), min(wy0 + SIDE + 1, h)
    cxs = range(ox // SIDE, (ox + w - 1) // SIDE + 1)
    if cols is not None:
        cxs = [cx for cx in cxs if cols[0] <= cx < cols[1]]
    # Only the columns these cells read (a block's twelve of the metro's 181:
    # the whole width was 36 MB a bitmap a row), at strip column sx0.
    sx0 = max(min((cx * SIDE - ox - 1 for cx in cxs), default=0), 0)
    sx1 = min(max((cx * SIDE - ox + SIDE + 1 for cx in cxs), default=0), w)
    if cols is None or sx1 <= sx0:
        sx0 = 0
        land_strip = bitmaps.read_rgb_rows(land_path, y_lo, y_hi, w)
        veg_strip = bitmaps.read_rgb_rows(veg_path, y_lo, y_hi, w)
    else:
        land_strip = bitmaps.read_window(land_path, sx0, y_lo, sx1, y_hi)
        veg_strip = bitmaps.read_window(veg_path, sx0, y_lo, sx1, y_hi)
    for cx in cxs:
        wx0 = cx * SIDE - ox
        win = SIDE + 2
        lw = np.zeros((win, win, 3), np.uint8)
        vg = np.zeros((win, win, 3), np.uint8)
        inside = np.zeros((win, win), bool)
        x_lo, x_hi = max(wx0 - 1, 0), min(wx0 + SIDE + 1, w)
        if x_lo < x_hi and y_lo < y_hi:
            sx, sy = x_lo - (wx0 - 1), y_lo - (wy0 - 1)
            rows, cols = slice(sy, sy + y_hi - y_lo), slice(sx, sx + x_hi - x_lo)
            lw[rows, cols] = land_strip[:, x_lo - sx0:x_hi - sx0]
            vg[rows, cols] = veg_strip[:, x_lo - sx0:x_hi - sx0]
            inside[rows, cols] = True
        layers = ground_layers(lw, vg, rules, pal, seed, x0=wx0 - 1, y0=wy0 - 1)
        layers = {k: np.where(inside, v, 0) for k, v in layers.items()}
        if "0_Floor" in layers:
            layers.update(blend_layers(layers["0_Floor"], rules, blends, pal, seed,
                                       x0=wx0 - 1, y0=wy0 - 1, seam=300 if seams else None))
        layers = {k: v[1:-1, 1:-1] for k, v in layers.items()}
        inside = inside[1:-1, 1:-1]
        order = stack_order(layers)

        # the stacks of the cell: level 0 is ground and buildings, above and below it
        # (basements) buildings only
        stacks: dict[tuple[int, int, int], list[str]] = {}
        for yy in range(SIDE):
            for xx in range(SIDE):
                wx, wy = wx0 + xx, wy0 + yy
                g = []
                bt = world.get((wx, wy, 0), [])
                if inside[yy, xx]:
                    # a fence clears the ground's furniture (a garden bed under it); walls do not
                    fenced = any(t.startswith("fencing_") for t in bt)
                    g = [tile_name(pal.names[layers[k][yy, xx]]) for k in order
                         if layers[k][yy, xx] and not (fenced and k == "0_Furniture")]
                st = merge_stack(g, bt, (wx, wy, 0) in room_squares)
                if st:
                    stacks[(xx, yy, 0)] = st
        for (wx, wy, z), bt in world.items():
            if z != 0 and wx0 <= wx < wx0 + SIDE and wy0 <= wy < wy0 + SIDE:
                stacks[(wx - wx0, wy - wy0, z)] = bt
        # A building's rooms are listed in the cell of its north-west corner,
        # which need not hold a square of its basement: the cell's levels
        # cover what its room table names as well as its squares.
        rooms, buildings = cell_tables(cx, cy, placed, origin)
        levels_used = [z for _, _, z in stacks] + [r["z"] for r in rooms]
        min_z = min(min(levels_used, default=0), 0)
        nlev = max(levels_used, default=0) + 1 - min_z
        depth = max((len(st) for st in stacks.values()), default=1)
        names: list[str] = []
        index: dict[str, int] = {}
        arrays = [[np.zeros((SIDE, SIDE), np.int64) for _ in range(depth)] for _ in range(nlev)]
        for (xx, yy, z), st in stacks.items():
            for k, t in enumerate(st):
                i = index.get(t)
                if i is None:
                    i = index[t] = len(names) + 1
                    names.append(t)
                arrays[z - min_z][k][yy, xx] = i
        room_tuples = [(r["name"], r["z"], [tuple(x) for x in r["rects"]], []) for r in rooms]
        data = cell_source(cx, cy, names, arrays, min_z=min_z, rooms=room_tuples,
                           buildings=buildings)
        with open(os.path.join(out, f"cell_{cx}_{cy}.kcell"), "wb") as f:
            f.write(data)
        written += 1
    return written


# Below this many buildings the pool costs more to start than it saves.
PARALLEL_READ_FROM = 300


def _read_rooms(project: str, names: list[str]) -> list:
    """The room tables' view of each building (knoxbuild.buildtiles.parse_tbx_rooms),
    each floor's room numbers as one small array. As lists of lists, the rooms of a
    232,000-building map held about 10 GB until the room tables were made."""
    out = []
    for n in names:
        with open(os.path.join(project, "buildings", f"{n}.tbx"), encoding="utf-8") as f:
            b = parse_tbx_rooms(f.read())
        for floor in b.floors:
            floor.rooms = np.asarray(floor.rooms, dtype=np.int32).reshape(b.height, b.width)
        out.append(b)
    return out


def _gather(pool, pending: dict, should_stop, take) -> None:
    """knoxstop.gather for the compile. What a worker it ends leaves half
    done is not kept: a row is only marked finished once its worker has
    returned."""
    knoxstop.gather(pool, pending, should_stop, take, "the compile")


# Buildings read per job: small, so a stop or the last few jobs wait seconds.
READ_BATCH = 500


def read_buildings(project: str, names: list[str], workers: int | None = None, should_stop=None) -> list:
    """Every building the lots name, in order, parsed for the room tables - across
    processes once there are enough of them, since reading is where a big map
    spent minutes before a single cell was built."""
    from concurrent import futures
    from concurrent.futures.process import BrokenProcessPool
    # Prefer an explicit worker cap (compile_workers). Falling back to
    # cpu_count() OOMs maps with ~200k buildings (each reader holds a slice).
    if workers is None:
        workers = max(1, min(4, int(_free_gb() // 4) or 1))
    if len(names) < PARALLEL_READ_FROM or workers < 2:
        return _read_rooms(project, names)
    size = max(50, min(READ_BATCH, len(names) // (workers * 4)))
    parts: dict = {}
    pool = futures.ProcessPoolExecutor(max_workers=workers)
    pending = {pool.submit(_read_rooms, project, names[s:s + size]): s
               for s in range(0, len(names), size)}
    try:
        _gather(pool, pending, should_stop,
                lambda fut, s: parts.__setitem__(s, fut.result()))
    except BrokenProcessPool as exc:
        # Same as the rows: a worker that dies in native code must not decide
        # whether the map is compiled at all.
        knoxlog.log.warning("map source: a reader crashed, reading serially: %s",
                            exc, exc_info=True)
        pool.shutdown(wait=False, cancel_futures=True)
        parts.clear()
        return _read_rooms(project, names)
    # in order: the result is the lots' order
    return [b for s in sorted(parts) for b in parts[s]]


def _row_done(out: str, cy: int) -> str:
    return os.path.join(out, f"row_{cy}.done")


def _block_lots(project: str, lots: list, cell_rows: tuple[int, int],
                cell_cols: tuple[int, int], origin: tuple[int, int], size: tuple[int, int],
                workers, should_stop):
    """The lots a block of cells needs, read, and its room tables: (lots, parsed, placed).

    The lots that reach the block, one cell and MARGIN past it on every side, as a band
    takes them across its rows. A building group (lots whose rooms touch, buildheader.
    placed_rooms) is listed in the cell of its north-west corner, so a group the block
    lists that runs to the edge of what was read may go on into lots that were not: then
    the window grows a cell on that side and the tables are made again, until every group
    the block lists is whole."""
    w, h = size
    x0, x1 = cell_cols
    y0, y1 = cell_rows
    side = {"w": x0 * SIDE - origin[0] - MARGIN - SIDE, "e": x1 * SIDE - origin[0] + MARGIN + SIDE,
            "n": y0 * SIDE - origin[1] - MARGIN - SIDE, "s": y1 * SIDE - origin[1] + MARGIN + SIDE}
    bx0, by0 = x0 * SIDE - origin[0], y0 * SIDE - origin[1]
    bx1, by1 = x1 * SIDE - origin[0], y1 * SIDE - origin[1]
    names = [t for t, *_ in lots]
    cache: dict = {}
    while True:
        mine = [i for i, lot in enumerate(lots)
                if lot[1] < side["e"] and lot[1] + lot[4] > side["w"]
                and lot[2] < side["s"] and lot[2] + lot[5] > side["n"]]
        need = [i for i in mine if i not in cache]
        for i, b in zip(need, read_buildings(project, [names[i] for i in need], workers,
                                             should_stop)):
            cache[i] = b
        sub = [lots[i] for i in mine]
        parsed = [(cache[i], lot[1], lot[2], lot[3]) for i, lot in zip(mine, sub)]
        placed = placed_rooms([p for p in parsed if p[0].floors])
        grow = set()
        for tx, ty, entries in placed:
            if not entries:
                continue
            nx = min(tx, min(r[0] for e in entries for r in e["rects"]))
            ny = min(ty, min(r[1] for e in entries for r in e["rects"]))
            if not (bx0 <= nx < bx1 and by0 <= ny < by1):
                continue
            for e in entries:
                for rx, ry, rw, rh in e["rects"]:
                    if rx <= side["w"] + 1:
                        grow.add("w")
                    if rx + rw >= side["e"] - 1:
                        grow.add("e")
                    if ry <= side["n"] + 1:
                        grow.add("n")
                    if ry + rh >= side["s"] - 1:
                        grow.add("s")
        # Past the map's edge there is nothing more to read.
        grow = {g for g in grow if (g == "w" and side["w"] > -SIDE)
                or (g == "e" and side["e"] < w + SIDE)
                or (g == "n" and side["n"] > -SIDE) or (g == "s" and side["s"] < h + SIDE)}
        if not grow:
            break
        print(f"block cells {x0}:{x1} x {y0}:{y1}: a building group runs past the lots read; "
              f"reading a cell further {''.join(sorted(grow))}", flush=True)
        for g in grow:
            side[g] += SIDE if g in "es" else -SIDE
    print(f"block cells {x0}:{x1} x {y0}:{y1} buildings {len(sub)}", flush=True)
    return sub, parsed, placed


def make_map_source(project: str, out: str, seed: int = 1, seams: bool = False,
                    workers: int | None = None, should_stop=None, on_row=None, on_start=None,
                    resume: bool = False,
                    cell_rows: tuple[int, int] | None = None,
                    cell_cols: tuple[int, int] | None = None) -> int:
    """Write the cell sources of a map into `out`, one process per row of cells.

    Each finished row is marked in `out`. With `resume`, the rows a stopped or
    failed run already finished are kept rather than made again - and when that
    is all of them, the buildings are not even read. The caller decides whether
    what is in `out` is still from the same map (compile_map.compile_rust).

    `cell_rows` is a half-open range of lot-cell rows, [y0, y1). Only buildings
    that can reach those rows are read. A city that will not fit in memory is
    compiled a few rows at a time. A building that merely touches another
    across the cut is not joined into one building group with it.

    `cell_cols` with `cell_rows` is a block of cells, [x0, x1) x [y0, y1): only its cells
    are written, from the lots that reach it, with its room tables made whole
    (_block_lots), so each cell comes out as a compile of the whole map makes it."""
    from concurrent import futures
    from concurrent.futures.process import BrokenProcessPool
    name = os.path.basename(os.path.normpath(project))
    head = bitmaps._bmp_header(os.path.join(project, f"{name}.bmp"))
    w, h = head[0], head[1]
    origin = project_origin(project)
    cys = list(range(origin[1] // SIDE, (origin[1] + h - 1) // SIDE + 1))
    if cell_rows is not None:
        y0, y1 = cell_rows
        cys = [cy for cy in cys if y0 <= cy < y1]
    rows = len(cys)
    os.makedirs(out, exist_ok=True)
    done = [cy for cy in cys if resume and os.path.exists(_row_done(out, cy))]
    todo = [cy for cy in cys if cy not in done]

    written = 0
    if todo and cell_cols is not None:
        if cell_rows is None:
            raise ValueError("cell_cols needs cell_rows: a block is both")
        lots, parsed, placed = _block_lots(project, read_lots(project), cell_rows, cell_cols,
                                           origin, (w, h), workers, should_stop)
        reach = [(b.width, b.height) for b, *_ in parsed]
        del parsed
    elif todo:
        lots = read_lots(project)
        if cell_rows is not None:
            y0, y1 = cell_rows
            # One cell past the band so a building that overlaps the edge
            # squares is still in the room tables.
            lo = y0 * SIDE - origin[1] - MARGIN - SIDE
            hi = y1 * SIDE - origin[1] + MARGIN + SIDE
            lots = [lot for lot in lots if lot[2] < hi and lot[2] + lot[5] > lo]
            print(f"band rows {y0}:{y1} buildings {len(lots)}", flush=True)
        # Room tables need every building in this pass at once (they touch, and
        # a later lot takes squares). Only the rooms are kept; the parsed
        # buildings go.
        parsed = [(b, tx, ty, lv) for b, (_t, tx, ty, lv, _w, _h) in zip(
            read_buildings(project, [t for t, *_ in lots], workers, should_stop), lots)]
        kept = [(t, (b, tx, ty, lv)) for (t, *_), (b, tx, ty, lv) in zip(lots, parsed) if b.floors]
        placed = placed_rooms([lot for _t, lot in kept])
        reach = [(b.width, b.height) for b, *_ in parsed]
        del parsed, kept

    if todo:
        if on_start:
            on_start()
        bands = {}
        if cell_cols is not None:
            # a block: and across, the lots that reach its columns
            xlo = cell_cols[0] * SIDE - origin[0] - MARGIN
            xhi = cell_cols[1] * SIDE - origin[0] + MARGIN
        for cy in todo:
            lo = cy * SIDE - origin[1] - MARGIN
            hi = cy * SIDE - origin[1] + SIDE + MARGIN
            bands[cy] = [(t, tx, ty, lv) for (t, tx, ty, lv, _w, _h), (bw, bh) in zip(lots, reach)
                         if ty - MARGIN < hi and ty + bh + MARGIN > lo
                         and (cell_cols is None or (tx - MARGIN < xhi and tx + bw + MARGIN > xlo))]

        def finished(cy: int, n: int) -> None:
            with open(_row_done(out, cy), "w", encoding="utf-8"):
                pass
            if on_row:
                on_row(len(done) + n, rows)

        if workers is None:
            workers = max(1, min(os.cpu_count() or 1, int(_free_gb() // GB_PER_ROW_WORKER) or 1))
        if workers == 1:
            import time
            t0 = time.time()
            for n, cy in enumerate(todo, 1):
                if should_stop and should_stop():
                    raise knoxstop.Stopped("the compile")
                t_row = time.time()
                got = _row(project, out, cy, bands[cy], placed, seed, seams, (w, h), cell_cols)
                written += got
                finished(cy, n)
                secs = time.time() - t0
                print(f"{time.strftime('%H:%M:%S')} progress map source: row {cy} ({n} of "
                      f"{len(todo)}), {got} cells, {len(bands[cy])} lots in "
                      f"{time.time() - t_row:.0f}s; {written / max(secs, 1e-6):.2f} cells/s, "
                      f"~{(len(todo) - n) * secs / n:.0f}s left", flush=True)
        else:
            pool = futures.ProcessPoolExecutor(max_workers=workers)
            jobs = {pool.submit(_row, project, out, cy, bands[cy], placed, seed, seams, (w, h),
                                cell_cols): cy
                    for cy in todo}

            def take(fut, cy: int) -> None:
                nonlocal written
                written += fut.result()
                finished(cy, len(todo) - len(jobs))

            try:
                _gather(pool, jobs, should_stop, take)
            except BrokenProcessPool as exc:
                # A worker died in native code - an access violation is
                # 0xC0000005 on Windows - and took the pool with it. The rows it
                # had not returned are made again one at a time, which is slower
                # and still finishes; dying here lost the whole compile.
                knoxlog.log.warning(
                    "map source: a worker crashed, finishing the rest serially: %s",
                    exc, exc_info=True)
                pool.shutdown(wait=False, cancel_futures=True)
                for n, cy in enumerate(
                        [c for c in todo if not os.path.exists(_row_done(out, c))], 1):
                    if should_stop and should_stop():
                        raise knoxstop.Stopped("the compile")
                    written += _row(project, out, cy, bands[cy], placed, seed, seams, (w, h),
                                    cell_cols)
                    finished(cy, n)
    name = os.path.basename(os.path.normpath(project))
    spawn = f"{name}_ZombieSpawnMap.bmp"
    lines = ["format = knoxlots-source 1", f"origin_x = {origin[0]}",
             f"origin_y = {origin[1]}"]
    src_spawn = os.path.join(project, spawn)
    dest_spawn = os.path.join(out, "spawn.bmp")
    if os.path.exists(src_spawn):
        if not os.path.exists(dest_spawn):
            try:
                os.link(src_spawn, dest_spawn)
            except OSError:
                shutil.copy2(src_spawn, dest_spawn)
        lines.append("spawn_map = spawn.bmp")
    with open(os.path.join(out, "source.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return written


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 1
    if "--seed" in argv:
        args.remove(argv[argv.index("--seed") + 1])
    if len(args) != 2:
        print(__doc__)
        return 2
    n = make_map_source(args[0], args[1], seed, seams="--worlded-seams" in argv)
    print(f"{n} cell sources written to {args[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
