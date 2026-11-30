"""Draw police, hospital, and fire marks on the new-game map picture.

The spawn picker shows spawnSelectImagePyramid.zip, built from the plain
preview. This paints one mark per station or hospital campus on a copy of
that picture and repacks the pyramid. Clinics, pharmacies, and schools stay
off it. The KnoxMap preview file is not changed.

Metro map (tools/metro_region.json): the preview is the one region, the city
and the towns around it in one continuous picture (no inset town squares).
Each town also gets a mark and its name at its real centre on the map
(metro_remap.town_centres), and the pyramid's bounds are live tiles
(region_world x0, y0 plus the project size), as place_metro.py writes them and
KnoxMapSpawnSelectFix.lua frames them.

    python spawn_map_icons.py                      (SPRINGFIELD_LOTS; required on the metro map)
    python spawn_map_icons.py --mod-root <mod folder>
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import zipfile
from pathlib import Path

import sys

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# The KnoxMap project the lots came from: SpringfieldMetro (the one region) or SpringfieldMO.
PROJECT = lots_target.knox_project()
PREVIEW = PROJECT / f"{PROJECT.name}_preview.png"
MAX_PX = 4096
# KnoxMap's tools/small_preview.py: the preview reduced a strip at a time and
# cached beside it (shared with make_map_mod.write_spawn_pyramid, which
# place_metro runs), so the 1.6 G-pixel metro preview is never decoded whole.
SMALL_PREVIEW = ROOT / "tools" / "knoxmap" / "KnoxMap" / "tools" / "small_preview.py"


def load_preview(preview: Path, max_px: int = MAX_PX):
    """(RGB picture at most max_px across, (width, height) of the preview)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("knoxmap_small_preview", SMALL_PREVIEW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.small_preview(str(preview), max_px)
TILE = 256
FONT = Path(r"C:\Windows\Fonts\arialbd.ttf")

# Campus parts within this many tiles share one mark.
HOSPITAL_GAP = 700
FIRE_GAP = 280
POLICE_GAP = 200


def _load_rows() -> list[dict]:
    path = PROJECT / f"{PROJECT.name}_placements.csv"
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _num(row: dict, key: str) -> float:
    return float(row.get(key) or 0)


def _pin(row: dict) -> tuple[float, float, float]:
    x = _num(row, "tile_x") + _num(row, "width") / 2
    y = _num(row, "tile_y") + _num(row, "height") / 2
    area = max(1.0, _num(row, "width") * _num(row, "height"))
    return x, y, area


def _hospital(name: str, area: float) -> bool:
    """A hospital campus, not a pharmacy, a vet, or a therapy office."""
    n = name.lower()
    if any(bad in n for bad in ("pharmacy", "dental", "dentist", "veterinar",
                                "walgreens", "cvs", "drug", "orthodont",
                                "pet ", "therapy", "animal", "spay")):
        return False
    # Cox, Mercy, and Ozarks are whole blocks. A 10-tile pet clinic is not.
    if area < 2000:
        return False
    return ("hospital" in n) or ("medical center" in n)


def _cluster(pins: list[tuple[float, float, float]], gap: float) -> list[tuple[float, float]]:
    """One point per group. The largest footprint in a group keeps the spot."""
    ordered = sorted(pins, key=lambda p: -p[2])
    kept: list[tuple[float, float]] = []
    for x, y, _area in ordered:
        if any(math.hypot(x - kx, y - ky) < gap for kx, ky in kept):
            continue
        kept.append((x, y))
    return kept


def collect() -> dict[str, list[tuple[float, float]]]:
    rows = _load_rows()
    police, fire, hospital = [], [], []
    for row in rows:
        kind = (row.get("kind") or "").strip()
        name = row.get("name") or ""
        if kind == "police":
            police.append(_pin(row))
        elif kind == "fire":
            fire.append(_pin(row))
        elif kind == "medical":
            pin = _pin(row)
            if _hospital(name, pin[2]):
                hospital.append(pin)
    out = {
        "police": _cluster(police, POLICE_GAP),
        "fire": _cluster(fire, FIRE_GAP),
        "hospital": _cluster(hospital, HOSPITAL_GAP),
    }
    for key, pts in out.items():
        print(f"{key} {len(pts)}")
        for x, y in pts:
            print(f"  {x:.0f},{y:.0f}")
    return out


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size)


def _star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill) -> None:
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r * 0.42
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def _cross(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill) -> None:
    arm = r * 0.34
    reach = r * 0.78
    draw.rectangle((cx - arm, cy - reach, cx + arm, cy + reach), fill=fill)
    draw.rectangle((cx - reach, cy - arm, cx + reach, cy + arm), fill=fill)


