-- House shelves and crates that Springfield drew itself use the same
-- container types as the vanilla pieces. Some rooms never defined a shelf,
-- so the container would have been created and left empty. Where a room
-- has no shelf list, it uses the ordinary living-room shelf. Where it has
-- no crate list, it uses a household crate. Rooms that already have a list
-- keep it.

pcall(require, "Items/Distributions")

local SHELF_ROOMS = {
    "bedroom", "kidsbedroom", "hall", "diningroom", "dining",
    "office", "bathroom", "laundry",
}

local function ensure(room)
    local dist = SuburbsDistributions and SuburbsDistributions[room]
    if not dist then return end
    if not dist.shelves then
        dist.shelves = {
            procedural = true,
            procList = {
                {name = "LivingRoomShelf", min = 0, max = 99, weightChance = 100},
            },
        }
    end
    if not dist.crate then
        dist.crate = {
            procedural = true,
            procList = {
                {name = "CrateRandomJunk", min = 0, max = 1, weightChance = 100},
                {name = "CrateBooks", min = 0, max = 1, weightChance = 40},
                {name = "CrateVHSTapes", min = 0, max = 1, weightChance = 20},
            },
        }
    end
end

local function patch()
    if SuburbsDistributions == nil then return end
    for i = 1, #SHELF_ROOMS do
        ensure(SHELF_ROOMS[i])
    end
end

patch()
if Events and Events.OnGameBoot then
    Events.OnGameBoot.Add(patch)
end
