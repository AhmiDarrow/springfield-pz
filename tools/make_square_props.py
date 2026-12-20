"""Park Central Square and landmark fixtures, as one PZ pack with Viewpoint models.

Vanilla has no fountain, no open pavilion, no abstract steel sculpture and no
roadside history marker, so these are drawn here, in the game's isometric
view with the same painter as the landmark signs (tools/sgf_art.py), and get
a matching 3D model for Project Viewpoint built from the same boxes:

  ledges     Halprin's fountain: stepped limestone blocks with the horizontal
             rib finish, water lying on the top and spilling down the front
  pavilion   the northwest sun shelter: dark posts and a flat concrete roof
  sculpture  the abstract weathered-steel piece in the southwest corner
  marker     the Battle of Springfield plaque on its post, by the fountain
  flags      three poles on the south edge: the U.S. flag on the tallest with
             the gold eagle, Missouri, and a bare third pole

The sheet is square_sgf_01 in its own pack and tile definition
(SpringfieldSquare, tiledef 5924), so the other Springfield sheets keep their
sprite numbers. tools/build_square.py places the original sprites in the lots.
SpringfieldDisplays.lua places fixtures 16..31 on matching landmark floors. city_landmarks.py places the city and mall pieces.

    python tools/make_square_props.py               draw, pack, write models, deploy into the mod
    python tools/make_square_props.py --stage-only  build into output/square_stage, touch no mod file
"""

from __future__ import annotations

import argparse
import shutil
import struct
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import city_fixtures as city
import district_art
import landmark_fixtures as fixtures
import make_mall_signs as ms
import mall_merch as retail
import sgf_art as art
import visitor_art

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "output" / "square_stage"
PREVIEW = ROOT / "output" / "park_central_square_props.png"
PROJECT_MODELS = ROOT / "assets" / "viewpoint" / "springfield_square"
SHEET = "square_sgf_01"
PACK_NAME = "SpringfieldSquare"
TILE_ID = 5924
MODELPACK = "springfield_square"
COLS = 8

LIMESTONE = (196, 186, 160)
WATER = (120, 170, 205)
SPILL = (176, 214, 236)
BRONZE = (52, 48, 44)
ROOF = (168, 166, 158)
CORTEN = (96, 62, 42)
POST = (64, 66, 60)
WHITE = (232, 232, 228)
GOLD = (206, 168, 64)
PLAQUE = (44, 64, 52)

# name -> (sprite number, label, tile properties)
SPRITES = {
    "ledge_high": (0, "Fountain", [("solidtrans", "")]),
    "ledge_mid": (1, "Fountain", [("solidtrans", "")]),
    "ledge_low": (2, "Fountain", [("solidtrans", "")]),
    "ledge_step": (3, "Fountain", [("solidtrans", "")]),
    "pav_post": (4, "Pavilion", []),
    "pav_roof": (5, "Pavilion", [("alwaysDraw", "")]),
    "sculpture": (6, "Sculpture", [("solid", "")]),
    "marker": (7, "Historical Marker", [("solidtrans", "")]),
    "flag_us": (8, "Flagpole", [("solidtrans", "")]),
    "flag_mo": (9, "Flagpole", [("solidtrans", "")]),
    "flag_bare": (10, "Flagpole", [("solidtrans", "")]),
}


FIXTURES = {
    **fixtures.LABELS,
    **city.LABELS,
    **retail.LABELS,
    **district_art.LABELS,
    **visitor_art.LABELS,
}
for fixture, (slot, label) in FIXTURES.items():
    SPRITES[fixture] = (
        slot,
        label,
        []
        if fixture in retail.PASSABLE
        or fixture in district_art.PASSABLE
        or fixture in visitor_art.PASSABLE
        else [("solidtrans", "")],
    )


def designer(key):
    return next(
        mod
        for mod in (fixtures, city, retail, district_art, visitor_art)
        if key in mod.LABELS
    )


