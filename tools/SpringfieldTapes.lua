-- A shelf in a Springfield house rarely rolls a tape. VHS_Home is one light
-- entry on the vanilla living-room shelf list, and a lot of those shelves
-- were swapped for a prop that cannot hold anything. This does not change
-- those weights. When a real shelf, dresser, or side table in a living room
-- or bedroom rolled no tape, about one in three gets a single home or
-- retail tape. Springfield only.

local ROOMS = {
    livingroom = true,
    bedroom = true,
}
local CONTAINERS = {
    shelves = true,
    dresser = true,
    sidetable = true,
}
local TAPES = { "Base.VHS_Home", "Base.VHS_Retail" }

local function springfieldOnly()
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil or dirs:size() ~= 1 then return false end
    return dirs:get(0) == "Springfield, Missouri"
end

local function hasTape(container)
    local items = container:getItems()
    if items == nil then return false end
    for i = 0, items:size() - 1 do
        local full = items:get(i):getFullType()
        if full == "Base.VHS_Home" or full == "Base.VHS_Retail" then
            return true
        end
    end
    return false
end

local function onFill(roomName, containerType, container)
    if container == nil or not instanceof(container, "ItemContainer") then return end  -- B42 also fires this with a loot-table picker
    if not springfieldOnly() or container == nil then return end
    if type(roomName) ~= "string" or not ROOMS[string.lower(roomName)] then return end
    if type(containerType) ~= "string" or not CONTAINERS[string.lower(containerType)] then return end
    if hasTape(container) then return end
    if ZombRand(3) ~= 0 then return end
    container:AddItem(TAPES[ZombRand(#TAPES) + 1])
end

Events.OnFillContainer.Add(onFill)
