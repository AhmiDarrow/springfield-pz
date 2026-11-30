"""DressLegends.lua as rebuilt on 2026-11-14: Legend bodies by clothing GUID.

    python -m pytest tests/test_dress_legends.py

Replaces the old test_dress in test_lua_runtime.py, which described the
first design (setWornItem, Subject spotted by forename). The guarantees are
the same: ordinary zombies are never touched; every tagged Legend gets its
own body; an unknown title gets nothing; the hazmat suit and lab coat on
ordinary dead are retextured only on the Springfield map; a Legend body on
an untagged zombie is taken off; one broken zombie does not stop the rest.
"""
from pathlib import Path

from lupa import lua51

ROOT = Path(__file__).resolve().parents[1]
DRESS = ROOT / "assets" / "legends" / "map_bundle" / "42" / "media" / "lua" / "server" / "SpringfieldLegends" / "DressLegends.lua"

MOCKS = r"""
_log = {}
function log(s) _log[#_log + 1] = s end
function print(...) end
function isClient() return false end
_lots = { "Springfield, Missouri" }
function getLotDirectories()
    if _lots == nil then return nil end
    local t = _lots
    return { size = function() return #t end, get = function(_, i) return t[i + 1] end }
end
handlers = {}
Events = setmetatable({}, { __index = function(t, k)
    local e = { Add = function(f) handlers[k] = handlers[k] or {}; table.insert(handlers[k], f) end }
    rawset(t, k, e)
    return e
end })
function fire(name, ...) for _, f in ipairs(handlers[name] or {}) do f(...) end end
BloodBodyPartType = { MAX = { index = function() return 17 end } }

-- The clothing assets behind every body item are loaded and ready.
function getScriptManager()
    return { getItem = function(_, full)
        return { getClothingItemAsset = function()
            return { isFailure = function() return false end, isReady = function() return true end,
                     getMaleModel = function() return "m" end }
        end }
    end }
end

function Visual(itemType, clothName)
    local v = { t = itemType, c = clothName }
    function v:getItemType() return self.t end
    function v:getClothingItemName() return self.c end
    function v:setItemType(t) self.t = t end
    function v:setClothingItemName(c) self.c = c end
    function v:getHolesNumber() return 0 end
    function v:removeHole() end
    return v
end

function Item(full) return { getFullType = function() return full end, type = full } end

-- guid -> body, filled from the script's own BODIES once it is loaded.
byGuid = {}

function Zombie(id, opts)
    local z = { id = id, md = opts.md, opts = opts, visuals = {}, inv = {} }
    for _, v in ipairs(opts.visuals or {}) do z.visuals[#z.visuals + 1] = Visual(v[1], v[2]) end
    z.primary = opts.primary and Item(opts.primary) or nil
    z.secondary = opts.secondary and Item(opts.secondary) or nil
    for _, t in ipairs(opts.inv or {}) do z.inv[#z.inv + 1] = Item(t) end
    function z:hasModData() if self.opts.mdThrows then return true end return self.md ~= nil end
    function z:getModData()
        if self.opts.mdThrows then error("modData boom") end
        self.md = self.md or {}
        return self.md
    end
    function z:getOutfitName() return self.opts.outfit end
    function z:getItemVisuals()
        local zz = self
        return { size = function() return #zz.visuals end,
                 get = function(_, i) return zz.visuals[i + 1] end,
                 clear = function() zz.visuals = {} end }
    end
    function z:dressInClothingItem(id)
        log("dress " .. self.id .. " " .. id)
        local body = byGuid[id]
        self.visuals = body and { Visual(body.item, body.cloth) } or {}
    end
    function z:getHumanVisual()
        return { setHairModel = function() end, setBeardModel = function() end, addClothingItem = function() end }
    end
    function z:getDescriptor() return { setForename = function() end, setSurname = function() end } end
    function z:isCrawling() return self.opts.crawling == true end
    function z:setFallOnFront(b) log("fallonfront " .. self.id .. " " .. tostring(b)) end
    function z:setVariable(k, v) log("var " .. self.id .. " " .. k .. "=" .. tostring(v)) end
    function z:resetModelNextFrame() end
    function z:dressInRandomOutfit() log("redress " .. self.id) end
    function z:isUsingWornItems() return false end
    function z:getPrimaryHandItem() return self.primary end
    function z:setPrimaryHandItem(it) log("primary " .. self.id .. " " .. tostring(it)); self.primary = it end
    function z:getSecondaryHandItem() return self.secondary end
    function z:setSecondaryHandItem(it) log("secondary " .. self.id .. " " .. tostring(it)); self.secondary = it end
    function z:getInventory()
        local zz = self
        return { getItems = function()
                     return { size = function() return #zz.inv end, get = function(_, i) return zz.inv[i + 1] end }
                 end,
                 Remove = function(_, it)
                     for i, v in ipairs(zz.inv) do if v == it then table.remove(zz.inv, i); log("invremove " .. zz.id .. " " .. it.type) return end end
                 end }
    end
    return z
end
"""


