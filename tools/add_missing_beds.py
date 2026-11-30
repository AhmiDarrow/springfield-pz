"""Put a bed in every bedroom that has none.

About one bedroom in seven on this map came out of the generator and the
house-polish passes with a wardrobe and no bed. This tool stands a vanilla
bed (furniture_bedding_01) in each of them:

  * a double bed (2x2) when the room has at least 12 clear squares and one
    fits, otherwise a single bed (two squares); kids' bedrooms get a single;
  * only on clear squares: a floor, and nothing else except walls, windows,
    curtains, lights and rugs;
  * never on a doorway square or the square a door opens onto, never across
    a wall, and never where it would cut the rest of the room's clear floor
    in two;
  * preferring the spot with the most sides against the room's edge.

The choice is deterministic, so a second run changes nothing. A bedroom that
stands in the next cell (its building starts in this one) is furnished in
that cell's pack. A bedroom split over a cell edge is skipped and counted. A bed sprite the cell does not
already name is appended to the header's name table; nothing else in the
header changes. Only chunks with a changed square are re-encoded. Both new
files are verified in memory and the originals are backed up outside the map
folder before anything is replaced.

    python tools/add_missing_beds.py --check
    python tools/add_missing_beds.py --cells 158_160 158_161
    python tools/add_missing_beds.py --jobs 6

Exit codes: 0 done, nothing wrong; 1 bedrooms that could take a bed found
(--check) or a cell failed; 2 refused (game running, bad arguments).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drop_empty_rooms as der  # noqa: E402
import fix_room_floors as frf  # noqa: E402
import fix_room_only_squares as fx  # noqa: E402
import lots_target  # noqa: E402
import polish_house_lots as ph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "beds"
NONE = 0xFFFFFFFF
CELL = 256
BEDROOMS = {"bedroom": False, "kidsbedroom": True}  # name -> single bed only
BED = "furniture_bedding"
DOUBLE_MIN_CLEAR = 12
# Tiles a bed may share a square with.
PASSIVE = ("floors_", "walls_", "carpentry_02_", "lighting_", "fixtures_windows", "overlay_", "floor_carpet_")
DOORS = "fixtures_doors"
B = "furniture_bedding_01_"
# (dx, dy) -> sprite number, from each sprite's SpriteGridPos in the tile definitions.
SINGLES_X = [  # two squares along x
    {(0, 0): 32, (1, 0): 33},  # Simple, facing E
    {(0, 0): 60, (1, 0): 61},  # Simple, facing W
    {(0, 0): 10, (1, 0): 11},  # Blue, facing E
    {(0, 0): 78, (1, 0): 79},  # Blue, facing W
]
SINGLES_Y = [  # two squares along y
    {(0, 0): 35, (0, 1): 34},  # Simple, facing S
    {(0, 0): 63, (0, 1): 62},  # Simple, facing N
    {(0, 0): 9, (0, 1): 8},    # Blue, facing S
    {(0, 0): 77, (0, 1): 76},  # Blue, facing N
]
DOUBLES = [
    {(0, 0): 30, (1, 0): 31, (0, 1): 28, (1, 1): 29},  # Large Modern, E
    {(0, 0): 25, (1, 0): 27, (0, 1): 24, (1, 1): 26},  # Large Modern, S
    {(0, 0): 18, (1, 0): 19, (0, 1): 16, (1, 1): 17},  # Large Modern, W
    {(0, 0): 21, (1, 0): 23, (0, 1): 20, (1, 1): 22},  # Large Modern, N
    {(0, 0): 42, (1, 0): 43, (0, 1): 40, (1, 1): 41},  # Large Oak, E
    {(0, 0): 45, (1, 0): 47, (0, 1): 44, (1, 1): 46},  # Large Oak, S
    {(0, 0): 14, (1, 0): 15, (0, 1): 12, (1, 1): 13},  # Large Fancy, E
    {(0, 0): 5, (1, 0): 7, (0, 1): 4, (1, 1): 6},      # Large Fancy, S
]


def connected(squares: set) -> bool:
    if not squares:
        return True
    start = next(iter(squares))
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in squares and n not in seen:
                seen.add(n)
                stack.append(n)
    return len(seen) == len(squares)


def survey(room_squares: set, z: int, pack, names: list[str], flags: dict[str, str]):
    """(has_bed, clear, bedable, wall_w, wall_n) for one room.

    clear: squares a player can stand on. bedable: clear squares that are not
    part of a doorway. wall_w / wall_n: squares with a wall on that edge."""
    clear, doorway, wall_w, wall_n = set(), set(), set(), set()

    def tiles_at(x, y):
        vals = pack.get(x, y, z)
        return [names[t] for t in vals[1:]] if vals and len(vals) > 1 else []

    for x, y in room_squares:
        tl = tiles_at(x, y)
        if any(n.startswith(BED) for n in tl):
            return True, set(), set(), set(), set()
        for n in tl:
            if n.startswith("walls_") or n.startswith(DOORS) or n.startswith("fixtures_windows"):
                side = flags.get(n, "")
                if side == "W":
                    wall_w.add((x, y))
                elif side == "N":
                    wall_n.add((x, y))
                elif n.startswith("walls_"):
                    wall_w.add((x, y))
                    wall_n.add((x, y))
        if tl and all(n.startswith(PASSIVE) or n.startswith(DOORS) for n in tl) \
                and any(not n.startswith(("walls_", "lighting_", "fixtures_", "overlay_")) for n in tl):
            clear.add((x, y))
    # Doorways: a door on a square's north edge joins it to the square above,
    # on its west edge to the square on its left. Doors may sit on a square
    # of the next room, so the squares around the room are read as well.
    ring = set(room_squares)
    for x, y in room_squares:
        ring.add((x + 1, y))
        ring.add((x, y + 1))
    for x, y in ring:
        for n in tiles_at(x, y):
            if not n.startswith(DOORS):
                continue
            side = flags.get(n, "")
            doorway.add((x, y))
            if side in ("W", ""):
                doorway.add((x - 1, y))
            if side in ("N", ""):
                doorway.add((x, y - 1))
    return False, clear, clear - doorway, wall_w, wall_n


def choose(room_squares: set, clear: set, bedable: set, wall_w: set, wall_n: set, single_only: bool):
    """Best (kind, x, y) or None. kind is 'double', 'x' or 'y'."""

    def crosses_wall(cells) -> bool:
        cs = set(cells)
        for x, y in cells:
            if (x - 1, y) in cs and (x, y) in wall_w:
                return True
            if (x, y - 1) in cs and (x, y) in wall_n:
                return True
        return False

    def score(cells) -> int:
        cs = set(cells)
        s = 0
        for x, y in cells:
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n not in cs and n not in room_squares:
                    s += 1
            if (x - 1, y) not in cs and (x, y) in wall_w:
                s += 1
            if (x, y - 1) not in cs and (x, y) in wall_n:
                s += 1
        return s

    was_connected = connected(clear)
    shapes = []
    if not single_only and len(clear) >= DOUBLE_MIN_CLEAR:
        shapes.append(("double", ((0, 0), (1, 0), (0, 1), (1, 1))))
    shapes.append(("x", ((0, 0), (1, 0))))
    shapes.append(("y", ((0, 0), (0, 1))))
    for kind, shape in shapes:
        best = None
        for x, y in sorted(bedable):
            cells = [(x + dx, y + dy) for dx, dy in shape]
            if any(c not in bedable for c in cells) or crosses_wall(cells):
                continue
            rest = clear - set(cells)
            if len(rest) < 2 or (was_connected and not connected(rest)):
                continue
            key = (score(cells), -y, -x)
            if best is None or key > best[0]:
                best = (key, (kind, x, y))
        if best is not None:
            if kind == "x":
                # Compare with the best upright single before settling.
                alt = None
                for x, y in sorted(bedable):
                    cells = [(x, y), (x, y + 1)]
                    if any(c not in bedable for c in cells) or crosses_wall(cells):
                        continue
                    rest = clear - set(cells)
                    if len(rest) < 2 or (was_connected and not connected(rest)):
                        continue
                    key = (score(cells), -y, -x)
                    if alt is None or key > alt[0]:
                        alt = (key, ("y", x, y))
                if alt is not None and alt[0] > best[0]:
                    return alt[1]
            return best[1]
    return None


def stamp_for(kind: str, x: int, y: int, cell: tuple[int, int], z: int) -> dict:
    pool = DOUBLES if kind == "double" else SINGLES_X if kind == "x" else SINGLES_Y
    pick = (x * 7 + y * 13 + z * 3 + cell[0] * 31 + cell[1] * 17) % len(pool)
    return {(x + dx, y + dy): B + str(n) for (dx, dy), n in pool[pick].items()}


def local_bedrooms(header: dict, cell: tuple[int, int]) -> dict[tuple[int, int], list]:
    """{target cell: [(room name, z, squares local to that cell)]} for every
    bedroom of this header that lies inside a single cell. A header also
    lists the rooms of buildings that start in it and stand in the next cell."""
    out: dict[tuple[int, int], list] = {}
    for room in header["rooms"]:
        if room["name"] not in BEDROOMS:
            continue
        squares = frf.room_cells(room)
        if not squares:
            continue
        targets = {(x // CELL, y // CELL) for x, y in squares}
        if len(targets) != 1:
            out.setdefault(None, []).append(room["name"])  # split over an edge
            continue
        tx, ty = next(iter(targets))
        local = {(x - tx * CELL, y - ty * CELL) for x, y in squares}
        out.setdefault((cell[0] + tx, cell[1] + ty), []).append((room["name"], room["z"], local))
    return out


def plan(header: dict, pack, cell: tuple[int, int], flags: dict[str, str], rooms: list):
    """(changes {(x,y,z): new vals}, new names list, stats). `rooms` is a
    list of (name, z, squares) in this cell's coordinates."""
    names = list(header["names"])
    lookup = {n: i for i, n in enumerate(names)}
    stats = Counter()
    changes: dict[tuple[int, int, int], tuple] = {}
    for room_name, z, squares in sorted(rooms, key=lambda r: (r[1], sorted(r[2])[0], r[0])):
        if z < pack.lo or z > header["hi"]:
            continue
        has_bed, clear, bedable, wall_w, wall_n = survey(squares, z, pack, names, flags)
        if has_bed:
            stats["has_bed"] += 1
            continue
        spot = choose(squares, clear, bedable, wall_w, wall_n, BEDROOMS[room_name])
        if spot is None:
            stats["no_room"] += 1
            continue
        kind, x, y = spot
        stats["double" if kind == "double" else "single"] += 1
        for (sx, sy), name in stamp_for(kind, x, y, cell, z).items():
            idx = lookup.get(name)
            if idx is None:
                idx = len(names)
                names.append(name)
                lookup[name] = idx
            old = changes.get((sx, sy, z)) or pack.get(sx, sy, z)
            changes[(sx, sy, z)] = tuple(old) + (idx,)
    return changes, names, stats