def name(key: str) -> str:
    return f"{SHEET}_{SPRITES[key][0]}"


# ---------------------------------------------------------------- faces


def ribbed(size, base, seed: int) -> Image.Image:
    """Halprin's board-formed concrete: horizontal ribs, a little weathered."""
    img = art.panel(size, base, seed, grime=0.6).convert("RGBA")
    d = ImageDraw.Draw(img)
    step = max(4, size[1] // 9)
    for y in range(step // 2, size[1], step):
        d.line(
            [(0, y), (size[0], y)],
            fill=art.shade(base, 0.82) + (255,),
            width=max(1, step // 4),
        )
    return img


def us_flag(size) -> Image.Image:
    w, h = size
    img = Image.new("RGBA", size, (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    for i in range(13):
        if i % 2 == 0:
            d.rectangle(
                [0, round(i * h / 13), w, round((i + 1) * h / 13) - 1],
                fill=(178, 34, 52, 255),
            )
    d.rectangle([0, 0, round(w * 0.4), round(h * 7 / 13) - 1], fill=(60, 59, 110, 255))
    for r in range(5):
        for c in range(6):
            x, y = (c + 0.5) * w * 0.4 / 6, (r + 0.5) * h * 7 / 13 / 5
            d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(255, 255, 255, 255))
    return img


def mo_flag(size) -> Image.Image:
    w, h = size
    img = Image.new("RGBA", size, (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, h // 3], fill=(191, 10, 48, 255))
    d.rectangle([0, 2 * h // 3, w, h], fill=(0, 40, 104, 255))
    cx, cy, r = w / 2, h / 2, h * 0.2
    d.ellipse([cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2], fill=(0, 40, 104, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(222, 190, 90, 255))
    return img


def plaque_face(size) -> Image.Image:
    img = art.panel(size, PLAQUE, 61, grime=0.5).convert("RGBA")
    w, h = size
    art.text_block(
        img,
        ["BATTLE OF", "SPRINGFIELD"],
        "serif",
        (int(w * 0.08), int(h * 0.10), int(w * 0.92), int(h * 0.62)),
        (226, 214, 170),
    )
    art.text_block(
        img,
        ["CIVIL WAR HISTORIC SITE"],
        "sans",
        (int(w * 0.10), int(h * 0.70), int(w * 0.90), int(h * 0.86)),
        (200, 190, 150),
    )
    return img


# ---------------------------------------------------------------- geometry


def parts(key: str) -> list[dict]:
    """Boxes of one sprite, in tile units (x east, y south, z up, origin the
    tile centre), back to front. A box may carry one face picture."""
    out = []

    def box(x0, y0, z0, x1, y1, z1, colour, face=None, side="south"):
        out.append(
            {
                "box": (x0, y0, z0, x1, y1, z1),
                "colour": colour,
                "face": face,
                "side": side,
            }
        )

    if key in FIXTURES:
        designer(key).fixture(key, box)
        return out
    if key.startswith("ledge"):
        if key == "ledge_step":
            tiers = [(-0.5, 0.0, 0.62), (0.0, 0.5, 0.32)]
        else:
            h = {"ledge_high": 0.92, "ledge_mid": 0.6, "ledge_low": 0.3}[key]
            tiers = [(-0.5, 0.5, h)]
        for y0, y1, h in tiers:
            box(-0.5, y0, 0.0, 0.5, y1, h, LIMESTONE, face="ribs")
            box(-0.46, y0 + 0.04, h, 0.46, y1 - 0.02, h + 0.015, WATER)
            box(-0.30, y1, 0.04, 0.30, y1 + 0.03, h, SPILL)
    elif key == "pav_post":
        box(-0.06, -0.06, 0.0, 0.06, 0.06, 2.40, BRONZE)
        box(-0.5, -0.5, 2.40, 0.5, 0.5, 2.54, ROOF)
    elif key == "pav_roof":
        box(-0.5, -0.5, 2.40, 0.5, 0.5, 2.54, ROOF)
    elif key == "sculpture":
        box(-0.36, -0.34, 0.0, 0.34, 0.30, 0.10, art.STONE)
        box(-0.28, -0.20, 0.10, -0.20, 0.24, 1.55, CORTEN)
        box(-0.20, -0.04, 0.70, 0.30, 0.04, 1.90, CORTEN)
        box(0.06, -0.26, 0.10, 0.14, 0.18, 1.20, CORTEN)
        box(-0.24, 0.10, 1.30, 0.18, 0.18, 1.48, CORTEN)
    elif key == "marker":
        box(-0.05, -0.05, 0.0, 0.05, 0.05, 0.62, POST)
        box(-0.34, -0.02, 0.58, 0.34, 0.06, 1.10, PLAQUE, face="plaque")
    elif key.startswith("flag"):
        top = {"flag_us": 2.78, "flag_mo": 2.55, "flag_bare": 2.55}[key]
        box(-0.10, -0.10, 0.0, 0.10, 0.10, 0.08, art.STONE)
        box(-0.025, -0.025, 0.08, 0.025, 0.025, top, WHITE)
        box(-0.05, -0.05, top, 0.05, 0.05, top + 0.08, GOLD)
        if key != "flag_bare":
            box(0.03, -0.01, top - 0.50, 0.72, 0.01, top - 0.08, WHITE, face=key)
    return out


def faces_for(key: str) -> dict[str, Image.Image]:
    if key in FIXTURES:
        img = designer(key).face(key)
        return {key: img} if img else {}
    if key.startswith("ledge"):
        return {"ribs": ribbed(art.face_pixels(1.0, 0.92), LIMESTONE, 11)}
    if key == "marker":
        return {"plaque": plaque_face(art.face_pixels(0.68, 0.52))}
    if key == "flag_us":
        return {key: us_flag(art.face_pixels(0.69, 0.42))}
    if key == "flag_mo":
        return {key: mo_flag(art.face_pixels(0.69, 0.42))}
    return {}


def draw(key: str) -> Image.Image:
    # Structural ceiling members cut away with the roof in isometric mode.
    # Their 3D bindings still render inside Viewpoint. Pendants remain visible.
    if key in {"timberbeam", "railbeam", "roofpipe", "oldvent"}:
        return Image.new("RGBA", art.CELL)
    cell = art.Cell()
    faces = faces_for(key)
    # Roof slabs last: the post under a roof must not draw over it.
    pieces = parts(key)
    if key in retail.LABELS and key.endswith("_isle"):
        # Draw the two rear edges before the stocked cabinet occludes them.
        pieces.sort(key=lambda p: p["box"][3] >= 0 and p["box"][4] >= 0)
    if key not in FIXTURES:
        pieces.sort(
            key=lambda q: (q["box"][2] >= 2.4, q["box"][0] + q["box"][1], q["box"][2])
        )
    for part in pieces:
        face = faces.get(part["face"]) if part["face"] else None
        if face is not None and part["face"] == "ribs":
            _x0, _y0, z0, _x1, _y1, z1 = part["box"]
            crop = face.crop(
                (0, 0, face.width, max(1, round(face.height * (z1 - z0) / 0.92)))
            )
            cell.box(*part["box"], part["colour"], south=crop, east=crop)
        elif face is not None:
            cell.box(
                *part["box"],
                part["colour"],
                south=face if part["side"] != "east" else None,
                east=face if part["side"] in ("all", "east") else None,
            )
        else:
            cell.box(*part["box"], part["colour"])
    return cell.finish(SPRITES[key][0] * 13)


# ---------------------------------------------------------------- tiles, models


def write_tiles(path: Path) -> int:
    props = {}
    for key, (i, label, extra) in SPRITES.items():
        group, material = (
            ("Springfield", "Wood") if key in FIXTURES else ("Park Central", "Stone")
        )
        props[i] = [
            ("CustomName", label),
            ("GroupName", group),
            ("Material", material),
        ] + extra
    count = max(props) + 1
    rows = (count + COLS - 1) // COLS
    total = COLS * rows
    buf = BytesIO()
    buf.write(b"tdef")
    buf.write(struct.pack("<ii", 1, 1))
    buf.write(SHEET.encode("utf-8") + b"\n")
    buf.write((SHEET + ".png").encode("utf-8") + b"\n")
    buf.write(struct.pack("<iiii", COLS, rows, 1, total))
    for i in range(total):
        ps = props.get(i, [])
        buf.write(struct.pack("<i", len(ps)))
        for k, v in ps:
            buf.write(k.encode("utf-8") + b"\n")
            buf.write(v.encode("utf-8") + b"\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())
    text = [
        "version = 1",
        "tileset",
        "{",
        f"    file = {SHEET}",
        f"    size = {COLS},{rows}",
        "    id = 1",
    ]
    for i in sorted(props):
        text += [
            f"    // {SHEET}_{i}",
            "    tile",
            "    {",
            f"        xy = {i % COLS},{i // COLS}",
        ]
        text += [f"        {k} = {v}" for k, v in props[i]]
        text.append("    }")
    text.append("}")
    path.with_suffix(".tiles.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return total


def write_models(folder: Path) -> int:
    import springfield_viewpoint_models as vpm

    folder.mkdir(parents=True, exist_ok=True)
    lines = [f"id={MODELPACK}", "name=Park Central Square"]
    binds = []
    for key in SPRITES:
        ps = parts(key)
        faces = faces_for(key)
        colours = sorted({p["colour"] for p in ps})
        face = (
            next(iter(faces.values()))
            if faces
            else Image.new("RGBA", (16, 16), (0, 0, 0, 255))
        )
        tex, v_face, rects = vpm.atlas(face, colours)
        stem = f"square_{key}"
        vpm.save_png(tex, folder / f"{stem}.png")
        vpm.write_mtl(folder / f"{stem}.mtl", f"{stem}.png")
        mesh = vpm.Mesh()
        for p in ps:
            x0, y0, z0, x1, y1, z1 = p["box"]
            mesh.add_box(x0, y0, z0, x1, y1, z1, *rects[colours.index(p["colour"])])
            if p["face"] and p["face"] in faces:
                eps = 0.004
                uv = ((0.0, v_face), (1.0, v_face), (1.0, 1.0), (0.0, 1.0))
                if p["side"] != "east":
                    mesh.add_decal(
                        [
                            (x0, y1 + eps, z0),
                            (x1, y1 + eps, z0),
                            (x1, y1 + eps, z1),
                            (x0, y1 + eps, z1),
                        ],
                        uv,
                    )
                if p["side"] in ("all", "east"):
                    mesh.add_decal(
                        [
                            (x1 + eps, y1, z0),
                            (x1 + eps, y0, z0),
                            (x1 + eps, y0, z1),
                            (x1 + eps, y1, z1),
                        ],
                        uv,
                    )
                if p["side"] == "all":
                    mesh.add_decal(
                        [
                            (x0 - eps, y0, z0),
                            (x0 - eps, y1, z0),
                            (x0 - eps, y1, z1),
                            (x0 - eps, y0, z1),
                        ],
                        uv,
                    )
                    mesh.add_decal(
                        [
                            (x1, y0 - eps, z0),
                            (x0, y0 - eps, z0),
                            (x0, y0 - eps, z1),
                            (x1, y0 - eps, z1),
                        ],
                        uv,
                    )
                elif p["face"] in ("flag_us", "flag_mo", "plaque"):
                    back = ((1.0, v_face), (0.0, v_face), (0.0, 1.0), (1.0, 1.0))
                    mesh.add_decal(
                        [
                            (x1, y0 - eps, z0),
                            (x0, y0 - eps, z0),
                            (x0, y0 - eps, z1),
                            (x1, y0 - eps, z1),
                        ],
                        back,
                    )
        mesh.write(folder / f"{stem}.obj", f"{stem}.mtl")
        lines.append(f"model.{stem}={stem}.obj")
        binds.append(f"bind.{name(key)}={stem},0,0,0,0,1")
    (folder / "pack.properties").write_text(
        "\n".join(lines + binds) + "\n", encoding="utf-8"
    )
    return len(binds)


def preview(sprites: dict, path: Path) -> None:
    keys = list(SPRITES)
    sheet = Image.new(
        "RGB", (len(keys) * art.CELL[0], art.CELL[1] + 18), (150, 148, 140)
    )
    d = ImageDraw.Draw(sheet)
    for i, key in enumerate(keys):
        sheet.paste(sprites[name(key)], (i * art.CELL[0], 0), sprites[name(key)])
        d.text((i * art.CELL[0] + 4, art.CELL[1] + 2), key, fill=(20, 20, 20))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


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
    line = f'pcall(Viewpoint.ModelPacks.register, "SpringfieldMO", "media/modelpacks/{MODELPACK}/pack.properties")'
    text = path.read_text(encoding="utf-8")
    if line in text:
        return False
    path.write_text(text.rstrip("\n") + "\n" + line + "\n", encoding="utf-8")
    return True


def build_pack(target: Path):
    """Write the pack, tile definitions and Viewpoint bindings together."""
    sprites = {name(k): draw(k) for k in SPRITES}
    pages = ms.pack_pages(sprites)
    pack = target / "common" / "media" / "texturepacks" / f"{PACK_NAME}.pack"
    tiles = target / "common" / "media" / f"{PACK_NAME}.tiles"
    models = target / "42" / "media" / "modelpacks" / MODELPACK
    ms.write_pack(pages, pack, SHEET)
    total = write_tiles(tiles)
    nmodels = write_models(models)
    if set(ms.read_pack(pack)) != set(sprites):
        raise SystemExit("pack does not hold exactly the drawn sprites")
    return sprites, len(pages), total, nmodels


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--stage-only", action="store_true", help="build into output/square_stage only"
    )
    args = ap.parse_args(argv)
    # The mod folder (SPRINGFIELD_MOD, tools/lots_target.py); refused before any work.
    MOD = None if args.stage_only else ms.lots_target.mod_dir()
    if STAGE.exists():
        shutil.rmtree(STAGE)
    sprites, page_count, total, nmodels = build_pack(STAGE)
    models = STAGE / "42" / "media" / "modelpacks" / MODELPACK
    preview(sprites, PREVIEW)
    if PROJECT_MODELS.exists():
        shutil.rmtree(PROJECT_MODELS)
    shutil.copytree(models, PROJECT_MODELS)
    print(
        f"{len(sprites)} sprites on {page_count} page(s), tiledef slots {total}, {nmodels} models; preview {PREVIEW}"
    )
    if args.stage_only:
        print(f"staged in {STAGE}; no mod file touched")
        return 0
    if ms.pz_running():
        raise SystemExit(
            "ProjectZomboid64 is running; staged only, refusing to write into the mod"
        )
    changed = []
    for src in sorted(q for q in STAGE.rglob("*") if q.is_file()):
        dst = MOD / src.relative_to(STAGE)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        changed.append(dst)
    for info in sorted(MOD.rglob("mod.info")):
        if patch_modinfo(info):
            changed.append(info)
    reg = MOD / "42" / "media" / "lua" / "client" / "KnoxMap" / "SpringfieldModels.lua"
    if reg.exists() and register_models(reg):
        changed.append(reg)
    print(f"deployed {len(changed)} files into {MOD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
