"""Rewrite Springfield spawnpoints.lua to homes near Park Central Square.

KnoxMap's default picker spreads houses across the whole city (farthest-point
sampling), so unemployed starts land on the map edge. This keeps ~12 indoor
starts within ~700 tiles of downtown.

Usage:
  .\\tools\\knoxmap\\KnoxMap\\.venv\\Scripts\\python.exe tools\\fix_downtown_spawns.py
  # optional: --mod-root PATH --project PATH
"""
from __future__ import annotations

import argparse
import math
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOX = os.path.join(ROOT, "tools", "knoxmap", "KnoxMap")
sys.path.insert(0, KNOX)
os.chdir(KNOX)

from knoxbuild.population import load_footprints  # noqa: E402

# Local tile of Park Central when the installed lots started at cell 82,0
# (world 31772,7607 with ox=20992). Re-anchored if lot origin changes.
LOCAL_PARK_CENTRAL = (31772 - 20992, 7607 - 0)  # ≈ 10780, 7607
RADIUS = 700
LIMIT = 12
MIN_SEP = 80


def _inner_tile(x0, y0, mask):
    m = mask.astype(bool)
    core = m.copy()
    core[1:, :] &= m[:-1, :]
    core[:-1, :] &= m[1:, :]
    core[:, 1:] &= m[:, :-1]
    core[:, :-1] &= m[:, 1:]
    ys, xs = np.nonzero(core if core.any() else m)
    if len(xs) == 0:
        return None
    cy, cx = ys.mean(), xs.mean()
    i = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
    return x0 + int(xs[i]), y0 + int(ys[i])


def world_origin_from_lots(map_dir: str) -> tuple[int, int]:
    xs, ys = [], []
    for name in os.listdir(map_dir):
        m = re.match(r"^(\d+)_(\d+)\.lotheader$", name)
        if m:
            xs.append(int(m.group(1)))
            ys.append(int(m.group(2)))
    if not xs:
        return 0, 0
    return min(xs) * 256, min(ys) * 256


def find_map_dir(mod_root: str) -> str | None:
    maps = os.path.join(mod_root, "common", "media", "maps")
    if not os.path.isdir(maps):
        return None
    for name in sorted(os.listdir(maps)):
        if name.startswith("Springfield"):
            return os.path.join(maps, name)
    return None


def pick_downtown(project: str, ox: int, oy: int, downtown: tuple[int, int]):
    fp = next(
        os.path.join(project, e)
        for e in os.listdir(project)
        if e.endswith("_footprints.npz")
    )
    homes = [b for b in load_footprints(fp) if b[4] in ("house", "apartment")]
    spots = []
    for radius in (RADIUS, 1200, 2000):
        spots = []
        for x0, y0, mask, _l, kind in homes:
            t = _inner_tile(x0, y0, mask)
            if not t:
                continue
            wx, wy = t[0] + ox, t[1] + oy
            d = math.hypot(wx - downtown[0], wy - downtown[1])
            if d <= radius:
                spots.append((wx, wy, d, kind))
        if len(spots) >= 4:
            break
    spots.sort(key=lambda s: s[2])
    chosen = []
    for wx, wy, d, kind in spots:
        if any(math.hypot(wx - cx, wy - cy) < MIN_SEP for cx, cy, *_ in chosen):
            continue
        chosen.append((wx, wy, d, kind))
        if len(chosen) >= LIMIT:
            break
    if not chosen:
        chosen = [(downtown[0], downtown[1], 0.0, "square")]
    return chosen


def write_spawnpoints(path: str, chosen) -> None:
    body = ",\n".join(
        f"      {{ posX = {int(wx)}, posY = {int(wy)}, posZ = 0 }}"
        for wx, wy, *_ in chosen
    )
    lua = (
        "function SpawnPoints()\n"
        "  return {\n"
        "    unemployed = {\n"
        f"{body}\n"
        "    }\n"
        "  }\n"
        "end\n"
    )
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(lua)


def patch_map_info(path: str, downtown: tuple[int, int]) -> None:
    if not os.path.exists(path):
        return
    lines = open(path, encoding="utf-8").read().splitlines()
    out = []
    seen = {"zoomX": False, "zoomY": False, "zoomS": False}
    for line in lines:
        if line.startswith("zoomX="):
            out.append(f"zoomX={downtown[0]}")
            seen["zoomX"] = True
        elif line.startswith("zoomY="):
            out.append(f"zoomY={downtown[1]}")
            seen["zoomY"] = True
        elif line.startswith("zoomS="):
            out.append("zoomS=14")
            seen["zoomS"] = True
        else:
            out.append(line)
    if not seen["zoomX"]:
        out.append(f"zoomX={downtown[0]}")
    if not seen["zoomY"]:
        out.append(f"zoomY={downtown[1]}")
    if not seen["zoomS"]:
        out.append("zoomS=14")
    # LF, as the shipped map.info has it.
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def target(mod_root: str | None = None) -> str | None:
    """The map folder spawnpoints.lua and map.info are written in: --mod-root's
    map, else SPRINGFIELD_LOTS, through tools/lots_target.py (metro map: required,
    game folders and the main checkout refused)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lots_target
    if mod_root:
        return find_map_dir(str(lots_target.guard(mod_root, "mod folder")))
    return str(lots_target.lots_dir())


def main() -> int:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lots_target
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--project",
        default=str(lots_target.knox_project()),   # SpringfieldMetro on the metro map, else SpringfieldMO
    )
    ap.add_argument(
        "--mod-root", default=None,
        help="mod folder whose common/media/maps/Springfield* is written (default: SPRINGFIELD_LOTS)",
    )
    args = ap.parse_args()
    map_dir = target(args.mod_root)
    lots_target.guard(args.project, "KnoxMap project")   # downtown_spawnpoints.lua is written there
    if not map_dir or not os.path.isdir(map_dir):
        print("FATAL: Springfield map folder not found:", args.mod_root or map_dir)
        return 1
    # Footprints are the KnoxMap project at its own 0,0: the city canvas
    # (live 40960,39936) for SpringfieldMO, region_world x0,y0 for SpringfieldMetro.
    # Park Central is a city canvas tile in both.
    ox, oy = lots_target.project_origin()
    cx, cy = lots_target.CITY_OFFSET
    downtown = (LOCAL_PARK_CENTRAL[0] + cx, LOCAL_PARK_CENTRAL[1] + cy)
    print(f"project origin={ox},{oy} downtown={downtown}")
    chosen = pick_downtown(args.project, ox, oy, downtown)
    sp = os.path.join(map_dir, "spawnpoints.lua")
    write_spawnpoints(sp, chosen)
    patch_map_info(os.path.join(map_dir, "map.info"), downtown)
    write_spawnpoints(os.path.join(args.project, "downtown_spawnpoints.lua"), chosen)
    for wx, wy, d, kind in chosen:
        print(f"  {wx},{wy} dist={d:.0f} {kind}")
    print("wrote", sp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