def verify(old_h: bytes, new_h: bytes, old_p: bytes, new_p: bytes, lo: int, changes: dict, label: str) -> str | None:
    try:
        h0 = der.parse_header(old_h, label)
        h1 = der.parse_header(new_h, label)
    except der.CellError as exc:
        return f"header re-parse failed: {exc}"
    n0, n1 = h0["names"], h1["names"]
    if n1[:len(n0)] != n0 or any(not n.startswith(B) for n in n1[len(n0):]):
        return "header names changed beyond appended bed sprites"
    for key in ("version", "field_a", "field_b", "lo", "hi", "rooms", "buildings", "chunks"):
        if h0[key] != h1[key]:
            return f"header field {key} changed"
    for vals in changes.values():
        if any(t >= len(n1) for t in vals[1:]) or not n1[vals[-1]].startswith(B):
            return "a planned square does not end in a bed sprite"
    return frf.verify(old_p, new_p, lo, changes)


def collect_spill(lots: Path, cells: list, everything: bool) -> tuple[dict, int]:
    """({cell: [bedrooms listed by another cell's header]}, bedrooms split over an edge)."""
    wanted = set(cells)
    if everything:
        sources = cells
    else:
        sources = sorted({(cx + dx, cy + dy) for cx, cy in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)})
    spill: dict = {}
    split = 0
    for cell in sources:
        path = lots / f"{cell[0]}_{cell[1]}.lotheader"
        try:
            header = der.parse_header(path.read_bytes(), path.stem)
        except (OSError, der.CellError):
            continue
        for target, rooms in local_bedrooms(header, cell).items():
            if target is None:
                if cell in wanted:
                    split += len(rooms)
            elif target != cell and target in wanted:
                spill.setdefault(target, []).extend(rooms)
    return spill, split


