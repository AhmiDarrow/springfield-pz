-- Springfield Legends: custom animal types for Howler, Snawfus and Gowrow.
-- B42.22 picks an animal's mesh from its animal type (AnimalDefinitions
-- bodyModel) and its skin from its breed (texture / textureMale ->
-- media/textures/Body/<name>.png). A boar or buck instance cannot carry a
-- different mesh, so we clone the vanilla boar and buck definitions into
-- Springfield types and point them at the bundled models.
-- Vanilla rigs and animation sets are reused (pig / buck).
if SpringfieldLegendAnimals and SpringfieldLegendAnimals.defined then return end
SpringfieldLegendAnimals = SpringfieldLegendAnimals or {}

SpringfieldLegendAnimals.HOWLER = "sgfhowler"
SpringfieldLegendAnimals.SNAWFUS = "sgfsnawfus"
SpringfieldLegendAnimals.GOWROW = "sgfgowrow"
SpringfieldLegendAnimals.HOWLER_BREED = "largeblack"
SpringfieldLegendAnimals.SNAWFUS_BREED = "whitetailed"
SpringfieldLegendAnimals.GOWROW_BREED = "largeblack"

local function shallow(t)
    local out = {}
    for k, v in pairs(t) do out[k] = v end
    return out
end

-- Take the farm animal out of a cloned definition: no grazing, no trough,
-- no hunger or thirst to go looking for food and water, no lying down, no
-- dung, no being lured with feed, and none of the vanilla animal's idle and
-- stress calls. What is left is walking, fleeing and attacking, which the
-- behaviour layer (LegendBehaviors.lua) drives.
local function notLivestock(def, breed)
    def.eatGrass = false
    def.eatTypeTrough = nil
    def.sitRandomly = false
    def.hungerMultiplier = 0
    def.thirstMultiplier = 0
    def.hungerBoost = 0
    def.thirstBoost = 0
    def.dungChancePerDay = 0
    def.luredPossibleItems = nil
    def.stressUnderRain = false
    def.stressAboveGround = false
    def.canBePet = false
    def.canBeAttached = false
    def.canBeDomesticated = false
    if breed.sounds then
        local sounds = shallow(breed.sounds)
        sounds.idle = nil
        sounds.stressed = nil
        sounds.petting = nil
        breed.sounds = sounds
    end
end

local function cloneType(base, newType, breedName, model, texture, tweak)
    local A = AnimalDefinitions
    local src = A.animals[base]
    if src == nil or src.breeds == nil or src.breeds[breedName] == nil then
        print("[SpringfieldLegends] cannot define " .. newType .. ": vanilla " .. base .. "/" .. breedName .. " missing")
        return false
    end
    local def = shallow(src)
    def.bodyModel = model
    def.modelscript = model
    def.mate = nil
    def.babyType = nil
    -- One adult stage named after the type, so AnimalData.initStage finds it
    -- and the animal never grows into a vanilla type.
    local stageAge = 360
    if src.stages and src.stages[base] and src.stages[base].ageToGrow then
        stageAge = src.stages[base].ageToGrow
    end
    def.stages = {}
    def.stages[newType] = { ageToGrow = stageAge }
    local breed = shallow(src.breeds[breedName])
    breed.texture = texture
    breed.textureMale = texture
    breed.textureBaby = nil
    def.breeds = {}
    def.breeds[breedName] = breed
    notLivestock(def, breed)
    if tweak then tweak(def, src) end
    A.animals[newType] = def

    -- Butchering parts are keyed type..breed; share the vanilla table.
    if AnimalPartsDefinitions and AnimalPartsDefinitions.animals then
        local parts = AnimalPartsDefinitions.animals[base .. breedName]
        if parts then AnimalPartsDefinitions.animals[newType .. breedName] = parts end
    end
    -- Avatar framing for the animal info / butcher UI.
    if AnimalAvatarDefinition and AnimalAvatarDefinition[base] then
        AnimalAvatarDefinition[newType] = AnimalAvatarDefinition[base]
    end
    return true
end

local function define()
    if SpringfieldLegendAnimals.defined then return true end
    if AnimalDefinitions == nil or AnimalDefinitions.animals == nil then return false end
    if AnimalDefinitions.animals.boar == nil or AnimalDefinitions.animals.buck == nil then return false end

    local okH = cloneType("boar", SpringfieldLegendAnimals.HOWLER, SpringfieldLegendAnimals.HOWLER_BREED,
        "SpringfieldLegends.Howler", "Howler", function(def, src)
            -- Ozarks night predator: does not flee, fights back, hard to kill.
            def.wild = true
            def.alwaysFleeHumans = false
            def.attackBack = true
            def.canBeAlerted = true
            def.canBePet = false
            def.canBeAttached = false
            def.canBeDomesticated = false
            def.knockdownAttack = true
            def.canDoLaceration = true
            def.attackDist = 2
            def.baseDmg = 1.5          -- against other animals; people: LegendBehaviors
            def.dontAttackOtherMale = true
            def.spottingDist = 18
            def.healthLossMultiplier = (src.healthLossMultiplier or 0.05) * 0.3
            def.minWeight = 250
            def.maxWeight = 450
            def.idleSoundVolume = 40
            def.idleSoundRadius = 60
        end)
    local okS = cloneType("buck", SpringfieldLegendAnimals.SNAWFUS, SpringfieldLegendAnimals.SNAWFUS_BREED,
        "SpringfieldLegends.Snawfus", "Snawfus", function(def, src)
            -- Harmless white deer: always runs from people.
            def.wild = true
            def.alwaysFleeHumans = true
            def.attackBack = false
            def.canBeDomesticated = false
            def.spottingDist = 20
            def.healthLossMultiplier = (src.healthLossMultiplier or 0.05) * 0.6
        end)
    local okG = cloneType("boar", SpringfieldLegendAnimals.GOWROW, SpringfieldLegendAnimals.GOWROW_BREED,
        "SpringfieldLegends.GowrowAnimal", "Gowrow", function(def, src)
            def.wild = true
            def.alwaysFleeHumans = false
            def.attackBack = true
            def.canBePicked = false
            def.canClimbStairs = false
            def.canDoLaceration = true
            def.dontAttackOtherMale = true
            def.spottingDist = 18
            def.attackDist = 1
            def.baseDmg = 1.8
            def.knockdownAttack = true
            def.healthLossMultiplier = (src.healthLossMultiplier or 0.05) * 0.6
        end)
    SpringfieldLegendAnimals.defined = okH and okS and okG
    print("[SpringfieldLegends] animal types: " .. SpringfieldLegendAnimals.HOWLER .. "=" .. tostring(okH)
        .. " " .. SpringfieldLegendAnimals.SNAWFUS .. "=" .. tostring(okS)
        .. " " .. SpringfieldLegendAnimals.GOWROW .. "=" .. tostring(okG))
    return SpringfieldLegendAnimals.defined
end
SpringfieldLegendAnimals.define = define

-- Vanilla Definitions/animal/*.lua sort before this folder, so the boar and
-- buck tables normally exist already. If not, retry at boot; the game
-- builds its Java animal table lazily on first use, after boot.
if not define() then
    Events.OnGameBoot.Add(define)
end

-- True once the game's Java side knows the type (it may not if another
-- mod forced the animal table to build before our file ran).
function SpringfieldLegendAnimals.available(animalType)
    local ok, def = pcall(AnimalDefinitions.getDef, animalType)
    return ok and def ~= nil
end
