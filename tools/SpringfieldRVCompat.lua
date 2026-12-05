-- [B42] PROJECT RV Interior (Workshop 3543229299) compatibility.
-- Client only. Loaded from common/ only. Does nothing without that mod.
--
-- RV Interior keeps its RV rooms on lot cells 87..97 x 46..49 (map folder
-- map_distanciado). Springfield sits on cells 122..302 x 131..283 (the metro
-- region, tools/metro_region.json), clear of them, so both maps load into one world.
--
-- The mod decides a player is inside an RV with
--     x > 22500 and y > 12000
-- That is true on every Springfield square, so every right-click in the city
-- would offer "Get Out From RV". Here "inside an RV" is the rooms' own cells.
-- The multiplayer check is a global and is replaced. The single-player check
-- is local to the mod, so its menu entry is removed outside the rooms instead.

if isServer() then return end

local RV_X0, RV_X1 = 87 * 256, 98 * 256 - 1 -- 22272..25087
local RV_Y0, RV_Y1 = 46 * 256, 50 * 256 - 1 -- 11776..12799

local function inRVRooms(player)
	if not player then return false end
	local x, y = player:getX(), player:getY()
	return x >= RV_X0 and x <= RV_X1 and y >= RV_Y0 and y <= RV_Y1
end

SpringfieldRVCompat = SpringfieldRVCompat or {}
SpringfieldRVCompat.inRVRooms = inRVRooms

local function dropStrayExit(playerNum, context)
	local label = getText("ContextMenu_GetOutFromRV")
	if label == "ContextMenu_GetOutFromRV" or not context then return end
	if not context:getOptionFromName(label) then return end
	if inRVRooms(getSpecificPlayer(playerNum)) then return end
	context:removeOptionByName(label)
end

local function patchGlobals()
	if type(CheckIfInRV) == "function" and CheckIfInRV ~= inRVRooms then
		CheckIfInRV = inRVRooms
		print("[Springfield] RV Interior: in-RV check limited to its room cells")
	end
end

-- The single-player entry hook runs before the player leaves the truck.
-- An enabled RV mod can still be missing from this save's actual map list.
local function guardRVEntry(ctx)
	if ctx.side ~= "SP" or not ctx.room then return end
	local room, offset = ctx.room, ctx.offset or {}
	local x, y = room.x + (offset.x or 1), room.y + (offset.y or 1)
	if x < RV_X0 or x > RV_X1 or y < RV_Y0 or y > RV_Y1 then return end
	if getWorld():getMetaGrid():getRoomAt(math.floor(x), math.floor(y), room.z or 0) then return end
	print("[Springfield] RV entry cancelled: no room at " .. x .. "," .. y .. "; check map_distanciado")
	local text = getTextOrNull and getTextOrNull("IGUI_SGF_RVMissing")
	ctx.player:Say(text and text ~= "IGUI_SGF_RVMissing" and text or "RV Interior's room map is missing from this save.")
	return false
end

-- RV Interior hooks its menu in OnGameStart. Hook ours one tick later so it
-- runs after theirs and sees the entry they add.
local function onFirstTick()
	Events.OnTick.Remove(onFirstTick)
	patchGlobals()
	if RVHooks and type(RVHooks.register) == "function" then
		RVHooks.register("preEnter", guardRVEntry, 0)
	end
	Events.OnFillWorldObjectContextMenu.Add(dropStrayExit)
end

Events.OnGameStart.Add(function()
	Events.OnTick.Add(onFirstTick)
end)
