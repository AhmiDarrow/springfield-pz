"""Give every room square a floor.

Two kinds of room square have none:

  * squares with nothing at all. fix_room_only_squares.py blanked the records
    that held a room id and no tiles, which stops the chunk failing to load
    and leaves a hole in the room;
  * squares that hold a wall (or furniture) and no floor tile.

Each gets the floor its neighbours in the same room use (most common among
the four neighbours, else the most common in the room). The floor goes in
front of the square's other tiles. A floor is any tile the game's tile
definitions mark `solidfloor`. Squares that hold stairs, and upper-level
squares over a staircase, are left open. Rooms that spill over a cell edge
are followed into the neighbouring pack. Headers are not changed: the floor
tile is always one the cell already names.

Only chunks with a changed square are re-encoded. Each new pack is verified
in memory, the original is backed up outside the map folder, and the file is
written to a temp file and swapped in with os.replace.

    python tools/fix_room_floors.py --check
    python tools/fix_room_floors.py --cells 158_160 158_161
    python tools/fix_room_floors.py --jobs 6

Exit codes: 0 done, nothing wrong; 1 squares without a floor found (--check)
or a cell failed (verify, locked, unreadable, missing); 2 refused (game
running, bad arguments).
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drop_empty_rooms as der  # noqa: E402
import fix_room_only_squares as fx  # noqa: E402
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "room_floors"
DEFAULT_TILES = Path(os.environ.get("SPRINGFIELD_TILEDEFS") or
    r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media"
    r"\tile_definitions\newtiledefinitions.tiles.txt"
)
NONE = 0xFFFFFFFF
CELL = 256
CHUNK = 8
CHUNKS = 32
PER_LEVEL = CHUNK * CHUNK
MAX_SIDE = 80  # same sanity limit as polish_house_lots.cells_of
STAIRS = "fixtures_stairs"


def load_floor_names(path: Path) -> frozenset[str]:
    """Every sprite name the tile definitions mark solidfloor."""
    floors = set()
    file = None
    sizex = 8
    depth = 0
    xy = None
    solid = False
    for line in path.open(encoding="latin-1"):
        raw = line.strip()
        if raw == "{":
            depth += 1
            if depth == 2:
                xy = None
                solid = False
            continue
        if raw == "}":
            if depth == 2 and file and xy is not None and solid:
                floors.add(f"{file}_{xy[0] + xy[1] * sizex}")
            depth -= 1
            continue
        if not raw or raw.startswith("//"):
            continue
        key, _, value = raw.partition("=")
        key, value = key.strip(), value.strip()
        if depth == 1 and key == "file":
            file = value
        elif depth == 1 and key == "size":
            sizex = int(value.split(",")[0])
        elif depth == 2 and key == "xy":
            xs, ys = value.split(",")
            xy = (int(xs), int(ys))
        elif depth == 2 and key == "solidfloor":
            solid = True
    return frozenset(floors)


def signed(v: int) -> int:
    return v - (1 << 32) if v >= (1 << 31) else v


def room_cells(room: dict) -> set[tuple[int, int]]:
    out = set()
    for x, y, w, h in room["rects"]:
        x, y = signed(x), signed(y)
        if w <= 0 or h <= 0 or w > MAX_SIDE or h > MAX_SIDE:
            continue
        for dx in range(w):
            for dy in range(h):
                out.add((x + dx, y + dy))
    return out


def portions(header: dict, cell: tuple[int, int]) -> dict[tuple[int, int], list]:
    """{target cell: [(z, local squares)]} for every room of this header."""
    out: dict[tuple[int, int], list] = {}
    for room in header["rooms"]:
        split: dict[tuple[int, int], set] = {}
        for x, y in room_cells(room):
            target = (cell[0] + x // CELL, cell[1] + y // CELL)
            split.setdefault(target, set()).add((x % CELL, y % CELL))
        for target, squares in split.items():
            out.setdefault(target, []).append((room["z"], squares))
    return out


class Pack:
    """Decoded squares of one pack, chunk by chunk, on demand."""

    def __init__(self, data: bytes, lo: int):
        self.data = data
        self.lo = lo
        self.version, self.count, self.words, self.ranges = fx.layout(data)
        if self.count != CHUNKS * CHUNKS:
            raise fx.PackError(f"{self.count} chunks, expected {CHUNKS * CHUNKS}")
        self.chunks: dict[int, list] = {}
        self.dirty: set[int] = set()

    def _chunk(self, i: int) -> list:
        got = self.chunks.get(i)
        if got is None:
            a, b = self.ranges[i]
            got = fx.decode_chunk(self.words, a, b)
            self.chunks[i] = got
        return got

    @staticmethod
    def _where(x: int, y: int, level: int) -> tuple[int, int]:
        return (x // CHUNK) * CHUNKS + y // CHUNK, level * PER_LEVEL + (x % CHUNK) * CHUNK + y % CHUNK

    def get(self, x: int, y: int, z: int):
        if not (0 <= x < CELL and 0 <= y < CELL) or z < self.lo:
            return None
        i, k = self._where(x, y, z - self.lo)
        squares = self._chunk(i)
        return squares[k] if k < len(squares) else None

    def put(self, x: int, y: int, z: int, vals: tuple) -> None:
        i, k = self._where(x, y, z - self.lo)
        squares = self._chunk(i)
        if k >= len(squares):
            squares.extend([None] * (k + 1 - len(squares)))
        squares[k] = vals
        self.dirty.add(i)

    def encode(self) -> bytes:
        bodies = []
        for i, (a, b) in enumerate(self.ranges):
            if i in self.dirty:
                bodies.append(fx.encode_chunk(self.chunks[i]))
            else:
                bodies.append(self.data[a * 4:b * 4])
        out = bytearray(b"LOTP")
        out += struct.pack("<2I", self.version, self.count)
        pos = 12 + 8 * self.count
        for body in bodies:
            out += struct.pack("<Q", pos)
            pos += len(body)
        for body in bodies:
            out += body
        return bytes(out)


def plain(name: str) -> str:
    """carpentry_02_056 -> carpentry_02_56: the sprite index without padding."""
    base, _, index = name.rpartition("_")
    return f"{base}_{int(index)}" if base and index.isdigit() else name


def plan(header: dict, pack: Pack, rooms: list, floors: frozenset[str]) -> dict:
    """{(x, y, z): new values} for every room square that needs a floor."""
    names = header["names"]
    # The underground tools write zero-padded names (carpentry_02_056 for the
    # cave floor); the game reads them as the same sprite (carpentry_02_56).
    is_floor = [name in floors or plain(name) in floors for name in names]
    is_stairs = [name.startswith(STAIRS) for name in names]
    hi = header["hi"]
    changes: dict[tuple[int, int, int], tuple] = {}
    for z, squares in rooms:
        if z < pack.lo or z > hi:
            continue
        floor_at: dict[tuple[int, int], int] = {}
        need = []
        for x, y in squares:
            vals = pack.get(x, y, z)
            if vals is None or len(vals) < 2:
                below = pack.get(x, y, z - 1) if z > pack.lo else None
                if below is not None and any(is_stairs[t] for t in below[1:]):
                    continue  # open over a staircase, on any level: a basement stair comes up here
                if z != 0 and below is None:
                    continue  # nothing underneath to stand on
                need.append((x, y, None))
                continue
            tiles = vals[1:]
            floor = next((t for t in tiles if is_floor[t]), None)
            if floor is not None:
                floor_at[(x, y)] = floor
            elif not any(is_stairs[t] for t in tiles):
                need.append((x, y, vals))
        if not need or not floor_at:
            continue
        common = Counter(floor_at.values()).most_common(1)[0][0]
        for x, y, vals in need:
            near = Counter(
                floor_at[n] for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if n in floor_at
            )
            floor = near.most_common(1)[0][0] if near else common
            if vals is None:
                changes[(x, y, z)] = (NONE, floor)
            else:
                changes[(x, y, z)] = (vals[0], floor) + tuple(vals[1:])
    return changes


def verify(old: bytes, new: bytes, lo: int, changes: dict) -> str | None:
    try:
        a, b = Pack(old, lo), Pack(new, lo)
    except fx.PackError as exc:
        return f"re-parse failed: {exc}"
    if a.version != b.version or a.count != b.count:
        return "version or chunk count changed"
    want: dict[int, dict[int, tuple]] = {}
    for (x, y, z), vals in changes.items():
        i, k = Pack._where(x, y, z - lo)
        want.setdefault(i, {})[k] = vals
    for i in range(a.count):
        (a0, a1), (b0, b1) = a.ranges[i], b.ranges[i]
        if i not in want:
            if old[a0 * 4:a1 * 4] != new[b0 * 4:b1 * 4]:
                return f"chunk {i} changed without a planned square"
            continue
        try:
            s0 = fx.decode_chunk(a.words, a0, a1)
            s1 = fx.decode_chunk(b.words, b0, b1)
        except fx.PackError as exc:
            return f"chunk {i}: {exc}"
        for k in range(max(len(s0), len(s1))):
            x = s0[k] if k < len(s0) else None
            y = s1[k] if k < len(s1) else None
            if x is not None and len(x) < 2:
                x = None
            if k in want[i]:
                if y != want[i][k]:
                    return f"chunk {i} square {k}: not the planned value"
            elif x != y:
                return f"chunk {i} square {k}: changed without a plan"
    return None


def collect_rooms(lots: Path, cells: list[tuple[int, int]], everything: bool) -> dict:
    """{cell: [(z, squares)]} for the cells asked for, with spill from neighbours."""
    wanted = set(cells)
    if everything:
        sources = cells
    else:
        sources = sorted({(cx + dx, cy + dy) for cx, cy in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)})
    rooms: dict[tuple[int, int], list] = {}
    for cell in sources:
        path = lots / f"{cell[0]}_{cell[1]}.lotheader"
        try:
            header = der.parse_header(path.read_bytes(), path.stem)
        except (OSError, der.CellError):
            continue  # reported when the cell itself is processed
        for target, parts in portions(header, cell).items():
            if target != cell and target in wanted:
                rooms.setdefault(target, []).extend(parts)
    return rooms


_STATE: dict = {}


def _init(lots, backup_dir, check, floors, spill, verbose):
    _STATE.update(lots=lots, backup_dir=backup_dir, check=check, floors=floors, spill=spill, verbose=verbose)


def work(cell: tuple[int, int]) -> tuple[str, str, int, int]:
    """(status, message, empty squares, floorless squares)."""
    s = _STATE
    label = f"{cell[0]}_{cell[1]}"
    hpath = s["lots"] / f"{label}.lotheader"
    ppath = s["lots"] / f"world_{label}.lotpack"
    try:
        hdata = hpath.read_bytes()
        pstat = ppath.stat()
        pdata = ppath.read_bytes()
    except FileNotFoundError as exc:
        return "missing", f"MISSING  {label}: {exc.filename}", 0, 0
    except OSError as exc:
        return "error", f"ERROR    {label}: cannot read ({exc})", 0, 0
    try:
        header = der.parse_header(hdata, label)
        pack = Pack(pdata, header["lo"])
        rooms = portions(header, cell).get(cell, []) + s["spill"].get(cell, [])
        changes = plan(header, pack, rooms, s["floors"])
    except (der.CellError, fx.PackError) as exc:
        return "error", f"ERROR    {label}: {exc}", 0, 0
    if not changes:
        return "clean", "", 0, 0
    empty = sum(1 for vals in changes.values() if len(vals) == 2 and vals[0] == NONE)
    bare = len(changes) - empty
    if s["check"]:
        msg = f"NOFLOOR  {label}: {empty} empty, {bare} without a floor" if s["verbose"] else ""
        return "offending", msg, empty, bare
    for (x, y, z), vals in changes.items():
        pack.put(x, y, z, vals)
    new = pack.encode()
    problem = verify(pdata, new, header["lo"], changes)
    if problem:
        return "verify", f"VERIFY   {label}: {problem}; not written", 0, 0
    try:
        dest, _made = fx.backup(ppath, s["backup_dir"])
    except OSError as exc:
        return "error", f"ERROR    {label}: backup failed ({exc}); not written", 0, 0
    result = fx.replace_file(ppath, new, pstat)
    if result == "locked":
        return "locked", f"LOCKED   {label}: could not replace (in use?); skipped", 0, 0
    if result == "changed":
        return "error", f"CHANGED  {label}: file changed while working; skipped", 0, 0
    if ppath.read_bytes() != new:
        return "error", f"ERROR    {label}: read-back differs after replace; backup at {dest}", 0, 0
    msg = f"FIXED    {label}: {empty} empty, {bare} without a floor" if s["verbose"] else ""
    return "repaired", msg, empty, bare


def main(argv=None, floors: frozenset[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="map folder with X_Y.lotheader and world_X_Y.lotpack "
                    "(default: SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; count room squares without a floor")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--start-after", metavar="X_Y", help="resume after this cell (sorted order)")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    ap.add_argument("--tiles", type=Path, default=DEFAULT_TILES, help="the game's newtiledefinitions.tiles.txt")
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
    if floors is None:
        if not args.tiles.is_file():
            print(f"tile definitions not found: {args.tiles}")
            return 2
        floors = load_floor_names(args.tiles)
    if not args.check:
        if fx.inside(args.backup_dir, args.lots):
            print(f"backup dir {args.backup_dir} is inside the map folder; refusing")
            return 2
        if os.name == "nt" and not args.force and fx.pz_running():
            print("ProjectZomboid64 is running; refusing to modify packs (use --force to override)")
            return 2
    whole = not (args.cells or args.list or args.start_after)
    cells = fx.cell_list(args)
    mode = "check" if args.check else "repair"
    print(f"{mode}: {len(cells)} cells in {args.lots}, {len(floors)} floor tiles known", flush=True)
    t0 = time.monotonic()
    spill = collect_rooms(args.lots, cells, whole)
    print(f"rooms crossing a cell edge reach {len(spill)} cells ({time.monotonic() - t0:.1f}s)", flush=True)
    stats = Counter()
    empty = bare = 0
    init = (args.lots, args.backup_dir, args.check, floors, spill, args.verbose)
    if args.jobs > 1 and len(cells) > 16:
        pool = Pool(args.jobs, initializer=_init, initargs=init)
        results = pool.imap_unordered(work, cells, chunksize=16)
    else:
        pool = None
        _init(*init)
        results = map(work, cells)
    done = 0
    for status, message, n_empty, n_bare in results:
        stats[status] += 1
        empty += n_empty
        bare += n_bare
        if message:
            print(message)
        done += 1
        if done % 500 == 0:
            print(f"progress: {done}/{len(cells)} cells, {time.monotonic() - t0:.1f}s", flush=True)
    if pool:
        pool.close()
        pool.join()
    elapsed = time.monotonic() - t0
    if args.check:
        print(f"summary: {done} cells scanned in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['offending']} with floorless room squares ({empty} empty, {bare} without a floor), "
              f"{stats['error']} unreadable, {stats['missing']} missing")
    else:
        print(f"summary: {done} cells in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['repaired']} repaired ({empty} empty squares floored, {bare} floors added under walls or furniture), "
              f"{stats['verify']} verify failures, {stats['locked']} locked, "
              f"{stats['error']} errors, {stats['missing']} missing")
    failed = stats["offending"] + stats["verify"] + stats["locked"] + stats["error"] + stats["missing"]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
