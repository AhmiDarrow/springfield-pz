#!/usr/bin/env python3
"""Springfield's stops for Map to Map Bus (tools/SpringfieldBusStops.lua).

Loads the bus core from the Map to Map Bus project (../map-to-map-bus or
MAPTOMAPBUS_REPO) into Lua 5.1 (lupa) and checks Springfield's stops. Skips
when that project isn't there. Run as  python tests/test_springfield_bus_stops.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from lupa import lua51

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import lots_target  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BUS = Path(os.environ.get("MAPTOMAPBUS_REPO") or (ROOT.parent / "map-to-map-bus"))
CORE = BUS / "MapToMapBus" / "42" / "media" / "lua" / "shared" / "MapToMapBus" / "MapToMapBus_Core.lua"
STOPS = ROOT / "tools" / "SpringfieldBusStops.lua"

PRELUDE = r"""
function List(t)
    local l = { t = t }
    function l:size() return #self.t end
    function l:get(i) return self.t[i + 1] end
    function l:contains(v) for _, x in ipairs(self.t) do if x == v then return true end end return false end
    return l
end
ACTIVE = List({ "MapToMapBus" })
function getActivatedMods() return ACTIVE end
function getLotDirectories() return List({ "Springfield, Missouri" }) end
function getMapInfo() return nil end
SandboxVars = {}
"""


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    print("ok  ", msg)


def runtime(active):
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(PRELUDE)
    lua.execute(f"ACTIVE = List({{ {active} }})")
    lua.globals().require = lambda name: lua.execute(CORE.read_text(encoding="utf-8")) if "Core" in str(name) else None
    return lua


def main():
    if not CORE.is_file():
        print(f"SKIP: no Map to Map Bus project at {BUS}")
        return
    lua = runtime('"MapToMapBus"')
    lua.execute(STOPS.read_text(encoding="utf-8"))
    # The map's own bounds (tools/metro_region.json region_world, else the old map's cells).
    x0, y0, x1, y1 = lots_target.region_world()
    ids = sorted(str(k) for k in lua.eval("MapToMapBus.stops").keys())
    check(len(ids) == 8 and all(i.startswith("sgf_") for i in ids), "eight Springfield stops registered")
    sq = lua.eval("MapToMapBus.stops.sgf_square")
    check(str(sq.map) == "Springfield, Missouri", "stops use the Springfield map folder")
    for i in ids:
        s = lua.eval(f"MapToMapBus.stops.{i}")
        check(x0 <= s.x < x1 and y0 <= s.y < y1,
              f"{i} sits inside the map's region_world {(x0, y0, x1, y1)}")
    lua.execute("for _, id in ipairs(MapToMapBus.stopOrder) do for _, l in ipairs(MapToMapBus.stops[id].lines) do "
                "assert(MapToMapBus.lines[l], id .. ' uses unknown line ' .. l) end end")
    check(True, "every stop uses a known line")

    off = runtime("")
    off.execute("MapToMapBus = nil")
    off.execute(STOPS.read_text(encoding="utf-8"))
    check(off.eval("MapToMapBus") is None, "does nothing when the bus mod is off")
    print("all passed")


if __name__ == "__main__":
    main()
