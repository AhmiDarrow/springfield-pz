-- Paper maps found in Springfield loot. Each one crops this world's own
-- map: the whole metro region, the city, or one town. Kentucky sheets are not
-- used. The Map id on the item is the LootMaps.Init name (item ids in
-- tools/scripts/SpringfieldMaps.txt, loot list in SpringfieldPapers.lua).
-- Bounds are live tiles, inclusive, from tools/metro_region.json: region_world,
-- city_world_box, and each town's world_box. Battlefield is part of the city.

require "ISUI/Maps/ISMapDefinitions"

if SpringfieldLootMaps and SpringfieldLootMaps.wired then return end
SpringfieldLootMaps = SpringfieldLootMaps or {}
SpringfieldLootMaps.wired = true

LootMaps = LootMaps or {}
LootMaps.Init = LootMaps.Init or {}

local DIR = "media/maps/Springfield, Missouri"

local function crop(mapUI, x1, y1, x2, y2)
    local mapAPI = mapUI.javaObject:getAPIv1()
    MapUtils.initDirectoryMapData(mapUI, DIR)
    -- Style V1 draws roads and buildings. V3 also asks for forest.pyramid.zip,
    -- which this map does not ship.
    MapUtils.initDefaultStyleV1(mapUI)
    pcall(function()
        MapUtils.initDirectoryStreetData(mapUI, DIR)
        MapUtils.initDefaultTextLayersV3(mapUI)
        MapUtils.initDirectoryAnnotations(mapUI, DIR)
    end)
    mapAPI:setBoundsInSquares(x1, y1, x2, y2)
    MapUtils.overlayPaper(mapUI)
end

-- The whole region: Springfield and the towns around it.
LootMaps.Init.SgfMapMetro = function(mapUI)
    crop(mapUI, 31232, 33536, 77567, 72703)
end

-- The city canvas: lots from cell 160,156, 21000 tiles. Battlefield is on it.
LootMaps.Init.SgfMapSpringfield = function(mapUI)
    crop(mapUI, 40960, 39936, 61959, 60935)
end

-- Nixa: its world_box.
LootMaps.Init.SgfMapNixa = function(mapUI)
    crop(mapUI, 48258, 61918, 55268, 69952)
end

-- Ozark: its world_box.
LootMaps.Init.SgfMapOzark = function(mapUI)
    crop(mapUI, 55296, 61184, 62412, 70656)
end

-- Republic: its world_box.
LootMaps.Init.SgfMapRepublic = function(mapUI)
    crop(mapUI, 33230, 48858, 40959, 61552)
end

-- Willard: its world_box.
LootMaps.Init.SgfMapWillard = function(mapUI)
    crop(mapUI, 36750, 35050, 40959, 44012)
end

-- Strafford: its world_box.
LootMaps.Init.SgfMapStrafford = function(mapUI)
    crop(mapUI, 62442, 37954, 72120, 42584)
end

-- Rogersville: its world_box.
LootMaps.Init.SgfMapRogersville = function(mapUI)
    crop(mapUI, 64078, 52182, 76628, 60504)
end

-- Fantastic Caverns: its world_box.
LootMaps.Init.SgfMapCaverns = function(mapUI)
    crop(mapUI, 44983, 38238, 46396, 39489)
end