_STATE: dict = {}


def _init(lots, backup_dir, check, flags, verbose, spill):
    _STATE.update(lots=lots, backup_dir=backup_dir, check=check, flags=flags, verbose=verbose, spill=spill)


def work(cell: tuple[int, int]):
    s = _STATE
    label = f"{cell[0]}_{cell[1]}"
    hpath = s["lots"] / f"{label}.lotheader"
    ppath = s["lots"] / f"world_{label}.lotpack"
    none = Counter()
    try:
        hstat, pstat = hpath.stat(), ppath.stat()
        hdata, pdata = hpath.read_bytes(), ppath.read_bytes()
    except FileNotFoundError as exc:
        return "missing", f"MISSING  {label}: {exc.filename}", none
    except OSError as exc:
        return "error", f"ERROR    {label}: cannot read ({exc})", none
    try:
        header = der.parse_header(hdata, label)
        rooms = local_bedrooms(header, cell).get(cell, []) + s["spill"].get(cell, [])
        if not rooms:
            return "clean", "", none
        pack = frf.Pack(pdata, header["lo"])
        changes, names, stats = plan(header, pack, cell, s["flags"], rooms)
    except (der.CellError, fx.PackError) as exc:
        return "error", f"ERROR    {label}: {exc}", none
    beds = stats["single"] + stats["double"]
    if not changes:
        return "clean", "", stats
    if s["check"]:
        msg = f"NOBED    {label}: {beds} bedrooms can take a bed" if s["verbose"] else ""
        return "offending", msg, stats
    new_header = dict(header)
    new_header["names"] = names
    new_h = ph.write_header(new_header)
    for (x, y, z), vals in changes.items():
        pack.put(x, y, z, vals)
    new_p = pack.encode()
    problem = verify(hdata, new_h, pdata, new_p, header["lo"], changes, label)
    if problem:
        return "verify", f"VERIFY   {label}: {problem}; not written", none
    try:
        fx.backup(hpath, s["backup_dir"])
        fx.backup(ppath, s["backup_dir"])
    except OSError as exc:
        return "error", f"ERROR    {label}: backup failed ({exc}); not written", none
    # Header first: names appended to the table are harmless on their own.
    if new_h != hdata:
        result = fx.replace_file(hpath, new_h, hstat)
        if result != "ok":
            return ("locked" if result == "locked" else "error"), f"LOCKED   {label}: header not replaced; skipped", none
    result = fx.replace_file(ppath, new_p, pstat)
    if result != "ok":
        return ("locked" if result == "locked" else "error"), f"LOCKED   {label}: pack not replaced; skipped", none
    if hpath.read_bytes() != new_h or ppath.read_bytes() != new_p:
        return "error", f"ERROR    {label}: read-back differs after replace; backups in {s['backup_dir']}", none
    msg = f"FIXED    {label}: {beds} beds" if s["verbose"] else ""
    return "repaired", msg, stats


