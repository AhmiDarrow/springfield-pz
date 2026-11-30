-- Local legends. On by default. Off spawns none of the eight.
-- The plates in assets/legends/ref are the reference. This script spawns a
-- stand-in for each one: a zombie, a crawler, a black boar, or a stag, marked
-- with sgfLegend mod data or an animal custom name. The mod bundles creature
-- models, and SpringfieldLegends/DressLegends.lua swaps them onto the
-- stand-ins by watching those marks. Hazmat and the lab coat are outfits on
-- ordinary dead, and they still show up with the option off.
-- Ghosts are not in this list. Coordinates are live tiles of the one-region
-- metro map (tools/metro_region.json). The city keeps its old tiles; sites
-- outside the city canvas were carried from the old satellite sheets to the
-- real place they stood for (tools/metro_remap.py, output/metro/remap_coords.json).

if isClient() then return end
if SpringfieldLegends and SpringfieldLegends.wired then return end
SpringfieldLegends = SpringfieldLegends or {}
SpringfieldLegends.wired = true

local NEAR = 70

local function springfieldLoaded()
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil then return false end
    for i = 0, dirs:size() - 1 do
        if dirs:get(i) == "Springfield, Missouri" then return true end
    end
    return false
end

local function legendsOn()
    if getSandboxOptions == nil then return true end
    local options = getSandboxOptions()
    if options == nil or options.getOptionByName == nil then return true end
    local option = options:getOptionByName("SpringfieldMO.LocalLegends")
    if option == nil or option.getValue == nil then return true end
    return option:getValue() ~= false
end

local function store()
    return ModData.getOrCreate("SgfLegends")
end

local function marked(id)
    local data = store()
    data.done = data.done or {}
    return data.done[id] == true
end

local function mark(id)
    local data = store()
    data.done = data.done or {}
    data.done[id] = true
end

