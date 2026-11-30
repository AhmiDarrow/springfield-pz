"""Draw a window of the live map from above, one level, coloured by what is there.

    py -3 -I tools/map_view.py X Y Z [SIZE] [OUT]     world tile centre, level, window size

Colours: rock walls dark grey, house walls black, room floors tan, cave
floor brown, asphalt grey, curbs near-black, sidewalk pale grey, grass
green, camp things orange, candles yellow, trash and debris red-brown,
blood dark red, stairs blue.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_breaches as ab  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def colour(tiles: list[str], roomed: bool):
    def has(*pre):
        return any(t.startswith(pre) for t in tiles)
    if has("fixtures_stairs"):
        return (60, 110, 220)
    if has("constructedobjects_01_0", "constructedobjects_01_1"):
        return (250, 220, 60)
    if has("camping_", "carpentry_02_7", "crafted_", "furniture_", "carpentry_01"):
        return (235, 140, 40)
    if has("overlay_blood"):
        return (120, 20, 20)
    if has("d_trash", "d_generic", "damaged_objects", "brokenglass", "trash_01"):
        return (150, 80, 60)
    if has("industry_01_0"):
        return (70, 68, 66)
    if has("walls_", "fixtures_doors", "fixtures_windows"):
        return (20, 20, 20)
    if has("street_curbs"):
        return (30, 30, 34)
    if has("floors_exterior_tilesandstone"):
        return (205, 205, 200)
    if has("blends_street"):
        return (115, 115, 120)
    if has("carpentry_02_056", "carpentry_02_56"):
        return (120, 95, 70)
    if has("floors_") or roomed:
        return (215, 195, 160)
    if has("blends_natural", "blends_grass"):
        return (105, 160, 85)
    return (160, 160, 150) if tiles else None


def main(argv: list[str]) -> None:
    X, Y, Z = int(argv[0]), int(argv[1]), int(argv[2])
    S = int(argv[3]) if len(argv) > 3 else 160
    out = Path(argv[4]) if len(argv) > 4 else ROOT / "output" / "restamp" / f"view_{X}_{Y}_{Z}.png"
    W = ab.World(p.LIVE)
    px = max(2, 900 // S)
    img = Image.new("RGB", (S * px, S * px), (12, 12, 14))
    d = ImageDraw.Draw(img)
    x0, y0 = X - S // 2, Y - S // 2
    for x in range(x0, x0 + S):
        for y in range(y0, y0 + S):
            ts = W.tiles(x, y, Z)
            c = W.cell((x // 256, y // 256))
            roomed = False
            if c:
                v = c["sq"].get((x % 256, y % 256, Z))
                roomed = bool(v) and v[0] != 0xFFFFFFFF
            col = colour(ts, roomed)
            if col:
                d.rectangle([(x - x0) * px, (y - y0) * px, (x - x0) * px + px - 1, (y - y0) * px + px - 1], fill=col)
    img.save(out)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1:])
