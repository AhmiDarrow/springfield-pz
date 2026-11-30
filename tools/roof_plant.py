"""Rooftop plant on the flat roofs, so they read as roofs and not as bare tar with cubes.

The generator stands only air-conditioning cubes on a flat roof, scattered (knoxbuild
tbx._rooftop). This adds the base game's own roof pieces around them, on tar squares over
a building only, a square in from the edge; nothing already there is moved or taken off:

  duct    from every other cube, a straight run of ducting ending in a fan unit
  pipes   a short run of pipe, one to PIPE_EVERY squares of roof
  vents   a mushroom vent cap, one to VENT_EVERY squares

A roof that already has any of these pieces is left alone, so a second run adds nothing.

    python tools/roof_plant.py <map folder>                          check: counts only
    python tools/roof_plant.py <map folder> --write --backup DIR [--jobs 6] [--cells a,b]
"""
from __future__ import annotations

import collections
import shutil
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF
TAR = "floors_exterior_street_01_16"
CUBES = ("rooftop_furniture_0", "rooftop_furniture_1")
DUCT_X, DUCT_Y = "industry_02_149", "industry_02_148"      # runs east-west, north-south
PIPE_X, PIPE_Y = "industry_02_226", "industry_02_224"
FAN, VENT = "industry_02_150", "rooftop_furniture_22"
MARK = (DUCT_X, DUCT_Y, PIPE_X, PIPE_Y, FAN, VENT)         # any of ours: the roof is done
# floors that are indoors: part of a building over a cell edge has them and no room in this cell's header
INDOOR = ("floors_interior", "location_shop_generic_01_4", "location_restaurant_diner_01_40", "carpentry_02_56")
ROOF_MIN, PIPE_EVERY, VENT_EVERY = 60, 140, 90             # ROOF_MIN: as the generator's


def mix(x: int, y: int, z: int) -> int:
    return ((x * 73856093) ^ (y * 19349663) ^ (z * 83492791)) & 0x7FFFFFFF


def roofs(tar: set) -> list:
    """The tar squares as connected roofs, each [(x, y, z)]."""
    left, out = set(tar), []
    while left:
        stack = [left.pop()]
        roof = []
        while stack:
            x, y, z = stack.pop()
            roof.append((x, y, z))
            for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z)):
                if q in left:
                    left.remove(q)
                    stack.append(q)
        out.append(sorted(roof))
    return sorted(out)


def lay(roof: list, tiles: dict) -> dict:
    """{square: tile to add} for one roof; `tiles` is {square: [names]} of its squares."""
    if len(roof) < ROOF_MIN or any(t in MARK for k in roof for t in tiles[k]):
        return {}
    on = set(roof)
    bare = {k for k in roof if tiles[k] == [TAR]}
    inner = {(x, y, z) for x, y, z in bare
             if all((x + dx, y + dy, z) in on for dx in (-1, 0, 1) for dy in (-1, 0, 1))}
    add: dict = {}

    def free(k, own):
        """Bare, in from the edge, and touching no plant but the run it belongs to."""
        x, y, z = k
        if k not in inner or k in add:
            return False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                q = (x + dx, y + dy, z)
                if q != k and q not in own and (q in add or (q in on and tiles[q] != [TAR])):
                    return False
        return True

    def run(start, step, length, own):
        got = []
        for i in range(length):
            k = (start[0] + step[0] * i, start[1] + step[1] * i, start[2])
            if not free(k, own | set(got)):
                break
            got.append(k)
        return got

    ways = ((1, 0), (-1, 0), (0, 1), (0, -1))
    for cube in (k for k in roof if any(t in CUBES for t in tiles[k])):
        h = mix(*cube)
        if h % 2:
            continue
        for n in range(4):
            step = ways[(h // 2 + n) % 4]
            got = run((cube[0] + step[0], cube[1] + step[1], cube[2]), step, 3 + h % 3, {cube})
            if len(got) >= 3:
                for k in got[:-1]:
                    add[k] = DUCT_X if step[0] else DUCT_Y
                add[got[-1]] = FAN
                break
    order = sorted(inner, key=lambda k: mix(*k))
    want = len(roof) // PIPE_EVERY
    for k in order:
        if not want:
            break
        step = (1, 0) if mix(*k) % 2 else (0, 1)
        got = run(k, step, 3, set())
        if len(got) == 3:
            add.update({q: PIPE_X if step[0] else PIPE_Y for q in got})
            want -= 1
    want = max(1, len(roof) // VENT_EVERY)
    for k in order:
        if not want:
            break
        if free(k, set()):
            add[k] = VENT
            want -= 1
    return add


def plant(header: dict, squares: dict) -> int:
    names = header["names"]
    if TAR not in names:
        return 0
    inside = {(x, y, r["z"] + 1) for r in header["rooms"] if r["z"] >= 0
              for rx, ry, rw, rh in r["rects"] for x in range(rx, rx + rw) for y in range(ry, ry + rh)}
    tar = names.index(TAR)
    indoor = {i for i, n in enumerate(names) if n.startswith(INDOOR)}
    tiles = {}
    for k, v in squares.items():             # a roof stands over a building: bridge decks do not
        if k[2] >= 1 and v[0] == NONE and tar in v[1:]:
            under = squares.get((k[0], k[1], k[2] - 1), [NONE])[1:]
            if k in inside or any(t in indoor for t in under):
                tiles[k] = [names[t] for t in v[1:]]
    lookup = {n: i for i, n in enumerate(names)}
    added = 0
    for roof in roofs(set(tiles)):
        for k, tile in sorted(lay(roof, tiles).items()):
            if tile not in lookup:
                lookup[tile] = len(names)
                names.append(tile)
            squares[k] = list(squares[k]) + [lookup[tile]]
            added += 1
    return added


def do_cell(job) -> collections.Counter:
    folder, stem, write, backup = job
    head, pack = Path(folder) / f"{stem}.lotheader", Path(folder) / f"world_{stem}.lotpack"
    if TAR.encode() + b"\n" not in head.read_bytes():
        return collections.Counter()
    header = p.read_header(head)
    if header["hi"] < 1:
        return collections.Counter()
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    added = plant(header, squares)
    if added and write:
        out = Path(backup)
        out.mkdir(parents=True, exist_ok=True)
        for f in (head, pack):
            if not (out / f.name).exists():
                shutil.copy2(f, out / f.name)
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / pack.name
            p.write_pack(new, version, header["lo"], header["hi"], squares)
            pack.write_bytes(new.read_bytes())            # in place: the test server's copy is a hard link
        head.write_bytes(p.write_header(header))
    return collections.Counter(pieces=added, cells=int(bool(added)))


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = args[args.index("--backup") + 1] if "--backup" in args else None
    if write and backup is None:
        print("roof_plant: --write needs --backup DIR")
        return 2
    only = set(args[args.index("--cells") + 1].split(",")) if "--cells" in args else None
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 6
    work = [(str(folder), f.stem, write, backup) for f in sorted(folder.glob("*.lotheader"))
            if only is None or f.stem in only]
    total: collections.Counter = collections.Counter()
    with Pool(jobs) as pool:
        for got in pool.imap_unordered(do_cell, work, chunksize=20):
            total.update(got)
    print(f"roof_plant: {total['pieces']} pieces {'set' if write else 'to set'} on the roofs of {total['cells']} cells")
    return 0 if write or not total["pieces"] else 1


if __name__ == "__main__":
    sys.exit(main())
