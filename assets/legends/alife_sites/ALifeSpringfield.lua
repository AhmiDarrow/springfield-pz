-- SpringfieldCompat/ALifeSpringfield.lua
-- Ships inside the Springfield, Missouri map mod (SpringfieldMO). Not a separate mod.
--
-- Keeps Project A-Life [ALIFE NPCS] (ProjectALifeNPCs) from hanging the game on the
-- Springfield map. A-Life's own files are not changed; this file wraps a few of its
-- public functions, and only when the loaded map is "Springfield, Missouri".
-- If A-Life is not enabled, nothing here runs.
--
--  1. Car arrivals use the designated road sites below instead of A-Life's site search
--     (VehicleArrivalSites.find / .advance), which took 4+ seconds per try on this map
--     and froze a Willard start. The nearest usable site to the player is picked; if no
--     site is in reach the car arrival is cancelled. A-Life never searches.
--  2. The new-game helicopters (the "meta" crewed helicopter and the first helicopter
--     pass) are skipped for the first CFG.heliQuietHours world hours.
--  3. Safety net: if one car arrival still takes longer than CFG.slowMs, car arrivals
--     are switched off for the rest of the session (NPCs then come on foot or not at all).
--
-- Look for "[SpringfieldCompat]" in the console/DebugLog.

SpringfieldCompat = SpringfieldCompat or {}
local M = SpringfieldCompat.ALife or {}
SpringfieldCompat.ALife = M

M.CFG = {
    mapName = "Springfield, Missouri",
    minTiles = 70,          -- a site must be at least this far from every player
    reach = 170,            -- and within this many tiles of the arrival target (loaded cells)
    corridorHalfWidth = 2.5,-- tiles either side of a site's line that count as road
    routeStep = 12,         -- tiles between route points
    minDrive = 24,          -- shortest drive before the crew gets out
    heliQuietHours = 24,    -- world hours with no new-game helicopters
    slowMs = 1500,          -- one car arrival slower than this ...
    slowLimit = 2,          -- ... this many times turns car arrivals off for the session
}