def _flame(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill) -> None:
    top = cy - r * 0.85
    bot = cy + r * 0.75
    draw.polygon([
        (cx, top),
        (cx + r * 0.62, cy + r * 0.05),
        (cx + r * 0.38, cy + r * 0.15),
        (cx + r * 0.55, bot),
        (cx, cy + r * 0.35),
        (cx - r * 0.55, bot),
        (cx - r * 0.38, cy + r * 0.15),
        (cx - r * 0.62, cy + r * 0.05),
    ], fill=fill)


def _badge(draw: ImageDraw.ImageDraw, cx: int, cy: int, kind: str, radius: int) -> None:
    styles = {
        "police": ((18, 52, 122), (255, 214, 64), "star"),
        "hospital": ((176, 28, 36), (255, 255, 255), "cross"),
        "fire": ((196, 78, 18), (255, 236, 170), "flame"),
    }
    disc, mark, shape = styles[kind]
    draw.ellipse((cx - radius - 3, cy - radius - 3, cx + radius + 3, cy + radius + 3),
                 fill=(16, 16, 16))
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(255, 255, 255))
    inner = radius - 4
    draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=disc)
    if shape == "star":
        _star(draw, cx, cy + 1, inner * 0.62, mark)
    elif shape == "cross":
        _cross(draw, cx, cy, inner * 0.72, mark)
    else:
        _flame(draw, cx, cy, inner * 0.62, mark)


def _town(draw: ImageDraw.ImageDraw, x: int, y: int, name: str, font) -> None:
    """A town mark: white disc, dark ring and centre, the name beside it."""
    r = 11
    draw.ellipse((x - r - 3, y - r - 3, x + r + 3, y + r + 3), fill=(16, 16, 16))
    draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255))
    draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(16, 16, 16))
    draw.text((x + r + 8, y), name, font=font, fill=(255, 250, 236), anchor="lm",
              stroke_width=4, stroke_fill=(16, 16, 16))


def town_marks(origin: tuple[int, int]) -> list[tuple[str, float, float]]:
    """(title, project x, project y) of each town centre on the metro map; [] on the old map."""
    if not lots_target.is_metro():
        return []
    import metro_remap
    ox, oy = origin
    out = []
    for _key, title, wx, wy in metro_remap.town_centres():
        out.append((title, wx + 0.5 - ox, wy + 0.5 - oy))
    print(f"towns {len(out)}")
    for title, x, y in out:
        print(f"  {title} {x + ox:.0f},{y + oy:.0f}")
    return out


def _legend(draw: ImageDraw.ImageDraw, w: int, h: int) -> None:
    panel = (28, h - 250, 430, h - 28)
    draw.rounded_rectangle(panel, radius=14, fill=(18, 22, 20, 230))
    draw.rounded_rectangle(panel, radius=14, outline=(236, 228, 206), width=3)
    font = _font(36)
    small = _font(26)
    draw.text((52, h - 232), "SPRINGFIELD", font=font, fill=(245, 236, 214))
    rows = (("police", "Police"), ("hospital", "Hospital"), ("fire", "Fire station"))
    y = h - 176
    for kind, label in rows:
        _badge(draw, 78, y + 16, kind, 16)
        draw.text((108, y), label, font=small, fill=(245, 236, 214))
        y += 48


def _nudge(spots: list[tuple[int, int]], x: int, y: int, gap: int) -> tuple[int, int]:
    if all(math.hypot(x - sx, y - sy) >= gap for sx, sy in spots):
        return x, y
    for ring in range(1, 8):
        for step in range(8):
            ang = step * math.pi / 4
            nx = int(x + math.cos(ang) * gap * ring)
            ny = int(y + math.sin(ang) * gap * ring)
            if all(math.hypot(nx - sx, ny - sy) >= gap for sx, sy in spots):
                return nx, ny
    return x, y


def paint(image: Image.Image, marks: dict[str, list[tuple[float, float]]],
          world_w: int, world_h: int,
          towns: list[tuple[str, float, float]] | None = None) -> Image.Image:
    image = ImageEnhance.Contrast(image).enhance(1.06)
    image = ImageEnhance.Color(image).enhance(1.08)
    scale_x = image.width / world_w
    scale_y = image.height / world_h
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    placed: list[tuple[int, int]] = []
    radius = 22
    # Town marks keep their real spot: the dot and the whole name are reserved
    # first, the badges nudge around them, and the towns are drawn last, on top.
    town_font = _font(30)
    town_spots = []
    for name, wx, wy in towns or ():
        x = min(max(16, int(wx * scale_x)), image.width - 16)
        y = min(max(16, int(wy * scale_y)), image.height - 16)
        town_spots.append((name, x, y))
        width = int(draw.textlength(name, font=town_font)) + 19
        for dx in range(0, width + 1, 24):
            placed.append((x + dx, y))
    # Hospitals first, then fire, police on top.
    for kind in ("hospital", "fire", "police"):
        for wx, wy in marks[kind]:
            x = int(wx * scale_x)
            y = int(wy * scale_y)
            x, y = _nudge(placed, x, y, radius * 2 + 6)
            x = min(max(radius + 4, x), image.width - radius - 4)
            y = min(max(radius + 4, y), image.height - radius - 4)
            _badge(draw, x, y, kind, radius)
            placed.append((x, y))
    for name, x, y in town_spots:
        _town(draw, x, y, name, town_font)
    _legend(draw, image.width, image.height)
    base = image.convert("RGBA")
    out = Image.alpha_composite(base, overlay).convert("RGB")
    return out


