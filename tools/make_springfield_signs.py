"""Named signs for real Springfield places, as a PZ texture pack.

Each sign is drawn in the game's isometric view by tools/sgf_art.py: a
framed board on posts, a board on a masonry base, a timber park sign, or a
route marker. The pack and the tile definition go in the SpringfieldMO mod. A server
script stands one sign on each pin when that square loads. Map labels for
the places that were not already named are written into the annotation file.

Fantastic Caverns is north of this map and is not signed.

    python make_springfield_signs.py          # draw, pack, deploy
    python make_springfield_signs.py --deploy # copy what was already built
"""
from __future__ import annotations

import argparse
import struct
import sys
from io import BytesIO
import os
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sgf_art as art  # noqa: E402
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def __getattr__(name: str):
    # MOD, the mod folder, is SPRINGFIELD_MOD (tools/lots_target.py: required on the
    # metro map; game folders and the main checkout refused). Looked up when used.
    if name == "MOD":
        return lots_target.mod_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# The KnoxMap output copy of the annotations. Only the old map's (SpringfieldMO,
# already moved into the live frame by stitch/rebase/shift) takes live labels;
# the metro project's copy is in project tiles (place_metro.py shifts it), so on
# the metro map labels go only into SPRINGFIELD_LOTS and the mod's map copies.
OUT_ANN = lots_target.knox_project() / "worldmap-annotations.lua"
LUA_SRC = ROOT / "tools" / "SpringfieldLandmarks.lua"
PACK_NAME = "SpringfieldSigns"
TILE_ID = 5921
SHEET = "signs_sgf_01"
CELL = (128, 256)
COLS = 8

# kind, lines, board RGB, ink RGB, world x, world y, map label or ""
# Pun names of the real places. Streets, Route 66, the Square, and the
# Underground keep their real names.
PLACES = [
    ("shield", ["66"], (18, 18, 18), (255, 255, 255), 52677, 47518, "Historic Route 66"),
    ("shield", ["66"], (18, 18, 18), (255, 255, 255), 55244, 44064, "Historic Route 66"),
    ("shield", ["66"], (18, 18, 18), (255, 255, 255), 50290, 47616, "Historic Route 66"),
    ("board", ["COMMERCIAL", "STREET"], (122, 31, 28), (245, 230, 200), 51897, 45226, "Commercial Street"),
    ("board", ["GIGGLE", "OZ"], (16, 16, 16), (240, 196, 48), 51901, 47502, "Giggle Oz Theatre"),
    ("board", ["THE", "SQUARE"], (196, 186, 168), (36, 30, 24), 51732, 47543, ""),
    ("board", ["MASS", "BRO"], (24, 74, 46), (255, 255, 255), 51425, 50805, "Mass Bro Shop"),
    ("board", ["MISS", "U"], (92, 10, 26), (255, 255, 255), 52579, 48586, "Miss U"),
    ("board", ["HAM", "BONES"], (36, 44, 56), (232, 238, 245), 52624, 47455, "Ham Bones Tower"),
    ("board", ["HERE'S"], (107, 58, 42), (245, 230, 200), 51692, 47506, "Here's Building"),
    ("board", ["LAND", "HERS"], (61, 41, 20), (232, 196, 96), 51842, 47708, "Land Hers"),
    ("board", ["A-BOO", "SHRINE"], (74, 63, 107), (232, 204, 120), 52267, 47524, "A-Boo Shrine"),
    ("board", ["DREARY"], (58, 35, 82), (255, 255, 255), 52320, 46330, "Dreary University"),
    ("board", ["PYTHON"], (110, 106, 98), (28, 26, 22), 53954, 45509, "Python Castle"),
    ("board", ["DISCO", "VERY"], (14, 77, 110), (255, 255, 255), 52058, 47621, "Disco Very Center"),
    ("board", ["WANDERS"], (47, 74, 40), (230, 215, 168), 51672, 51247, "Wanders of Wildlife"),
    ("board", ["UNDERGROUND"], (150, 153, 146), (24, 26, 22), 58058, 44333, ""),
    ("board", ["BATTER", "FIELD"], (107, 42, 58), (255, 255, 255), 54100, 52653, "Batterfield Mall"),
    ("board", ["HAPPY", "STROLL"], (45, 90, 61), (255, 255, 255), 53850, 48286, "Happy Stroll Garden"),
    ("board", ["GREEN", "PARK"], (36, 78, 48), (236, 232, 210), 54265, 50842, "Green Park"),
]

