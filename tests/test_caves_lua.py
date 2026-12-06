"""SpringfieldCaves.lua: zombies go only on free squares of the cave room seen, once.

    python -m pytest tests/test_caves_lua.py
"""
from pathlib import Path

from lupa import lua51

SRC = (Path(__file__).resolve().parents[1] / "tools" / "SpringfieldCaves.lua").read_text(encoding="utf-8")

MOCKS = """
isClient = function() return false end
local store = {}
ModData = { getOrCreate = function(k) store[k] = store[k] or {} return store[k] end }
getLotDirectories = function()
    return { size = function() return 1 end, get = function(_, i) return "Springfield, Missouri" end }
end
local rolls = 0
ZombRand = function(n) rolls = rolls + 1 return (rolls * 7) % n end
spawned = {}
addZombiesInOutfit = function(x, y, z, n, outfit) spawned[#spawned + 1] = { x = x, y = y, z = z, outfit = outfit } end
room = {}
-- A cave room inside a 10 x 10 box; only the middle 4 x 4 is the room.
local def = { getX = function() return 100 end, getY = function() return 200 end, getZ = function() return -3 end,
              getX2 = function() return 110 end, getY2 = function() return 210 end,
              getName = function() return "sgf_cavern" end }
function room:getName() return "sgf_cavern" end
function room:getRoomDef() return def end
local squares = {}
getCell = function()
    return { getGridSquare = function(_, x, y, z)
        local k = x .. ":" .. y
        if not squares[k] then
            local inside = x >= 103 and x <= 106 and y >= 203 and y <= 206
            squares[k] = { getX = function() return x end, getY = function() return y end, getZ = function() return z end,
                           getRoom = function() return inside and room or nil end,
                           isFree = function() return inside end }
        end
        return squares[k]
    end }
end
Events = { OnSeeNewRoom = { Add = function(f) handler = f end } }
-- The room's squares, as the game lists them: the 4 x 4 middle, one blocked.
local own = {}
for x = 103, 106 do for y = 203, 206 do own[#own + 1] = getCell():getGridSquare(x, y, -3) end end
own[1].isFree = function() return false end
function room:getSquares()
    return { size = function() return #own end, get = function(_, i) return own[i + 1] end }
end
"""


def test_falls_back_to_the_bounding_box_without_getSquares():
    L = run()
    L.execute("room.getSquares = nil; handler(room)")
    for i in range(1, L.eval("#spawned") + 1):
        s = L.eval(f"spawned[{i}]")
        assert 103 <= s["x"] <= 106 and 203 <= s["y"] <= 206


def run():
    L = lua51.LuaRuntime()
    L.execute(MOCKS)
    L.execute(SRC)
    return L


def test_spawns_inside_the_room_once():
    L = run()
    L.execute("handler(room)")
    first = L.eval("#spawned")
    assert first >= 1
    for i in range(1, first + 1):
        s = L.eval(f"spawned[{i}]")
        assert 103 <= s["x"] <= 106 and 203 <= s["y"] <= 206 and s["z"] == -3
    L.execute("handler(room)")
    assert L.eval("#spawned") == first          # a room is filled once per save


def test_ignores_rooms_that_are_not_caves():
    L = run()
    L.execute("function room:getName() return 'kitchen' end; handler(room)")
    assert L.eval("#spawned") == 0


def test_gowrow_in_the_caverns_is_rare_and_capped():
    L = run()
    L.execute("""
        SpringfieldLegends = { legendsOn = function() return true end }
        gowrows, bones = 0, 0
        SpringfieldLegendsDress = { spawnLegendAnimal = function() gowrows = gowrows + 1; return {} end }
        addBloodSplat = function() end
        ZombRand = function(n) if n == 100 then return 0 end return n - 1 end   -- every chance roll wins
        local def = room:getRoomDef()
        for i = 1, 5 do
            local x = 100 + i * 20
            local d = { getX = function() return x end, getY = def.getY, getZ = def.getZ,
                        getX2 = function() return x + 10 end, getY2 = def.getY2, getName = def.getName }
            local r = { getName = room.getName, getRoomDef = function() return d end, getSquares = room.getSquares }
            handler(r)
        end
    """)
    assert L.eval("gowrows") == 2                 # at most twice a save


def test_no_gowrow_with_legends_off():
    L = run()
    L.execute("""
        SpringfieldLegends = { legendsOn = function() return false end }
        gowrows = 0
        SpringfieldLegendsDress = { spawnLegendAnimal = function() gowrows = gowrows + 1; return {} end }
        ZombRand = function(n) return 0 end
        handler(room)
    """)
    assert L.eval("gowrows") == 0
