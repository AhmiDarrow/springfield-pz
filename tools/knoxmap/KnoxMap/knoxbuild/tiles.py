"""Whole-canvas arrays held as blocks, for the metro region's build.

The metro canvas is about 1.6 billion tiles. The building step kept several
arrays of it whole (occupied, lots, the road weights, the road classes, the
ground under the street finder...), a byte or more a tile each. A TileGrid
looks like such an array to the code that reads and writes it - .shape, and
[y0:y1, x0:x1] / [y, x] reads and writes - but holds only the blocks that
have been written or loaded: a block of a grid with no `loader` that nobody
wrote reads as the fill and is not kept (so reading all of `occupied`, a
section at a time, holds nothing new); a grid with a `loader` makes a block
on demand by reading it off the bitmaps, and keeps it, or with `cache` keeps
only the last `cache` blocks it used plus the ones written.

Everything the build asks of these grids is the same answer the whole array
gave; only where it lives differs.
"""
from __future__ import annotations

from collections import OrderedDict

import numpy as np

BLOCK = 512


class TileGrid:
    lazy = True

    def __init__(self, height: int, width: int, dtype=np.bool_, channels: int | None = None,
                 block: int = BLOCK, loader=None, fill=0, cache: int | None = None):
        self.shape = (int(height), int(width)) + ((int(channels),) if channels else ())
        self.dtype = np.dtype(dtype)
        self.block = int(block)
        self.loader = loader
        self.fill = fill
        self.cache = cache
        self.blocks: OrderedDict = OrderedDict()
        self.dirty: set = set()
        self._fills: dict = {}

    @property
    def height(self) -> int:
        return self.shape[0]

    @property
    def width(self) -> int:
        return self.shape[1]

    def __array__(self, *args, **kwargs):
        raise TypeError("a TileGrid is never made into one whole array")

    def _fill_block(self, h: int, w: int) -> np.ndarray:
        """A read-only block of the fill, shared by every unwritten block of
        this size: reading a grid with no loader holds nothing new."""
        b = self._fills.get((h, w))
        if b is None:
            b = np.full((h, w) + self.shape[2:], self.fill, dtype=self.dtype)
            b.flags.writeable = False
            self._fills[(h, w)] = b
        return b

    def _get(self, by: int, bx: int, write: bool = False) -> np.ndarray:
        key = (by, bx)
        b = self.blocks.get(key)
        if b is None:
            B = self.block
            y0, x0 = by * B, bx * B
            h, w = min(B, self.shape[0] - y0), min(B, self.shape[1] - x0)
            if self.loader is None and not write:
                # Never written, and nothing to load: the fill, not kept.
                return self._fill_block(h, w)
            if self.loader is not None:
                b = np.array(self.loader(y0, x0, y0 + h, x0 + w), dtype=self.dtype)
            else:
                b = np.full((h, w) + self.shape[2:], self.fill, dtype=self.dtype)
            self.blocks[key] = b
            if self.cache is not None and len(self.blocks) > self.cache:
                for old in list(self.blocks):
                    if len(self.blocks) <= self.cache:
                        break
                    if old not in self.dirty and old != key:
                        del self.blocks[old]
        elif self.cache is not None:
            self.blocks.move_to_end(key)
        if write:
            self.dirty.add(key)
        return b

    def _ranges(self, key):
        if not isinstance(key, tuple) or len(key) < 2:
            raise TypeError("a TileGrid is indexed [rows, columns]")
        ky, kx = key[0], key[1]
        out = []
        for k, size in ((ky, self.shape[0]), (kx, self.shape[1])):
            if isinstance(k, slice):
                start, stop, step = k.indices(size)
                if step != 1:
                    raise TypeError("a TileGrid slice has step 1")
                out.append((start, max(start, stop), False))
            else:
                i = int(k)
                if i < 0:
                    i += size
                if not 0 <= i < size:
                    raise IndexError(f"index {k} is off a TileGrid of {size}")
                out.append((i, i + 1, True))
        return out, key[2:]

    def __getitem__(self, key):
        ((y0, y1, ys), (x0, x1, xs)), rest = self._ranges(key)
        out = np.empty((y1 - y0, x1 - x0) + self.shape[2:], dtype=self.dtype)
        B = self.block
        for by in range(y0 // B, (y1 - 1) // B + 1) if y1 > y0 else ():
            for bx in range(x0 // B, (x1 - 1) // B + 1) if x1 > x0 else ():
                b = self._get(by, bx)
                a0, a1 = max(y0, by * B), min(y1, by * B + B)
                c0, c1 = max(x0, bx * B), min(x1, bx * B + B)
                out[a0 - y0:a1 - y0, c0 - x0:c1 - x0] = b[a0 - by * B:a1 - by * B,
                                                          c0 - bx * B:c1 - bx * B]
        if ys and xs:
            out = out[0, 0]
        elif ys:
            out = out[0]
        elif xs:
            out = out[:, 0]
        return out[rest] if rest else out

    def __setitem__(self, key, value) -> None:
        ((y0, y1, ys), (x0, x1, xs)), rest = self._ranges(key)
        if rest:
            raise TypeError("a TileGrid is written by [rows, columns] only")
        if y1 <= y0 or x1 <= x0:
            return
        v = np.asarray(value, dtype=self.dtype)
        if xs and not ys and v.ndim >= 1:
            v = v.reshape((v.shape[0], 1) + v.shape[1:])
        val = np.broadcast_to(v, (y1 - y0, x1 - x0) + self.shape[2:])
        B = self.block
        for by in range(y0 // B, (y1 - 1) // B + 1):
            for bx in range(x0 // B, (x1 - 1) // B + 1):
                b = self._get(by, bx, write=True)
                a0, a1 = max(y0, by * B), min(y1, by * B + B)
                c0, c1 = max(x0, bx * B), min(x1, bx * B + B)
                b[a0 - by * B:a1 - by * B, c0 - bx * B:c1 - bx * B] = \
                    val[a0 - y0:a1 - y0, c0 - x0:c1 - x0]

    def window(self, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        """[y0:y1, x0:x1] with whatever lies off the canvas read as the fill."""
        out = np.full((y1 - y0, x1 - x0) + self.shape[2:], self.fill, dtype=self.dtype)
        ya, yb = max(0, y0), min(self.shape[0], y1)
        xa, xb = max(0, x0), min(self.shape[1], x1)
        if ya < yb and xa < xb:
            out[ya - y0:yb - y0, xa - x0:xb - x0] = self[ya:yb, xa:xb]
        return out

    def put_window(self, y0: int, x0: int, arr) -> None:
        """Write `arr` at (y0, x0), the part on the canvas."""
        arr = np.asarray(arr)
        h, w = arr.shape[:2]
        ya, yb = max(0, y0), min(self.shape[0], y0 + h)
        xa, xb = max(0, x0), min(self.shape[1], x0 + w)
        if ya < yb and xa < xb:
            self[ya:yb, xa:xb] = arr[ya - y0:yb - y0, xa - x0:xb - x0]

    def nonzero_blocks(self):
        """(y0, x0, block) of every block held that has anything in it."""
        B = self.block
        for (by, bx), b in sorted(self.blocks.items()):
            if b.any():
                yield by * B, bx * B, b

    def nbytes(self) -> int:
        return sum(b.nbytes for b in self.blocks.values())

    # Pickled (the block plan's state.pkl holds `occupied`) a bool grid's
    # blocks go as bits: an eighth of the bytes (about 0.2 GB rather than 1.6
    # on the metro, where buildings stand in 6,081 of its 7,007 blocks). The
    # same blocks come back.
    def __getstate__(self):
        state = dict(self.__dict__)
        state["_fills"] = {}
        if self.dtype == np.bool_:
            state["blocks"] = OrderedDict(
                (key, ("bits", b.shape, np.packbits(b, axis=None)))
                for key, b in self.blocks.items())
        return state

    def __setstate__(self, state):
        blocks = state.get("blocks") or OrderedDict()
        out = OrderedDict()
        for key, b in blocks.items():
            if isinstance(b, tuple) and len(b) == 3 and b[0] == "bits":
                shape, bits = b[1], b[2]
                b = np.unpackbits(bits, count=int(np.prod(shape))).astype(np.bool_).reshape(shape)
            out[key] = b
        state["blocks"] = out
        self.__dict__.update(state)


def bmp_loader(path: str):
    """A TileGrid loader reading blocks off a plain 8- or 24-bit BMP."""
    from .bitmaps import read_window

    def load(y0, x0, y1, x1):
        return read_window(path, x0, y0, x1, y1)
    return load