local function players()
    local list = {}
    if getOnlinePlayers then
        local online = getOnlinePlayers()
        if online then
            for i = 0, online:size() - 1 do
                list[#list + 1] = online:get(i)
            end
        end
    end
    if #list == 0 and getSpecificPlayer then
        local player = getSpecificPlayer(0)
        if player then list[1] = player end
    end
    return list
end

local function near(x, y, dist)
    dist = dist or NEAR
    for _, player in ipairs(players()) do
        local px, py = player:getX(), player:getY()
        if px and py then
            local dx, dy = px - x, py - y
            if dx * dx + dy * dy <= dist * dist then return true end
        end
    end
    return false
end

local function night()
    if getGameTime == nil then return false end
    local hour = getGameTime():getHour()
    return hour >= 21 or hour < 5
end

local function squareOk(x, y, z)
    local cell = getCell()
    if cell == nil then return false end
    local square = cell:getGridSquare(math.floor(x), math.floor(y), z or 0)
    if square == nil then return false end
    if square.isWaterSquare and square:isWaterSquare() then return false end
    return true
end

local function drySquare(x, y, z)
    if squareOk(x, y, z) then return x, y end
    local shifts = { 2, -2, 4, -4, 6, -6 }
    for _, dx in ipairs(shifts) do
        for _, dy in ipairs(shifts) do
            if squareOk(x + dx, y + dy, z) then return x + dx, y + dy end
        end
    end
    return nil
end

local function nameZombie(zed, title)
    pcall(function()
        local desc = zed:getDescriptor()
        if desc then
            desc:setForename(title)
            desc:setSurname("")
        end
    end)
    pcall(function()
        zed:getModData().sgfLegend = title
    end)
end

local function hand(zed, itemType)
    pcall(function()
        local item = zed:getInventory():AddItem(itemType)
        if item and zed.setPrimaryHandItem then
            zed:setPrimaryHandItem(item)
        end
        if item and zed.setSecondaryHandItem then
            zed:setSecondaryHandItem(item)
        end
    end)
end

-- health is the game's zombie health float. The height argument is not
-- applied here; size comes from the model scale in the bundled Legends
-- model scripts.
local function zombie(x, y, z, outfit, crawler, health, height, title)
    local sx, sy = drySquare(x, y, z)
    if not sx then return nil end
    local made
    local ok = pcall(function()
        -- A crawler spawns belly down (fallOnFront). Face up it lies on its
        -- back until it turns over, which reads as a corpse.
        made = addZombiesInOutfit(sx, sy, z or 0, 1, outfit or "Generic01", 50, crawler == true, crawler == true, false, false, false, false, health or 1.0)
    end)
    if not ok or made == nil or made.size == nil or made:size() < 1 then return nil end
    local zed = made:get(0)
    pcall(function()
        if health and zed.setHealth then zed:setHealth(health) end
    end)
    if title then nameZombie(zed, title) end
    return zed
end

local function animalAt(x, y, z, kind, breedName, title)
    local sx, sy = drySquare(x, y, z)
    if not sx then return nil end
    -- Real Legend animal types (sgfhowler / sgfsnawfus) from the bundled
    -- SpringfieldLegends/LegendAnimals.lua; vanilla boar / buck is the fallback.
    if SpringfieldLegendsDress and SpringfieldLegendsDress.spawnLegendAnimal then
        local legend = SpringfieldLegendsDress.spawnLegendAnimal(sx, sy, z or 0, title)
        if legend then return legend end
    end
    if AnimalDefinitions == nil or addAnimal == nil then return nil end
    local def = AnimalDefinitions.getDef(kind)
    if def == nil then return nil end
    local breed = def:getBreedByName(breedName)
    local animal = addAnimal(getCell(), sx, sy, z or 0, kind, breed)
    if animal == nil then return nil end
    if animal.addToWorld then animal:addToWorld() end
    pcall(function() animal:setCustomName(title) end)
    return animal
end

local function spawnOnce(id, fn)
    if marked(id) then return end
    local ok = fn()
    if ok then mark(id) end
end

local function roomTitle(room)
    if room == nil then return "" end
    if room.getName then
        local name = room:getName()
        if name and name ~= "" then return name end
    end
    local def = room.getRoomDef and room:getRoomDef()
    if def and def.getName then
        local name = def:getName()
        if name then return name end
    end
    return ""
end

local function onSeeRoom(room)
    if not springfieldLoaded() or room == nil then return end
    local name = roomTitle(room)
    local def = room.getRoomDef and room:getRoomDef()
    if def == nil then return end
    local x, y, z = def:getX() + 2, def:getY() + 2, def:getZ()
    local key = name .. ":" .. tostring(def:getX()) .. ":" .. tostring(def:getY()) .. ":" .. tostring(z)
    if name == "sgf_cheesebunker" or name == "sgf_arms" then
        spawnOnce("outfit:" .. key, function()
            local count = name == "sgf_arms" and 2 or 4
            local made = 0
            for _ = 1, count do
                if zombie(x + ZombRand(6), y + ZombRand(6), z, "HazardSuit", false, 1, 0, nil) then
                    made = made + 1
                end
            end
            return made > 0
        end)
    elseif name == "sgf_lab" then
        spawnOnce("outfit:" .. key, function()
            return zombie(x, y, z, "Doctor", false, 1, 0, nil) ~= nil
        end)
        if legendsOn() then
            spawnOnce("subject", function()
                local zed = zombie(x + 3, y + 2, z, "Generic01", false, 1.4, -0.22, "Subject")
                if not zed then return false end
                pcall(function()
                    local visual = zed:getHumanVisual()
                    visual:setHairModel("Bald")
                    visual:setBeardModel("")
                end)
                return true
            end)
        end
    elseif name == "sgf_cages" and legendsOn() then
        spawnOnce("kept", function()
            return zombie(x + 2, y + 2, z, "Generic01", false, 2.4, 0.12, "The Kept") ~= nil
        end)
    elseif name == "sgf_albinolab" then
        spawnOnce("outfit:" .. key, function()
            return zombie(x, y, z, "Doctor", false, 1, 0, nil) ~= nil
        end)
    elseif name == "sgf_quarryshaft" and legendsOn() then
        spawnOnce("gowrow-quarry", function()
            return zombie(x + 1, y + 1, z, "Generic01", true, 1.6, -0.15, "Gowrow") ~= nil
        end)
    end
end

-- Surface sites. Live tiles of the metro map.
local SITES = {
    { id = "graft", x = 52859, y = 40471, kind = "graft" },
    { id = "gowrow-caverns", x = 45708, y = 38882, kind = "gowrow" },  -- Fantastic Caverns mouth
    { id = "gowrow-sequiota", x = 56784, y = 54225, kind = "gowrow" },  -- pond edge, dry
    { id = "gowrow-winoka", x = 58050, y = 56967, kind = "gowrow" },
    { id = "gowrow-wilson", x = 41713, y = 59742, kind = "gowrow" },
    { id = "howler-north", x = 49400, y = 40600, kind = "howler" },
    { id = "howler-caverns", x = 45737, y = 39015, kind = "howler" },
    { id = "howler-wilson", x = 41800, y = 59680, kind = "howler" },
    { id = "snawfus", x = 42998, y = 54467, kind = "snawfus" },  -- real place east of Republic, inside the city canvas
    { id = "blueman", x = 41200, y = 59400, kind = "blueman" },
    { id = "ratman", x = 51740, y = 47440, kind = "ratman" },
}

local function spawnSite(site)
    local kind = site.kind
    if kind == "graft" then
        local first = zombie(site.x, site.y, 0, "HospitalPatient", false, 1.2, 0, "Graft")
        local second = zombie(site.x + 2, site.y + 1, 0, "HospitalPatient", false, 1.2, 0, "Graft")
        if first then
            pcall(function()
                local visual = first:getHumanVisual()
                visual:setHairModel("Bald")
                visual:setBeardModel("")
            end)
        end
        return first ~= nil or second ~= nil
    elseif kind == "gowrow" then
        return zombie(site.x, site.y, 0, "Generic01", true, 1.6, -0.15, "Gowrow") ~= nil
    elseif kind == "howler" then
        if not night() then return false end
        local animal = animalAt(site.x, site.y, 0, "boar", "largeblack", "Howler")
        return animal ~= nil
    elseif kind == "snawfus" then
        local animal = animalAt(site.x, site.y, 0, "buck", "whitetailed", "Snawfus")
        if animal == nil then return false end
        local data = store()
        pcall(function() data.snawfus = animal:getOnlineID() end)
        return true
    elseif kind == "blueman" then
        local zed = zombie(site.x, site.y, 0, "Generic01", false, 2.6, 0.16, "Blue Man")
        if not zed then return false end
        hand(zed, "Base.WoodenStick")
        return true
    elseif kind == "ratman" then
        local made = 0
        for i = 0, 2 do
            if zombie(site.x + i * 2, site.y, 0, "Generic01", false, 0.45, -0.18, "Ratman") then
                made = made + 1
            end
        end
        return made > 0
    end
    return false
end

local function onMinute()
    if not springfieldLoaded() or not legendsOn() then return end
    for _, site in ipairs(SITES) do
        if not marked(site.id) and near(site.x, site.y) then
            spawnOnce(site.id, function() return spawnSite(site) end)
        end
    end
end

-- Roaming legends. The sites above are eleven 70-tile circles on a 39 by 34 km
-- map, so nobody met one. Each game hour a player has a 1 in LegendHours chance
-- of one turning up 35 to 55 tiles off, outdoors: Howlers at night, Gowrows by
-- day, Ratmen in town at night. The Snawfus and the Blue Man stay one of a
-- kind: met roaming, their site is marked done.
local function sightingHours()
    local hours = 24
    pcall(function()
        hours = getSandboxOptions():getOptionByName("SpringfieldMO.LegendHours"):getValue()
    end)
    return tonumber(hours) or 24
end

local function roamKind(square)
    local zone
    pcall(function() zone = square:getZone():getType() end)
    if zone == "TownZone" or zone == "TrailerPark" or zone == "ParkingStall" then
        return night() and "ratman" or nil
    end
    if night() then return "howler" end
    local pick = { "gowrow", "gowrow", "snawfus", "blueman" }
    local kind = pick[ZombRand(#pick) + 1]
    if kind ~= "gowrow" and marked(kind) then return "gowrow" end
    return kind
end

local function onHour()
    if not springfieldLoaded() or not legendsOn() then return end
    local hours = sightingHours()
    if hours < 1 then return end
    for _, player in ipairs(players()) do
        if ZombRand(hours) == 0 then
            local angle, dist = math.rad(ZombRand(360)), 35 + ZombRand(21)
            local x = math.floor(player:getX() + math.cos(angle) * dist)
            local y = math.floor(player:getY() + math.sin(angle) * dist)
            local square = getCell():getGridSquare(x, y, 0)
            local kind = square and square:isOutside() and roamKind(square)
            if kind and spawnSite({ x = x, y = y, kind = kind }) and (kind == "snawfus" or kind == "blueman") then
                mark(kind)  -- their sites' ids too
            end
        end
    end
end

local function onTen()
    if not springfieldLoaded() or not legendsOn() then return end
    local data = store()
    local id = data.snawfus
    if id == nil or getAnimal == nil then return end
    local animal = getAnimal(tonumber(id))
    if animal == nil then return end
    pcall(function()
        if animal.isDead and animal:isDead() then return end
        addSound(animal, animal:getX(), animal:getY(), animal:getZ(), 80, 30)
    end)
end

Events.OnSeeNewRoom.Add(onSeeRoom)
Events.EveryOneMinute.Add(onMinute)
Events.EveryTenMinutes.Add(onTen)
Events.EveryHours.Add(onHour)
