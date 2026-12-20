"""The underground's own tiles: Fantastic Caverns' rock and the limestone mine.

The underground was cut with a wood plank floor (carpentry_02_56) and sheet-metal
walls (industry_01_0..3) standing in for rock, and a light switch standing in for
a lamp. Vanilla has no cave: underground_01 is two solid fill blocks. So the rock
is drawn here, in the game's isometric view with the painter of the landmark
signs (tools/sgf_art.py), after the two real places:

  cave   Fantastic Caverns: tan and rust limestone, packed clay floor, cream
         flowstone, stalagmites and columns
  mine   Springfield Underground: grey rough-hewn limestone pillars and walls,
         a smooth concrete floor, lamps hung from the rock

Sheet cave_sgf_01 in its own pack and tile definition (SpringfieldCaves, tiledef
5925), so the other Springfield sheets keep their sprite numbers.
tools/polish_underground.py puts these sprites in the lots.

    python tools/make_cave_tiles.py     draw and pack into output/cave_stage; touches no mod file
"""
from __future__ import annotations

import math
import random
import shutil
import struct
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_mall_signs as ms  # noqa: E402
import sgf_art as art  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "output" / "cave_stage"
PREVIEW = ROOT / "output" / "cave_tiles.png"
SHEET = "cave_sgf_01"
PACK_NAME = "SpringfieldCaves"
TILE_ID = 5925
MODELPACK = "springfield_caves"
PROJECT_MODELS = ROOT / "assets" / "viewpoint" / MODELPACK
# The pieces that stand on a square get a Viewpoint model, built from the same boxes as
# the sprite; walls and floors are left to Viewpoint's own wall and floor meshes.
MODELLED = ("cave_rubble", "cave_stalagmite", "cave_stalagmites", "cave_column", "cave_lamp", "cave_rock",
            "cave_rock_tall", "cave_rock_mid", "cave_rock_low", "mine_pillar", "mine_lamp")
BOXES: dict = {}
FACETS: dict = {}     # boulders: [(three corners, colour)], for the model


class Cell(art.Cell):
    """The painter's cell, keeping each box for the model."""

    def __init__(self):
        super().__init__()
        self.boxes = []

    def box(self, x0, y0, z0, x1, y1, z1, colour, **kw):
        self.boxes.append(((x0, y0, z0, x1, y1, z1), tuple(colour[:3])))
        super().box(x0, y0, z0, x1, y1, z1, colour, **kw)
COLS = 8
H = 2.46          # floor to ceiling, as a vanilla wall
T = 0.24          # a rock wall's mean thickness

CAVE = (158, 118, 82)
CLAY = (112, 88, 64)
FLOW = (216, 194, 156)
MINE = (154, 154, 148)
CONCRETE = (124, 124, 120)
STEEL = (58, 60, 62)
GLOW = (255, 240, 190)

WALL = [("wall", "")]
LAMP = [("lightswitch", ""), ("lightR", "255"), ("lightG", "236"), ("lightB", "190")]
# key: (index, properties)
SPRITES = {
    "cave_floor_a": (0, [("solidfloor", "")]),
    "cave_floor_b": (1, [("solidfloor", "")]),
    "cave_floor_c": (2, [("solidfloor", "")]),
    "cave_wall_w": (3, [("WallW", "")] + WALL),
    "cave_wall_n": (4, [("WallN", "")] + WALL),
    "cave_wall_nw": (5, [("WallNW", ""), ("CornerNorthWall", f"{SHEET}_4"), ("CornerWestWall", f"{SHEET}_3")] + WALL),
    "cave_wall_se": (6, [("WallSE", "")] + WALL),
    "cave_rubble": (7, []),
    "cave_stalagmite": (8, [("solidtrans", "")]),
    "cave_stalagmites": (9, [("solidtrans", "")]),
    "cave_column": (10, [("solid", "")]),
    "cave_lamp": (11, [("solidtrans", ""), ("LightRadius", "9")] + LAMP),
    "cave_rock": (12, [("solid", "")]),
    "cave_rock_tall": (13, [("solid", "")]),
    "cave_rock_mid": (14, [("solid", "")]),
    "cave_rock_low": (15, [("solid", "")]),
    "mine_wall_w": (16, [("WallW", "")] + WALL),
    "mine_wall_n": (17, [("WallN", "")] + WALL),
    "mine_wall_nw": (18, [("WallNW", ""), ("CornerNorthWall", f"{SHEET}_17"), ("CornerWestWall", f"{SHEET}_16")] + WALL),
    "mine_wall_se": (19, [("WallSE", "")] + WALL),
    "mine_floor_a": (20, [("solidfloor", "")]),
    "mine_floor_b": (21, [("solidfloor", "")]),
    "mine_pillar": (22, [("solid", "")]),
    "mine_lamp": (23, [("LightRadius", "12")] + LAMP),
}


