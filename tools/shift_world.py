"""Move Springfield 150 cells east and 150 cells south (cells 150..253 x 150..249).

Why: vanilla Kentucky is cells 0..77 x 0..62, and add-on mods park their
hidden rooms just outside it. [B42] PROJECT RV Interior keeps its RV rooms on
cells 87..97 x 46..49, which sat inside Springfield. Out at 150,150 the city
clears that ring, and it never overlaps vanilla Kentucky, so a later link to
the vanilla map stays possible.

150 cells is 38400 tiles. That is a whole number of 256-tile lot cells and of
300-tile paper-map XML cells (128), so every file moves by renaming a cell or
adding a fixed number. Nothing is re-cut.

Moves, in the installed map and in the KnoxMap output copy:
  lots (lotheader, lotpack, chunkdata)   rename +150 cells (room rects are cell-local)
  worldmap.xml                           <cell> tags +128 (points are cell-local)
  worldmap.xml.bin                       cells +150, grid grows by 150 each way
  streets.xml, objects.lua, worldmap-annotations.lua, spawn files, map.info zoom,
  spawnSelectImagePyramid.zip bounds     +38400 tiles

Lua and Python sources with literal coordinates are moved in the same change
(see git history); this script only moves map data. Each file carries
sgf-origin150 once moved, so a second run, or a run after a stop, skips it.
Quit Project Zomboid first.

  python tools/shift_world.py            move
  python tools/shift_world.py --check    report what is moved and what is not
"""
from __future__ import annotations

import argparse
import io
import os
import re
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from rebase_origin import pz_running  # noqa: E402

KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
OUT = KNOX / "output" / "SpringfieldMO"
LOTS_OUT = OUT / "lots"
MOD = Path(os.environ.get("SPRINGFIELD_MOD") or (
    Path.home() / "Zomboid" / "Workshop" / "SpringfieldMO" / "Contents" / "mods" / "SpringfieldMO"))
INST = MOD / "common" / "media" / "maps" / "Springfield, Missouri"
SPAWN_SRC = ROOT / "tools" / "spawns" / "map"

DX_CELLS = DY_CELLS = 150
DX = DX_CELLS * 256
DY = DY_CELLS * 256
XML_CELL = 300
assert DX % XML_CELL == 0 and DY % XML_CELL == 0
XML_DX, XML_DY = DX // XML_CELL, DY // XML_CELL
MARK = "sgf-origin150"
# Lot grid before the move: 0..103 x 0..99.
OLD_MAX_X, OLD_MAX_Y = 103, 99
CELLS = 7425

LOT_RE = re.compile(r"^(?:world_|chunkdata_)?(-?\d+)_(-?\d+)\.(lotheader|lotpack|bin)$")
TEMP_PREFIX = "__shift150_"

CHECK = False


def log(msg: str) -> None:
    print(msg, flush=True)


def tail(path: Path, n: int = 600) -> str:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - n))
        return handle.read().decode("utf-8", "replace")


def atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".shift150")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".shift150")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def pending(path: Path, moved: bool) -> bool:
    """True when the file still needs moving. Logs either way."""
    if moved:
        log(f"  moved    {path.parent.name}/{path.name}")
        return False
    log(f"  {'to move ' if CHECK else 'moving  '} {path.parent.name}/{path.name}")
    return not CHECK


# ---------------------------------------------------------------- lots

def lot_files(folder: Path):
    for path in folder.iterdir():
        matched = LOT_RE.match(path.name)
        if matched:
            yield path, int(matched.group(1)), int(matched.group(2))


def lot_name(original: str, x: int, y: int) -> str:
    if original.endswith(".lotheader"):
        return f"{x}_{y}.lotheader"
    if original.endswith(".lotpack"):
        return f"world_{x}_{y}.lotpack"
    return f"chunkdata_{x}_{y}.bin"


