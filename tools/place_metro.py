"""Place the compiled SpringfieldMetro project into the live frame.

KnoxMap compiles the metro region standalone at world origin 0,0
(tools/generate_metro.py). This copies it into

    output/metro/Springfield, Missouri/media/maps/Springfield, Missouri

(the folder the post tools read as SPRINGFIELD_LOTS; the map folder is named
as in the shipped mod), with every lot cell renamed X_Y -> (X+cx0)_(Y+cy0)
by metro_region.json's region_cells, and writes the files that carry world
tiles, shifted by region_world X0,Y0:

    *.lotheader, world_*.lotpack, chunkdata_*.bin   renamed
    worldmap.xml                 features re-filed into their 300-tile cells
    worldmap.xml.bin             from that XML, by knoxbuild/worldmap_bin.py
    streets.xml                  points shifted
    worldmap-annotations.lua     addUntranslatedText x, y shifted
    objects.lua                  zones from the .pzw, absolute tiles
    map.info                     as the shipped one: title=Springfield, MO, no lots=
    spawnSelectImagePyramid.zip  tools/make_map_mod.py write_spawn_pyramid,
                                 bounds set to the live frame

It writes nowhere but under output/metro of this worktree, and refuses to
overwrite existing lots unless --replace is given. Run it with the KnoxMap
Python (shapely and PIL), from anywhere:

    <knox python> tools/place_metro.py [--replace]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
TOOLS = WT / "tools"
KNOX = TOOLS / "knoxmap" / "KnoxMap"
METRO_ROOT = WT / "output" / "metro"
MAP_NAME = "SpringfieldMetro"
PROJECT = KNOX / "output" / MAP_NAME
REGION = TOOLS / "metro_region.json"
MAP_FOLDER = "Springfield, Missouri"     # media/maps/<folder> in the shipped mod
DEST = METRO_ROOT / "Springfield, Missouri" / "media" / "maps" / MAP_FOLDER
sys.path.insert(0, str(TOOLS))
from lots_target import MAIN_CHECKOUT  # noqa: E402

MAIN = MAIN_CHECKOUT
MAIN_MAP_INFO = MAIN / "output" / "work" / "Springfield, Missouri" / "map.info"

XML_CELL = 300
LOT = 256
TITLE = "Springfield, MO"     # lesson 11: labels read ", MO" (the shipped map.info)
# map.info as the main checkout's work copy had it on 2026-11-16, for when that
# file cannot be read. zoomX/zoomY are world tiles in the city, which keeps
# its frame, so they hold in the metro too.
FALLBACK_INFO = {
    "description": "Springfield, Missouri, one meter a tile. Map data (c) "
                   "OpenStreetMap contributors (ODbL).",
    "zoomX": "51740", "zoomY": "47543", "zoomS": "14",
}

LOT_FILE = re.compile(r"^(?:(world_)(\d+)_(\d+)\.lotpack|(\d+)_(\d+)\.lotheader"
                      r"|(chunkdata_)(\d+)_(\d+)\.bin)$")
POINT = re.compile(r'<point x="(-?[\d.]+)" y="(-?[\d.]+)"/>')
ANNOTATION = re.compile(r'(addUntranslatedText\(.*?,\s*"[^"]*",\s*)(-?[\d.]+)(,\s*)(-?[\d.]+)\)')


class Refused(RuntimeError):
    pass


# ---- the one rule: nothing outside output/metro --------------------------------

def guard(path: Path) -> Path:
    resolved = Path(os.path.abspath(path)).resolve()
    root = METRO_ROOT.resolve()
    if resolved != root and root not in resolved.parents:
        raise Refused(f"refusing to write {resolved}: outside {root}")
    return resolved


def write_text(path: Path, text: str) -> None:
    path = guard(path)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, path)


def copy_file(src: Path, dest: Path) -> None:
    dest = guard(dest)
    part = dest.with_name(dest.name + ".part")
    shutil.copy2(src, part)
    os.replace(part, dest)


# ---- inputs --------------------------------------------------------------------

def load_region(path: Path) -> dict:
    """region_cells / region_world of metro_region.json (always read, never assumed).
    Every lot the compile can make must land inside region_cells: KnoxMap draws
    knoxmap_canvas (whole 300-tile cells) from region_world's corner, so
    region_cells must span ceil(knoxmap_canvas / 256) lot cells."""
    region = json.loads(path.read_text(encoding="utf-8"))
    cx0, cy0, cx1, cy1 = (int(v) for v in region["region_cells"])
    x0, y0, x1, y1 = (int(v) for v in region["region_world"])
    if (x0, y0) != (cx0 * LOT, cy0 * LOT) or (x1, y1) != (cx1 * LOT, cy1 * LOT):
        raise Refused(f"region_world {region['region_world']} is not region_cells "
                      f"{region['region_cells']} x {LOT}")
    canvas = region.get("knoxmap_canvas")
    if canvas:
        need = (-(-int(canvas[0]) // LOT), -(-int(canvas[1]) // LOT))
        if cx1 - cx0 < need[0] or cy1 - cy0 < need[1]:
            raise Refused(f"region_cells {region['region_cells']} span {cx1 - cx0} x {cy1 - cy0} "
                          f"lot cells, but knoxmap_canvas {canvas} compiles {need[0]} x {need[1]}; "
                          f"widen region_cells/region_world in {path.name}")
    return {"cells": (cx0, cy0, cx1, cy1), "world": (x0, y0, x1, y1)}


def check_project(project: Path) -> None:
    """Compiled at world origin 0,0, or the rename would put it elsewhere."""
    name = project.name
    pzw = project / f"{name}.pzw"
    try:
        head = pzw.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        raise Refused(f"no {pzw}")
    m = re.search(r'<worldOrigin origin="(-?\d+),(-?\d+)"', head)
    if not m or (int(m.group(1)), int(m.group(2))) != (0, 0):
        raise Refused(f"{pzw} is not at worldOrigin 0,0")
    try:
        placed = json.loads((project / "placement.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        placed = None
    if placed is not None and (placed.get("cell_x"), placed.get("cell_y")) != (0, 0):
        raise Refused(f"{project / 'placement.json'} is not cell 0,0")


# ---- lots ----------------------------------------------------------------------

def plan_lots(lots: Path, region: dict) -> list[tuple[Path, str]]:
    cx0, cy0, cx1, cy1 = region["cells"]
    plan, headers, packs = [], set(), set()
    for f in sorted(lots.iterdir()) if lots.is_dir() else []:
        m = LOT_FILE.match(f.name)
        if not m or not f.is_file():
            continue
        if m.group(1):
            kind, x, y = "pack", int(m.group(2)), int(m.group(3))
            new = f"world_{x + cx0}_{y + cy0}.lotpack"
            packs.add((x, y))
        elif m.group(4):
            kind, x, y = "header", int(m.group(4)), int(m.group(5))
            new = f"{x + cx0}_{y + cy0}.lotheader"
            headers.add((x, y))
        else:
            kind, x, y = "chunk", int(m.group(7)), int(m.group(8))
            new = f"chunkdata_{x + cx0}_{y + cy0}.bin"
        if not (cx0 <= x + cx0 < cx1 and cy0 <= y + cy0 < cy1):
            raise Refused(f"{f.name} lands at cell {x + cx0},{y + cy0}, outside "
                          f"region_cells {region['cells']}")
        plan.append((f, new))
    if not headers:
        raise Refused(f"no compiled cells in {lots}")
    if headers != packs:
        odd = sorted(headers ^ packs)[:5]
        raise Refused(f"headers and packs do not pair up, e.g. {odd}")
    return plan


def place_lots(plan, dest: Path, replace: bool) -> int:
    existing = [f for f in dest.iterdir() if f.is_file() and LOT_FILE.match(f.name)]
    if existing and not replace:
        raise Refused(f"{dest} already has {len(existing)} lot files; --replace to "
                      f"start it again from the compile")
    for f in existing:
        guard(f).unlink()
    for src, new in plan:
        copy_file(src, dest / new)
    return sum(1 for _s, n in plan if n.endswith(".lotheader"))


# ---- shifted text files --------------------------------------------------------

def _num(text: str, delta: int) -> str:
    if "." in text:
        decimals = len(text.split(".", 1)[1])
        return f"{float(text) + delta:.{decimals}f}"
    return str(int(text) + delta)


def shift_worldmap(src: Path, dest: Path, dx: int, dy: int) -> int:
    """worldmap.xml with every feature moved by (dx, dy) world tiles and filed
    under the 300-tile cell its first point now falls in (points stay relative
    to their cell, as KnoxMap writes them)."""
    cells: dict[tuple[int, int], list[str]] = {}
    head: list[str] = []
    cell = None
    seen_cell = False
    feature: list[str] | None = None
    count = 0
    with src.open(encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            m = re.match(r'<cell x="(-?\d+)" y="(-?\d+)"', stripped)
            if m:
                cell = (int(m.group(1)), int(m.group(2)))
                seen_cell = True
                continue
            if stripped == "</cell>":
                cell = None
                continue
            if stripped.startswith("</world>"):
                break
            if cell is None:
                if not seen_cell and stripped:
                    head.append(line.rstrip("\n"))   # the XML declaration and <world>
                continue
            if stripped == "<feature>":
                feature = [line.rstrip("\n")]
                continue
            if feature is None:
                continue
            feature.append(line.rstrip("\n"))
            if stripped != "</feature>":
                continue
            first = next((POINT.search(l) for l in feature if POINT.search(l)), None)
            if first is None:
                feature = None
                continue
            wx = cell[0] * XML_CELL + float(first.group(1)) + dx
            wy = cell[1] * XML_CELL + float(first.group(2)) + dy
            new = (int(wx // XML_CELL), int(wy // XML_CELL))
            ox = cell[0] * XML_CELL + dx - new[0] * XML_CELL
            oy = cell[1] * XML_CELL + dy - new[1] * XML_CELL
            moved = [POINT.sub(lambda p: f'<point x="{_num(p.group(1), ox)}" '
                                         f'y="{_num(p.group(2), oy)}"/>', l)
                     for l in feature]
            cells.setdefault(new, []).append("\n".join(moved))
            count += 1
            feature = None
    if not head or not head[-1].lstrip().startswith("<world"):
        head = ['<?xml version="1.0" encoding="UTF-8"?>', '<world version="1.0">']
    out = list(head)
    for key in sorted(cells, key=lambda k: (k[1], k[0])):
        out.append(f' <cell x="{key[0]}" y="{key[1]}">')
        out.extend(cells[key])
        out.append(" </cell>")
    out.append("</world>")
    write_text(dest, "\n".join(out) + "\n")
    return count


def shift_streets(src: Path, dest: Path, dx: int, dy: int) -> int:
    text = src.read_text(encoding="utf-8")
    new, n = POINT.subn(lambda m: f'<point x="{float(m.group(1)) + dx:.1f}" '
                                  f'y="{float(m.group(2)) + dy:.1f}"/>', text)
    # The network is drawn for the whole region; the lots are in dest by now (clip_streets.py).
    import clip_streets
    cells = clip_streets.map_cells(dest.parent)
    if cells:
        new, out, _ = clip_streets.clip(new, cells)
        n -= out
    write_text(dest, new)
    return n


def shift_annotations(src: Path, dest: Path, dx: int, dy: int) -> int:
    text = src.read_text(encoding="utf-8")
    new, n = ANNOTATION.subn(lambda m: f"{m.group(1)}{_num(m.group(2), dx)}"
                                       f"{m.group(3)}{_num(m.group(4), dy)})", text)
    write_text(dest, new)
    return n


def write_objects(project: Path, dest: Path, dx: int, dy: int) -> dict[str, int]:
    """tools/make_map_mod.py write_objects, in the live frame: absolute world
    tiles = worldOrigin + cell * 300 + x, plus the region's corner."""
    pzw = project / f"{project.name}.pzw"
    text = pzw.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'<worldOrigin origin="(-?\d+),(-?\d+)"', text)
    ox = (int(m.group(1)) * XML_CELL if m else 0) + dx
    oy = (int(m.group(2)) * XML_CELL if m else 0) + dy
    rows, counts = [], {}
    cx = cy = None
    for line in text.splitlines():
        cell = re.search(r'<cell x="(-?\d+)" y="(-?\d+)"', line)
        if cell:
            cx, cy = int(cell.group(1)), int(cell.group(2))
            continue
        if "<object " not in line or cx is None:
            continue
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', line))
        try:
            kind = attrs.get("type") or attrs["group"]
            x = ox + cx * XML_CELL + int(attrs["x"])
            y = oy + cy * XML_CELL + int(attrs["y"])
            z, w, h = int(attrs.get("level", 0)), int(attrs["width"]), int(attrs["height"])
        except (KeyError, ValueError):
            continue
        if w <= 0 or h <= 0 or not re.fullmatch(r"\w+", kind):
            continue
        name = re.sub(r"[^\w ]", "", attrs.get("name", ""))
        rows.append(f'  {{ name = "{name}", type = "{kind}", x = {x}, y = {y}, '
                    f'z = {z}, width = {w}, height = {h} }}')
        counts[kind] = counts.get(kind, 0) + 1
    write_text(dest / "objects.lua",
               "objects = {\n" + ",\n".join(rows) + ("\n" if rows else "") + "}\n")
    return counts


