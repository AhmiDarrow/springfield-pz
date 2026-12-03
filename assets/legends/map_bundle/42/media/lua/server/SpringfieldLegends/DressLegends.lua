-- Springfield Legends: put the custom bodies on the map's Legend stand-ins.
-- SpringfieldLegends.lua (map spawner) and the inspect lineup mark zombies
-- with modData.sgfLegend and name animals Howler / Snawfus.
--
-- A living IsoZombie renders from its own ItemVisuals list; the corpse is
-- built from that list too (IsoZombie.DoZombieInventory). Each body is a
-- clothingItem found through fileGuidTable.xml, whose B42 format is
-- <files><path/><guid/></files>; GUIDs are prefixed "<modID>-" on load.
-- We dress with the vanilla one-item outfit call once the clothing asset
-- is ready, and never clear the zombie while it is still loading.
if isClient() then return end
if SpringfieldLegendsDress and SpringfieldLegendsDress.wired then return end
SpringfieldLegendsDress = SpringfieldLegendsDress or {}
SpringfieldLegendsDress.wired = true

local TAG = "[SpringfieldLegends] "

-- sgfLegend title -> body item, clothingItem name, clothingItem GUID
local BODIES = {
    Subject      = { item = "SpringfieldLegends.SubjectBody", cloth = "SL_Subject_Body", guid = "7c2a1f4e-3b9d-5e80-a146-9d0c6f2b8a11" },
    Graft        = { item = "SpringfieldLegends.GraftBody",   cloth = "SL_Graft_Body",   guid = "1c4059fd-f518-e8d8-7d8c-ebe2304c34cb" },
    ["The Kept"] = { item = "SpringfieldLegends.KeptBody",    cloth = "SL_Kept_Body",    guid = "3e289502-e37a-100d-94fe-2e7c8f420f38" },
    ["Blue Man"] = { item = "SpringfieldLegends.BlueManBody", cloth = "SL_BlueMan_Body", guid = "71eb5845-74fc-4979-c3c2-d735c6ad2d9c" },
    Ratman       = { item = "SpringfieldLegends.RatmanBody",  cloth = "SL_Ratman_Body",  guid = "bdc1c5da-aef8-dd44-2ddb-95b0642f58ea" },
    Gowrow       = { item = "SpringfieldLegends.GowrowBody",  cloth = "SL_Gowrow_Body",  guid = "98fcc1f0-630d-191e-b8aa-b04d689740a1" },
}
SpringfieldLegendsDress.BODIES = BODIES

-- vanilla clothingItem name -> our retexture (ordinary Springfield dead)
local RETEX = {
    HazmatSuit = { item = "SpringfieldLegends.HazmatSuit", cloth = "SL_Hazmat" },
    JacketLong_Doctor = { item = "SpringfieldLegends.LabCoat", cloth = "SL_LabCoat" },
}

local warned = {}
local function warnOnce(key, msg)
    if warned[key] then return end
    warned[key] = true
    print(TAG .. msg)
end
SpringfieldLegendsDress.warnOnce = warnOnce

local loadedCache = nil
local function springfieldLoaded()
    if loadedCache ~= nil then return loadedCache end
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil then return false end
    loadedCache = false
    for i = 0, dirs:size() - 1 do
        if dirs:get(i) == "Springfield, Missouri" then loadedCache = true end
    end
    return loadedCache
end

local function hasBody(zed, body)
    local visuals = zed:getItemVisuals()
    if visuals == nil or visuals:size() ~= 1 then return false end
    local iv = visuals:get(0)
    return iv ~= nil and (iv:getItemType() == body.item or iv:getClothingItemName() == body.cloth)
end
SpringfieldLegendsDress.hasBody = function(zed)
    local md = zed:getModData()
    local body = md and md.sgfLegend and BODIES[md.sgfLegend]
    return body ~= nil and hasBody(zed, body)
end

local function stripClub(zed)
    local it = zed:getPrimaryHandItem()
    if it and it:getFullType() == "Base.WoodenStick" then zed:setPrimaryHandItem(nil) end
    it = zed:getSecondaryHandItem()
    if it and it:getFullType() == "Base.WoodenStick" then zed:setSecondaryHandItem(nil) end
    local inv = zed:getInventory()
    if inv then
        local items = inv:getItems()
        for i = items:size() - 1, 0, -1 do
            local x = items:get(i)
            if x and x:getFullType() == "Base.WoodenStick" then inv:Remove(x) end
        end
    end
end

