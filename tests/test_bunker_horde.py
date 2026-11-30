"""tools/SpringfieldCheese.lua: the bunker's dead spawn block by block as the squares load, once."""
from __future__ import annotations

from pathlib import Path

from lupa import lua51

LUA = Path(__file__).resolve().parents[1] / "tools" / "SpringfieldCheese.lua"

PRELUDE = r"""
Events = setmetatable({}, { __index = function(t, k)
    local e = { list = {} }
    e.Add = function(f) table.insert(e.list, f) end
    rawset(t, k, e)
    return e
end })
local store = {}
ModData = { getOrCreate = function(k) store[k] = store[k] or {}; return store[k] end }
function isClient() return false end
edge, total, calls = 0, 0, 0
function getCell() return { getGridSquare = function(_, x, y, z) if y < edge then return {} end end } end
function addZombiesInOutfitArea(x1, y1, x2, y2, z, n)
    assert(y2 < edge and z == -2)        -- never on a square that is not loaded
    total, calls = total + n, calls + 1
end
function minute() for _, f in ipairs(Events.EveryOneMinute.list) do f() end end
"""


def test_blocks():
    lua = lua51.LuaRuntime()
    lua.execute(PRELUDE)
    lua.execute(LUA.read_text(encoding="utf-8"))
    g = lua.globals()
    g.edge = 44400                       # the bunker's north part loaded
    g.minute()
    part = g.total
    g.minute()
    assert 0 < part == g.total           # and not twice
    g.edge = 99999
    g.minute()
    whole = g.total
    g.minute()
    assert part < whole == g.total and 230 <= whole <= 250   # 120 + 70 + 50 by room, rounded by block