def move_lots(folder: Path) -> None:
    if not folder.is_dir():
        log(f"  missing  {folder}")
        return
    temps = [p for p in folder.iterdir() if p.name.startswith(TEMP_PREFIX)]
    live = list(lot_files(folder))
    xs = [x for _p, x, _y in live]
    if not temps and xs and min(xs) >= DX_CELLS:
        log(f"  moved    {folder.name} lots ({len(live)} files)")
        return
    if temps and live and min(xs) < DX_CELLS:
        raise SystemExit(f"{folder} has both half-moved temps and unmoved lots; not guessing")
    log(f"  {'to move ' if CHECK else 'moving  '} {folder.name} lots ({len(live) + len(temps)} files)")
    if CHECK:
        return
    if not temps:
        for path, _x, _y in live:
            path.rename(folder / (TEMP_PREFIX + path.name))
        temps = [p for p in folder.iterdir() if p.name.startswith(TEMP_PREFIX)]
    for tmp in temps:
        original = tmp.name[len(TEMP_PREFIX):]
        matched = LOT_RE.match(original)
        if not matched:
            raise SystemExit(f"unexpected temp {tmp.name}")
        x, y = int(matched.group(1)) + DX_CELLS, int(matched.group(2)) + DY_CELLS
        dest = folder / lot_name(original, x, y)
        if dest.exists():
            raise SystemExit(f"lot destination exists: {dest.name}")
        tmp.rename(dest)


# ---------------------------------------------------------------- text

def shift_int(raw: str, delta: int) -> str:
    if "." in raw:
        return f"{float(raw) + delta:.1f}"
    return str(int(raw) + delta)


POINT_RE = re.compile(r'<point x="(-?[\d.]+)" y="(-?[\d.]+)"/>')


def move_streets(path: Path) -> None:
    if not path.exists() or not pending(path, MARK in tail(path)):
        return
    text = path.read_text(encoding="utf-8")
    text = POINT_RE.sub(
        lambda m: f'<point x="{shift_int(m.group(1), DX)}" y="{shift_int(m.group(2), DY)}"/>', text)
    if "</streets>" not in text:
        raise SystemExit(f"{path} has no </streets>")
    text = text.replace("</streets>", f"    <!-- {MARK} -->\n</streets>", 1)
    atomic_write_text(path, text)


PAIR_RE = re.compile(r"\bx = (-?\d+(?:\.\d+)?), y = (-?\d+(?:\.\d+)?)")


def move_objects(path: Path) -> None:
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        head = handle.read(200)
    if not pending(path, MARK in head):
        return
    text = path.read_text(encoding="utf-8")
    text = PAIR_RE.sub(lambda m: f"x = {shift_int(m.group(1), DX)}, y = {shift_int(m.group(2), DY)}", text)
    atomic_write_text(path, f"-- {MARK}\n" + text)


ANN_RE = re.compile(r"(addUntranslatedText\(.*?,\s*\"[^\"]*\",\s*)(-?\d+)(,\s*)(-?\d+)")


def move_annotations(path: Path) -> None:
    if not path.exists() or not pending(path, MARK in tail(path, 800)):
        return
    text = path.read_text(encoding="utf-8")
    text, count = ANN_RE.subn(
        lambda m: m.group(1) + str(int(m.group(2)) + DX) + m.group(3) + str(int(m.group(4)) + DY), text)
    idx = text.rfind("\nend")
    if idx < 0 or count == 0:
        raise SystemExit(f"{path} has no labels or does not end")
    atomic_write_text(path, text[:idx] + f"\n\t-- {MARK}" + text[idx:])


def move_spawn(path: Path) -> None:
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "posX" not in text:
        return
    if not pending(path, MARK in text):
        return
    text = re.sub(r"posX = (-?\d+)", lambda m: f"posX = {int(m.group(1)) + DX}", text)
    text = re.sub(r"posY = (-?\d+)", lambda m: f"posY = {int(m.group(1)) + DY}", text)
    if not text.endswith("\n"):
        text += "\n"
    atomic_write_text(path, text + f"-- {MARK}\n")


