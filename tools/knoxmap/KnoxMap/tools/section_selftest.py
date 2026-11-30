"""Quick checks of the pieces sectioned generation stands on (no map needed).

    python tools/section_selftest.py

1. BlockDraw (generator/rendering/window.py) draws the same pixels whatever
   window holds a primitive: random polygons, wide lines, ellipses,
   rectangles and holed composites drawn on a 2400-tile canvas and again in
   four overlapping windows, compared pixel for pixel.
2. Pillow itself does not: the same polygons drawn shifted (the reason
   BlockDraw exists) - reported, not failed.
3. The position hashes agree between the scalar and the array forms.
4. block_picks gives the same picks on the canvas and in windows.
5. TileGrid (knoxbuild/tiles.py) reads and writes like a numpy array, and
   reading a grid with no loader holds no block nobody wrote.
6. The full-size BMPs the sections write into have Pillow's exact bytes.
7. A bitmap past 4 GiB (43800 x 36900 RGB) gets a header (its two 32-bit
   sizes 0) that knoxbuild's reader and Pillow's parse to the right size,
   offset and depth; check_canvas refuses a size no BMP holds.
8. memwatch: a child started through the venv's python.exe launcher is seen
   whole by tree_working_set (working_set sees only the launcher).
"""
from __future__ import annotations

import io
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from generator.rendering import window as W  # noqa: E402
from knoxbuild import bitmaps  # noqa: E402
from knoxbuild.tiles import TileGrid  # noqa: E402

CW = CH = 2400
WINDOWS = [(0, 0, 1300, 1250), (1100, 0, 2400, 1250), (0, 1033, 1377, 2400), (913, 977, 2400, 2400)]


def _prims(n=800, seed=5):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        kind = rng.choice(["poly", "line", "ell", "rect", "polys", "comp"])
        cx, cy = rng.uniform(0, CW), rng.uniform(0, CH)
        size = rng.choice([5, 20, 200, 1500])
        pts = [(W.q(cx + rng.uniform(-size, size)), W.q(cy + rng.uniform(-size, size)))
               for _ in range(rng.randint(3, 10))]
        if rng.random() < 0.4:
            pts = [(float(round(x)), float(round(y))) for x, y in pts]
        out.append((kind, pts, rng.randint(1, 9),
                    (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))))
    return out


def _render(win, prims):
    W.set_active(win)
    try:
        im = Image.new("RGB", (win.width, win.height), (0, 0, 0))
        d = W.Draw(im)
        for kind, pts, wd, col in prims:
            tp = [(x - win.ox, y - win.oy) for x, y in pts]
            if kind == "poly":
                d.polygon(tp, fill=col)
            elif kind == "polys":
                d.polygons([tp, tp[::-1][:3]], fill=col)
            elif kind == "line":
                d.line(tp, fill=col, width=wd, joint="curve")
            elif kind == "ell":
                x, y = tp[0]
                d.ellipses([(x - wd, y - wd, x + wd, y + wd)], col)
            elif kind == "rect":
                x, y = tp[0]
                d.rectangle((x, y, x + wd * 3, y + wd), fill=col)
            else:
                d.composite([(tp, 255), (tp[:3], 0)], col)
        return np.asarray(im)
    finally:
        W.set_active(None)


