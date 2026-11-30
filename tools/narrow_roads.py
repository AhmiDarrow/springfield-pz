"""Narrow the carriageways of the half-scale towns to the towns' scale; the strip freed becomes grass.

The towns are drawn at half scale (tools/metro_region.json, town_scale 0.5: blocks half as long,
houses full size), but the generator laid every road at its real width in tiles (6, 8 and 12 m
at one metre a tile), so in a town the streets are as wide as the city's between blocks half the
size (median 6 squares in every town, 7 in the city core). They read as oversized (the owner's
first in-game test, 2026-11-23).

Per tarmac square (a full blends_street_01 tile of the road groups 32 and 64; car parks, pale
concrete and gravel are not roads):

  width   the road's own width there (cut_mask): the shorter straight chord through it, at a
          crossing or a side road's mouth the width of the road it is on, on a diagonal road the
          diagonal chord (a diagonal step counts 1.414)
  scale   the map's local scale there (metro_warp.Region.local_scale: 0.5 in a town, 1 off it)
  target  max(MIN_WIDTH, round(width * (0.2 + 0.8 * scale))): 0.6 of the width in a town, the
          width itself where the scale is 1
  cut     (width - target) // 2 squares from each side, MAX_CUT at most

A square within `cut` of the road's edge goes (never one that would part a side road from the road
it joins: rejoin): its floor becomes grass (the shade of the ground beside it), its street pieces
go with it, an edge line it carried moves in to the new edge, and a kerb on a pavement square that
no longer touches tarmac goes. Roads from MIN_ROAD to MAX_ROAD squares wide only (narrower is a
driveway, wider a yard or a highway). Left as they are: squares by water (a bridge keeps its width
and its rails), squares in a room or under a wall or fence, squares in a parking stall
(objects.lua).

Like tools/unpad_names.py it works on the folder it is given; the build's generator should lay
town roads at the town's scale instead (KnoxMap generator/rendering/widths.py).

    py -3 -I tools/narrow_roads.py DIR               count, exit 1 if any (changes nothing)
    py -3 -I tools/narrow_roads.py DIR --write --backup DIR2 [--jobs N] [--cells X_Y ...]
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cell_ledger  # noqa: E402
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF
HALO = 32                       # squares of the neighbours read round a cell: longer than any chord that counts
MIN_WIDTH = 4                   # two cars pass
MIN_ROAD, MAX_ROAD = 6, 14      # widths of roads; under is a driveway, over a yard or a highway
MAX_CUT = 4                     # squares off each side at most; the closing joins gaps up to this wide
DEPTH_CAP = MAX_ROAD // 2 + 2
ROAD_GROUPS = (32, 64)          # blends_street_01: smooth and worn tarmac (generator: road_minor .. road_major)
FULL = (0, 5, 6, 7)
SQRT2 = 2 ** 0.5
GRASS = {16: (16, 21, 22, 23), 32: (32, 37, 38, 39), 48: (48, 53, 54, 55)}
# street_trafficlines_01: the edge lines (worlded/patch_rules_roads.py) and the way in from each
EDGE_LINE = {"street_trafficlines_01_0": (1, 0), "street_trafficlines_01_2": (0, 1),
             "street_trafficlines_01_4": (-1, 0), "street_trafficlines_01_6": (0, -1)}
# what goes with a road square: the street's own pieces, and the grass edge pieces laid over it
STREET_ONLY = ("blends_street_", "street_", "d_streetcracks", "blends_natural_01_")
MARKER = "narrow_roads.done.txt"   # in the map folder once it is done; the game does not read it
STALL = re.compile(r'type = "ParkingStall", x = (\d+), y = (\d+), z = 0, width = (\d+), height = (\d+)')


def place(name: str) -> int:
    return int(name.rsplit("_", 1)[1])


def chords(mask: np.ndarray):
    """For each True square, the run of True squares through it along each of four ways (east-west,
    north-south, the two diagonals): four pairs (length, place from the nearer end), lengths in steps."""
    h, w = mask.shape
    out = []
    ys, xs = np.nonzero(mask)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        back = np.zeros((h, w), np.int32)           # squares of the run before this one
        fwd = np.zeros((h, w), np.int32)            # and after it
        order = np.lexsort((xs, ys)) if dy else np.argsort(xs, kind="stable")   # a predecessor comes first
        for i in order:
            y, x = int(ys[i]), int(xs[i])
            py, px = y - dy, x - dx
            if 0 <= py < h and 0 <= px < w and mask[py, px]:
                back[y, x] = back[py, px] + 1
        for i in order[::-1]:
            y, x = int(ys[i]), int(xs[i])
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and mask[ny, nx]:
                fwd[y, x] = fwd[ny, nx] + 1
        out.append((np.where(mask, back + fwd + 1, 0), np.minimum(back, fwd)))
    return out


def grow(mask: np.ndarray, n: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(n):
        g = out.copy()
        g[1:, :] |= out[:-1, :]
        g[:-1, :] |= out[1:, :]
        g[:, 1:] |= out[:, :-1]
        g[:, :-1] |= out[:, 1:]
        g[1:, 1:] |= out[:-1, :-1]
        g[:-1, :-1] |= out[1:, 1:]
        g[1:, :-1] |= out[:-1, 1:]
        g[:-1, 1:] |= out[1:, :-1]
        out = g
    return out


def shrink(mask: np.ndarray, n: int) -> np.ndarray:
    """Erosion; what lies past the array's edge counts as inside (the window is cut from a larger map)."""
    return ~grow(~mask, n)


