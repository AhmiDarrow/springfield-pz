"""tools/SpringfieldLegends.lua: roaming legends turn up near a player, by place and hour."""
from __future__ import annotations

from pathlib import Path

from lupa import lua51

LUA = Path(__file__).resolve().parents[1] / "tools" / "SpringfieldLegends.lua"

PRELUDE = r"""
Events = setmetatable({}, { __index = function(t, k)
    local e = { list = {} }
    e.Add = function(f) table.insert(e.list, f) end
    rawset(t, k, e)
    return e
end })
function fire(name) for _, f in ipairs(Events[name].list) do f() end end
local store = {}
ModData = { getOrCreate = function(k) store[k] = store[k] or {}; return store[k] end }
function isClient() return false end
function getLotDirectories()
    return { size = function() return 1 end, get = function() return "Springfield, Missouri" end }
end
function ZombRand(n) return 0 end
hours, hour, zone, outside, made = 6, 12, "Forest", true, {}
function getSandboxOptions()
    return { getOptionByName = function(_, name)
        return { getValue = function() if name == "SpringfieldMO.LegendHours" then return hours end return true end }
    end }
end
function getGameTime() return { getHour = function() return hour end } end
function getSpecificPlayer() return { getX = function() return 1000 end, getY = function() return 2000 end } end
function getCell()
    return { getGridSquare = function(_, x, y, z)
        return { isOutside = function() return outside end,
                 getZone = function() return { getType = function() return zone end } end }
    end }
end
function addZombiesInOutfit(x, y, z, n, outfit, f, crawler)
    made[#made + 1] = x .. "," .. y .. "," .. tostring(crawler)
    local zed = { getModData = function() return {} end }
    return { size = function() return 1 end, get = function() return zed end }
end
function run(h, hr, zn, out)
    hours, hour, zone, outside, made = h, hr, zn, out, {}
    fire("EveryHours")
    return table.concat(made, " ")
end
"""


def test_roaming():
    lua = lua51.LuaRuntime()
    lua.execute(PRELUDE)
    lua.execute(LUA.read_text(encoding="utf-8"))
    run = lua.globals().run
    assert run(6, 12, "Forest", True) == "1035,2000,true"      # a Gowrow, 35 tiles east, by day
    assert run(0, 12, "Forest", True) == ""                    # 0: only the fixed sites
    assert run(6, 12, "Forest", False) == ""                   # never indoors
    assert run(6, 12, "TownZone", True) == ""                  # the town by day: nothing
    assert run(6, 23, "TownZone", True).count("false") == 3    # Ratmen, at night
