"""The in-game map's town roads at the towns' scale, as the world's are.

tools/narrow_roads.py narrowed the half-scale towns' tarmac; worldmap.xml went on drawing
the old widths (METRO_HANDOFF item 9). This narrows the road shapes by the same rule: the
width becomes max(4, round(width * (0.2 + 0.8 * scale))), scale being the map's local
scale there (metro_warp: 0.5 in a town, 1 off it).

A shape is cut to a strip of the new width along the named centre lines (streets.xml) that
run through it, so shapes that meet end to end still meet; one that the strip would split
or all but lose is left. The street names' widths in streets.xml follow. A mark file in the
map folder keeps a second run from narrowing again.

    python tools/narrow_map_roads.py <map folder>                     check: counts only
    python tools/narrow_map_roads.py <map folder> --write --backup DIR
"""
from __future__ import annotations

import collections
import math
import re
import shutil
import sys
from pathlib import Path

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quiet_map as q  # noqa: E402

MARK = "narrow_map_roads.done.txt"
BUCKET = 64


def target(width: float, scale: float) -> int:
    return max(4, round(width * (0.2 + 0.8 * scale)))


def centre_lines(streets: str) -> dict:
    """{bucket: [((ax, ay), (bx, by))]} of every named street's segments."""
    grid = collections.defaultdict(list)
    for body in re.findall(r'<street name="[^"]+"[^>]*>(.*?)</street>', streets, re.S):
        pts = [(float(a), float(b)) for a, b in q.XY.findall(body)]
        for a, b in zip(pts, pts[1:]):
            for gx in range(int(min(a[0], b[0])) // BUCKET, int(max(a[0], b[0])) // BUCKET + 1):
                for gy in range(int(min(a[1], b[1])) // BUCKET, int(max(a[1], b[1])) // BUCKET + 1):
                    grid[(gx, gy)].append((a, b))
    return grid


def narrow(ring: list, lines: dict, scale: float) -> list | None:
    """The ring cut to the town's road width, or None to leave it."""
    poly = Polygon(ring)
    if not poly.is_valid or poly.area <= 0:
        return None
    half = poly.length / 2                                   # exact for a rectangle: w*l = area, w+l = half
    width = (half - max(half * half - 4 * poly.area, 0) ** 0.5) / 2
    want = target(width, scale)
    if width < 5 or want >= width - 0.5:
        return None
    x0, y0, x1, y1 = poly.bounds
    near = {s for gx in range(int(x0) // BUCKET, int(x1) // BUCKET + 1)
            for gy in range(int(y0) // BUCKET, int(y1) // BUCKET + 1) for s in lines.get((gx, gy), ())}
    strips = [LineString(s).buffer(want / 2, cap_style="square", join_style="mitre") for s in sorted(near)
              if LineString(s).intersects(poly)]
    if not strips:
        return None
    cut = poly.intersection(unary_union(strips))
    if cut.geom_type != "Polygon" or cut.interiors or not 0.3 * poly.area <= cut.area <= 0.93 * poly.area:
        return None
    # halves up, not to even: round() took a square off every odd width
    pts = [(math.floor(x + 0.5), math.floor(y + 0.5)) for x, y in cut.simplify(0.5).exterior.coords][:-1]
    pts = [pt for i, pt in enumerate(pts) if pt != pts[i - 1]]
    return pts if len(pts) >= 3 else None


def process(world: str, streets: str, scale_at) -> tuple[str, int, int]:
    """(new worldmap.xml, shapes narrowed, road shapes in towns)."""
    lines = centre_lines(streets)
    counts = [0, 0]

    def cell(cm):
        ox, oy = int(cm[1]) * q.CELL, int(cm[2]) * q.CELL
        corners = [scale_at(ox + i, oy + j) for i in (0, 150, 299) for j in (0, 150, 299)]
        if min(corners) > 0.9:
            return cm[0]                                     # no town in this cell

        def feature(fm):
            body = fm[0]
            if 'name="highway"' not in body or q.PATH in body:
                return body
            raw = q.XY.findall(body.split("</coordinates>")[0])
            ring = [(ox + float(a), oy + float(b)) for a, b in raw]
            if len(ring) < 3:
                return body
            s = scale_at(sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring))
            if s > 0.9:
                return body
            counts[1] += 1
            new = narrow(ring, lines, s)
            if new is None:
                return body
            counts[0] += 1
            head, tail = body.split("<coordinates>", 1)
            rest = tail.split("</coordinates>", 1)[1]
            pts = "".join(f'\n     <point x="{int(x - ox)}" y="{int(y - oy)}"/>' for x, y in new)
            return f"{head}<coordinates>{pts}\n    </coordinates>{rest}"

        return q.FEATURE.sub(feature, cm[0])

    return q.CELLS.sub(cell, world), counts[0], counts[1]


def narrow_names(streets: str, scale_at) -> tuple[str, int]:
    count = [0]

    def street(m):
        body = m[0]
        pt = q.XY.search(body)
        w = re.search(r'width="(\d+)"', body)
        if not pt or not w:
            return body
        s = scale_at(float(pt[1]), float(pt[2]))
        if s > 0.9 or int(w[1]) <= target(int(w[1]), s):
            return body
        count[0] += 1
        return body.replace(w[0], f'width="{target(int(w[1]), s)}"', 1)

    return re.sub(r"<street\b.*?</street>", street, streets, flags=re.S), count[0]


def scale_function():
    import metro_warp
    region = metro_warp.load()
    ox, oy = region.world_offset
    cache: dict = {}

    def at(x: float, y: float) -> float:
        key = (int(x) // 32, int(y) // 32)
        if key not in cache:
            cx, cy = key[0] * 32 + 16 - ox, key[1] * 32 + 16 - oy
            rx, ry = region.inverse(cx, cy)
            cache[key] = float(region.local_scale(rx, ry))
        return cache[key]

    return at


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    folder = Path(args[0])
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    if write and backup is None:
        print("narrow_map_roads: --write needs --backup DIR")
        return 2
    world, streets = folder / "worldmap.xml", folder / "streets.xml"
    if not world.exists() or not streets.exists():
        print(f"narrow_map_roads: no worldmap.xml or streets.xml in {folder}")
        return 0
    if (folder / MARK).exists():
        print("narrow_map_roads: done already")
        return 0
    at = scale_function()
    names = streets.read_text(encoding="utf-8")
    new, done, seen = process(world.read_bytes().decode("utf-8"), names, at)
    new_names, widths = narrow_names(names, at)
    print(f"narrow_map_roads: {done} of {seen} town road shapes {'narrowed' if write else 'to narrow'}, "
          f"{widths} street widths")
    if not write:
        return 1 if done else 0
    backup.mkdir(parents=True, exist_ok=True)
    for name in ("worldmap.xml", "worldmap.xml.bin", "streets.xml"):
        if (folder / name).exists() and not (backup / name).exists():
            shutil.copy2(folder / name, backup / name)
    world.write_bytes(new.encode("utf-8"))
    streets.write_bytes(new_names.encode("utf-8"))           # in place: the test server's copy is a hard link
    sys.path.insert(0, str(q.KNOX))
    from knoxbuild.worldmap_bin import write_bin
    if not write_bin(str(world), str(folder / "worldmap.xml.bin")):
        raise SystemExit("narrow_map_roads: worldmap.xml.bin could not be written; restore from the backup")
    (folder / MARK).write_text(f"{done} town road shapes narrowed\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
