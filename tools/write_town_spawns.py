"""Indoor unemployed starts for the towns outside the city.

Metro map (tools/metro_region.json present): the homes come from the one
SpringfieldMetro project (footprints at its own 0,0 = live region_world x0,y0);
each town takes the homes inside its world_box. Battlefield is part of the
city there, so it has no start file of its own; Fantastic Caverns is no town.
Old stitched map: footprints are each town's own 0,0, live tiles are local
plus (place_cell + origin shift) * 256.

Downtown Springfield is spawnpoints.lua: on the metro map the homes within 700 tiles
of Park Central Square in no town; on the old map fix_downtown_spawns.py's. Files go to the map folder (SPRINGFIELD_LOTS, required on the
metro map), tools/spawns/, and the mod's server/ folder (SPRINGFIELD_MOD; skipped
when it is unset on the metro map). tools/lots_target.py resolves and guards both.
This does not stitch, rebase, or install.

Usage:
  tools\\knoxmap\\KnoxMap\\.venv\\Scripts\\python.exe tools\\write_town_spawns.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOX = os.path.join(ROOT, "tools", "knoxmap", "KnoxMap")
sys.path.insert(0, KNOX)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from knoxbuild.population import load_footprints  # noqa: E402
import lots_target  # noqa: E402

SHIFT = lots_target.CITY_SHIFT_CELLS   # old stitched map: origin shift in cells
CELL = 256
LIMIT = 8
TOOLS_MAP = os.path.join(ROOT, "tools", "spawns", "map")
TOOLS_SERVER = os.path.join(ROOT, "tools", "spawns", "server")
# The map folder name the game sees in the shipped mod (spawnregions paths).
MAP_FOLDER = "Springfield, Missouri"

# Character-creation list of the old stitched map. Fantastic Caverns is a map
# sheet, not a town start.
STARTS = (
    ("Battlefield", "spawn_battlefield.lua"),
    ("Nixa", "spawn_nixa.lua"),
    ("Ozark", "spawn_ozark.lua"),
    ("Willard", "spawn_willard.lua"),
    ("Republic", "spawn_republic.lua"),
    ("Strafford", "spawn_strafford.lua"),
    ("Rogersville", "spawn_rogersville.lua"),
)


def targets() -> tuple[str, str | None]:
    """(map folder, server spawnregions file or None), resolved and guarded by
    tools/lots_target.py when the tool runs, not on import."""
    mod = lots_target.side_mod_dir()
    server = os.path.join(str(mod), "server", "Springfield, Missouri_spawnregions.lua") if mod else None
    return str(lots_target.lots_dir()), server


def metro_starts() -> list[tuple[str, str]]:
    """(title, file) per metro town, Fantastic Caverns left out, in metro_region.json order."""
    return [(t.title, f"spawn_{t.key}.lua") for t in lots_target.towns(include_caverns=False)]


def inner_tile(x0: int, y0: int, mask: np.ndarray):
    m = mask.astype(bool)
    core = m.copy()
    core[1:, :] &= m[:-1, :]
    core[:-1, :] &= m[1:, :]
    core[:, 1:] &= m[:, :-1]
    core[:, :-1] &= m[:, 1:]
    ys, xs = np.nonzero(core if core.any() else m)
    if len(xs) == 0:
        return None
    cy, cx = float(ys.mean()), float(xs.mean())
    i = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
    return x0 + int(xs[i]), y0 + int(ys[i])


def kind_base(kind: str) -> str:
    return str(kind).split(":", 1)[0]


def pick_spread(spots: list[tuple[int, int]], limit: int) -> list[tuple[int, int]]:
    if not spots:
        return []
    cx = sum(p[0] for p in spots) / len(spots)
    cy = sum(p[1] for p in spots) / len(spots)
    span = max(
        max(p[0] for p in spots) - min(p[0] for p in spots),
        max(p[1] for p in spots) - min(p[1] for p in spots),
        1,
    )
    sep = max(60, span // 6)
    pool = sorted(spots, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    while sep >= 40:
        chosen = [pool[0]]
        rest = pool[1:]
        while len(chosen) < limit and rest:
            best_i = 0
            best_d = -1.0
            for i, (x, y) in enumerate(rest):
                d = min((x - cx0) ** 2 + (y - cy0) ** 2 for cx0, cy0 in chosen)
                if d > best_d:
                    best_d = d
                    best_i = i
            if best_d < sep * sep:
                break
            chosen.append(rest.pop(best_i))
        if len(chosen) >= min(4, limit) or sep == 40:
            return chosen
        sep = max(40, sep // 2)
    return chosen


def spawn_lua(points: list[tuple[int, int]]) -> str:
    body = ",\n".join(
        f"      {{ posX = {x}, posY = {y}, posZ = 0 }}" for x, y in points
    )
    return (
        "function SpawnPoints()\n"
        "  return {\n"
        "    unemployed = {\n"
        f"{body}\n"
        "    }\n"
        "  }\n"
        "end\n"
        "-- sgf-origin0\n"
    )


def regions_lua(files: list[tuple[str, str]], header: str) -> str:
    rows = [
        '{ name = "Springfield, Missouri", file = "media/maps/' + MAP_FOLDER + '/spawnpoints.lua" }'
    ]
    for name, filename in files:
        rows.append(
            '{ name = "' + name + '", file = "media/maps/' + MAP_FOLDER + '/' + filename + '" }'
        )
    body = ",\n        ".join(rows)
    return (
        header
        + "function SpawnRegions()\n"
        + "    return {\n"
        + "        " + body + "\n"
        + "    }\n"
        + "end\n"
    )


def homes_of(fp: str, ox: int, oy: int) -> list[tuple[int, int]]:
    """Live tiles of an inner floor tile of every house and apartment in a footprint file."""
    spots = []
    for x0, y0, mask, _lv, kind in load_footprints(fp):
        if kind_base(kind) not in ("house", "apartment"):
            continue
        tile = inner_tile(x0, y0, mask)
        if tile:
            spots.append((tile[0] + ox, tile[1] + oy))
    return spots


def footprints_in(folder: str) -> str:
    return next(os.path.join(folder, name) for name in os.listdir(folder) if name.endswith("_footprints.npz"))


def town_spots() -> list[tuple[str, str, list[tuple[int, int]], tuple[int, int]]]:
    """[(title, file, live home tiles inside the town, town origin)]."""
    out = []
    if lots_target.is_metro():
        ox, oy = lots_target.project_origin()
        every = homes_of(footprints_in(str(lots_target.knox_project())), ox, oy)
        towns = {t.title: t for t in lots_target.towns(include_caverns=False)}
        discs = {s["name"]: s["disc_world_box"] for s in lots_target.metro_spec()["towns"]}
        for title, filename in metro_starts():
            t = towns[title]
            # In the town, not anywhere in its world box: the box is 7 to 12 km wide and pick_spread
            # takes its far corners (installed map of 2026-11-22: starts up to 5 km out in farmland).
            cx, cy = (discs[title][0] + discs[title][2]) // 2, (discs[title][1] + discs[title][3]) // 2
            out.append((title, filename, [(x, y) for x, y in every if t.holds(x, y)
                                          and (x - cx) ** 2 + (y - cy) ** 2 <= DOWNTOWN_RADIUS ** 2], t.box[:2]))
        return out
    bounds = os.path.join(ROOT, "bounds", "satellites.json")
    towns = {t["title"]: t for t in json.load(open(bounds, encoding="utf-8"))["towns"]}
    for title, filename in STARTS:
        town = towns[title]
        ox = (int(town["place_cell"][0]) + SHIFT[0]) * CELL
        oy = (int(town["place_cell"][1]) + SHIFT[1]) * CELL
        x2 = ox + int(town["cells"][0]) * CELL
        y2 = oy + int(town["cells"][1]) * CELL
        every = homes_of(footprints_in(os.path.join(KNOX, "output", town["map"])), ox, oy)
        out.append((title, filename, [(x, y) for x, y in every if ox <= x < x2 and oy <= y < y2], (ox, oy)))
    return out


SQUARE_OSM = os.path.join(ROOT, "tools", "park_central_square_osm.json")
SQUARE_OUTLINE = 298458667     # build_square.OUTLINE_ID
DOWNTOWN_RADIUS = 700          # fix_downtown_spawns.py's: starts near downtown, not on the city edge
DOWNTOWN_LIMIT = 12


def downtown_spots() -> list[tuple[int, int]]:
    """Metro: live home tiles within DOWNTOWN_RADIUS of Park Central Square and in no town.
    Nothing else writes the city's spawnpoints.lua on the metro map (full post run 2026-11-22)."""
    with open(SQUARE_OSM, encoding="utf-8") as fh:
        pts = next(w for w in json.load(fh)["ways"] if w["id"] == SQUARE_OUTLINE)["pts"]
    cx, cy = sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts)
    ox, oy = lots_target.project_origin()
    towns = lots_target.towns(include_caverns=False)
    return [(x, y) for x, y in homes_of(footprints_in(str(lots_target.knox_project())), ox, oy)
            if (x - cx) ** 2 + (y - cy) ** 2 <= DOWNTOWN_RADIUS ** 2 and not any(t.holds(x, y) for t in towns)]


