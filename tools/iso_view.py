"""Draw a window of the installed map as the game's isometric camera lays it out, in the
game's own sprites (its texture packs and the mod's), to check pieces for facing and fit.
It is a still picture of the lots: no lighting, no roofs cut away unless asked, nothing the
game grows or Lua adds. Read-only.

    python tools/iso_view.py X Y [--size 24] [--levels 0,1] [--out file.png] [--map DIR] [--cut]
"""
from __future__ import annotations

import io
import os
import struct
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

GAME = Path(os.environ.get(
    "PZ_INSTALL", r"C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid")) / "media" / "texturepacks"
_mod = os.environ.get("SPRINGFIELD_MOD")
MOD = (Path(_mod) if _mod else (
    Path.home() / "Zomboid" / "Workshop" / "SpringfieldMO" / "Contents" / "mods" / "SpringfieldMO"
)) / "common" / "media"
PACKS = ("Tiles2x.pack", "Tiles2x.floor.pack", "B42ChunkCaching2x.pack", "B42ChunkCaching2x.floor.pack",
         "JumboTrees2x.pack", "Overlays2x.pack")


def index(path: Path, out: dict, wanted: set) -> None:
    """Add {sprite: (pack, png offset, png length, rect...)} for the wanted names in a pack."""
    data = path.read_bytes()
    old = data[:4] != b"PZPK"
    at = 0 if old else 8
    (pages,) = struct.unpack_from("<i", data, at)
    at += 4

    def text():
        nonlocal at
        (n,) = struct.unpack_from("<i", data, at)
        at += 4 + n
        return data[at - n:at].decode("utf-8", "replace")

    for _ in range(pages):
        text()
        count, _mask = struct.unpack_from("<ii", data, at)
        at += 8
        found = []
        for _ in range(count):
            name = text()
            rect = struct.unpack_from("<8i", data, at)
            at += 32
            if name in wanted and name not in out:
                found.append((name, rect))
        if old:                       # version 0: the PNG ends at a 0xDEADBEEF mark
            end = data.index(b"\xef\xbe\xad\xde", at)
            start, length, at = at, end - at, end + 4
        else:
            (length,) = struct.unpack_from("<i", data, at)
            start, at = at + 4, at + 4 + length
        for name, rect in found:
            out[name] = (path, start, length, rect)


def sprites(wanted: set) -> dict:
    found: dict = {}
    for pack in [MOD / "texturepacks" / n.name for n in (MOD / "texturepacks").glob("*.pack")] + [GAME / n for n in PACKS]:
        if pack.exists():
            index(pack, found, wanted)
    pages: dict = {}
    files: dict = {}
    out = {}
    for name, (pack, start, length, (x, y, w, h, ox, oy, _fw, _fh)) in found.items():
        key = (pack, start)
        if key not in pages:
            data = files.setdefault(pack, pack.read_bytes())
            pages[key] = Image.open(io.BytesIO(data[start:start + length])).convert("RGBA")
        out[name] = (pages[key].crop((x, y, x + w, y + h)), ox, oy)
    return out


def view(folder: Path, wx: int, wy: int, size: int, levels: tuple, cut: bool = False) -> tuple[Image.Image, set]:
    cells: dict = {}
    stacks = []
    half = size // 2
    for z in levels:
        for y in range(wy - half, wy + half):
            for x in range(wx - half, wx + half):
                key = (x // 256, y // 256)
                if key not in cells:
                    head = folder / f"{key[0]}_{key[1]}.lotheader"
                    header = p.read_header(head)
                    cells[key] = (header, p.read_pack(folder / f"world_{key[0]}_{key[1]}.lotpack",
                                                      header["lo"], header["hi"]))
                header, squares = cells[key]
                v = squares.get((x % 256, y % 256, z))
                if v and len(v) > 1:
                    stacks.append((z, x - wx, y - wy, [header["names"][t] for t in v[1:]]))
    art = sprites({n for *_, names in stacks for n in names})
    missing = {n for *_, names in stacks for n in names} - set(art)
    zs = max(levels) - min(levels)
    img = Image.new("RGBA", (size * 128 + 256, size * 64 + 320 + zs * 192), (28, 30, 34, 255))
    cx, cy = img.width // 2, 256 + zs * 192
    for z, dx, dy, names in sorted(stacks, key=lambda s: (s[0], s[1] + s[2], s[1])):
        sx = cx + (dx - dy) * 64
        sy = cy + (dx + dy + size) * 32 - (z - min(levels)) * 192
        for n in names:
            if n in art:
                im, ox, oy = art[n]
                if cut and n.startswith("walls_"):            # see through walls, as the game cuts them away
                    im = im.copy()
                    im.putalpha(im.getchannel("A").point(lambda a: a // 4))
                img.alpha_composite(im, (max(0, sx - 64 + ox), max(0, sy - 224 + oy)))
    return img, missing


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default):
        return args[args.index(name) + 1] if name in args else default

    wx, wy = int(args[0]), int(args[1])
    size = int(opt("--size", 24))
    levels = tuple(int(v) for v in opt("--levels", "0").split(","))
    folder = Path(opt("--map", str(MOD / "maps" / "Springfield, Missouri")))
    img, missing = view(folder, wx, wy, size, levels, "--cut" in args)
    scale = min(1.0, 1500 / img.width)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS).convert("RGB")
    out = opt("--out", f"output/iso_{wx}_{wy}.png")
    img.save(out)
    print(f"iso_view: {out}; sprites with no art: {sorted(missing)[:12]}{' ...' if len(missing) > 12 else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
