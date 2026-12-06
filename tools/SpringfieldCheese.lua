-- Springfield Underground. Public warehouse and the unmarked floor under it.
-- Fills containers once, when the game rolls them. The square must sit in a
-- baked underground rectangle. A room name on its own is not enough, so a
-- downtown room cannot pick up this loot.

if SpringfieldUnderground and SpringfieldUnderground.wired then return end
SpringfieldUnderground = SpringfieldUnderground or {}
SpringfieldUnderground.wired = true

local ZONES = {
  {kind = "sgf_warehouse", z = -1, x = 57968, y = 44333, w = 102, h = 82},
  {kind = "sgf_warehouse", z = -1, x = 57968, y = 44415, w = 6, h = 14},
  {kind = "sgf_warehouse", z = -1, x = 57998, y = 44415, w = 72, h = 14},
  {kind = "sgf_leaseoffice", z = -1, x = 57974, y = 44415, w = 16, h = 14},
  {kind = "sgf_stairwell", z = -1, x = 57990, y = 44415, w = 8, h = 14},
  {kind = "sgf_cheesecold", z = -1, x = 58070, y = 44333, w = 22, h = 32},
  {kind = "sgf_cheesecold", z = -1, x = 58070, y = 44365, w = 22, h = 32},
  {kind = "sgf_cheesecold", z = -1, x = 58070, y = 44397, w = 22, h = 32},
  {kind = "sgf_cheesebunker", z = -2, x = 57972, y = 44336, w = 72, h = 115},
  {kind = "sgf_cheesebunker", z = -2, x = 58044, y = 44384, w = 42, h = 67},
  {kind = "sgf_arms", z = -2, x = 58044, y = 44336, w = 42, h = 48},
}

local ROOMS = {
  sgf_warehouse = "sgf_warehouse",
  sgf_cheesecold = "sgf_cheesecold",
  sgf_leaseoffice = "sgf_leaseoffice",
  sgf_cheesebunker = "sgf_cheesebunker",
  sgf_arms = "sgf_arms",
}

local SKIP = {
  floor = true, inventorymale = true, inventoryfemale = true,
}

local LOCKERS = {
  -- the game's sprite names carry no leading zeros (the map's did; tools/unpad_names.py)
  furniture_storage_02_8 = true,
  furniture_storage_02_9 = true,
  furniture_storage_02_10 = true,
  furniture_storage_02_11 = true,
}

local KITS = {
  {"Base.AssaultRifle2", "Base.M14Clip", "Base.M14Clip", "Base.308Box",
    "Base.Vest_BulletArmy", "Base.Jacket_ArmyCamoGreen"},
  {"Base.AssaultRifle", "Base.556Clip", "Base.556Clip", "Base.556Box",
    "Base.Vest_BulletArmy", "Base.Hat_Army"},
  {"Base.Shotgun", "Base.ShotgunShellsBox", "Base.ShotgunShellsBox", "Base.Shoes_ArmyBoots"},
  {"Base.Pistol", "Base.9mmClip", "Base.9mmClip", "Base.Bullets9mmBox",
    "Base.HolsterSimple_Green"},
  {"Base.HuntingKnife", "Base.Bag_ALICEpack_Army", "Base.CanteenMilitaryFull",
    "Base.FirstAidKit"},
  {"Base.AssaultRifle", "Base.556Box", "Base.556Box", "Base.Trousers_ArmyService",
    "Base.FlashLight_AngleHead_Army"},
  {"Base.HuntingRifle", "Base.x2Scope", "Base.308Box", "Base.308Box",
    "Base.Vest_BulletArmy", "Base.Hat_Army"},
}

local NOTE = [[Cold Zone lease, Kearney gate.
East rooms: Kraft cheese. Those are on this lease.
The other door in this office is not.
What is past it is not on the yard log. Cheese, and the rest of that floor.
Le Compte is the tenant gate. Do not put this room on a map.]]

-- The player's language when the Translate files have the key, else the English here.
local function tr(key, fallback)
  local text = getTextOrNull and getTextOrNull(key)
  if text and text ~= "" and text ~= key then return text end
  return fallback
end

local function addN(container, fullType, n)
  for _ = 1, n do
    container:AddItem(fullType)
  end
end

local function squareOf(container)
  if container == nil or type(container) ~= "userdata" then return nil end
  local ok, square = pcall(function()
    local parent = container:getParent()
    return parent and parent:getSquare() or nil
  end)
  if ok then return square end
  return nil
end

local function zoneAt(x, y, z)
  for i = 1, #ZONES do
    local r = ZONES[i]
    if z == r.z and x >= r.x and x < r.x + r.w and y >= r.y and y < r.y + r.h then
      return r.kind
    end
  end
  return nil
end

local function spriteIsLocker(square)
  local ok, objects = pcall(function() return square:getObjects() end)
  if not ok or not objects then return false end
  for i = 0, objects:size() - 1 do
    local spriteOk, name = pcall(function()
      local sprite = objects:get(i):getSprite()
      return sprite and sprite:getName() or nil
    end)
    if spriteOk and name and LOCKERS[name] then return true end
  end
  return false
end

local function isFridge(container)
  local ok, kind = pcall(function() return container:getType() end)
  return ok and kind == "fridge"
end

