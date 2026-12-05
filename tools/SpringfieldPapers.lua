-- Springfield print, July 1993. The daily was the News-Leader.
-- On a Springfield-only world, Kentucky newspapers, flyers, and brochures
-- are the same loot roll with a local issue instead. Kentucky town maps
-- become a map of the Springfield area, the city, or one of the towns. The blank
-- Base.Map is left alone. Weights are not raised. Kentucky and Real USA
-- keep their own paper when this map is not the only one loaded.

if SpringfieldPapers and SpringfieldPapers.wired then return end
SpringfieldPapers = SpringfieldPapers or {}
SpringfieldPapers.wired = true

-- The player's language when the Translate files have the key, else the English here.
local function tr(key, fallback)
    local text = getTextOrNull and getTextOrNull(key)
    if text and text ~= "" and text ~= key then return text end
    return fallback
end

local function issue(id, key, name)
    return {
        id = id,
        name = name,
        titleKey = "Print_Media_Sgf" .. key .. "_title",
        infoKey = "Print_Media_Sgf" .. key .. "_info",
        textKey = "Print_Text_Sgf" .. key .. "_info",
    }
end

local PAPERS = {
    issue("sgf_fair", "News_Fair", "Springfield News-Leader - July 6, 1993"),
    issue("sgf_graft", "News_Graft", "Springfield News-Leader - July 7, 1993"),
    issue("sgf_caverns", "News_Caverns", "Springfield News-Leader - July 8, 1993"),
    issue("sgf_howler", "News_Howler", "Springfield News-Leader - July 9, 1993"),
    issue("sgf_creek", "News_Creek", "Springfield News-Leader - July 10, 1993"),
    issue("sgf_snawfus", "News_Snawfus", "Springfield News-Leader - July 11, 1993"),
    issue("sgf_cheese", "News_Cheese", "Springfield News-Leader - July 12, 1993"),
    issue("sgf_doling", "News_Doling", "Springfield News-Leader - July 13, 1993"),
    issue("sgf_route", "News_Route", "Springfield News-Leader - July 14, 1993"),
    issue("sgf_blue", "News_Blue", "Springfield News-Leader - July 15, 1993"),
    issue("sgf_sequiota", "News_Sequiota", "Springfield News-Leader - July 16, 1993"),
    issue("sgf_subject", "News_Subject", "Springfield News-Leader - July 17, 1993"),
}

local FLIERS = {
    issue("sgf_weekender", "Flier_Weekender", "Flier: Greene County weekender"),
    issue("sgf_tour", "Flier_Tour", "Flier: Fantastic Caverns tour"),
    issue("sgf_battle", "Flier_Battle", "Flier: Wilson's Creek"),
    issue("sgf_bears", "Flier_Bears", "Flier: SMSU Bears"),
    issue("sgf_shrine", "Flier_Shrine", "Flier: Shrine Mosque"),
    issue("sgf_swim", "Flier_Swim", "Flier: Doling Park"),
}

-- One Kentucky town-map roll becomes one of these. The Map id matches
-- LootMaps.Init in SpringfieldLootMaps.lua.
local MAPS = {
    { full = "SpringfieldMO.SgfMapSpringfield", name = "Map: Springfield", key = "IGUI_SGF_Map_Springfield" },
    { full = "SpringfieldMO.SgfMapMetro", name = "Map: Springfield Area", key = "IGUI_SGF_Map_Metro" },
    { full = "SpringfieldMO.SgfMapNixa", name = "Map: Nixa", key = "IGUI_SGF_Map_Nixa" },
    { full = "SpringfieldMO.SgfMapOzark", name = "Map: Ozark", key = "IGUI_SGF_Map_Ozark" },
    { full = "SpringfieldMO.SgfMapWillard", name = "Map: Willard", key = "IGUI_SGF_Map_Willard" },
    { full = "SpringfieldMO.SgfMapRepublic", name = "Map: Republic", key = "IGUI_SGF_Map_Republic" },
    { full = "SpringfieldMO.SgfMapStrafford", name = "Map: Strafford", key = "IGUI_SGF_Map_Strafford" },
    { full = "SpringfieldMO.SgfMapRogersville", name = "Map: Rogersville", key = "IGUI_SGF_Map_Rogersville" },
    { full = "SpringfieldMO.SgfMapCaverns", name = "Map: Fantastic Caverns", key = "IGUI_SGF_Map_Caverns" },
}

