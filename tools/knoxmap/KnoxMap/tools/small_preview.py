"""A small copy of a map's preview, made without holding the whole picture.

The spawn picker's picture (tools/make_map_mod.py write_spawn_pyramid, and
Springfield's tools/spawn_map_icons.py) is at most 4096 pixels across, but it
was made by decoding the map's whole <map>_preview.png, converting it and
resizing it: a 43800 x 36900 metro preview is 1.6 G pixels, 4.8 GB as RGB and
about twice that with the converted copy. Here the PNG is read a strip of rows
at a time, each strip box-reduced as it comes, so only the reduced picture and
one strip are ever held (a few hundred MB for the metro).

Each strip is unfiltered by Pillow itself: the strip's raw (still filtered)
rows go into a small in-memory PNG behind the last decoded row of the strip
before it, which is what PNG's Up, Average and Paeth filters refer to. So every
filter type decodes exactly as a whole-file decode would.

The result is kept next to the preview (<map>_preview_small<N>.png), keyed by
the preview's size, mtime and pixel size, so the second reader, and the next
run, read the small one instead.

Standard library plus Pillow only; no KnoxMap imports, so a tool outside
KnoxMap can load it by path.
"""
from __future__ import annotations

import io
import os
import struct
import zlib

from PIL import Image, PngImagePlugin

SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Bytes per pixel of an 8-bit PNG, by colour type.
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
STRIP_BYTES = 32 << 20          # raw rows per strip, before reduction
CACHE_KEY = "knoxmap-small-preview"
CACHE_VERSION = 1


def _chunks(fh):
    if fh.read(8) != SIGNATURE:
        raise ValueError("not a PNG")
    while True:
        head = fh.read(8)
        if len(head) < 8:
            return
        length, kind = struct.unpack(">I4s", head)
        if kind == b"IDAT":
            # Not read here: the caller streams it.
            yield kind, length
            fh.seek(length + 4, os.SEEK_CUR)
            continue
        data = fh.read(length)
        fh.read(4)
        yield kind, data
        if kind == b"IEND":
            return


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def _header(path: str):
    """(width, height, colour type, extra chunks) for a PNG this module can
    stream, else None (interlaced, 16-bit, or not a PNG)."""
    try:
        with open(path, "rb") as fh:
            ihdr = None
            extra = []
            for kind, data in _chunks(fh):
                if kind == b"IHDR":
                    ihdr = struct.unpack(">IIBBBBB", data)
                elif kind in (b"PLTE", b"tRNS"):
                    extra.append(_chunk(kind, data))
                elif kind == b"IDAT":
                    break
    except (OSError, ValueError, struct.error):
        return None
    if not ihdr:
        return None
    w, h, depth, colour, _comp, _filt, interlace = ihdr
    if depth != 8 or interlace != 0 or colour not in CHANNELS:
        return None
    return w, h, colour, extra


def _idat_stream(path: str, block: int = 1 << 20):
    """The decompressed image data, a piece at a time."""
    inflate = zlib.decompressobj()
    with open(path, "rb") as fh:
        fh.read(8)
        while True:
            head = fh.read(8)
            if len(head) < 8:
                break
            length, kind = struct.unpack(">I4s", head)
            if kind != b"IDAT":
                fh.seek(length + 4, os.SEEK_CUR)
                if kind == b"IEND":
                    break
                continue
            left = length
            while left:
                data = fh.read(min(block, left))
                if not data:
                    raise ValueError("PNG cut short")
                left -= len(data)
                out = inflate.decompress(data)
                if out:
                    yield out
            fh.read(4)
    tail = inflate.flush()
    if tail:
        yield tail


def _decode_rows(w: int, colour: int, extra: list, prev: bytes | None, raw: bytes,
                 rows: int) -> Image.Image:
    """`rows` filtered rows (filter byte + pixels each) as an image, unfiltered
    by Pillow against `prev`, the unfiltered row above them (None at the top)."""
    if prev is not None:
        raw = b"\x00" + prev + raw
        height = rows + 1
    else:
        height = rows
    png = (SIGNATURE
           + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, height, 8, colour, 0, 0, 0))
           + b"".join(extra)
           + _chunk(b"IDAT", zlib.compress(raw, 0))
           + _chunk(b"IEND", b""))
    im = Image.open(io.BytesIO(png))
    im.load()
    if prev is not None:
        im = im.crop((0, 1, w, height))
    return im