-- B42 prefixes every mod GUID with "<modID>-" when it merges the mod's
-- fileGuidTable.xml (FileGuidTable.setModID), so OutfitManager only knows
-- "SpringfieldMO-<guid>".
local MOD_ID = "SpringfieldMO"

local function describeVisuals(zed)
    local visuals = zed:getItemVisuals()
    if visuals == nil then return "nil" end
    local parts = {}
    for i = 0, visuals:size() - 1 do
        local iv = visuals:get(i)
        parts[#parts + 1] = tostring(iv and iv:getItemType()) .. "/" .. tostring(iv and iv:getClothingItemName())
    end
    return visuals:size() .. "[" .. table.concat(parts, ",") .. "]"
end

-- The clothing asset behind a body item: nil (item script or fileGuidTable
-- entry missing), not ready (still loading), or ready.
local function bodyAsset(body)
    local script = getScriptManager():getItem(body.item)
    if script == nil then return nil, nil, "no item script " .. body.item end
    local asset = script:getClothingItemAsset()
    if asset == nil then
        return script, nil, "item " .. body.item .. " has no ClothingItem asset (fileGuidTable entry for "
            .. body.cloth .. " missing or not loaded)"
    end
    return script, asset, nil
end

-- Per-session state (not mod data, so a reload gets a fresh try).
local session = setmetatable({}, { __mode = "k" })
local MAX_TRIES = 3
local diagDone = {}

local function diag(title, body, zed, stage)
    if diagDone[title] then return end
    diagDone[title] = true
    local script, asset, why = bodyAsset(body)
    local ready = asset and asset:isReady()
    print(TAG .. "diag " .. title .. " (" .. stage .. "): item=" .. tostring(script ~= nil)
        .. " asset=" .. tostring(asset ~= nil) .. " ready=" .. tostring(ready)
        .. " model=" .. tostring(asset and asset:getMaleModel())
        .. " guid=" .. MOD_ID .. "-" .. body.guid
        .. " visuals=" .. describeVisuals(zed)
        .. (why and (" why=" .. why) or ""))
end

local function finish(zed, title)
    local hv = zed:getHumanVisual()
    if hv then
        hv:setHairModel("Bald")
        hv:setBeardModel("")
    end
    -- dressing gives zombies a random forename; restore the title.
    local desc = zed:getDescriptor()
    if desc then desc:setForename(title); desc:setSurname("") end
    if title == "Blue Man" then stripClub(zed) end
    -- Gowrow crawls. Belly down, including ones spawned before the
    -- spawners asked for it.
    if title == "Gowrow" and zed:isCrawling() then
        zed:setFallOnFront(true)
    end
    SpringfieldLegendsDress.setAnim(zed, title)
    zed:resetModelNextFrame()
end

-- Returns "done", "wait" (asset still loading, zombie untouched) or "fail".
local function doDress(zed, title, body)
    local script, asset, why = bodyAsset(body)
    if asset == nil then
        warnOnce("asset:" .. title, title .. " cannot be dressed: " .. tostring(why))
        return "fail"
    end
    if asset:isFailure() then
        warnOnce("assetfail:" .. title, title .. " clothingItem " .. body.cloth .. " failed to load (bad XML?)")
        return "fail"
    end
    if not asset:isReady() then
        -- Do not clear anything while the asset loads: clearing re-rolls the
        -- skin every time, which was the shifting-colour symptom.
        return "wait"
    end
    -- Vanilla path: a one-item outfit from the clothingItem GUID. This
    -- clears the old outfit and adds the body as the only visual.
    zed:dressInClothingItem(MOD_ID .. "-" .. body.guid)
    if not hasBody(zed, body) then
        -- Same body through the item script (HumanVisual.addClothingItem).
        local visuals = zed:getItemVisuals()
        visuals:clear()
        zed:getHumanVisual():addClothingItem(visuals, script)
    end
    if not hasBody(zed, body) then
        diag(title, body, zed, "after dress")
        return "fail"
    end
    finish(zed, title)
    return "done"
end

local function dressLegend(zed, title)
    local body = BODIES[title]
    if body == nil then return "fail" end
    local ok, res = pcall(doDress, zed, title, body)
    if not ok then
        warnOnce("dress:" .. title, "dressing " .. title .. " failed: " .. tostring(res))
        return "fail"
    end
    if res == "done" and not diagDone["ok:" .. title] then
        diagDone["ok:" .. title] = true
        print(TAG .. title .. " dressed: visuals=" .. describeVisuals(zed))
    end
    return res
end

SpringfieldLegendsDress.dressNow = function(zed)
    local md = zed and zed:getModData()
    if md and md.sgfLegend then return dressLegend(zed, md.sgfLegend) == "done" end
    return false
end

local function retexture(zed)
    local visuals = zed:getItemVisuals()
    if visuals == nil then return end
    local changed = false
    for i = 0, visuals:size() - 1 do
        local iv = visuals:get(i)
        local r = iv and RETEX[iv:getClothingItemName() or ""]
        if r then
            iv:setItemType(r.item)
            iv:setClothingItemName(r.cloth)
            changed = true
        end
    end
    if changed then zed:resetModelNextFrame() end
end

-- Guard: a Legend body is only ever allowed on a zombie our code tagged
-- (modData.sgfLegend). The Legend outfits in clothing.xml carry no Legend
-- item, so random outfit picks cannot produce one; this catches anything
-- else (a looted body item on a reanimated player, a corpse reanimating
-- without its tag, another mod). Each zombie object is checked on first
-- sight and then every 600 updates; a hit is stripped once, never looped.
local LEGEND_TYPES = {}
for _, b in pairs(BODIES) do LEGEND_TYPES[b.item] = true end
local guardSeen = setmetatable({}, { __mode = "k" })

local function stripUntagged(zed)
    local removed = 0
    if zed:isUsingWornItems() then
        local worn = zed:getWornItems()
        for i = worn:size() - 1, 0, -1 do
            local it = worn:getItemByIndex(i)
            if it and LEGEND_TYPES[it:getFullType()] then
                zed:removeWornItem(it)
                removed = removed + 1
            end
        end
    else
        -- rebuild the list without Legend bodies (no index-based remove:
        -- Kahlua numbers can bind to remove(Object))
        local visuals = zed:getItemVisuals()
        local keep = {}
        for i = 0, visuals:size() - 1 do
            local iv = visuals:get(i)
            if iv and LEGEND_TYPES[iv:getItemType() or ""] then
                removed = removed + 1
            else
                keep[#keep + 1] = iv
            end
        end
        visuals:clear()
        for _, iv in ipairs(keep) do visuals:add(iv) end
        -- one vanilla, zone-based re-dress (one skin roll, not a loop)
        zed:dressInRandomOutfit()
    end
    zed:resetModelNextFrame()
    warnOnce("guard", "removed a Legend body from an untagged zombie (" .. removed .. " item(s)); further hits are silent")
end

local function guardUntagged(zed)
    local n = guardSeen[zed] or 0
    guardSeen[zed] = n + 1
    if n % 600 ~= 0 then return end
    local visuals = zed:getItemVisuals()
    if visuals == nil then return end
    for i = 0, visuals:size() - 1 do
        local iv = visuals:get(i)
        if iv and LEGEND_TYPES[iv:getItemType() or ""] then
            local ok, err = pcall(stripUntagged, zed)
            if not ok then warnOnce("guarderr", "untagged Legend body strip failed: " .. tostring(err)) end
            return
        end
    end
end

-- A zombie's outfit gets torn: the game cuts holes in it by body part,
-- using the standard clothing UV layout. A Legend body has its own UV
-- layout, so those holes come out as missing shards of the creature.
-- Every 30 updates: remove any holes and keep the animation variable set.
local HOLE_PARTS = 17
pcall(function() HOLE_PARTS = BloodBodyPartType.MAX:index() end)

-- The Legend's own animation nodes (media/AnimSets/zombie*/*/sgf*.xml) are
-- conditioned on the sgfLegend animation variable. Its value is the title
-- without spaces, or modData.sgfAnim when the behaviour layer wants another
-- set (The Kept's rage).
function SpringfieldLegendsDress.setAnim(zed, title)
    local md = zed:getModData()
    local tag = md.sgfAnim or string.gsub(title, " ", "")
    zed:setVariable("sgfLegend", tag)
end

local function upkeep(zed, title)
    local st = session[zed]
    if st == nil then st = { n = 0, fails = 0 }; session[zed] = st end
    st.k = (st.k or 0) + 1
    if st.k % 30 ~= 1 then return end
    SpringfieldLegendsDress.setAnim(zed, title)
    local iv = zed:getItemVisuals():get(0)
    if iv and iv:getHolesNumber() > 0 then
        for i = 0, HOLE_PARTS - 1 do iv:removeHole(i) end
        zed:resetModelNextFrame()
        warnOnce("holes:" .. title, "removed clothing holes from " .. title .. " (further removals are silent)")
    end
end

local function considerZombie(zed)
    -- Most zombies have no mod data at all; keep their path to two calls.
    if zed:hasModData() then
        local md = zed:getModData()
        local title = md.sgfLegend
        if title then
            local body = BODIES[title]
            if body == nil then return end
            if hasBody(zed, body) then
                local ok, err = pcall(upkeep, zed, title)
                if not ok then warnOnce("upkeep", "Legend upkeep failed: " .. tostring(err)) end
                return
            end
            -- Re-dress (first sight, after a reload, or if the game swapped
            -- the outfit). Throttled; a hard failure stops after MAX_TRIES
            -- and is logged once with specifics.
            local st = session[zed]
            if st == nil then st = { n = 0, fails = 0 }; session[zed] = st end
            st.n = st.n + 1
            if st.fails >= MAX_TRIES then return end
            if st.n > 1 and st.n % 30 ~= 0 then return end
            local res = dressLegend(zed, title)
            if res == "fail" then
                st.fails = st.fails + 1
                if st.fails >= MAX_TRIES then
                    warnOnce("giveup:" .. title, title .. " body would not dress after " .. MAX_TRIES .. " tries; left as is (see diag line)")
                end
            end
            return
        end
        guardUntagged(zed)
        if md.sgfRetexDone then return end
    else
        guardUntagged(zed)
    end
    local outfit = zed:getOutfitName()
    if outfit ~= "HazardSuit" and outfit ~= "Doctor" then return end
    if not springfieldLoaded() then return end
    zed:getModData().sgfRetexDone = true
    local ok, err = pcall(retexture, zed)
    if not ok then warnOnce("retex", "hazmat/labcoat retexture failed: " .. tostring(err)) end
end

-- One zombie whose data errors must not raise on every update of every
-- zombie: report it once and leave that zombie alone.
Events.OnZombieUpdate.Add(function(zed)
    local ok, err = pcall(considerZombie, zed)
    if not ok then warnOnce("update", "zombie update skipped: " .. tostring(err)) end
end)

-- Animals. Old saves / old spawns used a vanilla boar or buck named
-- Howler / Snawfus. Swap those for the real Legend animal types once.
local function legendTypeFor(name)
    if SpringfieldLegendAnimals == nil then return nil end
    if name == "Howler" then return SpringfieldLegendAnimals.HOWLER, SpringfieldLegendAnimals.HOWLER_BREED end
    if name == "Snawfus" then return SpringfieldLegendAnimals.SNAWFUS, SpringfieldLegendAnimals.SNAWFUS_BREED end
    if name == "Gowrow" then return SpringfieldLegendAnimals.GOWROW, SpringfieldLegendAnimals.GOWROW_BREED end
    return nil
end

function SpringfieldLegendsDress.spawnLegendAnimal(x, y, z, name)
    local kind, breedName = legendTypeFor(name)
    if kind == nil or not SpringfieldLegendAnimals.available(kind) then
        warnOnce("animaltype:" .. tostring(name), "animal type for " .. tostring(name) .. " not available")
        return nil
    end
    local def = AnimalDefinitions.getDef(kind)
    local breed = def:getBreedByName(breedName)
    if breed == nil then return nil end
    local animal = addAnimal(getCell(), x, y, z, kind, breed)
    if animal == nil then return nil end
    animal:setCustomName(name)
    animal:getModData().sgfLegend = name
    animal:addToWorld()
    return animal
end

-- Old saves / old spawns used a vanilla wild boar or buck named Howler /
-- Snawfus (spawner stand-ins). Only those exact stand-ins are upgraded:
-- right name AND vanilla type AND breed AND (lineup-tagged or wild), so a
-- player's farm pig that happens to be named Howler is never touched.
local STAND_INS = {
    Howler  = { kind = "boar", breed = "largeblack" },
    Snawfus = { kind = "buck", breed = "whitetailed" },
}
local OUR_TYPES = {}

local function isStandIn(animal, name)
    local si = STAND_INS[name or ""]
    if si == nil or animal:getAnimalType() ~= si.kind then return false end
    local breed = animal:getBreed()
    if breed == nil or breed:getName() ~= si.breed then return false end
    local md = animal:getModData()
    return (md and md.sgfLineup == true) or animal:isWild()
end

local function upgradeAnimal(animal)
    if animal:isDead() then return end
    local typ = animal:getAnimalType()
    if OUR_TYPES[typ] then
        -- A Legend animal type exists only where our code spawned it
        -- (spawnLegendAnimal tags it). Anything else is removed.
        local md = animal:getModData()
        if md == nil or md.sgfLegend == nil then
            animal:remove()
            warnOnce("untaggedAnimal", "removed an untagged " .. tostring(typ) .. " (Legend animals only spawn at their sites)")
        end
        return
    end
    local name = animal:getCustomName()
    if not isStandIn(animal, name) then return end
    local kind = legendTypeFor(name)
    if kind == nil then return end
    local old = animal:getModData()
    local made = SpringfieldLegendsDress.spawnLegendAnimal(math.floor(animal:getX()), math.floor(animal:getY()), math.floor(animal:getZ()), name)
    if made == nil then return end
    local md = made:getModData()
    md.sgfLineup = old.sgfLineup
    animal:remove()
    print(TAG .. "replaced vanilla " .. tostring(name) .. " stand-in with " .. kind)
end

local function scanAnimals()
    if not springfieldLoaded() then return end
    if SpringfieldLegendAnimals then
        OUR_TYPES[SpringfieldLegendAnimals.HOWLER] = true
        OUR_TYPES[SpringfieldLegendAnimals.SNAWFUS] = true
        OUR_TYPES[SpringfieldLegendAnimals.GOWROW] = true
    end
    local cell = getCell and getCell()
    if cell == nil then return end
    local list = cell:getAnimals()
    if list == nil then return end
    for i = list:size() - 1, 0, -1 do
        local a = list:get(i)
        if a then
            local ok, err = pcall(upgradeAnimal, a)
            if not ok then warnOnce("upgrade", "animal upgrade failed: " .. tostring(err)) end
        end
    end
end
Events.EveryOneMinute.Add(scanAnimals)

-- Corpses. A dead body keeps its character's mod data (IsoDeadBody copies
-- it), so tagged Legend corpses are kept. The game can also invent a
-- corpse from a bare corpse item (InventoryItem.createDefaultDeadBody picks
-- a random animal type or a random human outfit); an untagged corpse with
-- a Legend animal type or a Legend body is removed on the next tick.
local corpseQueue = {}
local function isLegendCorpse(body)
    local md = body:hasModData() and body:getModData() or nil
    if md and md.sgfLegend then return false end
    if body:isAnimal() then
        return OUR_TYPES[body:getAnimalType() or ""] == true
            or (SpringfieldLegendAnimals ~= nil and (body:getAnimalType() == SpringfieldLegendAnimals.HOWLER
                or body:getAnimalType() == SpringfieldLegendAnimals.SNAWFUS))
    end
    local worn = body:getWornItems()
    if worn == nil then return false end
    for i = 0, worn:size() - 1 do
        local it = worn:getItemByIndex(i)
        if it and LEGEND_TYPES[it:getFullType()] then return true end
    end
    return false
end
Events.OnDeadBodySpawn.Add(function(body)
    local ok, res = pcall(isLegendCorpse, body)
    if not ok then warnOnce("corpsecheck", "corpse check failed: " .. tostring(res)); return end
    if res then corpseQueue[#corpseQueue + 1] = body end
end)
Events.OnTick.Add(function()
    if #corpseQueue == 0 then return end
    local q = corpseQueue
    corpseQueue = {}
    for _, body in ipairs(q) do
        local ok, err = pcall(function()
            body:removeFromWorld()
            body:removeFromSquare()
        end)
        if ok then
            warnOnce("untaggedCorpse", "removed an untagged Legend corpse")
        else
            warnOnce("corpseremove", "untagged Legend corpse removal failed: " .. tostring(err))
        end
    end
end)

-- Players never wear a Legend body (e.g. taken from a Legend corpse).
Events.OnClothingUpdated.Add(function(chr)
    if chr == nil or not instanceof(chr, "IsoPlayer") then return end
    local ok, err = pcall(function()
        local worn = chr:getWornItems()
        for i = worn:size() - 1, 0, -1 do
            local it = worn:getItemByIndex(i)
            if it and LEGEND_TYPES[it:getFullType()] then
                chr:removeWornItem(it)
                local inv = chr:getInventory()
                if inv and inv:contains(it) then inv:Remove(it) end
                chr:resetModelNextFrame()
            end
        end
    end)
    if not ok then warnOnce("playerguard", "player Legend-body guard failed: " .. tostring(err)) end
end)
Events.OnGameStart.Add(function() loadedCache = nil end)
print(TAG .. "DressLegends ready (item-visual dressing)")