# Real names this script wrote earlier, swapped for the puns above.
LABEL_RENAMES = {
    "Gillioz Theatre": "Giggle Oz Theatre",
    "Bass Pro Shops": "Mass Bro Shop",
    "Hammons Tower": "Ham Bones Tower",
    "Hammons Field": "Ham Bones Field",
    "Juanita K. Hammons Hall for the Performing Arts": "Ham Bones Hall",
    "Heer's Building": "Here's Building",
    "The Landers": "Land Hers",
    "Abou Ben Adhem Shrine Mosque": "A-Boo Shrine",
    "Drury University": "Dreary University",
    "Pythian Castle": "Python Castle",
    "Discovery Center of Springfield": "Disco Very Center",
    "Wonders of Wildlife": "Wanders of Wildlife",
    "Battlefield Mall": "Batterfield Mall",
    "Japanese Stroll Garden": "Happy Stroll Garden",
}


# How each place's sign is built and lettered. Same order as PLACES.
# (painter, strapline, build, width, height) in tiles.
#   posts2    a framed board on two steel posts
#   monument  a board on a masonry base
#   wood      a timber board between two timber posts
#   pole      a plate on one post
SIGNS = [
    ("shield", "HISTORIC", "pole", 0.56, 0.78),
    ("shield", "HISTORIC", "pole", 0.56, 0.78),
    ("shield", "HISTORIC", "pole", 0.56, 0.78),
    ("civic", "HISTORIC DISTRICT", "wood", 1.24, 0.60),
    ("marquee", "THEATRE", "posts2", 1.24, 0.80),
    ("civic", "PARK CENTRAL", "monument", 1.20, 0.60),
    ("retail", "OUTFITTERS", "posts2", 1.24, 0.76),
    ("civic", "UNIVERSITY", "monument", 1.20, 0.60),
    ("retail", "TOWER", "posts2", 1.20, 0.76),
    ("civic", "DEPARTMENT STORE", "posts2", 1.24, 0.70),
    ("marquee", "THEATRE", "posts2", 1.24, 0.80),
    ("civic", "AUDITORIUM", "monument", 1.24, 0.62),
    ("civic", "UNIVERSITY", "monument", 1.20, 0.60),
    ("civic", "CASTLE", "monument", 1.20, 0.60),
    ("retail", "SCIENCE CENTER", "posts2", 1.24, 0.76),
    ("park", "OF WILDLIFE", "wood", 1.24, 0.66),
    ("industrial", "TRUCK ENTRANCE", "posts2", 1.24, 0.76),
    ("retail", "MALL", "posts2", 1.24, 0.76),
    ("park", "GARDEN", "wood", 1.24, 0.66),
    ("park", "CITY PARK", "wood", 1.24, 0.66),
]
BASES = {5: art.STONE, 7: art.BRICK, 11: art.BRICK, 12: art.STONE, 13: art.STONE}


def sign_face(index: int) -> Image.Image:
    """The flat lettered face of sign `index`. Also the 3D model's texture."""
    _kind, lines, board, ink, _x, _y, _label = PLACES[index]
    painter, sub, _build, width, height = SIGNS[index]
    inset = 0.0 if painter in ("shield", "park") else 0.07
    size = art.face_pixels(width - inset, height - inset)
    accent = (232, 186, 44) if painter == "industrial" else art.mix(board, ink, 0.86)
    return art.PAINTERS[painter](size, lines, sub, board, ink, accent, 100 + index)