def runtime():
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    L.execute(MOCKS)
    L.execute(DRESS.read_text(encoding="utf-8"))
    L.execute("for _, b in pairs(SpringfieldLegendsDress.BODIES) do byGuid['SpringfieldMO-' .. b.guid] = b end")
    return L


def tick(L, z, n=1):
    for _ in range(n):
        L.eval("function(z) fire('OnZombieUpdate', z) end")(z)


def log(L):
    return list(L.eval("_log").values())


def zombie(L, zid, **opts):
    t = L.table_from(opts)
    for k in ("visuals", "inv"):
        if k in opts:
            t[k] = L.table_from([L.table_from(v) if isinstance(v, list) else v for v in opts[k]])
    if "md" in opts:
        t["md"] = L.table_from(opts["md"])
    return L.eval("Zombie")(zid, t)


def guid(L, title):
    return "SpringfieldMO-" + L.eval("SpringfieldLegendsDress.BODIES")[title]["guid"]


def test_ordinary_zombies_are_never_touched():
    L = runtime()
    z = zombie(L, "ordinary", outfit="Generic01", visuals=[["Base.Tshirt", "Tshirt"]])
    tick(L, z, 5)
    assert not any(" ordinary" in line for line in log(L))


def test_each_legend_gets_its_own_body_once():
    L = runtime()
    g = zombie(L, "gowrow", md={"sgfLegend": "Gowrow"}, crawling=True)
    b = zombie(L, "blueman", md={"sgfLegend": "Blue Man"}, primary="Base.WoodenStick",
               secondary="Base.WoodenStick", inv=["Base.Apple", "Base.WoodenStick"])
    tick(L, g, 40)
    tick(L, b, 1)
    lines = log(L)
    assert lines.count("dress gowrow " + guid(L, "Gowrow")) == 1      # dressed once, then upkeep only
    assert "fallonfront gowrow true" in lines                          # the Gowrow crawls belly down
    assert "var gowrow sgfLegend=Gowrow" in lines
    assert "dress blueman " + guid(L, "Blue Man") in lines
    assert "primary blueman nil" in lines and "secondary blueman nil" in lines
    assert "invremove blueman Base.WoodenStick" in lines                # the apple stays


def test_an_unknown_title_gets_nothing():
    L = runtime()
    z = zombie(L, "unknown", md={"sgfLegend": "Unknown"})
    tick(L, z, 3)
    assert not any(line.startswith("dress unknown") for line in log(L))


def test_hazmat_and_lab_coat_are_retextured_only_on_springfield():
    L = runtime()
    h = zombie(L, "hazmat", outfit="HazardSuit", visuals=[["Base.HazmatSuit", "HazmatSuit"]])
    d = zombie(L, "doctor", outfit="Doctor", visuals=[["Base.JacketLong_Doctor", "JacketLong_Doctor"]])
    tick(L, h)
    tick(L, d)
    assert h.visuals[1].t == "SpringfieldLegends.HazmatSuit"
    assert d.visuals[1].t == "SpringfieldLegends.LabCoat"
    L2 = runtime()
    L2.execute('_lots = { "Muldraugh, KY" }')
    h2 = zombie(L2, "hazmat-off", outfit="HazardSuit", visuals=[["Base.HazmatSuit", "HazmatSuit"]])
    tick(L2, h2)
    assert h2.visuals[1].t == "Base.HazmatSuit"


def test_a_legend_body_on_an_untagged_zombie_is_taken_off():
    L = runtime()
    z = zombie(L, "thief", outfit="Generic01", visuals=[["SpringfieldLegends.GowrowBody", "SL_Gowrow_Body"]])
    tick(L, z)
    assert not any(v.t == "SpringfieldLegends.GowrowBody" for v in z.visuals.values())


def test_one_broken_zombie_does_not_stop_the_rest():
    L = runtime()
    bad = zombie(L, "broken", outfit="HazardSuit", mdThrows=True)
    good = zombie(L, "gowrow", md={"sgfLegend": "Gowrow"})
    tick(L, bad, 3)
    tick(L, good)
    assert "dress gowrow " + guid(L, "Gowrow") in log(L)
