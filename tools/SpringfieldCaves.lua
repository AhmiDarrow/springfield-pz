-- The dead below Springfield. When a player first sees a cave room, a few
-- zombies are already in it: in the chambers (sgf_cavern) mostly people who
-- were living down there, now and then one in a passage (sgf_caveleg) or in
-- a breach cellar (sgf_breach). Each room is filled once per save
-- (ModData "SgfCaves"). Same spawning call as SpringfieldLegends.lua.
-- The Gowrow lives in wet caves (assets/legends/MANIFEST.md): now and then a
-- chamber holds its leavings (blood, gnawed bones), and very rarely the
-- Gowrow itself, at most twice a save, only with Local Legends on.

if isClient() then return end
if SpringfieldCaves and SpringfieldCaves.wired then return end
SpringfieldCaves = SpringfieldCaves or {}
SpringfieldCaves.wired = true

local DWELLERS = { "Hobbo", "Hobbo", "Camper", "Survivalist", "Survivalist02", "Hunter", "Redneck",
                   "Fisherman", "Bandit_Early", "Generic01" }
local PASSERS = { "Generic01", "Hobbo", "Camper", "Hunter", "Survivalist" }

-- name -> chance the room has anyone, most and fewest, outfit list
local ROOMS = {
    sgf_cavern = { chance = 70, least = 1, most = 3, outfits = DWELLERS },
    sgf_caveleg = { chance = 18, least = 1, most = 1, outfits = PASSERS },
    sgf_breach = { chance = 50, least = 1, most = 1, outfits = DWELLERS },
}

local function springfieldLoaded()
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil then return false end
    for i = 0, dirs:size() - 1 do
        if dirs:get(i) == "Springfield, Missouri" then return true end
    end
    return false
end

local function store()
    local data = ModData.getOrCreate("SgfCaves")
    data.done = data.done or {}
    return data
end

local function roomName(room)
    if room == nil then return nil end
    local name = room.getName and room:getName()
    if name and name ~= "" then return name end
    local def = room.getRoomDef and room:getRoomDef()
    return def and def.getName and def:getName() or nil
end

-- A free square that is really in this room: the room is an irregular cave,
-- so its bounding box holds rock too.
local function freeSquare(room, def)
    -- The room's own squares first: a cave room is a sparse, irregular shape
    -- and random spots in its bounding box mostly land in rock.
    local list = room.getSquares and room:getSquares()
    if list and list.size and list:size() > 0 then
        for _ = 1, 24 do
            local sq = list:get(ZombRand(list:size()))
            if sq and sq:isFree(false) then return sq end
        end
    end
    local cell = getCell()
    if cell == nil then return nil end
    local x0, y0, z = def:getX(), def:getY(), def:getZ()
    local x1 = def.getX2 and def:getX2() or (x0 + 8)
    local y1 = def.getY2 and def:getY2() or (y0 + 8)
    for _ = 1, 16 do
        local sq = cell:getGridSquare(x0 + ZombRand(math.max(1, x1 - x0)), y0 + ZombRand(math.max(1, y1 - y0)), z)
        if sq and sq:getRoom() == room and sq:isFree(false) then
            return sq
        end
    end
    return nil
end

local function legendsOn()
    return SpringfieldLegends ~= nil and SpringfieldLegends.legendsOn ~= nil and SpringfieldLegends.legendsOn()
end

local SIGN_CHANCE, GOWROW_CHANCE, GOWROW_MAX = 12, 3, 2

local function gowrowSigns(room, def, data)
    if not legendsOn() then return end
    local roll = ZombRand(100)
    if roll < GOWROW_CHANCE and (data.gowrows or 0) < GOWROW_MAX
        and SpringfieldLegendsDress and SpringfieldLegendsDress.spawnLegendAnimal then
        local sq = freeSquare(room, def)
        if sq and SpringfieldLegendsDress.spawnLegendAnimal(sq:getX(), sq:getY(), sq:getZ(), "Gowrow") then
            data.gowrows = (data.gowrows or 0) + 1
            return
        end
    end
    if roll < SIGN_CHANCE then
        local sq = freeSquare(room, def)
        if sq == nil then return end
        for _ = 1, 3 do addBloodSplat(sq, 4) end
        sq:AddWorldInventoryItem("Base.AnimalBone", 0.4, 0.5, 0)
        sq:AddWorldInventoryItem("Base.AnimalBone", 0.7, 0.2, 0)
    end
end

local function onSeeRoom(room)
    if room == nil or not springfieldLoaded() then return end
    local name = roomName(room)
    local rule = name and ROOMS[name]
    if rule == nil then return end
    local def = room.getRoomDef and room:getRoomDef()
    if def == nil then return end
    local key = name .. ":" .. tostring(def:getX()) .. ":" .. tostring(def:getY()) .. ":" .. tostring(def:getZ())
    local data = store()
    if data.done[key] then return end
    data.done[key] = true
    if name == "sgf_cavern" then
        pcall(function() gowrowSigns(room, def, data) end)
    end
    if ZombRand(100) >= rule.chance then return end
    local count = rule.least + ZombRand(rule.most - rule.least + 1)
    for _ = 1, count do
        local sq = freeSquare(room, def)
        if sq then
            local outfit = rule.outfits[ZombRand(#rule.outfits) + 1]
            pcall(function()
                addZombiesInOutfit(sq:getX(), sq:getY(), sq:getZ(), 1, outfit, 50, false, false, false, false,
                    false, false, 1.0)
            end)
        end
    end
end

Events.OnSeeNewRoom.Add(onSeeRoom)
-- Dedicated servers: the client relays the rooms it sees (SpringfieldRoomSeen.lua).
SpringfieldRoomSeen = SpringfieldRoomSeen or { handlers = {} }
SpringfieldRoomSeen.handlers = SpringfieldRoomSeen.handlers or {}
SpringfieldRoomSeen.handlers["caves"] = onSeeRoom
