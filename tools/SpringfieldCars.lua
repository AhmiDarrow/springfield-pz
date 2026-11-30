-- Fuller parking on a Springfield-only world.
-- Vanilla parking stalls spawn a vehicle about 16% of the time. This map
-- already has the stalls; the rate is what leaves the streets empty.
-- Applies only when Springfield, Missouri is the world's only map, so
-- Kentucky and Real USA keep their own rate. Loaded from common/ only.

if SpringfieldCars and SpringfieldCars.wired then return end
SpringfieldCars = SpringfieldCars or {}
SpringfieldCars.wired = true

local RATE = 40

local function springfieldOnly()
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil or dirs:size() ~= 1 then return false end
    return dirs:get(0) == "Springfield, Missouri"
end

local function apply()
    local dist = VehicleZoneDistribution
    local stall = dist and dist.parkingstall
    if not stall then return end
    if springfieldOnly() then
        if not stall.sgfRaised then
            stall.sgfOriginalRate = stall.spawnRate
        end
        stall.spawnRate = RATE
        stall.sgfRaised = true
    elseif stall.sgfRaised then
        stall.spawnRate = stall.sgfOriginalRate
        stall.sgfRaised = nil
        stall.sgfOriginalRate = nil
    end
end

apply()
Events.OnLoadMapZones.Add(apply)
Events.OnGameStart.Add(apply)
