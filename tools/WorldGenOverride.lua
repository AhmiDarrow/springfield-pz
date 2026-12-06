-- Springfield, Missouri: WorldGenOverride.lua. The game runs this file from the map's folder before it
-- reads its world generator tables (zombie.iso.worldgen.WorldGenChunk.runLuaOverride), in a world whose
-- map list names this map.
--
-- Why: the map stores only what is built and leaves plain ground to the game (tools/pack_ground.py), and
-- the game grows every 8x8 chunk that has an empty square as wilderness (WorldGenChunk.generateChunks:
-- hasEmptySquaresOnLevelZero -> genRandomChunk). Left to itself it picks that land from noise, not from
-- our biome maps: a lake, a sand bank or a pine wood in a back yard, and its random dirt trails
-- (worldgen.roads) across a field, cut wherever one of our squares stands. Found 2026-11-23.
--
-- What this file does: turns the random trails off, and adds one biome per grey level of our biome
-- maps (maps/biomemap_X_Y.png, written by pack_ground.py from the map as it was before packing) to
-- worldgen.biomes_map, named "sgf_<grey>." (with the dot). The Java part (SpringfieldSave.jar, PatchMapBiome) picks
-- them per square. Each lays the map's own ground (dark grass: 86 to 99 % of the natural ground we
-- kept, grassmix 2026-11-23) and trees at the share of squares that grey level stands for.
-- Only the game's own features are used. The way is Real USA's (its WorldGenOverride.lua and BiomePatch).
if not (worldgen and worldgen.features and worldgen.biomes_map) then
    print("[SpringfieldMO] WorldGenOverride: worldgen tables missing, nothing changed")
    return
end

worldgen.roads = {}

-- grey level -> share of squares with a tree, tufts of grass, bushes. The tree shares are the middle
-- of each band pack_ground.py sorts a chunk into (BIOME_BY_TREES); town and water banks are a guess.
local LAND = {
    [0]   = { trees = 0.02,  grass = 0.15, bushes = 0.01 },    -- by the water: the bank
    [115] = { trees = 0.04,  grass = 0.15, bushes = 0.008 },   -- town: lawns, verges and the empty lots between (was 0.02 / 0.03 / 0.002: bare, Joe 2026-12-05)
    [141] = { trees = 0.01,  grass = 0.20, bushes = 0.005 },   -- fields and open ground, under 4 % trees
    [204] = { trees = 0.065, grass = 0.30, bushes = 0.01 },    -- 4 to 9.5 %
    [153] = { trees = 0.12,  grass = 0.35, bushes = 0.02 },    -- 9.5 to 15 %
    [243] = { trees = 0.18,  grass = 0.40, bushes = 0.03 },    -- 15 to 21 %
    [255] = { trees = 0.235, grass = 0.40, bushes = 0.03 },    -- 21 to 26 %
    [217] = { trees = 0.32,  grass = 0.40, bushes = 0.04 },    -- over 26 %: the woods
}
-- Ozark hardwoods from the game's trees, as parts of the tree share.
local TREES = { maple = 0.30, linden = 0.15, dogwood = 0.10, redbud = 0.10, hawthorn = 0.10,
                maple_jumbo = 0.10, maple_jumbo_xl = 0.05, linden_jumbo = 0.05, pine = 0.05 }
local GRASS = { grass_low = 0.5, grass_medium = 0.35, generic_plant = 0.15 }
local BUSHES = { bush_regular = 1 }

local F = worldgen.features
local grassSub = worldgen.subbiomes and worldgen.subbiomes.grass
local missing = {}

-- { f = feature, p = chance } for each named feature the game has, the parts scaled to `total`
local function mix(kind, parts, total)
    local out, sum = {}, 0
    for name, part in pairs(parts) do
        if F[kind] and F[kind][name] then
            sum = sum + part
        else
            missing[kind .. "." .. name] = true
        end
    end
    for name, part in pairs(parts) do
        if F[kind] and F[kind][name] and sum > 0 and total > 0 then
            out[#out + 1] = { f = F[kind][name], p = total * part / sum }
        end
    end
    return out
end

local count = 0
if F.GROUND and F.GROUND.dark_grass then
    for grey, land in pairs(LAND) do
        local features = { GROUND = { { f = F.GROUND.dark_grass, p = 1.0 } } }
        local trees = mix("TREE", TREES, land.trees)
        local plants = mix("PLANT", GRASS, land.grass)
        local bushes = mix("BUSH", BUSHES, land.bushes)
        if #trees > 0 then features.TREE = trees end
        if #plants > 0 then features.PLANT = plants end
        if #bushes > 0 then features.BUSH = bushes end
        -- no zombies of the generator's own: the map's density (chunkdata) places them
        local params = { zombies = 0 }
        if features.TREE and grassSub then
            params.subbiomes = { TREE = { TREE = { grassSub } } }
        end
        -- the dot ends the name: the game finds a map biome by the start of its name
        -- (BiomeRegistry.get: startsWith), and "sgf_2" would be four of ours
        worldgen.biomes_map["sgf_" .. grey .. "."] = { features = features, params = params }
        count = count + 1
    end
else
    missing["GROUND.dark_grass"] = true
end

local gone = {}
for name in pairs(missing) do gone[#gone + 1] = name end
table.sort(gone)
if #gone > 0 then
    print("[SpringfieldMO] WorldGenOverride: the game has no biome " .. table.concat(gone, ", "))
end
