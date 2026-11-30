"""The window a sectioned render draws (generator/sectioned.py), and the tools
that make what it draws independent of where the window is.

The metro region is too big to hold as whole-canvas pictures, so it is drawn
in sections: each section is a window of the canvas (its core plus a margin),
drawn on its own and its core written into the full outputs. For the stitched
result to be the same as one huge drawing, nothing a window draws may depend
on the window:

  * Coordinates. A window's projector returns canvas tiles minus the window's
    origin. They are first rounded to 2**-24 of a tile, so the subtraction is
    exact and every difference between two points is the same in any window.
  * Drawing. Pillow's polygon fill adds an absolute x to a slope product and
    rounds the sum, so the same polygon drawn shifted by a few thousand tiles
    can come out a pixel different (a measured, not a theoretical, problem).
    BlockDraw draws every primitive in fixed 1024-tile blocks of the canvas,
    each in its own frame (block origin = 0, 0), and pastes the result: the
    same primitive gives the same pixels whatever window holds it.
  * Randomness. A random stream consumed in pixel order depends on what else
    is in the window. Rolls here are a hash of the absolute position (or of a
    block's absolute index) and a salt.
  * Strips and blocks. Work done strip by strip or block by block uses strips
    and blocks at absolute positions.

None of this is used unless a window is active (set_active), so a map drawn
the ordinary way is unchanged.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

BLOCK = 1024          # tiles per side of a drawing block (fixed: part of the output)
Q = float(1 << 24)    # coordinate quantum, 2**-24 tile


class Window:
    """A window of the canvas: the image is width x height tiles with its
    (0, 0) at canvas tile (ox, oy); `core` is the part this window owns."""

    def __init__(self, ox: int, oy: int, width: int, height: int,
                 canvas_w: int, canvas_h: int, core=None, block: int = BLOCK):
        self.ox, self.oy = int(ox), int(oy)
        self.width, self.height = int(width), int(height)
        self.canvas_w, self.canvas_h = int(canvas_w), int(canvas_h)
        self.core = tuple(core) if core else (self.ox, self.oy, self.ox + self.width,
                                               self.oy + self.height)
        self.block = int(block)

    @property
    def origin(self) -> tuple[int, int]:
        return self.ox, self.oy


ACTIVE: Window | None = None


def set_active(win: Window | None) -> None:
    global ACTIVE
    ACTIVE = win


def active() -> Window | None:
    return ACTIVE


def origin() -> tuple[int, int]:
    return (ACTIVE.ox, ACTIVE.oy) if ACTIVE is not None else (0, 0)


def q(v: float) -> float:
    """v rounded to the 2**-24 grid (exact for |v| < 2**28)."""
    return math.floor(v * Q + 0.5) / Q


def q_array(a):
    a = np.asarray(a, dtype=np.float64)
    return np.floor(a * Q + 0.5) / Q


class WindowProjector:
    """The anchored projector seen from a window: canvas tiles, rounded to
    the 2**-24 grid, minus the window's origin."""

    def __init__(self, base, win: Window):
        self.base = base
        self.win = win
        self.ox, self.oy = win.ox, win.oy
        self.width, self.height = win.width, win.height
        self.meters_per_tile = base.meters_per_tile
        self.rotation = getattr(base, "rotation", 0.0)
        for name in ("south", "west", "north", "east", "min_x_m", "min_y_m",
                     "_transformer", "region"):
            if hasattr(base, name):
                setattr(self, name, getattr(base, name))

    def to_px(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = self.base.to_px(lat, lon)
        return q(x) - self.ox, q(y) - self.oy

    def to_latlon(self, px: float, py: float) -> tuple[float, float]:
        return self.base.to_latlon(px + self.ox, py + self.oy)

    def cell_grid(self) -> tuple[int, int]:
        return self.width // 300, self.height // 300

    def latlon_bbox(self):
        return self.base.latlon_bbox()


class GlobalQuantized:
    """The anchored projector itself, its output on the same 2**-24 grid the
    windows use, so a global pass and a window agree to the last bit."""

    def __init__(self, base):
        self.base = base
        self.width, self.height = base.width, base.height
        self.meters_per_tile = base.meters_per_tile
        self.rotation = getattr(base, "rotation", 0.0)
        for name in ("south", "west", "north", "east", "min_x_m", "min_y_m",
                     "_transformer", "region", "ox", "oy", "cw", "ch"):
            if hasattr(base, name):
                setattr(self, name, getattr(base, name))

    def to_px(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = self.base.to_px(lat, lon)
        return q(x), q(y)

    def to_latlon(self, px: float, py: float) -> tuple[float, float]:
        return self.base.to_latlon(px, py)

    def cell_grid(self):
        return self.base.cell_grid()

    def latlon_bbox(self):
        return self.base.latlon_bbox()

    def canvas_px(self, lats, lons):
        return self.base.canvas_px(lats, lons)

    def map_to_real(self, px, py):
        return self.base.map_to_real(px, py)

    def info(self):
        return self.base.info()


# ---- position hashes ---------------------------------------------------------------------

_MASK = (1 << 64) - 1
_G = 0x9E3779B97F4A7C15
_M1 = 0xBF58476D1CE4E5B9
_M2 = 0x94D049BB133111EB


def _mix_int(z: int) -> int:
    z &= _MASK
    z = ((z ^ (z >> 30)) * _M1) & _MASK
    z = ((z ^ (z >> 27)) * _M2) & _MASK
    return z ^ (z >> 31)


def seed_int(salt: int, *values: int) -> int:
    """A 64-bit hash of a salt and some integers (pure Python; equal to hash64)."""
    h = _mix_int((salt & _MASK) + _G)
    for v in values:
        h = _mix_int(h ^ ((int(v) & _MASK) + _G))
    return h


def uniform_int(salt: int, *values: int) -> float:
    return (seed_int(salt, *values) >> 11) * (1.0 / (1 << 53))


def _mix(z):
    z = z ^ (z >> np.uint64(30))
    z = z * np.uint64(_M1)
    z = z ^ (z >> np.uint64(27))
    z = z * np.uint64(_M2)
    return z ^ (z >> np.uint64(31))


def hash64(salt: int, *values):
    """seed_int over arrays (broadcast)."""
    with np.errstate(over="ignore"):
        h = _mix(np.asarray(((salt & _MASK) + _G) & _MASK, dtype=np.uint64))
        for v in values:
            v = np.asarray(v)
            v = v.astype(np.int64).view(np.uint64) if v.dtype != np.uint64 else v
            h = _mix(h ^ (v + np.uint64(_G)))
        return h


def uniform(salt: int, *values):
    """Floats in [0, 1) from hash64."""
    return (hash64(salt, *values) >> np.uint64(11)).astype(np.float64) * (1.0 / (1 << 53))


def pixel_uniform(salt: int, h: int, w: int, ox: int | None = None, oy: int | None = None,
                  rows: int = 512) -> np.ndarray:
    """uniform(salt, x, y) for every tile of an h x w window (float32 is not
    enough to compare against small shares, so float64), by strips."""
    if ox is None:
        ox, oy = origin()
    out = np.empty((h, w), dtype=np.float64)
    xs = np.arange(ox, ox + w, dtype=np.int64)[None, :]
    for top in range(0, h, rows):
        bottom = min(h, top + rows)
        ys = np.arange(oy + top, oy + bottom, dtype=np.int64)[:, None]
        out[top:bottom] = uniform(salt, xs, ys)
    return out


def uniform_at(salt: int, xs, ys, ox: int | None = None, oy: int | None = None):
    """uniform(salt, x, y) at window tiles (xs, ys)."""
    if ox is None:
        ox, oy = origin()
    return uniform(salt, np.asarray(xs, dtype=np.int64) + ox,
                   np.asarray(ys, dtype=np.int64) + oy)


# ---- absolute strips and blocks ---------------------------------------------------------------

def strips(h: int, size: int, oy: int | None = None):
    """(top, bottom) window rows, cut at absolute multiples of `size`."""
    if oy is None:
        oy = origin()[1]
    start = (oy // size) * size
    a = start
    while a < oy + h:
        top, bottom = max(a - oy, 0), min(a + size - oy, h)
        if bottom > top:
            yield top, bottom
        a += size


def block_picks(mask, step: int, salt: int, chance: float, ox: int | None = None,
                oy: int | None = None):
    """generator/rendering/vegetation._block_picks over absolute blocks: one
    tile from each step x step block of the canvas whose roll (a hash of the
    block) wins, chosen by a second hash. `chance` may be a function of the
    blocks' absolute indices (arrays bx, by). Window (x, y), absolute block order
    (row-major). A block cut by the window edge sees only its part (margin)."""
    if ox is None:
        ox, oy = origin()
    h, w = mask.shape
    if h == 0 or w == 0:
        return []
    bx0, by0 = ox // step, oy // step
    padl, padt = ox - bx0 * step, oy - by0 * step
    cols = -(-(padl + w) // step)
    rows = -(-(padt + h) // step)
    full = np.zeros((rows * step, cols * step), dtype=bool)
    full[padt:padt + h, padl:padl + w] = mask
    blocks = (full.reshape(rows, step, cols, step).transpose(0, 2, 1, 3)
              .reshape(rows * cols, step * step))
    count = blocks.sum(1)
    bys = (by0 + np.arange(rows, dtype=np.int64))[:, None]
    bxs = (bx0 + np.arange(cols, dtype=np.int64))[None, :]
    bxf = np.broadcast_to(bxs, (rows, cols)).ravel()
    byf = np.broadcast_to(bys, (rows, cols)).ravel()
    has = count > 0
    if not has.any():
        return []
    idx = np.nonzero(has)[0]
    roll = uniform(salt, bxf[idx], byf[idx])
    limit = chance(bxf[idx], byf[idx]) if callable(chance) else chance
    idx = idx[roll < limit]
    if idx.size == 0:
        return []
    k = np.floor(uniform(salt ^ 0x5A5A5A5A, bxf[idx], byf[idx]) * count[idx]).astype(np.int64)
    k = np.minimum(k, count[idx] - 1)
    sub = blocks[idx]
    cs = np.cumsum(sub, axis=1)
    at = np.argmax(cs > k[:, None], axis=1)
    r, c = np.divmod(idx, cols)
    xs = c * step + at % step - padl
    ys = r * step + at // step - padt
    return list(zip(xs.tolist(), ys.tolist()))


# ---- drawing in fixed blocks ----------------------------------------------------------------

_TEMP: dict[int, Image.Image] = {}


def _temp(size: int) -> Image.Image:
    im = _TEMP.get(size)
    if im is None:
        im = _TEMP[size] = Image.new("L", (size, size), 0)
    return im


def _flat(xy) -> list[tuple[float, float]]:
    xy = list(xy)
    if xy and not isinstance(xy[0], (list, tuple)):
        return [(float(xy[i]), float(xy[i + 1])) for i in range(0, len(xy), 2)]
    return [(float(p[0]), float(p[1])) for p in xy]


class BlockDraw:
    """ImageDraw.Draw for a window image, drawing each primitive inside fixed
    absolute blocks (see the module text). Coordinates are window tiles (the
    WindowProjector's frame); the image's own (0, 0) is at absolute `origin`
    (default: the window's)."""

    def __init__(self, image: Image.Image, origin_abs: tuple[int, int] | None = None,
                 win: Window | None = None):
        win = win or ACTIVE
        if win is None:
            raise RuntimeError("BlockDraw needs an active window")
        self.im = image
        self.wox, self.woy = win.ox, win.oy
        self.tox, self.toy = origin_abs if origin_abs is not None else (win.ox, win.oy)
        self.B = win.block

    # The pixel range a primitive can touch, in absolute tiles: (clipped to
    # the image, unclipped). Only the clipped part is pasted; the unclipped
    # part is what has to be wiped from a block's scratch picture afterwards.
    def _range(self, x0, y0, x1, y1, pad):
        W, H = self.im.size
        ux0 = int(math.floor(x0)) - pad + self.wox
        uy0 = int(math.floor(y0)) - pad + self.woy
        ux1 = int(math.ceil(x1)) + pad + 1 + self.wox
        uy1 = int(math.ceil(y1)) + pad + 1 + self.woy
        ax0, ay0 = max(ux0, self.tox), max(uy0, self.toy)
        ax1, ay1 = min(ux1, self.tox + W), min(uy1, self.toy + H)
        if ax1 <= ax0 or ay1 <= ay0:
            return None
        return (ax0, ay0, ax1, ay1), (ux0, uy0, ux1, uy1)

    def _run(self, rng, paint, fill) -> None:
        """For each block the clipped range touches: paint(draw, dx, dy) on the
        block's scratch picture with window coordinates shifted by (dx, dy) into
        the block frame, paste `fill` through it, and wipe the scratch."""
        (ax0, ay0, ax1, ay1), (ux0, uy0, ux1, uy1) = rng
        B = self.B
        tmp = _temp(B)
        for by in range(ay0 // B, (ay1 - 1) // B + 1):
            for bx in range(ax0 // B, (ax1 - 1) // B + 1):
                bx0, by0 = bx * B, by * B
                cx0, cy0 = max(ax0, bx0), max(ay0, by0)
                cx1, cy1 = min(ax1, bx0 + B), min(ay1, by0 + B)
                if cx1 <= cx0 or cy1 <= cy0:
                    continue
                draw = ImageDraw.Draw(tmp)
                paint(draw, self.wox - bx0, self.woy - by0)
                mask = tmp.crop((cx0 - bx0, cy0 - by0, cx1 - bx0, cy1 - by0))
                self.im.paste(fill, (cx0 - self.tox, cy0 - self.toy,
                                     cx1 - self.tox, cy1 - self.toy), mask)
                # Wipe everything this primitive can have drawn in the block,
                # inside the image or not (it never draws past its own range).
                tmp.paste(0, (max(ux0, bx0) - bx0, max(uy0, by0) - by0,
                              min(ux1, bx0 + B) - bx0, min(uy1, by0 + B) - by0))

    def polygon(self, xy, fill=None, outline=None) -> None:
        pts = _flat(xy)
        if not pts or fill is None:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        rng = self._range(min(xs), min(ys), max(xs), max(ys), 2)
        if rng is None:
            return

        def paint(draw, dx, dy):
            draw.polygon([(x + dx, y + dy) for x, y in pts], fill=255)
        self._run(rng, paint, fill)

    def polygons(self, rings, fill) -> None:
        """Many polygons of one fill, batched per block (the same pixels as
        drawing them one by one)."""
        items = []
        for ring in rings:
            pts = _flat(ring)
            if len(pts) < 1:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            rng = self._range(min(xs), min(ys), max(xs), max(ys), 2)
            if rng is not None:
                items.append((rng, pts))
        self._batched(items, fill, lambda draw, pts, dx, dy: draw.polygon(
            [(x + dx, y + dy) for x, y in pts], fill=255))

    def _batched(self, items, fill, paint_one) -> None:
        B = self.B
        by_block: dict = {}
        for rng, payload in items:
            ax0, ay0, ax1, ay1 = rng[0]
            for by in range(ay0 // B, (ay1 - 1) // B + 1):
                for bx in range(ax0 // B, (ax1 - 1) // B + 1):
                    by_block.setdefault((by, bx), []).append((rng, payload))
        tmp = _temp(B)
        for (by, bx), group in sorted(by_block.items()):
            bx0, by0 = bx * B, by * B
            draw = ImageDraw.Draw(tmp)
            dx, dy = self.wox - bx0, self.woy - by0
            cx0 = cy0 = wx0 = wy0 = 1 << 60
            cx1 = cy1 = wx1 = wy1 = -(1 << 60)
            for rng, payload in group:
                paint_one(draw, payload, dx, dy)
                (a0, b0, a1, b1), (u0, v0, u1, v1) = rng
                cx0, cy0, cx1, cy1 = min(cx0, a0), min(cy0, b0), max(cx1, a1), max(cy1, b1)
                wx0, wy0, wx1, wy1 = min(wx0, u0), min(wy0, v0), max(wx1, u1), max(wy1, v1)
            cx0, cy0 = max(cx0, bx0), max(cy0, by0)
            cx1, cy1 = min(cx1, bx0 + B), min(cy1, by0 + B)
            if cx1 > cx0 and cy1 > cy0:
                mask = tmp.crop((cx0 - bx0, cy0 - by0, cx1 - bx0, cy1 - by0))
                self.im.paste(fill, (cx0 - self.tox, cy0 - self.toy,
                                     cx1 - self.tox, cy1 - self.toy), mask)
            tmp.paste(0, (max(wx0, bx0) - bx0, max(wy0, by0) - by0,
                          min(wx1, bx0 + B) - bx0, min(wy1, by0 + B) - by0))

    def composite(self, rings_values, fill) -> None:
        """Rings drawn in order onto one mask, 255 or 0 each (outer rings and
        the holes cut from them), and `fill` pasted through it. In each block
        only the rings that reach it are drawn (the others cannot change it)."""
        items = []
        for r, v in rings_values:
            pts = _flat(r)
            if len(pts) < 3:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            rng = self._range(min(xs), min(ys), max(xs), max(ys), 2)
            if rng is not None:
                items.append((rng, (pts, v)))
        if not items:
            return
        B = self.B
        blocks = set()
        for rng, _payload in items:
            ax0, ay0, ax1, ay1 = rng[0]
            for by in range(ay0 // B, (ay1 - 1) // B + 1):
                for bx in range(ax0 // B, (ax1 - 1) // B + 1):
                    blocks.add((by, bx))
        tmp = _temp(B)
        for by, bx in sorted(blocks):
            bx0, by0 = bx * B, by * B
            draw = ImageDraw.Draw(tmp)
            dx, dy = self.wox - bx0, self.woy - by0
            cx0 = cy0 = wx0 = wy0 = 1 << 60
            cx1 = cy1 = wx1 = wy1 = -(1 << 60)
            for rng, (pts, v) in items:
                (a0, b0, a1, b1), (u0, v0, u1, v1) = rng
                if u1 <= bx0 or u0 >= bx0 + B or v1 <= by0 or v0 >= by0 + B:
                    continue
                draw.polygon([(x + dx, y + dy) for x, y in pts], fill=v)
                cx0, cy0, cx1, cy1 = min(cx0, a0), min(cy0, b0), max(cx1, a1), max(cy1, b1)
                wx0, wy0, wx1, wy1 = min(wx0, u0), min(wy0, v0), max(wx1, u1), max(wy1, v1)
            cx0, cy0 = max(cx0, bx0), max(cy0, by0)
            cx1, cy1 = min(cx1, bx0 + B), min(cy1, by0 + B)
            if cx1 > cx0 and cy1 > cy0:
                mask = tmp.crop((cx0 - bx0, cy0 - by0, cx1 - bx0, cy1 - by0))
                self.im.paste(fill, (cx0 - self.tox, cy0 - self.toy,
                                     cx1 - self.tox, cy1 - self.toy), mask)
            if wx1 > wx0:
                tmp.paste(0, (max(wx0, bx0) - bx0, max(wy0, by0) - by0,
                              min(wx1, bx0 + B) - bx0, min(wy1, by0 + B) - by0))

    def ellipses(self, boxes, fill) -> None:
        """Many ellipses of one fill, batched per block."""
        items = []
        for xy in boxes:
            x0, y0, x1, y1 = (float(v) for v in xy)
            rng = self._range(x0, y0, x1, y1, 2)
            if rng is not None:
                items.append((rng, (x0, y0, x1, y1)))
        self._batched(items, fill, lambda draw, b, dx, dy: draw.ellipse(
            (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy), fill=255))

    def line(self, xy, fill=None, width: int = 1, joint=None) -> None:
        pts = _flat(xy)
        if not pts or fill is None:
            return
        width = int(width)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        rng = self._range(min(xs), min(ys), max(xs), max(ys), width // 2 + 3)
        if rng is None:
            return

        def paint(draw, dx, dy):
            draw.line([(x + dx, y + dy) for x, y in pts], fill=255, width=width, joint=joint)
        self._run(rng, paint, fill)

    def ellipse(self, xy, fill=None, outline=None) -> None:
        if fill is None:
            return
        x0, y0, x1, y1 = (float(v) for v in xy)
        rng = self._range(x0, y0, x1, y1, 2)
        if rng is None:
            return

        def paint(draw, dx, dy):
            draw.ellipse((x0 + dx, y0 + dy, x1 + dx, y1 + dy), fill=255)
        self._run(rng, paint, fill)

    def rectangle(self, xy, fill=None, outline=None) -> None:
        if fill is None:
            return
        x0, y0, x1, y1 = (float(v) for v in xy)
        rng = self._range(x0, y0, x1, y1, 2)
        if rng is None:
            return

        def paint(draw, dx, dy):
            draw.rectangle((x0 + dx, y0 + dy, x1 + dx, y1 + dy), fill=255)
        self._run(rng, paint, fill)

    def point(self, xy, fill=None) -> None:
        if fill is None:
            return
        for x, y in _flat(xy):
            ix, iy = math.floor(x + 0.5), math.floor(y + 0.5)
            px, py = ix + self.wox - self.tox, iy + self.woy - self.toy
            if 0 <= px < self.im.size[0] and 0 <= py < self.im.size[1]:
                self.im.putpixel((px, py), fill)


def Draw(image: Image.Image):
    """BlockDraw while a window is active, else Pillow's own."""
    return BlockDraw(image) if ACTIVE is not None else ImageDraw.Draw(image)