def sign_parts(index: int) -> list[dict]:
    """Boxes of sign `index`, back to front. Units are tiles, z is up.
    A box with face=True carries the lettered face on its south side."""
    _kind, _lines, board, _ink, _x, _y, _label = PLACES[index]
    painter, _sub, build, w, h = SIGNS[index]
    hw = w / 2

    def box(x0, y0, z0, x1, y1, z1, colour, face=False, inset=0.0):
        return dict(box=(x0, y0, z0, x1, y1, z1), colour=colour, face=face, inset=inset)

    if build == "pole":
        z0 = 1.02
        return [
            box(-0.03, -0.05, 0.0, 0.03, 0.01, z0 + h * 0.7, art.STEEL),
            box(-hw, 0.01, z0, hw, 0.04, z0 + h, (30, 30, 32), face=True),
        ]
    if build == "wood":
        z0 = 0.72
        post = art.shade(art.WOOD, 0.9)
        return [
            box(-hw - 0.10, -0.05, 0.0, -hw, 0.05, z0 + h + 0.12, post),
            box(-hw, -0.035, z0, hw, 0.035, z0 + h, art.shade(board, 0.8), face=True),
            box(hw, -0.05, 0.0, hw + 0.10, 0.05, z0 + h + 0.12, post),
        ]
    if build == "monument":
        base = BASES.get(index, art.STONE)
        zb = 0.30
        return [
            box(-hw - 0.07, -0.15, 0.0, hw + 0.07, 0.15, zb, base),
            box(-hw, -0.07, zb, hw, 0.07, zb + h, art.FRAME, face=True, inset=0.035),
            box(-hw - 0.04, -0.10, zb + h, hw + 0.04, 0.10, zb + h + 0.05, art.shade(base, 1.08)),
        ]
    z0 = 0.92
    return [
        box(-hw + 0.10, -0.035, 0.0, -hw + 0.17, 0.035, z0, art.STEEL),
        box(hw - 0.17, -0.035, 0.0, hw - 0.10, 0.035, z0, art.STEEL),
        box(-hw, -0.05, z0, hw, 0.05, z0 + h, art.FRAME, face=True, inset=0.035),
    ]


def draw_sign(index: int) -> Image.Image:
    cell = art.Cell()
    face = sign_face(index)
    for part in sign_parts(index):
        cell.box(*part["box"], part["colour"], south=face if part["face"] else None, inset=part["inset"])
    return cell.finish(index)


def draw_sheet() -> Image.Image:
    cw, ch = CELL
    rows = (len(PLACES) + COLS - 1) // COLS
    sheet = Image.new("RGBA", (COLS * cw, rows * ch), (0, 0, 0, 0))
    for i in range(len(PLACES)):
        col, row = i % COLS, i // COLS
        sheet.paste(draw_sign(i), (col * cw, row * ch))
    return sheet


def preview_sheet(sheet: Image.Image, path: Path) -> None:
    """The sheet over a grass-and-pavement tone, at double size, to judge the art."""
    back = Image.new("RGBA", sheet.size, (84, 96, 78, 255))
    back.alpha_composite(sheet)
    back.resize((sheet.width * 2, sheet.height * 2), Image.Resampling.NEAREST).convert("RGB").save(path)


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def write_pack(sheet: Image.Image, path: Path) -> None:
    cw, ch = CELL
    rows = sheet.height // ch
    entries = []
    for i in range(rows * COLS):
        col, row = i % COLS, i // COLS
        name = f"{SHEET}_{i}"
        entries.append((name, col * cw, row * ch, cw, ch, 0, 0, cw, ch))
    page = SHEET
    png = _png(sheet)
    out = BytesIO()
    out.write(b"PZPK")
    out.write(struct.pack("<ii", 1, 1))
    raw = page.encode("utf-8")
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