def main() -> int:
    MAP_DIR, SERVER = targets()
    os.makedirs(TOOLS_MAP, exist_ok=True)
    os.makedirs(TOOLS_SERVER, exist_ok=True)
    if not os.path.isdir(MAP_DIR):
        print("FATAL: map folder missing", MAP_DIR)
        return 1
    written = []
    for title, filename, spots, (ox, oy) in town_spots():
        chosen = pick_spread(spots, LIMIT)
        print(f"{title}: indoor={len(spots)} picked={len(chosen)} origin={ox},{oy}")
        for wx, wy in chosen:
            print(f"  {wx},{wy}")
        if len(chosen) < 1:
            print("FATAL: no indoor house in", title)
            return 1
        text = spawn_lua(chosen)
        for folder_out in (MAP_DIR, TOOLS_MAP):
            path = os.path.join(folder_out, filename)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        written.append((title, filename))
    if lots_target.is_metro():
        chosen = pick_spread(downtown_spots(), DOWNTOWN_LIMIT)
        print(f"Springfield, Missouri (downtown): picked={len(chosen)}")
        if not chosen:
            print("FATAL: no indoor house near Park Central Square")
            return 1
        for folder_out in (MAP_DIR, TOOLS_MAP):
            with open(os.path.join(folder_out, "spawnpoints.lua"), "w", encoding="utf-8", newline="\n") as f:
                f.write(spawn_lua(chosen))
    header = (
        "-- Copy this into Zomboid/Server/ and rename the file to\n"
        "-- <your server name>_spawnregions.lua - the name has to match\n"
        "-- the server, not the map.\n"
    )
    server_text = regions_lua(written, header)
    map_text = regions_lua(written, "")
    with open(os.path.join(MAP_DIR, "spawnregions.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(map_text)
    with open(os.path.join(TOOLS_MAP, "spawnregions.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(map_text)
    if SERVER:
        os.makedirs(os.path.dirname(SERVER), exist_ok=True)
        with open(SERVER, "w", encoding="utf-8", newline="\n") as f:
            f.write(server_text)
    with open(os.path.join(TOOLS_SERVER, "Springfield, Missouri_spawnregions.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(server_text)
    print("wrote spawn regions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