-- Designated arrival sites. Edit freely.
-- x, y: world tile where the car appears (on the road).
-- heading: direction the car drives, in degrees: 0 = east (+x), 90 = south (+y),
--          180 = west, 270 = north. The road runs straight for `len` tiles that way.
-- Every site was checked against the installed lots: each tile every 4 tiles along
-- the line is a street tile (blends_street / floors_exterior_street).
-- Live tiles of the one-region metro map. Only the city's sites are listed until the
-- metro map is built: the old satellite towns' sites were in the old frame and are
-- regenerated from the new map with assets/legends/alife_sites/gen_sites.py and
-- verify_sites.py --lua (which rewrites this table). With no site in reach a car
-- arrival is cancelled, as below.
M.SITES = {
    -- Springfield
    { town = "Springfield", x = 51848, y = 46868, heading = 0, len = 120, note = "East Chestnut Street" },
    { town = "Springfield", x = 52022, y = 46868, heading = 180, len = 120, note = "East Chestnut Street" },
    { town = "Springfield", x = 51211, y = 47034, heading = 0, len = 120, note = "West Tampa Street" },
    { town = "Springfield", x = 51359, y = 47068, heading = 270, len = 112, note = "North Main Avenue" },
    { town = "Springfield", x = 51714, y = 47196, heading = 90, len = 120, note = "North Boonville Avenue" },
    { town = "Springfield", x = 52150, y = 47206, heading = 90, len = 58, note = "North Benton Avenue" },
    { town = "Springfield", x = 52207, y = 47321, heading = 225, len = 80, note = "North Benton Avenue" },
    { town = "Springfield", x = 51714, y = 47375, heading = 270, len = 120, note = "North Boonville Avenue" },
    { town = "Springfield", x = 51354, y = 47552, heading = 270, len = 95, note = "North Main Avenue" },
    { town = "Springfield", x = 51449, y = 47559, heading = 270, len = 102, note = "North Market Avenue" },
    { town = "Springfield", x = 51776, y = 47629, heading = 180, len = 44, note = "East McDaniel Street" },
    { town = "Springfield", x = 50966, y = 47632, heading = 0, len = 120, note = "West College Street" },
    { town = "Springfield", x = 51014, y = 47675, heading = 270, len = 43, note = "South Douglas Avenue" },
    { town = "Springfield", x = 52082, y = 47705, heading = 90, len = 63, note = "South Benton Avenue" },
    { town = "Springfield", x = 51313, y = 47708, heading = 90, len = 120, note = "South Main Avenue" },
    { town = "Springfield", x = 51732, y = 47728, heading = 270, len = 99, note = "South South Avenue" },
    { town = "Springfield", x = 52151, y = 47768, heading = 180, len = 120, note = "East Walnut Street" },
    { town = "Springfield", x = 51313, y = 47886, heading = 270, len = 120, note = "South Main Avenue" },
    { town = "Springfield", x = 51953, y = 48078, heading = 90, len = 120, note = "South Jefferson Avenue" },
    { town = "Springfield", x = 51262, y = 48080, heading = 0, len = 98, note = "West Mount Vernon Street" },
    { town = "Springfield", x = 51322, y = 48206, heading = 270, len = 120, note = "South Main Avenue" },
    { town = "Springfield", x = 51953, y = 48256, heading = 270, len = 120, note = "South Jefferson Avenue" },
    -- Nixa
    { town = "Nixa", x = 51783, y = 61875, heading = 0, len = 48, note = "Sycamore Street" },
    { town = "Nixa", x = 48494, y = 61905, heading = 0, len = 120, note = "Payne Road" },
    { town = "Nixa", x = 48660, y = 61905, heading = 180, len = 120, note = "Payne Road" },
    { town = "Nixa", x = 51776, y = 61988, heading = 0, len = 115, note = "Maple Street" },
    { town = "Nixa", x = 51774, y = 65635, heading = 180, len = 120, note = "McConnel Street" },
    { town = "Nixa", x = 51654, y = 65688, heading = 270, len = 53, note = "Delaware Street North" },
    { town = "Nixa", x = 55305, y = 66239, heading = 90, len = 120, note = "Combs Road" },
    { town = "Nixa", x = 55305, y = 66393, heading = 270, len = 120, note = "Combs Road" },
    { town = "Nixa", x = 48240, y = 66405, heading = 90, len = 120, note = "Hazel Run Road" },
    { town = "Nixa", x = 48240, y = 66532, heading = 270, len = 120, note = "Hazel Run Road" },
    { town = "Nixa", x = 48196, y = 70007, heading = 0, len = 82, note = "Parker Road" },
    { town = "Nixa", x = 48238, y = 70007, heading = 0, len = 40, note = "Parker Road" },
    -- Ozark
    { town = "Ozark", x = 61771, y = 61226, heading = 0, len = 97, note = "Southernview Road" },
    { town = "Ozark", x = 61944, y = 61232, heading = 180, len = 76, note = "Southernview Road" },
    { town = "Ozark", x = 55257, y = 61338, heading = 45, len = 62, note = "West Westwind Drive" },
    { town = "Ozark", x = 55287, y = 65189, heading = 0, len = 120, note = "East North Road" },
    { town = "Ozark", x = 55429, y = 65189, heading = 180, len = 120, note = "East North Road" },
    { town = "Ozark", x = 59027, y = 69671, heading = 90, len = 98, note = "South Treetop Court" },
    { town = "Ozark", x = 59015, y = 69827, heading = 270, len = 46, note = "South Treetop Court" },
    { town = "Ozark", x = 62301, y = 70714, heading = 270, len = 69, note = "South Hillock" },
    -- Republic
    { town = "Republic", x = 40877, y = 48923, heading = 0, len = 102, note = "West Farm Road 140" },
    { town = "Republic", x = 41043, y = 48924, heading = 180, len = 63, note = "West Farm Road 140" },
    { town = "Republic", x = 33364, y = 49709, heading = 0, len = 120, note = "West Farm Road 144" },
    { town = "Republic", x = 33534, y = 49709, heading = 180, len = 120, note = "West Farm Road 144" },
    { town = "Republic", x = 33352, y = 54291, heading = 90, len = 120, note = "South Farm Road 69" },
    { town = "Republic", x = 33352, y = 54431, heading = 270, len = 120, note = "South Farm Road 69" },
    { town = "Republic", x = 36540, y = 57252, heading = 0, len = 120, note = "East Hines Street" },
    { town = "Republic", x = 36584, y = 57374, heading = 270, len = 72, note = "North Allen Avenue" },
    -- Rogersville
    { town = "Rogersville", x = 75614, y = 52153, heading = 90, len = 40, note = "Rebas Oak Loop" },
    { town = "Rogersville", x = 75576, y = 52282, heading = 315, len = 40, note = "Rebas Oak Loop" },
    { town = "Rogersville", x = 76719, y = 60256, heading = 45, len = 120, note = "Valley Ranch Road" },
    { town = "Rogersville", x = 76853, y = 60324, heading = 135, len = 40, note = "Forest Hill Road" },
    { town = "Rogersville", x = 64247, y = 60413, heading = 180, len = 114, note = "East County Line Road" },
    { town = "Rogersville", x = 64077, y = 60416, heading = 0, len = 53, note = "East County Line Road" },
    -- Strafford
    { town = "Strafford", x = 65927, y = 37912, heading = 90, len = 120, note = "Campbell Road" },
    { town = "Strafford", x = 72120, y = 37940, heading = 90, len = 42, note = "Huckleberry Road" },
    { town = "Strafford", x = 65927, y = 38048, heading = 270, len = 120, note = "Campbell Road" },
    { town = "Strafford", x = 72206, y = 38115, heading = 225, len = 40, note = "Huckleberry Road" },
    { town = "Strafford", x = 67350, y = 40285, heading = 45, len = 44, note = "East Evergreen Street" },
    { town = "Strafford", x = 67428, y = 40317, heading = 180, len = 46, note = "East Evergreen Street" },
    { town = "Strafford", x = 62629, y = 42481, heading = 90, len = 120, note = "Cartage Lane" },
    { town = "Strafford", x = 62629, y = 42642, heading = 270, len = 120, note = "Cartage Lane" },
    -- Willard
    { town = "Willard", x = 39592, y = 38839, heading = 90, len = 120, note = "South Mark Street" },
    { town = "Willard", x = 39592, y = 39011, heading = 270, len = 120, note = "South Mark Street" },
    { town = "Willard", x = 36956, y = 40438, heading = 0, len = 114, note = "West Farm Road 94" },
    { town = "Willard", x = 41045, y = 43127, heading = 90, len = 120, note = "North Farm Road 103" },
    { town = "Willard", x = 41045, y = 43270, heading = 270, len = 120, note = "North Farm Road 103" },
}

