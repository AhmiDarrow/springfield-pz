"""Batterfield Mall's store signs, as a PZ texture pack with Viewpoint models.

Every store, anchor, food-court kitchen, kiosk and the cinema carries its
made-up pun name over its entrance. tools/build_mall.py decides where each
sign goes and numbers its sprites (output/restamp/mall_signs.json, one sprite
per tile, left to right as read) and puts those sprites in the mall's lots;
this tool draws exactly that list, in the style of the landmark signs
(tools/make_springfield_signs.py) and with the same isometric painter
(tools/sgf_art.py):

  N, W    a fascia board on the storefront wall over the opening, on the
          camera side of the corridor, like the vanilla mall signs
  HS, HE  a double-faced board hung from the ceiling one square in front
          of a store on the far side of the corridor (facing S / E)
  HK      a board over a kiosk's south counter, under its canopy

The signs are their own sheets, mallsigns_sgf_01 and _02 (512 tiles each at most), in their own pack and tile
definition (SpringfieldMallSigns, tiledef 5923), so the landmark signs
(signs_sgf_01) and shop posters (props_sgf_01) keep every sprite number, and
the props_sgf remap tools never touch them. Sprites are trimmed to what they
draw and packed several to a page.

    python tools/build_mall.py --plan      (writes output/restamp/mall_signs.json)
    python tools/make_mall_signs.py        draw, pack, write models, deploy into the mod
    python tools/make_mall_signs.py --stage-only   build into output/mallsigns_stage, touch no mod file
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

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


SIGNS_JSON = ROOT / "output" / "restamp" / "mall_signs.json"
STAGE = ROOT / "output" / "mallsigns_stage"
PREVIEW = ROOT / "output" / "battlefield_mall_signs_preview.png"
PROJECT_MODELS = ROOT / "assets" / "viewpoint" / "springfield_mallsigns"
SHEET = "mallsigns_sgf_01"
# The game numbers a sprite file * 512 * 512 + tileset * 512 + tile, so one
# tileset holds at most 512 tiles; a tile definition with more is refused
# whole at load (that hid every mall sign until 2026-11-16). Sign n is
# mallsigns_sgf_01_n below 512 and mallsigns_sgf_02_(n - 512) from there,
# both tilesets in the one SpringfieldMallSigns tile definition.
SHEETS = ("mallsigns_sgf_01", "mallsigns_sgf_02")
PER_SHEET = 512
PACK_NAME = "SpringfieldMallSigns"
TILE_ID = 5923
MODELPACK = "springfield_mallsigns"
CELL = art.CELL
COLS = 8
PAGE = 2048

# Board heights in tiles above the floor. A ground storey is about 2.46
# tiles high: fascias sit in the lintel band over the opening, hanging
# boards a little lower on rods from the ceiling, kiosk boards under the
# kiosk canopy.
FLAT_Z = (1.82, 2.40)
FLAT_Z_ANCHOR = (1.66, 2.42)
HANG_Z = (1.68, 2.26)
HANG_Z_ANCHOR = (1.54, 2.28)
KIOSK_Z = (1.54, 2.02)
DEPTH = 0.06
ROD_TOP = 2.86
EDGE = (46, 44, 46)


# ---------------------------------------------------------------- faces

def geometry(sign: dict) -> tuple[float, float]:
    o, anchor = sign["orient"], sign["kind"] in ("anchor", "cinema")
    if o in ("N", "W"):
        return FLAT_Z_ANCHOR if anchor else FLAT_Z
    if o == "HK":
        return KIOSK_Z
    return HANG_Z_ANCHOR if anchor else HANG_Z


def paint_fascia(size, name: str, sub: str | None, base, ink, seed: int, marquee: bool = False) -> Image.Image:
    """A long shop fascia: a coloured board, a thin keyline, the name in heavy
    capitals across it and, for an anchor, a smaller line under it. Margins
    go by the board's height, not its width, so a long name still reads."""
    w, h = size
    img = art.panel(size, base, seed, grime=0.5)
    d = ImageDraw.Draw(img)
    m = max(3, h // 9)
    d.rectangle((m // 2, m // 2, w - m // 2 - 1, h - m // 2 - 1), outline=art.mix(base, ink, 0.7) + (255,),
                width=max(2, h // 40))
    if marquee:   # a row of bulbs along the top and bottom edges
        r = max(2, h // 28)
        step = r * 5
        for x in range(m + r, w - m - r, step):
            for y in (m // 2 + r + 2, h - m // 2 - r - 3):
                d.ellipse((x - r, y - r, x + r, y + r), fill=(250, 226, 150, 255))
    top, bottom = m * 1.4, h - m * 1.4
    if sub:
        split = top + (bottom - top) * 0.70
        art.text_block(img, [name.upper()], "black", (m * 3, int(top), w - m * 3, int(split)), ink,
                       shadow=art.shade(base, 0.45), depth=max(2, h // 60))
        art.text_block(img, [sub.upper()], "gothic", (m * 6, int(split) + m // 3, w - m * 6, int(bottom)),
                       art.mix(ink, base, 0.15))
    else:
        art.text_block(img, [name.upper()], "black", (m * 3, int(top), w - m * 3, int(bottom)), ink,
                       shadow=art.shade(base, 0.45), depth=max(2, h // 60))
    return art.wear(img, seed, 0.6)


def sign_face(sign: dict) -> Image.Image:
    z0, z1 = geometry(sign)
    n = len(sign["sprites"])
    size = art.face_pixels(n * 1.0, z1 - z0)
    return paint_fascia(size, sign["label"], sign.get("sub"), tuple(sign["base"]), tuple(sign["ink"]),
                        700 + sign["id"], marquee=sign["kind"] == "cinema")


def segment_faces(face: Image.Image, n: int) -> list[Image.Image]:
    w, h = face.size
    return [face.crop((round(j * w / n), 0, round((j + 1) * w / n), h)) for j in range(n)]


# ---------------------------------------------------------------- geometry

def segment_parts(sign: dict, j: int) -> list[dict]:
    """Boxes of tile j of a sign, back to front, in tile units (x east,
    y south, z up, origin the tile centre). One box carries the face."""
    o = sign["orient"]
    n = len(sign["sprites"])
    z0, z1 = geometry(sign)
    parts = []

    def box(x0, y0, za, x1, y1, zb, colour, face=None):
        parts.append(dict(box=(x0, y0, za, x1, y1, zb), colour=colour, face=face))

    if o == "N":
        box(-0.5, -0.5, z0, 0.5, -0.5 + DEPTH, z1, EDGE, face="south")
    elif o == "W":
        box(-0.5, -0.5, z0, -0.5 + DEPTH, 0.5, z1, EDGE, face="east")
    elif o in ("HS", "HK"):
        y0 = 0.36 if o == "HS" else 0.40
        top = ROD_TOP if o == "HS" else 2.44
        for end, x in ((0, -0.32), (n - 1, 0.32)):
            if j == end:
                box(x - 0.015, y0 + 0.02, z1, x + 0.015, y0 + 0.04, top, art.STEEL)
        box(-0.5, y0, z0, 0.5, y0 + DEPTH, z1, EDGE, face="south")
    elif o == "HE":
        x0 = 0.36
        # Read left to right from the east, tile 0 is the south end.
        for end, y in ((0, 0.32), (n - 1, -0.32)):
            if j == end:
                box(x0 + 0.02, y - 0.015, z1, x0 + 0.04, y + 0.015, ROD_TOP, art.STEEL)
        box(x0, -0.5, z0, x0 + DEPTH, 0.5, z1, EDGE, face="east")
    return parts


def draw_segment(sign: dict, j: int, crop: Image.Image) -> Image.Image:
    cell = art.Cell()
    for part in segment_parts(sign, j):
        kw = {part["face"]: crop} if part["face"] else {}
        cell.box(*part["box"], part["colour"], inset=0.0, **kw)
    return cell.finish(sign["id"] * 7 + j)


# ---------------------------------------------------------------- pack and tiles

def sprite_index(name: str) -> int:
    """The sign sprite's number across both sheets (0.. in reading order)."""
    sheet, n = name.rsplit("_", 1)
    return (SHEETS.index(sheet) * PER_SHEET if sheet in SHEETS else 0) + int(n)


def sprite_name(index: int) -> str:
    """Sign sprite number -> its tile name (tools/build_mall.py names them with this)."""
    if not 0 <= index < len(SHEETS) * PER_SHEET:
        raise SystemExit(f"mall sign {index}: add a sheet to SHEETS, they hold {len(SHEETS) * PER_SHEET}")
    return f"{SHEETS[index // PER_SHEET]}_{index % PER_SHEET}"


def trim(img: Image.Image):
    box = img.getchannel("A").getbbox()
    if box is None:
        return img.crop((0, 0, 1, 1)), (0, 0)
    return img.crop(box), (box[0], box[1])


def pack_pages(sprites: dict) -> list:
    """Shelf-pack trimmed sprites into PAGE x PAGE pages.
    Returns [(page image, [(name, x, y, w, h, ox, oy)])]."""
    items = []
    for name, img in sprites.items():
        part, (ox, oy) = trim(img)
        items.append((name, part, ox, oy))
    items.sort(key=lambda t: (-t[1].height, sprite_index(t[0])))
    pages, cur, entries = [], None, None
    x = y = row_h = 0
    for name, part, ox, oy in items:
        w, h = part.size
        if cur is not None and x + w > PAGE:
            x, y, row_h = 0, y + row_h + 1, 0
        if cur is None or y + h > PAGE:
            if cur is not None:
                pages.append((cur, entries))
            cur, entries = Image.new("RGBA", (PAGE, PAGE), (0, 0, 0, 0)), []
            x = y = row_h = 0
        cur.paste(part, (x, y))
        entries.append((name, x, y, w, h, ox, oy))
        x += w + 1
        row_h = max(row_h, h)
    if cur is not None:
        used_h = max(e[2] + e[4] for e in entries) + 1
        pages.append((cur.crop((0, 0, PAGE, min(PAGE, used_h))), entries))
    return pages


def write_pack(pages: list, path: Path, sheet: str | None = None) -> None:
    sheet = sheet or SHEET
    cw, ch = CELL
    out = BytesIO()
    out.write(b"PZPK")
    out.write(struct.pack("<ii", 1, len(pages)))
    for k, (img, entries) in enumerate(pages):
        page = sheet if k == 0 else f"{sheet}_page{k + 1}"
        raw = page.encode("utf-8")
        out.write(struct.pack("<i", len(raw)))
        out.write(raw)
        out.write(struct.pack("<ii", len(entries), 1))
        for name, x, y, w, h, ox, oy in entries:
            nb = name.encode("utf-8")
            out.write(struct.pack("<i", len(nb)))
            out.write(nb)
            out.write(struct.pack("<8i", x, y, w, h, ox, oy, cw, ch))
        buf = BytesIO()
        img.save(buf, format="PNG", optimize=True)
        png = buf.getvalue()
        out.write(struct.pack("<i", len(png)))
        out.write(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out.getvalue())


def read_pack(path: Path) -> dict:
    """Sprite name -> (page, x, y, w, h, ox, oy, fw, fh), to check a pack."""
    data = path.read_bytes()
    if data[:4] != b"PZPK":
        raise SystemExit(f"{path} is not a PZPK pack")
    p = 4
    _version, npages = struct.unpack_from("<ii", data, p)
    p += 8
    out = {}
    for _ in range(npages):
        (ln,) = struct.unpack_from("<i", data, p)
        p += 4
        page = data[p:p + ln].decode("utf-8")
        p += ln
        count, _mask = struct.unpack_from("<ii", data, p)
        p += 8
        for _ in range(count):
            (ln,) = struct.unpack_from("<i", data, p)
            p += 4
            name = data[p:p + ln].decode("utf-8")
            p += ln
            out[name] = (page,) + struct.unpack_from("<8i", data, p)
            p += 32
        (ln,) = struct.unpack_from("<i", data, p)
        p += 4 + ln
    if p != len(data):
        raise SystemExit(f"{path}: {len(data) - p} bytes left over")
    return out


def facing(orient: str) -> str:
    return {"N": "N", "W": "W", "HS": "S", "HK": "S", "HE": "E"}[orient]


def write_tiles(signs: list, path: Path) -> int:
    props = {}
    for s in signs:
        for name in s["sprites"]:
            props[sprite_index(name)] = [
                ("CustomName", s["label"][:40]),
                ("Facing", facing(s["orient"])),
                ("GroupName", "Springfield Mall Sign"),
                ("Material", "MetalBars"),
            ]
    count = max(props) + 1
    # One tileset per sheet, each at most PER_SHEET tiles; tileset id k + 1.
    sheets = []
    for k in range((count + PER_SHEET - 1) // PER_SHEET):
        n = min(PER_SHEET, count - k * PER_SHEET)
        rows = (n + COLS - 1) // COLS
        sheets.append((SHEETS[k], k + 1, rows, COLS * rows, k * PER_SHEET))
    buf = BytesIO()
    buf.write(b"tdef")
    buf.write(struct.pack("<ii", 1, len(sheets)))
    text = ["version = 1"]
    for sheet, tid, rows, total, first in sheets:
        if total > PER_SHEET:
            raise SystemExit(f"{sheet} would hold {total} tiles; the game takes at most {PER_SHEET}")
        buf.write(sheet.encode("utf-8") + b"\n")
        buf.write((sheet + ".png").encode("utf-8") + b"\n")
        buf.write(struct.pack("<iiii", COLS, rows, tid, total))
        for i in range(total):
            ps = props.get(first + i, [])
            buf.write(struct.pack("<i", len(ps)))
            for key, value in ps:
                buf.write(key.encode("utf-8") + b"\n")
                buf.write(value.encode("utf-8") + b"\n")
        text += ["tileset", "{", f"    file = {sheet}", f"    size = {COLS},{rows}", f"    id = {tid}"]
        for i in range(total):
            if first + i not in props:
                continue
            text += [f"    // {sheet}_{i}", "    tile", "    {", f"        xy = {i % COLS},{i // COLS}"]
            text += [f"        {k} = {v}" for k, v in props[first + i]]
            text.append("    }")
        text.append("}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())
    path.with_suffix(".tiles.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return sum(s[3] for s in sheets)


# ---------------------------------------------------------------- Viewpoint models

def write_models(signs: list, folder: Path) -> int:
    import springfield_viewpoint_models as vpm
    folder.mkdir(parents=True, exist_ok=True)
    lines = [f"id={MODELPACK}", "name=Batterfield Mall store signs"]
    binds = []
    count = 0
    for s in signs:
        n = len(s["sprites"])
        face = sign_face(s)
        tex, v_face, rects = vpm.atlas(face, [EDGE, art.STEEL])
        stem = f"msign_{s['id']}"
        vpm.save_png(tex, folder / f"{stem}.png")
        vpm.write_mtl(folder / f"{stem}.mtl", f"{stem}.png")
        double = s["orient"] in ("HS", "HE", "HK")
        for j, name in enumerate(s["sprites"]):
            mesh = vpm.Mesh()
            u0, u1 = j / n, (j + 1) / n
            back = n - 1 - j             # from behind, this tile shows the mirror part
            b0, b1 = back / n, (back + 1) / n
            for part in segment_parts(s, j):
                x0, y0, z0, x1, y1, z1 = part["box"]
                colour = part["colour"]
                mesh.add_box(x0, y0, z0, x1, y1, z1, *rects[0 if colour == EDGE else 1])
                if not part["face"]:
                    continue
                eps = 0.004
                front = ((u0, v_face), (u1, v_face), (u1, 1.0), (u0, 1.0))
                rear = ((b0, v_face), (b1, v_face), (b1, 1.0), (b0, 1.0))
                if part["face"] == "south":
                    # Read from the south: west end on the left.
                    mesh.add_decal([(x0, y1 + eps, z0), (x1, y1 + eps, z0), (x1, y1 + eps, z1), (x0, y1 + eps, z1)], front)
                    if double:
                        mesh.add_decal([(x1, y0 - eps, z0), (x0, y0 - eps, z0), (x0, y0 - eps, z1), (x1, y0 - eps, z1)], rear)
                else:
                    # Read from the east: south end on the left.
                    mesh.add_decal([(x1 + eps, y1, z0), (x1 + eps, y0, z0), (x1 + eps, y0, z1), (x1 + eps, y1, z1)], front)
                    if double:
                        mesh.add_decal([(x0 - eps, y0, z0), (x0 - eps, y1, z0), (x0 - eps, y1, z1), (x0 - eps, y0, z1)], rear)
            model = f"{stem}_{j}"
            mesh.write(folder / f"{model}.obj", f"{stem}.mtl")
            lines.append(f"model.{model}={model}.obj")
            binds.append(f"bind.{name}={model},0,0,0,0,1")
            count += 1
    (folder / "pack.properties").write_text("\n".join(lines + binds) + "\n", encoding="utf-8")
    return count


# ---------------------------------------------------------------- preview

def preview(signs: list, sprites: dict, path: Path) -> None:
    """Every sign as the game lays its tiles out, over a wall tone, labelled."""
    from PIL import ImageFont
    font_path = Path(r"C:\Windows\Fonts\arialbd.ttf")
    font = ImageFont.truetype(str(font_path), 11) if font_path.exists() else ImageFont.load_default()
    tiles = []
    for s in signs:
        n = len(s["sprites"])
        step = (64, 32) if s["orient"] in ("N", "HS", "HK") else (64, -32)
        w = CELL[0] + step[0] * (n - 1)
        h = CELL[1] + abs(step[1]) * (n - 1)
        im = Image.new("RGBA", (w, h), (176, 168, 152, 255))
        y_base = 0 if step[1] > 0 else abs(step[1]) * (n - 1)
        order = range(n) if step[1] > 0 else range(n - 1, -1, -1)
        for j in order:
            im.alpha_composite(sprites[s["sprites"][j]], (step[0] * j, y_base + step[1] * j))
        tiles.append((f"{s['label']} [{s['orient']}]", im.crop((0, 0, w, h)).resize((w // 2, h // 2), Image.Resampling.LANCZOS)))
    cols = 4
    cw = max(t[1].width for t in tiles) + 16
    chs = [max(t[1].height for t in tiles[i:i + cols]) + 20 for i in range(0, len(tiles), cols)]
    sheet = Image.new("RGB", (cols * cw, sum(chs)), (36, 36, 40))
    d = ImageDraw.Draw(sheet)
    y = 0
    for r, i in enumerate(range(0, len(tiles), cols)):
        for c, (label, im) in enumerate(tiles[i:i + cols]):
            sheet.paste(im.convert("RGB"), (c * cw + 8, y + 2))
            d.text((c * cw + 8, y + chs[r] - 16), label[:40], font=font, fill=(235, 235, 235))
        y += chs[r]
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


# ---------------------------------------------------------------- deploy

def patch_modinfo(path: Path) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    want = [f"pack={PACK_NAME}", f"tiledef={PACK_NAME} {TILE_ID}"]
    kept = [ln for ln in lines if ln.strip() not in want]
    new = "\n".join(kept + want).rstrip() + "\n"
    if new == path.read_text(encoding="utf-8"):
        return False
    path.write_text(new, encoding="utf-8")
    return True


def register_models(path: Path) -> bool:
    """Add the sign model pack to the client script that registers
    Springfield's Viewpoint packs (written by make_springfield_props)."""
    line = (f'pcall(Viewpoint.ModelPacks.register, "SpringfieldMO", "media/modelpacks/{MODELPACK}/pack.properties")')
    text = path.read_text(encoding="utf-8")
    if line in text:
        return False
    path.write_text(text.rstrip("\n") + "\n" + line + "\n", encoding="utf-8")
    return True


def pz_running() -> bool:
    import remap_sgf_shelves as r
    return r.pz_running()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stage-only", action="store_true", help="build into output/mallsigns_stage only")
    args = ap.parse_args(argv)
    MOD = None if args.stage_only else lots_target.mod_dir()   # refuse before any work
    if not SIGNS_JSON.exists():
        raise SystemExit(f"{SIGNS_JSON} missing: run tools/build_mall.py --plan or --write first")
    signs = json.loads(SIGNS_JSON.read_text(encoding="utf-8"))
    sprites = {}
    for s in signs:
        n = len(s["sprites"])
        crops = segment_faces(sign_face(s), n)
        for j, name in enumerate(s["sprites"]):
            sprites[name] = draw_segment(s, j, crops[j])
    names = sorted(sprites, key=sprite_index)
    if [sprite_index(n) for n in names] != list(range(len(names))):
        raise SystemExit("sprite numbers in mall_signs.json are not 0..n-1")
    pages = pack_pages(sprites)
    if STAGE.exists():
        shutil.rmtree(STAGE)
    pack = STAGE / "common" / "media" / "texturepacks" / f"{PACK_NAME}.pack"
    tiles = STAGE / "common" / "media" / f"{PACK_NAME}.tiles"
    models = STAGE / "42" / "media" / "modelpacks" / MODELPACK
    write_pack(pages, pack)
    total = write_tiles(signs, tiles)
    nmodels = write_models(signs, models)
    entries = read_pack(pack)
    if set(entries) != set(sprites):
        raise SystemExit("pack does not hold exactly the planned sprites")
    preview(signs, sprites, PREVIEW)
    if PROJECT_MODELS.exists():
        shutil.rmtree(PROJECT_MODELS)
    shutil.copytree(models, PROJECT_MODELS)
    print(f"{len(signs)} signs, {len(sprites)} sprites on {len(pages)} page(s), tiledef slots {total}, "
          f"{nmodels} models; preview {PREVIEW}")
    if args.stage_only:
        print(f"staged in {STAGE}; no mod file touched")
        return 0
    if pz_running():
        raise SystemExit("ProjectZomboid64 is running; staged only, refusing to write into the mod")
    changed = []
    for src in sorted(p for p in STAGE.rglob("*") if p.is_file()):
        dst = MOD / src.relative_to(STAGE)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        changed.append(dst)
    dest_models = MOD / "42" / "media" / "modelpacks" / MODELPACK
    keep = {p.name for p in models.iterdir()}
    for p in dest_models.iterdir():
        if p.name not in keep:
            p.unlink()
            changed.append(p)
    for info in sorted(MOD.rglob("mod.info")):
        if patch_modinfo(info):
            changed.append(info)
    reg = MOD / "42" / "media" / "lua" / "client" / "KnoxMap" / "SpringfieldModels.lua"
    if reg.exists() and register_models(reg):
        changed.append(reg)
    (ROOT / "output" / "mallsigns_deployed.txt").write_text("\n".join(str(p) for p in changed) + "\n", encoding="utf-8")
    print(f"deployed {len(changed)} files into {MOD} (list: output/mallsigns_deployed.txt)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
