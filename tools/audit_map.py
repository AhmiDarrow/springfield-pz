"""Read every lot cell once and list what is wrong on the ground, city-wide.

    py -3 -I tools/audit_map.py                 all cells, 20 processes, writes output/audit/
    py -3 -I tools/audit_map.py --cells 155_160 155_161
    py -3 -I tools/audit_map.py --list cells.txt      cell names, one per line

Finds:
  credit     KnoxMap's credit ("KNOXMAP" / "BY EUCLID80TR") spelled in asphalt
             on a lawn near each generated map's first start house
             (knoxbuild/credit_ground.py; one per KnoxMap run)
  orphans    walls, doors, windows and roof pieces at ground level or above
             with no room on or beside them: what is left of a building after
             its rooms went (restamping, gap repairs)
  starts     spawn points that are not in a home (bedroom, living room,
             kitchen ...), where vanilla puts every start, or not in the
             town their file is for (spawn_<town>.lua; spawnpoints.lua is
             the city, and so is Battlefield on the metro map)

Results go to output/audit/audit.json and are printed as a summary.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "audit"
NONE = 0xFFFFFFFF
BUILDING = ("walls_exterior", "walls_interior", "fixtures_doors_01", "fixtures_doors_02", "fixtures_windows",
            "fixtures_doors_frames", "roofs_", "walls_exterior_roofs")
HOME_ROOMS = {"bedroom", "livingroom", "kitchen", "bathroom", "hall", "diningroom", "closet", "laundry",
              "kidsbedroom", "office", "den", "garage"}
STREET = ("blends_street", "floors_exterior_street")

# knoxbuild/credit_ground.py's 3 x 5 font, the letters of the credit only.
FONT = {
    "K": ("# #", "# #", "## ", "# #", "# #"), "N": ("## ", "# #", "# #", "# #", "# #"),
    "O": ("###", "# #", "# #", "# #", "###"), "X": ("# #", "# #", " # ", "# #", "# #"),
    "M": ("# #", "###", "###", "# #", "# #"), "A": ("###", "# #", "###", "# #", "# #"),
    "P": ("###", "# #", "###", "#  ", "#  "),
}


def word(text: str, scale: int) -> np.ndarray:
    cols = []
    for ch in text:
        g = np.array([[c == "#" for c in row] for row in FONT[ch]], dtype=bool)
        cols += [g, np.zeros((5, 1), dtype=bool)]
    line = np.concatenate(cols[:-1], axis=1)
    return np.kron(line, np.ones((scale, scale), dtype=bool))


TEMPLATES = {s: word("KNOXMAP", s) for s in (2, 1)}
MATCH = 0.85     # share of the letter box that must agree with the lettering
CLEAR = 0.10     # most of the one-tile ring round it may be asphalt


def tile_props() -> dict[str, set[str]]:
    """Sprite name -> the property keys its tile definition sets (vanilla)."""
    text = p.TILES.read_text(encoding="latin-1")
    out = {}
    for m in re.finditer(r"//\s*(\S+)\s*\n\s*tile\s*\{(.*?)\n\s*\}", text, re.S):
        out[m.group(1)] = set(re.findall(r"\n\s*(\w+)\s*=", m.group(2)))
    return out


HOP = {"HoppableN", "HoppableW", "TallHoppableN", "TallHoppableW"}
WALL = {"WallN", "WallW", "WallNW", "WallSE", "WallNTrans", "WallWTrans", "WallNWTrans",
        "DoorWallN", "DoorWallW", "doorN", "doorW", "windowN", "windowW"}
_PROPS = None


def kind_of(name: str) -> str | None:
    """'roof', 'wall' (a building's wall, door or window), or None (fences and the rest)."""
    global _PROPS
    if name.startswith(("roofs_", "walls_exterior_roofs")):
        return "roof"
    if not name.startswith(BUILDING):
        return None
    if _PROPS is None:
        _PROPS = tile_props()
    keys = _PROPS.get(name, set())
    if keys & HOP or name.startswith("fencing_"):
        return None
    return "wall" if keys & WALL or name.startswith(("fixtures_doors", "fixtures_windows")) else None


def load(folder: Path, cx: int, cy: int):
    hp = folder / f"{cx}_{cy}.lotheader"
    if not hp.exists():
        return None
    h = p.read_header(hp)
    sq = p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    sq.pop("__version__", None)
    return h, sq


def street_mask(cell, pad: int = 0) -> np.ndarray:
    m = np.zeros((256, 256), dtype=bool)
    if cell is None:
        return m
    h, sq = cell
    street = {i for i, n in enumerate(h["names"]) if n.startswith(STREET)}
    for (x, y, z), v in sq.items():
        if z == 0 and v and len(v) > 1 and v[1] in street:
            m[y, x] = True
    return m


def find_credit(folder: Path, cx: int, cy: int, here) -> list:
    """KNOXMAP in asphalt with a clear ring round it, starting in this cell."""
    big = np.zeros((512, 512), dtype=bool)
    big[:256, :256] = street_mask(here)
    if not big.any():
        return []
    for (dx, dy) in ((1, 0), (0, 1), (1, 1)):
        nb = load(folder, cx + dx, cy + dy)
        big[dy * 256:(dy + 1) * 256, dx * 256:(dx + 1) * 256] = street_mask(nb)
    hits = []
    taken = np.zeros_like(big)
    sat = np.zeros((513, 513), dtype=np.int32)
    sat[1:, 1:] = big.astype(np.int32).cumsum(0).cumsum(1)

    def total(y0, x0, h, w):
        return sat[y0 + h, x0 + w] - sat[y0, x0 + w] - sat[y0 + h, x0] + sat[y0, x0]

    for scale, t in TEMPLATES.items():
        th, tw = t.shape
        ring = np.ones((th + 2, tw + 2), dtype=bool)
        ring[1:-1, 1:-1] = False
        # Every box whose top-left is in this cell, at once: about as much
        # asphalt as the lettering, and little in the ring round it.
        ys, xs = np.mgrid[1:257, 1:257]
        ok = (ys + th + 1 <= 512) & (xs + tw + 1 <= 512)
        ys, xs = ys[ok], xs[ok]
        inner = total(ys, xs, th, tw)
        outer = total(ys - 1, xs - 1, th + 2, tw + 2) - inner
        n = int(t.sum())
        pick = (np.abs(inner - n) <= n * (1 - MATCH)) & (outer <= ring.sum() * CLEAR)
        # A later edit may have eaten part of the lettering, so it is scored,
        # not matched exactly.
        for y, x in zip(ys[pick], xs[pick]):
            if True:
                if taken[y, x]:
                    continue
                box = big[y:y + th, x:x + tw]
                if (box == t).mean() < MATCH or box[t].mean() < MATCH:
                    continue
                around = big[y - 1:y + th + 1, x - 1:x + tw + 1][ring]
                if around.mean() > CLEAR:
                    continue
                x, y = int(x), int(y)
                hits.append({"x": cx * 256 + x, "y": cy * 256 + y, "scale": scale, "w": tw, "h": th,
                             "score": round(float((box == t).mean()), 3)})
                taken[y:y + th, x:x + tw] = True
    return hits


TILE_DIRS = (p.TILES.parent,)
TILE_LOTS = None    # the map folder whose .tiles files count too; main() sets it (else p.LIVE)
_KNOWN = None


def known_sprites() -> set[str]:
    """Every sprite name a loaded tile definition gives: vanilla's and this mod's .tiles files."""
    global _KNOWN
    if _KNOWN is not None:
        return _KNOWN
    import struct
    names = set()
    # The mod's own tile definitions: beside the installed map's media folder, or
    # beside a working copy of the map (output/work holds copies of them).
    files = list(p.TILES.parent.glob("*.tiles"))
    lots = TILE_LOTS
    if lots is None:
        try:
            lots = p.LIVE
        except SystemExit:      # no SPRINGFIELD_LOTS (a worker of an explicit --lots run): vanilla only
            lots = None
    for folder in ({lots.parents[1], lots.parent} if lots is not None else ()):
        files += list(folder.glob("*.tiles"))
    for f in files:
        d = f.read_bytes()
        if d[:4] != b"tdef":
            continue
        pos = 4
        _v, n = struct.unpack_from("<ii", d, pos)
        pos += 8
        for _ in range(n):
            j = d.index(b"\n", pos)
            sheet = d[pos:j].decode("latin-1")
            pos = d.index(b"\n", j + 1) + 1
            _c, _r, _id, total = struct.unpack_from("<iiii", d, pos)
            pos += 16
            for i in range(total):
                (k,) = struct.unpack_from("<i", d, pos)
                pos += 4
                for _ in range(k * 2):
                    pos = d.index(b"\n", pos) + 1
                names.add(f"{sheet}_{i}")
    # Names the game makes at run time (jumbo_tree_01_0 ...): vanilla's lots use them.
    cache = OUT / "vanilla_names.json"
    # An empty cache is never right (full post run 2026-11-22: the hub's was empty, so the
    # final audit called vanilla's jumbo_tree_01_0 unknown): read vanilla again.
    if not cache.exists() or not json.loads(cache.read_text(encoding="utf-8")):
        OUT.mkdir(parents=True, exist_ok=True)
        seen = set()
        for hp in p.VANILLA.glob("*.lotheader"):
            seen.update(p.read_header(hp)["names"])
        if not seen:
            raise SystemExit(f"no vanilla lot names in {p.VANILLA}")
        cache.write_text(json.dumps(sorted(seen)), encoding="utf-8")
    names.update(json.loads(cache.read_text(encoding="utf-8")))
    _KNOWN = names
    return names


FURNITURE = ("furniture_", "appliances_", "fixtures_bathroom", "fixtures_sinks", "recreational_",
             "crafted_", "carpentry_01", "lighting_indoor")
_FLOORS = None


def is_floor(name: str) -> bool:
    """A tile the game stands on: its definition sets solidfloor (or it is one of
    the cave floors the underground tools lay, carpentry_02_056)."""
    global _FLOORS
    if _FLOORS is None:
        if _PROPS is None:
            kind_of("walls_exterior_house_01_0")
        _FLOORS = {n for n, keys in _PROPS.items() if "solidfloor" in keys or "FloorMaterial" in keys}
    return name in _FLOORS or name.startswith(("blends_natural", "blends_street", "carpentry_02_05"))


MARGIN = 4


def room_squares(folder: Path, cx: int, cy: int, h) -> dict:
    """(x, y, z) in this cell's frame -> (source cell, room index), for every
    room rectangle square within MARGIN of the cell. A building across a cell
    edge keeps its rooms in one cell's header with coordinates past 0..255,
    so the eight neighbours' headers are read too."""
    out = {}
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx == dy == 0:
                hh = h
            else:
                hp = folder / f"{cx + dx}_{cy + dy}.lotheader"
                if not hp.exists():
                    continue
                hh = p.read_header(hp)
            for ri, r in enumerate(hh["rooms"]):
                for (x, y) in p.cells_of(r["rects"]):
                    X, Y = x + dx * 256, y + dy * 256
                    if -MARGIN <= X < 256 + MARGIN and -MARGIN <= Y < 256 + MARGIN:
                        out.setdefault((X, Y, r["z"]), []).append((dx, dy, ri))
    return out


def inside_cell(key) -> bool:
    return 0 <= key[0] < 256 and 0 <= key[1] < 256


def integrity(h, sq, cx, cy, rooms_here) -> dict:
    """Room data, unknown sprites, floating objects for one cell."""
    names = h["names"]
    known = known_sprites()
    used = Counter()
    for v in sq.values():
        if v:
            used.update(v[1:])
    unknown = Counter({names[i]: c for i, c in used.items() if i < len(names) and names[i] not in known})
    bad_index = sum(c for i, c in used.items() if i >= len(names))
    # Room squares of this cell, from its own and its neighbours' rectangles.
    rect_room = {k: v for k, v in rooms_here.items() if inside_cell(k)}
    overlap = sum(len(v) - 1 for v in rect_room.values() if len(v) > 1)
    pack_not_rect = rect_not_pack = no_floor = 0
    floating = 0
    floored = set()
    for (x, y, z), v in sq.items():
        if not v:
            continue
        tiles = [names[i] for i in v[1:] if i < len(names)]
        if any(is_floor(t) for t in tiles):
            floored.add((x, y, z))
        if v[0] != NONE and (x, y, z) not in rect_room:
            pack_not_rect += 1
        if z >= 1 and (x, y, z) not in floored and any(t.startswith(FURNITURE) for t in tiles):
            # Furniture in the air: no floor here and none under it.
            below = sq.get((x, y, z - 1))
            if not below or not any(is_floor(names[i]) for i in below[1:] if i < len(names)):
                floating += 1
    room_squares = set(rect_room) | {k for k, v in sq.items() if v and v[0] != NONE}
    for key in room_squares:
        if key[2] >= 0 and key not in floored:
            no_floor += 1
    for key, srcs in rect_room.items():
        if all(s[:2] != (0, 0) for s in srcs):
            continue  # a neighbour's room: its own pack marks are not kept here
        v = sq.get(key)
        if not v or v[0] == NONE:
            rect_not_pack += 1
    empty_buildings = sum(1 for ids in h["buildings"] if not ids)
    return {"unknown": dict(unknown), "bad_index": bad_index, "room_overlap": overlap,
            "room_square_not_in_rects": pack_not_rect, "rect_square_not_marked": rect_not_pack,
            "room_square_no_floor": no_floor, "floating_objects": floating, "empty_buildings": empty_buildings,
            "rooms": len(h["rooms"]), "buildings": len(h["buildings"])}


def audit_cell(args):
    folder, cx, cy = args
    here = load(folder, cx, cy)
    if here is None:
        return None
    h, sq = here
    names = h["names"]
    kinds = {i: kind_of(n) for i, n in enumerate(names)}
    rooms_here = room_squares(folder, cx, cy, h)
    orphans = []
    if any(kinds.values()):
        # A square is in a room if the pack marks it or a header room rectangle
        # covers it (vanilla often leaves the pack's room number empty), its
        # own cell's or a neighbour's.
        roomed = {k for k, v in sq.items() if v and v[0] != NONE}
        roomed.update(rooms_here)
        for (x, y, z), v in sq.items():
            if z < 0 or not v or (x, y, z) in roomed:
                continue
            ks = {kinds.get(i) for i in v[1:]} - {None}
            if not ks:
                continue
            # A building's east and south walls sit on the square outside it;
            # a roof sits a level above its top rooms and overhangs them.
            if "wall" in ks and any((x + dx, y + dy, z) in roomed for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                continue
            if ks == {"roof"} and any((x + dx, y + dy, zz) in roomed for dx in range(-3, 4)
                                      for dy in range(-3, 4) for zz in (z, z - 1)):
                continue
            orphans.append([cx * 256 + x, cy * 256 + y, z, [names[i] for i in v[1:] if i < len(names)]])
    credit = find_credit(folder, cx, cy, here)
    return {"cell": [cx, cy], "orphans": orphans, "credit": credit, "integrity": integrity(h, sq, cx, cy, rooms_here)}


def start_town(file_name: str) -> str:
    """The town key a spawn file's starts belong in: 'city' for spawnpoints.lua."""
    stem = Path(file_name).stem
    key = stem[len("spawn_"):] if stem.startswith("spawn_") else "city"
    if key == "spawnpoints" or (key == "battlefield" and p.lots_target.is_metro()):
        return "city"
    return key


def town_here(x: int, y: int) -> str:
    """The town key whose box holds live tile x, y, else 'city' (tools/lots_target.py)."""
    t = p.lots_target.town_at(x, y, include_caverns=False)
    return t.key if t else "city"


def starts(folder: Path) -> list:
    out = []
    for f in sorted(folder.glob("spawn*.lua")):
        if "regions" in f.name:
            continue
        for x, y in re.findall(r"posX = (\d+), posY = (\d+)", f.read_text(encoding="utf-8")):
            x, y = int(x), int(y)
            cell = load(folder, x // 256, y // 256)
            room = None
            if cell:
                v = cell[1].get((x % 256, y % 256, 0))
                if v and v[0] != NONE:
                    room = cell[0]["rooms"][v[0]]["name"]
            want, here = start_town(f.name), town_here(x, y)
            out.append({"file": f.name, "x": x, "y": y, "room": room, "home": room in HOME_ROOMS,
                        "town": here, "town_ok": want == here})
    return out


def clusters(points: list) -> list:
    """Orphan squares grouped by touching (8-way, same level)."""
    left = {(x, y, z): t for x, y, z, t in points}
    groups = []
    while left:
        seed = next(iter(left))
        stack, group = [seed], []
        del_t = left.pop(seed)
        group.append((*seed, del_t))
        while stack:
            x, y, z = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    k = (x + dx, y + dy, z)
                    if k in left:
                        group.append((*k, left.pop(k)))
                        stack.append(k)
        xs = [g[0] for g in group]
        ys = [g[1] for g in group]
        interior = any(n.startswith("walls_interior") for g in group for n in g[3])
        kind = "shell" if interior and len(group) >= 20 else ("roof" if all(
            any(n.startswith(("roofs_", "walls_exterior_roofs")) for n in g[3]) for g in group) else "fragment")
        groups.append({"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys), "z": group[0][2],
                       "squares": len(group), "kind": kind,
                       "pieces": Counter(n.rsplit("_", 1)[0] for g in group for n in g[3]
                                         if n.startswith(BUILDING)).most_common(4)})
    groups.sort(key=lambda g: -g["squares"])
    return groups


CELL_NAME = re.compile(r"^(?:world_)?(-?\d+)_(-?\d+)(?:\.lotpack|\.lotheader)?$")


def cell_args(cells=None, list_file=None) -> list[tuple[int, int]] | None:
    """The cells named by --cells and --list FILE (one name per line; blank lines
    and # comments skipped; X_Y, world_X_Y.lotpack or X_Y.lotheader), in order,
    without repeats. None when neither names a cell: the whole map.

    --list is for the lot-block runs of the metro build: a few 12 x 12 blocks'
    names on one command line pass the Windows limit (32,767 characters)."""
    names: list[str] = list(cells or [])
    if list_file:
        for line in Path(list_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                names.append(line)
    if not names:
        return None
    out: list[tuple[int, int]] = []
    seen: set = set()
    for name in names:
        m = CELL_NAME.match(name.strip())
        if not m:
            raise SystemExit(f"not a cell name: {name!r}")
        cell = (int(m.group(1)), int(m.group(2)))
        if cell not in seen:
            seen.add(cell)
            out.append(cell)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="default: SPRINGFIELD_LOTS")
    ap.add_argument("--cells", nargs="+", metavar="X_Y")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()
    global TILE_LOTS
    TILE_LOTS = args.lots
    named = cell_args(args.cells, args.list)
    known_sprites()  # build the vanilla name cache once, before the workers start
    if named is not None:
        work = [(args.lots, cx, cy) for cx, cy in named]
    else:
        work = [(args.lots, *map(int, hp.stem.split("_"))) for hp in sorted(args.lots.glob("*.lotheader"))]
    t0 = time.time()
    with Pool(args.processes) as pool:
        results = [r for r in pool.imap_unordered(audit_cell, work, chunksize=8) if r]
    orphans = [o for r in results for o in r["orphans"]]
    credit = [c for r in results for c in r["credit"]]
    groups = clusters(orphans)
    st = starts(args.lots)
    totals = Counter()
    unknown = Counter()
    worst = {}
    for r in results:
        it = r["integrity"]
        unknown.update(it["unknown"])
        for k, v in it.items():
            if isinstance(v, int):
                totals[k] += v
                if v and (k not in worst or v > worst[k][1]):
                    worst[k] = (r["cell"], v)
    by_kind = Counter()
    for g in groups:
        by_kind[g["kind"]] += 1
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"cells": len(results), "seconds": round(time.time() - t0, 1), "credit": credit,
              "orphan_squares": len(orphans), "orphan_groups_by_kind": dict(by_kind), "orphan_groups": groups,
              "starts": st, "integrity_totals": dict(totals), "integrity_worst_cell": worst,
              "unknown_sprites": dict(unknown.most_common()),
              "per_cell": {f"{r['cell'][0]}_{r['cell'][1]}": {**r["integrity"], "orphans": len(r["orphans"]),
                                                             "credit": len(r["credit"])} for r in results}}
    (OUT / "audit.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"{len(results)} cells in {report['seconds']} s")
    print(f"credit lettering: {len(credit)}", [(c['x'], c['y'], c['scale']) for c in credit])
    print(f"orphan building pieces: {len(orphans)} squares in {len(groups)} groups {dict(by_kind)}")
    print(f"starts not in a home: {sum(not s['home'] for s in st)} of {len(st)}")
    print(f"starts outside their own town: {sum(not s['town_ok'] for s in st)} of {len(st)}")
    print("room data and tiles:", {k: totals[k] for k in sorted(totals)})
    print(f"unknown sprites: {len(unknown)} names, {sum(unknown.values())} uses; top {unknown.most_common(8)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