def write_pyramid(image: Image.Image, world_w: int, world_h: int, dest: Path,
                  origin: tuple[int, int] = (0, 0)) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ox, oy = origin
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as z:
        z.writestr("pyramid.txt", "VERSION=1\n"
                   f"bounds={ox} {oy} {ox + world_w} {oy + world_h}\n"
                   f"imageSize={image.width} {image.height}\n"
                   "minFilter=linear\nmagFilter=linear\n"
                   "clampS=clamp_to_edge\nclampT=clamp_to_edge\n")
        level = 0
        frame = image
        while True:
            cols = -(-frame.width // TILE)
            rows = -(-frame.height // TILE)
            z.writestr(f"{level}/", b"")
            for cx in range(cols):
                for cy in range(rows):
                    tile = Image.new("RGB", (TILE, TILE), (0, 0, 0))
                    tile.paste(frame.crop((cx * TILE, cy * TILE,
                                           min(frame.width, (cx + 1) * TILE),
                                           min(frame.height, (cy + 1) * TILE))))
                    raw = io.BytesIO()
                    tile.save(raw, format="PNG")
                    z.writestr(f"{level}/tile{cx}x{cy}.png", raw.getvalue())
            if cols <= 3 and rows <= 3:
                break
            frame = frame.resize((max(1, -(-frame.width // 2)),
                                  max(1, -(-frame.height // 2))), Image.LANCZOS)
            level += 1
    print(f"wrote {dest} ({dest.stat().st_size} bytes, levels through {level})")


def _project_tiles(px_w: int, px_h: int) -> tuple[int, int]:
    """Width and height in tiles of the KnoxMap project, from its _info.json."""
    info = PROJECT / f"{PROJECT.name}_info.json"
    try:
        data = json.loads(info.read_text(encoding="utf-8"))
        return int(data["width_tiles"]), int(data["height_tiles"])
    except (OSError, KeyError, ValueError):
        return px_w, px_h


def _map_dir(mod_root: Path) -> Path:
    maps = mod_root / "common" / "media" / "maps"
    hits = [p for p in maps.iterdir() if p.is_dir() and p.name.startswith("Springfield")]
    if not hits:
        raise SystemExit(f"no Springfield map folder under {maps}")
    # Prefer the titled folder.
    for p in hits:
        if p.name == "Springfield, Missouri":
            return p
    return hits[0]


def target(mod_root: Path | None = None) -> Path:
    """The map folder the pyramid goes into: --mod-root's map, else SPRINGFIELD_LOTS.
    Both through tools/lots_target.py (metro map: required, game folders and the
    main checkout refused)."""
    if mod_root:
        return _map_dir(lots_target.guard(mod_root, "mod folder"))
    return lots_target.lots_dir()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mod-root", type=Path, default=None,
                    help="mod folder whose common/media/maps/Springfield* gets the pyramid "
                         "(default: SPRINGFIELD_LOTS)")
    args = ap.parse_args(argv)
    map_dir = target(args.mod_root)
    if not PREVIEW.exists():
        raise SystemExit(f"missing preview {PREVIEW}")
    if not FONT.exists():
        raise SystemExit(f"missing font {FONT}")
    marks = collect()
    image, (px_w, px_h) = load_preview(PREVIEW, MAX_PX)
    # Tiles the picture covers: the project's own size (the preview is normally a
    # pixel a tile, but the marks must not depend on that).
    world_w, world_h = _project_tiles(px_w, px_h)
    # Metro: live-tile bounds. Old map: 0,0 as before.
    origin = lots_target.project_origin() if lots_target.is_metro() else (0, 0)
    painted = paint(image, marks, world_w, world_h, town_marks(origin))
    review = Path(os.environ.get("TEMP", ".")) / "sgf_spawn_map.png"
    painted.resize((1400, 1400), Image.LANCZOS).save(review)
    print(f"review {review}")
    destinations = [
        map_dir / "spawnSelectImagePyramid.zip",
        PROJECT / "spawnSelectImagePyramid.zip",
    ]
    for dest in destinations:
        write_pyramid(painted, world_w, world_h, dest, origin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
