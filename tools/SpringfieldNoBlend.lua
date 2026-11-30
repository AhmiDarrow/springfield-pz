-- Springfield, Missouri: the game's "blending" off in a world of this map, so the squares the map wrote
-- and the land grown round them stay as they are.
--
-- What the game does (zombie.iso.worldgen.blending.Blending.applyBlending, run from a chunk's update):
-- a chunk it did not grow whole (a chunk of map squares, or one grown round map squares) blends with
-- each wholly grown neighbour: removeTrees takes the trees off its squares up to eight rows in from that
-- side, changeGround lays the neighbour's ground on its grass. Here two chunks in three are grown whole
-- and most of the rest hold a road or a house (chunkscan 2026-11-23: 66 % / 29 %), so every road through
-- a wood would run in a strip with no trees.
--
-- How (Real USA's way, its RUSA_NoBlend.lua): as a chunk loads, mark it as not grown whole and its four
-- sides as blended. A chunk marked so is never a source and never blends itself. The flags are the
-- blending's own and are saved with the chunk. It changes no square. Off after its first error.
local MAP = "Springfield, Missouri"
local on, told = true, false

local function here()
    local world = getWorld and getWorld()
    local maps = world and world:getMap()
    return maps ~= nil and string.find(maps, MAP, 1, true) ~= nil
end

local function mark(chunk)
    if chunk:isBlendingDoneFull() then
        chunk:setBlendingDoneFull(false)
    end
    for side = 0, 3 do
        if not chunk:isBlendingDone(side) then
            chunk:setBlendingModified(side)
        end
    end
end

Events.LoadChunk.Add(function(chunk)
    if not on or not chunk then return end
    local ok, err = pcall(function()
        if here() then
            mark(chunk)
            if not told then
                told = true
                print("[SpringfieldMO] ground blending and tree thinning off in this world")
            end
        end
    end)
    if not ok then
        on = false
        print("[SpringfieldMO] blending left to the game after an error: " .. tostring(err))
    end
end)
