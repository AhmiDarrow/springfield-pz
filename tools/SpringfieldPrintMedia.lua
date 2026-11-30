-- Map pins for Springfield print. Reading a paper reveals a small patch,
-- the same way a vanilla flier reveals a shop. Rects are tight on purpose.
-- Coordinates are live tiles of the one-region metro map (tools/metro_region.json).
-- Pins outside the city canvas were carried to their real place by
-- tools/metro_remap.py (output/metro/remap_coords.json).

if SpringfieldPrintMedia and SpringfieldPrintMedia.wired then return end
SpringfieldPrintMedia = SpringfieldPrintMedia or {}
SpringfieldPrintMedia.wired = true

PrintMediaDefinitions = PrintMediaDefinitions or {}
PrintMediaDefinitions.MiscDetails = PrintMediaDefinitions.MiscDetails or {}

local function pin(id, spots)
    local entry = {}
    for i, spot in ipairs(spots) do
        entry["location" .. i] = { spot }
    end
    PrintMediaDefinitions.MiscDetails[id] = entry
end

local square = { x1 = 51690, y1 = 47488, x2 = 51780, y2 = 47578 }
local zoo = { x1 = 50244, y1 = 42431, x2 = 50324, y2 = 42511 }
local fair = { x1 = 50810, y1 = 42557, x2 = 50890, y2 = 42637 }
local caverns = { x1 = 45668, y1 = 38842, x2 = 45748, y2 = 38922 }
local sequiota = { x1 = 56670, y1 = 54269, x2 = 56750, y2 = 54349 }
local battlefield = { x1 = 41673, y1 = 59702, x2 = 41753, y2 = 59782 }
local creek = { x1 = 51680, y1 = 47400, x2 = 51800, y2 = 47490 }
local snawfus = { x1 = 42918, y1 = 54387, x2 = 43078, y2 = 54547 }  -- centred on the Snawfus site (SpringfieldLegends.lua 42998,54467)
local cheese = { x1 = 58024, y1 = 44292, x2 = 58104, y2 = 44372 }
local doling = { x1 = 51766, y1 = 43373, x2 = 51846, y2 = 43453 }
local commercial = { x1 = 51858, y1 = 45189, x2 = 51938, y2 = 45269 }
local campus = { x1 = 54991, y1 = 46287, x2 = 55071, y2 = 46367 }
local shrine = { x1 = 52227, y1 = 47463, x2 = 52307, y2 = 47543 }
-- Legend grounds (spawn sites in SpringfieldLegends.lua).
local albino = { x1 = 52819, y1 = 40431, x2 = 52899, y2 = 40511 }  -- Graft, the Albino Farm road
local blueman = { x1 = 41160, y1 = 59360, x2 = 41240, y2 = 59440 } -- Blue Man, hollows west of the battlefield

pin("sgf_fair", { fair })
pin("sgf_graft", { albino })
pin("sgf_caverns", { caverns })
pin("sgf_howler", { battlefield })
pin("sgf_creek", { creek })
pin("sgf_snawfus", { snawfus })
pin("sgf_cheese", { cheese })
pin("sgf_doling", { doling })
pin("sgf_route", { square, commercial })
pin("sgf_blue", { blueman, battlefield })
pin("sgf_sequiota", { sequiota })
pin("sgf_subject", { cheese })
pin("sgf_weekender", { square, zoo, fair, caverns, sequiota })
pin("sgf_tour", { caverns })
pin("sgf_battle", { battlefield })
pin("sgf_bears", { campus })
pin("sgf_shrine", { shrine })
pin("sgf_swim", { doling })
