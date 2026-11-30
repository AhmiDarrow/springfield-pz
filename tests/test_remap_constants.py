"""The hand-written warp-derived constants in tools/*.lua match tools/metro_region.json.

Lua cannot run the warp, so the values that metro_remap.build_table() works out
(from the old map's hand-placed tiles and the current warp) are copied into the
Lua files by hand. When the warp is retuned they all go stale at once; this
rebuilds the table in memory and compares every copied value:

    tools/SpringfieldLegends.lua        the Legends sites (city and Caverns)
    tools/SpringfieldPrintMedia.lua     the pins (new_rect)
    tools/SpringfieldBusStops.lua       each stop's kerb and booth
    tools/KnoxMapSpawnSelectFix.lua     SpringfieldTownCentres, the bounds comment
    tools/SpringfieldLootMaps.lua       every crop
    tools/SpringfieldWorldNames.lua     REGION_CELL_X, REGION_CELL_Y and its comments
    tools/SpringfieldRVCompat.lua       the region cells comment
    output/metro/remap_coords.json      the saved table (skipped when absent)

build_table() reads the old map's Lua files from git (metro_remap.OLD_REV) and the
satellite sheets from tools/metro_remap_places.json; without that commit the test
is skipped. To fix a failure:

    py -3 -I tools/metro_remap.py --table
    then copy the values the failure names into the Lua file.

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_remap_constants.py
    py -3 -I tests/test_remap_constants.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
SAVED = REPO / "output" / "metro" / "remap_coords.json"

_TABLE = None


class Skip(Exception):
    pass


def _skip(msg):
    try:
        import pytest
    except ImportError:
        raise Skip(msg)
    pytest.skip(msg)


def table() -> dict[tuple[str, str], dict]:
    global _TABLE
    if _TABLE is None:
        if str(TOOLS) not in sys.path:
            sys.path.insert(0, str(TOOLS))
        import metro_remap as mr
        import subprocess
        have = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{mr.OLD_REV}^{{commit}}"],
                              capture_output=True).returncode == 0
        if not have:
            _skip(f"old map commit {mr.OLD_REV} not in this clone (shallow?)")
        if not (mr.METRO_PROJECT / "SpringfieldMetro.bmp").is_file():
            _skip(f"no generated metro ground at {mr.METRO_PROJECT} (bus booths are placed on it)")
        _TABLE = {}
        for r in mr.build_table():
            _TABLE.setdefault(_key(r), r)
    return _TABLE


def _key(r: dict) -> tuple[str, str]:
    """(first file named, row name): a pin and a Legends site can share a name."""
    return r["file"].split(",")[0].strip(), r["name"]


def spec() -> dict:
    return json.loads((TOOLS / "metro_region.json").read_text(encoding="utf-8"))


def lua(name: str) -> str:
    return (TOOLS / name).read_text(encoding="utf-8")


def _check(bad: list[str]):
    assert not bad, "stale warp constants (run tools/metro_remap.py --table and copy):\n  " + "\n  ".join(bad)


def test_legends_sites():
    t = table()
    bad = []
    found = re.findall(r'\{ id = "([\w-]+)", x = (\d+), y = (\d+)', lua("SpringfieldLegends.lua"))
    assert found
    for sid, x, y in found:
        want = t.get(("tools/SpringfieldLegends.lua", sid))
        if want is not None and [int(x), int(y)] != want["new"]:
            bad.append(f"SpringfieldLegends.lua {sid}: {x},{y} != {want['new']}")
    _check(bad)
    print(f"ok  {len(found)} Legends sites")


def test_print_media_pins():
    t = table()
    bad = []
    found = re.findall(r"local (\w+) = \{ x1 = (\d+), y1 = (\d+), x2 = (\d+), y2 = (\d+) \}",
                       lua("SpringfieldPrintMedia.lua"))
    assert found
    for name, *v in found:
        want = t.get(("tools/SpringfieldPrintMedia.lua", name))
        if want is not None and [int(a) for a in v] != want["new_rect"]:
            bad.append(f"SpringfieldPrintMedia.lua {name}: {v} != {want['new_rect']}")
    _check(bad)
    print(f"ok  {len(found)} print-media pins")


def test_bus_stops():
    t = table()
    bad = []
    found = re.findall(r'\{ "(sgf_\w+)",\s+"[^"]*",\s+(\d+), (\d+), \{[^}]*\}, [-\d.]+, [-\d.]+, '
                       r'\{ (\d+), (\d+), "(\w)" \}', lua("SpringfieldBusStops.lua"))
    assert len(found) >= 8, found
    for sid, kx, ky, bx, by, f in found:
        want = t[("tools/SpringfieldBusStops.lua", sid)]
        if [int(kx), int(ky)] != want["new"]:
            bad.append(f"SpringfieldBusStops.lua {sid} kerb: {kx},{ky} != {want['new']}")
        if "booth" in want and [int(bx), int(by), f] != want["booth"]:
            bad.append(f"SpringfieldBusStops.lua {sid} booth: {bx},{by},{f} != {want['booth']}")
    _check(bad)
    print(f"ok  {len(found)} bus stops")


def test_spawn_select_centres():
    t = table()
    text = lua("KnoxMapSpawnSelectFix.lua")
    block = re.search(r"local SpringfieldTownCentres = \{(.*?)\n\}", text, re.S)
    assert block
    found = re.findall(r"(\w+) = \{ (\d+), (\d+) \}", block.group(1))
    assert found
    bad = []
    for title, x, y in found:
        want = t[("tools/KnoxMapSpawnSelectFix.lua", f"centre:{title.lower()}")]["new"]
        if [int(x), int(y)] != want:
            bad.append(f"KnoxMapSpawnSelectFix.lua {title}: {x},{y} != {want}")
    x0, y0 = spec()["region_world"][:2]
    m = re.search(r"bounds=(\d+) (\d+)", text)
    if not m or (int(m.group(1)), int(m.group(2))) != (x0, y0):
        bad.append(f"KnoxMapSpawnSelectFix.lua bounds comment {m and m.group(0)} != bounds={x0} {y0}")
    _check(bad)
    print(f"ok  {len(found)} spawn-select town centres")


def test_loot_map_crops():
    t = table()
    found = re.findall(r"LootMaps\.Init\.(\w+) = function\(mapUI\)\s+crop\(mapUI, (\d+), (\d+), (\d+), (\d+)\)",
                       lua("SpringfieldLootMaps.lua"))
    crop = {n: t[("tools/SpringfieldLootMaps.lua", n)]["new"] for n, *_ in found}
    bad = [f"SpringfieldLootMaps.lua {n}: {v} != {crop[n]}"
           for n, *v in found if [int(a) for a in v] != crop[n]]
    _check(bad)
    print(f"ok  {len(found)} loot-map crops")


def test_region_cells():
    rc = spec()["region_cells"]
    names = lua("SpringfieldWorldNames.lua")
    rv = lua("SpringfieldRVCompat.lua")
    cells = f"cells {rc[0]}..{rc[2] - 1} x {rc[1]}..{rc[3] - 1}"
    bad = []
    m = re.search(r"REGION_CELL_X, REGION_CELL_Y = (\d+), (\d+)", names)
    if not m or [int(m.group(1)), int(m.group(2))] != rc[:2]:
        bad.append(f"SpringfieldWorldNames.lua REGION_CELL {m and m.groups()} != {rc[:2]}")
    if f"lot cell, {rc[0]},{rc[1]}" not in names:
        bad.append(f"SpringfieldWorldNames.lua comment: no 'lot cell, {rc[0]},{rc[1]}'")
    for fname, text in (("SpringfieldWorldNames.lua", names), ("SpringfieldRVCompat.lua", rv)):
        if cells not in text.replace("\n-- ", " "):
            bad.append(f"{fname} comment: no '{cells}'")
    _check(bad)
    print(f"ok  region cells {rc} in the Lua comments")


def test_saved_table_fresh():
    if not SAVED.is_file():
        _skip(f"{SAVED} not written")
    t = table()
    saved = {}
    for r in json.loads(SAVED.read_text(encoding="utf-8")):
        saved.setdefault(_key(r), r)
    bad = []
    for k, r in t.items():
        s = saved.get(k)
        a = None if s is None else (s.get("new_rect") or s.get("new"))
        b = r.get("new_rect") or r.get("new")
        if a != b:
            bad.append(f"{k}: saved {a} != {b}")
    _check(bad)
    print(f"ok  {SAVED.name} matches build_table ({len(t)} names)")


if __name__ == "__main__":
    try:
        for fn in (test_legends_sites, test_print_media_pins, test_bus_stops, test_spawn_select_centres,
                   test_loot_map_crops, test_region_cells, test_saved_table_fresh):
            fn()
    except Skip as e:
        print("skipped:", e)
    sys.exit(0)