local CFG = M.CFG
local tag = "[SpringfieldCompat] "
local function log(text) print(tag .. tostring(text)) end

local function nowMs()
    if type(getTimestampMs) == "function" then return getTimestampMs() end
    return os.time() * 1000
end

-- ---------------------------------------------------------------- map check
local springfield = nil
function M.isSpringfield()
    if springfield ~= nil then return springfield, true end
    local found, known = false, false
    pcall(function()
        if type(getLotDirectories) == "function" then
            local dirs = getLotDirectories()
            if dirs ~= nil then
                known = true
                for i = 0, dirs:size() - 1 do
                    if string.find(tostring(dirs:get(i)), CFG.mapName, 1, true) then found = true end
                end
            end
        end
    end)
    if not found then
        pcall(function()
            local name = tostring(getWorld():getMap() or "")
            if name ~= "" then known = true end
            if string.find(name, CFG.mapName, 1, true) then found = true end
        end)
    end
    if known then springfield = found end
    return found, known
end

-- ---------------------------------------------------------------- site picking
local prepared = false
local function prepareSites()
    if prepared then return end
    prepared = true
    for _, s in ipairs(M.SITES) do
        local h = (tonumber(s.heading) or 0) * math.pi / 180
        s.ux, s.uy = math.cos(h), math.sin(h)
        s.cx, s.cy = (tonumber(s.x) or 0) + 0.5, (tonumber(s.y) or 0) + 0.5
        s.len = tonumber(s.len) or 40
    end
