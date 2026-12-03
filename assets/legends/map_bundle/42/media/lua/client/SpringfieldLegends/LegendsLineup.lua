-- Springfield Legends inspect lineup (single player test helper).
-- Ctrl+Shift+L: spawn every Legend in a row 5 tiles south of you, frozen.
-- Ctrl+Shift+K: remove the lineup.
-- Ctrl+Shift+U: freeze / unfreeze the lineup (unfrozen they run their lore AI).
-- Ctrl+Shift+I: write a diagnostic line per lineup Legend to console.txt.
-- Frozen zombies are "useless" (no targeting, no biting) and held idle.
-- Frozen animals have movement blocked every few ticks.
if isServer() then return end
if SgfLineup and SgfLineup.wired then return end
SgfLineup = SgfLineup or {}
SgfLineup.wired = true

local ZOMBIES = {
    { title = "Subject",  outfit = "Generic01",       crawler = false },
    { title = "Graft",    outfit = "HospitalPatient", crawler = false },
    { title = "The Kept", outfit = "Generic01",       crawler = false },
    { title = "Blue Man", outfit = "Generic01",       crawler = false },
    { title = "Ratman",   outfit = "Generic01",       crawler = false },  -- crouches (own animations)
}
local ANIMALS = {
    { title = "Gowrow" },
    { title = "Howler",  kind = "boar", breed = "largeblack" },  -- fallback only
    { title = "Snawfus", kind = "buck", breed = "whitetailed" }, -- fallback only
}

local warned = {}
local function warnOnce(key, msg)
    if warned[key] then return end
    warned[key] = true
    print("[SpringfieldLegends] " .. msg)
end

local function say(text)
    print("[SgfLineup] " .. text)
    local p = getSpecificPlayer(0)
    if p then p:Say(text) end
end

local function store()
    return ModData.getOrCreate("SgfLineup")
end

local function frozen()
    return store().unfrozen ~= true
end

local function toIdle(zed)
    zed:changeState(ZombieIdleState.instance())
end

local function freezeZombie(zed)
    zed:setUseless(true)
    zed:setNoTeeth(true)
    zed:setTarget(nil)
    local ok, err = pcall(toIdle, zed)
    if not ok then warnOnce("idle", "could not force idle state: " .. tostring(err)) end
end

local function thawZombie(zed)
    zed:setUseless(false)
    zed:setNoTeeth(false)
    if zed:getModData().sgfCrawler ~= true then zed:setCanWalk(true) end
end

local function freezeAnimal(a)
    local beh = a:getBehavior()
    -- false then true restarts the game's 8000-tick block timeout
    beh:setBlockMovement(false)
    beh:setBlockMovement(true)
    a:stopAllMovementNow()
end

local function thawAnimal(a)
    a:getBehavior():setBlockMovement(false)
end

-- This helper used to give the player god mode (on by default, re-applied
-- every tick). It is gone: a character that still carries it from an older
-- save is made normal again once, when the game starts.
local function clearOldGod()
    local p = getSpecificPlayer(0)
    if p == nil or p:getModData().sgfGod == nil then return end
    p:getModData().sgfGod = nil
    pcall(function() p:setGodMod(false, true) end)
    pcall(function() p:setInvincible(false) end)
    pcall(function() p:setUnlimitedEndurance(false) end)
    print("[SgfLineup] the old test god mode was switched off for this character")
end

local function isLineup(obj)
    if not obj:hasModData() then return false end
    return obj:getModData().sgfLineup == true
end

local function spawnZombie(x, y, z, def)
    -- B42.22 signature: x, y, z, count, outfit, femaleChance, crawler,
    -- fallOnFront, fakeDead, knockedDown, invulnerable, sitting, health
    -- crawlers spawn belly down (fallOnFront), not on their backs
    local made = addZombiesInOutfit(x, y, z, 1, def.outfit, 50, def.crawler == true,
        def.crawler == true, false, false, false, false, 1.0)
    if made == nil or made:size() < 1 then return false end
    local zed = made:get(0)
    local d = zed:getDescriptor()
    d:setForename(def.title)
    d:setSurname("")
    local md = zed:getModData()
    md.sgfLegend = def.title
    md.sgfLineup = true
    md.sgfCrawler = def.crawler
    -- dress right away instead of waiting for the next zombie update
    if SpringfieldLegendsDress and SpringfieldLegendsDress.dressNow then
        SpringfieldLegendsDress.dressNow(zed)
    end
    if frozen() then freezeZombie(zed) end
    return true
end

local function spawnAnimal(x, y, z, def)
    local animal
    if SpringfieldLegendsDress and SpringfieldLegendsDress.spawnLegendAnimal then
        animal = SpringfieldLegendsDress.spawnLegendAnimal(x, y, z, def.title)
    end
    if animal == nil then
        if def.kind == nil then return false end
        warnOnce("fallback:" .. def.title, def.title .. " Legend animal type unavailable; spawning a vanilla " .. def.kind)
        local adef = AnimalDefinitions.getDef(def.kind)
        animal = addAnimal(getCell(), x, y, z, def.kind, adef:getBreedByName(def.breed))
        if animal == nil then return false end
        animal:addToWorld()
        animal:setCustomName(def.title)
    end
    animal:getModData().sgfLineup = true
    if frozen() then freezeAnimal(animal) end
    return true