def _big_bmp_header(d: str) -> bool:
    import struct

    from generator import sectioned

    good = True
    for mode, w, h, bits in (("RGB", 43800, 36900, 24), ("L", 43800, 36900, 8),
                             ("RGB", 35700, 33300, 24)):
        head = bitmaps.bmp_header(mode, w, h)
        stride = (w * bits // 8 + 3) // 4 * 4
        offset = len(head)
        big = offset + stride * h > 0xFFFFFFFF
        file_size, = struct.unpack_from("<I", head, 2)
        image_size, = struct.unpack_from("<I", head, 34)
        good &= (file_size, image_size) == ((0, 0) if big else (offset + stride * h, stride * h))
        good &= bitmaps.bmp_bytes(mode, w, h) == offset + stride * h
        p = os.path.join(d, "head.bmp")
        with open(p, "wb") as fh:
            fh.write(head)
        good &= bitmaps._bmp_header(p) == (w, h, True, bits, offset)
        limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = None     # a header only: nothing is decoded
        try:
            with Image.open(p) as im:
                good &= im.size == (w, h) and im.mode == mode and im.tile[0][2] == offset
        finally:
            Image.MAX_IMAGE_PIXELS = limit
    try:
        sectioned.check_canvas(d, "x", 3_000_000_000, 10)
        refused = False
    except RuntimeError:
        refused = True
    good &= refused
    print(f"7. BMP over 4 GiB: header {'parses (sizes 0)' if good else 'WRONG'}, "
          f"an impossible canvas {'refused' if refused else 'NOT refused'}")
    return good


def _memwatch_tree() -> bool:
    import subprocess
    import time

    from generator import memwatch

    code = ("import time; b = bytearray(300 * 2**20); "
            "[b.__setitem__(i, 1) for i in range(0, len(b), 4096)]; "
            "print('ready', flush=True); time.sleep(30)")
    proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        proc.stdout.readline()
        time.sleep(0.3)
        own, tree = memwatch.working_set(proc.pid), memwatch.tree_working_set(proc.pid)
        members = memwatch.process_tree(proc.pid)
    finally:
        memwatch.kill_tree(proc.pid)
        proc.wait()
    good = tree >= 300 * 2**20
    print(f"8. memwatch: started process {own / 2**20:.0f} MB, its tree of "
          f"{len(members)} {tree / 2**20:.0f} MB ({'sees the child' if good else 'MISSES it'})")
    return good


def main() -> int:
    ok = True
    prims = _prims()
    whole = _render(W.Window(0, 0, CW, CH, CW, CH), prims)
    bad = 0
    for x0, y0, x1, y1 in WINDOWS:
        part = _render(W.Window(x0, y0, x1 - x0, y1 - y0, CW, CH), prims)
        bad += int((part != whole[y0:y1, x0:x1]).any(axis=2).sum())
    print(f"1. BlockDraw: {bad} pixels differ between the canvas and 4 windows")
    ok &= bad == 0

    rng = random.Random(3)
    pil_bad = 0
    for _ in range(300):
        pts = [(float(rng.randint(0, 4000)), float(rng.randint(0, 4000))) for _ in range(5)]
        g = Image.new("L", (4096, 4096))
        ImageDraw.Draw(g).polygon(pts, fill=1)
        w = Image.new("L", (2048, 2048))
        ImageDraw.Draw(w).polygon([(x - 1024, y - 1024) for x, y in pts], fill=1)
        pil_bad += int((np.asarray(g)[1024:3072, 1024:3072] != np.asarray(w)).sum())
    print(f"2. Pillow alone, polygons shifted 1024 tiles: {pil_bad} pixels differ (expected > 0)")

    xs = np.arange(-5, 5, dtype=np.int64)
    same = all(W.seed_int(77, int(x), 9) == int(h)
               for x, h in zip(xs, W.hash64(77, xs, np.full(10, 9))))
    print(f"3. hashes: scalar and array forms {'agree' if same else 'DIFFER'}")
    ok &= same

    rng_np = np.random.default_rng(2)
    mask = rng_np.random((CH, CW)) < 0.2
    full = set(W.block_picks(mask, 9, 1234, 0.5, 0, 0))
    got = set()
    for x0, y0, x1, y1 in WINDOWS:
        core = (x0 + 64, y0 + 64, x1 - 64, y1 - 64)
        for x, y in W.block_picks(mask[y0:y1, x0:x1], 9, 1234, 0.5, x0, y0):
            if core[0] <= x + x0 < core[2] and core[1] <= y + y0 < core[3]:
                got.add((x + x0, y + y0))
    inner = {(x, y) for x, y in full if any(a + 64 <= x < c - 64 and b + 64 <= y < d - 64
                                            for a, b, c, d in WINDOWS)}
    print(f"4. block_picks: {len(inner ^ got)} picks differ inside the windows' cores")
    ok &= inner == got

    ref = np.zeros((700, 900), bool)
    g = TileGrid(700, 900, bool, block=128)
    for _ in range(500):
        y0, x0 = rng_np.integers(0, 700), rng_np.integers(0, 900)
        y1, x1 = min(700, y0 + rng_np.integers(1, 300)), min(900, x0 + rng_np.integers(1, 300))
        m = rng_np.random((y1 - y0, x1 - x0)) < 0.3
        ref[y0:y1, x0:x1] |= m
        g[y0:y1, x0:x1] |= m
    tg_ok = np.array_equal(g.window(0, 700, 0, 900), ref)
    print(f"5. TileGrid: {'same as numpy' if tg_ok else 'DIFFERS from numpy'}")
    ok &= tg_ok
    # Reading never-written blocks of a grid with no loader keeps nothing.
    big = TileGrid(8192, 8192, bool)
    big[100:110, 200:210] = True
    for y in range(0, 8192, 1500):
        for x in range(0, 8192, 1500):
            big.window(y - 512, y + 2012, x - 512, x + 2012)
    held = len(big.blocks)
    first = big[0:4, 0:4]
    first[:] = True                       # a read is a copy: the grid is unchanged
    tg2_ok = (held == 1 and big.nbytes() == 512 * 512 and not big[0:4, 0:4].any()
              and int(big.window(0, 8192, 0, 8192).sum()) == 100)
    filled = TileGrid(1000, 1000, bool, fill=True)
    tg2_ok &= bool(filled[0:1000, 0:1000].all()) and len(filled.blocks) == 0
    filled[5, 5] = False
    tg2_ok &= (not filled[5, 5]) and bool(filled[6, 6]) and len(filled.blocks) == 1
    print(f"5b. TileGrid reads: {held} of 256 blocks held after reading all of an "
          f"8192x8192 grid with one written ({'ok' if tg2_ok else 'WRONG'})")
    ok &= tg2_ok

    d = tempfile.mkdtemp()
    bmp_ok = True
    for mode, shape in (("RGB", (37, 53, 3)), ("L", (31, 302))):
        a = rng_np.integers(0, 256, shape, dtype=np.uint8)
        p1, p2 = os.path.join(d, "pil.bmp"), os.path.join(d, "mine.bmp")
        Image.fromarray(a, mode).save(p1, format="BMP")
        bitmaps.create_bmp(p2, mode, shape[1], shape[0])
        h, w = shape[:2]
        for y0, y1, x0, x1 in ((0, 10, 0, 20), (0, 10, 20, w), (10, h, 0, 7), (10, h, 7, w)):
            bitmaps.write_window(p2, x0, y0, a[y0:y1, x0:x1])
        bmp_ok &= open(p1, "rb").read() == open(p2, "rb").read()
    print(f"6. BMPs written by windows: {'byte-identical to Pillow' if bmp_ok else 'DIFFER'}")
    ok &= bmp_ok

    ok &= _big_bmp_header(d)
    ok &= _memwatch_tree()
    print("ALL OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
