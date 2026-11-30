"""The paper-map crops in tools/SpringfieldLootMaps.lua match tools/metro_region.json.

Lua cannot read the region file, so the crops are written out by hand; this keeps
them honest when the region is widened or the warp retuned. Each crop is the box
with exclusive edges minus one (setBoundsInSquares is inclusive):

    SgfMapMetro        region_world
    SgfMapSpringfield  city_world_box
    SgfMap<Town>       the town's world_box (SgfMapCaverns for Fantastic Caverns)

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_loot_map_bounds.py
    py -3 -I tests/test_loot_map_bounds.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LUA = REPO / "tools" / "SpringfieldLootMaps.lua"
REGION = REPO / "tools" / "metro_region.json"
CROP = re.compile(r"LootMaps\.Init\.(\w+) = function\(mapUI\)\s+crop\(mapUI, (\d+), (\d+), (\d+), (\d+)\)")


def expected() -> dict[str, tuple[int, int, int, int]]:
    spec = json.loads(REGION.read_text(encoding="utf-8"))

    def inclusive(box):
        x0, y0, x1, y1 = (int(v) for v in box)
        return x0, y0, x1 - 1, y1 - 1

    out = {"SgfMapMetro": inclusive(spec["region_world"]),
           "SgfMapSpringfield": inclusive(spec["city_world_box"])}
    for t in spec["towns"]:
        name = "SgfMapCaverns" if t["key"] == "caverns" else f"SgfMap{t['name']}"
        out[name] = inclusive(t["world_box"])
    return out


def test_crops_match_region():
    found = {m[0]: tuple(int(v) for v in m[1:]) for m in CROP.findall(LUA.read_text(encoding="utf-8"))}
    want = expected()
    bad = [f"{k}: crop{found.get(k)} in {LUA.name}, metro_region.json gives crop{v}"
           for k, v in want.items() if found.get(k) != v]
    extra = sorted(set(found) - set(want))
    assert not bad and not extra, "\n".join(bad + [f"{k}: no box in metro_region.json" for k in extra])
    print(f"ok  {len(want)} loot-map crops match metro_region.json")


if __name__ == "__main__":
    test_crops_match_region()
    sys.exit(0)