end

local function try(key, fn, ...)
    local ok, res = pcall(fn, ...)
    if not ok then
        warnOnce(key, key .. " failed: " .. tostring(res))
        return false
    end
    return res
end

local function spawnLineup()
    local p = getSpecificPlayer(0)
    if p == nil then return end
    local px, py, pz = math.floor(p:getX()), math.floor(p:getY()), math.floor(p:getZ())
    local y = py + 5
    local x = px - 10
    local n = 0
    for _, def in ipairs(ZOMBIES) do
        if try("spawn " .. def.title, spawnZombie, x, y, pz, def) then n = n + 1 end
        x = x + 3
    end
    for _, def in ipairs(ANIMALS) do
        if try("spawn " .. def.title, spawnAnimal, x, y, pz, def) then n = n + 1 end
        x = x + 4
    end
    say("Legends lineup: " .. n .. " of 8 spawned (" .. (frozen() and "frozen" or "UNFROZEN") .. ")")
end

local function eachLineup(fn)
    local cell = getCell()
    if cell == nil then return end
    local zl = cell:getZombieList()
    for i = zl:size() - 1, 0, -1 do
        local z = zl:get(i)
        if z and isLineup(z) then try("lineup zombie step", fn, z, false) end
    end
    local al = cell:getAnimals()
    if al then
        for i = al:size() - 1, 0, -1 do
            local a = al:get(i)
            if a and isLineup(a) then try("lineup animal step", fn, a, true) end
        end
    end
end

local function clearLineup()
    local n = 0
    eachLineup(function(o, animal)
        if animal then o:remove() else
            o:removeFromWorld()
            o:removeFromSquare()
        end
        n = n + 1
    end)
    say("Legends lineup removed (" .. n .. ")")
end

local tick = 0
Events.OnTick.Add(function()
    tick = tick + 1
    if tick % 10 ~= 0 then return end
    if not frozen() then return end
    eachLineup(function(o, animal)
        if animal then freezeAnimal(o) else freezeZombie(o) end
    end)
end)

local function toggleFreeze()
    local data = store()
    data.unfrozen = not (data.unfrozen == true)
    if data.unfrozen then
        eachLineup(function(o, animal)
            if animal then thawAnimal(o) else thawZombie(o) end
        end)
        say("Legends UNFROZEN: lore AI on (Ctrl+Shift+U to freeze)")
    else
        eachLineup(function(o, animal)
            if animal then freezeAnimal(o) else freezeZombie(o) end
        end)
        say("Legends FROZEN")
    end
end

local function visualsText(zed)
    local out = {}
    local v = zed:getItemVisuals()
    for i = 0, v:size() - 1 do
        local iv = v:get(i)
        out[#out + 1] = tostring(iv:getItemType()) .. "/" .. tostring(iv:getClothingItemName())
    end
    return "[" .. table.concat(out, ",") .. "]"
end

local function describe(o, animal)
    local md = o:getModData()
    local base = string.format("%.1f,%.1f,%d", o:getX(), o:getY(), math.floor(o:getZ()))
    local ai = SpringfieldLegendBehaviors and SpringfieldLegendBehaviors.describe and SpringfieldLegendBehaviors.describe(o) or "behaviour layer not loaded"
    if animal then
        local skin = o:getAnimalVisual() and o:getAnimalVisual():getSkinTexture() or "?"
        local adef = AnimalDefinitions.getDef(o:getAnimalType())
        local model = adef and adef:getBodyModelStr() or "?"
        print(string.format("[SgfLineup] I %s type=%s breed=%s model=%s skin=%s wild=%s hp=%.2f at %s | ai: %s",
            tostring(o:getCustomName()), tostring(o:getAnimalType()), tostring(o:getBreed():getName()), tostring(model),
            tostring(skin), tostring(o:isWild()), o:getHealth(), base, ai))
    else
        local worn = "-"
        if SpringfieldLegendsDress and SpringfieldLegendsDress.hasBody then
            worn = tostring(SpringfieldLegendsDress.hasBody(o))
        end
        print(string.format("[SgfLineup] I %s body=%s visuals=%s speed=%s walk=%s hp=%.2f useless=%s crawl=%s at %s | ai: %s",
            tostring(md.sgfLegend), worn, visualsText(o), tostring(o:getSpeedType()), tostring(o:getWalkType()),
            o:getHealth(), tostring(o:isUseless()), tostring(o:isCrawling()), base, ai))
    end
end

local function diagnose()
    local n = 0
    eachLineup(function(o, animal)
        describe(o, animal)
        n = n + 1
    end)
    say("Legends diagnostic: " .. n .. " lines written to console.txt")
end

Events.OnGameStart.Add(clearOldGod)

Events.OnKeyPressed.Add(function(key)
    if not (isCtrlKeyDown() and isShiftKeyDown()) then return end
    if key == Keyboard.KEY_L then
        try("lineup spawn", spawnLineup)
    elseif key == Keyboard.KEY_K then
        try("lineup clear", clearLineup)
    elseif key == Keyboard.KEY_U then
        try("lineup freeze toggle", toggleFreeze)
    elseif key == Keyboard.KEY_I then
        try("lineup diagnostic", diagnose)
    end
end)
print("[SgfLineup] ready: Ctrl+Shift+L spawn, K remove, U freeze toggle, I diagnostic")