def write_tiles(path: Path) -> None:
    rows = (len(PLACES) + COLS - 1) // COLS
    count = COLS * rows
    tiles = []
    for i in range(count):
        if i >= len(PLACES):
            tiles.append([])
            continue
        label = PLACES[i][6] or " ".join(PLACES[i][1])
        tiles.append([
            ("BlocksPlacement", ""),
            ("CanScrap", ""),
            ("CustomName", label[:40]),
            ("Facing", "S"),
            ("GroupName", "Landmark"),
            ("Material", "MetalBars"),
        ])
    buf = BytesIO()
    buf.write(b"tdef")
    buf.write(struct.pack("<ii", 1, 1))
    buf.write(SHEET.encode("utf-8") + b"\n")
    buf.write((SHEET + ".png").encode("utf-8") + b"\n")
    buf.write(struct.pack("<iiii", COLS, rows, 1, count))
    for props in tiles:
        buf.write(struct.pack("<i", len(props)))
        for key, value in props:
            buf.write(key.encode("utf-8") + b"\n")
            buf.write(value.encode("utf-8") + b"\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())
    text = [f"version = 1", "tileset", "{",
            f"    file = {SHEET}", f"    size = {COLS},{rows}", "    id = 1"]
    for i, props in enumerate(tiles):
        if not props:
            continue
        col, row = i % COLS, i // COLS
        text += [f"    // {SHEET}_{i}", "    tile", "    {", f"        xy = {col},{row}"]
        text += [f"        {k} = {v}" for k, v in props]
        text.append("    }")
    text.append("}")
    path.with_suffix(".tiles.txt").write_text("\n".join(text) + "\n", encoding="utf-8")


def _check_tdef(path: Path) -> None:
    data = path.read_bytes()
    if data[:4] != b"tdef":
        raise SystemExit("tiles file is not tdef")
    p = 4
    version, nsets = struct.unpack_from("<ii", data, p)
    p += 8
    end = data.index(b"\n", p)
    name = data[p:end].decode("utf-8")
    if version != 1 or nsets != 1 or name != SHEET:
        raise SystemExit(f"tiles header {version} {nsets} {name}")


def write_lua(path: Path) -> None:
    lines = [
        "-- Standing signs for real Springfield places.",
        "-- Loaded from common/ only. A copy under 42/ would add each sign twice.",
        "if SpringfieldLandmarks and SpringfieldLandmarks.wired then return end",
        "SpringfieldLandmarks = SpringfieldLandmarks or {}",
        "SpringfieldLandmarks.wired = true",
        "",
        "local SIGNS = {",
    ]
    for i, place in enumerate(PLACES):
        lines.append(f'  ["{place[4]}:{place[5]}"] = "{SHEET}_{i}",')
    lines += [
        "}",
        "",
        "local function already(sq, name)",
        "  local objs = sq:getObjects()",
        "  for i = 0, objs:size() - 1 do",
        "    local spr = objs:get(i):getSprite()",
        "    if spr and spr:getName() == name then return true end",
        "  end",
        "  return false",
        "end",
        "",
        "local function onSquare(sq)",
        "  if sq:getZ() ~= 0 then return end",
        "  local name = SIGNS[sq:getX() .. \":\" .. sq:getY()]",
        "  if not name or already(sq, name) then return end",
        "  if sq:getModData().sgfSign == name then return end",
        "  local sprite = getSprite(name)",
        "  if not sprite or sprite:getName() ~= name then return end",
        "  sq:AddTileObject(IsoObject.new(getCell(), sq, sprite))",
        "  sq:getModData().sgfSign = name",
        "end",
        "",
        "Events.LoadGridsquare.Add(onSquare)",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def _label_block(name: str, x: int, y: int, scale: float) -> str:
    return (
        f'\n\tsymbol = symbolsAPI:addUntranslatedText("{name}", "text-place", {x}, {y})\n'
        "\tsymbol:setRGBA(0.000, 0.000, 0.000, 0.000)\n"
        f"\tsymbol:setScale({scale:.3f})\n"
        "\tsymbol:setAnchor(0.50, 0.50)\n"
        "\tsymbol:setRotation(0.0)\n"
        "\tsymbol:setMatchPerspective(true)\n"
        "\tsymbol:setApplyZoom(true)\n"
        "\tsymbol:setMinZoom(0.00)\n"
        "\tsymbol:setMaxZoom(24.00)\n"
        "\tsymbol:setUserDefined(false)\n"
    )


def patch_annotations(path: Path) -> int:
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8")
    added = 0
    # One label per name+coordinate. Route 66 is named at three points.
    seen = set()
    for place in PLACES:
        label = place[6]
        if not label:
            continue
        key = (label, place[4], place[5])
        if key in seen:
            continue
        seen.add(key)
        token = f'addUntranslatedText("{label}", "text-place", {place[4]}, {place[5]})'
        if token in text:
            continue
        scale = 0.900 if label in ("Historic Route 66", "Commercial Street") else 0.600
        block = _label_block(label, place[4], place[5], scale)
        if not text.rstrip().endswith("end"):
            raise SystemExit(f"{path} does not end with end")
        text = text.rstrip()[:-3].rstrip() + block + "\nend\n"
        added += 1
    if added:
        path.write_text(text, encoding="utf-8")
    return added


def patch_modinfo(path: Path) -> None:
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = []
    for ln in lines:
        if ln.strip() in (f"pack={PACK_NAME}", f"tiledef={PACK_NAME} {TILE_ID}"):
            continue
        kept.append(ln)
    kept.append(f"pack={PACK_NAME}")
    kept.append(f"tiledef={PACK_NAME} {TILE_ID}")
    path.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")


def rename_labels(path: Path) -> int:
    """Swap real venue names this script wrote for the generic labels."""
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8")
    n = 0
    for old, new in LABEL_RENAMES.items():
        token = f'addUntranslatedText("{old}"'
        if token in text:
            text = text.replace(token, f'addUntranslatedText("{new}"')
            n += 1
    # Only the pin we added. Another Greene Park label sits at a different spot.
    ours = 'addUntranslatedText("Nathanael Greene Park", "text-place", 51705, 49304)'
    generic = 'addUntranslatedText("Green Park", "text-place", 51705, 49304)'
    if ours in text:
        text = text.replace(ours, generic)
        n += 1
    if n:
        path.write_text(text, encoding="utf-8")
    return n


def annotation_targets(mod: Path) -> list[Path]:
    """Every worldmap-annotations.lua in live tiles the labels go into: the mod's
    installed map copies and SPRINGFIELD_LOTS', plus (old map only) OUT_ANN."""
    out = [] if lots_target.is_metro() else [OUT_ANN]
    out += sorted((mod / "common" / "media" / "maps").glob("Springfield*/worldmap-annotations.lua"))
    lots_ann = lots_target.lots_dir() / "worldmap-annotations.lua"
    if lots_ann.exists() and all(lots_ann.resolve() != q.resolve() for q in out):
        out.append(lots_ann)
    return out


def deploy() -> None:
    MOD = lots_target.mod_dir()
    media = MOD / "common" / "media"
    write_lua(LUA_SRC)
    lua_dst = media / "lua" / "server" / "KnoxMap" / "SpringfieldLandmarks.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    lua_dst.write_text(LUA_SRC.read_text(encoding="utf-8"), encoding="utf-8")
    stray = MOD / "42" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldLandmarks.lua"
    if stray.exists():
        stray.unlink()
    for info in MOD.rglob("mod.info"):
        patch_modinfo(info)
    renamed = n = 0
    for path in annotation_targets(MOD):
        renamed += rename_labels(path)
        n += patch_annotations(path)
    print(f"deployed signs, annotations added {n}, renamed {renamed}")


def build() -> None:
    MOD = lots_target.mod_dir()
    sheet = draw_sheet()
    preview = Path.home() / "AppData" / "Local" / "Temp" / "sgf_signs_preview.png"
    preview_sheet(sheet, preview)
    pack = MOD / "common" / "media" / "texturepacks" / f"{PACK_NAME}.pack"
    tiles = MOD / "common" / "media" / f"{PACK_NAME}.tiles"
    write_pack(sheet, pack)
    write_tiles(tiles)
    _check_tdef(tiles)
    print(f"pack {pack} ({pack.stat().st_size} bytes)")
    print(f"preview {preview}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deploy", action="store_true",
                    help="lua, mod.info, and labels only (pack already built)")
    args = ap.parse_args(argv)
    lots_target.mod_dir()      # SPRINGFIELD_MOD and SPRINGFIELD_LOTS: refuse before any work
    lots_target.lots_dir()
    if not args.deploy:
        build()
    deploy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
