"""Springfield's shop posters, as a PZ texture pack with Viewpoint models.

The sheet used to hold hand-drawn wall art, a crate, a shelf, a plant and a
cooler as well. Those were replaced on the map by vanilla tiles
(tools/remap_sgf_props.py) and are no longer drawn; their cells stay empty
so the poster sprites keep their numbers (props_sgf_01_12..21). The posters
are drawn in the game's isometric view by tools/sgf_art.py.

    python make_springfield_props.py
"""
from __future__ import annotations

import os
import struct
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
sys.path.insert(0, str(KNOX))
from knoxbuild.springfield_props import ADS, ART, PROPS, SHEET, cells, sprite  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sgf_art as art  # noqa: E402
import lots_target  # noqa: E402



def __getattr__(name: str):
    # MOD, the mod folder, is SPRINGFIELD_MOD (tools/lots_target.py: required on the
    # metro map; game folders and the main checkout refused). Looked up when used.
    if name == "MOD":
        return lots_target.mod_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


PACK_NAME = "SpringfieldProps"
TILE_ID = 5922
CELL = (128, 256)
COLS = 8

# The shop posters. role -> (headline, strapline, paper, ink, accent, picture).
POSTERS = {
    "sgf_ad_emporium": (["HERE'S"], "FINE GOODS", (226, 214, 186), (96, 44, 30), (122, 31, 28), "hat"),
    "sgf_ad_outfitter": (["MASS BRO"], "OUTFITTERS", (30, 84, 52), (250, 232, 150), (236, 214, 120), "fish"),
    "sgf_ad_theatre": (["GIGGLE OZ"], "NOW SHOWING", (24, 22, 26), (240, 196, 48), (176, 36, 40), "star"),
    "sgf_ad_mall": (["BATTER", "FIELD"], "MALL", (112, 44, 62), (250, 246, 236), (240, 226, 200), "bag"),
    "sgf_ad_cheese": (["CHEESE"], "CAVE AGED", (232, 190, 60), (70, 40, 14), (120, 62, 20), "cheese"),
}
WORDS = {role: spec[0] for role, spec in POSTERS.items()}

# A poster hangs where the vanilla walls_decoration paintings hang: 0.875 of
# a tile wide, from 1.2 to 1.9 tiles up, 0.03 proud of the wall.
POSTER_HALF = 0.4375
POSTER_Z = (1.2, 1.9)
POSTER_DEPTH = 0.03
POSTER_FRAME = (52, 44, 38)


def plaque_face(role: str) -> Image.Image:
    """The flat poster for `role`. Also the 3D model's texture."""
    lines, sub, paper, ink, accent, icon = POSTERS[role]
    size = art.face_pixels(POSTER_HALF * 2 - 0.04, POSTER_Z[1] - POSTER_Z[0] - 0.04)
    seed = 300 + sorted(POSTERS).index(role)
    return art.paint_poster(size, lines, sub, paper, ink, accent, seed, icon=icon)


def draw_poster(role: str, facing: str) -> Image.Image:
    """One poster on the west (W) or north (N) wall of its tile."""
    cell = art.Cell()
    face = plaque_face(role)
    z0, z1 = POSTER_Z
    if facing == "W":
        cell.box(-0.5, -POSTER_HALF, z0, -0.5 + POSTER_DEPTH, POSTER_HALF, z1, POSTER_FRAME, east=face, inset=0.02)
    else:
        cell.box(-POSTER_HALF, -0.5, z0, POSTER_HALF, -0.5 + POSTER_DEPTH, z1, POSTER_FRAME, south=face, inset=0.02)
    return cell.finish(sorted(POSTERS).index(role))


def draw_sheet() -> Image.Image:
    """Only the posters are drawn. The cells of the retired roles (wall art,
    crate, shelf, plant, cooler) stay empty so sprite numbers do not move."""
    rows = (sum(1 for _ in cells()) + COLS - 1) // COLS
    sheet = Image.new("RGBA", (COLS * CELL[0], rows * CELL[1]), (0, 0, 0, 0))
    for index, role, facing in cells():
        if role not in POSTERS:
            continue
        col, row = index % COLS, index // COLS
        sheet.paste(draw_poster(role, facing), (col * CELL[0], row * CELL[1]))
    return sheet


def preview_sheet(sheet: Image.Image, path: Path) -> None:
    """The poster cells on a wall tone, at double size."""
    used = [i for i, role, _f in cells() if role in POSTERS]
    strip = Image.new("RGBA", (len(used) * CELL[0], CELL[1]), (168, 160, 144, 255))
    for n, index in enumerate(used):
        col, row = index % COLS, index // COLS
        tile = sheet.crop((col * CELL[0], row * CELL[1], (col + 1) * CELL[0], (row + 1) * CELL[1]))
        strip.alpha_composite(tile, (n * CELL[0], 0))
    strip.resize((strip.width * 2, strip.height * 2), Image.Resampling.NEAREST).convert("RGB").save(path)


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def write_pack(sheet: Image.Image, path: Path) -> None:
    cw, ch = CELL
    count = sheet.width // cw * (sheet.height // ch)
    entries = []
    for i in range(count):
        col, row = i % COLS, i // COLS
        entries.append((sprite(i), col * cw, row * ch, cw, ch, 0, 0, cw, ch))
    png = _png(sheet)
    out = BytesIO()
    out.write(b"PZPK")
    out.write(struct.pack("<ii", 1, 1))
    raw = SHEET.encode("utf-8")
    out.write(struct.pack("<i", len(raw)))
    out.write(raw)
    out.write(struct.pack("<ii", len(entries), 1))
    for name, x, y, w, h, ox, oy, ow, oh in entries:
        nb = name.encode("utf-8")
        out.write(struct.pack("<i", len(nb)))
        out.write(nb)
        out.write(struct.pack("<8i", x, y, w, h, ox, oy, ow, oh))
    out.write(struct.pack("<i", len(png)))
    out.write(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out.getvalue())