def depth_and_thickness(road: np.ndarray):
    """(D, T). D: squares in from the road's edge, 1 on the edge square (8 ways, capped). T: the D at
    the middle of the widest square of road that holds the square: a road 6 or 5 wide has T 3
    everywhere on it, and so has the box where two such roads cross."""
    D = np.zeros(road.shape, np.int16)
    layer = road.copy()
    for _ in range(DEPTH_CAP):
        D += layer
        layer = shrink(layer, 1) & layer
        if not layer.any():
            break
    T = np.zeros(road.shape, np.int16)
    for r in range(1, DEPTH_CAP + 1):
        centres = D >= r
        if not centres.any():
            break
        T[grow(centres, r - 1) & road] = r
    return D, T


def cut_mask(road: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """The road squares that go, for a mask of road squares and the local scale on each.

    A road's width on a square: the shorter east-west or north-south chord, but never more than
    twice T (a crossing and the mouth of a side road are as wide as the road they are on, not as
    their long chords). On a road that runs on the diagonal - the diagonal chord the shortest and
    the two straight ones within twice it - the diagonal chord is the width and the depth."""
    D, T = depth_and_thickness(road)
    (H, _), (V, _), (A, Ap), (B, Bp) = chords(road)
    straight = np.minimum(H, V).astype(float)
    diag = np.where(A <= B, A, B) * SQRT2
    diag_depth = np.where(A <= B, Ap, Bp) * SQRT2
    on_diagonal = road & (diag < straight - 1e-9) & (np.maximum(H, V) <= 2 * diag + 1e-9)
    width = np.where(on_diagonal, diag, np.minimum(straight, 2.0 * T))
    target = np.maximum(MIN_WIDTH, np.rint(width * (0.2 + 0.8 * np.clip(scale, 0.5, 1.0))))
    cut = np.clip(np.floor((width - target) / 2 + 1e-9), 0, MAX_CUT)
    cut[(width < MIN_ROAD) | (width > MAX_ROAD)] = 0
    return road & (cut >= 1) & np.where(on_diagonal, diag_depth < cut - 1e-9, D <= cut)


def rejoin(road: np.ndarray, gone: np.ndarray) -> np.ndarray:
    """`gone` without the squares that would part road from road: where the strip freed along a wide
    road runs across the mouth of a side road, or between the road and a yard beside it, the old
    tarmac stays (a closing of the road left, kept to what was road)."""
    left = road & ~gone
    closed = shrink(grow(left, MAX_CUT // 2), MAX_CUT // 2)
    return gone & ~closed


_REGION = None


def scale_grid(cx: int, cy: int) -> np.ndarray:
    """The local scale on the padded window of a cell (one value per 16x16 squares)."""
    global _REGION
    import metro_warp
    if _REGION is None:
        _REGION = metro_warp.load()
    ox, oy = _REGION.world_offset
    n = (256 + 2 * HALO) // 16
    gx = cx * 256 - HALO + 8 + 16 * np.arange(n, dtype="float64")
    gy = cy * 256 - HALO + 8 + 16 * np.arange(n, dtype="float64")
    X, Y = np.meshgrid(gx, gy)
    x, y = _REGION.inverse(X.ravel() - ox, Y.ravel() - oy)
    s = np.asarray(_REGION.local_scale(x, y), dtype="float64").reshape(n, n)
    return np.kron(s, np.ones((16, 16)))


def load_stalls(lots: Path) -> dict:
    """{(cx, cy): [(x0, y0, x1, y1) in the cell's squares]} of objects.lua's parking stalls."""
    out: dict = {}
    f = lots / "objects.lua"
    if not f.is_file():
        return out
    for x, y, w, h in STALL.findall(f.read_text(encoding="utf-8")):
        x, y, w, h = int(x), int(y), int(w), int(h)
        for cx in range(x // 256, (x + w - 1) // 256 + 1):
            for cy in range(y // 256, (y + h - 1) // 256 + 1):
                out.setdefault((cx, cy), []).append((x - cx * 256, y - cy * 256, x + w - cx * 256, y + h - cy * 256))
    return out


def read_cell(lots: Path, cx: int, cy: int):
    head = lots / f"{cx}_{cy}.lotheader"
    if not head.is_file():
        return None
    header = p.read_header(head)
    squares = p.read_pack(lots / f"world_{cx}_{cy}.lotpack", header["lo"], header["hi"])
    version = squares.pop("__version__")
    return header, squares, version


def masks(header, squares):
    """256x256 for one cell: road, water, kept (rooms, structures), grass group (0 where none)."""
    names = header["names"]
    is_road = [n.startswith("blends_street_01_") and place(n) % 16 in FULL and place(n) - place(n) % 16 in ROAD_GROUPS
               for n in names]
    is_water = [n.startswith("blends_natural_02_") for n in names]
    is_struct = [n.startswith(cell_ledger.STRUCTURE) for n in names]
    grass_of = [(place(n) - place(n) % 16) if n.startswith("blends_natural_01_") and place(n) % 16 in FULL
                and place(n) - place(n) % 16 in GRASS else 0 for n in names]
    road = np.zeros((256, 256), bool)
    water = np.zeros((256, 256), bool)
    kept = np.zeros((256, 256), bool)
    grass = np.zeros((256, 256), np.int16)
    for (x, y, z), v in squares.items():
        if z != 0 or not v or len(v) < 2:
            continue
        t = v[1:]
        road[y, x] = is_road[t[0]]
        water[y, x] = any(is_water[i] for i in t)
        kept[y, x] = v[0] != NONE or any(is_struct[i] for i in t)
        grass[y, x] = grass_of[t[0]]
    return road, water, kept, grass


def plan_cell(lots: Path, cx: int, cy: int, stalls: dict):
    """(gone, shade, road_after) for one cell, from the map as it is, or None when nothing goes.
    gone: 256x256, the squares that turn to grass. shade: 256x256, the grass group beside each.
    road_after: 258x258, the road left, with a ring of the neighbours."""
    scale = scale_grid(cx, cy)
    if float(scale.min()) > 0.95:
        return None
    here = read_cell(lots, cx, cy)
    if here is None:
        return None
    n = 256 + 2 * HALO
    road = np.zeros((n, n), bool)
    water = np.zeros((n, n), bool)
    kept = np.zeros((n, n), bool)
    grass = np.zeros((n, n), np.int16)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            cell = here if dx == dy == 0 else read_cell(lots, cx + dx, cy + dy)
            if cell is None:
                continue
            r, w, k, g = masks(cell[0], cell[1])
            x0, y0 = HALO + dx * 256, HALO + dy * 256
            sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + 256, n), min(y0 + 256, n)
            if sx0 >= sx1 or sy0 >= sy1:
                continue
            src = (slice(sy0 - y0, sy1 - y0), slice(sx0 - x0, sx1 - x0))
            dst = (slice(sy0, sy1), slice(sx0, sx1))
            road[dst], water[dst], kept[dst], grass[dst] = r[src], w[src], k[src], g[src]
    centre = (slice(HALO, HALO + 256), slice(HALO, HALO + 256))
    if not road[centre].any():
        return None
    gone = cut_mask(road, scale)
    gone &= ~grow(water, 3) & ~kept
    for x0, y0, x1, y1 in stalls.get((cx, cy), ()):
        gone[HALO + max(y0, 0):HALO + min(y1, 256), HALO + max(x0, 0):HALO + min(x1, 256)] = False
    gone = rejoin(road, gone)
    if not gone[centre].any():
        return None
    shade = grass.copy()                            # the grass beside each strip, spread over it
    for _ in range(MAX_CUT + 2):
        for to, frm in (((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
                        ((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
                        ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                        ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
            take = (shade[to] == 0) & (shade[frm] != 0)
            shade[to][take] = shade[frm][take]
    return gone[centre], shade[centre], (road & ~gone)[HALO - 1:HALO + 257, HALO - 1:HALO + 257]


def apply(header, squares, gone: np.ndarray, shade: np.ndarray, road_after: np.ndarray) -> Counter:
    """Rewrite the squares of one cell by its plan."""
    names = header["names"]
    lookup = {n: i for i, n in enumerate(names)}

    def idx(name: str) -> int:
        i = lookup.get(name)
        if i is None:
            i = lookup[name] = len(names)
            names.append(name)
        return i

    c = Counter()
    moves = []
    ys, xs = np.nonzero(gone)
    for y, x in zip(ys.tolist(), xs.tolist()):
        tiles = [names[i] for i in squares[(x, y, 0)][1:]]
        moves += [(x, y, t) for t in tiles if t in EDGE_LINE]
        group = int(shade[y, x]) or 16
        floor = f"blends_natural_01_{GRASS[group][(x * 7 + y * 13) % 4]}"
        squares[(x, y, 0)] = [NONE, idx(floor), *(idx(t) for t in tiles[1:] if not t.startswith(STREET_ONLY))]
        c["squares"] += 1
    for x, y, t in moves:                           # the edge line, in to the first square of road left
        dx, dy = EDGE_LINE[t]
        for step in range(1, MAX_CUT + 2):
            X, Y = x + dx * step, y + dy * step
            if not (0 <= X < 256 and 0 <= Y < 256):
                break
            if gone[Y, X]:
                continue
            v = squares.get((X, Y, 0))
            if v and len(v) > 1 and road_after[Y + 1, X + 1] and idx(t) not in v[1:]:
                v.append(idx(t))
                c["lines_moved"] += 1
            break
    kerbs = {i for i, n in enumerate(names) if n.startswith("street_curbs_01")}
    if kerbs:
        near = grow(road_after, 1)[1:257, 1:257]
        ys, xs = np.nonzero(grow(gone, 1) & ~gone & ~near)
        for y, x in zip(ys.tolist(), xs.tolist()):
            v = squares.get((x, y, 0))
            if v and any(i in kerbs for i in v[1:]):
                squares[(x, y, 0)] = [v[0], *(i for i in v[1:] if i not in kerbs)]
                c["kerbs"] += 1
    return c


_STALLS = None


def plan_job(job) -> int:
    """Plan one cell and keep the plan as <plans>/<cell>.npz (when a folder is given); the squares that go."""
    global _STALLS
    lots, cx, cy, plans = job
    lots = Path(lots)
    if _STALLS is None:
        _STALLS = load_stalls(lots)
    got = plan_cell(lots, cx, cy, _STALLS)
    if got is None:
        return 0
    gone, shade, road_after = got
    if plans:
        np.savez_compressed(Path(plans) / f"{cx}_{cy}.npz", gone=gone, shade=shade, road_after=road_after)
    return int(gone.sum())


def write_job(job) -> Counter:
    lots, cx, cy, plans, backup = job
    lots, backup = Path(lots), Path(backup)
    plan = np.load(Path(plans) / f"{cx}_{cy}.npz")
    header, squares, version = read_cell(lots, cx, cy)
    head, pack = lots / f"{cx}_{cy}.lotheader", lots / f"world_{cx}_{cy}.lotpack"
    for f in (head, pack):
        if not (backup / f.name).exists():          # a second run keeps the first backup
            shutil.copy2(f, backup / f.name)
    count = len(header["names"])
    c = apply(header, squares, plan["gone"], plan["shade"], plan["road_after"])
    if len(header["names"]) != count:
        p.save_bytes(head, p.write_header(header))  # the header first: more names than the old pack uses harm nothing
    p.write_pack(pack, version, header["lo"], header["hi"], squares)
    back = p.read_pack(pack, header["lo"], header["hi"])
    back.pop("__version__")
    if {k: v for k, v in back.items() if v and len(v) > 1} != {k: v for k, v in squares.items() if v and len(v) > 1}:
        shutil.copy2(backup / pack.name, pack)
        shutil.copy2(backup / head.name, head)
        raise SystemExit(f"{pack} did not read back as written; restored")
    c["cells"] += 1
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lots", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path, help="with --write: the changed cells as they were go here")
    ap.add_argument("--cells", nargs="+", metavar="X_Y")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    if a.write and not a.backup:
        print("REFUSED: --write needs --backup DIR")
        return 2
    # The cut is a share of the width as it is, so a second run would cut again: one run per map.
    marker = a.lots / MARKER
    if marker.is_file() and not a.cells:
        print(f"already narrowed ({marker.name}: {marker.read_text(encoding='utf-8').strip()}); nothing done")
        return 0
    if a.cells:
        cells = [tuple(map(int, c.split("_"))) for c in a.cells]
    else:
        cells = sorted(tuple(map(int, f.stem.split("_"))) for f in a.lots.glob("*.lotheader"))
    # A cell's plan reads its neighbours, so every plan is made from the map as it is, all of them
    # first; only then are the packs rewritten (a written neighbour would change the widths at a seam).
    plans = ""
    if a.write:
        a.backup.mkdir(parents=True, exist_ok=True)
        plans = a.backup / "plans"
        if plans.exists():
            shutil.rmtree(plans)
        plans.mkdir()
    pool = Pool(a.jobs) if a.jobs > 1 else None     # --jobs 1 runs here (tests stand in for the scale)
    try:
        plan_jobs = [(str(a.lots), cx, cy, str(plans)) for cx, cy in cells]
        counts = pool.map(plan_job, plan_jobs, chunksize=4) if pool else [plan_job(j) for j in plan_jobs]
        todo = [(cx, cy) for (cx, cy), n in zip(cells, counts) if n]
        if not a.write:
            print(f"{sum(counts)} road squares too wide for their town in {len(todo)} of {len(cells)} cells")
            return 1 if todo else 0
        write_jobs = [(str(a.lots), cx, cy, str(plans), str(a.backup)) for cx, cy in todo]
        tot = Counter()
        for c in (pool.imap_unordered(write_job, write_jobs, chunksize=4) if pool else map(write_job, write_jobs)):
            tot.update(c)
    finally:
        if pool:
            pool.close()
            pool.join()
    shutil.rmtree(plans)
    said = (f"{tot['squares']} road squares turned to grass in {tot['cells']} cells; "
            f"{tot['lines_moved']} edge lines moved in, {tot['kerbs']} kerbs taken off")
    if not a.cells:
        marker.write_text(said + "\n", encoding="utf-8")
    print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main())
