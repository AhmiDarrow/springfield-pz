-- Springfield Legends: lore behaviour layer.
-- Drives the zombies marked modData.sgfLegend and the three Legend
-- animal types. Server side (also runs in single player). It only
-- touches Legends, only near players, and runs a few times a second.
-- Lineup Legends that are frozen (Ctrl+Shift+U) are left alone.
if isClient() then return end
if SpringfieldLegendBehaviors and SpringfieldLegendBehaviors.wired then return end
SpringfieldLegendBehaviors = SpringfieldLegendBehaviors or {}
local B = SpringfieldLegendBehaviors
B.wired = true

local TAG = "[SpringfieldLegends] "
local STEP_TICKS = 15      -- behaviour step (about 4 per second)
local SCAN_TICKS = 120     -- re-scan zombie / animal lists
local ACTIVE_DIST = 60     -- tiles; farther Legends are not processed

-- Health pools. For the zombie Legends this is the game's zombie
-- health float (a street zombie is about 1.5 to 2), set once per zombie.
-- For the animal Legends it is how many times tougher than the boar or buck
-- they are built on: damage they take is divided by it.
B.HEALTH = {
    Ratman = 0.5, Subject = 0.9, Graft = 2.0, Gowrow = 2.5,
    ["Blue Man"] = 3.5, ["The Kept"] = 6.0,
    Howler = 4.0, Snawfus = 0.6,
}

-- What a landed attack does on top of the game's own bite or scratch:
-- points of the player's general health (out of 100) and the chance in 100
-- of being knocked off your feet.
B.DAMAGE = {
    Ratman = { 3, 0 }, Subject = { 5, 0 }, Graft = { 8, 15 },
    ["Blue Man"] = { 14, 45 }, ["The Kept"] = { 20, 70 },
    Howler = { 18, 60 }, Snawfus = { 0, 0 },
}

local warned = {}
local function warnOnce(key, msg)
    if warned[key] then return end
    warned[key] = true
    print(TAG .. msg)
end

local zeds = {}     -- zombie -> state table
local animals = {}  -- animal -> state table
local tick = 0

local function now() return getTimestampMs() end

