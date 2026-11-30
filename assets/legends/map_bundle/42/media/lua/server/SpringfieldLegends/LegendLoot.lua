-- Springfield Legends: what each Legend leaves behind.
-- The six zombie Legends carry their loot on the corpse. Howler and Snawfus
-- are animals: their signature pieces fall beside the carcass, and the
-- carcass still butchers into meat like the boar or deer it is built on.
-- "sure" always drops. "extra" entries are { item, chance in 100 }.
-- Items and recipes: media/scripts/sgf_legend_loot.txt.
if isClient() then return end
if SpringfieldLegendLoot and SpringfieldLegendLoot.wired then return end
SpringfieldLegendLoot = SpringfieldLegendLoot or {}
local L = SpringfieldLegendLoot
L.wired = true

local TAG = "[SpringfieldLegends] "

L.DROPS = {
    Subject = {
        sure = { "Base.SGF_Wristband", "Base.SGF_LabReport" },
        extra = { { "Base.Pills", 50 }, { "Base.PillsBeta", 30 }, { "Base.PillsAntiDep", 30 }, { "Base.Antibiotics", 15 } },
    },
    Graft = {
        sure = { "Base.SGF_SurgicalKit" },
        extra = { { "Base.Bandage", 60 }, { "Base.AlcoholWipes", 50 }, { "Base.Disinfectant", 25 } },
    },
    ["The Kept"] = {
        sure = { "Base.SGF_KeptHide_Raw", "Base.SGF_Shackle" },
        extra = { { "Base.LargeAnimalBone", 80 }, { "Base.AnimalBone", 80 }, { "Base.AnimalBone", 50 } },
    },
    ["Blue Man"] = {
        sure = { "Base.SGF_Club" },
        extra = { { "Base.BeefJerky", 70 }, { "Base.BeefJerky", 40 }, { "Base.Ginseng", 50 }, { "Base.Plantain", 50 },
                  { "Base.CommonMallow", 40 }, { "Base.AnimalSinew", 50 } },
    },
    Ratman = {
        sure = { "Base.SGF_HoardPouch" },
        extra = { { "Base.Battery", 40 }, { "Base.Lighter", 30 }, { "Base.Key1", 40 }, { "Base.Screwdriver", 15 } },
    },
    Gowrow = {
        sure = { "Base.SGF_GowrowHide_Raw", "Base.SGF_GowrowClaws", "Base.SGF_GowrowJaw" },
        extra = { { "Base.AnimalBone", 70 }, { "Base.AnimalSinew", 50 } },
    },
    Howler = {
        sure = { "Base.SGF_HowlerPelt_Raw", "Base.SGF_HowlerHorns" },
        extra = { { "Base.Lard", 80 }, { "Base.LargeAnimalBone", 70 } },
    },
    Snawfus = {
        sure = { "Base.SGF_SnawfusHide_Raw", "Base.SGF_SnawfusAntlers", "Base.SGF_DogwoodBlossoms", "Base.SGF_DogwoodBlossoms" },
        extra = { { "Base.SGF_DogwoodBlossoms", 50 } },
    },
}

-- What Graft's surgical roll holds when it drops.
L.KIT = { "Base.Scalpel", "Base.SutureNeedle", "Base.SutureNeedle", "Base.SutureNeedleHolder", "Base.Tweezers",
          "Base.Bandage", "Base.Bandage", "Base.AlcoholWipes" }

-- One of these comes out of a Ratman's hoard pouch (see the client menu).
L.HOARD = { "Base.Ring_Left_RingFinger_Gold", "Base.Necklace_Gold", "Base.Earring_LoopLrg_Gold",
            "Base.WristWatch_Left_DigitalBlack", "Base.Money", "Base.Money", "Base.Key1", "Base.Battery",
            "Base.Lighter", "Base.CombinationPadlock", "Base.Screwdriver" }

local warned = {}
local function warnOnce(key, msg)
    if warned[key] then return end
    warned[key] = true
    print(TAG .. msg)
end

local function roll(title)
    local def = L.DROPS[title]
    if def == nil then return {} end
    local out = {}
    for _, item in ipairs(def.sure) do out[#out + 1] = item end
    for _, pair in ipairs(def.extra) do
        if ZombRand(100) < pair[2] then out[#out + 1] = pair[1] end
    end
    return out
end

local function fillKit(item)
    if item == nil or item:getFullType() ~= "Base.SGF_SurgicalKit" then return end
    local ok, err = pcall(function()
        local box = item:getItemContainer()
        if box and box:getItems():size() == 0 then
            for _, t in ipairs(L.KIT) do box:AddItem(t) end
        end
    end)
    if not ok then warnOnce("kit", "could not fill the surgical roll: " .. tostring(err)) end
end

-- The Subject's lab report reads as print media, like a vanilla flier:
-- Inspect opens Print_Media_SgfLabReport_info (tools/make_springfield_papers.py).
L.LAB_REPORT = {
    id = "sgf_labreport",
    title = "Print_Media_SgfLabReport_title",
    info = "Print_Media_SgfLabReport_info",
    text = "Print_Text_SgfLabReport_info",
}

local function stampPaper(item)
    if item == nil or item:getFullType() ~= "Base.SGF_LabReport" then return end
    local ok, err = pcall(function()
        local md = item:getModData()
        md.literatureTitle = L.LAB_REPORT.title
        md.printMedia = { id = L.LAB_REPORT.id, title = L.LAB_REPORT.title,
                          info = L.LAB_REPORT.info, text = L.LAB_REPORT.text }
    end)
    if not ok then warnOnce("paper", "could not stamp the lab report: " .. tostring(err)) end
end

local function finish(item)
    fillKit(item)
    stampPaper(item)
end

-- Zombie Legends: onto the corpse's inventory.
Events.OnZombieDead.Add(function(zed)
    local ok, err = pcall(function()
        if zed == nil or not zed:hasModData() then return end
        local md = zed:getModData()
        local title = md.sgfLegend
        if title == nil or md.sgfLootDone or L.DROPS[title] == nil then return end
        md.sgfLootDone = true
        local inv = zed:getInventory()
        for _, t in ipairs(roll(title)) do finish(inv:AddItem(t)) end
    end)
    if not ok then warnOnce("zloot", "Legend loot failed: " .. tostring(err)) end
end)

-- Animal Legends: on the ground beside the carcass. Called from
-- LegendBehaviors when a tracked Howler or Snawfus dies.
function L.dropBeside(animal, title)
    local ok, err = pcall(function()
        local md = animal:getModData()
        if md.sgfLootDone or L.DROPS[title] == nil then return end
        md.sgfLootDone = true
        local sq = animal:getCurrentSquare() or getCell():getGridSquare(math.floor(animal:getX()), math.floor(animal:getY()), math.floor(animal:getZ()))
        if sq == nil then return end
        for _, t in ipairs(roll(title)) do
            sq:AddWorldInventoryItem(t, ZombRandFloat(0.2, 0.8), ZombRandFloat(0.2, 0.8), 0)
        end
    end)
    if not ok then warnOnce("aloot", "animal Legend loot failed: " .. tostring(err)) end
end

print(TAG .. "LegendLoot ready")
