#!/usr/bin/env python3
"""Mock-runtime tests for the SpringfieldMO server Lua.

Loads the Lua files into a Lua 5.1 runtime (lupa) with mocked Project
Zomboid globals and checks the runtime behaviour of the fixes. Run as
    python3 tests/test_lua_runtime.py
Exits non-zero on the first failed assert.
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path

from lupa import lua51

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
DRESS_REL = Path("assets/legends/map_bundle/42/media/lua/server/SpringfieldLegends/DressLegends.lua")
DRESS = ROOT / DRESS_REL

PRELUDE = r"""
function List(t)
    local l = { t = t }
    function l:size() return #self.t end
    function l:get(i) return self.t[i + 1] end
    return l
end

Events = setmetatable({}, { __index = function(t, k)
    local e = { list = {} }
    e.Add = function(f) table.insert(e.list, f) end
    rawset(t, k, e)
    return e
end })

function fire(name, ...)
    for _, f in ipairs(Events[name].list) do f(...) end
end

_moddata = {}
ModData = { getOrCreate = function(k)
    _moddata[k] = _moddata[k] or {}
    return _moddata[k]
end }

_client = false
function isClient() return _client end

_lots = { "Springfield, Missouri" }
_lotCalls = 0
function getLotDirectories()
    _lotCalls = _lotCalls + 1
    return List(_lots)
end

function ZombRand(n) return 0 end
function instanceof(o, cls) return type(o) == "table" or type(o) == "userdata" end

