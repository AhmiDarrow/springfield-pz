"""The top piece of every bridge ramp.

A ramp is twenty ramps_01 pieces, each a twentieth of a level: piece 19 ends at 95 %,
piece 20 climbs the last 5 % (tiledefinitions_b42chunkcaching: SlopedSurfaceHeightMin
95, Max 100). generator/structures._lay_run rounds that last square to "one level up"
and lays deck floor there, over nothing: every ramp stopped at 95 % and the deck could
not be walked or driven onto (installed map 2026-11-22: 1,346 ramp tops, none with a
piece 20 on east, west or south ramps).

For each square with piece 19 whose next square has deck one level up and no ramp: the
next square gets piece 20 on the ramp's level, the deck floor above it comes off, and a
rail standing across the way comes off.

    python tools/ramp_tops.py <map folder> [--cells a_b,...]          check: exit 1 if any
    python tools/ramp_tops.py <map folder> --write --backup DIR
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

DECK = "blends_street_01_64"
BASE = {"N": 0, "S": 24, "W": 48, "E": 72}                # piece 1 of each direction
STEP = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
CROSS = {"x": ("fencing_01_2", "fencing_01_3"), "y": ("fencing_01_1", "fencing_01_3")}  # west / north edge rails
SIDE = 256


def ramp_of(names, vals):
    """(direction, piece 1..20) of the ramp on a square, or None."""
    for t in vals[1:] if vals else ():
        if names[t].startswith("ramps_01_"):
            i = int(names[t].rsplit("_", 1)[1])
            return "NSWE"[i // 24], i % 24 + 1
    return None


class Cells:
    """The cells of a map, loaded as asked for; world squares."""

    def __init__(self, folder: Path):
        self.folder, self.cells, self.dirty = folder, {}, set()

    def cell(self, cx, cy):
        if (cx, cy) not in self.cells:
            head = self.folder / f"{cx}_{cy}.lotheader"
            if not head.exists():
                self.cells[(cx, cy)] = None
            else:
                header = p.read_header(head)
                squares = p.read_pack(self.folder / f"world_{cx}_{cy}.lotpack", header["lo"], header["hi"])
                self.cells[(cx, cy)] = (header, squares, squares.pop("__version__"))
        return self.cells[(cx, cy)]

    def at(self, x, y, z):
        c = self.cell(x // SIDE, y // SIDE)
        if c is None:
            return [], None
        return c[0]["names"], c[1].get((x % SIDE, y % SIDE, z))

    def save(self, backup: Path):
        backup.mkdir(parents=True, exist_ok=True)
        for cx, cy in sorted(self.dirty):
            header, squares, version = self.cells[(cx, cy)]
            head = self.folder / f"{cx}_{cy}.lotheader"
            pack = self.folder / f"world_{cx}_{cy}.lotpack"
            for f in (head, pack):
                if not (backup / f.name).exists():
                    shutil.copy2(f, backup / f.name)
            with tempfile.TemporaryDirectory() as tmp:
                new = Path(tmp) / pack.name
                p.write_pack(new, version, header["lo"], header["hi"], squares)
                pack.write_bytes(new.read_bytes())        # in place: the test server's copy is a hard link
            head.write_bytes(p.write_header(header))


def fix(cells: Cells, stems) -> int:
    fixed = 0
    for cx, cy in stems:
        header, squares, _ = cells.cell(cx, cy)
        names = header["names"]
        tops = [(k, r[0]) for k, v in squares.items() if (r := ramp_of(names, v)) and r[1] == 19]
        for (x, y, z), d in sorted(tops):
            dx, dy = STEP[d]
            wx, wy = cx * SIDE + x + dx, cy * SIDE + y + dy
            nn, here = cells.at(wx, wy, z)
            un, up = cells.at(wx, wy, z + 1)
            if ramp_of(nn, here) or not up or DECK not in [un[t] for t in up[1:]]:
                continue                                   # already climbs on, or no deck to climb to
            ncell = (wx // SIDE, wy // SIDE)
            nheader, nsquares, _ = cells.cell(*ncell)
            table = nheader["names"]
            tile = f"ramps_01_{BASE[d] + 19}"
            if tile not in table:
                table.append(tile)
            local = (wx % SIDE, wy % SIDE)
            below = list(here) if here else [p.NONE_ROOM]
            below = [below[0]] + [t for t in below[1:] if table[t] not in CROSS["x" if dx else "y"]]
            nsquares[local + (z,)] = below + [table.index(tile)]
            above = [up[0]] + [t for t in up[1:] if table[t] != DECK and table[t] not in CROSS["x" if dx else "y"]]
            if len(above) > 1:
                nsquares[local + (z + 1,)] = above         # the side rail stays
            else:
                del nsquares[local + (z + 1,)]
            cells.dirty.add(ncell)
            fixed += 1
    return fixed


BLOCKS = ("walls_", "roofs_", "fixtures_", "vegetation_trees", "location_", "furniture_", "appliances_")


def straighten(cells: Cells, stems) -> tuple[int, int]:
    """Where a road meets a bridge at an angle, rounding left lanes that jump pieces (3, 3,
    6) or start partway up, so no lane climbed from the ground. Each lane's top is right:
    from every piece 20 the nineteen squares back are laid as pieces 19 to 1, and stray
    pieces below the foot come off. A lane with anything standing in it, water, or deck
    over it is left alone. Returns (lanes changed, lanes left blocked)."""
    tops = []
    for cx, cy in stems:
        header, squares, _ = cells.cell(cx, cy)
        for (x, y, z), v in squares.items():
            r = ramp_of(header["names"], v)
            if r and r[1] == 20:
                tops.append((cx * SIDE + x, cy * SIDE + y, z, r[0]))
    changed = blocked = 0
    for wx, wy, z, d in sorted(tops):
        dx, dy = STEP[d]
        # North piece 20 is also the generator's solid block (monument arches and columns,
        # structures.BLOCK): only a piece that leads onto deck is a ramp's top.
        names, up = cells.at(wx + dx, wy + dy, z + 1)
        if not (up and DECK in [names[t] for t in up[1:]]):
            continue
        lane =[(wx - dx * i, wy - dy * i, 20 - i) for i in range(20)]
        have = []
        for x, y, _seg in lane:
            names, v = cells.at(x, y, z)
            have.append(ramp_of(names, v) if v else None)
        below = []                                         # stray pieces past the foot
        for i in range(20, 24):
            x, y = wx - dx * i, wy - dy * i
            names, v = cells.at(x, y, z)
            if not (v and ramp_of(names, v)):
                break
            below.append((x, y))
        if all(h == (d, seg) for h, (_, _, seg) in zip(have, lane)) and not below:
            continue
        if not all(_clear(cells, x, y, z) for x, y, _seg in lane):
            blocked += 1
            continue
        for x, y, seg in lane:
            _set_piece(cells, x, y, z, d, seg)
        for x, y in below:
            _set_piece(cells, x, y, z, d, 0)
        changed += 1
    return changed, blocked


def _clear(cells: Cells, x: int, y: int, z: int) -> bool:
    if cells.cell(x // SIDE, y // SIDE) is None:
        return False
    names, v = cells.at(x, y, z)
    if any(names[t].startswith(BLOCKS) or names[t].startswith("blends_natural_02_") for t in (v[1:] if v else ())):
        return False
    above_names, up = cells.at(x, y, z + 1)
    return not (up and DECK in [above_names[t] for t in up[1:]])


def _set_piece(cells: Cells, x: int, y: int, z: int, d: str, piece: int) -> None:
    """Lay ramp piece `piece` (0: none) on the square; a rail across the way comes off."""
    cell = (x // SIDE, y // SIDE)
    header, squares, _ = cells.cell(*cell)
    table = header["names"]
    key = (x % SIDE, y % SIDE, z)
    v = squares.get(key) or [p.NONE_ROOM]
    drop = CROSS["x" if STEP[d][0] else "y"]
    kept = [v[0]] + [t for t in v[1:] if not table[t].startswith("ramps_01_") and table[t] not in drop]
    if piece:
        tile = f"ramps_01_{BASE[d] + piece - 1}"
        if tile not in table:
            table.append(tile)
        kept.append(table.index(tile))
    if len(kept) > 1:
        squares[key] = kept
    else:
        squares.pop(key, None)
    cells.dirty.add(cell)


# Two ends no lane repair could mend, relaid as one straight flight running east off the
# deck (climbing west), a storey in each twenty squares:
#   the footbridge   its north ramp ran into a building ten squares short; the ramp now
#                    turns the corner, east along the open ground
#   the interchange  its two flights came in at 45 degrees, and ramp pieces only join in
#                    straight lines
# deck: the deck's level; rows: the lanes; inside: an x on the deck in every lane;
# old: the box (x0, y0, x1, y1) whose broken ramp pieces come out.
TURNED = {
    "footbridge": {"deck": 1, "rows": (44012, 44013), "inside": 49098, "old": (49095, 44000, 49101, 44011)},
    "interchange": {"deck": 2, "rows": (56309, 56310, 56311, 56312, 56313), "inside": 57508,
                    "old": (57500, 56284, 57545, 56315),
                    # tarmac from the new foot back to the road the old flights came down on
                    "apron": ((57555, 56311), (57560, 56308), (57560, 56298), (57545, 56286))},
}
GRASS = "blends_natural_01_16"
RAILS = ("fencing_01_1", "fencing_01_2", "fencing_01_3")


def turned_lanes(cells: Cells, spec: dict) -> dict | None:
    """{(x, y, z): piece} for the new flight, or None where the deck is not as expected or
    anything stands in the way."""
    top = spec["deck"]
    out = {}
    for y in spec["rows"]:
        x = spec["inside"]
        names, v = cells.at(x, y, top)
        if not (v and DECK in [names[t] for t in v[1:]]):
            return None
        while True:
            names, v = cells.at(x + 1, y, top)
            if not (v and DECK in [names[t] for t in v[1:]]):
                break
            x += 1
        for storey in range(top):
            z = top - 1 - storey
            for i in range(20):
                sx = x + 1 + 20 * storey + i
                if cells.cell(sx // SIDE, y // SIDE) is None:
                    return None
                names, v = cells.at(sx, y, z)
                if any(names[t].startswith(BLOCKS) or names[t].startswith("blends_natural_02_")
                       for t in (v[1:] if v else ())):
                    return None
                out[(sx, y, z)] = 20 - i
    return out


def turned_done(cells: Cells, spec: dict, lanes: dict) -> bool:
    for (x, y, z), piece in lanes.items():
        names, v = cells.at(x, y, z)
        if ramp_of(names, v) != ("W", piece):
            return False
    return True


def turn_ends(cells: Cells, which=None) -> tuple[int, list]:
    """Lay the flights of TURNED. Returns (flights laid, names that could not be)."""
    laid, stuck = 0, []
    for name, spec in (which or TURNED).items():
        if cells.cell(spec["inside"] // SIDE, spec["rows"][0] // SIDE) is None:
            continue
        lanes = turned_lanes(cells, spec)
        if lanes is None:
            stuck.append(name)
            continue
        if turned_done(cells, spec, lanes):
            continue
        x0, y0, x1, y1 = spec["old"]
        for x in range(x0, x1 + 1):                        # the broken flights come out
            for y in range(y0, y1 + 1):
                for z in range(spec["deck"]):
                    names, v = cells.at(x, y, z)
                    r_ = ramp_of(names, v) if v else None
                    if r_ and (x, y, z) not in lanes:
                        _set_piece(cells, x, y, z, r_[0], 0)
        for (x, y, z), piece in sorted(lanes.items()):
            names, v = cells.at(x, y, z)
            if z == 0 and not v:
                _add(cells, x, y, 0, GRASS)
            _set_piece(cells, x, y, z, "W", piece)
            names, up = cells.at(x, y, z + 1)
            if up and (x, y, z + 1) not in lanes:          # nothing hangs over the way
                _strip(cells, x, y, z + 1, RAILS + (DECK,))
        for (x, y, z), _piece in lanes.items():            # rails down both sides, up in the air
            if z >= 1:
                if y == spec["rows"][0]:
                    _add(cells, x, y, z, "fencing_01_1")
                if y == spec["rows"][-1]:
                    _add(cells, x, y + 1, z, "fencing_01_1")
        _apron(cells, spec.get("apron", ()), lanes)
        laid += 1
    return laid, stuck


def _apron(cells: Cells, points: tuple, lanes: dict, half: int = 2) -> None:
    """Tarmac along the points, five wide, on open ground only: never over a ramp, a road,
    water or anything standing."""
    done = set()
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        n = max(abs(bx - ax), abs(by - ay), 1)
        for i in range(n + 1):
            cx, cy = round(ax + (bx - ax) * i / n), round(ay + (by - ay) * i / n)
            for x in range(cx - half, cx + half + 1):
                for y in range(cy - half, cy + half + 1):
                    if (x, y) in done or (x, y, 0) in lanes or cells.cell(x // SIDE, y // SIDE) is None:
                        continue
                    done.add((x, y))
                    names, v = cells.at(x, y, 0)
                    tiles = [names[t] for t in v[1:]] if v else []
                    if all(t.startswith(("blends_natural_01", "blends_grassoverlays")) for t in tiles):
                        cell = (x // SIDE, y // SIDE)
                        cells.cell(*cell)[1].pop((x % SIDE, y % SIDE, 0), None)
                        _add(cells, x, y, 0, DECK)


def _add(cells: Cells, x: int, y: int, z: int, tile: str) -> None:
    cell = (x // SIDE, y // SIDE)
    header, squares, _ = cells.cell(*cell)
    table = header["names"]
    if tile not in table:
        table.append(tile)
    key = (x % SIDE, y % SIDE, z)
    v = list(squares.get(key) or [p.NONE_ROOM])
    if table.index(tile) not in v[1:]:
        v.append(table.index(tile))
    squares[key] = v
    header["lo"], header["hi"] = min(header["lo"], z), max(header["hi"], z)
    cells.dirty.add(cell)


def _strip(cells: Cells, x: int, y: int, z: int, gone: tuple) -> None:
    cell = (x // SIDE, y // SIDE)
    header, squares, _ = cells.cell(*cell)
    key = (x % SIDE, y % SIDE, z)
    v = squares.get(key)
    if not v:
        return
    kept = [v[0]] + [t for t in v[1:] if header["names"][t] not in gone]
    if len(kept) == len(v):
        return
    if len(kept) > 1:
        squares[key] = kept
    else:
        del squares[key]
    cells.dirty.add(cell)


def bridges(cells: Cells, stems) -> list[dict]:
    """Walk every deck: [{at, squares, ends}], ends being the separate ramp feet a walker
    on the ground can climb it from. A bridge needs two."""
    ramps, decks = {}, set()
    for cx, cy in stems:
        header, squares, _ = cells.cell(cx, cy)
        names = header["names"]
        for (x, y, z), v in squares.items():
            w = (cx * SIDE + x, cy * SIDE + y, z)
            r = ramp_of(names, v)
            if r:
                ramps[w] = r
            elif z >= 1 and DECK in [names[t] for t in v[1:]]:
                decks.add(w)
    links = {}

    def join(a, b):
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)

    for (x, y, z), (d, seg) in ramps.items():
        dx, dy = STEP[d]
        if seg < 20 and ramps.get((x + dx, y + dy, z), (None, 0))[1] == seg + 1:
            join((x, y, z), (x + dx, y + dy, z))
        if seg == 20 and (x + dx, y + dy, z + 1) in decks:
            join((x, y, z), (x + dx, y + dy, z + 1))
        if seg == 20 and ramps.get((x + dx, y + dy, z + 1), (None, 0))[1] == 1:
            join((x, y, z), (x + dx, y + dy, z + 1))      # a second storey's ramp
        for ox, oy in ((1, 0), (0, 1)):                    # side by side at the same height
            if ramps.get((x + ox, y + oy, z)) == (d, seg):
                join((x, y, z), (x + ox, y + oy, z))
    for x, y, z in decks:
        for ox, oy in ((1, 0), (0, 1)):
            if (x + ox, y + oy, z) in decks:
                join((x, y, z), (x + ox, y + oy, z))
    seen, out = set(), []
    for start in sorted(decks):
        if start in seen:
            continue
        group, todo = {start}, [start]
        while todo:
            for n in links.get(todo.pop(), ()):
                if n not in group:
                    group.add(n)
                    todo.append(n)
        seen |= group
        feet = {k for k in group if k in ramps and k[2] == 0 and ramps[k][1] == 1}
        ends = []
        for foot in sorted(feet):                          # feet side by side are one end
            near = [e for e in ends if any(abs(foot[0] - a) + abs(foot[1] - b) <= 6 for a, b, _ in e)]
            merged = [foot] + [f for e in near for f in e]
            ends = [e for e in ends if e not in near] + [merged]
        out.append({"at": start, "squares": len(group & decks), "ends": len(ends)})
    return out


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    if write and backup is None:
        print("ramp_tops: --write needs --backup DIR")
        return 2
    if "--cells" in args:
        stems = [tuple(int(v) for v in s.split("_")) for s in args[args.index("--cells") + 1].split(",")]
    else:
        stems = sorted(tuple(int(v) for v in f.stem.split("_")) for f in folder.glob("*.lotheader")
                       if b"ramps_01_" in f.read_bytes())
    cells = Cells(folder)
    for cx, cy in stems:
        cells.cell(cx, cy)
    n = fix(cells, stems)
    print(f"ramp_tops: {n} ramp tops {'given their piece 20' if write else 'stop short of their deck'}")
    lanes, stuck = straighten(cells, stems)
    print(f"ramp_tops: {lanes} uneven ramp lanes {'laid straight' if write else 'to lay straight'}, {stuck} blocked")
    n += lanes
    turned, stuck_ends = turn_ends(cells)
    print(f"ramp_tops: {turned} broken bridge ends {'relaid' if write else 'to relay'} as straight flights"
          + (f"; no room: {', '.join(stuck_ends)}" if stuck_ends else ""))
    n += turned
    # a new level in a chunk with empty ground would have the game clear it (whole_chunks.py)
    import polish_underground as pu
    for cell in sorted(cells.dirty):
        header, squares, _ = cells.cell(*cell)
        pu.whole_ground(header, squares)
    around = sorted({(cx + i, cy + j) for cx, cy in stems for i in (-1, 0, 1) for j in (-1, 0, 1)})
    around = [c for c in around if cells.cell(*c) is not None]   # a long deck runs on into cells with no ramp
    every = bridges(cells, around)                         # as it stands after the fix
    big = [b for b in every if b["squares"] >= 20]
    print(f"ramp_tops: after the fix {sum(b['ends'] >= 2 for b in big)} of {len(big)} decks are climbable "
          f"from two ends, {sum(b['ends'] == 1 for b in big)} from one, {sum(b['ends'] == 0 for b in big)} from none")
    for b in big:
        if b["ends"] < 2:
            print(f"  deck at {b['at']}: {b['squares']} squares, {b['ends']} ends")
    if write:
        cells.save(backup)
    return 0 if write or not n else 1


if __name__ == "__main__":
    sys.exit(main())
