"""Sealed wing under the cheese bunker, and the z=-3 leg to the Doling quarry.

Does not call add_underground.main. One cell at a time. Chunkdata is not
replaced. Stops at the first cell that will not compile. A new world is
required. Refuses to write lots while Project Zomboid is running.

The other mouths (Caverns, Sequiota, Winoka, Wilson's Creek, Albino Farm)
get a local stair and a room. The long links from those mouths are not
this leg.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_underground as ug  # noqa: E402

SIDE = 256
FLOOR = ug.FLOOR_B
ORIGIN_CELL = (226, 173)
# North bank of the Doling pit, post-shift. Cell 203,169.
SHAFT_WORLD = (52190, 43290)
# Fantastic Caverns' mouth: world 45568,39168 (cell 178,153) on the old stitched
# map, whose Caverns sheet had its own projection. On the metro map it is the
# same real place, through the warp (tools/lots_target.py from_old_caverns).
CAVERNS_MOUTH_OLD = (45568, 39168)
CAVERNS_MOUTH = ug.lots_target.from_old_caverns(*CAVERNS_MOUTH_OLD)
SPUR_X = 216
SPUR_W = 4
EW_Y = 148
EW_H = 4


def log(msg: str) -> None:
    print(msg, flush=True)


def has_room(cell: ug.Cell, name: str) -> bool:
    return any(room[0] == name for room in cell.rooms)


def floor_only(cell: ug.Cell, z: int, x: int, y: int) -> bool:
    square = cell.squares.get((z, x, y))
    if not square:
        return False
    names = [cell.names[i] for i in square[1]]
    return names and all(n.startswith(("floors_", "carpentry_02_", "blends_")) for n in names)


def punch(cell: ug.Cell, z: int, x: int, y: int) -> None:
    square = cell.squares.get((z, x, y))
    if not square:
        return
    kept = [i for i in square[1] if not cell.names[i].startswith(ug.HOLE_PREFIXES)]
    if kept:
        raise SystemExit(f"refusing to punch a furnished square {z},{x},{y}")
    del cell.squares[(z, x, y)]


def lay_floor(cell: ug.Cell, z: int, rect: tuple[int, int, int, int]) -> None:
    x, y, w, h = rect
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            if not (0 <= xx < SIDE and 0 <= yy < SIDE):
                continue
            if (z, xx, yy) not in cell.squares:
                cell.set_floor(z, xx, yy, FLOOR)


def lay_stair(cell: ug.Cell, z: int, x: int, y: int, facing: str) -> None:
    if facing == "N":
        spots = [(x, y + 1 + i) for i in range(3)]
    else:
        spots = [(x + 1 + i, y) for i in range(3)]
    for i, (tx, ty) in enumerate(spots):
        cell.append_tile(z, tx, ty, ug.STAIR[facing][i])


def edges_of(z: int, rect: tuple[int, int, int, int], open_sides: set[str]) -> set:
    x, y, w, h = rect
    edges = set()
    if "W" not in open_sides:
        for yy in range(y, y + h):
            edges.add((z, x, yy, "W"))
    if "E" not in open_sides and x + w < SIDE:
        for yy in range(y, y + h):
            edges.add((z, x + w, yy, "W"))
    if "N" not in open_sides:
        for xx in range(x, x + w):
            edges.add((z, xx, y, "N"))
    if "S" not in open_sides and y + h < SIDE:
        for xx in range(x, x + w):
            edges.add((z, xx, y + h, "N"))
    return edges


def place_edges(cell: ug.Cell, edges: set) -> None:
    by: dict[tuple[int, int, int], set[str]] = {}
    for z, x, y, direction in edges:
        if not (0 <= x < SIDE and 0 <= y < SIDE):
            continue
        by.setdefault((z, x, y), set()).add(direction)
    for (z, x, y), dirs in by.items():
        north, west = "N" in dirs, "W" in dirs
        if north and west:
            cell.append_tile(z, x, y, ug.WALL["NW"])
        elif north:
            cell.append_tile(z, x, y, ug.WALL["N"])
        elif west:
            cell.append_tile(z, x, y, ug.WALL["W"])


def add_rooms(cell: ug.Cell, rooms: list[tuple]) -> None:
    start = len(cell.rooms)
    for name, z, rect in rooms:
        cell.rooms.append((name, z, [tuple(rect)], []))
    cell.buildings.append(list(range(start, len(cell.rooms))))


def find_bunker_stair(cell: ug.Cell) -> tuple[int, list[tuple[int, int]]]:
    # Arms room, local tiles. South of it is still inside the hidden floor.
    ax, ay, aw, ah = 188, 123, 18, 14
    for x in range(ax + 4, ax + aw - 4):
        holes = [(x, ay + ah - 4 + i) for i in range(3)]
        if all(floor_only(cell, -2, hx, hy) for hx, hy in holes):
            return x, holes
    raise SystemExit("no clear stair column in the arms room")


def paint_wing(cell: ug.Cell) -> None:
    if has_room(cell, "sgf_sealed"):
        log("sealed wing already in this cell")
        return
    stair_x, holes = find_bunker_stair(cell)
    for hx, hy in holes:
        punch(cell, -2, hx, hy)
    cell.ensure_z(-3)
    lab = (188, 133, 18, 16)
    cages = (188, 149, 18, 19)
    sealed = (170, 144, 18, 12)
    for rect in (lab, cages, sealed):
        lay_floor(cell, -3, rect)
    edges = set()
    edges |= edges_of(-3, lab, set())
    edges |= edges_of(-3, cages, {"N"})
    edges |= edges_of(-3, sealed, {"E"})
    # The flight comes in from the arms room, one level up.
    edges.discard((-3, stair_x, 133, "N"))
    # Door from the lab into the cage room, and from the airlock into the lab.
    for x in (194, 195, 196):
        edges.discard((-3, x, 149, "N"))
    for y in (146, 147, 148):
        edges.discard((-3, 188, y, "W"))
    for y in (148, 149, 150):
        edges.discard((-3, 170, y, "W"))
    place_edges(cell, edges)
    lay_stair(cell, -3, stair_x, 132, "N")
    cell.append_tile(-3, 194, 140, ug.TABLE)
    cell.append_tile(-3, 192, 156, ug.BED_A)
    cell.append_tile(-3, 192, 157, ug.BED_B)
    for y in (151, 154, 157):
        cell.append_tile(-3, 200, y, ug.LOCKER)
    add_rooms(cell, [
        ("sgf_lab", -3, lab),
        ("sgf_cages", -3, cages),
        ("sgf_sealed", -3, sealed),
    ])
    log(f"sealed wing stair local {stair_x},132")


def paint_tunnel(cell: ug.Cell, rect: tuple[int, int, int, int], open_sides: set[str]) -> None:
    if has_room(cell, "sgf_deepleg"):
        log("deep leg already in this cell")
        return
    cell.ensure_z(-3)
    lay_floor(cell, -3, rect)
    place_edges(cell, edges_of(-3, rect, open_sides))
    add_rooms(cell, [("sgf_deepleg", -3, rect)])


def surface_open(cell: ug.Cell, x: int, y: int) -> bool:
    if not (2 <= x < SIDE - 2 and 2 <= y < SIDE - 4):
        return False
    names = cell.tiles_at(0, x, y)
    if not names or ug.blocked(names) or ug.is_road(names):
        return False
    if any("water" in n or "natural_02" in n for n in names):
        return False
    for hy in (y + 1, y + 2, y + 3):
        hole = cell.tiles_at(0, x, hy)
        if not hole or ug.blocked(hole) or ug.is_road(hole):
            return False
    return True


def find_mouth(cell: ug.Cell, prefer_x: int, prefer_y: int) -> tuple[int, int] | None:
    if surface_open(cell, prefer_x, prefer_y):
        return prefer_x, prefer_y
    for radius in range(1, 24):
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                x, y = prefer_x + dx, prefer_y + dy
                if surface_open(cell, x, y):
                    return x, y
    return None


def find_mouth_on_column(cell: ug.Cell, xs: list[int], prefer_y: int) -> tuple[int, int] | None:
    for radius in range(0, 40):
        ys = [prefer_y] if radius == 0 else [prefer_y - radius, prefer_y + radius]
        for y in ys:
            for x in xs:
                if surface_open(cell, x, y):
                    return x, y
    return None


def paint_mouth(cell: ug.Cell, name: str, prefer_x: int, prefer_y: int, link_down: bool) -> None:
    if has_room(cell, name):
        log(f"{name} already in this cell")
        return
    found = find_mouth(cell, prefer_x, prefer_y)
    if found is None:
        log(f"no open mouth for {name} near {prefer_x},{prefer_y}")
        return
    x, y = found
    for hy in (y + 1, y + 2, y + 3):
        cell.strip_surface(x, hy)
    cell.ensure_z(-1)
    room = (max(1, x - 3), y, 7, 12)
    lay_floor(cell, -1, room)
    # Keep the step squares open on this floor when a second flight continues down.
    edges = edges_of(-1, room, set())
    edges.discard((-1, x, y, "N"))
    place_edges(cell, edges)
    lay_stair(cell, -1, x, y, "N")
    rooms = [(name, -1, room)]
    if link_down and all(floor_only(cell, -1, x, y + 5 + i) for i in range(3)):
        cell.ensure_z(-3)
        lower = (max(1, x - 3), y + 4, 7, 10)
        for hy in (y + 5, y + 6, y + 7):
            punch(cell, -1, x, hy)
        lay_floor(cell, -3, lower)
        place_edges(cell, edges_of(-3, lower, {"N", "S"}))
        lay_stair(cell, -3, x, y + 4, "N")
        rooms.append(("sgf_deepleg", -3, lower))
    elif link_down:
        log("down flight blocked, mouth stays on z=-1")
    add_rooms(cell, rooms)
    cell.append_tile(-1, x + 2, y + 8, ug.TABLE)
    log(f"{name} mouth local {x},{y}")


def work_dir(cx: int, cy: int) -> Path:
    return Path(tempfile.gettempdir()) / f"sgf_leg_{cx}_{cy}"


def load_cell(cx: int, cy: int) -> ug.Cell:
    work = work_dir(cx, cy)
    if work.exists():
        shutil.rmtree(work)
    orig = work / "orig"
    src = work / "src"
    orig.mkdir(parents=True)
    for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
        src_path = ug.LOTS / name
        if not src_path.exists():
            raise SystemExit(f"missing {src_path}")
        shutil.copy2(src_path, orig / name)
    subprocess.run(
        [str(ug.KNOXLOTS), "export", str(orig), str(src), "--keep-zombie"],
        check=True,
    )
    return ug.parse_kcell((src / f"cell_{cx}_{cy}.kcell").read_bytes())


def install_cell(cell: ug.Cell, cx: int, cy: int, needle: bytes) -> None:
    work = work_dir(cx, cy)
    src = work / "src"
    out = work / "out"
    (src / f"cell_{cx}_{cy}.kcell").write_bytes(cell.write())
    subprocess.run(
        [str(ug.KNOXLOTS), "compile", str(src), str(out), "--threads", "1"],
        check=True,
    )
    header_path = out / f"{cx}_{cy}.lotheader"
    header = header_path.read_bytes()
    if needle not in header:
        raise SystemExit(f"compiled {cx},{cy} is missing {needle!r}")
    if ug.pz_running():
        raise SystemExit("ProjectZomboid64 started during the compile; lots not written")
    backup = ug.BACKUP / f"{cx}_{cy}"
    backup.mkdir(parents=True, exist_ok=True)
    destinations = [ug.LOTS]
    # The old map's KnoxMap output shares the live cell names; the metro project's
    # lots sit at their own 0,0 (renamed by place_metro.py), so they are not touched.
    output = ug.KNOX / "output" / "SpringfieldMO" / "lots"
    if not ug.lots_target.is_metro() and (output / f"{cx}_{cy}.lotheader").exists():
        destinations.append(output)
    for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
        pristine = backup / name
        if not pristine.exists() and (ug.LOTS / name).exists():
            shutil.copy2(ug.LOTS / name, pristine)
        for folder in destinations:
            shutil.copy2(out / name, folder / name)


def cell_of(world_x: int, world_y: int) -> tuple[int, int, int, int]:
    return world_x // SIDE, world_y // SIDE, world_x % SIDE, world_y % SIDE


def main() -> int:
    if ug.pz_running():
        log("ProjectZomboid64 is running; leaving the lots alone")
        return 3
    started = time.time()
    jobs: list[tuple] = []

    def bunker():
        cell = load_cell(226, 173)
        paint_wing(cell)
        # West from the airlock to the cell edge. y=148 meets the sealed room.
        paint_tunnel(cell, (0, EW_Y, 170, EW_H), {"W", "E"})
        install_cell(cell, 226, 173, b"sgf_sealed\n")

    jobs.append(("226,173 sealed wing", bunker))

    for cx in range(225, 203, -1):
        def tunnel(cx=cx):
            cell = load_cell(cx, 173)
            paint_tunnel(cell, (0, EW_Y, SIDE, EW_H), {"W", "E"})
            install_cell(cell, cx, 173, b"sgf_deepleg\n")
        jobs.append((f"{cx},173 deep leg", tunnel))

    def junction():
        cell = load_cell(203, 173)
        if not has_room(cell, "sgf_deepleg"):
            cell.ensure_z(-3)
            ew = (0, EW_Y, SIDE, EW_H)
            ns = (SPUR_X, 0, SPUR_W, EW_Y)
            lay_floor(cell, -3, ew)
            lay_floor(cell, -3, ns)
            edges = edges_of(-3, ew, {"W", "E"})
            edges |= edges_of(-3, ns, {"N", "S"})
            for x in range(SPUR_X, SPUR_X + SPUR_W):
                edges.discard((-3, x, EW_Y, "N"))
            place_edges(cell, edges)
            add_rooms(cell, [("sgf_deepleg", -3, ew), ("sgf_deepleg", -3, ns)])
        install_cell(cell, 203, 173, b"sgf_deepleg\n")

    jobs.append(("203,173 junction", junction))

    for cy in (172, 171, 170):
        def north(cy=cy):
            cell = load_cell(203, cy)
            paint_tunnel(cell, (SPUR_X, 0, SPUR_W, SIDE), {"N", "S"})
            install_cell(cell, 203, cy, b"sgf_deepleg\n")
        jobs.append((f"203,{cy} deep leg", north))

    def quarry():
        cell = load_cell(203, 169)
        ly = SHAFT_WORLD[1] % SIDE
        found = find_mouth_on_column(cell, [SPUR_X + 1, SPUR_X, SPUR_X + 2], ly)
        # The tunnel starts where the shaft's z=-3 landing (paint_mouth: y + 4, 10 long)
        # ends, open into it: the two rooms must not overlap (full post run 2026-11-22).
        top = 24 if found is None else found[1] + 14
        paint_tunnel(cell, (SPUR_X, top, SPUR_W, SIDE - top), {"N", "S"})
        if found is None:
            log("quarry bank is blocked; deep leg still ends in this cell")
            install_cell(cell, 203, 169, b"sgf_deepleg\n")
            return
        # paint_mouth searches again. Pass the square it can use.
        paint_mouth(cell, "sgf_quarryshaft", found[0], found[1], True)
        needle = b"sgf_quarryshaft\n" if has_room(cell, "sgf_quarryshaft") else b"sgf_deepleg\n"
        install_cell(cell, 203, 169, needle)

    jobs.append(("203,169 quarry shaft", quarry))

    mouths = [
        ("sgf_cavernmouth", *CAVERNS_MOUTH),
        ("sgf_sequiotacave", 56785, 54225),
        ("sgf_winokacave", 58050, 56967),
        ("sgf_wilsoncave", 41713, 59742),
        ("sgf_albinolab", 52859, 40471),
    ]
    for name, wx, wy in mouths:
        def one(name=name, wx=wx, wy=wy):
            cx, cy, lx, ly = cell_of(wx, wy)
            cell = load_cell(cx, cy)
            paint_mouth(cell, name, lx, ly, False)
            if not has_room(cell, name):
                log(f"skipped {name}")
                return
            install_cell(cell, cx, cy, name.encode("ascii") + b"\n")
        jobs.append((f"{name}", one))

    for title, job in jobs:
        log(f"start {title}")
        t0 = time.time()
        job()
        log(f"done {title} in {time.time() - t0:.0f}s")
    log(f"ALL_DEEP_LEG {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
