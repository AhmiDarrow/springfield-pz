"""The parks: a name on the map and nothing under it.

KnoxMap paints a park as ground and names it; nothing a park has stands there (installed
map 2026-11-25: of the places with park-like names, one had a piece of park equipment
nearby, and many had no stored ground at all, so the game grew wild land). This builds on
the open ground by each park's label, in the game's own tiles:

  park       four by three chunks of lawn: a loop walk and a cross walk, benches facing
             them, a playground (slide, merry-go-round, swings), flowerbeds where the
             walks meet, a bin, and shade trees round the edge; mirrored by place
  cemetery   only where no headstone stands near its label: rows of headstones either
             side of a walk

  pocket     where the full park will not fit: two by two chunks, a cross walk, two
             benches, a merry-go-round, flowers and trees
  diamond    a ball field by a baseball or softball label with no building near it: lawn,
             a dirt infield, a chain backstop behind home plate and bleacher benches
  pitch      the same for a bare stadium or soccer label: lawn, benches down both sides

A site is taken only where every square is open ground: no building, paving, water, fence
or anything on a level above or below. Whole chunks are stored, so the game grows nothing
wild among the benches. A site already built (a park piece or a headstone near the label)
is left, so a second run does nothing.

    python tools/make_parks.py <map folder>                     check: lists what it would build
    python tools/make_parks.py <map folder> --write --backup DIR
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import ramp_tops as r  # noqa: E402

W, H = 32, 24                     # four by three chunks
REACH = 6                         # chunks either way from the label's chunk
LAWN = ("blends_natural_01_16", "blends_natural_01_21", "blends_natural_01_22", "blends_natural_01_23")
WALK = "floors_exterior_tilesandstone_01_1"
OPEN = ("blends_natural_01", "blends_grassoverlays", "vegetation", "e_", "d_", "f_", "t_")
TREES = tuple(f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11))
FLOWERS = tuple(f"vegetation_ornamental_01_{i}" for i in range(16, 24))
BIN = "trashcontainers_01_21"
BIRD_BATH = "vegetation_ornamental_01_50"
BENCH_S = ("furniture_seating_outdoor_01_0", "furniture_seating_outdoor_01_1")     # west, east half
BENCH_N = ("furniture_seating_outdoor_01_4", "furniture_seating_outdoor_01_5")
SLIDE = ((0, 0, "location_community_park_01_17"), (0, 1, "location_community_park_01_16"))
ROUNDABOUT = ((0, 0, "location_community_park_01_23"), (1, 0, "location_community_park_01_22"),
              (0, 1, "location_community_park_01_20"), (1, 1, "location_community_park_01_21"))
# A swing set as the base game stands it (Muldraugh cells 10_22, 10_55, 11_27): an end frame
# two squares deep at each end, the bar between, and the far end's square holding seat and leg.
_SW = "location_community_park_01_{}".format
SWINGS = ((0, 0, (_SW(1),)), (0, 1, (_SW(0),)), (1, 0, (_SW(3),)), (2, 0, (_SW(4),)),
          (3, 0, (_SW(2), _SW(1))), (3, 1, (_SW(0),)))
OLD_SWINGS = tuple(_SW(i) for i in range(5))      # the straight line first laid: no far end
DIRT = "blends_natural_01_64"
BACKSTOP_W, BACKSTOP_N = "fencing_01_58", "fencing_01_57"     # chain link
SIZE = {"park": (W, H), "cemetery": (W, H), "pocket": (16, 16), "green": (8, 8), "diamond": (32, 32), "pitch": (W, H)}
SPORT = re.compile(r"Baseball|Softball|Ball ?[Ff]ield|Diamond|Soccer|Stadium|Intramural|Coryell Field")
GRAVES = tuple(f"location_community_cemetary_01_{i}" for i in (0, 2, 4, 8, 0, 2, 4, 11))
BUILT = {"park": ("location_community_park_01_", "vegetation_ornamental_01_50"), "cemetery": ("location_community_cemetary_01_",)}
NOT_PARKS = re.compile(r"Mobile|Trailer|Industrial|Office|Business|Parkway|\bRV\b|Roller|Cent(er|re)|Square|Ball\s?park")


def mix(x: int, y: int) -> int:
    return ((x * 73856093) ^ (y * 19349663)) & 0x7FFFFFFF


def sites(annotations: str) -> list[tuple[str, str, int, int]]:
    """[(kind, name, x, y)] from the map's place labels."""
    out = []
    for m in re.finditer(r'addUntranslatedText\("([^"]*)", "text-place", (-?[\d.]+), (-?[\d.]+)\)', annotations):
        name, x, y = m[1], int(float(m[2])), int(float(m[3]))
        if "Cemetery" in name:
            out.append(("cemetery", name, x, y))
        elif re.search(r"\bPark\b|Playground", name) and not NOT_PARKS.search(name):
            out.append(("park", name, x, y))
    return out