local function onFill(roomName, _containerType, container)
  if container == nil or not instanceof(container, "ItemContainer") then return end  -- B42 also fires this with a loot-table picker
  -- Room name alone is not enough. The square has to sit in a baked rectangle.
  local square = squareOf(container)
  if not square then return end
  local kind = zoneAt(square:getX(), square:getY(), square:getZ())
  if not kind then return end
  local named = ROOMS[roomName or ""]
  if named and named ~= kind then return end
  local okType, ctype = pcall(function() return container:getType() end)
  if okType and ctype and SKIP[ctype] then return end

  local x, y, z = square:getX(), square:getY(), square:getZ()
  local filled = ModData.getOrCreate("SpringfieldUndergroundCheese")
  local key = x .. ":" .. y .. ":" .. z
  -- Public stock is tracked per compartment. A fridge and freezer can
  -- occupy the same square, and older saves used a single key for both.
  if kind == "sgf_warehouse" or kind == "sgf_cheesecold" then
    local processed, blocks
    if ctype == "cardboardbox" then
      processed, blocks = 32, 16
    elseif kind == "sgf_cheesecold" and (ctype == "fridge" or ctype == "freezer") then
      processed, blocks = 12, 24
    else
      return
    end
    local stockKey = "public-stock:" .. key .. ":" .. ctype
    if filled[stockKey] then return end
    addN(container, "Base.Processedcheese", processed)
    addN(container, "Base.Cheese", blocks)
    filled[stockKey] = true
    return
  end
  if filled[key] then return end

  if kind == "sgf_leaseoffice" then
    local notebook = container:AddItem("Base.Notebook")
    if notebook then
      pcall(function()
        notebook:setName(tr("IGUI_SGF_LeaseNotebook", "Cold Zone lease"))
        notebook:setCustomName(true)
        notebook:addPage(1, tr("IGUI_SGF_LeaseNote", NOTE))
      end)
    end
    container:AddItem("Base.Processedcheese")
  elseif kind == "sgf_arms" then
    if spriteIsLocker(square) then
      local kit = KITS[(x + y) % #KITS + 1]
      for i = 1, #kit do
        container:AddItem(kit[i])
      end
      addN(container, "Base.Processedcheese", 4)
      if not filled.note then
        filled.note = true
        local notebook = container:AddItem("Base.Notebook")
        if notebook then
          pcall(function()
            notebook:setName(tr("IGUI_SGF_YardNotebook", "yard count"))
            notebook:setCustomName(true)
            notebook:addPage(1, tr("IGUI_SGF_YardNote", "Counted the lease floor. The count down here is not that count. Rifles in the lockers. Cheese in the lockers. Do not write this in the office book."))
          end)
        end
      end
    else
      addN(container, "Base.308Box", 2)
      addN(container, "Base.556Box", 2)
      addN(container, "Base.ShotgunShellsBox", 2)
      addN(container, "Base.Bullets9mmBox", 1)
      addN(container, "Base.Processedcheese", 2)
    end
  elseif kind == "sgf_cheesebunker" then
    if isFridge(container) then
      addN(container, "Base.Processedcheese", 8)
      addN(container, "Base.Cheese", 6)
    else
      addN(container, "Base.Processedcheese", 12)
      addN(container, "Base.Cheese", 4)
    end
  else
    return
  end
  filled[key] = true
end

Events.OnFillContainer.Add(onFill)

-- The dead of the bunker, block by block as each block's squares load. One call
-- for every room at the first loaded square placed about 20 of 240 (test server,
-- 2026-11-23: 220 "No IsoSquare selected. Cannot spawn" in one frame): the game
-- drops each zombie whose square is not loaded, and raises no error.
local BLOCK = 32

local function bunkerLoaded(x, y)
  return getCell():getGridSquare(x, y, -2) ~= nil
end

local spawnHorde
spawnHorde = function()
  local data = ModData.getOrCreate("SpringfieldBunkerHorde")
  if data.done then
    -- the horde is placed for good: no need to wake every game minute any more
    if Events.EveryOneMinute.Remove then Events.EveryOneMinute.Remove(spawnHorde) end
    return
  end  -- a world from before the blocks keeps what it got
  data.blocks = data.blocks or {}
  local outfits = { "ArmyCamoGreen", "ArmyCamoDesert", "ArmyServiceUniform" }
  local left = false
  for i = 1, #ZONES do
    local r = ZONES[i]
    if r.z == -2 and r.w > 6 and r.h > 6 then
      local x1, y1, x2, y2 = r.x + 2, r.y + 2, r.x + r.w - 3, r.y + r.h - 3
      local room = math.min(120, math.max(12, math.floor((r.w * r.h) / 40)))
      local area = (x2 - x1 + 1) * (y2 - y1 + 1)
      for bx = x1, x2, BLOCK do
        for by = y1, y2, BLOCK do
          local key = bx .. "," .. by
          if not data.blocks[key] then
            local ex, ey = math.min(bx + BLOCK - 1, x2), math.min(by + BLOCK - 1, y2)
            if bunkerLoaded(bx, by) and bunkerLoaded(ex, by) and bunkerLoaded(bx, ey) and bunkerLoaded(ex, ey) then
              local count = math.floor(room * (ex - bx + 1) * (ey - by + 1) / area + 0.5)
              local ok = count < 1 or pcall(addZombiesInOutfitArea, bx, by, ex, ey, -2, count, outfits[(i % #outfits) + 1], 15)
              if not ok and not data.warned then
                data.warned = true
                print("SpringfieldMO: bunker horde did not spawn")
              end
              data.blocks[key] = true
            else
              left = true
            end
          end
        end
      end
    end
  end
  if not left then data.done = true end
end

Events.EveryOneMinute.Add(spawnHorde)
