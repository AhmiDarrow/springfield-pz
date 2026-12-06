-- Local legends. On by default. Off spawns none of the eight.
-- The plates in assets/legends/ref are the reference. This script spawns a
-- tagged zombie or a custom animal type for each legend. The mod bundles
-- creature models and SpringfieldLegends/DressLegends.lua dresses the zombies
-- and registers the custom animal spawns. Hazmat and the lab coat are outfits on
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

SpringfieldLegends.isSpringfield = springfieldLoaded

local function legendsOn()
    if getSandboxOptions == nil then return true end
    local options = getSandboxOptions()
    if options == nil or options.getOptionByName == nil then return true end
    local option = options:getOptionByName("SpringfieldMO.LocalLegends")
    if option == nil or option.getValue == nil then return true end
    return option:getValue() ~= false
end

SpringfieldLegends.legendsOn = legendsOn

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
    local online = isServer and isServer() and getOnlinePlayers()
    if online then
        for i = 0, online:size() - 1 do
            local player = online:get(i)
            if player and not player:isDead() then list[#list + 1] = player end
        end
    elseif getSpecificPlayer then
        local count = getNumActivePlayers and getNumActivePlayers() or 1
        for i = 0, count - 1 do
            local player = getSpecificPlayer(i)
            if player and not player:isDead() then list[#list + 1] = player end
        end
    end
    return list
end

local function nearSurface(plist, x, y)
    for _, player in ipairs(plist) do
        local dx, dy = player:getX() - x, player:getY() - y
        if math.floor(player:getZ()) == 0 and dx * dx + dy * dy <= NEAR * NEAR then return true end
    end
    return false
end

local function night()
    if getGameTime == nil then return false end
    local hour = getGameTime():getHour()
    return hour >= 21 or hour < 5
end

local function squareOk(x, y, z, outside, room)
    local cell = getCell()
    local square = cell and cell:getGridSquare(x, y, z)
    return square ~= nil
        and (not outside or square:isOutside())
        and (not room or square:getRoom() == room)
        and not square:isWaterSquare()
        and square:isFree(true)
        and square:TreatAsSolidFloor()
end

local function drySquare(x, y, z, outside, room)
    x, y = math.floor(x), math.floor(y)
    if squareOk(x, y, z, outside, room) then return x, y end
    for radius = 1, 6 do
        for dx = -radius, radius do
            for dy = -radius, radius do
                if math.max(math.abs(dx), math.abs(dy)) == radius
                    and squareOk(x + dx, y + dy, z, outside, room) then
                    return x + dx, y + dy
                end
            end
        end
    end
    if room then
        local squares = room:getSquares()
        local best, distance
        for i = 0, squares:size() - 1 do
            local square = squares:get(i)
            local sx, sy = square:getX(), square:getY()
            local d = (sx - x) ^ 2 + (sy - y) ^ 2
            if (not distance or d < distance) and squareOk(sx, sy, z, outside, room) then
                best, distance = square, d
            end
        end
        if best then return best:getX(), best:getY() end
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

local function zombie(x, y, z, outfit, crawler, health, title, outside, room)
    local sx, sy = drySquare(x, y, z, outside, room)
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
        local behavior = SpringfieldLegendBehaviors
        if title and behavior and behavior.HEALTH[title] then
            zed:setHealth(behavior.HEALTH[title])
            zed:getModData().sgfHpInit = true
        elseif health and zed.setHealth then
            zed:setHealth(health)
        end
    end)
    if title then nameZombie(zed, title) end
    return zed
end

local function animalAt(x, y, z, title, outside, room, kind, breedName)
    local sx, sy = drySquare(x, y, z, outside, room)
    if not sx then return nil end
    -- Real Legend animal types from the bundled
    -- SpringfieldLegends/LegendAnimals.lua; vanilla boar / buck is the fallback.
    if SpringfieldLegendsDress and SpringfieldLegendsDress.spawnLegendAnimal then
        local legend = SpringfieldLegendsDress.spawnLegendAnimal(sx, sy, z or 0, title)
        if legend then return legend end
    end
    if kind == nil or AnimalDefinitions == nil or addAnimal == nil then return nil end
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
                if zombie(x + ZombRand(6), y + ZombRand(6), z, "HazardSuit", false, 1, nil, false, room) then
                    made = made + 1
                end
            end
            return made > 0
        end)
    elseif name == "sgf_lab" then
        spawnOnce("outfit:" .. key, function()
            return zombie(x, y, z, "Doctor", false, 1, nil, false, room) ~= nil
        end)
        if legendsOn() then
            spawnOnce("subject", function()
                local zed = zombie(x + 3, y + 2, z, "Generic01", false, 1.4, "Subject", false, room)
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
            return zombie(x + 2, y + 2, z, "Generic01", false, 2.4, "The Kept", false, room) ~= nil
        end)
    elseif name == "sgf_albinolab" then
        spawnOnce("outfit:" .. key, function()
            return zombie(x, y, z, "Doctor", false, 1, nil, false, room) ~= nil
        end)
    elseif name == "sgf_quarryshaft" and legendsOn() then
        spawnOnce("gowrow-quarry", function()
            return animalAt(x + 1, y + 1, z, "Gowrow", false, room) ~= nil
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
        local first = zombie(site.x, site.y, 0, "HospitalPatient", false, 1.2, "Graft", site.outside)
        local second = zombie(site.x + 2, site.y + 1, 0, "HospitalPatient", false, 1.2, "Graft", site.outside)
        if first then
            pcall(function()
                local visual = first:getHumanVisual()
                visual:setHairModel("Bald")
                visual:setBeardModel("")
            end)
        end
        return first ~= nil or second ~= nil
    elseif kind == "gowrow" then
        return animalAt(site.x, site.y, 0, "Gowrow", site.outside) ~= nil
    elseif kind == "howler" then
        if not night() then return false end
        local animal = animalAt(site.x, site.y, 0, "Howler", site.outside, nil, "boar", "largeblack")
        return animal ~= nil
    elseif kind == "snawfus" then
        local animal = animalAt(site.x, site.y, 0, "Snawfus", site.outside, nil, "buck", "whitetailed")
        return animal ~= nil
    elseif kind == "blueman" then
        local zed = zombie(site.x, site.y, 0, "Generic01", false, 2.6, "Blue Man", site.outside)
        if not zed then return false end
        hand(zed, "Base.WoodenStick")
        return true
    elseif kind == "ratman" then
        local made = 0
        for i = 0, 2 do
            if zombie(site.x + i * 2, site.y, 0, "Generic01", false, 0.45, "Ratman", site.outside) then
                made = made + 1
            end
        end
        return made > 0
    end
    return false
end

local function onMinute()
    if not springfieldLoaded() or not legendsOn() then return end
    local plist = players()
    for _, site in ipairs(SITES) do
        if not marked(site.id) and nearSurface(plist, site.x, site.y) then
            spawnOnce(site.id, function() return spawnSite(site) end)
        end
    end
end

-- Roaming legends. The sites above are eleven 70-tile circles on a 39 by 34 km
-- map, so nobody met one. Now each legend keeps a home range around its sites
-- (TERRITORY) and turns up there, rarely, where the player is looking.
--
-- Each game hour a player outdoors has a 1 in LegendHours chance of a roll,
-- and never twice inside half of LegendHours. A roll gives either a sighting
-- (the legend whose range the player is in, at its hour, 20 to 38 tiles off
-- in front of the player) or, more often, a sign that one is about: a call in
-- the dark, blood and bones in the grass, a Ratman's dropped trinkets. Signs
-- are cheap (one sound, a few world items) and are how the legends become
-- part of the world before anyone meets one. The Snawfus and the Blue Man
-- stay one of a kind: met roaming, their site is marked done.
local function sightingHours()
    local hours = 24
    pcall(function()
        hours = getSandboxOptions():getOptionByName("SpringfieldMO.LegendHours"):getValue()
    end)
    return tonumber(hours) or 24
end
SpringfieldLegends.sightingHours = sightingHours

-- Home ranges, in tiles, around the real places in the lore (MANIFEST.md).
-- when: "night", "day", "dusk" (dusk, night and dawn) or "any".
local TERRITORY = {
    { kind = "gowrow",  x = 45708, y = 38882, r = 1800, when = "any" },   -- Fantastic Caverns
    { kind = "gowrow",  x = 56784, y = 54225, r = 1400, when = "any" },   -- Sequiota
    { kind = "gowrow",  x = 58050, y = 56967, r = 1400, when = "any" },   -- Winoka
    { kind = "gowrow",  x = 41713, y = 59742, r = 1800, when = "any" },   -- Wilson's Creek
    { kind = "howler",  x = 49400, y = 40600, r = 3500, when = "night" }, -- north of town
    { kind = "howler",  x = 45737, y = 39015, r = 3000, when = "night" }, -- caverns road
    { kind = "howler",  x = 41800, y = 59680, r = 3000, when = "night" }, -- Wilson's Creek
    { kind = "snawfus", x = 42998, y = 54467, r = 4000, when = "dusk" },  -- hills west
    { kind = "blueman", x = 41200, y = 59400, r = 3000, when = "dusk" },  -- west of the battlefield
    { kind = "ratman",  x = 51740, y = 47440, r = 1800, when = "night", town = true }, -- Jordan Creek
}
SpringfieldLegends.TERRITORY = TERRITORY

local function hourNow()
    local hour = 12
    pcall(function() hour = getGameTime():getHour() end)
    return hour
end

local function timeFits(when, hour)
    if when == "any" then return true end
    local isNight = hour >= 21 or hour < 5
    if when == "night" then return isNight end
    if when == "dusk" then return isNight or hour == 5 or hour == 6 or hour == 19 or hour == 20 end
    return not isNight
end

local function inTown(square)
    local zone
    pcall(function() zone = square:getZone():getType() end)
    return zone == "TownZone" or zone == "TrailerPark" or zone == "ParkingStall"
end

-- The legend whose range (x, y) lies in and whose hour it is, nearest home first.
local function rangeKind(x, y, town, hour)
    local best, bestD
    for _, t in ipairs(TERRITORY) do
        local dx, dy = x - t.x, y - t.y
        local d = dx * dx + dy * dy
        if d <= t.r * t.r and (town == false or t.town) and timeFits(t.when, hour)
            and not ((t.kind == "snawfus" or t.kind == "blueman") and marked(t.kind))
            and (bestD == nil or d < bestD) then
            best, bestD = t.kind, d
        end
    end
    return best
end
SpringfieldLegends.rangeKind = rangeKind

-- The range a sign belongs to: any legend's, at any hour (signs linger).
local function nearestRange(x, y)
    local best, bestD
    for _, t in ipairs(TERRITORY) do
        local dx, dy = x - t.x, y - t.y
        local d = dx * dx + dy * dy
        if d <= t.r * t.r and (bestD == nil or d < bestD) then best, bestD = t, d end
    end
    return best
end

local function facing(player)
    local angle
    pcall(function() angle = player:getForwardDirection():getDirection() end)
    if angle == nil then angle = math.rad(ZombRand(360)) end
    -- within 50 degrees either side of where the player looks
    return angle + math.rad(ZombRand(101) - 50)
end

local function ahead(player, near, far)
    local angle, dist = facing(player), near + ZombRand(far - near + 1)
    return math.floor(player:getX() + math.cos(angle) * dist), math.floor(player:getY() + math.sin(angle) * dist)
end

local function note(player, text)
    pcall(function() HaloTextHelper.addText(player, text) end)
end

-- The player's language when the Translate files have the key, else the English here.
local function tr(key, fallback)
    local text = getTextOrNull and getTextOrNull(key)
    if text and text ~= "" and text ~= key then return text end
    return fallback
end

local function worldSound(name, x, y, radius)
    pcall(function()
        local square = getCell():getGridSquare(x, y, 0)
        if square then getSoundManager():PlayWorldSound(name, square, 0, radius, 1.0, false) end
    end)
end

local CALL = { howler = "MetaWolfHowl", snawfus = "AnimalVoiceBuckIdle" }
local TRINKETS = { "Base.Ring_Left_RingFinger_Gold", "Base.Ring_Left_RingFinger_Silver", "Base.Necklace_Silver",
    "Base.WristWatch_Left_ClassicBrown", "Base.KeyRing", "Base.Key1", "Base.CarKey" }

-- A sign that a legend is about, near the player. Returns true when one was left.
local function leaveSign(player, territory, hour)
    local kind = territory.kind
    local isNight = hour >= 21 or hour < 5
    if isNight and CALL[kind] and kind ~= "gowrow" then
        local x, y = ahead(player, 45, 70)
        worldSound(CALL[kind], x, y, 90)
        note(player, kind == "howler" and tr("IGUI_SGF_Legend_Howl", "Something howls out there. Not a dog.")
            or tr("IGUI_SGF_Legend_DeerCall", "A deer calls, far off. Then nothing."))
        return true
    end
    local x, y = ahead(player, 8, 16)
    local sx, sy = drySquare(x, y, 0, true)
    if not sx then return false end
    local square = getCell():getGridSquare(sx, sy, 0)
    if square == nil then return false end
    local ok = pcall(function()
        if kind == "ratman" then
            for _ = 1, 2 + ZombRand(3) do
                square:AddWorldInventoryItem(TRINKETS[ZombRand(#TRINKETS) + 1], ZombRand(10) / 10, ZombRand(10) / 10, 0)
            end
        else
            for _ = 1, 3 do addBloodSplat(square, 4) end
            square:AddWorldInventoryItem(kind == "gowrow" and "Base.AnimalBone" or "Base.SmallAnimalBone", 0.5, 0.5, 0)
            if kind ~= "snawfus" then square:AddWorldInventoryItem("Base.AnimalBone", 0.2, 0.7, 0) end
        end
    end)
    if ok then
        local text = {
            gowrow = "Gnawed bones, still wet. Something big dragged them here.",
            howler = "Torn ground and bones. Whatever ate here was huge.",
            snawfus = "Hoofprints, too big for a deer, and blood on the dogwood.",
            blueman = "Bones, picked clean, laid out in a row.",
            ratman = "Rings and keys, dropped in a line toward the drain.",
        }
        local key = ({ gowrow = "Gowrow", howler = "Howler", snawfus = "Snawfus", blueman = "BlueMan", ratman = "Ratman" })[kind]
        note(player, text[kind] and tr("IGUI_SGF_Sign_" .. key, text[kind]) or tr("IGUI_SGF_Sign_Other", "Something was here."))
    end
    return ok
end
SpringfieldLegends.leaveSign = leaveSign

local function worldHours()
    local h = 0
    pcall(function() h = getGameTime():getWorldAgeHours() end)
    return tonumber(h) or 0
end

local function playerKey(player)
    local key = "sp"
    pcall(function() key = player:getUsername() or "sp" end)
    return tostring(key)
end

local function onHour()
    if not springfieldLoaded() or not legendsOn() then return end
    local hours = sightingHours()
    if hours < 1 then return end
    local cell = getCell()
    if cell == nil then return end
    local data = store()
    data.last = data.last or {}
    local now, hour = worldHours(), hourNow()
    for _, player in ipairs(players()) do
        local key = playerKey(player)
        local last = data.last[key]
        local square = player.getCurrentSquare and player:getCurrentSquare()
        local outdoors = math.floor(player:getZ()) == 0 and (square == nil or square:isOutside())
        if outdoors and (last == nil or now - last >= hours / 2) and ZombRand(hours) == 0 then
            local px, py = player:getX(), player:getY()
            local town = square ~= nil and inTown(square)
            local kind = rangeKind(px, py, town, hour)
            local done = false
            -- A sighting one roll in three; otherwise a sign of the range's legend.
            if kind and ZombRand(3) == 0 then
                local near, far = 20, 38
                if hour >= 21 or hour < 5 then near, far = 14, 24 end
                local x, y = ahead(player, near, far)
                local spot = cell:getGridSquare(x, y, 0)
                if spot and spot:isOutside() and spawnSite({ x = x, y = y, kind = kind, outside = true }) then
                    if kind == "snawfus" or kind == "blueman" then mark(kind) end
                    if CALL[kind] then worldSound(CALL[kind], x, y, 60) end
                    done = true
                end
            end
            if not done then
                local territory = nearestRange(px, py)
                if territory and not (town and not territory.town) then
                    done = leaveSign(player, territory, hour)
                end
            end
            if done then data.last[key] = now end
        end
    end
end

Events.OnSeeNewRoom.Add(onSeeRoom)
-- Dedicated servers: the client relays the rooms it sees (SpringfieldRoomSeen.lua).
SpringfieldRoomSeen = SpringfieldRoomSeen or { handlers = {} }
SpringfieldRoomSeen.handlers = SpringfieldRoomSeen.handlers or {}
SpringfieldRoomSeen.handlers["legends"] = onSeeRoom
Events.EveryOneMinute.Add(onMinute)
Events.EveryHours.Add(onHour)