local SWAP = {
    ["Base.Newspaper"] = "paper",
    ["Base.Newspaper_Recent"] = "paper",
    ["Base.Newspaper_New"] = "paper",
    ["Base.Newspaper_Dispatch_New"] = "paper",
    ["Base.Newspaper_Herald_New"] = "paper",
    ["Base.Newspaper_Knews_New"] = "paper",
    ["Base.Newspaper_Times_New"] = "paper",
    ["Base.Flier"] = "flier",
    ["Base.Flier_Nolans"] = "flier",
    ["Base.Brochure"] = "flier",
    ["Base.BusinessCard_Nolans"] = "flier",
    ["Base.LouisvilleMap1"] = "map",
    ["Base.LouisvilleMap2"] = "map",
    ["Base.LouisvilleMap3"] = "map",
    ["Base.LouisvilleMap4"] = "map",
    ["Base.LouisvilleMap5"] = "map",
    ["Base.LouisvilleMap6"] = "map",
    ["Base.LouisvilleMap7"] = "map",
    ["Base.LouisvilleMap8"] = "map",
    ["Base.LouisvilleMap9"] = "map",
    ["Base.MarchRidgeMap"] = "map",
    ["Base.MuldraughMap"] = "map",
    ["Base.RiversideMap"] = "map",
    ["Base.RosewoodMap"] = "map",
    ["Base.WestpointMap"] = "map",
}

local function springfieldOnly()
    if getLotDirectories == nil then return false end
    local dirs = getLotDirectories()
    if dirs == nil or dirs:size() ~= 1 then return false end
    return dirs:get(0) == "Springfield, Missouri"
end

local function pick(list)
    return list[ZombRand(#list) + 1]
end

local function retitle(name)
    local new = name
    new = new:gsub("Kentucky Farmer", "Ozarks Farmer")
    new = new:gsub("Kentucky Fishing", "Ozarks Fishing")
    new = new:gsub("Kentucky Geology", "Ozarks Geology")
    new = new:gsub("Mammals of Kentucky", "Mammals of the Ozarks")
    new = new:gsub("Kentucky AV", "Ozarks AV")
    new = new:gsub("Nature Census %- Kentucky", "Nature Census - the Ozarks")
    new = new:gsub("Kentucky", "Missouri")
    new = new:gsub("Louisville", "Springfield")
    new = new:gsub("Muldraugh", "Springfield")
    new = new:gsub("March Ridge", "Nixa")
    new = new:gsub("West Point", "Republic")
    new = new:gsub("Rosewood", "Ozark")
    new = new:gsub("Riverside", "Strafford")
    new = new:gsub("Knox", "Greene")
    return new
end

local function stamp(item, picked)
    local md = item:getModData()
    md.sgfPaper = true
    md.literatureTitle = picked.titleKey
    md.printMedia = {
        id = picked.id,
        title = picked.titleKey,
        info = picked.infoKey,
        text = picked.textKey,
    }
    item:setName(tr(picked.titleKey, picked.name))
    item:setCustomName(true)
end

local function localName(item)
    if item.getDisplayName then
        local named = item:getDisplayName()
        if named and named ~= "" then return named end
    end
    return item:getName()
end

local busy = false

-- Runs under pcall from onFill, so an error cannot leave busy stuck.
local function fill(roomName, containerType, container)
    local items = container:getItems()
    local keep = {}
    local maps = {}
    for i = 0, items:size() - 1 do
        local item = items:get(i)
        local kind = SWAP[item:getFullType()]
        if kind == "map" then
            maps[#maps + 1] = item
        else
            keep[#keep + 1] = { item = item, kind = kind }
        end
    end
    for _, row in ipairs(keep) do
        local item = row.item
        if row.kind == "paper" then
            stamp(item, pick(PAPERS))
        elseif row.kind == "flier" then
            stamp(item, pick(FLIERS))
        elseif not item:getModData().sgfPaper then
            local cat = item.getCategory and item:getCategory() or ""
            if cat == "Literature" or cat == "Junk" then
                local name = localName(item)
                if name then
                    local renamed = retitle(name)
                    if renamed ~= name then
                        item:setName(renamed)
                        item:setCustomName(true)
                        item:getModData().sgfPaper = true
                    end
                end
            end
        end
    end
    for _, item in ipairs(maps) do
        local picked = pick(MAPS)
        local sheet = container:AddItem(picked.full)
        if sheet then
            container:Remove(item)
            local md = sheet:getModData()
            md.sgfPaper = true
            sheet:setName(tr(picked.key, picked.name))
            sheet:setCustomName(true)
        end
    end
end

local function onFill(roomName, containerType, container)
    if container == nil or not instanceof(container, "ItemContainer") then return end  -- B42 also fires this with a loot-table picker
    if busy or not springfieldOnly() or not container then return end
    busy = true
    local ok, err = pcall(fill, roomName, containerType, container)
    busy = false
    if not ok then
        print("[SpringfieldMO] SpringfieldPapers fill failed: " .. tostring(err))
    end
end

Events.OnFillContainer.Add(onFill)