local function players()
    local list = {}
    if isServer() then
        local online = getOnlinePlayers()
        if online then
            for i = 0, online:size() - 1 do list[#list + 1] = online:get(i) end
        end
    else
        for i = 0, getNumActivePlayers() - 1 do
            local p = getSpecificPlayer(i)
            if p then list[#list + 1] = p end
        end
    end
    return list
end

local function nearestPlayer(obj, maxDist, plist)
    local best, bestD = nil, maxDist
    local x, y, z = obj:getX(), obj:getY(), obj:getZ()
    for _, p in ipairs(plist) do
        if not p:isDead() and math.abs(p:getZ() - z) < 1 then
            local dx, dy = p:getX() - x, p:getY() - y
            local d = math.sqrt(dx * dx + dy * dy)
            if d < bestD then best, bestD = p, d end
        end
    end
    return best, bestD
end

local function night()
    local h = getGameTime():getHour()
    return h >= 21 or h < 5
end

local function lineupFrozen(md)
    if md == nil or md.sgfLineup ~= true then return false end
    return ModData.getOrCreate("SgfLineup").unfrozen ~= true
end

-- A player in god mode (an admin's own, or a bus rider's protection) is left alone.
local function isGod(p)
    return p:isGodMod()
end

-- ---------- zombie levers ----------
local function toIdle(zed)
    zed:changeState(ZombieIdleState.instance())
end

local function holdStill(zed)
    if zed:isUseless() and zed:getTarget() == nil then return end
    zed:setUseless(true)
    zed:setTarget(nil)
    -- drop any walk in progress; logged once if the state class is not reachable
    local ok, err = pcall(toIdle, zed)
    if not ok then warnOnce("idle", "could not force idle state: " .. tostring(err)) end
end

local function release(zed)
    if zed:isUseless() then zed:setUseless(false) end
end

local function hunt(zed, p)
    release(zed)
    zed:setTarget(p)
    zed:pathToCharacter(p)
end

-- Re-path at most every 3 s so the chase does not stutter.
local function huntEvery(zed, s, p, t)
    if zed:getTarget() ~= p or zed:isUseless() or t - (s.huntAt or 0) > 3000 then
        s.huntAt = t
        hunt(zed, p)
    end
end

local function setSpeed(zed, kind)
    local st = zed:getSpeedType()
    if kind == "sprint" and st ~= 1 then zed:doSprinter()
    elseif kind == "slow" and st ~= 3 then zed:doShambler()
    elseif kind == "fast" and st ~= 2 then zed:doFastShambler() end
end

local function fleeFrom(zed, p, dist)
    local dx, dy = zed:getX() - p:getX(), zed:getY() - p:getY()
    local len = math.sqrt(dx * dx + dy * dy)
    if len < 0.1 then dx, dy, len = 1, 0, 1 end
    zed:setUseless(true)
    zed:setTarget(nil)
    zed:pathToLocation(math.floor(zed:getX() + dx / len * dist), math.floor(zed:getY() + dy / len * dist), math.floor(zed:getZ()))
end

-- Player looks toward obj (within ~60 degrees).
local function watching(p, obj)
    if not p:CanSee(obj) then return false end
    local f = p:getForwardDirection()
    local dx, dy = obj:getX() - p:getX(), obj:getY() - p:getY()
    local len = math.sqrt(dx * dx + dy * dy)
    if len < 0.01 then return true end
    return (f:getX() * dx + f:getY() * dy) / len > 0.5
end

-- Extra blow on a landed attack, once per attack.
local function heavyHit(zed, s, extra, fallChance)
    if zed:isAttacking() then
        if not s.hitDone and zed:getVariableBoolean("AttackDidDamage") then
            s.hitDone = true
            local t = zed:getTarget()
            if t and instanceof(t, "IsoPlayer") and not isGod(t) then
                t:getBodyDamage():ReduceGeneralHealth(extra)
                if ZombRand(100) < fallChance then
                    t:clearVariable("BumpFallType")
                    t:setBumpType("stagger")
                    t:setBumpDone(false)
                    t:setBumpFall(true)
                    t:setBumpFallType("pushedFront")
                end
            end
        end
    else
        s.hitDone = false
    end
end

local function sound(obj, name, radius, volume)
    obj:playSound(name)
    if radius and radius > 0 then
        addSound(obj, math.floor(obj:getX()), math.floor(obj:getY()), math.floor(obj:getZ()), radius, volume or radius)
    end
end

-- ---------- per-Legend zombie behaviour ----------
local Z = {}

-- Subject: the caged thing. Fast and frail, it only moves while unseen.
Z.Subject = function(zed, s, p, d, t)
    setSpeed(zed, "sprint")
    if p == nil or d > 30 then release(zed); return end
    if d > 1.6 and watching(p, zed) then
        holdStill(zed)
    else
        huntEvery(zed, s, p, t)
    end
end

-- Graft: stitched lab body. Slow, keeps knitting back together, and drops
-- to a crawl instead of going down when badly hurt.
Z.Graft = function(zed, s, p, d, t)
    setSpeed(zed, "slow")
    local hp, max = zed:getHealth(), s.maxHp
    if hp < (s.lastHp or hp) then s.hurtAt = t end
    s.lastHp = hp
    if hp < max and t - (s.hurtAt or 0) > 10000 and t - (s.healAt or 0) > 2000 then
        s.healAt = t
        zed:setHealth(math.min(max, hp + max * 0.03))
        s.lastHp = zed:getHealth()
    end
    if hp < max * 0.4 and not zed:isCrawling() and not s.dropped then
        s.dropped = true
        zed:toggleCrawling()
    end
end

-- The Kept: something big that was kept in a cage. Slow, very tough,
-- each landed blow can knock you flat; badly hurt it rages and runs.
Z["The Kept"] = function(zed, s, p, d, t)
    local md = zed:getModData()
    if s.rageUntil and t < s.rageUntil then
        setSpeed(zed, "sprint")
        if p then huntEvery(zed, s, p, t) end
        if md.sgfAnim ~= "TheKeptRage" then
            md.sgfAnim = "TheKeptRage"
            zed:setVariable("sgfLegend", "TheKeptRage")
        end
    else
        if md.sgfAnim ~= nil then
            md.sgfAnim = nil
            zed:setVariable("sgfLegend", "TheKept")
        end
        setSpeed(zed, "slow")
        if not s.raged and zed:getHealth() < s.maxHp * 0.5 then
            s.raged = true
            s.rageUntil = t + 20000
            sound(zed, "MetaScream", 40, 40)
            if p then hunt(zed, p) end
        end
    end
end

-- Blue Man: the Spring Valley wild man. Tough, hits hard with his club,
-- and will not chase far from his ground.
Z["Blue Man"] = function(zed, s, p, d, t)
    setSpeed(zed, "fast")
    local md = zed:getModData()
    if md.sgfHomeX == nil then md.sgfHomeX, md.sgfHomeY = math.floor(zed:getX()), math.floor(zed:getY()) end
    local hx, hy = zed:getX() - md.sgfHomeX, zed:getY() - md.sgfHomeY
    local fromHome = math.sqrt(hx * hx + hy * hy)
    if fromHome > 35 and not s.goingHome then
        s.goingHome = true
        s.homePathAt = t - 5001
    end
    if s.goingHome then
        if fromHome < 6 then s.goingHome = false; release(zed)
        elseif t - (s.homePathAt or 0) > 5000 then
            s.homePathAt = t
            zed:setUseless(true)
            zed:setTarget(nil)
            zed:pathToLocation(md.sgfHomeX, md.sgfHomeY, math.floor(zed:getZ()))
        end
    end
end

-- Ratman: drain creatures that come in a pack. Hurt one and the rest come
-- for you; a badly hurt one bolts and comes back later.
Z.Ratman = function(zed, s, p, d, t)
    setSpeed(zed, "fast")
    local hp = zed:getHealth()
    if hp < (s.lastHp or hp) and p then
        -- call the pack
        for other, ostate in pairs(zeds) do
            if other ~= zed and ostate.title == "Ratman" and not ostate.fleeUntil
                and not other:isDead() and math.floor(other:getZ()) == math.floor(zed:getZ())
                and not lineupFrozen(other:getModData()) and other:DistTo(zed) < 12 then
                hunt(other, p)
            end
        end
        if hp < s.maxHp * 0.5 and not s.fled then
            s.fled = true
            s.fleeUntil = t + 9000
            sound(zed, "AnimalVoiceRatStressed", 0)
            fleeFrom(zed, p, 14)
        end
    end
    s.lastHp = hp
    if s.fleeUntil and t >= s.fleeUntil then
        s.fleeUntil = nil
        release(zed)
    end
end

local function nearWater(animal)
    local cell = getCell()
    local x, y, z = math.floor(animal:getX()), math.floor(animal:getY()), math.floor(animal:getZ())
    for dx = -8, 8, 2 do
        for dy = -8, 8, 2 do
            local sq = cell:getGridSquare(x + dx, y + dy, z)
            if sq and sq:isWaterSquare() then return true end
        end
    end
    return false
end
-- ---------- per-Legend animal behaviour ----------
local A = {}

-- Health pool: undo part of (or add to) whatever health the animal lost
-- since the last step, so it has B.HEALTH times a boar's or buck's staying
-- power. Also cancels the wild-animal rule that one wound makes it run off
-- and drop dead on a timer: a Legend dies when its pool is gone.
local function animalPool(animal, s)
    local beh = animal:getBehavior()
    if beh:isWildAndHurt() then beh:setWildAndHurt(false) end
    local hp = animal:getHealth()
    local mult = B.HEALTH[s.title]
    s.hurt = s.lastHp ~= nil and hp < s.lastHp
    if mult and s.hurt and hp > 0 then
        hp = s.lastHp - (s.lastHp - hp) / mult
        animal:setHealth(hp)
    end
    s.lastHp = hp
end

-- A landed animal attack, once per attack: same extra blow as the zombies.
local function animalHit(animal, s)
    local dmg = B.DAMAGE[s.title]
    if dmg == nil or dmg[1] <= 0 then return end
    local p = s.chargeTarget
    if animal:isAnimalAttacking() then
        if not s.hitDone and p and not p:isDead() and math.floor(p:getZ()) == math.floor(animal:getZ())
            and animal:DistTo(p) < 2.6 and animal:CanSee(p) then
            s.hitDone = true
            if not isGod(p) then
                p:getBodyDamage():ReduceGeneralHealth(dmg[1])
                if ZombRand(100) < dmg[2] then
                    p:clearVariable("BumpFallType")
                    p:setBumpType("stagger")
                    p:setBumpDone(false)
                    p:setBumpFall(true)
                    p:setBumpFallType("pushedFront")
                end
            end
        end
    else
        s.hitDone = false
    end
end

-- Howler: bear-sized bear-cat of the Ozark night. Shy by day; at night it
-- howls, then charges the nearest person.
A.Howler = function(animal, s, p, d, t)
    local beh = animal:getBehavior()
    -- Lineup Howlers act as if it is night so their charge can be inspected.
    if not night() and animal:getModData().sgfLineup ~= true then
        s.stage = nil
        if p and d < 12 and t - (s.fleeAt or 0) > 5000 then
            s.fleeAt = t
            beh:forceFleeFromChr(p)
        end
        return
    end
    if p == nil or d > 35 or not animal:CanSee(p) then
        s.stage = nil
        return
    end
    if s.stage == nil or s.target ~= p then
        s.target = p
        s.stage = "howl"
        s.at = t
        sound(animal, "MetaWolfHowl", 25, 25)
    elseif s.stage == "howl" and t - s.at > 3000 then
        s.stage = "hunt"
        s.at = 0
    end
    if s.stage == "hunt" and t - s.at > 5000 then
        s.at = t
        beh:goAttack(p)
        s.chargeTarget = p
    end
end

-- Gowrow charges anyone it can see within its territory. Water and caves
-- extend its range, and it keeps chasing for a while after losing sight.
A.Gowrow = function(animal, s, p, d, t)
    if s.waterAt == nil or t - s.waterAt > 30000 then
        s.waterAt = t
        s.water = animal:getZ() < 0 or nearWater(animal)
    end
    local reach = s.water and 24 or 18
    local beh = animal:getBehavior()
    local hunting = s.huntUntil and t < s.huntUntil
    if p and not p:getVehicle() and animal:CanSee(p) and (d <= reach or s.hurt or (hunting and d <= 28)) then
        s.huntUntil = t + 12000
        s.heldAt = nil
        local striking = animal:isAnimalAttacking()
        if not striking and (s.chargeTarget ~= p or t - (s.huntAt or 0) >= 1800) then
            beh:setBlockMovement(false)
            if SpringfieldLegendCombat then
                SpringfieldLegendCombat.setGowrowOpponent(animal, p)
            end
            beh:goAttack(p)
            s.huntAt, s.chargeTarget = t, p
        end
        animal:setVariable("animalRunning", not striking)
        return
    end
    if hunting then return end
    if s.chargeTarget and SpringfieldLegendCombat then
        SpringfieldLegendCombat.setGowrowOpponent(animal, nil)
    end
    s.huntUntil, s.chargeTarget = nil, nil
    if not s.heldAt or t - s.heldAt >= 2000 then
        s.heldAt = t
        animal:setVariable("animalRunning", false)
        animal:stopAllMovementNow()
        beh:setBlockMovement(false)
        beh:setBlockMovement(true)
    end
end

-- Snawfus: the white deer with dogwood antlers. Never fights, bolts from
-- people, and its call carries and brings the dead.
A.Snawfus = function(animal, s, p, d, t)
    if p and d < 20 and t - (s.fleeAt or 0) > 4000 then
        s.fleeAt = t
        animal:getBehavior():forceFleeFromChr(p)
        -- its call, at most every 20 s, heard by the dead for 60 tiles
        if t - (s.callAt or 0) > 20000 then
            s.callAt = t
            sound(animal, "AnimalVoiceBuckIdle", 60, 60)
        end
    end
end

-- ---------- bookkeeping ----------
local function animalTitle(a)
    local typ = a:getAnimalType()
    if SpringfieldLegendAnimals then
        if typ == SpringfieldLegendAnimals.HOWLER then return "Howler" end
        if typ == SpringfieldLegendAnimals.SNAWFUS then return "Snawfus" end
        if typ == SpringfieldLegendAnimals.GOWROW then return "Gowrow" end
    end
    return nil
end

local function initZombie(zed, title)
    local md = zed:getModData()
    local max = B.HEALTH[title] or 1.0
    if md.sgfHpInit == nil then
        md.sgfHpInit = true
        zed:setHealth(max)
    end
    return { title = title, maxHp = max, lastHp = zed:getHealth() }
end

local function migrateGowrow(zed, md)
    local dress = SpringfieldLegendsDress
    if not dress or not dress.spawnLegendAnimal or zed:isDead() or not zed:getCurrentSquare() then return end
    local animal = dress.spawnLegendAnimal(math.floor(zed:getX()), math.floor(zed:getY()), math.floor(zed:getZ()), "Gowrow")
    if not animal then return end
    animal:getModData().sgfLineup = md.sgfLineup
    if md.sgfHpInit then
        local fraction = math.min(1, zed:getHealth() / B.HEALTH.Gowrow)
        animal:setHealth(animal:getHealth() * fraction)
    end
    zed:removeFromWorld()
    zed:removeFromSquare()
end

local function scan()
    local cell = getCell()
    if cell == nil then return end
    local zl = cell:getZombieList()
    for i = zl:size() - 1, 0, -1 do
        local zed = zl:get(i)
        if zed and zeds[zed] == nil and zed:hasModData() then
            local md = zed:getModData()
            local title = md.sgfLegend
            if title == "Gowrow" then
                local ok, err = pcall(migrateGowrow, zed, md)
                if not ok then warnOnce("gowrowMigration", "could not migrate a crawler Gowrow: " .. tostring(err)) end
            elseif title and Z[title] then
                zeds[zed] = initZombie(zed, title)
            end
        end
    end
    local al = cell:getAnimals()
    if al then
        for i = 0, al:size() - 1 do
            local a = al:get(i)
            if a and animals[a] == nil then
                local title = animalTitle(a)
                if title then animals[a] = { title = title } end
            end
        end
    end
end

local function stepZombies(plist, t)
    for zed, s in pairs(zeds) do
        local md = zed:hasModData() and zed:getModData() or nil
        if zed:isDead() or zed:getCurrentSquare() == nil or md == nil or md.sgfLegend ~= s.title then
            zeds[zed] = nil
        elseif not lineupFrozen(md) then
            local p, d = nearestPlayer(zed, ACTIVE_DIST, plist)
            local dmg = B.DAMAGE[s.title]
            if dmg and dmg[1] > 0 then
                local ok, err = pcall(heavyHit, zed, s, dmg[1], dmg[2])
                if not ok then warnOnce("hit:" .. s.title, s.title .. " hit error: " .. tostring(err)) end
            end
            local ok, err = pcall(Z[s.title], zed, s, p, d, t)
            if not ok then warnOnce("z:" .. s.title, s.title .. " behaviour error: " .. tostring(err)) end
        end
    end
end

local function stepAnimals(plist, t)
    for a, s in pairs(animals) do
        if a:isDead() then
            B.animalDied(a, s.title)
            animals[a] = nil
        elseif a:getCurrentSquare() == nil then
            animals[a] = nil
        else
            local md = a:getModData()
            if not lineupFrozen(md) then
                local p, d = nearestPlayer(a, ACTIVE_DIST, plist)
                local okP, errP = pcall(animalPool, a, s)
                if not okP then warnOnce("pool:" .. s.title, s.title .. " health pool error: " .. tostring(errP)) end
                local okH, errH = pcall(animalHit, a, s)
                if not okH then warnOnce("ahit:" .. s.title, s.title .. " hit error: " .. tostring(errH)) end
                local ok, err = pcall(A[s.title], a, s, p, d or 999, t)
                if not ok then warnOnce("a:" .. s.title, s.title .. " behaviour error: " .. tostring(err)) end
            end
        end
    end
end

local function onTick()
    tick = tick + 1
    if tick % STEP_TICKS ~= 0 then return end
    local legends = SpringfieldLegends
    if not legends or not legends.isSpringfield() then return end
    local plist = players()
    if #plist == 0 then return end
    if tick % SCAN_TICKS == STEP_TICKS then
        local ok, err = pcall(scan)
        if not ok then warnOnce("scan", "scan error: " .. tostring(err)) end
    end
    local t = now()
    stepZombies(plist, t)
    stepAnimals(plist, t)
end
Events.OnTick.Add(onTick)

Events.OnInitGlobalModData.Add(function()
    if SpringfieldLegendCombat then SpringfieldLegendCombat.bindGowrowBite() end
    zeds, animals, warned = {}, {}, {}
    tick = 0
end)

-- ---------- kill experience ----------
-- A Legend is worth far more than a street zombie, and each is worth its
-- own amount. The points go to the skill of the weapon in hand (Aiming for
-- a firearm, Strength bare-handed), on top of what the game gives per hit.
B.XP = {
    Ratman = 30, Snawfus = 40, Subject = 60, Graft = 90, Gowrow = 120,
    ["Blue Man"] = 220, Howler = 250, ["The Kept"] = 300,
}

local function perkFor(player)
    local w = player:getPrimaryHandItem()
    if w == nil or not instanceof(w, "HandWeapon") then return Perks.Strength end
    if w:isRanged() then return Perks.Aiming end
    local script = w:getScriptItem()
    local map = {
        { WeaponCategory.AXE, Perks.Axe }, { WeaponCategory.LONG_BLADE, Perks.LongBlade },
        { WeaponCategory.SMALL_BLADE, Perks.SmallBlade }, { WeaponCategory.SPEAR, Perks.Spear },
        { WeaponCategory.SMALL_BLUNT, Perks.SmallBlunt }, { WeaponCategory.BLUNT, Perks.Blunt },
    }
    for _, pair in ipairs(map) do
        if script:containsWeaponCategory(pair[1]) then return pair[2] end
    end
    return Perks.Strength
end

local function killer(obj)
    local by = obj:getAttackedBy()
    if by and instanceof(by, "IsoPlayer") then return by end
    return nil
end

local function awardKill(obj, title)
    local amount = B.XP[title]
    if amount == nil then return end
    local md = obj:getModData()
    if md.sgfXpDone then return end
    md.sgfXpDone = true
    local p = killer(obj)
    if p == nil then return end
    local perk = perkFor(p)
    addXp(p, perk, amount)
    print(TAG .. title .. " killed: " .. amount .. " xp to " .. tostring(perk))
    local text = getText and getText("IGUI_SGF_LegendXP", title, amount)
    if not text or text == "" or text:find("IGUI_SGF_LegendXP", 1, true) then text = title .. " +" .. amount .. " xp" end
    pcall(function() HaloTextHelper.addGoodText(p, text) end)
end

Events.OnZombieDead.Add(function(zed)
    local ok, err = pcall(function()
        if zed and zed:hasModData() then
            local title = zed:getModData().sgfLegend
            if title then awardKill(zed, title) end
        end
    end)
    if not ok then warnOnce("xp", "kill xp failed: " .. tostring(err)) end
end)

-- Animals have no death event of their own here; watch tracked ones die.
function B.animalDied(a, title)
    local ok, err = pcall(awardKill, a, title)
    if not ok then warnOnce("xpAnimal", "animal kill xp failed: " .. tostring(err)) end
    if SpringfieldLegendLoot and SpringfieldLegendLoot.dropBeside then
        SpringfieldLegendLoot.dropBeside(a, title)
    end
end

-- For the lineup diagnostic key.
function B.describe(obj)
    local s = zeds[obj] or animals[obj]
    if s == nil then return "not tracked" end
    local parts = {}
    for k, v in pairs(s) do
        if type(v) ~= "table" then parts[#parts + 1] = tostring(k) .. "=" .. tostring(v) end
    end
    table.sort(parts)
    return table.concat(parts, " ")
end

print(TAG .. "LegendBehaviors ready")
