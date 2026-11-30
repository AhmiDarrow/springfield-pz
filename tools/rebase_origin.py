"""Move Springfield so the northwest lot is cell 0,0.

Willard, Republic, and Fantastic Caverns were stitched on negative cells.
Build 42's paper map (worldmap.xml.bin) is a grid that starts at cell 0,0,
so those towns were walkable and invisible on the M map. This shifts every
lot cell by +10 x and +6 y, and every absolute world tile by +2560 x and
+1536 y. The city is not cropped or resized.

Lot bytes move by rename. Room rects are cell-local, so a rename is the
whole edit for a lot. Run again only to finish a step that stopped; a
finished file carries sgf-origin0 and is left alone.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
OUT = KNOX / "output" / "SpringfieldMO"
LOTS_OUT = OUT / "lots"
MOD = (
    Path.home()
    / "Zomboid"
    / "Workshop"
    / "SpringfieldMO"
    / "Contents"
    / "mods"
    / "SpringfieldMO"
)
INST = MOD / "common" / "media" / "maps" / "Springfield, Missouri"
LOG = KNOX / "logs" / "rebase_origin.log"
STATE = KNOX / "logs" / "sgf-origin0.json"

# Lot cells -10 and -6 are the northwest towns. Geometry measured on
# 2026-11-13 sits inside that corner (worldmap about -2421,-1392), so
# +10,+6 cells lands every lot and every paper-map polygon on >= 0.
# Unclipped highway points in streets.xml stick out past the lot grid
# and stay outside it; they move by the same tile delta.
DX_CELLS, DY_CELLS = 10, 6
DX, DY = DX_CELLS * 256, DY_CELLS * 256
XML_CELL = 300
BIN_CELL = 256

HEADER_RE = re.compile(r"^(-?\d+)_(-?\d+)\.lotheader$")
PACK_RE = re.compile(r"^world_(-?\d+)_(-?\d+)\.lotpack$")
CHUNK_RE = re.compile(r"^chunkdata_(-?\d+)_(-?\d+)\.bin$")
TEMP_RE = re.compile(
    r"^__rebase_(header|pack|chunk)_(-?\d+)_(-?\d+)\.(lotheader|lotpack|bin)$"
)
POINT_RE = re.compile(r'<point x="(-?[\d.]+)" y="(-?[\d.]+)"/>')
CELL_RE = re.compile(r'<cell x="(-?\d+)" y="(-?\d+)"')


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"shift": [DX_CELLS, DY_CELLS], "done": []}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE)


def done(state: dict, step: str) -> bool:
    return step in state["done"]


def finish(state: dict, step: str) -> None:
    if step not in state["done"]:
        state["done"].append(step)
    save_state(state)
    log(f"done {step}")


def pz_running() -> bool:
    # A process that has exited but whose handle is still held stays in
    # tasklist with a few KB of memory. Only one holding real memory is the game.
    import csv
    import subprocess
    import re as _re
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq ProjectZomboid64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, check=False,
    )
    for row in csv.reader((result.stdout or "").splitlines()):
        if len(row) >= 5 and row[0].lower().startswith("projectzomboid64"):
            kb = _re.sub(r"[^0-9]", "", row[4])
            if not kb or int(kb) > 1024:
                return True
    return False


def tail(path: Path, n: int = 400) -> str:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - n))
        return handle.read().decode("utf-8", "replace")


def classify(name: str):
    for kind, rx in (("header", HEADER_RE), ("pack", PACK_RE), ("chunk", CHUNK_RE)):
        matched = rx.match(name)
        if matched:
            return kind, int(matched.group(1)), int(matched.group(2))
    return None


def final_name(kind: str, x: int, y: int) -> str:
    if kind == "header":
        return f"{x}_{y}.lotheader"
    if kind == "pack":
        return f"world_{x}_{y}.lotpack"
    return f"chunkdata_{x}_{y}.bin"


def lot_counts(folder: Path) -> tuple[int, int, int, int]:
    xs, ys = [], []
    for path in folder.glob("*.lotheader"):
        parsed = classify(path.name)
        if parsed and parsed[0] == "header":
            xs.append(parsed[1])
            ys.append(parsed[2])
    if not xs:
        raise SystemExit(f"no lotheaders in {folder}")
    return len(xs), min(xs), max(xs), min(ys), max(ys)  # type: ignore[return-value]


def rename_lots(folder: Path) -> None:
    temps = [p for p in folder.iterdir() if p.name.startswith("__rebase_")]
    live = []
    for path in folder.iterdir():
        parsed = classify(path.name)
        if parsed:
            live.append((path, *parsed))
    if temps and live:
        raise SystemExit(f"{folder} has both renamed temps and live lots; not guessing")
    if temps:
        _finish_temps(folder, temps)
        return
    negative = [row for row in live if row[2] < 0 or row[3] < 0]
    if not negative:
        log(f"{folder.name} lots already non-negative")
        return
    staged = []
    for path, kind, x, y in live:
        tmp = folder / f"__rebase_{kind}_{x}_{y}{path.suffix}"
        if tmp.exists():
            raise SystemExit(f"temp already exists: {tmp.name}")
        path.rename(tmp)
        staged.append((tmp, kind, x + DX_CELLS, y + DY_CELLS))
    _place_finals(folder, staged)


def _finish_temps(folder: Path, temps: list[Path]) -> None:
    staged = []
    for path in temps:
        matched = TEMP_RE.match(path.name)
        if not matched:
            raise SystemExit(f"unexpected temp {path.name}")
        kind = matched.group(1)
        x = int(matched.group(2)) + DX_CELLS
        y = int(matched.group(3)) + DY_CELLS
        staged.append((path, kind, x, y))
    _place_finals(folder, staged)


def _place_finals(folder: Path, staged: list[tuple[Path, str, int, int]]) -> None:
    for path, kind, x, y in staged:
        dest = folder / final_name(kind, x, y)
        if dest.exists():
            raise SystemExit(f"lot destination exists: {dest.name}")
        if x < 0 or y < 0:
            raise SystemExit(f"shift still negative: {dest.name}")
        path.rename(dest)


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".origin")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def shift_number(raw: str, delta: int) -> str:
    value = float(raw) + delta
    if "." in raw:
        return f"{value:.1f}"
    return str(int(round(value)))


def shift_streets(path: Path) -> None:
    if "sgf-origin0" in tail(path):
        log(f"streets already {path.parent.name}")
        return
    text = path.read_text(encoding="utf-8")

    def repl(match: re.Match) -> str:
        return (
            f'<point x="{shift_number(match.group(1), DX)}" '
            f'y="{shift_number(match.group(2), DY)}"/>'
        )

    text = POINT_RE.sub(repl, text)
    text = text.replace("</streets>", "    <!-- sgf-origin0 -->\n</streets>", 1)
    atomic_write(path, text)


LOT_X1 = (93 + DX_CELLS + 1) * 256  # 26624
LOT_Y1 = (93 + DY_CELLS + 1) * 256  # 25600


def _clip_open(points: list[tuple[float, float]], axis: int, low: float, high: float):
    """The parts of an open line that sit inside one axis range."""
    runs: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []

    def push(run: list[tuple[float, float]]) -> None:
        if len(run) >= 2:
            runs.append(run)

    def add(point: tuple[float, float]) -> None:
        if current and abs(current[-1][0] - point[0]) < 1e-6 and abs(current[-1][1] - point[1]) < 1e-6:
            return
        current.append(point)

    def hit(a, b, value: float) -> tuple[float, float]:
        span = b[axis] - a[axis]
        t = 0.0 if span == 0 else (value - a[axis]) / span
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    for index in range(len(points) - 1):
        start, end = points[index], points[index + 1]
        start_in = low <= start[axis] <= high
        end_in = low <= end[axis] <= high
        if start_in and end_in:
            if not current:
                add(start)
            add(end)
            continue
        if start_in and not end_in:
            edge = low if end[axis] < low else high
            if not current:
                add(start)
            add(hit(start, end, edge))
            push(current)
            current = []
            continue
        if end_in and not start_in:
            edge = low if start[axis] < low else high
            current = []
            add(hit(start, end, edge))
            add(end)
    push(current)
    return runs


def clip_streets(path: Path) -> None:
    """Drop the parts of a road that sit outside the lot grid.

    Named ways were written whole, so a highway that only clips the city
    kept kilometres of points off the map. After the origin move those
    points are still outside cell 0,0. The in-map stretch stays.
    """
    if "sgf-streets-clipped" in tail(path):
        log(f"streets already clipped {path.parent.name}")
        return
    text = path.read_text(encoding="utf-8")
    pieces = []
    cursor = 0
    kept = dropped = 0
    for match in re.finditer(r"<street\b.*?</street>", text, re.S):
        pieces.append(text[cursor:match.start()])
        block = match.group(0)
        tag = re.match(r"<street\b[^>]*>", block)
        if tag is None:
            pieces.append(block)
            cursor = match.end()
            continue
        points = [(float(x), float(y)) for x, y in POINT_RE.findall(block)]
        runs = [points]
        for axis, low, high in ((0, 0.0, float(LOT_X1)), (1, 0.0, float(LOT_Y1))):
            nxt = []
            for run in runs:
                nxt.extend(_clip_open(run, axis, low, high))
            runs = nxt
        if not runs:
            dropped += 1
            cursor = match.end()
            continue
        rebuilt = []
        for run in runs:
            body = "\n".join(f'            <point x="{x:.1f}" y="{y:.1f}"/>' for x, y in run)
            rebuilt.append(
                f"    {tag.group(0)}\n        <points>\n{body}\n        </points>\n    </street>"
            )
            kept += 1
        pieces.append("\n".join(rebuilt))
        cursor = match.end()
    pieces.append(text[cursor:])
    body = "".join(pieces)
    body = body.replace(
        "<!-- sgf-origin0 -->",
        "<!-- sgf-origin0 -->\n    <!-- sgf-streets-clipped -->",
        1,
    )
    atomic_write(path, body)
    log(f"streets {path.parent.name} kept {kept} dropped {dropped}")


def shift_objects(path: Path) -> None:
    head = path.read_text(encoding="utf-8")[:80]
    if "sgf-origin0" in head:
        log("objects already")
        return
    pair = re.compile(r"\bx = (-?\d+(?:\.\d+)?), y = (-?\d+(?:\.\d+)?)")

    def repl(match: re.Match) -> str:
        return (
            f"x = {shift_number(match.group(1), DX)}, "
            f"y = {shift_number(match.group(2), DY)}"
        )

    text = pair.sub(repl, path.read_text(encoding="utf-8"))
    atomic_write(path, "-- sgf-origin0\n" + text)


def shift_annotations(path: Path) -> None:
    if "sgf-origin0" in tail(path, 800):
        log(f"annotations already {path.parent.name}")
        return
    pattern = re.compile(
        r"(addUntranslatedText\(.*?,\s*\"[^\"]*\",\s*)(-?\d+)(,\s*)(-?\d+)"
    )

    def repl(match: re.Match) -> str:
        return (
            match.group(1)
            + str(int(match.group(2)) + DX)
            + match.group(3)
            + str(int(match.group(4)) + DY)
        )

    text = pattern.sub(repl, path.read_text(encoding="utf-8"))
    idx = text.rfind("\nend")
    if idx < 0:
        raise SystemExit(f"{path} does not end")
    text = text[:idx] + "\n\t-- sgf-origin0" + text[idx:]
    atomic_write(path, text)


def shift_spawn_file(path: Path) -> None:
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "sgf-origin0" in text:
        return
    text = re.sub(
        r"posX = (-?\d+)",
        lambda m: f"posX = {int(m.group(1)) + DX}",
        text,
    )
    text = re.sub(
        r"posY = (-?\d+)",
        lambda m: f"posY = {int(m.group(1)) + DY}",
        text,
    )
    if not text.endswith("\n"):
        text += "\n"
    text += "-- sgf-origin0\n"
    atomic_write(path, text)


def shift_map_info(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if "sgf-origin0" in text:
        return
    zoom_x = re.search(r"^zoomX=(-?\d+)", text, re.M)
    zoom_y = re.search(r"^zoomY=(-?\d+)", text, re.M)
    if not zoom_x or not zoom_y:
        raise SystemExit(f"{path} has no zoom")
    x, y = int(zoom_x.group(1)), int(zoom_y.group(1))
    if (x, y) == (10780 + DX, 7607 + DY):
        return
    if (x, y) != (10780, 7607):
        raise SystemExit(f"unexpected zoom {x},{y}")
    text = re.sub(r"^zoomX=\d+", f"zoomX={x + DX}", text, count=1, flags=re.M)
    text = re.sub(r"^zoomY=\d+", f"zoomY={y + DY}", text, count=1, flags=re.M)
    atomic_write(path, text if text.endswith("\n") else text + "\n")


def shift_selector(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if text.startswith("-- sgf-origin0"):
        return
    pair = re.compile(r"\bx = (-?\d+(?:\.\d+)?), y = (-?\d+(?:\.\d+)?)")

    def repl(match: re.Match) -> str:
        return (
            f"x = {shift_number(match.group(1), DX)}, "
            f"y = {shift_number(match.group(2), DY)}"
        )

    lines = []
    for line in text.splitlines(keepends=True):
        if "placement" in line and " x = " in line:
            line = pair.sub(repl, line)
        lines.append(line)
    atomic_write(path, "-- sgf-origin0\n" + "".join(lines))


def fingerprint(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as handle:
        digest.update(handle.read(1024 * 1024))
        if size > 1024 * 1024:
            handle.seek(max(0, size - 1024 * 1024))
            digest.update(handle.read())
    return size, digest.hexdigest()


def rewrite_worldmap(path: Path, collect: bool) -> list:
    """Rebin features onto the 300-tile grid after the tile shift.

    Returns pre-shift rings that crossed into negative world space, for the
    paper-map binary. The positive half of those shapes is already in the
    binary and is not returned.
    """
    if "sgf-origin0" in tail(path):
        log(f"worldmap already {path.parent.name}")
        return []
    log(f"reading worldmap {path.parent.name}")
    missing: list = []
    buckets: dict[tuple[int, int], list[str]] = defaultdict(list)
    cell = None
    capturing = False
    buf: list[str] = []
    min_x = min_y = 10**12
    with path.open("r", encoding="utf-8", newline="") as src:
        for raw in src:
            line = raw.replace("\r\n", "\n").replace("\r", "\n")
            matched = CELL_RE.search(line)
            if matched and not capturing:
                cell = (int(matched.group(1)), int(matched.group(2)))
                continue
            if "<feature>" in line and not capturing:
                capturing = True
                buf = [line]
                continue
            if capturing:
                buf.append(line)
                if "</feature>" in line:
                    capturing = False
                    feature = "".join(buf)
                    rewritten, hx, hy, sx, sy, payload = _shift_feature(feature, cell)
                    buckets[(hx, hy)].append(rewritten)
                    if sx < min_x:
                        min_x = sx
                    if sy < min_y:
                        min_y = sy
                    if collect and payload:
                        missing.append(payload)
                continue
    if capturing:
        raise SystemExit(f"unclosed feature in {path}")
    if min_x < 0 or min_y < 0:
        raise SystemExit(f"{path.name} still has a negative point at {min_x},{min_y}")
    tmp = path.with_suffix(".xml.origin")
    with tmp.open("w", encoding="utf-8", newline="\n") as dst:
        dst.write('<?xml version="1.0" encoding="UTF-8"?>\n<world version="1.0">\n')
        for key in sorted(buckets, key=lambda item: (item[1], item[0])):
            cx, cy = key
            dst.write(f' <cell x="{cx}" y="{cy}">\n')
            dst.writelines(buckets[key])
            dst.write(" </cell>\n")
        dst.write(" <!-- sgf-satellites -->\n")
        dst.write(" <!-- sgf-origin0 -->\n")
        dst.write("</world>\n")
    if collect:
        cache = KNOX / "logs" / "sgf-origin0-missing.json"
        cache.write_text(json.dumps(missing), encoding="utf-8")
        log(f"cached {len(missing)} shapes that were off the west or north edge")
    os.replace(tmp, path)
    log(f"worldmap {path.parent.name} cells {len(buckets)} min {min_x:.0f},{min_y:.0f}")
    return missing


def _shift_feature(feature: str, cell: tuple[int, int] | None):
    if cell is None:
        raise SystemExit("feature before any cell")
    cx, cy = cell
    matches = list(POINT_RE.finditer(feature))
    if not matches:
        raise SystemExit("feature with no points")
    worlds = [
        (cx * XML_CELL + float(match.group(1)), cy * XML_CELL + float(match.group(2)))
        for match in matches
    ]
    shifted = [(x + DX, y + DY) for x, y in worlds]
    hx = math.floor(shifted[0][0] / XML_CELL)
    hy = math.floor(shifted[0][1] / XML_CELL)
    if hx < 0 or hy < 0:
        raise SystemExit(f"feature cell {hx},{hy} is still negative")
    parts = []
    cursor = 0
    for match, (x, y) in zip(matches, shifted):
        parts.append(feature[cursor:match.start()])
        lx = int(round(x - hx * XML_CELL))
        ly = int(round(y - hy * XML_CELL))
        parts.append(f'<point x="{lx}" y="{ly}"/>')
        cursor = match.end()
    parts.append(feature[cursor:])
    payload = None
    if any(x < 0 or y < 0 for x, y in worlds):
        rings = []
        for block in re.findall(r"<coordinates>(.*?)</coordinates>", feature, re.S):
            ring = [
                (cx * XML_CELL + float(x), cy * XML_CELL + float(y))
                for x, y in POINT_RE.findall(block)
            ]
            if len(ring) >= 3:
                rings.append(ring)
        props = re.findall(r'<property name="([^"]*)" value="([^"]*)"', feature)
        if rings:
            payload = (rings, props)
    return (
        "".join(parts),
        hx,
        hy,
        min(p[0] for p in shifted),
        min(p[1] for p in shifted),
        payload,
    )


def _bin_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        magic = handle.read(4)
        version, cell, width, height = struct.unpack("<iiii", handle.read(16))
    if magic != b"IGMB" or version != 2 or cell != 256:
        raise SystemExit(f"unexpected paper map header {magic} {version} {cell}")
    return width, height


def rebuild_bin(missing: list, src: Path, dests: list[Path]) -> None:
    sys.path.insert(0, str(KNOX))
    from knoxbuild.worldmap_bin import _clean, _pieces, _within_budget, read_bin
    from shapely.affinity import translate
    from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box
    from shapely.validation import make_valid

    width, height = _bin_size(src)
    if width >= 104 and height >= 100:
        log(f"paper map already {width}x{height}")
        for other in dests[1:]:
            if other != src:
                shutil.copy2(src, other)
        return
    if (width, height) != (94, 94):
        raise SystemExit(f"paper map is {width}x{height}, expected 94x94 before the shift")
    loaded = read_bin(str(src))
    sample = loaded.get((0, 0))
    cells: dict[tuple[int, int], list] = {}
    for (x, y), feats in loaded.items():
        bucket = []
        for _kind, rings, props in feats:
            piece = [[(int(px), int(py)) for px, py in ring] for ring in rings]
            bucket.append((piece, list(props.items())))
        cells[(x + DX_CELLS, y + DY_CELLS)] = bucket
    if sample is None:
        raise SystemExit("paper map has no cell 0,0 to check the shift")
    moved = cells[(DX_CELLS, DY_CELLS)]
    if moved[0][0] != [[(int(px), int(py)) for px, py in ring] for ring in sample[0][1]]:
        raise SystemExit("shifting the paper map changed a city polygon")
    positive = box(0, 0, 1e9, 1e9)
    touched: set[tuple[int, int]] = set()
    added = 0
    skipped = 0

    def each_poly(geom):
        if geom.is_empty:
            return
        if isinstance(geom, Polygon):
            yield geom
            return
        if isinstance(geom, (MultiPolygon, GeometryCollection)):
            for part in geom.geoms:
                yield from each_poly(part)

    for rings, props in missing:
        try:
            shape = Polygon(rings[0], rings[1:])
            if not shape.is_valid:
                shape = make_valid(shape)
            lost = shape.difference(positive)
        except Exception:
            skipped += 1
            continue
        if lost.is_empty:
            continue
        lost = translate(lost, DX, DY)
        for part in each_poly(lost):
            if part.is_empty or part.area < 1:
                continue
            world = [list(part.exterior.coords)] + [list(r.coords) for r in part.interiors]
            xs = [p[0] for p in world[0]]
            ys = [p[1] for p in world[0]]
            cx0, cx1 = math.floor(min(xs) / BIN_CELL), math.floor(max(xs) / BIN_CELL)
            cy0, cy1 = math.floor(min(ys) / BIN_CELL), math.floor(max(ys) / BIN_CELL)
            if cx1 < 0 or cy1 < 0:
                skipped += 1
                continue
            cx0, cy0 = max(0, cx0), max(0, cy0)
            if cx0 == cx1 and cy0 == cy1:
                local = [
                    [(x - cx0 * BIN_CELL, y - cy0 * BIN_CELL) for x, y in ring]
                    for ring in world
                ]
                for piece in _clean(local):
                    cells.setdefault((cx0, cy0), []).append((piece, props))
                    touched.add((cx0, cy0))
                    added += 1
                continue
            for cy in range(cy0, cy1 + 1):
                for cx in range(cx0, cx1 + 1):
                    for piece in _pieces(world, cx, cy):
                        cells.setdefault((cx, cy), []).append((piece, props))
                        touched.add((cx, cy))
                        added += 1
    for key in touched:
        cells[key] = _within_budget(cells[key])
    width = max(width + DX_CELLS, max(x for x, _ in cells) + 1)
    height = max(height + DY_CELLS, max(y for _, y in cells) + 1)
    west = sum(1 for x, _y in cells if x < DX_CELLS)
    north = sum(1 for _x, y in cells if y < DY_CELLS)
    if west < 1 or north < 1:
        raise SystemExit(f"paper map is missing the west ({west}) or north ({north}) towns")
    _write_bin(dests[0], cells, width, height)
    for other in dests[1:]:
        shutil.copy2(dests[0], other)
    log(f"paper map {width}x{height} added {added} skipped {skipped} west {west} north {north}")


def _write_bin(path: Path, cells: dict, width: int, height: int) -> None:
    strings: dict[str, int] = {}

    def index(text: str) -> int:
        if text not in strings:
            strings[text] = len(strings)
        return strings[text]

    index("Polygon")
    body = bytearray()
    for y in range(height):
        for x in range(width):
            features = cells.get((x, y))
            if not features:
                body += struct.pack("<i", -1)
                continue
            body += struct.pack("<iii", x, y, len(features))
            for piece, props in features:
                body += struct.pack("<hB", index("Polygon"), min(len(piece), 255))
                for ring in piece[:255]:
                    ring = ring[:32767]
                    body += struct.pack("<h", len(ring))
                    for px, py in ring:
                        body += struct.pack(
                            "<hh",
                            max(-32768, min(32767, int(round(px)))),
                            max(-32768, min(32767, int(round(py)))),
                        )
                props = list(props)[:255]
                body += struct.pack("<B", len(props))
                for key, value in props:
                    body += struct.pack("<hh", index(str(key)), index(str(value or "")))
    head = bytearray(b"IGMB")
    head += struct.pack("<iiii", 2, BIN_CELL, width, height)
    ordered = sorted(strings, key=strings.get)
    head += struct.pack("<i", len(ordered))
    for text in ordered:
        raw = text.encode("utf-8")
        head += struct.pack("<h", len(raw)) + raw
    tmp = path.with_suffix(path.suffix + ".origin")
    tmp.write_bytes(head + body)
    os.replace(tmp, path)


def rebuild_pyramid() -> None:
    import io
    import zipfile

    from PIL import Image

    sys.path.insert(0, str(ROOT / "tools"))
    from spawn_map_icons import collect, paint

    Image.MAX_IMAGE_PIXELS = None
    spec = json.loads((ROOT / "bounds" / "satellites.json").read_text(encoding="utf-8"))
    min_x = min_y = 0
    max_x, max_y = DX + 21000, DY + 21000
    for town in spec["towns"]:
        px, py = town["place_cell"]
        tw, th = town["tiles"]
        max_x = max(max_x, px * 256 + DX + tw)
        max_y = max(max_y, py * 256 + DY + th)
    span_x, span_y = max_x - min_x, max_y - min_y
    scale = min(1.0, 4096 / max(span_x, span_y))
    canvas = Image.new(
        "RGB",
        (max(1, round(span_x * scale)), max(1, round(span_y * scale))),
        (24, 48, 24),
    )

    def paste(preview: Path, x0: int, y0: int, w: int, h: int) -> None:
        if not preview.exists():
            log(f"no preview {preview.name}")
            return
        with Image.open(preview) as src:
            image = src.convert("RGB").resize(
                (max(1, round(w * scale)), max(1, round(h * scale))),
                Image.BILINEAR,
            )
        canvas.paste(image, (round(x0 * scale), round(y0 * scale)))

    log("opening city preview")
    paste(OUT / "SpringfieldMO_preview.png", DX, DY, 21000, 21000)
    for town in spec["towns"]:
        px, py = town["place_cell"]
        tw, th = town["tiles"]
        paste(
            KNOX / "output" / town["map"] / f"{town['map']}_preview.png",
            px * 256 + DX,
            py * 256 + DY,
            tw,
            th,
        )
    marks = {
        kind: [(x + DX, y + DY) for x, y in spots]
        for kind, spots in collect().items()
    }
    image = paint(canvas, marks, span_x, span_y)
    for folder in (INST, OUT):
        dest = folder / "spawnSelectImagePyramid.zip"
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as zipped:
            zipped.writestr(
                "pyramid.txt",
                "VERSION=1\n"
                f"bounds=0 0 {max_x} {max_y}\n"
                f"imageSize={image.width} {image.height}\n"
                "minFilter=linear\nmagFilter=linear\n"
                "clampS=clamp_to_edge\nclampT=clamp_to_edge\n",
            )
            level = 0
            current = image
            while True:
                cols = -(-current.width // 256)
                rows = -(-current.height // 256)
                zipped.writestr(f"{level}/", b"")
                for cx in range(cols):
                    for cy in range(rows):
                        tile = Image.new("RGB", (256, 256), (24, 48, 24))
                        tile.paste(
                            current.crop(
                                (
                                    cx * 256,
                                    cy * 256,
                                    min(current.width, (cx + 1) * 256),
                                    min(current.height, (cy + 1) * 256),
                                )
                            )
                        )
                        raw = io.BytesIO()
                        tile.save(raw, format="PNG")
                        zipped.writestr(f"{level}/tile{cx}x{cy}.png", raw.getvalue())
                if cols <= 3 and rows <= 3:
                    break
                current = current.resize(
                    (max(1, -(-current.width // 2)), max(1, -(-current.height // 2))),
                    Image.BILINEAR,
                )
                level += 1
    log(f"pyramid bounds=0 0 {max_x} {max_y} image={image.width}x{image.height}")


def _replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text and old not in text:
        return
    if old not in text:
        raise SystemExit(f"{path.name} has neither the old nor the new text: {old}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def shift_code() -> None:
    for path in (
        ROOT / "tools" / "SpringfieldSquare.lua",
        MOD / "common" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldSquare.lua",
    ):
        _replace_once(path, "local STAGE_X0, STAGE_X1 = 10750, 10762",
                      "local STAGE_X0, STAGE_X1 = 13310, 13322")
        _replace_once(path, "local STAGE_Y0, STAGE_Y1 = 7584, 7591",
                      "local STAGE_Y0, STAGE_Y1 = 9120, 9127")
        _replace_once(
            path,
            "(x == 10750 or x == 10798) and y >= 7596 and y <= 7624",
            "(x == 13310 or x == 13358) and y >= 9132 and y <= 9160",
        )
        _replace_once(path, "(x == 10750) and TREE or BUSH", "(x == 13310) and TREE or BUSH")
        _replace_once(
            path,
            "(x == 10778 or x == 10780 or x == 10776) and (y == 7614 or y == 7616 or y == 7618)",
            "(x == 13338 or x == 13340 or x == 13336) and (y == 9150 or y == 9152 or y == 9154)",
        )
        _replace_once(
            path,
            "not (x == 10778 and y == 7616)",
            "not (x == 13338 and y == 9152)",
        )
        _replace_once(
            path,
            "    if x < 10748 or x > 10802 or y < 7580 or y > 7630 then return end\n",
            "    -- Post-rebase tiles. The box must contain the stage, tree rows and stone ring.\n"
            "    if x < 13308 or x > 13362 or y < 9116 or y > 9166 then return end\n",
        )

    for path in (
        ROOT / "tools" / "SpringfieldSide.lua",
        MOD / "common" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldSide.lua",
    ):
        _replace_once(
            path,
            "local X, Y, Z = 10798, 7612, 0\n",
            "-- Post-rebase tile, east side of the Square.\n"
            "local X, Y, Z = 13358, 9148, 0\n",
        )

    pair = re.compile(r"\bx = (-?\d+), y = (-?\d+)")

    def zone(match: re.Match) -> str:
        return f"x = {int(match.group(1)) + DX}, y = {int(match.group(2)) + DY}"

    for path in (
        ROOT / "tools" / "SpringfieldCheese.lua",
        MOD / "common" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldCheese.lua",
    ):
        text = path.read_text(encoding="utf-8")
        if "x = 17030, y = 4475" in text:
            path.write_text(pair.sub(zone, text), encoding="utf-8", newline="\n")
        elif "x = 19590, y = 6011" not in text:
            raise SystemExit(f"{path} cheese zones are neither old nor new")

    key = re.compile(r"\[\"(\d+):(\d+)\"\]")

    def sign_key(match: re.Match) -> str:
        return f'["{int(match.group(1)) + DX}:{int(match.group(2)) + DY}"]'

    for path in (
        ROOT / "tools" / "SpringfieldLandmarks.lua",
        MOD / "common" / "media" / "lua" / "server" / "KnoxMap" / "SpringfieldLandmarks.lua",
    ):
        text = path.read_text(encoding="utf-8")
        if "10772:7607" in text:
            path.write_text(key.sub(sign_key, text), encoding="utf-8", newline="\n")
        elif "13332:9143" not in text:
            raise SystemExit(f"{path} sign keys are neither old nor new")

    places = ROOT / "tools" / "make_springfield_signs.py"
    text = places.read_text(encoding="utf-8")
    if "10772, 7607" in text:
        coord = re.compile(r", (\d+), (\d+), (\"[^\"]*\")\)")

        def place(match: re.Match) -> str:
            return (
                f", {int(match.group(1)) + DX}, {int(match.group(2)) + DY}, "
                f"{match.group(3)})"
            )

        places.write_text(coord.sub(place, text), encoding="utf-8", newline="\n")
    elif "13332, 9143" not in text:
        raise SystemExit("sign places are neither old nor new")

    under = ROOT / "tools" / "add_underground.py"
    _replace_once(under, "CX, CY = 66, 17", "CX, CY = 76, 23")
    _replace_once(
        under,
        "ORIGIN = (CX * 256, CY * 256)  # 16896, 4352",
        "ORIGIN = (CX * 256, CY * 256)  # 19456, 5888",
    )
    _replace_once(
        under,
        "cells_xy = [(66, 17), (67, 17), (68, 17)]",
        "cells_xy = [(CX, CY), (CX + 1, CY), (CX + 2, CY)]",
    )
    text = under.read_text(encoding="utf-8")
    if "cells[66]" in text:
        under.write_text(text.replace("cells[66]", "cells[CX]"), encoding="utf-8", newline="\n")

    layout = ROOT / "tools" / "underground_layout.json"
    data = json.loads(layout.read_text(encoding="utf-8"))
    if data["cell"] == [66, 17]:
        data["cell"] = [76, 23]
        data["gate_world"] = [data["gate_world"][0] + DX, data["gate_world"][1] + DY]
        for zone in data["zones"]:
            zone["x"] += DX
            zone["y"] += DY
        layout.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    elif data["cell"] != [76, 23]:
        raise SystemExit(f"underground cell is {data['cell']}")

    spawns = ROOT / "tools" / "fix_downtown_spawns.py"
    _replace_once(
        spawns,
        "    ox, oy = world_origin_from_lots(map_dir)\n"
        "    downtown = (LOCAL_PARK_CENTRAL[0] + ox, LOCAL_PARK_CENTRAL[1] + oy)\n"
        "    print(f\"origin={ox},{oy} downtown={downtown}\")\n"
        "    chosen = pick_downtown(args.project, ox, oy, downtown)\n",
        "    # Footprints are the city at its own 0,0. After the origin rebase\n"
        "    # that corner is cell 10,6. The minimum lot cell is a satellite.\n"
        "    ox, oy = 2560, 1536\n"
        "    downtown = (LOCAL_PARK_CENTRAL[0] + ox, LOCAL_PARK_CENTRAL[1] + oy)\n"
        "    print(f\"city origin={ox},{oy} downtown={downtown}\")\n"
        "    chosen = pick_downtown(args.project, ox, oy, downtown)\n",
    )

    src = ROOT / "tools" / "SpringfieldWorldNames.lua"
    dst = MOD / "common" / "media" / "lua" / "client" / "KnoxMap" / "SpringfieldWorldNames.lua"
    shutil.copy2(src, dst)


def verify() -> None:
    for folder in (INST, LOTS_OUT):
        count, min_x, max_x, min_y, max_y = lot_counts(folder)
        if count != 7425 or min_x < 0 or min_y < 0 or max_x != 103 or max_y != 99:
            raise SystemExit(
                f"{folder} lots {count} x {min_x}..{max_x} y {min_y}..{max_y}"
            )
        for path in folder.iterdir():
            if path.suffix not in {".lotheader", ".lotpack", ".bin"}:
                continue
            if path.name.startswith("__rebase_") or "-" in path.name:
                raise SystemExit(f"leftover {path.name}")
    city = INST / "10_6.lotheader"
    expected = load_state().get("city_bytes")
    if expected and city.stat().st_size != expected:
        raise SystemExit(f"city cell 10_6 is {city.stat().st_size} bytes, expected {expected}")
    for name in ("2_6.lotheader", "25_0.lotheader", "0_16.lotheader", "76_23.lotheader"):
        if not (INST / name).exists() or not (LOTS_OUT / name).exists():
            raise SystemExit(f"missing {name}")
    bunker = (INST / "76_23.lotheader").read_bytes()
    if b"sgf_cheesebunker" not in bunker or b"sgf_lecompte" not in bunker:
        raise SystemExit("bunker rooms are not in cell 76,23")
    info = (INST / "map.info").read_text(encoding="utf-8")
    if "zoomX=13340" not in info or "zoomY=9143" not in info:
        raise SystemExit("map.info zoom was not moved onto the Square")
    ann = (INST / "worldmap-annotations.lua").read_text(encoding="utf-8")
    if "13332, 9143" not in ann or 'addUntranslatedText("Park Central Square"' not in ann:
        raise SystemExit("Park Central label did not move")
    if re.search(r'<cell x="-\d+"', (INST / "worldmap.xml").read_text(encoding="utf-8")[:2000]):
        raise SystemExit("worldmap still opens on a negative cell")
    # The whole file is large; a negative cell tag is the failure.
    blob = (INST / "worldmap.xml").read_bytes()
    if b'<cell x="-' in blob or b'<cell x="0" y="-' in blob:
        raise SystemExit("worldmap still has a negative cell")
    width, height = _bin_size(INST / "worldmap.xml.bin")
    if width < 104 or height < 100:
        raise SystemExit(f"paper map grid is {width}x{height}")
    pyramid = (INST / "spawnSelectImagePyramid.zip").read_bytes()[:400]
    if b"bounds=0 0 " not in pyramid or b"bounds=-" in pyramid:
        raise SystemExit("spawn picture bounds do not start at 0,0")
    street_min = [10**12, 10**12]
    street_max = [-1, -1]
    for x, y in POINT_RE.findall((INST / "streets.xml").read_text(encoding="utf-8")):
        sx, sy = float(x), float(y)
        street_min[0] = min(street_min[0], sx)
        street_min[1] = min(street_min[1], sy)
        street_max[0] = max(street_max[0], sx)
        street_max[1] = max(street_max[1], sy)
    if street_min[0] < 0 or street_min[1] < 0 or street_max[0] > LOT_X1 or street_max[1] > LOT_Y1:
        raise SystemExit(f"streets outside the lot grid {street_min} {street_max}")
    log(
        f"verified 7425 lots, city at 10_6, bunker at 76_23, "
        f"paper map {width}x{height}, zoom 13340,9143"
    )


def main() -> None:
    # The old stitched map's pipeline: it writes the main checkout's KnoxMap output and
    # the Workshop map. The metro rebuild places its one region with place_metro.py.
    # Refused on the metro map (tools/metro_region.json present) and with SPRINGFIELD_REBUILD=1.
    _os = __import__("os")
    __import__("sys").path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    __import__("lots_target").refuse_old_map_tool("rebase_origin.py")
    if pz_running():
        raise SystemExit("ProjectZomboid64 is running; quit it before moving the map")
    state = load_state()
    if state.get("shift") != [DX_CELLS, DY_CELLS]:
        raise SystemExit(f"state shift is {state.get('shift')}, this script is {[DX_CELLS, DY_CELLS]}")
    log("rebase origin +10 cells x, +6 cells y")

    if not done(state, "lots"):
        origin = INST / "0_0.lotheader"
        if origin.exists():
            state["city_bytes"] = origin.stat().st_size
            save_state(state)
        rename_lots(INST)
        rename_lots(LOTS_OUT)
        city = INST / "10_6.lotheader"
        if not city.exists():
            raise SystemExit("city cell 0_0 did not land on 10_6")
        if state.get("city_bytes") and city.stat().st_size != state["city_bytes"]:
            raise SystemExit("city cell changed size during the rename")
        finish(state, "lots")

    if not done(state, "text"):
        shift_streets(INST / "streets.xml")
        shift_streets(OUT / "streets.xml")
        shift_objects(INST / "objects.lua")
        shift_annotations(INST / "worldmap-annotations.lua")
        shift_annotations(OUT / "worldmap-annotations.lua")
        shift_spawn_file(INST / "spawnpoints.lua")
        shift_spawn_file(OUT / "downtown_spawnpoints.lua")
        shift_map_info(INST / "map.info")
        shift_selector(
            MOD / "common" / "media" / "lua" / "shared" / "KnoxMap" / "SpringfieldMO_SpawnSelector.lua"
        )
        finish(state, "text")

    if not done(state, "clip"):
        clip_streets(INST / "streets.xml")
        clip_streets(OUT / "streets.xml")
        finish(state, "clip")

    missing: list = []
    if not done(state, "worldmap"):
        same = fingerprint(INST / "worldmap.xml") == fingerprint(OUT / "worldmap.xml")
        missing = rewrite_worldmap(INST / "worldmap.xml", collect=True)
        if same and "sgf-origin0" not in tail(OUT / "worldmap.xml"):
            shutil.copy2(INST / "worldmap.xml", OUT / "worldmap.xml")
            log("worldmap output copied from the workshop file")
        elif "sgf-origin0" not in tail(OUT / "worldmap.xml"):
            rewrite_worldmap(OUT / "worldmap.xml", collect=False)
        finish(state, "worldmap")
    else:
        cache = KNOX / "logs" / "sgf-origin0-missing.json"
        if not done(state, "bin"):
            missing = json.loads(cache.read_text(encoding="utf-8"))

    if not done(state, "bin"):
        if not missing:
            missing = json.loads(
                (KNOX / "logs" / "sgf-origin0-missing.json").read_text(encoding="utf-8")
            )
        rebuild_bin(
            missing,
            INST / "worldmap.xml.bin",
            [INST / "worldmap.xml.bin", OUT / "worldmap.xml.bin"],
        )
        finish(state, "bin")

    if not done(state, "pyramid"):
        rebuild_pyramid()
        finish(state, "pyramid")

    if not done(state, "code"):
        shift_code()
        finish(state, "code")

    verify()
    log("DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log(f"FAILED {exc}")
        raise
