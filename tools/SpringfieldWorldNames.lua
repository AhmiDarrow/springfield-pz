-- The new-game list names a world of several map folders "World 1".
-- Kentucky is those vanilla towns together. A one-folder world already
-- uses its own title, so Springfield and Real USA are left to theirs.
-- Client only. Loaded from common/ only.
--
-- A new Springfield world whose Advanced sliders are still the defaults
-- (-250..250) is clamped to the metro region's northwest lot cell, 122,131
-- (region_cells in tools/metro_region.json: the map is one region, the city
-- and the towns around it, on cells 122..302 x 131..283). The world's box is
-- the union of that and the lot cells (WorldGenParams.java, IsoMetaGrid.java),
-- so this drops the empty padding west and north of the region; lot cells
-- still set the east and south edges. Cells west of x 122 and north of
-- y 131 are left for vanilla Kentucky and the hidden rooms add-on mods keep beside it
-- (RV Interior: 87..97 x 46..49); a map loaded there widens the box itself.
-- A slider the player has moved is left alone. Saved worlds keep the bounds
-- already in map_worldgen.bin.

if isServer() then return end

require "OptionScreens/WorldSelect"

local KENTUCKY = {
	["Brandenburg, KY"] = true,
	["Echo Creek, KY"] = true,
	["Ekron, KY"] = true,
	["Fallas Lake, KY"] = true,
	["Irvington, KY"] = true,
	["March Ridge, KY"] = true,
	["Muldraugh, KY"] = true,
	["Riverside, KY"] = true,
	["Rosewood, KY"] = true,
	["Valley Station, KY"] = true,
	["West Point, KY"] = true,
}

local function onlyKentucky(mapDirs)
	if not mapDirs or mapDirs:size() < 2 then
		return false
	end
	for i = 0, mapDirs:size() - 1 do
		if not KENTUCKY[mapDirs:get(i)] then
			return false
		end
	end
	return true
end

local MAP_NAME = "Springfield, Missouri"
local DEFAULT_MIN, DEFAULT_MAX = -250, 250
-- Northwest lot cell of the metro region (metro_region.json region_cells[1], [2]).
local REGION_CELL_X, REGION_CELL_Y = 122, 131

local function hasSpringfield(mapDirs)
	if not mapDirs then
		return false
	end
	for i = 0, mapDirs:size() - 1 do
		if mapDirs:get(i) == MAP_NAME then
			return true
		end
	end
	return false
end

local function wrap()
	if not WorldSelect or not WorldSelect.fillList or WorldSelect.sgfKentuckyNamed then
		return
	end
	WorldSelect.sgfKentuckyNamed = true
	local fillList = WorldSelect.fillList
	function WorldSelect:fillList()
		fillList(self)
		for _, key in ipairs({ "minXSlider", "minYSlider", "maxXSlider", "maxYSlider" }) do
			local slider = self[key]
			if slider and not slider.sgfGenWatched and slider.doOnValueChange then
				slider.sgfGenWatched = true
				local screen, change = self, slider.doOnValueChange
				slider.doOnValueChange = function(s, value)
					screen.sgfGenTouched = true
					return change(s, value)
				end
			end
		end
		for _, row in ipairs(self.listbox.items) do
			local item = row.item
			if item and onlyKentucky(item.mapDirs) then
				row.text = "Kentucky, USA"
				item.name = "Kentucky, USA"
			end
		end
	end
	local saveGenParams = WorldSelect.saveGenParams
	if not saveGenParams then
		return
	end
	function WorldSelect:saveGenParams()
		saveGenParams(self)
		if self.sgfGenTouched then
			return
		end
		local row = self.listbox and self.listbox.items[self.listbox.selected]
		if not (row and row.item and hasSpringfield(row.item.mapDirs)) then
			return
		end
		local params = WorldGenParams.INSTANCE
		if params:getMinXCell() == DEFAULT_MIN and params:getMinYCell() == DEFAULT_MIN
			and params:getMaxXCell() == DEFAULT_MAX and params:getMaxYCell() == DEFAULT_MAX then
			params:setMinXCell(REGION_CELL_X)
			params:setMinYCell(REGION_CELL_Y)
			params:setMaxXCell(REGION_CELL_X)
			params:setMaxYCell(REGION_CELL_Y)
			print("[KnoxMap] Springfield world gen bounds " .. REGION_CELL_X .. "," .. REGION_CELL_Y
				.. " (lot cells set the far edges)")
		end
	end
end

wrap()
Events.OnMainMenuEnter.Add(wrap)
