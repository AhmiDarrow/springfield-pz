"""The metro block build at full scale: what it reads off the bitmaps, how often,
and that reading it the scalable way gives the same answers byte for byte.

- knoxbuild/sections.StreetFinder: the street side of every footprint, asked
  in rows of the map after placing (`sides`), is what the whole-array finder
  (build._street_finder) says for each, in each footprint's own order, and
  every block of the ground is read once.
- knoxbuild/sections.lazy_road_weight: with the road classes read straight
  off their bitmap (_gray_window) and every block kept (the plan's cache=None)
  the weights are build._road_weight's, each block read once whatever order
  it is asked in, and the same as through the road-class grid's cache.
- knoxbuild/sections.plan_yards: the rows and door fronts each section holds
  are the ones (and in the order) the list it walked gave.
- tools/metro_blocks.py: CompileInputs.key picks the lots it did; --max-procs
  holds the prewarm's solver processes, the finish's yard jobs, a block's
  workers and an audit's pool; an audit job weighs its pool.

The checks need KnoxMap's own Python (numpy, PIL, shapely), so each pytest test
runs one check of this file in the KnoxMap .venv.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    import pytest
except ImportError:          # inside the KnoxMap venv, running one check
    pytest = None

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
VENV_PY = KNOX / ".venv" / "Scripts" / "python.exe"


# ---- the checks, run inside the KnoxMap venv -----------------------------------------------

def _setup():
    sys.path.insert(0, str(KNOX))


def _ground(tmp: Path, name: str, width: int, height: int, seed: int = 3):
    """A ground bitmap with streets, pavements, water, rail and grass, and a
    road-class bitmap over its streets; returns (ground RGB, classes)."""
    import numpy as np
    from PIL import Image
    from generator import pz_colors as C
    from generator.rail_tiles import RAIL_RULES

    rng = np.random.default_rng(seed)
    g = np.zeros((height, width, 3), dtype=np.uint8)
    g[:] = (90, 140, 60)
    hier = np.zeros((height, width), dtype=np.uint8)
    for _ in range(width // 40):
        x = int(rng.integers(0, width - 6))
        g[:, x:x + 4] = C.MEDIUM_ASPHALT
        g[:, x + 4:x + 6] = C.PALE_CONCRETE
        hier[:, x:x + 6] = int(rng.integers(1, 9))
    for _ in range(height // 40):
        y = int(rng.integers(0, height - 6))
        g[y:y + 4, :] = C.DARKEST_ASPHALT
        g[y + 4:y + 5, :] = C.DARK_ASPHALT
        hier[y:y + 5, :] = int(rng.integers(0, 9))
    for _ in range(6):
        x, y = int(rng.integers(0, width - 30)), int(rng.integers(0, height - 30))
        g[y:y + int(rng.integers(5, 30)), x:x + int(rng.integers(5, 30))] = C.WATER
    rails = [c for _l, c, _t in RAIL_RULES if c[0] != 206]
    if rails:
        y = int(rng.integers(0, height - 2))
        g[y:y + 2, :] = rails[0]
    g[int(rng.integers(0, height)), :, :] = (206, 1, 0)
    # Scattered pixels of every colour the readers know.
    for colour in (C.LIGHT_ASPHALT, C.DARK_POTHOLE, C.LIGHT_POTHOLE, C.WATER, C.PALE_CONCRETE):
        ys, xs = rng.integers(0, height, 300), rng.integers(0, width, 300)
        g[ys, xs] = colour
    Image.fromarray(g, "RGB").save(tmp / f"{name}_ground_base.bmp", format="BMP")
    Image.fromarray(hier, "L").save(tmp / f"{name}_road_hierarchy.bmp", format="BMP")
    return g, hier


def _boxes(width: int, height: int, n: int, seed: int = 5):
    import random
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        w, h = rng.randint(3, 60), rng.randint(3, 60)
        out.append((rng.randint(-5, width - 2), rng.randint(-5, height - 2), w, h))
    # the corners and edges
    out += [(0, 0, 5, 5), (width - 5, height - 5, 5, 5), (0, height - 3, 9, 3),
            (width - 3, 0, 3, 9)]
    return out


def check_street_finder(tmp: Path):
    _setup()
    import numpy as np
    from knoxbuild import build as B
    from knoxbuild import sections as S
    from knoxbuild import tiles as T

    name, W, H = "Scale", 1400, 1100
    _ground(tmp, name, W, H)
    hier_path = str(tmp / f"{name}_road_hierarchy.bmp")
    whole = B._street_finder(str(tmp), name, B.read_gray(hier_path))
    boxes = _boxes(W, H, 3000)
    want = [whole(*b) for b in boxes]
    assert {"N", "S", "W", "E"} <= set(want) and None in want, "the map should give every answer"

    lazy_h = S.lazy_gray(hier_path, H, W)
    finder = S.lazy_street_finder(str(tmp), name, H, W, lazy_h)
    # one at a time, in build order
    assert [finder(*b) for b in boxes] == want
    # in rows, every footprint answered in its own place, each block read once
    finder = S.lazy_street_finder(str(tmp), name, H, W, S.lazy_gray(hier_path, H, W, cache=None))
    reads = []
    real = finder.ground.loader
    finder.ground.loader = lambda *a: (reads.append(a[:2]), real(*a))[1]
    assert finder.sides(boxes) == want
    assert len(reads) == len(set(reads)), "a ground block was read twice"
    blocks = -(-W // T.BLOCK) * -(-H // T.BLOCK)
    assert len(reads) <= blocks
    # and with a cache of three rows of blocks (a window reaches the rows
    # above and below its own; the metro's cache is 5.6 rows)
    row = -(-W // T.BLOCK)
    finder = S.StreetFinder(S._ground_path(str(tmp), name), H, W,
                            S.lazy_gray(hier_path, H, W, cache=3 * row), cache=3 * row)
    reads = []
    real = finder.ground.loader
    finder.ground.loader = lambda *a: (reads.append(a[:2]), real(*a))[1]
    assert finder.sides(boxes) == want
    assert len(reads) == len(set(reads)), "rows of blocks: a block read twice"
    # a map with no ground: no street, as before
    none = S.lazy_street_finder(str(tmp / "nowhere"), name, H, W, None)
    assert none(1, 1, 3, 3) is None and none.sides([(1, 1, 3, 3)]) == [None]
    print("street finder: same", len(boxes), "answers; ground blocks read once")


def check_road_weight(tmp: Path):
    _setup()
    import random

    import numpy as np
    from shapely.geometry import Polygon
    from knoxbuild import build as B
    from knoxbuild import sections as S
    from knoxbuild.areas import AreaIndex

    name, W, H = "Scale", 1300, 1150
    _ground(tmp, name, W, H, seed=11)
    hier_path = str(tmp / f"{name}_road_hierarchy.bmp")
    items = [(Polygon([(100, 100), (400, 120), (380, 500), (90, 420)]), {"category": "industrial"}),
             (Polygon([(700, 600), (1250, 640), (1200, 1100)]), {"category": "industrial"}),
             (Polygon([(10, 900), (300, 900), (300, 1140)]), {"category": "residential"})]
    areas = AreaIndex(items)

    class Proj:
        width, height = W, H

    want = B._road_weight(str(tmp), name, Proj, B.read_gray(hier_path), None)
    # Through the road-class grid's cache, as the build read them before.
    old_grid = S.TileGrid(H, W, np.uint8, loader=S.bmp_loader(hier_path), cache=4)
    old = S.lazy_road_weight(str(tmp), name, H, W, old_grid, areas, B.YARD_AREAS, cache=4)
    new = S.lazy_road_weight(str(tmp), name, H, W, S.lazy_gray(hier_path, H, W),
                             areas, B.YARD_AREAS, cache=None)
    plain = S.lazy_road_weight(str(tmp), name, H, W, S.lazy_gray(hier_path, H, W),
                               None, B.YARD_AREAS, cache=None)
    assert np.array_equal(plain[0:H, 0:W], want), "the weights are not build._road_weight's"
    reads = []
    real = new.loader
    new.loader = lambda *a: (reads.append(a[:2]), real(*a))[1]
    rng = random.Random(2)
    asks = [(rng.randrange(-20, H), rng.randrange(-20, W), rng.randint(1, 90), rng.randint(1, 90))
            for _ in range(2500)]
    for y, x, h, w in asks:
        assert np.array_equal(new.window(y, y + h, x, x + w), old.window(y, y + h, x, x + w))
    assert len(reads) == len(set(reads)), "cache=None read a block twice"
    assert np.array_equal(new[0:H, 0:W], old[0:H, 0:W])
    # _gray_window is the grid's window, off the canvas included
    grid = S.lazy_gray(hier_path, H, W)
    for y0, y1, x0, x1 in ((-5, 20, -7, 30), (H - 10, H + 9, W - 3, W + 40), (-30, -1, 5, 9),
                           (3, 700, 2, 900), (H + 1, H + 5, 0, 10), (0, H, 0, W)):
        assert np.array_equal(S._gray_window(grid, y0, y1, x0, x1), grid.window(y0, y1, x0, x1))
    print("road weights: same over", len(asks), "windows; blocks read once")


def check_yard_plans(tmp: Path):
    _setup()
    import pickle
    import random

    import numpy as np
    from knoxbuild import sections as S
    from knoxbuild.tiles import TileGrid

    W, H = 9000, 7000
    rng = random.Random(4)
    rows = [{"file": f"b{i}.tbx", "tile_x": rng.randrange(0, W - 40), "tile_y": rng.randrange(0, H - 40),
             "width": rng.randint(3, 40), "height": rng.randint(3, 40)} for i in range(4000)]
    fronts = {(rng.randrange(0, W), rng.randrange(0, H)) for _ in range(9000)}
    occupied = TileGrid(H, W, bool)
    for r in rows[:50]:
        occupied[r["tile_y"]:r["tile_y"] + r["height"], r["tile_x"]:r["tile_x"] + r["width"]] = True
    import os
    os.environ["KNOXBUILD_SECTION_TILES"] = "2400"
    os.environ["KNOXBUILD_SECTION_MARGIN"] = "512"
    os.environ.pop("KNOXBUILD_TREE_CAP_GB", None)
    cfg = S.plan_yards(str(tmp), "Scale", rows, occupied, fronts, W, H, credit=False)
    assert len(cfg["sections"]) > 4
    for sec in cfg["sections"]:
        x0, y0, x1, y1 = sec["window"]
        with open(tmp / S.PLAN / f"plan_{sec['index']}.pkl", "rb") as fh:
            plan = pickle.load(fh)
        mine = [r for r in rows if r["tile_x"] < x1 and r["tile_x"] + r["width"] > x0
                and r["tile_y"] < y1 and r["tile_y"] + r["height"] > y0]
        assert plan["rows"] == mine
        assert plan["fronts"] == [(x, y) for x, y in fronts if x0 <= x < x1 and y0 <= y < y1]
        assert np.array_equal(plan["occupied"], occupied.window(y0, y1, x0, x1))
    print("yard plans: same rows and fronts in", len(cfg["sections"]), "sections")


def check_grid_pickle(_tmp=None):
    """A bool TileGrid pickles as bits and comes back the same."""
    _setup()
    import pickle

    import numpy as np
    from knoxbuild.tiles import TileGrid

    rng = np.random.default_rng(1)
    g = TileGrid(1300, 1700, bool)
    for _ in range(200):
        y, x = int(rng.integers(0, 1290)), int(rng.integers(0, 1690))
        g[y:y + int(rng.integers(1, 10)), x:x + int(rng.integers(1, 10))] = True
    _ = g[0:20, 0:20]                         # a read keeps nothing
    data = pickle.dumps(g, protocol=pickle.HIGHEST_PROTOCOL)
    back = pickle.loads(data)
    assert len(data) < g.nbytes() // 6, (len(data), g.nbytes())
    assert list(back.blocks) == list(g.blocks) and back.dirty == g.dirty
    for key, b in g.blocks.items():
        assert back.blocks[key].dtype == np.bool_ and np.array_equal(back.blocks[key], b)
    assert np.array_equal(back[0:1300, 0:1700], g[0:1300, 0:1700])
    back[5, 5] = True                         # writable again
    w = TileGrid(600, 600, np.int8)
    w[3:9, 4:500] = 7
    wb = pickle.loads(pickle.dumps(w))
    assert np.array_equal(wb[0:600, 0:600], w[0:600, 0:600]) and wb.blocks[(0, 0)].dtype == np.int8
    print("grid pickle: same blocks,", len(data), "bytes for", g.nbytes())


def check_neighbour_levels(_tmp=None):
    """Context.neighbour_levels from the squares round a building is the
    median over every tagged building on the map, as it was."""
    _setup()
    import random

    import numpy as np
    from knoxbuild.context import NEIGHBOUR_SAMPLES, Context

    rng = random.Random(8)
    blds = []
    for _ in range(6000):
        x, y = rng.uniform(0, 3000), rng.uniform(0, 2500)
        blds.append((x, y, rng.uniform(20, 400), rng.choice((None, None, 1, 2, 3, 4, 7))))
    for _ in range(300):                      # clusters: many at one point
        blds.append((1500.0, 1200.0, 50.0, rng.choice((1, 2, 3))))
    ctx = Context(3000, 2500, blds, metres_per_tile=1.0)
    T, r = ctx._tagged, ctx.radius

    def old(x, y):
        d2 = (T[:, 0] - x) ** 2 + (T[:, 1] - y) ** 2
        near = T[d2 <= r ** 2, 2]
        return None if len(near) < NEIGHBOUR_SAMPLES else float(np.median(near))

    qs = [(rng.uniform(-50, 3050), rng.uniform(-50, 2550)) for _ in range(3000)]
    # on the radius exactly, from tagged buildings
    for x, y, _lv in T[:200]:
        qs += [(x + r, y), (x, y - r), (x - r, y + 0.0)]
    got = [ctx.neighbour_levels(x, y) for x, y in qs]
    assert got == [old(x, y) for x, y in qs]
    assert any(g is None for g in got) and any(g is not None for g in got)
    print("neighbour levels: same for", len(qs), "points")


def check_compile_key(tmp: Path):
    """CompileInputs.key picks the lots the list it walked did (same order)."""
    import random
    sys.path.insert(0, str(ROOT / "tools"))
    import metro_blocks as MB

    rng = random.Random(9)
    lots = [(f"b{i}", rng.randrange(-300, 9000), rng.randrange(-300, 9000), rng.choice((0, -1, -2)),
             rng.randint(1, 300), rng.randint(1, 300)) for i in range(20000)]
    ci = MB.CompileInputs.__new__(MB.CompileInputs)
    ci.lots = lots
    ci.tbx = {lot[0]: (rng.randint(1, 9), rng.randint(1, 9)) for lot in lots[::3]}
    import numpy as np
    ci._np = np
    ci.code = ci.knoxlots = ci.spawn = None
    box = np.array([lot[1:] for lot in lots], dtype=np.int64).reshape(-1, 5)
    ci.lx, ci.ly, ci.lw, ci.lh = box[:, 0], box[:, 1], box[:, 3], box[:, 4]
    got = []
    ci.proj = type("P", (), {"name": "Scale", "dir": tmp})()
    MB._h, real = (lambda *parts: got.append(parts[2]) or "k"), MB._h
    try:
        for cells in ((0, 0, 12, 12), (3, 7, 15, 19), (30, 30, 42, 42), (-1, -1, 1, 1)):
            got.clear()
            ci.key(cells)
            x0, y0, x1, y1 = cells
            lo_x, hi_x = (x0 - 2) * MB.SIDE - MB.MARGIN, (x1 + 2) * MB.SIDE + MB.MARGIN
            lo_y, hi_y = (y0 - 2) * MB.SIDE - MB.MARGIN, (y1 + 2) * MB.SIDE + MB.MARGIN
            want = [(lot, ci.tbx.get(lot[0])) for lot in lots
                    if lot[1] < hi_x and lot[1] + lot[4] > lo_x and lot[2] < hi_y
                    and lot[2] + lot[5] > lo_y]
            assert got[0] == want
    finally:
        MB._h = real
    print("compile key: same lots")


def check_process_caps(_tmp=None):
    sys.path.insert(0, str(ROOT / "tools"))
    import metro_blocks as MB

    args = MB.parse(["--max-procs", "4"])
    assert args.solver_processes == 4 and args.yard_jobs == 4 and args.audit_procs == 2
    # half of --max-procs a block, so two blocks overlap their pools' tails
    assert MB.block_workers(args, 99999) == 2 and MB.block_workers(args, 10) == 1
    assert MB.block_workers(MB.parse(["--max-procs", "8"]), 99999) == 4
    assert MB.block_workers(MB.parse(["--max-procs", "1"]), 99999) == 1
    args = MB.parse(["--max-procs", "2", "--block-workers", "3", "--audit-procs", "3"])
    assert args.block_workers == 2 and args.audit_procs == 2 and args.solver_processes == 2
    assert MB.block_workers(args, 99999) == 2      # asked for explicitly
    print("process caps: held")


def test_compile_bands_refuses_main_checkout_and_game(tmp_path):
    """compile_bands.py never writes into the old map's KnoxMap projects (read only
    from any checkout, the main one included) or the game folders."""
    sys.path.insert(0, str(ROOT / "tools"))
    import compile_bands as CB
    old = ROOT / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMO"
    game = Path.home() / "Zomboid" / "mods" / "x"
    for argv in (["--project", str(old)],
                 ["--project", str(tmp_path), "--staging", str(old / "lots")],
                 ["--project", str(tmp_path), "--work-root", str(game)],
                 ["--worker", "--project", str(tmp_path), "--y0", "0", "--y1", "1",
                  "--src", str(old / "x")]):
        assert CB.main(argv) == 2, argv
    # the worktree's own folders pass the guard
    args = type("A", (), {"project": tmp_path, "staging": tmp_path / "lots", "src": None,
                          "work_root": None})()
    assert CB.guard_paths(args) is None


# ---- pytest: each check in the venv ----------------------------------------------------------

def _in_venv(check: str, tmp_path: Path | None = None) -> None:
    args = [str(VENV_PY), "-I", __file__, check] + ([str(tmp_path)] if tmp_path else [])
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_street_finder_same_and_reads_once(tmp_path):
    _in_venv("check_street_finder", tmp_path)


@needs_venv
def test_road_weight_same_and_reads_once(tmp_path):
    _in_venv("check_road_weight", tmp_path)


@needs_venv
def test_yard_plans_same(tmp_path):
    _in_venv("check_yard_plans", tmp_path)


@needs_venv
def test_grid_pickles_as_bits():
    _in_venv("check_grid_pickle")


@needs_venv
def test_neighbour_levels_same():
    _in_venv("check_neighbour_levels")


def test_compile_key_same(tmp_path):
    pytest.importorskip("numpy")
    check_compile_key(tmp_path)


def test_process_caps():
    check_process_caps()


if __name__ == "__main__":
    fn = globals()[sys.argv[1]]
    fn(*[Path(a) for a in sys.argv[2:]])
    print("ok", sys.argv[1])
