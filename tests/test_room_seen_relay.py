"""SpringfieldRoomSeen.lua: on a dedicated server the caves fill from the client's relay, once.

    python -m pytest tests/test_room_seen_relay.py
"""
from pathlib import Path

from lupa import lua51

from test_caves_lua import MOCKS, SRC as CAVES

RELAY = (Path(__file__).resolve().parents[1] / "tools" / "SpringfieldRoomSeen.lua").read_text(encoding="utf-8")

SERVER = """
isClient = function() return false end
isServer = function() return true end
seenAdded = false
Events.OnSeeNewRoom = { Add = function(f) seenAdded = true end }
Events.OnClientCommand = { Add = function(f) command = f end }
getWorld = function() return { getMetaGrid = function() return { getRoomAt = function(_, x, y, z)
    if x >= 103 and x <= 106 and y >= 203 and y <= 206 and z == -3 then
        return { getIsoRoom = function() return room end } end
    return nil end } end } end
player = { getX = function() return 104 end, getY = function() return 204 end }
far = { getX = function() return 900 end, getY = function() return 900 end }
"""


def server():
    L = lua51.LuaRuntime()
    L.execute(MOCKS)
    L.execute(SERVER)
    L.execute(RELAY)
    L.execute(CAVES)
    return L


def test_server_fills_a_relayed_cave_once():
    L = server()
    L.execute('command("SgfRoom", "seen", player, {x = 104, y = 204, z = -3})')
    first = L.eval("#spawned")
    assert first >= 1
    L.execute('command("SgfRoom", "seen", player, {x = 105, y = 205, z = -3})')
    assert L.eval("#spawned") == first


def test_server_ignores_far_or_bad_reports():
    L = server()
    L.execute('command("SgfRoom", "seen", far, {x = 104, y = 204, z = -3})')
    L.execute('command("SgfRoom", "seen", player, {x = "a"})')
    L.execute('command("Other", "seen", player, {x = 104, y = 204, z = -3})')
    assert L.eval("#spawned") == 0


def test_client_sends_only_springfield_rooms_once():
    L = lua51.LuaRuntime()
    L.execute(MOCKS)
    L.execute("""
isClient = function() return true end
isServer = function() return false end
sends = {}
sendClientCommand = function(p, m, c, a) sends[#sends + 1] = a end
getPlayer = function() return {} end
""")
    L.execute(RELAY)
    L.execute(CAVES)   # returns early on a client
    L.execute("handler(room); handler(room)")
    L.execute("other = { getName = function() return 'kitchen' end }; handler(other)")
    assert L.eval("#sends") == 1
    assert L.eval("sends[1].z") == -3
    assert L.eval("#spawned") == 0
