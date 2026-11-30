-- The dead below Springfield. When a player first sees a cave room, a few
-- zombies are already in it: in the chambers (sgf_cavern) mostly people who
-- were living down there, now and then one in a passage (sgf_caveleg) or in
-- a breach cellar (sgf_breach). Each room is filled once per save
-- (ModData "SgfCaves"). Same spawning call as SpringfieldLegends.lua.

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
