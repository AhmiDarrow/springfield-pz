"""SpringfieldRVCompat.lua: RV Interior's "Get Out From RV" only inside its rooms.

RV Interior treats x > 22500 and y > 12000 as inside an RV. After the move to
cells 150..253 x 150..249 that matched all of Springfield.
"""
from __future__ import annotations

from pathlib import Path

from lupa import lua51

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "SpringfieldRVCompat.lua"

PRELUDE = r"""
function isServer() return false end
Events = setmetatable({}, { __index = function(t, k)
    local e = { list = {} }
    e.Add = function(f) table.insert(e.list, f) end
    e.Remove = function(f)
        for i, g in ipairs(e.list) do if g == f then table.remove(e.list, i) return end end
    end
    rawset(t, k, e)
    return e
end })
function fire(name, ...)
    local copy = {}
    for i, f in ipairs(Events[name].list) do copy[i] = f end
    for _, f in ipairs(copy) do f(...) end
end
function print() end
_texts = { ContextMenu_GetOutFromRV = "Get Out From RV" }
function getText(k) return _texts[k] or k end
_player = { x = 0, y = 0 }
function _player:getX() return self.x end
function _player:getY() return self.y end
function getSpecificPlayer(n) return _player end
function menu(...)
    local m = { names = { ... } }
    function m:getOptionFromName(n)
        for _, v in ipairs(self.names) do if v == n then return v end end
    end
    function m:removeOptionByName(n)
        for i, v in ipairs(self.names) do if v == n then table.remove(self.names, i) return end end
    end
    return m
end
-- RV Interior multiplayer client's global check
function CheckIfInRV(player) return player:getX() > 22500 and player:getY() > 12000 end
"""


def start():
    lua = lua51.LuaRuntime()
    lua.execute(PRELUDE)
    lua.execute(SRC.read_text(encoding="utf-8"))
    lua.execute('fire("OnGameStart")')
    lua.execute('fire("OnTick")')
    return lua


def names_after_menu(lua, x, y):
    return lua.execute(f"""
        _player.x, _player.y = {x}, {y}
        local m = menu("Walk to", "Get Out From RV")
        fire("OnFillWorldObjectContextMenu", 0, m, {{}})
        return table.concat(m.names, "|")
    """)


def test_exit_option_only_inside_rv_rooms():
    lua = start()
    # Downtown Springfield after the move: RV Interior's own check says "in RV".
    assert names_after_menu(lua, 51740, 47543) == "Walk to"
    # Inside an RV room (first row, first column).
    assert names_after_menu(lua, 22561, 12061) == "Walk to|Get Out From RV"


def test_multiplayer_check_is_replaced():
    lua = start()
    check = lua.eval("CheckIfInRV")
    downtown = lua.execute("local p = { getX = function() return 51740 end, getY = function() return 47543 end } return p")
    room = lua.execute("local p = { getX = function() return 23000 end, getY = function() return 12300 end } return p")
    assert check(downtown) is False
    assert check(room) is True


def test_no_rv_mod_no_change():
    lua = lua51.LuaRuntime()
    lua.execute(PRELUDE)
    lua.execute("_texts = {} CheckIfInRV = nil")
    lua.execute(SRC.read_text(encoding="utf-8"))
    lua.execute('fire("OnGameStart")')
    lua.execute('fire("OnTick")')
    assert lua.eval("CheckIfInRV") is None
    assert names_after_menu(lua, 51740, 47543) == "Walk to|Get Out From RV"


if __name__ == "__main__":
    test_exit_option_only_inside_rv_rooms()
    test_multiplayer_check_is_replaced()
    test_no_rv_mod_no_change()
    print("rv compat ok")
