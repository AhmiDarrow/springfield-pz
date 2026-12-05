"""tools/WorldGenOverride.lua and tools/SpringfieldNoBlend.lua against the game's own world generator
tables (media/lua/server/WorldGen, loaded as the game loads them), and with stand-ins for the chunk."""
from __future__ import annotations

from pathlib import Path

import pytest
from lupa import lua51

ROOT = Path(__file__).resolve().parents[1]
GAME_LUA = Path("C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid/media/lua/server")
GREYS = {0, 115, 141, 204, 153, 243, 255, 217}          # tools/pack_ground.py: every level it writes

PRINT = "printed = {}; function print(...) printed[#printed + 1] = table.concat({...}, ' ') end"
PRELUDE = """
-- Kahlua's require: a file counts as loaded before it runs (the game's WorldGen files require each
-- other in a ring), and a path may carry its .lua
local loaded = {}
function require(name)
    name = string.gsub(name, "%.lua$", "")
    if loaded[name] then return end
    loaded[name] = true
    assert(loadfile(BASE .. "/" .. name .. ".lua"))()
end
-- WorldGenUtils.INSTANCE:getFiles as the game answers it: the files under a media folder
local current = {}
WorldGenUtils = { INSTANCE = {
    getFiles = function(self, dir) current = FILES[dir] or {} end,
    getFilesNum = function(self) return #current end,
    getFile = function(self, i) return current[i + 1] end,
} }
"""


def runtime():
    lua = lua51.LuaRuntime()
    lua.execute(PRINT)
    return lua


def printed(lua) -> str:
    return " | ".join(lua.globals().printed.values())


def run(path: Path, lua):
    fn = lua.eval("loadstring")(path.read_text(encoding="utf-8"), path.name)
    assert not isinstance(fn, tuple), fn
    return fn()


@pytest.fixture()
def game():
    if not (GAME_LUA / "WorldGen" / "WorldGen.lua").is_file():
        pytest.skip("the game's WorldGen Lua is not installed here")
    lua = runtime()
    lua.globals().BASE = GAME_LUA.as_posix()
    lua.execute("FILES = {}")
    for d in ("features", "biomes/subbiomes", "biomes/map", "biomes/worldgen"):
        names = sorted("media/lua/server/" + p.relative_to(GAME_LUA).as_posix()
                       for p in (GAME_LUA / "WorldGen" / d).rglob("*.lua"))
        lua.globals().FILES[f"lua/server/WorldGen/{d}"] = lua.table_from(names)
    lua.execute(PRELUDE)
    lua.execute('require("WorldGen/WorldGen")')
    return lua


def test_override_on_the_games_tables(game):
    g = game.globals()
    assert len(list(g.worldgen.roads)) > 0               # the game's random trails are there to begin with
    run(ROOT / "tools" / "WorldGenOverride.lua", game)
    assert len(list(g.worldgen.roads)) == 0
    ours = {k: v for k, v in g.worldgen.biomes_map.items() if str(k).startswith("sgf_")}
    assert set(ours) == {f"sgf_{grey}." for grey in GREYS}
    assert "the game has no" not in printed(game)   # every feature named is the game's; no log line otherwise
    dark = g.worldgen.features.GROUND.dark_grass
    same = game.eval("rawequal")                         # two handles on one Lua table are not == in Python
    shares = {}
    for name, biome in ours.items():
        ground = list(biome.features.GROUND.values())
        assert len(ground) == 1 and same(ground[0].f, dark) and ground[0].p == 1.0   # one ground feature, as vanilla
        assert biome.params.zombies == 0
        assert all(e.f is not None and e.p > 0 for e in biome.features.TREE.values())
        shares[name] = sum(e.p for e in biome.features.TREE.values())
    assert shares["sgf_115."] == pytest.approx(0.02) and shares["sgf_217."] == pytest.approx(0.32)
    order = [shares[f"sgf_{grey}."] for grey in (141, 204, 153, 243, 255, 217)]
    assert order == sorted(order)                        # more trees the darker the biome map's wood
    # no name is the start of another: the game matches a map biome by startsWith
    assert not any(a != b and b.startswith(a) for a in ours for b in ours)


def test_override_without_the_generator_changes_nothing():
    lua = runtime()
    run(ROOT / "tools" / "WorldGenOverride.lua", lua)
    assert "nothing changed" in printed(lua)


CHUNK = """
function chunk(full, done)
    local c = { full = full, done = done }
    function c:isBlendingDoneFull() return self.full end
    function c:setBlendingDoneFull(v) self.full = v end
    function c:isBlendingDone(side) return self.done[side + 1] end
    function c:setBlendingModified(side) self.done[side + 1] = true end
    return c
end
Events = { LoadChunk = { Add = function(f) onLoad = f end } }
"""


def noblend(maps):
    lua = runtime()
    lua.execute(CHUNK)
    lua.execute(f"function getWorld() return {{ getMap = function() return {maps} end }} end")
    run(ROOT / "tools" / "SpringfieldNoBlend.lua", lua)
    return lua


def test_noblend_marks_chunks_of_this_world():
    lua = noblend('"Springfield, Missouri;Muldraugh, KY"')
    c = lua.eval("chunk(true, { false, true, false, false })")
    lua.globals().onLoad(c)
    assert c.full is False and list(c.done.values()) == [True, True, True, True]
    assert printed(lua) == ""                           # no console line when all goes well


def test_noblend_leaves_other_worlds_alone():
    lua = noblend('"Muldraugh, KY"')
    c = lua.eval("chunk(true, { false, false, false, false })")
    lua.globals().onLoad(c)
    assert c.full is True and list(c.done.values()) == [False, False, False, False]


def test_noblend_switches_off_after_an_error():
    lua = noblend('"Springfield, Missouri"')
    lua.globals().onLoad(lua.eval("{}"))                 # a chunk without the methods
    assert "after an error" in printed(lua)
    c = lua.eval("chunk(true, { false, false, false, false })")
    lua.globals().onLoad(c)
    assert c.full is True                                # off: the game blends as before