def name(key: str) -> str:
    return f"{SHEET}_{SPRITES[key][0]}"


def rock(size, base, seed: int, strata: float, cracks: int) -> Image.Image:
    """A flat rock face: blotches, bedding lines `strata` strong, a few cracks."""
    rnd = random.Random(seed)
    w, h = size
    img = Image.new("RGB", size, base)
    blot = Image.effect_noise((max(2, w // 28), max(2, h // 28)), 26).resize(size, Image.Resampling.BICUBIC)
    img = ImageChops.overlay(img, Image.merge("RGB", (blot, blot, blot)))
    d = ImageDraw.Draw(img, "RGBA")
    y = rnd.randint(4, 24)
    while y < h:                                   # bedding planes, as in a limestone face
        dark = int(90 * strata * rnd.uniform(0.4, 1.0))
        d.line([(0, y + rnd.randint(-3, 3)), (w, y + rnd.randint(-3, 3))], fill=(0, 0, 0, dark), width=rnd.randint(1, 4))
        y += rnd.randint(18, 60)
    for _ in range(cracks):
        x, yy = rnd.randint(0, w), rnd.randint(0, h)
        pts = [(x, yy)]
        for _ in range(rnd.randint(3, 6)):
            x, yy = x + rnd.randint(-22, 22), yy + rnd.randint(8, 40)
            pts.append((x, yy))
        d.line(pts, fill=(0, 0, 0, 120), width=2)
    return img.filter(ImageFilter.GaussianBlur(0.6)).convert("RGBA")


def lumps(cell, along: str, base, seed: int, rough: float, strata: float) -> None:
    """A rock wall on the square's west ("y") or north ("x") edge, in uneven pieces."""
    rnd = random.Random(seed)
    n = 5
    for i in range(n):
        a0, a1 = -0.5 + i / n, -0.5 + (i + 1) / n
        t = T + rnd.uniform(-rough, rough) * 0.5
        # Viewpoint projects the sprite alpha onto the whole wall. A jagged
        # top cuts holes through to daylight. Keep relief in the depth only.
        top = H
        face = rock(art.face_pixels(1 / n, top), art.shade(base, rnd.uniform(0.9, 1.08)), seed * 31 + i, strata, 1)
        if along == "y":
            cell.box(-0.5, a0, 0, -0.5 + t, a1, top, base, south=face, east=face)
        else:
            cell.box(a0, -0.5, 0, a1, -0.5 + t, top, base, south=face, east=face)


def cone(cell, x, y, r, h, base, seed: int) -> None:
    """A stalagmite: boxes that narrow as they rise."""
    rnd = random.Random(seed)
    steps = max(3, int(h / 0.16))
    for i in range(steps):
        k = 1 - i / steps
        rr = r * (0.25 + 0.75 * k) * rnd.uniform(0.9, 1.1)
        cell.box(x - rr, y - rr, h * i / steps, x + rr, y + rr, h * (i + 1) / steps, art.shade(base, 0.92 + 0.14 * k))


# a boulder's lumps: (x, y, radius, height). The radii run past the square, so the rocks
# of neighbouring squares run together into one outcrop.
BOULDERS = {
    "cave_rock": ((-0.06, -0.08, 0.56, 1.35), (0.24, 0.24, 0.34, 0.62)),
    "cave_rock_tall": ((-0.04, -0.06, 0.62, 2.15), (-0.24, 0.26, 0.36, 1.05), (0.28, 0.2, 0.3, 0.7)),
    "cave_rock_mid": ((-0.14, 0.06, 0.48, 0.98), (0.2, -0.18, 0.4, 1.2)),
    "cave_rock_low": ((-0.12, -0.1, 0.46, 0.58), (0.22, 0.16, 0.34, 0.42), (-0.2, 0.3, 0.2, 0.24)),
}
SIDES = 9


def boulder(x: float, y: float, radius: float, height: float, rnd: random.Random) -> list:
    """One lump as triangles: uneven rings that close in toward an off-centre crown."""
    lean = (rnd.uniform(-0.12, 0.12), rnd.uniform(-0.12, 0.12))
    turn = rnd.uniform(0, math.tau)
    rings = []
    for up, wide in ((0.0, 0.92), (0.3, 1.0), (0.62, 0.8), (0.86, 0.5)):
        ring = []
        for i in range(SIDES):
            a = turn + math.tau * (i + rnd.uniform(-0.3, 0.3)) / SIDES
            r = radius * wide * rnd.uniform(0.74, 1.14)
            z = height * up * rnd.uniform(0.86, 1.12) if up else 0.0
            ring.append((x + lean[0] * up + r * math.cos(a), y + lean[1] * up + r * math.sin(a), z))
        rings.append(ring)
    crown = (x + lean[0], y + lean[1], height)
    out = []
    for low, high in zip(rings, rings[1:]):
        for i in range(SIDES):
            j = (i + 1) % SIDES
            out += [(low[i], low[j], high[j]), (low[i], high[j], high[i])]
    return out + [(rings[-1][i], rings[-1][(i + 1) % SIDES], crown) for i in range(SIDES)]


def lit(tri, rnd: random.Random):
    """The facet's colour: bright from above and the south-west, rust in some beds."""
    a, b, c = tri
    u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    size = math.sqrt(sum(k * k for k in n)) or 1.0
    shine = (-0.15 * n[0] + 0.45 * n[1] + 0.88 * n[2]) / size
    k = (0.52 + 0.7 * max(0.0, shine)) * rnd.uniform(0.9, 1.1)
    middle = sum(p[2] for p in tri) / 3
    base = (142, 96, 66) if int(middle * 5.5) % 4 == 1 else CAVE
    return art.shade(base, k)


def outcrop(cell, key: str, seed: int) -> None:
    rnd = random.Random(seed)
    facets = []
    for x, y, radius, height in BOULDERS[key]:
        facets += [(t, lit(t, rnd)) for t in boulder(x, y, radius, height, rnd)]
    # far to near for the game's camera, which looks down from the south-east
    facets.sort(key=lambda f: sum(p[0] + p[1] + p[2] * 0.82 for p in f[0]))
    for tri, colour in facets:
        cell.quad(list(tri), colour)
    FACETS[key] = facets
    # the grain of the stone over the flat facets
    grain = Image.effect_noise((cell.img.width // 10, cell.img.height // 10), 30).resize(cell.img.size,
                                                                                       Image.Resampling.BICUBIC)
    alpha = cell.img.getchannel("A")
    flat = cell.img.convert("RGB")
    rgb = Image.blend(flat, ImageChops.overlay(flat, Image.merge("RGB", (grain, grain, grain))), 0.45)
    cell.img = rgb.convert("RGBA")
    cell.img.putalpha(alpha)


def floor(cell, base, seed: int, strata: float, cracks: int) -> None:
    cell.texture(rock((256, 256), base, seed, strata, cracks), (-0.5, -0.5, 0), (0.5, -0.5, 0), (-0.5, 0.5, 0))


def draw(key: str) -> Image.Image:
    cell = Cell()
    BOXES[key] = cell.boxes
    i = SPRITES[key][0]
    kind, base = ("cave", CAVE) if key.startswith("cave") else ("mine", MINE)
    rough, strata = (0.16, 0.5) if kind == "cave" else (0.05, 0.9)
    if "floor" in key:
        floor(cell, CLAY if kind == "cave" else CONCRETE, i, 0.25 if kind == "cave" else 0.0, 3 if kind == "cave" else 1)
    elif key.endswith("wall_w"):
        lumps(cell, "y", base, i, rough, strata)
    elif key.endswith("wall_n"):
        lumps(cell, "x", base, i, rough, strata)
    elif key.endswith("wall_nw"):
        lumps(cell, "x", base, i, rough, strata)
        lumps(cell, "y", base, i + 50, rough, strata)
    elif key.endswith("wall_se"):
        cell.box(-0.5, -0.5, 0, -0.5 + T, -0.5 + T, H, base, south=rock(art.face_pixels(T, H), base, i, strata, 0),
                 east=rock(art.face_pixels(T, H), base, i + 1, strata, 0))
    elif key == "cave_rubble":
        rnd = random.Random(7)
        for _ in range(7):
            x, y, r = rnd.uniform(-0.35, 0.35), rnd.uniform(-0.35, 0.35), rnd.uniform(0.04, 0.11)
            cell.box(x - r, y - r, 0, x + r, y + r, r * 1.3, art.shade(CAVE, rnd.uniform(0.8, 1.05)))
    elif key in BOULDERS:
        outcrop(cell, key, i)
    elif key == "cave_stalagmite":
        cone(cell, 0.0, 0.0, 0.2, 1.1, FLOW, 3)
    elif key == "cave_stalagmites":
        for x, y, r, h in ((-0.2, -0.18, 0.14, 0.7), (0.18, -0.05, 0.17, 1.35), (-0.05, 0.22, 0.11, 0.5)):
            cone(cell, x, y, r, h, FLOW, int(h * 100))
    elif key == "cave_column":
        cone(cell, 0.0, 0.0, 0.3, 1.3, FLOW, 5)
        for j in range(8):                                  # the stalactite coming down to meet it
            k = j / 8
            rr = 0.1 + 0.2 * k
            cell.box(-rr, -rr, 1.2 + (H - 1.2) * k, rr, rr, 1.2 + (H - 1.2) * (k + 0.125), art.shade(FLOW, 0.95))
    elif key == "cave_lamp":
        for x, y in ((-0.16, -0.12), (0.16, -0.12), (0.0, 0.18)):
            cell.box(x - 0.015, y - 0.015, 0, x + 0.015, y + 0.015, 1.25, STEEL)
        cell.box(-0.13, -0.09, 1.25, 0.13, 0.09, 1.5, (212, 172, 40), south=Image.new("RGBA", (64, 40), GLOW + (255,)))
    elif key == "mine_pillar":
        f = art.face_pixels(1, H)
        cell.box(-0.5, -0.5, 0, 0.5, 0.5, H, MINE, south=rock(f, MINE, 22, 0.9, 3), east=rock(f, MINE, 23, 0.9, 3))
    elif key == "mine_lamp":
        cell.box(-0.012, -0.012, 2.0, 0.012, 0.012, H, STEEL)
        cell.box(-0.2, -0.2, 1.94, 0.2, 0.2, 2.0, GLOW)
        cell.box(-0.24, -0.24, 2.0, 0.24, 0.24, 2.08, STEEL)
    return cell.finish(i * 13)


def write_tiles(path: Path) -> int:
    props = {i: p for i, p in SPRITES.values()}
    rows = (max(props) + COLS) // COLS
    total = COLS * rows
    buf = BytesIO()
    buf.write(b"tdef")
    buf.write(struct.pack("<ii", 1, 1))
    buf.write(SHEET.encode() + b"\n" + (SHEET + ".png").encode() + b"\n")
    buf.write(struct.pack("<iiii", COLS, rows, 1, total))
    for i in range(total):
        ps = props.get(i, [])
        buf.write(struct.pack("<i", len(ps)))
        for k, v in ps:
            buf.write(k.encode() + b"\n" + v.encode() + b"\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())
    text = ["version = 1", "tileset", "{", f"    file = {SHEET}", f"    size = {COLS},{rows}", "    id = 1"]
    for i in sorted(props):
        text += [f"    // {SHEET}_{i}", "    tile", "    {", f"        xy = {i % COLS},{i // COLS}"]
        text += [f"        {k} = {v}" for k, v in props[i]] + ["    }"]
    path.with_suffix(".tiles.txt").write_text("\n".join(text + ["}"]) + "\n", encoding="utf-8")
    return total


def write_models(folder: Path) -> int:
    import springfield_viewpoint_models as vpm
    folder.mkdir(parents=True, exist_ok=True)
    lines, binds = [f"id={MODELPACK}", "name=Springfield caves"], []
    for key in MODELLED:
        facets = FACETS.get(key, [])
        colours = sorted({c for _box, c in BOXES[key]} | {c for _tri, c in facets})
        tex, _v, rects = vpm.atlas(Image.new("RGBA", (16, 16), (0, 0, 0, 255)), colours)
        stem = f"cave_{key}"
        vpm.save_png(tex, folder / f"{stem}.png")
        vpm.write_mtl(folder / f"{stem}.mtl", f"{stem}.png")
        mesh = vpm.Mesh()
        for box, colour in BOXES[key]:
            mesh.add_box(*box, *rects[colours.index(colour)])
        for tri, colour in facets:
            u0, v0, u1, v1 = rects[colours.index(colour)]
            corners = [*tri, tri[2]]              # the writer takes quads
            mesh.add_quad(corners, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        mesh.write(folder / f"{stem}.obj", f"{stem}.mtl")
        lines.append(f"model.{stem}={stem}.obj")
        binds.append(f"bind.{name(key)}={stem},0,0,0,0,1")
    (folder / "pack.properties").write_text("\n".join(lines + binds) + "\n", encoding="utf-8")
    return len(binds)


def preview(sprites: dict, path: Path) -> None:
    keys = sorted(SPRITES, key=lambda k: SPRITES[k][0])
    sheet = Image.new("RGBA", (128 * 10, 256 * 2), (40, 44, 48, 255))
    for n, key in enumerate(keys):
        sheet.alpha_composite(sprites[name(key)], (128 * (n % 10), 256 * (n // 10)))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def build_pack(target: Path):
    """Write the pack, tile definitions and Viewpoint bindings together."""
    sprites = {name(k): draw(k) for k in SPRITES}
    pages = ms.pack_pages(sprites)
    pack = target / "common" / "media" / "texturepacks" / f"{PACK_NAME}.pack"
    ms.write_pack(pages, pack, SHEET)
    total = write_tiles(target / "common" / "media" / f"{PACK_NAME}.tiles")
    staged = target / "42" / "media" / "modelpacks" / MODELPACK
    models = write_models(staged)
    if set(ms.read_pack(pack)) != set(sprites):
        raise SystemExit("pack does not hold exactly the drawn sprites")
    return sprites, len(pages), total, models


def main(argv=None) -> int:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    sprites, page_count, total, models = build_pack(STAGE)
    if PROJECT_MODELS.exists():
        shutil.rmtree(PROJECT_MODELS)
    shutil.copytree(STAGE / "42" / "media" / "modelpacks" / MODELPACK, PROJECT_MODELS)
    preview(sprites, PREVIEW)
    print(f"{len(sprites)} sprites on {page_count} page(s), tiledef slots {total}, {models} models; staged in {STAGE}; preview {PREVIEW}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