def main(argv=None, flags: dict[str, str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="map folder with X_Y.lotheader and world_X_Y.lotpack "
                    "(default: SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; count bedrooms that could take a bed")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--start-after", metavar="X_Y", help="resume after this cell (sorted order)")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    ap.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    ap.add_argument("--verbose", action="store_true", help="one line per changed or offending cell")
    ap.add_argument("--force", action="store_true", help="skip the game-running refusal")
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()

    if not args.lots.is_dir():
        print(f"no such folder: {args.lots}")
        return 2
    if flags is None:
        if not ph.TILES.is_file():
            print(f"tile definitions not found: {ph.TILES}")
            return 2
        flags = ph.load_flags()
    if not args.check:
        if fx.inside(args.backup_dir, args.lots):
            print(f"backup dir {args.backup_dir} is inside the map folder; refusing")
            return 2
        if os.name == "nt" and not args.force and fx.pz_running():
            print("ProjectZomboid64 is running; refusing to modify lots (use --force to override)")
            return 2
    whole = not (args.cells or args.list or args.start_after)
    cells = fx.cell_list(args)
    mode = "check" if args.check else "repair"
    print(f"{mode}: {len(cells)} cells in {args.lots}", flush=True)
    t0 = time.monotonic()
    spill, split = collect_spill(args.lots, cells, whole)
    print(f"bedrooms listed by a neighbouring header reach {len(spill)} cells ({time.monotonic() - t0:.1f}s)", flush=True)
    status_count = Counter()
    totals = Counter()
    init = (args.lots, args.backup_dir, args.check, flags, args.verbose, spill)
    if args.jobs > 1 and len(cells) > 16:
        pool = Pool(args.jobs, initializer=_init, initargs=init)
        results = pool.imap_unordered(work, cells, chunksize=16)
    else:
        pool = None
        _init(*init)
        results = map(work, cells)
    done = 0
    for status, message, stats in results:
        status_count[status] += 1
        totals += stats
        if message:
            print(message)
        done += 1
        if done % 500 == 0:
            print(f"progress: {done}/{len(cells)} cells, {time.monotonic() - t0:.1f}s", flush=True)
    if pool:
        pool.close()
        pool.join()
    elapsed = time.monotonic() - t0
    beds = totals["single"] + totals["double"]
    detail = (f"{beds} beds ({totals['double']} double, {totals['single']} single); "
              f"{totals['has_bed']} bedrooms already had one, {totals['no_room']} have no clear spot, "
              f"{split} are split over a cell edge and were left alone")
    if args.check:
        print(f"summary: {done} cells scanned in {elapsed:.2f}s, {status_count['offending']} cells need {detail}; "
              f"{status_count['error']} unreadable, {status_count['missing']} missing")
    else:
        print(f"summary: {done} cells in {elapsed:.2f}s, {status_count['repaired']} cells changed, {detail}; "
              f"{status_count['verify']} verify failures, {status_count['locked']} locked, "
              f"{status_count['error']} errors, {status_count['missing']} missing")
    failed = (status_count["offending"] + status_count["verify"] + status_count["locked"]
              + status_count["error"] + status_count["missing"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