def write_map_info(dest: Path, source: Path) -> dict:
    fields = dict(FALLBACK_INFO)
    try:
        for line in source.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in fields:
                fields[key.strip()] = value.strip()
    except OSError:
        pass
    # Exactly the shipped map.info's fields and order (main checkout
    # output/work/Springfield, Missouri/map.info): no lots= line, which would name a
    # map folder the mod does not have.
    lines = [f"title={TITLE}", "fixed2x=true",
             f"description={fields['description']}",
             f"zoomX={fields['zoomX']}", f"zoomY={fields['zoomY']}",
             f"zoomS={fields['zoomS']}"]
    write_text(dest / "map.info", "\n".join(lines) + "\n")
    return fields


def write_pyramid(project: Path, dest: Path, dx: int, dy: int, absolute: bool) -> str | None:
    """The spawn picker's picture, by the code install uses; its bounds then
    put in the live frame (as the shipped map's are) unless asked not to."""
    sys.path.insert(0, str(KNOX))
    from tools.make_map_mod import write_spawn_pyramid
    guard(dest / "spawnSelectImagePyramid.zip")
    if not write_spawn_pyramid(str(project), str(dest)):
        return None
    path = dest / "spawnSelectImagePyramid.zip"
    with zipfile.ZipFile(path) as src:
        info = src.read("pyramid.txt").decode("utf-8")
        m = re.search(r"bounds=(-?\d+) (-?\d+) (-?\d+) (-?\d+)", info)
        if not m or not absolute:
            return m.group(0) if m else None
        x0, y0, x1, y1 = (int(v) for v in m.groups())
        bounds = f"bounds={x0 + dx} {y0 + dy} {x1 + dx} {y1 + dy}"
        info = info.replace(m.group(0), bounds)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as out:
            for item in src.infolist():
                data = info.encode("utf-8") if item.filename == "pyramid.txt" else src.read(item)
                out.writestr(item, data)
    part = guard(path.with_name(path.name + ".part"))
    part.write_bytes(buffer.getvalue())
    os.replace(part, path)
    return bounds