def reduction(width: int, height: int, max_px: int) -> int:
    """The box factor taken while streaming: what keeps the reduced picture
    at least twice the final size, so the last resize is still a LANCZOS one."""
    return max(1, max(width, height) // (2 * max_px))


def target_size(width: int, height: int, max_px: int) -> tuple[int, int]:
    """What write_spawn_pyramid has always made: the picture scaled to at
    most max_px across, never enlarged."""
    scale = min(1.0, max_px / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def _rgb(im: Image.Image) -> Image.Image:
    return im if im.mode == "RGB" else im.convert("RGB")


def stream_reduce(path: str, factor: int) -> tuple[Image.Image, tuple[int, int]] | None:
    """The PNG box-reduced by `factor` (Image.reduce), read a strip at a time.
    None if the PNG is not one this can stream."""
    head = _header(path)
    if head is None:
        return None
    w, h, colour, extra = head
    bpp = CHANNELS[colour]
    stride = 1 + w * bpp
    # Strips are whole multiples of the factor, so each reduces on its own
    # exactly as the full picture would.
    per = max(factor, (STRIP_BYTES // stride) // factor * factor)
    out = Image.new("RGB", (-(-w // factor), -(-h // factor)))
    pending = bytearray()
    prev = None
    top = 0
    for piece in _idat_stream(path):
        pending += piece
        while top < h:
            n = min(per, h - top)
            if len(pending) < n * stride:
                break
            strip = _decode_rows(w, colour, extra, prev, bytes(pending[:n * stride]), n)
            del pending[:n * stride]
            prev = strip.crop((0, n - 1, w, n)).tobytes()
            strip = _rgb(strip)
            out.paste(strip.reduce(factor) if factor > 1 else strip, (0, top // factor))
            top += n
    if top != h:
        raise ValueError(f"{path}: {top} rows decoded, {h} expected")
    return out, (w, h)


def _whole(path: str, max_px: int) -> tuple[Image.Image, tuple[int, int]]:
    """A PNG the streamer does not read (or not a PNG): Pillow, reduced first."""
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as src:
        size = src.size
        src.load()
        factor = reduction(*size, max_px)
        image = src.reduce(factor) if factor > 1 else src.copy()
    return _rgb(image).resize(target_size(*size, max_px), Image.LANCZOS), size


def _key(path: str, max_px: int) -> str:
    st = os.stat(path)
    return f"v{CACHE_VERSION} {st.st_size} {st.st_mtime_ns} {max_px}"


def cache_path(path: str, max_px: int) -> str:
    stem, _ext = os.path.splitext(path)
    return f"{stem}_small{max_px}.png"


def small_preview(path: str, max_px: int, cache: bool = True
                  ) -> tuple[Image.Image, tuple[int, int]]:
    """(picture at most max_px across in RGB, (width, height) of the preview).

    Reads the cached copy when it was made from this very preview; otherwise
    makes it a strip at a time and (cache=True) leaves it beside the preview.
    A folder that cannot be written only means no cache."""
    key = _key(path, max_px)
    small = cache_path(path, max_px)
    if cache and os.path.exists(small):
        try:
            with Image.open(small) as im:
                text = im.text.get(CACHE_KEY, "") if hasattr(im, "text") else ""
                parts = text.split(" ")
                if len(parts) == 6 and " ".join(parts[:4]) == key:
                    size = int(parts[4]), int(parts[5])
                    return _rgb(im.copy()), size
        except (OSError, ValueError):
            pass
    head = _header(path)
    if head is None:
        image, size = _whole(path, max_px)
    else:
        w, h = head[0], head[1]
        reduced, size = stream_reduce(path, reduction(w, h, max_px))
        want = target_size(w, h, max_px)
        image = reduced if reduced.size == want else reduced.resize(want, Image.LANCZOS)
    if cache:
        meta = PngImagePlugin.PngInfo()
        meta.add_text(CACHE_KEY, f"{key} {size[0]} {size[1]}")
        part = small + ".part"
        try:
            image.save(part, format="PNG", pnginfo=meta)
            os.replace(part, small)
        except OSError:
            try:
                os.remove(part)
            except OSError:
                pass
    return image, size