def sport_sites(annotations: str) -> list[tuple[str, str, int, int]]:
    """[(diamond or pitch, name, x, y)] from every label that names a sports ground."""
    out = []
    for m in re.finditer(r'addUntranslatedText\("([^"]*)", "[^"]*", (-?[\d.]+), (-?[\d.]+)\)', annotations):
        name = m[1]
        if SPORT.search(name):
            pitch = re.search("Soccer|Stadium", name) and not re.search("Baseball|Softball", name)
            out.append(("pitch" if pitch else "diamond", name, int(float(m[2])), int(float(m[3]))))
    return out


def walls_near(cells, x: int, y: int, reach: int = 40) -> bool:
    for dy in range(-reach, reach + 1, 2):
        for dx in range(-reach, reach + 1, 2):
            names, v = cells.at(x + dx, y + dy, 0)
            if v and any(names[t].startswith("walls_") for t in v[1:]):
                return True
    return False


def sports_built(cells, x: int, y: int) -> bool:
    """A sports ground built here before: an outdoor bench of the kind this lays, as far
    from the label as a site can lie."""
    reach = REACH * 8 + W
    for cx in range((x - reach) // r.SIDE, (x + reach) // r.SIDE + 1):
        for cy in range((y - reach) // r.SIDE, (y + reach) // r.SIDE + 1):
            cell = cells.cell(cx, cy)
            if cell is None or BENCH_N[0] not in cell[0]["names"]:
                continue
            mark = cell[0]["names"].index(BENCH_N[0])
            if any(z == 0 and mark in v[1:] and abs(cx * r.SIDE + lx - x) <= reach
                   and abs(cy * r.SIDE + ly - y) <= reach for (lx, ly, z), v in cell[1].items()):
                return True
    return False


def plan(kind: str, ox: int, oy: int) -> dict:
    """{(dx, dy): tile or None} over the site; None is plain lawn."""
    width, height = SIZE[kind]
    out = {(x, y): None for x in range(width) for y in range(height)}
    flip = mix(ox, oy) & 1
    taken = set()

    def put(x, y, tile):
        out[(x, y)] = tile
        taken.add((x, y))

    mid_x, mid_y = W // 2, H // 2
    if kind == "diamond":                                    # home plate toward the south-west corner
        hx, hy = 6, height - 7
        for y in range(height):
            for x in range(width):
                east, north = x - hx, hy - y
                if (0 <= east <= 12 and 0 <= north <= 12) or east * east + north * north <= 9:
                    if not (3 <= east <= 9 and 3 <= north <= 9):
                        put(x, y, DIRT)                      # the base paths; grass inside them
        put(hx + 6, hy - 6, DIRT)                            # the mound
        for i in range(-3, 6):
            put(hx + i, hy + 5, BACKSTOP_N)                  # the backstop, behind home
            put(hx - 4, hy - i + 1, BACKSTOP_W)
        for x in range(hx, hx + 9, 3):
            for i, half in enumerate(BENCH_N):
                put(x + i, hy + 3, half)
        put(hx + 11, hy + 3, BIN)
        return out
    if kind == "pitch":
        for x in range(4, width - 5, 5):
            for i, half in enumerate(BENCH_S):
                put(x + i, 1, half)
            for i, half in enumerate(BENCH_N):
                put(x + i, height - 2, half)
        put(1, 1, BIN)
        put(width - 2, height - 2, BIN)
        return out
    if kind == "green":                                      # a corner green, where little is open
        for i, half in enumerate(BENCH_S):
            put(3 + i, 2, half)
        put(2, 2, BIN)
        put(5, 4, BIRD_BATH)                                 # also how a green built before is known
        for x, y in ((3, 4), (4, 4)):
            put(x, y, FLOWERS[mix(ox + x, oy + y) % len(FLOWERS)])
        for x, y in ((1, 1), (6, 1), (1, 6), (6, 6)):
            put(x, y, TREES[mix(oy + y, ox + x) % len(TREES)])
        return out
    if kind == "pocket":
        for i in range(width):
            put(i, 7, WALK)
            put(7, i, WALK)
        for i, half in enumerate(BENCH_S):
            put(3 + i, 5, half)
        for i, half in enumerate(BENCH_N):
            put(10 + i, 9, half)
        for dx, dy, tile in ROUNDABOUT:
            put(10 + dx, 3 + dy, tile)
        put(6, 5, BIN)
        for x, y in ((6, 6), (8, 8), (8, 6), (6, 8)):
            put(x, y, FLOWERS[mix(ox + x, oy + y) % len(FLOWERS)])
        for x, y in ((1, 1), (4, 2), (1, 12), (5, 13), (12, 13), (14, 1), (3, 10), (14, 11)):
            put(x, y, TREES[mix(oy + y, ox + x) % len(TREES)])
        return out
    if kind == "cemetery":
        for y in range(H):
            put(mid_x, y, WALK)
            put(mid_x - 1, y, WALK)
        for y in range(3, H - 2, 3):
            for x in range(3, W - 2, 3):
                if abs(x - mid_x) > 2 and mix(ox + x, oy + y) % 9:        # a gap here and there
                    put(x, y, GRAVES[mix(oy + y, ox + x) % len(GRAVES)])
        return out
    for x in range(3, W - 3):                                    # the loop and the cross walk
        for y in (3, 4, H - 5, H - 4):
            put(x, y, WALK)
    for y in range(3, H - 3):
        for x in (3, 4, mid_x - 1, mid_x, W - 5, W - 4):
            put(x, y, WALK)
    for x in (7, W - 10):                                        # benches facing the walks
        for i, half in enumerate(BENCH_S):
            put(x + i, 2, half)
        for i, half in enumerate(BENCH_N):
            put(x + i, H - 3, half)
    put(6, 2, BIN)
    px = 7 if flip else mid_x + 2                                # the playground, in one half
    for dx, dy, tile in SLIDE:
        put(px + dx + 1, 8 + dy, tile)
    for dx, dy, tile in ROUNDABOUT:
        put(px + dx + 5, 8 + dy, tile)
    for dx, dy, tile in SWINGS:
        put(px + dx + 2, 14 + dy, tile)
    for x, y in ((mid_x - 3, 2), (mid_x + 2, 2), (mid_x - 3, H - 3), (mid_x + 2, H - 3)):
        put(x, y, FLOWERS[mix(ox + x, oy + y) % len(FLOWERS)])
    other = (mid_x + 1, W - 5) if flip else (5, mid_x - 1)       # shade trees: the quiet half and the edge
    for y in range(H):
        for x in range(W):
            edge = x in (0, 1, W - 2, W - 1) or y in (0, H - 1)
            quiet = other[0] + 1 <= x < other[1] - 1 and 7 <= y < H - 7
            if (x, y) not in taken and (edge or quiet) and mix(ox + x, oy + y) % (4 if edge else 11) == 0 \
                    and not any(out.get((x + i, y + j)) in TREES for i in (-1, 0, 1) for j in (-1, 0, 1)):
                put(x, y, TREES[mix(oy + y, ox + x) % len(TREES)])
    return out


def open_ground(cells: r.Cells, x: int, y: int) -> bool:
    if cells.cell(x // r.SIDE, y // r.SIDE) is None:
        return False
    for z in (1, -1, -2, -3):
        _n, v = cells.at(x, y, z)
        if v and len(v) > 1:
            return False
    names, v = cells.at(x, y, 0)
    return v is None or (v[0] == p.NONE_ROOM and all(names[t].startswith(OPEN) for t in v[1:]))


def has_already(cells: r.Cells, kind: str, x: int, y: int, reach: int = REACH * 8 + W) -> bool:   # as far as a site can lie
    marks = BUILT[kind]
    for cx in range((x - reach) // r.SIDE, (x + reach) // r.SIDE + 1):
        for cy in range((y - reach) // r.SIDE, (y + reach) // r.SIDE + 1):
            cell = cells.cell(cx, cy)
            if cell is None or not any(n.startswith(marks) for n in cell[0]["names"]):
                continue
            names, squares = cell[0]["names"], cell[1]
            for (lx, ly, z), v in squares.items():
                if z == 0 and abs(cx * r.SIDE + lx - x) <= reach and abs(cy * r.SIDE + ly - y) <= reach \
                        and any(names[t].startswith(marks) for t in v[1:]):
                    return True
    return False


def find_site(cells: r.Cells, x: int, y: int, taken: set, kind: str = "park") -> tuple[int, int] | None:
    """The north-west square of the nearest open block of whole chunks of the kind's size."""
    width, height = SIZE[kind]
    c0x, c0y = (x - width // 2) // 8, (y - height // 2) // 8
    order = sorted(((i, j) for i in range(-REACH, REACH + 1) for j in range(-REACH, REACH + 1)),
                   key=lambda d: (d[0] ** 2 + d[1] ** 2, d))
    for i, j in order:
        ox, oy = (c0x + i) * 8, (c0y + j) * 8
        chunks = {(ox // 8 + a, oy // 8 + b) for a in range(width // 8) for b in range(height // 8)}
        if chunks & taken:
            continue
        if all(open_ground(cells, ox + a, oy + b) for a in range(0, width, 4) for b in range(0, height, 4)) and all(
                open_ground(cells, ox + a, oy + b) for a in range(width) for b in range(height)):
            taken |= chunks
            return ox, oy
    return None


def build(cells: r.Cells, kind: str, ox: int, oy: int) -> None:
    for (dx, dy), tile in plan(kind, ox, oy).items():
        wx, wy = ox + dx, oy + dy
        cell = (wx // r.SIDE, wy // r.SIDE)
        header, squares, _ = cells.cell(*cell)
        table = header["names"]

        def tid(name):
            if name not in table:
                table.append(name)
            return table.index(name)

        lawn = LAWN[mix(wx, wy) % len(LAWN)]
        floor = tile if tile in (WALK, DIRT) else lawn
        stack = [p.NONE_ROOM, tid(floor)]
        if tile and tile not in (WALK, DIRT):
            stack += [tid(t) for t in ((tile,) if isinstance(tile, str) else tile)]
        squares[(wx % r.SIDE, wy % r.SIDE, 0)] = stack
        cells.dirty.add(cell)


def mend_swings(cells: r.Cells, stems) -> int:
    """The straight five-piece line becomes the base game's set. Returns the sets mended."""
    mended = 0
    for cx, cy in stems:
        header, squares, _ = cells.cell(cx, cy)
        names = header["names"]
        if OLD_SWINGS[0] not in names:
            continue

        def has(x, y, tile):
            names_, v = cells.at(x, y, 0)
            return bool(v) and tile in [names_[t] for t in v[1:]]

        heads = [(cx * r.SIDE + x, cy * r.SIDE + y) for (x, y, z), v in squares.items()
                 if z == 0 and names.index(OLD_SWINGS[0]) in v[1:]]
        for x, y in sorted(heads):
            if not all(has(x + i, y, OLD_SWINGS[i]) for i in range(5)):
                continue                                   # not the old line
            for i in range(5):
                _retile(cells, x + i, y, OLD_SWINGS, ())
            for dx, dy, tiles in SWINGS:
                _retile(cells, x + dx, y + dy, OLD_SWINGS, tiles)
            mended += 1
    return mended


def _retile(cells: r.Cells, x: int, y: int, gone: tuple, add: tuple) -> None:
    cell = (x // r.SIDE, y // r.SIDE)
    header, squares, _ = cells.cell(*cell)
    table = header["names"]
    key = (x % r.SIDE, y % r.SIDE, 0)
    v = squares[key]
    out = [v[0]] + [t for t in v[1:] if table[t] not in gone]
    for tile in add:
        if tile not in table:
            table.append(tile)
        out.append(table.index(tile))
    squares[key] = out
    cells.dirty.add(cell)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    if write and backup is None:
        print("make_parks: --write needs --backup DIR")
        return 2
    labels = folder / "worldmap-annotations.lua"
    if not labels.exists():
        print(f"make_parks: no worldmap-annotations.lua in {folder}")
        return 0
    cells = r.Cells(folder)
    text = labels.read_text(encoding="utf-8")
    todo = sites(text) + sport_sites(text)
    taken: set = set()
    built = {k: [] for k in SIZE}
    already, no_room = 0, []
    for kind, name, x, y in todo:
        if kind in ("diamond", "pitch"):
            # only where the label has nothing: no building by it, no ground built here before
            if walls_near(cells, x, y) or sports_built(cells, x, y):
                already += 1
                continue
            sizes = (kind,)
        else:
            if has_already(cells, kind, x, y):
                already += 1
                continue
            sizes = ("park", "pocket", "green") if kind == "park" else (kind,)
        for size in sizes:
            spot = find_site(cells, x, y, taken, size)
            if spot is not None:
                build(cells, size, *spot)
                built[size].append((name, spot))
                break
        else:
            no_room.append(name)
    lined = [tuple(int(v) for v in f.stem.split("_")) for f in sorted(folder.glob("*.lotheader"))
             if (OLD_SWINGS[0] + "\n").encode() in f.read_bytes()]
    mended = mend_swings(cells, lined)
    if mended:
        print(f"make_parks: {mended} swing sets {'mended' if write else 'to mend'}")
    verb = "built" if write else "to build"
    counts = ", ".join(f"{len(v)} {k}" for k, v in built.items())
    print(f"make_parks: {len(todo)} park, cemetery and sports labels; {verb}: {counts}; "
          f"{already} left as they are; {len(no_room)} with no open ground: {', '.join(no_room[:20])}")
    for kind in built:
        for name, spot in built[kind]:
            print(f"  {kind}: {name} at {spot[0]},{spot[1]}")
    if write:
        cells.save(backup)
        return 0
    return 1 if mended or any(built.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