_printed = {}
function print(...)
    local parts = {}
    for i = 1, select("#", ...) do parts[#parts + 1] = tostring((select(i, ...))) end
    _printed[#_printed + 1] = table.concat(parts, " ")
end

function sprite(name)
    return { getName = function() return name end }
end

IsoObject = { new = function(sq, name)
    local o = { name = name }
    function o:getSprite() return sprite(self.name) end
    return o
end }

-- A square with a real floor object at index 0.
function MockSquare(x, y, z, room, floorName)
    local sq = { x = x, y = y, z = z, objs = {}, md = {}, room = room,
                 added = {}, removed = {}, worldItems = {}, floorSets = {} }
    local floor = { name = floorName or "blends_natural_01_16" }
    function floor:getSprite() return sprite(self.name) end
    function floor:setSprite(n) self.name = n; table.insert(sq.floorSets, n) end
    sq.floor = floor
    sq.objs[1] = floor
    function sq:getX() return self.x end
    function sq:getY() return self.y end
    function sq:getZ() return self.z end
    function sq:getObjects() return List(self.objs) end
    function sq:getFloor() return self.floor end
    function sq:getRoom() return self.room end
    function sq:getModData() return self.md end
    function sq:AddTileObject(o) table.insert(self.objs, o); table.insert(self.added, o.name) end
    function sq:RemoveTileObject(o)
        for i, v in ipairs(self.objs) do
            if v == o then table.remove(self.objs, i); table.insert(self.removed, o.name); return end
        end
    end
    function sq:AddWorldInventoryItem(t, a, b, c) table.insert(self.worldItems, t) end
    return sq
end

function MockItem(ft, category)
    local it = { ft = ft, md = {}, name = ft, category = category or "Literature" }
    function it:getFullType() return self.ft end
    function it:getModData() return self.md end
    function it:setName(n) self.name = n end
    function it:getName() return self.name end
    function it:getDisplayName() return self.name end
    function it:setCustomName(b) self.custom = b end
    function it:getCategory() return self.category end
    return it
end

function MockContainer(types)
    local c = { list = {} }
    for _, t in ipairs(types) do c.list[#c.list + 1] = MockItem(t) end
    function c:getItems() return List(self.list) end
    function c:AddItem(t) local it = MockItem(t); table.insert(self.list, it); return it end
    function c:Remove(it)
        for i, v in ipairs(self.list) do if v == it then table.remove(self.list, i); return end end
    end
    function c:find(ft)
        for _, v in ipairs(self.list) do if v.ft == ft then return v end end
        return nil
    end
    return c
end
"""

DRESS_MOCKS = r"""
ResourceLocation = { of = function(s) return s end }
ItemBodyLocation = { get = function(r) return r end }
getCell = nil
_log = {}
function log(s) _log[#_log + 1] = s end

local BODYLOC = "SpringfieldMO:LegendBody"
function instanceItem(t)
    local it = { type = t }
    function it:getFullType() return self.type end
    function it:getBodyLocation()
        if self.type:find("Body") then return BODYLOC end
        return nil
    end
    return it
end

function handItem(t)
    local it = { type = t }
    function it:getFullType() return self.type end
    return it
end

-- opts: md (table), mdThrows, forename, descThrows, outfit (zombie
-- getOutfitName), descOutfit (descriptor getOutfitName), primary,
-- secondary, inv (list of types)
function MockZombie(id, opts)
    local z = { id = id, md = opts.md or {}, worn = {}, opts = opts }
    z.primary = opts.primary and handItem(opts.primary) or nil
    z.secondary = opts.secondary and handItem(opts.secondary) or nil
    z.inv = {}
    for _, t in ipairs(opts.inv or {}) do z.inv[#z.inv + 1] = handItem(t) end
    function z:getModData()
        if self.opts.mdThrows then error("modData boom") end
        return self.md
    end
    -- The game's hasModData: true once a mod-data table exists.
    function z:hasModData()
        if self.opts.mdThrows then return true end
        return next(self.md) ~= nil
    end
    -- What DressLegends calls since the 2026-11-14 rebind: a Legend body
    -- goes on with dressInClothingItem(<mod>-<guid>).
    z.visuals = {}
    function z:dressInClothingItem(id)
        log("dress " .. self.id .. " " .. tostring(id))
        self.visuals[#self.visuals + 1] = id
    end
    function z:getItemVisuals()
        local v = self.visuals
        return { size = function() return #v end,
                 get = function(_, i) local id = v[i + 1]
                     return id and { getItemType = function() return id end,
                                     getHolesNumber = function() return 0 end } or nil end }
    end
    function z:isUsingWornItems() return true end
    function z:removeWornItem(it) log("unworn " .. self.id) end
    function z:isCrawling() return self.opts.crawling == true end
    function z:setFallOnFront(b) log("fallonfront " .. self.id .. " " .. tostring(b)) end
    function z:resetModelNextFrame() end
    function z:setVariable(k, v) log("var " .. self.id .. " " .. k .. "=" .. tostring(v)) end
    function z:dressInRandomOutfit() log("redress " .. self.id) end
    function z:getDescriptor()
        if self.opts.descThrows then error("descriptor boom") end
        local d = {}
        local o = self.opts
        function d:getForename() return o.forename end
        function d:setForename(n) end
        if o.descOutfit ~= nil then
            function d:getOutfitName() return o.descOutfit end
        end
        return d
    end
    -- Every zombie answers getOutfitName in the game; nil when it has none.
    function z:getOutfitName() return self.opts.outfit end
    function z:setWornItem(loc, item)
        log("worn " .. self.id .. " " .. tostring(loc) .. " " .. (item and item.type or "nil"))
        self.worn[tostring(loc)] = item
    end
    function z:getWornItem(loc) return self.worn[tostring(loc)] end
    function z:getWornItems() return List({}) end
    function z:getHumanVisual()
        local zz = self
        return {
            setHairModel = function(_, m) log("hair " .. zz.id .. " " .. m) end,
            setBeardModel = function(_, m) log("beard " .. zz.id .. " " .. m) end,
        }
    end
    function z:getPrimaryHandItem() return self.primary end
    function z:setPrimaryHandItem(it) log("primary " .. self.id .. " " .. tostring(it and it.type)); self.primary = it end
    function z:getSecondaryHandItem() return self.secondary end
    function z:setSecondaryHandItem(it) log("secondary " .. self.id .. " " .. tostring(it and it.type)); self.secondary = it end
    function z:getInventory()
        local zz = self
        local inv = {}
        function inv:getItems() return List(zz.inv) end
        function inv:Remove(it)
            for i, v in ipairs(zz.inv) do
                if v == it then table.remove(zz.inv, i); log("invremove " .. zz.id .. " " .. it.type); return end
            end
        end
        return inv
    end
    return z
end

function tick(z)
    fire("OnZombieUpdate", z)
end

function minute()
    fire("EveryOneMinute")
end

function marks(zs)
    local out = {}
    for _, z in ipairs(zs) do
        out[#out + 1] = z.id .. "=" .. tostring(z.md.sgfLegendDressed)
    end
    return table.concat(out, ",")
end

-- The shared scenario. Returns the effect log and the final marks.
function scenario()
    local zs = {}
    local function new(id, opts)
        local z = MockZombie(id, opts)
        zs[#zs + 1] = z
        fire("OnZombieCreate", z)
        return z
    end
    minute()
    -- Springfield loaded.
    local z1 = new("ordinary", { forename = "Bob", outfit = "Generic01" })
    tick(z1); tick(z1)
    local z2 = new("gowrow", { md = { sgfLegend = "Gowrow" }, outfit = "Generic01" })
    tick(z2)
    z2.worn = {}
    tick(z2)
    tick(z2)
    local z3 = new("subject", { forename = "Subject", outfit = "Generic01" })
    tick(z3)
    local z4 = new("blueman", { md = { sgfLegend = "Blue Man" }, primary = "Base.WoodenStick",
        secondary = "Base.WoodenStick", inv = { "Base.Apple", "Base.WoodenStick" } })
    tick(z4)
    local z5 = new("hazmat", { forename = "Ann", outfit = "HazardSuit" })
    tick(z5); tick(z5)
    local z6 = new("doctor", { forename = "Doc", descOutfit = "Doctor" })
    tick(z6)
    local z7 = new("hazmat-desc-throws", { outfit = "HazardSuit", descThrows = true })
    tick(z7)
    local z8 = new("hazmat-md-throws", { outfit = "HazardSuit", forename = "Eve", mdThrows = true })
    tick(z8)
    local z9 = new("unknown-legend", { md = { sgfLegend = "Unknown" }, outfit = "Generic01" })
    tick(z9)
    local z9b = new("empty-legend-doctor", { md = { sgfLegend = "" }, forename = "Graft", outfit = "Doctor" })
    tick(z9b)
    -- Springfield not loaded (after the minute refresh).
    _lots = { "Muldraugh, KY" }
    minute()
    local z10 = new("hazmat-off", { outfit = "HazardSuit" })
    tick(z10)
    local z11 = new("ratman-off", { md = { sgfLegend = "Ratman" } })
    tick(z11)
    -- Lot list unavailable: no retexture, and nothing cached.
    local saved = getLotDirectories
    getLotDirectories = nil
    minute()
    local z12 = new("hazmat-nolots", { outfit = "HazardSuit" })
    tick(z12)
    getLotDirectories = function()
        _lotCalls = _lotCalls + 1
        return List({ "Springfield, Missouri", "Muldraugh, KY" })
    end
    local z13 = new("hazmat-back", { outfit = "HazardSuit" })
    tick(z13)
    getLotDirectories = saved
    _lots = { "Springfield, Missouri" }
    minute()
    tick(z12)
    tick(nil)
    return table.concat(_log, "\n"), marks(zs)
end
"""


def runtime():
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(PRELUDE)
    return lua


def load(lua, path: Path):
    lua.execute(path.read_text(encoding="utf-8"))


def count(lua, event: str) -> int:
    return len(lua.globals().Events[event].list)


def handler(lua, event: str, i: int = 1):
    return lua.globals().Events[event].list[i]


def lua_list(t) -> list:
    return [t[i] for i in range(1, len(t) + 1)]


def test_square():
    # The Square is laid in the lots by tools/build_square.py. The old runtime
    # dressing is an empty module now: it must not touch any square.
    lua = runtime()
    path = TOOLS / "SpringfieldSquare.lua"
    load(lua, path)
    load(lua, path)
    assert count(lua, "LoadGridsquare") == 0, count(lua, "LoadGridsquare")
    assert lua.globals().SpringfieldSquare.retired is True
    print("square ok")


def test_side():
    lua = runtime()
    path = TOOLS / "SpringfieldSide.lua"
    load(lua, path)
    assert count(lua, "LoadGridsquare") == 1
    on = handler(lua, "LoadGridsquare")
    sq = lua.eval("MockSquare")
    old = sq(51758, 47548, 0)  # the old spot, now in the fountain basin
    on(old)
    assert len(old.worldItems) == 0
    spot = sq(51762, 47548, 0)
    on(spot)
    on(spot)
    again = sq(51762, 47548, 0)
    on(again)
    assert lua_list(spot.worldItems) == ["Base.Revolver", "Base.Bullets357Box"], lua_list(spot.worldItems)
    assert len(again.worldItems) == 0
    assert lua.globals().ModData.getOrCreate("SpringfieldSide").square1865 is True

    client = runtime()
    client.execute("_client = true")
    load(client, path)
    assert count(client, "LoadGridsquare") == 0, "Side registered a handler on a client"
    print("side ok")


def test_papers():
    path = TOOLS / "SpringfieldPapers.lua"
    lua = runtime()
    load(lua, path)
    fill = handler(lua, "OnFillContainer")
    bad = lua.eval("{ getItems = function() error('getItems boom') end }")
    fill("kitchen", "counter", bad)
    printed = lua_list(lua.globals()._printed)
    assert len(printed) == 1 and printed[0].startswith("[SpringfieldMO]") and "getItems boom" in printed[0], printed

    box = lua.eval("MockContainer")(lua.table("Base.Newspaper", "Base.LouisvilleMap1", "Base.Apple"))
    fill("kitchen", "counter", box)
    paper = box.find(box, "Base.Newspaper")
    assert paper.md.sgfPaper is True
    assert paper.name == "Springfield News-Leader - July 6, 1993", paper.name
    assert paper.md.printMedia.id == "sgf_fair"
    assert box.find(box, "Base.LouisvilleMap1") is None
    sheet = box.find(box, "SpringfieldMO.SgfMapSpringfield")
    assert sheet is not None and sheet.name == "Map: Springfield" and sheet.md.sgfPaper is True

    # Not Springfield-only: untouched.
    lua.execute('_lots = { "Springfield, Missouri", "Muldraugh, KY" }')
    other = lua.eval("MockContainer")(lua.table("Base.Newspaper"))
    fill("kitchen", "counter", other)
    assert other.find(other, "Base.Newspaper").md.sgfPaper is None

    # The original latch sticks after an error (shows the test sees the bug).
    orig_root = os.environ.get("SGF_ORIG", "")
    orig = Path(orig_root) / "tools" / "SpringfieldPapers.lua" if orig_root else None
    if orig is not None and orig.exists():
        o = runtime()
        load(o, orig)
        ofill = handler(o, "OnFillContainer")
        try:
            ofill("kitchen", "counter", o.eval("{ getItems = function() error('x') end }"))
        except Exception:
            pass
        obox = o.eval("MockContainer")(o.table("Base.Newspaper"))
        ofill("kitchen", "counter", obox)
        assert obox.find(obox, "Base.Newspaper").md.sgfPaper is None, "original no longer shows the latch bug?"
    print("papers ok")


def test_cars():
    lua = runtime()
    lua.execute("VehicleZoneDistribution = { parkingstall = { spawnRate = 16 } }")
    load(lua, TOOLS / "SpringfieldCars.lua")
    stall = lua.globals().VehicleZoneDistribution.parkingstall
    assert stall.spawnRate == 40
    handler(lua, "OnLoadMapZones")()
    handler(lua, "OnGameStart")()
    assert stall.spawnRate == 40 and stall.sgfOriginalRate == 16
    lua.execute('_lots = { "Springfield, Missouri", "Muldraugh, KY" }')
    handler(lua, "OnGameStart")()
    assert stall.spawnRate == 16, stall.spawnRate
    assert stall.sgfRaised is None and stall.sgfOriginalRate is None
    handler(lua, "OnGameStart")()
    assert stall.spawnRate == 16
    print("cars ok")


def run_dress(path: Path):
    lua = runtime()
    lua.execute(DRESS_MOCKS)
    load(lua, path)
    effects, marks = lua.eval("scenario")()
    return lua, effects, marks


# The dressing tests moved to tests/test_dress_legends.py when DressLegends.lua
# was rebuilt around clothing GUIDs (2026-11-14); this file's old scenario
# described the first design.

def registered_sprites(lua):
    lua.execute("""
        getCell = function() return {} end
        getSprite = sprite
        local new = IsoObject.new
        IsoObject.new = function(cell, sq, registered)
            return new(sq, registered:getName())
        end
    """)


def test_landmarks():
    path = TOOLS / "SpringfieldLandmarks.lua"
    assert "51732:47543" in path.read_text(encoding="utf-8")
    lua = runtime()
    registered_sprites(lua)
    load(lua, path)
    load(lua, path)
    assert count(lua, "LoadGridsquare") == 1, count(lua, "LoadGridsquare")
    on = handler(lua, "LoadGridsquare")
    sq = lua.eval("MockSquare")(51732, 47543, 0)
    on(sq)
    on(sq)
    assert lua_list(sq.added) == ["signs_sgf_01_5"], lua_list(sq.added)
    other = lua.eval("MockSquare")(51733, 47543, 0)
    on(other)
    assert len(other.added) == 0
    print("landmarks ok")


def test_landmark_displays():
    path = TOOLS / "SpringfieldDisplays.lua"
    lua = runtime()
    registered_sprites(lua)
    load(lua, path)
    load(lua, path)
    assert count(lua, "LoadGridsquare") == 1
    on = handler(lua, "LoadGridsquare")
    square = lua.eval("MockSquare")
    for x, y, z, floor, obj in [
        (51747, 47538, 0, "floors_exterior_tilesandstone_01_4", "furniture_seating_outdoor_01_9"),
        (54263, 52593, 0, "location_shop_mall_01_22", "location_shop_mall_01_45"),
        (51404, 50809, 0, "location_shop_generic_01_4", "square_sgf_01_21"),
        (51401, 50799, 0, "location_shop_generic_01_4", "camping_01_2"),
        (45704, 38924, -3, "cave_sgf_01_1", "camping_01_6"),
    ]:
        sq = square(x, y, z, None, floor)
        on(sq)
        assert lua_list(sq.added) == [obj]
        sq.objs[2] = None  # a player removed the display
        on(sq)
        assert lua_list(sq.added) == [obj]
        changed = square(x, y, z)
        on(changed)
        assert not len(changed.added)
        occupied = square(x, y, z, None, floor)
        occupied.objs[2] = lua.table()
        on(occupied)
        assert not len(occupied.added)

    shop = square(51406, 50805, 0, None, "location_shop_generic_01_4")
    on(shop)
    assert not len(shop.worldItems)
    shop.objs[2] = lua.eval("""{
        getSprite = function() return sprite("furniture_tables_low_01_1") end,
        getSurfaceOffsetNoTable = function() return 15 end
    }""")
    on(shop)
    on(shop)
    assert lua_list(shop.worldItems) == ["Base.Tacklebox"]



def test_models_generator():
    # Pull write_lua out of make_springfield_props.py without importing the
    # module (its imports need the full build tree).
    src = (TOOLS / "make_springfield_props.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "write_lua")
    ns: dict = {"Path": Path}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "write_lua", "exec"), ns)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "models.lua"
        ns["write_lua"](out)
        text = out.read_text(encoding="utf-8")
    lua = runtime()
    lua.execute("""
        _registered = 0
        Viewpoint = { ModelPacks = { register = function() _registered = _registered + 1 end } }
    """)
    lua.execute(text)
    lua.execute(text)
    assert lua.globals()._registered == 3, lua.globals()._registered  # props, signs, mall signs
    print("models generator ok")


def main() -> int:
    test_square()
    test_side()
    test_papers()
    test_cars()
    test_landmarks()
    test_landmark_displays()
    test_models_generator()
    print("all lua runtime tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