def move_map_info(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    zx = re.search(r"^zoomX=(-?\d+)", text, re.M)
    zy = re.search(r"^zoomY=(-?\d+)", text, re.M)
    if not zx or not zy:
        raise SystemExit(f"{path} has no zoom")
    if not pending(path, int(zx.group(1)) >= DX):
        return
    text = re.sub(r"^zoomX=-?\d+", f"zoomX={int(zx.group(1)) + DX}", text, count=1, flags=re.M)
    text = re.sub(r"^zoomY=-?\d+", f"zoomY={int(zy.group(1)) + DY}", text, count=1, flags=re.M)
    atomic_write_text(path, text if text.endswith("\n") else text + "\n")


# ---------------------------------------------------------------- paper map

CELL_TAG_RE = re.compile(r'<cell x="(-?\d+)" y="(-?\d+)"')


def move_worldmap_xml(path: Path) -> None:
    if not path.exists() or not pending(path, MARK in tail(path)):
        return
    tmp = path.with_name(path.name + ".shift150")
    cells = 0
    with path.open("r", encoding="utf-8", newline="") as src, tmp.open("w", encoding="utf-8", newline="") as dst:
        for line in src:
            if "<cell " in line:
                line, n = CELL_TAG_RE.subn(
                    lambda m: f'<cell x="{int(m.group(1)) + XML_DX}" y="{int(m.group(2)) + XML_DY}"', line)
                cells += n
            elif line.startswith("</world>"):
                dst.write(f" <!-- {MARK} -->\n")
            dst.write(line)
    if cells == 0:
        tmp.unlink()
        raise SystemExit(f"{path} has no cells")
    if MARK not in tail(tmp):
        tmp.unlink()
        raise SystemExit(f"{path} has no </world> line")
    os.replace(tmp, path)
    log(f"           {cells} paper-map cells")


def _read_bin(data: bytes):
    if data[:4] != b"IGMB":
        raise SystemExit("paper map is not IGMB")
    version, cell, width, height = struct.unpack_from("<iiii", data, 4)
    if version != 2 or cell != 256:
        raise SystemExit(f"paper map version {version} cell {cell}")
    off = 20
    (count,) = struct.unpack_from("<i", data, off)
    off += 4
    for _ in range(count):
        (length,) = struct.unpack_from("<h", data, off)
        off += 2 + length
    head_end = off
    cells: dict[tuple[int, int], bytes] = {}
    for gy in range(height):
        for gx in range(width):
            (first,) = struct.unpack_from("<i", data, off)
            if first == -1:
                off += 4
                continue
            x, y, nfeat = struct.unpack_from("<iii", data, off)
            if (x, y) != (gx, gy):
                raise SystemExit(f"paper map cell {x},{y} found at {gx},{gy}")
            off += 12
            start = off
            for _f in range(nfeat):
                _kind, rings = struct.unpack_from("<hB", data, off)
                off += 3
                for _r in range(rings):
                    (points,) = struct.unpack_from("<h", data, off)
                    off += 2 + 4 * points
                (props,) = struct.unpack_from("<B", data, off)
                off += 1 + 4 * props
            cells[(x, y)] = struct.pack("<i", nfeat) + data[start:off]
    if off != len(data):
        raise SystemExit(f"paper map has {len(data) - off} bytes left over")
    return width, height, data[20:head_end], cells


def move_worldmap_bin(path: Path) -> None:
    if not path.exists():
        return
    data = path.read_bytes()
    width, height = struct.unpack_from("<ii", data, 12)
    if not pending(path, width > OLD_MAX_X + DX_CELLS):
        return
    width, height, strings, cells = _read_bin(data)
    if min(x for x, _ in cells) >= DX_CELLS:
        raise SystemExit(f"{path} looks moved but its grid is {width}x{height}")
    new_w, new_h = width + DX_CELLS, height + DY_CELLS
    out = bytearray(b"IGMB")
    out += struct.pack("<iiii", 2, 256, new_w, new_h)
    out += strings
    moved = {(x + DX_CELLS, y + DY_CELLS): body for (x, y), body in cells.items()}
    empty = struct.pack("<i", -1)
    for gy in range(new_h):
        for gx in range(new_w):
            body = moved.get((gx, gy))
            if body is None:
                out += empty
            else:
                out += struct.pack("<ii", gx, gy) + body
    atomic_write_bytes(path, bytes(out))
    check = _read_bin(bytes(out))
    if len(check[3]) != len(cells):
        raise SystemExit("paper map lost cells while moving")
    log(f"           {len(cells)} cells, grid {new_w}x{new_h}")


BOUNDS_RE = re.compile(r"^bounds=(-?\d+) (-?\d+) (-?\d+) (-?\d+)$", re.M)


def move_pyramid(path: Path) -> None:
    if not path.exists():
        return
    with zipfile.ZipFile(path) as zipped:
        info = zipped.read("pyramid.txt").decode("utf-8")
    found = BOUNDS_RE.search(info)
    if not found:
        raise SystemExit(f"{path} has no bounds")
    x0, y0, x1, y1 = (int(v) for v in found.groups())
    if not pending(path, x0 >= DX):
        return
    info = BOUNDS_RE.sub(f"bounds={x0 + DX} {y0 + DY} {x1 + DX} {y1 + DY}", info, count=1)
    tmp = path.with_name(path.name + ".shift150")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as dst:
        for item in src.infolist():
            payload = info.encode("utf-8") if item.filename == "pyramid.txt" else src.read(item)
            dst.writestr(item, payload)
    os.replace(tmp, path)


# ---------------------------------------------------------------- verify

def verify(folder: Path) -> None:
    headers = [(x, y) for p, x, y in lot_files(folder) if p.suffix == ".lotheader"]
    xs, ys = [x for x, _ in headers], [y for _, y in headers]
    want = (CELLS, DX_CELLS, OLD_MAX_X + DX_CELLS, DY_CELLS, OLD_MAX_Y + DY_CELLS)
    got = (len(headers), min(xs), max(xs), min(ys), max(ys))
    if got != want:
        raise SystemExit(f"{folder}: lots {got}, expected {want}")
    if any(p.name.startswith(TEMP_PREFIX) for p in folder.iterdir()):
        raise SystemExit(f"{folder}: leftover temps")
    rv = [(x, y) for x, y in headers if 87 <= x <= 97 and 46 <= y <= 49]
    if rv:
        raise SystemExit(f"{folder}: still on RV Interior cells {rv[:3]}")
    log(f"  verified {folder.name}: {got[0]} lots on {got[1]}..{got[2]} x {got[3]}..{got[4]}")


def main() -> None:
    # The old stitched map's pipeline: it writes the main checkout's KnoxMap output and
    # the Workshop map. The metro rebuild places its one region with place_metro.py.
    # Refused on the metro map (tools/metro_region.json present) and with SPRINGFIELD_REBUILD=1.
    _os = __import__("os")
    __import__("sys").path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    __import__("lots_target").refuse_old_map_tool("shift_world.py")
    global CHECK
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report only")
    args = parser.parse_args()
    CHECK = args.check
    if not CHECK and pz_running():
        raise SystemExit("ProjectZomboid64 is running; quit it before moving the map")
    log(f"Springfield +{DX_CELLS},+{DY_CELLS} cells (+{DX},+{DY} tiles)")
    for folder in (INST, LOTS_OUT):
        move_lots(folder)
    for folder in (INST, OUT):
        move_streets(folder / "streets.xml")
        move_annotations(folder / "worldmap-annotations.lua")
        move_worldmap_xml(folder / "worldmap.xml")
        move_worldmap_bin(folder / "worldmap.xml.bin")
        move_pyramid(folder / "spawnSelectImagePyramid.zip")
    move_objects(INST / "objects.lua")
    move_map_info(INST / "map.info")
    move_spawn(INST / "spawnpoints.lua")
    move_spawn(OUT / "downtown_spawnpoints.lua")
    for folder in (INST, SPAWN_SRC):
        for path in sorted(folder.glob("spawn_*.lua")):
            move_spawn(path)
    if not CHECK:
        verify(INST)
        verify(LOTS_OUT)
        log("DONE")


if __name__ == "__main__":
    main()
