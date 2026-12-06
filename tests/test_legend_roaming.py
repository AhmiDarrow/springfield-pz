"""tools/SpringfieldLegends.lua: legends keep to their home ranges, turn up rarely, and leave signs."""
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
store = {}
ModData = { getOrCreate = function(k) store[k] = store[k] or {}; return store[k] end }
function isClient() return false end
function getLotDirectories()
    return { size = function() return 1 end, get = function() return "Springfield, Missouri" end }
end
rand = 0
function ZombRand(n) if n == 3 then return rand % n end return 0 end  -- rand: the sighting-or-sign roll
hours, hour, age, zone, outside, made, items, notes = 6, 12, 100, "Forest", true, {}, {}, {}
px, py, pz = 45708, 38882, 0
function getSandboxOptions()
    return { getOptionByName = function(_, name)
        return { getValue = function() if name == "SpringfieldMO.LegendHours" then return hours end return true end }
    end }
end
function getGameTime()
    return { getHour = function() return hour end, getWorldAgeHours = function() return age end }
end
local function square(x, y)
    return { isOutside = function() return outside end, isWaterSquare = function() return false end,
             isFree = function() return true end, TreatAsSolidFloor = function() return true end,
             getRoom = function() return nil end,
             getZone = function() return { getType = function() return zone end } end,
             AddWorldInventoryItem = function(_, t) items[#items + 1] = t end }
end
player = { getX = function() return px end, getY = function() return py end, getZ = function() return pz end,
           isDead = function() return false end, getCurrentSquare = function() return square(px, py) end,
           getForwardDirection = function() return { getDirection = function() return 0 end } end }
function getSpecificPlayer() return player end
function getCell() return { getGridSquare = function(_, x, y, z) return square(x, y) end } end
function addBloodSplat() end
HaloTextHelper = { addText = function(_, t) notes[#notes + 1] = t end }
function addZombiesInOutfit(x, y, z, n, outfit, f, crawler)
    made[#made + 1] = "zombie"
    local zed = { getModData = function() return {} end }
    return { size = function() return 1 end, get = function() return zed end }
end
SpringfieldLegendsDress = { spawnLegendAnimal = function(x, y, z, name) made[#made + 1] = name; return {} end }
function run(h, hr, zn, out, r)
    hours, hour, zone, outside, rand, made, items, notes = h, hr, zn, out, r or 0, {}, {}, {}
    age = age + 100
    fire("EveryHours")
    return table.concat(made, " "), #items, #notes
end
"""


def runtime():
    lua = lua51.LuaRuntime()
    lua.execute(PRELUDE)
    lua.execute(LUA.read_text(encoding="utf-8"))
    return lua


def test_sighting_in_range():
    lua = runtime()
    run = lua.globals().run
    made, _items, _notes = run(6, 12, "Forest", True)          # at the caverns, by day
    assert made == "Gowrow"


def test_off_and_indoors():
    lua = runtime()
    run = lua.globals().run
    assert run(0, 12, "Forest", True)[0] == ""                 # 0: only the fixed sites
    assert run(6, 12, "Forest", False) == ("", 0, 0)           # never indoors


def test_cooldown():
    lua = runtime()
    g = lua.globals()
    assert g.run(6, 12, "Forest", True)[0] == "Gowrow"
    g.age = g.age - 99                                         # one hour later: too soon
    g.fire("EveryHours")
    assert len(list(g.made.values())) == 1


def test_signs_and_town():
    lua = runtime()
    g = lua.globals()
    # a roll that is not a sighting leaves a sign: bones by day at the caverns
    made, items, notes = g.run(6, 12, "Forest", True, 1)
    assert made == "" and items >= 1 and notes == 1
    # Jordan Creek by day: only the Ratmen's dropped trinkets; at night, Ratmen
    g.px, g.py = 51740, 47440
    made, items, notes = g.run(6, 12, "TownZone", True)
    assert made == "" and items >= 2 and notes == 1
    assert g.run(6, 23, "TownZone", True)[0] == "zombie zombie zombie"
    # town outside the Ratmen's range (the caverns' range reaches it): nothing
    g.px, g.py = 46500, 39000
    assert g.run(6, 23, "TownZone", True) == ("", 0, 0)
    # far from every range: nothing at all
    g.px, g.py = 60000, 45000
    assert g.run(6, 23, "Forest", True) == ("", 0, 0)
