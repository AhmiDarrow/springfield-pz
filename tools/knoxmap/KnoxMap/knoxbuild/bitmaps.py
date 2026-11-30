"""Read the map's bitmaps without holding three copies of them.

``np.array(Image.open(p).convert("RGB"))`` decodes the file into a PIL image,
converts it into a second one and copies that into an array: about three times
the bitmap at once. A 285 Mpx map is 855 MB as an array, so that was 2.5 GB
before the building step had done anything.

The renderer writes plain 24-bit (landscape, vegetation) and 8-bit (road
hierarchy) BMPs. For those the pixels are read straight off the disk a strip of
rows at a time into one preallocated array, so the peak is the array and a
strip. Any other BMP, or a file this cannot make sense of, goes through Pillow
as before.
"""
from __future__ import annotations

import os
import struct

import numpy as np
from PIL import Image

STRIP_ROWS = 256


def _bmp_header(path: str):
    """(width, height, bottom_up, bits, data_offset) of a plain BMP, else None."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(54)
    except OSError:
        return None
    if len(head) < 54 or head[:2] != b"BM":
        return None
    offset, = struct.unpack_from("<I", head, 10)
    size, width, height, planes, bits, compression = struct.unpack_from(
        "<IiiHHI", head, 14)
    if size < 40 or compression != 0 or planes != 1 or width <= 0 or height == 0:
        return None
    return width, abs(height), height > 0, bits, offset


def _fast(path: str, bits_wanted: int, crop, step: int = 1):
    hdr = _bmp_header(path)
    if hdr is None or hdr[3] != bits_wanted:
        return None
    width, height, bottom_up, bits, offset = hdr
    bpp = bits // 8
    stride = (width * bpp + 3) // 4 * 4
    if os.path.getsize(path) < offset + stride * height:
        return None
    out_h, out_w = height, width
    if crop is not None:
        out_h, out_w = min(crop[0], height), min(crop[1], width)
    if step > 1:
        # Every step-th pixel in each direction: a picture to look at, not to
        # measure, so the full bitmap is never held.
        rows = range(0, out_h, step)
        cols = slice(0, out_w, step)
        shape = (len(rows), len(range(0, out_w, step))) + ((3,) if bpp == 3 else ())
        out = np.empty(shape, dtype=np.uint8)
        raw = np.memmap(path, dtype=np.uint8, mode="r", offset=offset,
                        shape=(height, stride))
        try:
            for n, y in enumerate(rows):
                line = raw[height - 1 - y] if bottom_up else raw[y]
                if bpp == 3:
                    out[n] = line[:out_w * 3].reshape(out_w, 3)[cols][:, ::-1]
                else:
                    out[n] = line[:out_w][cols]
        finally:
            del raw
        return out
    shape = (out_h, out_w, 3) if bpp == 3 else (out_h, out_w)
    out = np.empty(shape, dtype=np.uint8)
    raw = np.memmap(path, dtype=np.uint8, mode="r", offset=offset,
                    shape=(height, stride))
    try:
        for top in range(0, out_h, STRIP_ROWS):
            bottom = min(top + STRIP_ROWS, out_h)
            if bottom_up:
                # File row 0 is the bottom of the picture.
                src = raw[height - bottom:height - top][::-1]
            else:
                src = raw[top:bottom]
            if bpp == 3:
                px = src[:, :out_w * 3].reshape(bottom - top, out_w, 3)
                out[top:bottom] = px[:, :, ::-1]          # BGR -> RGB
            else:
                out[top:bottom] = src[:, :out_w]
    finally:
        del raw
    return out


def read_rgb(path: str, crop: tuple[int, int] | None = None,
             step: int = 1) -> np.ndarray:
    """The picture as a (height, width, 3) uint8 array. `crop` is (rows, cols);
    `step` keeps every step-th pixel, for a smaller picture of a big map."""
    arr = _fast(path, 24, crop, step)
    if arr is not None:
        return arr
    with Image.open(path) as img:
        arr = np.array(img.convert("RGB"))
    arr = arr[:crop[0], :crop[1]] if crop else arr
    return arr[::step, ::step] if step > 1 else arr


def read_gray(path: str, crop: tuple[int, int] | None = None) -> np.ndarray:
    """The picture as a (height, width) uint8 array of grey levels."""
    arr = _fast(path, 8, crop)
    if arr is not None:
        # An 8-bit BMP is palette indices; the renderer writes a grey ramp, so
        # they are the grey levels. Check, rather than trust it.
        with Image.open(path) as img:
            pal = img.getpalette()
        if pal is None or all(pal[i * 3] == i for i in range(256)
                              if i * 3 < len(pal)):
            return arr
    with Image.open(path) as img:
        arr = np.array(img.convert("L"))
    return arr[:crop[0], :crop[1]] if crop else arr


def same_colour(rgb: np.ndarray, colour) -> np.ndarray:
    """Boolean mask of the pixels equal to `colour`, without the (h, w, 3)
    boolean that ``np.all(rgb == colour, axis=2)`` builds."""
    r, g, b = colour[:3]
    mask = rgb[:, :, 0] == r
    mask &= rgb[:, :, 1] == g
    mask &= rgb[:, :, 2] == b
    return mask


def cell_hashes(path: str, cell: int) -> dict[tuple[int, int], str]:
    """A fingerprint of each cell x cell square of a picture, keyed (column, row).

    For telling which squares of a big bitmap changed between two builds without
    keeping the old bitmap: only the picture's bytes are read, a band of rows at
    a time. Two pictures give the same fingerprint for a square exactly when
    its pixels are the same. A square at the edge is just smaller.
    """
    import hashlib

    out: dict[tuple[int, int], str] = {}
    hdr = _bmp_header(path)
    if hdr is not None and hdr[3] in (8, 24):
        width, height, bottom_up, bits, offset = hdr
        bpp = bits // 8
        stride = (width * bpp + 3) // 4 * 4
        if os.path.getsize(path) >= offset + stride * height:
            raw = np.memmap(path, dtype=np.uint8, mode="r", offset=offset,
                            shape=(height, stride))
            try:
                for cy, y0 in enumerate(range(0, height, cell)):
                    y1 = min(y0 + cell, height)
                    band = raw[height - y1:height - y0] if bottom_up else raw[y0:y1]
                    for cx, x0 in enumerate(range(0, width, cell)):
                        part = band[:, x0 * bpp:min(x0 + cell, width) * bpp]
                        out[(cx, cy)] = hashlib.blake2b(
                            np.ascontiguousarray(part).tobytes(), digest_size=12).hexdigest()
            finally:
                del raw
            return out
    with Image.open(path) as img:
        arr = np.array(img.convert("RGB"))
    for cy, y0 in enumerate(range(0, arr.shape[0], cell)):
        for cx, x0 in enumerate(range(0, arr.shape[1], cell)):
            out[(cx, cy)] = hashlib.blake2b(
                np.ascontiguousarray(arr[y0:y0 + cell, x0:x0 + cell]).tobytes(),
                digest_size=12).hexdigest()
    return out


def read_rgb_rows(path: str, top: int, bottom: int, width: int | None = None) -> np.ndarray:
    """Rows top..bottom (exclusive) of the picture, as a (rows, width, 3) array.

    For working down a big bitmap a strip at a time: only that strip is read,
    where opening the picture and converting it holds all of it, twice."""
    hdr = _bmp_header(path)
    if hdr is not None and hdr[3] == 24:
        w, height, bottom_up, _bits, offset = hdr
        bottom = min(bottom, height)
        top = max(0, min(top, bottom))
        cols = min(width, w) if width else w
        stride = (w * 3 + 3) // 4 * 4
        if os.path.getsize(path) >= offset + stride * height:
            raw = np.memmap(path, dtype=np.uint8, mode="r", offset=offset,
                            shape=(height, stride))
            try:
                band = raw[height - bottom:height - top][::-1] if bottom_up else raw[top:bottom]
                return np.ascontiguousarray(
                    band[:, :cols * 3].reshape(bottom - top, cols, 3)[:, :, ::-1])
            finally:
                del raw
    with Image.open(path) as img:
        w, h = img.size
        cols = min(width, w) if width else w
        return np.array(img.convert("RGB").crop((0, top, cols, min(bottom, h))))


# ---- big bitmaps written and read a window at a time ----------------------------------------
#
# The metro region's bitmaps are drawn in sections (generator/sectioned.py):
# each one is made empty at its full size first, with exactly the header
# Pillow writes, and every section then writes its own rectangle of it.

BMP_MAX_SIDE = 0x7FFFFFFF          # biWidth / biHeight are signed 32-bit


def bmp_header(mode: str, width: int, height: int) -> bytes:
    """The header (and, for "L", the grey palette) Pillow writes for a plain
    bottom-up BMP of this mode and size.

    A BMP's two size fields (bfSize, the file's length, and biSizeImage, the
    pixels' length) are unsigned 32-bit. A picture whose file passes 4 GiB (a
    24-bit one of more than about 1.43 G pixels, such as a 43800x36900
    canvas) cannot state them, so both are then written 0: BI_RGB allows 0
    for biSizeImage, and readers take a 0 bfSize as unknown. (Pillow cannot
    write such a file at all.) Every reader here, Pillow's and knoxlots' work
    from the offset, width, height and row stride, never these two fields,
    and check the file's real length against them."""
    if mode == "RGB":
        bits, palette = 24, b""
    elif mode == "L":
        bits, palette = 8, bytes(v for i in range(256) for v in (i, i, i, 0))
    else:
        raise ValueError(f"no plain BMP for mode {mode}")
    width, height = int(width), int(height)
    if not (0 < width <= BMP_MAX_SIDE and 0 < height <= BMP_MAX_SIDE):
        raise ValueError(f"no BMP of {width}x{height}")
    stride = (width * bits // 8 + 3) // 4 * 4
    image = stride * height
    offset = 14 + 40 + len(palette)
    colours = 256 if mode == "L" else 0
    if offset + image > 0xFFFFFFFF:
        file_size = image_size = 0
    else:
        file_size, image_size = offset + image, image
    return (b"BM" + struct.pack("<IHHI", file_size, 0, 0, offset)
            + struct.pack("<IiiHHIIiiII", 40, width, height, 1, bits, 0, image_size,
                          3780, 3780, colours, colours) + palette)


def bmp_bytes(mode: str, width: int, height: int) -> int:
    """The length of the file create_bmp makes for this mode and size."""
    stride = (int(width) * (3 if mode == "RGB" else 1) + 3) // 4 * 4
    return len(bmp_header(mode, width, height)) + stride * int(height)


def create_bmp(path: str, mode: str, width: int, height: int) -> None:
    """A BMP of this size whose pixels are all zero, written header first and
    then grown to its full length (the operating system fills the rest)."""
    head = bmp_header(mode, width, height)
    width, height = int(width), int(height)
    stride = (width * (3 if mode == "RGB" else 1) + 3) // 4 * 4
    part = path + ".part"
    with open(part, "wb") as fh:
        fh.write(head)
        fh.truncate(len(head) + stride * height)
    os.replace(part, path)


def write_window(path: str, x0: int, y0: int, arr: np.ndarray) -> None:
    """Pixels (rows, cols[, 3]) of an RGB or grey array into a plain BMP at
    column x0, row y0 (rows counted from the top), in place."""
    hdr = _bmp_header(path)
    if hdr is None or hdr[3] not in (8, 24):
        raise ValueError(f"{path} is not a plain 8- or 24-bit BMP")
    width, height, bottom_up, bits, offset = hdr
    bpp = bits // 8
    stride = (width * bpp + 3) // 4 * 4
    rows, cols = arr.shape[:2]
    if x0 < 0 or y0 < 0 or x0 + cols > width or y0 + rows > height:
        raise ValueError(f"window {x0},{y0} {cols}x{rows} is off {path} ({width}x{height})")
    if bpp == 3:
        data = np.ascontiguousarray(np.asarray(arr, dtype=np.uint8)[:, :, ::-1])
    else:
        data = np.ascontiguousarray(np.asarray(arr, dtype=np.uint8))
    with open(path, "r+b") as fh:
        for r in range(rows):
            y = y0 + r
            line = height - 1 - y if bottom_up else y
            fh.seek(offset + line * stride + x0 * bpp)
            fh.write(data[r].tobytes())


def read_window(path: str, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
    """Rows y0..y1 and columns x0..x1 (exclusive) of a plain 8- or 24-bit BMP,
    as (rows, cols, 3) RGB or (rows, cols) grey; off the picture reads as 0."""
    hdr = _bmp_header(path)
    if hdr is None or hdr[3] not in (8, 24):
        raise ValueError(f"{path} is not a plain 8- or 24-bit BMP")
    width, height, bottom_up, bits, offset = hdr
    bpp = bits // 8
    stride = (width * bpp + 3) // 4 * 4
    shape = (y1 - y0, x1 - x0) + ((3,) if bpp == 3 else ())
    out = np.zeros(shape, dtype=np.uint8)
    ya, yb = max(0, y0), min(height, y1)
    xa, xb = max(0, x0), min(width, x1)
    if ya >= yb or xa >= xb:
        return out
    with open(path, "rb") as fh:
        for y in range(ya, yb):
            line = height - 1 - y if bottom_up else y
            fh.seek(offset + line * stride + xa * bpp)
            row = np.frombuffer(fh.read((xb - xa) * bpp), dtype=np.uint8)
            if bpp == 3:
                out[y - y0, xa - x0:xb - x0] = row.reshape(-1, 3)[:, ::-1]
            else:
                out[y - y0, xa - x0:xb - x0] = row
    return out
