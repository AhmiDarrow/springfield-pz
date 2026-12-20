# -*- coding: utf-8 -*-
"""Low-poly Viewpoint models for Springfield's landmark signs and shop posters.

Viewpoint 0.1.7 on Build 42.22.2 takes (east, south, up) in the OBJ.
The importer converts to its internal axes. A second conversion in the
writer lays fixtures on their backs. One unit is one tile.

Each sign model is built from the same boxes the sprite is drawn from
(make_springfield_signs.sign_parts), and carries the same lettered face, so
the 2D and 3D views agree. The crate, shelf, plant, cooler and wall-art
models are gone with their sprites: the map uses vanilla tiles for those.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "knoxmap" / "KnoxMap"))

from knoxbuild.springfield_props import cells, sprite  # noqa: E402
import make_springfield_props as props  # noqa: E402
import make_springfield_signs as signs  # noqa: E402
import sgf_art as art  # noqa: E402

STAGING = Path.home() / "AppData" / "Local" / "Temp" / "sgf_vp_models"
PROJECT_OUT = ROOT / "assets" / "viewpoint"
FONT = Path(r"C:\Windows\Fonts\arialbd.ttf")
SWATCH = 16     # height in pixels of the colour strip under a face texture
TEX_WIDTH = 256
RETIRED = ("crate", "shelf", "plant", "cooler", "wood", "leaf", "mat", "plaque_w", "plaque_n")


class Mesh:
    def __init__(self):
        self.v: list[tuple[float, float, float]] = []
        self.vt: list[tuple[float, float]] = []
        self.faces: list[tuple[tuple[int, int], ...]] = []

    def add_box(self, x0, y0, z0, x1, y1, z1, u0=0.0, v0=0.0, u1=1.0, v1=1.0):
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if z1 < z0:
            z0, z1 = z1, z0
        # The first four vertices form the footprint at z0.
        vs = [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
        ]
        # bottom, top, north(-south), south(+south), west(-x), east(+x)
        quads = [
            (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
            (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5),
        ]
        base = len(self.v)
        self.v.extend(vs)
        uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        for q in quads:
            tbase = len(self.vt)
            self.vt.extend(uvs)
            self.faces.append(tuple((base + vi + 1, tbase + k + 1) for k, vi in enumerate(q)))

    def add_quad(self, verts, uvs) -> None:
        """Keep geometric facets in their original winding order."""
        base = len(self.v)
        tbase = len(self.vt)
        self.v.extend(verts)
        self.vt.extend(uvs)
        self.faces.append(tuple((base + i + 1, tbase + i + 1) for i in range(4)))

    def add_decal(self, verts, uvs) -> None:
        """A picture supplied bottom-left first needs its outward face visible."""
        self.add_quad(verts, uvs)
        self.faces[-1] = self.faces[-1][::-1]

    def tris(self) -> int:
        return sum(len(f) - 2 for f in self.faces)

    def write(self, path: Path, mtl_file: str, mat: str = "m"):
        lines = [f"mtllib {mtl_file}", f"o {path.stem}", f"usemtl {mat}"]
        for x, y, z in self.v:
            lines.append(f"v {x:.4f} {y:.4f} {z:.4f}")
        for u, v in self.vt:
            lines.append(f"vt {u:.4f} {v:.4f}")
        for face in self.faces:
            lines.append("f " + " ".join(f"{vi}/{ti}" for vi, ti in face))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_mtl(path: Path, png: str):
    path.write_text(f"newmtl m\nKd 1 1 1\nmap_Kd {png}\n", encoding="utf-8")


def atlas(face: Image.Image, colours: list) -> tuple[Image.Image, float, list]:
    """The face over a strip of flat colour swatches.

    Returns (image, v of the face's bottom edge, [(u0, v0, u1, v1) per colour]).
    OpenGL vt: v = 0 is the bottom of the image."""
    fw = TEX_WIDTH
    fh = max(8, round(face.height * fw / face.width))
    img = Image.new("RGB", (fw, fh + SWATCH), (24, 18, 14))
    flat = Image.new("RGB", face.size, (24, 18, 14))
    flat.paste(face, mask=face.getchannel("A"))
    img.paste(flat.resize((fw, fh), Image.Resampling.LANCZOS), (0, 0))
    draw = ImageDraw.Draw(img)
    n = max(1, len(colours))
    step = fw / n
    total = fh + SWATCH
    rects = []
    for i, colour in enumerate(colours):
        draw.rectangle((round(i * step), fh, round((i + 1) * step) - 1, total - 1), fill=tuple(colour[:3]))
        # A point well inside the swatch, so filtering never reaches a neighbour.
        u = (i + 0.5) * step / fw
        v = (SWATCH * 0.5) / total
        rects.append((u - 0.002, v - 0.002, u + 0.002, v + 0.002))
    return img, SWATCH / total, rects


def mesh_sign(index: int) -> tuple[Mesh, Image.Image]:
    """Sign `index` as boxes, with the lettered face on both sides of the board."""
    parts = signs.sign_parts(index)
    colours = []
    for part in parts:
        if part["colour"] not in colours:
            colours.append(part["colour"])
    tex, v_face, rects = atlas(signs.sign_face(index), colours)
    mesh = Mesh()
    for part in parts:
        x0, y0, z0, x1, y1, z1 = part["box"]
        mesh.add_box(x0, y0, z0, x1, y1, z1, *rects[colours.index(part["colour"])])
        if not part["face"]:
            continue
        i = part["inset"]
        eps = 0.004
        uv = ((0.0, v_face), (1.0, v_face), (1.0, 1.0), (0.0, 1.0))
        # South side, read from the south: west end on the left.
        mesh.add_decal([(x0 + i, y1 + eps, z0 + i), (x1 - i, y1 + eps, z0 + i),
                       (x1 - i, y1 + eps, z1 - i), (x0 + i, y1 + eps, z1 - i)], uv)
        # North side, read from the north: east end on the left.
        mesh.add_decal([(x1 - i, y0 - eps, z0 + i), (x0 + i, y0 - eps, z0 + i),
                       (x0 + i, y0 - eps, z1 - i), (x1 - i, y0 - eps, z1 - i)], uv)
    return mesh, tex


def mesh_poster(role: str, facing: str) -> tuple[Mesh, Image.Image]:
    """A framed poster on the west (W) or north (N) wall, picture into the room."""
    tex, v_face, rects = atlas(props.plaque_face(role), [props.POSTER_FRAME])
    half, depth = props.POSTER_HALF, props.POSTER_DEPTH
    z0, z1 = props.POSTER_Z
    mesh = Mesh()
    uv = ((0.0, v_face), (1.0, v_face), (1.0, 1.0), (0.0, 1.0))
    i, eps = 0.02, 0.004
    if facing == "W":
        x0, x1 = -0.5, -0.5 + depth
        mesh.add_box(x0, -half, z0, x1, half, z1, *rects[0])
        # Seen from the east: the south end is on the left.
        mesh.add_decal([(x1 + eps, half - i, z0 + i), (x1 + eps, -half + i, z0 + i),
                       (x1 + eps, -half + i, z1 - i), (x1 + eps, half - i, z1 - i)], uv)
    else:
        y0, y1 = -0.5, -0.5 + depth
        mesh.add_box(-half, y0, z0, half, y1, z1, *rects[0])
        # Seen from the south: the west end is on the left.
        mesh.add_decal([(-half + i, y1 + eps, z0 + i), (half - i, y1 + eps, z0 + i),
                       (half - i, y1 + eps, z1 - i), (-half + i, y1 + eps, z1 - i)], uv)
    return mesh, tex


def save_png(im: Image.Image, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


def build_props(folder: Path) -> list[tuple[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    counts = []
    lines = ["id=springfield_props", "name=Springfield shop posters"]
    binds = []
    for index, role, facing in cells():
        if role not in props.POSTERS:
            continue
        model = f"plaque_{index}"
        mesh, tex = mesh_poster(role, facing)
        save_png(tex, folder / f"{model}.png")
        write_mtl(folder / f"{model}.mtl", f"{model}.png")
        mesh.write(folder / f"{model}.obj", f"{model}.mtl")
        counts.append((model, mesh.tris()))
        lines.append(f"model.{model}={model}.obj")
        binds.append(f"bind.{sprite(index)}={model},0,0,0,0,1")
    (folder / "pack.properties").write_text("\n".join(lines + binds) + "\n", encoding="utf-8")
    return counts


def build_signs(folder: Path) -> list[tuple[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    counts = []
    lines = ["id=springfield_signs", "name=Springfield landmark signs"]
    for i in range(len(signs.PLACES)):
        mesh, tex = mesh_sign(i)
        save_png(tex, folder / f"sign_{i}.png")
        write_mtl(folder / f"sign_{i}.mtl", f"sign_{i}.png")
        mesh.write(folder / f"sign_{i}.obj", f"sign_{i}.mtl")
        counts.append((f"sign_{i}", mesh.tris()))
        lines.append(f"model.sign_{i}=sign_{i}.obj")
    for i in range(len(signs.PLACES)):
        lines.append(f"bind.signs_sgf_01_{i}=sign_{i},0,0,0,0,1")
    (folder / "pack.properties").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return counts


def contact_sheet(dest: Path) -> Path:
    """Every sprite as the game draws it, labelled, on a neutral ground."""
    tiles = []
    for index, role, facing in cells():
        if role in props.POSTERS:
            tiles.append((f"{role[7:]} {facing}", props.draw_poster(role, facing), (168, 160, 144)))
    for i in range(len(signs.PLACES)):
        label = signs.PLACES[i][6] or " ".join(signs.PLACES[i][1])
        tiles.append((f"{i} {label}", signs.draw_sign(i), (84, 96, 78)))
    cols = 8
    cw, ch = art.CELL[0] + 24, art.CELL[1] + 22
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw, rows * ch), (36, 36, 40))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(FONT), 11) if FONT.exists() else ImageFont.load_default()
    for n, (label, im, ground) in enumerate(tiles):
        x, y = (n % cols) * cw, (n // cols) * ch
        back = Image.new("RGBA", art.CELL, ground + (255,))
        back.alpha_composite(im)
        sheet.paste(back.convert("RGB"), (x + 12, y + 2))
        draw.text((x + 12, y + art.CELL[1] + 5), label[:24], font=font, fill=(230, 230, 230))
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return dest


def clear_retired(folder: Path) -> int:
    """Remove model files of sprites that no longer exist, and old backups."""
    keep = {f"plaque_{index}" for index, role, _f in cells() if role in props.POSTERS}
    removed = 0
    for path in list(folder.glob("*")):
        stem = path.name.split(".")[0]
        retired = stem in RETIRED or (stem.startswith("plaque_") and stem not in keep)
        if retired or path.name.endswith(".bak-legends"):
            path.unlink()
            removed += 1
    return removed


def install(staging_props: Path, staging_signs: Path):
    MOD = Path(props.MOD)   # SPRINGFIELD_MOD, guarded (tools/lots_target.py)
    dest_p = MOD / "42" / "media" / "modelpacks" / "springfield_props"
    dest_s = MOD / "42" / "media" / "modelpacks" / "springfield_signs"
    for d, src in ((dest_p, staging_props), (dest_s, staging_signs)):
        d.mkdir(parents=True, exist_ok=True)
        removed = clear_retired(d)
        for path in src.iterdir():
            shutil.copy2(path, d / path.name)
        print(f"installed {src} -> {d} ({removed} retired files removed)")


def main() -> int:
    props_dir = STAGING / "springfield_props"
    signs_dir = STAGING / "springfield_signs"
    for folder in (props_dir, signs_dir):
        if folder.exists():
            shutil.rmtree(folder)
    pc = build_props(props_dir)
    sc = build_signs(signs_dir)
    for name, n in pc + sc:
        if n > 800:
            raise SystemExit(f"{name} over 800 tris")
    print(f"posters {len(pc)} models, {max(n for _m, n in pc)} tris at most")
    print(f"signs {len(sc)} models, {max(n for _m, n in sc)} tris at most")
    sheet = contact_sheet(STAGING / "springfield_props_contact.png")
    for name, src in (("springfield_props", props_dir), ("springfield_signs", signs_dir)):
        dest = PROJECT_OUT / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
    shutil.copy2(sheet, PROJECT_OUT / sheet.name)
    size = sum(p.stat().st_size for p in props_dir.iterdir()) + sum(p.stat().st_size for p in signs_dir.iterdir())
    print(f"pack bytes {size}; contact sheet {PROJECT_OUT / sheet.name}")
    install(props_dir, signs_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
