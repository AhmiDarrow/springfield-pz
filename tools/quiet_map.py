"""The maps' clutter: drives, alleys and parking aisles drawn as streets.

KnoxMap writes every minor and service road into worldmap.xml as highway=tertiary and
paints them all the same into the start screen's picture, so a cemetery's drives read as a
dense grid of streets (the owner, 2026-11-24; central Springfield: 2,207 of 4,583 minor
road shapes have no street through them). A minor road shape with no named street from
streets.xml inside it:

  worldmap.xml (and .bin)     becomes highway=trail, the game map's thin path
  spawnSelectImagePyramid.zip its grey is painted over with the ground around it

and in the picture the named side streets are drawn at half strength, so the main roads
read first. Only the light grey of a minor road is touched: main roads are darker.

The world itself is not touched. A second run finds nothing.

    python tools/quiet_map.py <map folder>                     check: exit 1 if any
    python tools/quiet_map.py <map folder> --write --backup DIR
"""
from __future__ import annotations

import collections
import io
import re
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

KNOX = Path(__file__).resolve().parent / "knoxmap" / "KnoxMap"
CELL = 300               # worldmap.xml's cells
BUCKET = 32
MINOR = '<property name="highway" value="tertiary"/>'
PATH = '<property name="highway" value="trail"/>'
CELLS = re.compile(r'<cell x="(\d+)" y="(\d+)">.*?</cell>', re.S)
FEATURE = re.compile(r"<feature>.*?</feature>", re.S)
XY = re.compile(r'<point x="(-?[\d.]+)" y="(-?[\d.]+)"/>')


def named_points(streets: str) -> dict:
    """Points every two tiles along every named street, bucketed."""
    grid = collections.defaultdict(list)
    for body in re.findall(r'<street name="[^"]+"[^>]*>(.*?)</street>', streets, re.S):
        pts = [(float(a), float(b)) for a, b in XY.findall(body)]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            n = max(1, int(max(abs(bx - ax), abs(by - ay)) / 2))
            for i in range(n + 1):
                x, y = ax + (bx - ax) * i / n, ay + (by - ay) * i / n
                grid[(int(x) // BUCKET, int(y) // BUCKET)].append((x, y))
    return grid


def inside(x: float, y: float, ring: list) -> bool:
    odd = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            odd = not odd
    return odd


def has_street(ring: list, grid: dict) -> bool:
    xs, ys = [q[0] for q in ring], [q[1] for q in ring]
    return any(inside(x, y, ring)
               for gx in range(int(min(xs)) // BUCKET, int(max(xs)) // BUCKET + 1)
               for gy in range(int(min(ys)) // BUCKET, int(max(ys)) // BUCKET + 1)
               for x, y in grid.get((gx, gy), ()))


def demote(world: str, streets: str) -> tuple[str, list, list]:
    """(new worldmap.xml, the rings demoted, the side streets kept), rings in world tiles."""
    grid = named_points(streets)
    rings, kept = [], []

    def cell(cm):
        ox, oy = int(cm[1]) * CELL, int(cm[2]) * CELL

        def feature(fm):
            body = fm[0]
            if MINOR not in body:
                return body
            ring = [(ox + float(a), oy + float(b)) for a, b in XY.findall(body.split("</coordinates>")[0])]
            if len(ring) < 3:
                return body
            if has_street(ring, grid):
                kept.append(ring)
                return body
            rings.append(ring)
            return body.replace(MINOR, PATH)

        return FEATURE.sub(feature, cm[0])

    return CELLS.sub(cell, world), rings, kept


def paint_out(img: Image.Image, mask: Image.Image, strength: int = 255) -> Image.Image:
    """Under the mask, light grey (minor road) pixels move toward the median of their
    surroundings, all the way at strength 255."""
    ground = img.filter(ImageFilter.MedianFilter(7))
    r, _g, b = img.split()
    greyish = ImageChops.subtract(r, b).point(lambda v: 255 if v < 55 else 0)      # grass: red far above blue
    light = r.point(lambda v: strength if v >= 118 else 0)                         # main roads are darker
    return Image.composite(ground, img, ImageChops.multiply(ImageChops.multiply(mask, greyish), light))


def quiet_pyramid(path: Path, rings: list, kept: list) -> None:
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i)) for i in z.infolist()]
    info = dict((i.filename, d) for i, d in items)["pyramid.txt"].decode()
    bx0, by0, bx1, by1 = (int(v) for v in re.search(r"bounds=([\d ]+)", info)[1].split())
    width, height = (int(v) for v in re.search(r"imageSize=([\d ]+)", info)[1].split())
    sx, sy = width / (bx1 - bx0), height / (by1 - by0)
    tiles = {}
    for item, data in items:
        m = re.fullmatch(r"0/tile(\d+)x(\d+)\.png", item.filename)
        if m:
            tiles[item.filename] = (int(m[1]), int(m[2]), Image.open(io.BytesIO(data)).convert("RGB"))
    side = next(iter(tiles.values()))[2].width
    full = Image.new("RGB", ((max(t[0] for t in tiles.values()) + 1) * side,
                             (max(t[1] for t in tiles.values()) + 1) * side))
    for tx, ty, im in tiles.values():
        full.paste(im, (tx * side, ty * side))

    def mask_of(shapes):
        mask = Image.new("L", full.size, 0)
        draw = ImageDraw.Draw(mask)
        for ring in shapes:
            pts = [((x - bx0) * sx, (y - by0) * sy) for x, y in ring]
            draw.polygon(pts, fill=255, outline=255)
            draw.line(pts + pts[:1], fill=255, width=2)
        return mask

    side_streets = ImageChops.subtract(mask_of(kept), mask_of(rings))
    full = paint_out(paint_out(full, mask_of(rings)), side_streets, strength=130)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for item, data in items:
            if item.filename in tiles:
                tx, ty, old = tiles[item.filename]
                png = io.BytesIO()
                full.crop((tx * side, ty * side, tx * side + old.width, ty * side + old.height)).save(png, "PNG")
                data = png.getvalue()
            z.writestr(item, data)
    path.write_bytes(out.getvalue())      # in place: the test server's copy is a hard link


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    if write and backup is None:
        print("quiet_map: --write needs --backup DIR")
        return 2
    world, streets = folder / "worldmap.xml", folder / "streets.xml"
    if not world.exists() or not streets.exists():
        print(f"quiet_map: no worldmap.xml or streets.xml in {folder}")
        return 0
    text = world.read_bytes().decode("utf-8")
    new, rings, kept = demote(text, streets.read_text(encoding="utf-8"))
    print(f"quiet_map: {len(rings)} minor road shapes have no street through them")
    if not rings:
        return 0
    if not write:
        return 1
    names = ["worldmap.xml", "worldmap.xml.bin", "spawnSelectImagePyramid.zip"]
    backup.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (folder / name).exists() and not (backup / name).exists():
            shutil.copy2(folder / name, backup / name)
    world.write_bytes(new.encode("utf-8"))
    sys.path.insert(0, str(KNOX))
    from knoxbuild.worldmap_bin import write_bin
    if not write_bin(str(world), str(folder / "worldmap.xml.bin")):
        raise SystemExit("quiet_map: worldmap.xml.bin could not be written; restore from the backup")
    if (folder / "spawnSelectImagePyramid.zip").exists():
        quiet_pyramid(folder / "spawnSelectImagePyramid.zip", rings, kept)
    print(f"quiet_map: wrote {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