def write_tiles(path: Path, count: int) -> None:
    rows = (count + COLS - 1) // COLS
    tiles = []
    named = {i: (role, facing) for i, role, facing in cells()}
    for i in range(COLS * rows):
        if i not in named or named[i][0] not in POSTERS:
            tiles.append([])  # retired role: no sprite, no properties
            continue
        role, facing = named[i]
        tiles.append([
            ("CustomName", " ".join(WORDS[role])[:40]),
            ("Facing", facing),
            ("GroupName", "Springfield Poster"),
            ("IsMoveAble", ""),
            ("Material", "Paper"),
        ])
    buf = BytesIO()
    buf.write(b"tdef")
    buf.write(struct.pack("<ii", 1, 1))
    buf.write(SHEET.encode("utf-8") + b"\n")
    buf.write((SHEET + ".png").encode("utf-8") + b"\n")
    buf.write(struct.pack("<iiii", COLS, rows, 1, COLS * rows))
    for props in tiles:
        buf.write(struct.pack("<i", len(props)))
        for key, value in props:
            buf.write(key.encode("utf-8") + b"\n")
            buf.write(value.encode("utf-8") + b"\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())


def _box(x0, y0, z0, x1, y1, z1) -> str:
    """One box. Z up, +X east, +Y south, origin at the tile centre."""
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = [(1, 2, 3, 4), (5, 8, 7, 6), (1, 5, 6, 2), (4, 3, 7, 8), (1, 4, 8, 5), (2, 6, 7, 3)]
    lines = ["mtllib mat.mtl", "usemtl m"]
    for p in v:
        lines.append(f"v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}")
    lines += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1"]
    for a, b, c, d in faces:
        lines.append(f"f {a}/1 {b}/2 {c}/3 {d}/4")
    return "\n".join(lines) + "\n"


def write_models(folder: Path) -> None:
    import springfield_viewpoint_models as vpm
    vpm.build_props(folder)


def write_sign_models() -> None:
    import springfield_viewpoint_models as vpm
    vpm.build_signs(lots_target.mod_dir() / "42" / "media" / "modelpacks" / "springfield_signs")


def write_lua(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join([
            "-- Viewpoint models for Springfield's own props and signs.",
            "-- Client only. A second copy would register the packs twice.",
            "SpringfieldModels = SpringfieldModels or {}",
            "if SpringfieldModels.done then return end",
            "SpringfieldModels.done = true",
            "if not Viewpoint or not Viewpoint.ModelPacks then return end",
            "pcall(Viewpoint.ModelPacks.register, \"SpringfieldMO\", \"media/modelpacks/springfield_props/pack.properties\")",
            "pcall(Viewpoint.ModelPacks.register, \"SpringfieldMO\", \"media/modelpacks/springfield_signs/pack.properties\")",
            # Batterfield Mall store signs (tools/make_mall_signs.py).
            "pcall(Viewpoint.ModelPacks.register, \"SpringfieldMO\", \"media/modelpacks/springfield_mallsigns/pack.properties\")",
            "",
        ]),
        encoding="utf-8",
    )



def patch_modinfo(path: Path) -> None:
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [ln for ln in lines if ln.strip() not in (f"pack={PACK_NAME}", f"tiledef={PACK_NAME} {TILE_ID}")]
    kept.append(f"pack={PACK_NAME}")
    kept.append(f"tiledef={PACK_NAME} {TILE_ID}")
    path.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")


def main() -> int:
    MOD = lots_target.mod_dir()   # SPRINGFIELD_MOD; refused before any work
    sheet = draw_sheet()
    preview = Path.home() / "AppData" / "Local" / "Temp" / "sgf_props_preview.png"
    preview_sheet(sheet, preview)
    pack = MOD / "common" / "media" / "texturepacks" / f"{PACK_NAME}.pack"
    tiles = MOD / "common" / "media" / f"{PACK_NAME}.tiles"
    write_pack(sheet, pack)
    write_tiles(tiles, sum(1 for _ in cells()))
    write_models(MOD / "42" / "media" / "modelpacks" / "springfield_props")
    write_sign_models()
    write_lua(MOD / "42" / "media" / "lua" / "client" / "KnoxMap" / "SpringfieldModels.lua")
    for info in MOD.rglob("mod.info"):
        patch_modinfo(info)
    print(f"props {pack.stat().st_size} bytes")
    print(f"preview {preview}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
