-- Put LegendBody at the UNDERWEAR_BOTTOM index so it is the lowest body layer
-- and hides the vanilla body (via clothingItem m_Masks) while remaining a
-- skinned Bip01 mesh. B42.22 BodyLocationGroup takes ItemBodyLocation
-- objects, not strings, so look the registered location up first.
-- HumanVisual.addClothingItem drops any item whose location is not in the
-- "Human" group, so this has to work; failures are logged, not swallowed.
if SpringfieldLegends_BodyLocation then return end
SpringfieldLegends_BodyLocation = true

local TAG = "[SpringfieldLegends] "
local LOCATION = "SpringfieldMO:LegendBody"

local function place()
    local group = BodyLocations.getGroup("Human")
    local loc = ItemBodyLocation.get(ResourceLocation.of(LOCATION))
    if loc == nil then
        print(TAG .. "body location " .. LOCATION .. " not registered (registries.lua)")
        return
    end
    group:getOrCreateLocation(loc)
    local uw = ItemBodyLocation.UNDERWEAR_BOTTOM
    local idx = uw and group:indexOf(uw) or -1
    if idx >= 0 then group:moveLocationToIndex(loc, idx) end
    print(TAG .. "body location " .. LOCATION .. " in Human group at index "
        .. tostring(group:indexOf(loc)) .. " (located=" .. tostring(group:getLocation(loc) ~= nil) .. ")")
end

Events.OnGameBoot.Add(function()
    local ok, err = pcall(place)
    if not ok then print(TAG .. "body location setup failed: " .. tostring(err)) end
end)
