"""Draw library entries as ground-floor plans, with the detected front marked.

    py -3 -I tools/library_sheet.py house 48          first 48 houses (spread across the map)
    py -3 -I tools/library_sheet.py gas2go,fossoil 24

Writes output/vanilla_library/sheet_<kinds>.png. Red bar = detected front.
Rooms are tinted by name; walls black, doors red, windows blue, curbs dark
grey, paving light grey, fences brown, grass green.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

LIB = Path(__file__).resolve().parents[1] / "output" / "vanilla_library"
PX = 6
ROOM_COLORS = {
    "bedroom": (186, 160, 220), "kidsbedroom": (206, 180, 240), "kitchen": (250, 210, 120),
    "livingroom": (240, 170, 140), "bathroom": (140, 210, 230), "hall": (220, 220, 200),
    "closet": (170, 150, 130), "diningroom": (250, 190, 110), "laundry": (160, 200, 200),
    "garagestorage": (150, 150, 160), "garage": (150, 150, 160), "emptyoutside": (200, 230, 180),
}


def ground_color(tiles: list[str]):
    for t in reversed(tiles):
        if t.startswith("street_curbs_"):
            return (70, 70, 70)
        if t.startswith("fencing_"):
            return (140, 95, 50)
        if t.startswith(("vegetation_ornamental", "f_bushes")):
            return (40, 120, 40)
    for t in tiles:
        if t.startswith("blends_street"):
            return (110, 110, 115)
        if t.startswith(("floors_exterior_tilesandstone", "floors_exterior_street")):
            return (190, 190, 185)
        if t.startswith("blends_natural_01"):
            return (110, 170, 90)
        if t.startswith("floors_"):
            return (200, 185, 150)
    return (90, 140, 80) if tiles else (255, 255, 255)


def draw_entry(e: dict, body: dict, flags: dict) -> Image.Image:
    lw, lh = e["lot"]
    img = Image.new("RGB", (lw * PX + 2, lh * PX + 14), "white")
    d = ImageDraw.Draw(img)
    rooms = body["rooms"]
    gz = min((r["z"] for r in rooms), default=0)
    top = 12
    for x, y, z, lr, tiles in body["squares"]:
        if z != gz:
            continue
        x0, y0 = x * PX + 1, y * PX + top
        if lr >= 0:
            col = ROOM_COLORS.get(rooms[lr]["name"], (225, 225, 225))
        else:
            col = ground_color(tiles)
        d.rectangle([x0, y0, x0 + PX - 1, y0 + PX - 1], fill=col)
    for x, y, z, lr, tiles in body["squares"]:
        if z != gz:
            continue
        x0, y0 = x * PX + 1, y * PX + top
        for t in tiles:
            f = flags.get(t, "")
            if t.startswith("fixtures_doors_") and "frames" not in t:
                c = (220, 30, 30)
            elif t.startswith("fixtures_windows_"):
                c = (40, 90, 230)
            elif t.startswith(("walls_", "fixtures_doors_frames")):
                c = (0, 0, 0)
            else:
                continue
            if f == "W":
                d.line([x0, y0, x0, y0 + PX - 1], fill=c, width=2)
            elif f == "N":
                d.line([x0, y0, x0 + PX - 1, y0], fill=c, width=2)
    bx, by, bw, bh = e["building"]
    fr = e["front"]
    seg = {
        "N": [bx * PX, top - 4, (bx + bw) * PX, top - 2],
        "S": [bx * PX, top + lh * PX, (bx + bw) * PX, top + lh * PX + 1],
        "W": [0, top + by * PX, 1, top + (by + bh) * PX],
        "E": [lw * PX, top + by * PX, lw * PX + 1, top + (by + bh) * PX],
    }.get(fr)
    if seg:
        d.rectangle(seg, fill=(255, 0, 0))
    d.text((1, 0), f"{e['id']} {fr}/{e['front_from']}", fill=(0, 0, 0))
    return img


def main(argv: list[str]) -> None:
    kinds = set(argv[0].split(","))
    n = int(argv[1]) if len(argv) > 1 else 36
    index = json.loads((LIB / "index.json").read_text())
    es = [e for e in index if e["kind"] in kinds]
    step = max(1, len(es) // n)
    es = es[::step][:n]
    flags = p.load_flags()
    tiles = []
    for e in es:
        body = json.loads(gzip.decompress((LIB / "entries" / f"{e['id']}.json.gz").read_bytes()))
        tiles.append(draw_entry(e, body, flags))
    cols = 6
    cw = max(t.width for t in tiles) + 8
    ch = max(t.height for t in tiles) + 8
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cw * cols, ch * rows), (245, 245, 245))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * cw + 4, (i // cols) * ch + 4))
    out = LIB / f"sheet_{'_'.join(sorted(kinds))}.png"
    sheet.save(out)
    print("wrote", out, len(tiles))


if __name__ == "__main__":
    main(sys.argv[1:])