def write_bin(dest: Path) -> int:
    sys.path.insert(0, str(KNOX))
    from knoxbuild.worldmap_bin import write_bin as to_bin
    xml_map = dest / "worldmap.xml"
    target = guard(dest / "worldmap.xml.bin")
    n = to_bin(str(xml_map), str(target))
    if not n:
        # As install does: the game cannot read the XML alone (worldmap_bin.py).
        guard(xml_map).unlink()
        if target.exists():
            target.unlink()
    return n


# ---- main ----------------------------------------------------------------------

def place(project: Path, region_path: Path, dest: Path, replace: bool = False,
          map_info: Path = MAIN_MAP_INFO, absolute_pyramid: bool = True) -> dict:
    dest = guard(dest)
    region = load_region(region_path)
    check_project(project)
    dx, dy = region["world"][0], region["world"][1]
    plan = plan_lots(project / "lots", region)
    dest.mkdir(parents=True, exist_ok=True)
    report = {"dest": str(dest), "shift_tiles": [dx, dy],
              "shift_cells": list(region["cells"][:2])}
    report["cells"] = place_lots(plan, dest, replace)
    report["files"] = len(plan)
    name = project.name
    if (project / "worldmap.xml").exists():
        report["worldmap_features"] = shift_worldmap(project / "worldmap.xml",
                                                     dest / "worldmap.xml", dx, dy)
        report["worldmap_bin_features"] = write_bin(dest)
    if (project / "streets.xml").exists():
        report["street_points"] = shift_streets(project / "streets.xml",
                                                dest / "streets.xml", dx, dy)
    if (project / "worldmap-annotations.lua").exists():
        report["annotations"] = shift_annotations(project / "worldmap-annotations.lua",
                                                  dest / "worldmap-annotations.lua", dx, dy)
    report["objects"] = write_objects(project, dest, dx, dy)
    report["map_info"] = write_map_info(dest, map_info)
    report["pyramid"] = write_pyramid(project, dest, dx, dy, absolute_pyramid)
    if not (project / f"{name}_preview.png").exists():
        report["pyramid"] = None
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", type=Path, default=PROJECT)
    ap.add_argument("--region", type=Path, default=REGION)
    ap.add_argument("--dest", type=Path, default=DEST,
                    help="must be under output/metro of this worktree")
    ap.add_argument("--replace", action="store_true",
                    help="clear the lots already in --dest and place them again")
    ap.add_argument("--map-info", type=Path, default=MAIN_MAP_INFO,
                    help="map.info to take description and zoom from")
    ap.add_argument("--pyramid-bounds", choices=("absolute", "zero"), default="absolute",
                    help="spawn picture bounds in world tiles (as shipped) or 0,0-based "
                         "(as KnoxMap install writes them)")
    args = ap.parse_args(argv)
    try:
        report = place(args.project.resolve(), args.region, args.dest, args.replace,
                       args.map_info, args.pyramid_bounds == "absolute")
    except Refused as exc:
        print(f"REFUSED {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