end

function M.onCorridor(x, y)
    x, y = tonumber(x), tonumber(y)
    if x == nil or y == nil then return false end
    local w = CFG.corridorHalfWidth
    for _, s in ipairs(M.SITES) do
        local dx, dy = x - s.cx, y - s.cy
        if math.abs(dx) <= s.len + 4 and math.abs(dy) <= s.len + 4 then
            local along = dx * s.ux + dy * s.uy
            if along >= -2 and along <= s.len + 2 and math.abs(dx * s.uy - dy * s.ux) <= w then return true end
        end
    end
    return false
end

local function loaded(x, y)
    local ok, sq = pcall(function() return getCell():getGridSquare(math.floor(x), math.floor(y), 0) end)
    return ok and sq ~= nil
end

local function clear(scene, x, y)
    for _, b in ipairs(scene.bodies or {}) do
        local r = tonumber(b.radius) or 6
        if (x - b.x) ^ 2 + (y - b.y) ^ 2 < r * r then return false end
    end
    for _, b in ipairs(scene.reserved or {}) do
        if (x - b.x) ^ 2 + (y - b.y) ^ 2 < 100 then return false end
    end
    for _, b in ipairs(scene.skip or {}) do
        if (x - b.x) ^ 2 + (y - b.y) ^ 2 < 400 then return false end
    end
    return true
end

