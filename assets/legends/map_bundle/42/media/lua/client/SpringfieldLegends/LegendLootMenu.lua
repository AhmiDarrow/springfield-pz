-- Springfield Legends: right-click uses for two loot items.
--   Ratman's Hoard Pouch  -> "Open": one random valuable, the pouch is used up.
--   Dogwood Poultice      -> "Apply": eases pain and shortens open wounds.
if isServer() then return end
if SgfLootMenu and SgfLootMenu.wired then return end
SgfLootMenu = SgfLootMenu or {}
SgfLootMenu.wired = true

local HOARD = { "Base.Ring_Left_RingFinger_Gold", "Base.Necklace_Gold", "Base.Earring_LoopLrg_Gold",
                "Base.WristWatch_Left_DigitalBlack", "Base.Money", "Base.Money", "Base.Key1", "Base.Battery",
                "Base.Lighter", "Base.CombinationPadlock", "Base.Screwdriver" }

local function firstOfType(items, fullType)
    for _, entry in ipairs(items) do
        local item = entry
        if type(entry) == "table" and entry.items then item = entry.items[1] end
        if item and item.getFullType and item:getFullType() == fullType then return item end
    end
    return nil
end

local function halo(player, text)
    pcall(function() HaloTextHelper.addGoodText(player, text) end)
end

local function openPouch(player, pouch)
    local inv = player:getInventory()
    if not inv:contains(pouch) then return end
    inv:Remove(pouch)
    local found = HOARD[ZombRand(#HOARD) + 1]
    local item = inv:AddItem(found)
    halo(player, item and item:getDisplayName() or found)
end

local function applyPoultice(player, poultice)
    local inv = player:getInventory()
    if not inv:contains(poultice) then return end
    inv:Remove(poultice)
    pcall(function()
        local stats = player:getStats()
        stats:set(CharacterStat.PAIN, math.max(0, stats:get(CharacterStat.PAIN) - 40))
    end)
    pcall(function()
        local parts = player:getBodyDamage():getBodyParts()
        for i = 0, parts:size() - 1 do
            local bp = parts:get(i)
            if bp:getScratchTime() > 0 then bp:setScratchTime(bp:getScratchTime() * 0.5) end
            if bp:getCutTime() > 0 then bp:setCutTime(bp:getCutTime() * 0.5) end
            if bp:getDeepWoundTime() > 0 then bp:setDeepWoundTime(bp:getDeepWoundTime() * 0.6) end
            if bp:getBurnTime() > 0 then bp:setBurnTime(bp:getBurnTime() * 0.6) end
        end
    end)
    halo(player, getText("ContextMenu_SGF_PoulticeApplied"))
end

Events.OnFillInventoryObjectContextMenu.Add(function(playerNum, context, items)
    local player = getSpecificPlayer(playerNum)
    if player == nil then return end
    local pouch = firstOfType(items, "Base.SGF_HoardPouch")
    if pouch then context:addOption(getText("ContextMenu_SGF_OpenPouch"), player, openPouch, pouch) end
    local poultice = firstOfType(items, "Base.SGF_Poultice")
    if poultice then context:addOption(getText("ContextMenu_SGF_ApplyPoultice"), player, applyPoultice, poultice) end
end)