local function routeFor(s, target)
    local along = (target.x - s.cx) * s.ux + (target.y - s.cy) * s.uy
    along = math.max(math.min(CFG.minDrive, s.len), math.min(s.len, along))
    local route, t = {}, CFG.routeStep
    while t < along and #route < 18 do
        route[#route + 1] = { x = s.cx + s.ux * t, y = s.cy + s.uy * t }
        t = t + CFG.routeStep
    end
    route[#route + 1] = { x = s.cx + s.ux * along, y = s.cy + s.uy * along, kind = "dismount" }
    return route
end

M.stats = { picked = 0, none = 0 }

-- Replacement for VehicleArrivalSites.find(scene, target) on Springfield.
function M.pick(Sites, scene, target)
    prepareSites()
    scene = scene or {}
    scene.target = target
    local tx, ty = tonumber(target and target.x), tonumber(target and target.y)
    if tx == nil or ty == nil then return nil, "Springfield: no arrival target." end
    local gap = math.max(CFG.minTiles, tonumber(scene.minGap) or 0)
    local players = scene.players or {}
    local list = {}
    for _, s in ipairs(M.SITES) do
        local d2 = (s.cx - tx) ^ 2 + (s.cy - ty) ^ 2
        if d2 <= CFG.reach * CFG.reach then
            local ok = #players > 0 or d2 >= gap * gap
            for _, p in ipairs(players) do
                if (s.cx - p.x) ^ 2 + (s.cy - p.y) ^ 2 < gap * gap then ok = false break end
            end
            if ok then list[#list + 1] = { s = s, d2 = d2 } end
        end
    end
    table.sort(list, function(a, b) return a.d2 < b.d2 end)
    for _, row in ipairs(list) do
        local s = row.s
        if clear(scene, s.cx, s.cy) and loaded(s.cx, s.cy) then
            local hidden = true
            if scene.unseen and Sites ~= nil and type(Sites.hidden) == "function" then
                local ok, res = pcall(Sites.hidden, scene, s.cx, s.cy)
                hidden = not ok or res ~= false
            end
            if hidden then
                local route = routeFor(s, { x = tx, y = ty })
                local last = route[#route]
                scene.reserved = scene.reserved or {}
                scene.reserved[#scene.reserved + 1] = { x = s.cx, y = s.cy }
                scene.reserved[#scene.reserved + 1] = { x = last.x, y = last.y }
                M.stats.picked = M.stats.picked + 1
                log(string.format("A-Life car arrival uses designated site %s (%s) at %d,%d, %.0f tiles from target.",
                    tostring(s.town), tostring(s.note or ""), s.x, s.y, math.sqrt(row.d2)))
                return { x = s.cx, y = s.cy, z = 0, route = route, springfieldSite = s.town }
            end
        end
    end
    M.stats.none = M.stats.none + 1
    return nil, "Springfield: no designated arrival site in reach (SpringfieldCompat); the car arrival is cancelled."
end

-- ---------------------------------------------------------------- patches
local function patchSites()
    local Sites = ProjectALife and ProjectALife.VehicleArrivalSites
    if type(Sites) ~= "table" then return false end
    if Sites.__springfieldPatched then return true end
    local origFind, origAdvance, origRoad = Sites.find, Sites.advance, Sites.road
    if type(origFind) ~= "function" or type(origAdvance) ~= "function" or type(origRoad) ~= "function" then return false end
    Sites.find = function(scene, target)
        if M.active then
            local ok, site, why = pcall(M.pick, Sites, scene, target)
            if ok then return site, why end
            log("designated site pick failed: " .. tostring(site))
            return nil, "Springfield: designated site pick failed."
        end
        return origFind(scene, target)
    end
    Sites.advance = function(job, deadline, clock)
        if M.active and type(job) == "table" then
            local ok, site, why = pcall(M.pick, Sites, job.scene, job.target)
            job.stage = "done"
            if ok then return true, site, why end
            return true, nil, "Springfield: designated site pick failed."
        end
        return origAdvance(job, deadline, clock)
    end
    Sites.road = function(scene, x, y)
        if M.active then
            local ok, on = pcall(M.onCorridor, x, y)
            if ok and on then return true end
        end
        return origRoad(scene, x, y)
    end
    Sites.__springfieldPatched = true
    return true
end

local function ensureSites()
    if ProjectALife and ProjectALife.VehicleArrivalSites == nil then
        pcall(require, "ProjectALife/Driving/ALifeVehicleArrivalSites")
    end
    return patchSites()
end
M.ensureSites = ensureSites

local function patchArrivals()
    local A = ProjectALife and ProjectALife.VehicleArrivals
    if type(A) ~= "table" then return false end
    if A.__springfieldPatched then return true end
    if type(A.prepare) ~= "function" or type(A.enabled) ~= "function" then return false end
    local origPrepare, origEnabled = A.prepare, A.enabled
    local origFindSite, origSiteAdvance, origPresolveBegin = A.findSite, A.siteAdvance, A.presolveBegin
    M.slow, M.carsOff = 0, false
    A.enabled = function(...)
        if M.active and M.carsOff then return false end
        return origEnabled(...)
    end
    A.prepare = function(...)
        if not M.active then return origPrepare(...) end
        if M.carsOff then return nil, "Springfield: NPC car arrivals are off for this session (SpringfieldCompat)." end
        pcall(ensureSites)
        local started = nowMs()
        local plan, why = origPrepare(...)
        local took = nowMs() - started
        if took > CFG.slowMs then
            M.slow = M.slow + 1
            log("A-Life car arrival took " .. tostring(took) .. " ms (" .. tostring(M.slow) .. "/" .. tostring(CFG.slowLimit) .. ").")
            if M.slow >= CFG.slowLimit then
                M.carsOff = true
                log("A-Life car arrivals switched off for this session to keep the game responsive.")
            end
        end
        return plan, why
    end
    if type(origFindSite) == "function" then
        A.findSite = function(...)
            if M.active then pcall(ensureSites) end
            return origFindSite(...)
        end
    end
    if type(origSiteAdvance) == "function" then
        A.siteAdvance = function(...)
            if M.active then pcall(ensureSites) end
            return origSiteAdvance(...)
        end
    end
    if type(origPresolveBegin) == "function" then
        A.presolveBegin = function(...)
            if M.active then pcall(ensureSites) end
            return origPresolveBegin(...)
        end
    end
    A.__springfieldPatched = true
    return true
end

local function worldHours()
    local ok, h = pcall(function() return getGameTime():getWorldAgeHours() end)
    if ok then return tonumber(h) end
    return nil
end

local function heliQuiet()
    if not M.active then return false end
    local h = worldHours()
    return h ~= nil and h < CFG.heliQuietHours
end

local function patchHelis()
    local done = false
    local N = ProjectALife and ProjectALife.HeliNatural
    if type(N) == "table" and type(N.metaLaunch) == "function" then
        if not N.__springfieldPatched then
            local orig = N.metaLaunch
            N.metaLaunch = function(player, admin)
                if admin ~= true and heliQuiet() then
                    if not M.metaLogged then M.metaLogged = true log("new-game A-Life helicopter skipped on Springfield.") end
                    return false, "springfield_compat_newgame"
                end
                return orig(player, admin)
            end
            N.__springfieldPatched = true
        end
        done = true
    end
    local S = ProjectALife and ProjectALife.HeliCombatServer
    if type(S) == "table" and type(S.firstPassLaunch) == "function" then
        if not S.__springfieldPatched then
            local orig = S.firstPassLaunch
            S.firstPassLaunch = function(player, name, tries)
                if heliQuiet() then
                    if not M.firstLogged then M.firstLogged = true log("A-Life first helicopter pass skipped on Springfield.") end
                    return false, "springfield_compat_newgame"
                end
                return orig(player, name, tries)
            end
            S.__springfieldPatched = true
        end
        done = true
    end
    return done
end

-- ---------------------------------------------------------------- apply
M.applied = false
function M.apply(source)
    if M.applied then return true end
    if type(ProjectALife) ~= "table" or type(ProjectALife.VehicleArrivals) ~= "table" then return false end
    local isSf, known = M.isSpringfield()
    if not known then return false end -- map not readable yet; try again later
    if not isSf then
        M.applied = true -- A-Life is here but this is not Springfield: leave it alone.
        return true
    end
    M.active = true
    local ok1, arrivals = pcall(patchArrivals)
    local ok2, sites = pcall(ensureSites)
    local ok3, helis = pcall(patchHelis)
    M.applied = true
    log(string.format("A-Life patch active: map=%s sites=%d arrivals=%s finder=%s helicopters=%s quietHours=%d slowMs=%d (via %s).",
        CFG.mapName, #M.SITES, tostring(ok1 and arrivals), tostring(ok2 and sites), tostring(ok3 and helis),
        CFG.heliQuietHours, CFG.slowMs, tostring(source)))
    return true
end

local tries = 0
local function onTick()
    tries = tries + 1
    local ok, done = pcall(M.apply, "tick")
    if (ok and done) or tries > 600 then
        Events.OnTick.Remove(onTick)
    end
end

local function start(source)
    local ok, done = pcall(M.apply, source)
    if not (ok and done) and not M.tickHooked then
        M.tickHooked = true
        Events.OnTick.Add(onTick)
    end
end

if Events ~= nil then
    if Events.OnGameStart ~= nil then Events.OnGameStart.Add(function() start("OnGameStart") end) end
    if Events.OnServerStarted ~= nil then Events.OnServerStarted.Add(function() start("OnServerStarted") end) end
    if Events.OnInitGlobalModData ~= nil then Events.OnInitGlobalModData.Add(function() pcall(M.apply, "OnInitGlobalModData") end) end
end

return M
