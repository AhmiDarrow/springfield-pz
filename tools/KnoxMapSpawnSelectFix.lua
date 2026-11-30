-- KnoxMap Springfield: spawn-select image must match the selected region.
-- Vanilla MapSpawnSelect keeps only the *last* pyramid ("only one is supported"),
-- so adding Springfield made every KY/RealUSA town show Springfield's picture.
-- An earlier fix always forced Springfield's pyramid (same bug, on purpose).
-- This version:
--   * Springfield region  -> Springfield pyramid
--   * any other region    -> that map's own pyramid (or its lots= parent), else
--                           clear Springfield's image and use that map's world data
-- Does nothing when Springfield is not in this world's spawn-region list.
-- Springfield's picture is one continuous region (the city and the towns around
-- it, tools/metro_region.json), with absolute bounds in its pyramid.txt; a town
-- row centres the camera on that town's real centre in it.
require "OptionScreens/MapSpawnSelect"

if KnoxMapSpawnSelectFix then return end
KnoxMapSpawnSelectFix = true

-- Must match media/maps/<folder> and spawnregions name.
KnoxMapSpawnSelectFixMapName = "Springfield, Missouri"
KnoxMapSpawnSelectFixPyramids = {}      -- dir -> pyramid path
KnoxMapSpawnSelectFixSpringfieldPyramid = nil
KnoxMapSpawnSelectFixOtherPyramid = nil -- any non-Springfield pyramid (e.g. Muldraugh)
KnoxMapSpawnSelectFixSpringfieldInList = false
KnoxMapSpawnSelectFixSpringfieldOnly = false

print("[KnoxMap] SpawnSelect fix loaded (per-selection pyramid v2)")

local function isSpringfieldDir(name)
	if name == nil or name == "" then return false end
	if name == KnoxMapSpawnSelectFixMapName then return true end
	-- Legacy folder from earlier installs (removed; keep match for old saves).
	if name == "Springfield MO" then return true end
	return false
end

-- Spawn-region labels that are not map folders. They still use this world's
-- picture. Extra map folders would make World Select title the world "World N".
-- Battlefield is part of the city's own region (spawnpoints.lua).
local SpringfieldTownStarts = {
	Nixa = true,
	Ozark = true,
	Willard = true,
	Republic = true,
	Strafford = true,
	Rogersville = true,
}

-- Each town's real centre on the metro map, live tiles (tools/metro_remap.py
-- town_centres, output/metro/remap_coords.json); the picture's town marks sit here.
local SpringfieldTownCentres = {
	Nixa = { 51847, 65928 },
	Ozark = { 59829, 68252 },
	Republic = { 35211, 57742 },
	Willard = { 39434, 37139 },
	Strafford = { 67112, 40584 },
	Rogersville = { 72923, 57168 },
}

local function keepsSpringfieldPyramid(name)
	if isSpringfieldDir(name) then return true end
	if name and SpringfieldTownStarts[name] then return true end
	return false
end

local function explicitPyramidPath(dir)
	if dir == nil or dir == "" then return nil end
	local path = "media/maps/" .. dir .. "/spawnSelectImagePyramid.zip"
	if fileExists(path) then return path end
	return nil
end

local function resolvePyramidForDir(dir)
	if dir == nil or dir == "" then return nil end
	local cached = KnoxMapSpawnSelectFixPyramids[dir]
	if cached ~= nil then
		if cached == false then return nil end
		return cached
	end
	local path = nil
	local info = getMapInfo(dir)
	if info and info.spawnSelectImagePyramid and info.spawnSelectImagePyramid ~= "" then
		path = info.spawnSelectImagePyramid
	end
	if not path then
		path = explicitPyramidPath(dir)
	end
	-- Towns that hitchhike on another map's lots (West Point -> Muldraugh).
	if not path and info and info.lots then
		for _, lotDir in ipairs(info.lots) do
			path = explicitPyramidPath(lotDir)
			if not path then
				local lotInfo = getMapInfo(lotDir)
				if lotInfo and lotInfo.spawnSelectImagePyramid and lotInfo.spawnSelectImagePyramid ~= "" then
					path = lotInfo.spawnSelectImagePyramid
				end
			end
			if path then break end
		end
	end
	KnoxMapSpawnSelectFixPyramids[dir] = path or false
	return path
end

local function capturePyramids(regions)
	KnoxMapSpawnSelectFixPyramids = {}
	KnoxMapSpawnSelectFixSpringfieldPyramid = nil
	KnoxMapSpawnSelectFixOtherPyramid = nil
	KnoxMapSpawnSelectFixSpringfieldInList = false
	KnoxMapSpawnSelectFixSpringfieldOnly = true
	if not regions then return end
	for _, v in ipairs(regions) do
		local dir = v.name
		if not keepsSpringfieldPyramid(dir) then
			KnoxMapSpawnSelectFixSpringfieldOnly = false
		end
		if isSpringfieldDir(dir) then
			KnoxMapSpawnSelectFixSpringfieldInList = true
			local path = resolvePyramidForDir(dir)
			if path then KnoxMapSpawnSelectFixSpringfieldPyramid = path end
		else
			local path = resolvePyramidForDir(dir)
			if path and not KnoxMapSpawnSelectFixOtherPyramid then
				KnoxMapSpawnSelectFixOtherPyramid = path
			end
		end
	end
	-- Guarantee Muldraugh overview is available for KY towns that share it.
	if not KnoxMapSpawnSelectFixOtherPyramid then
		local muld = explicitPyramidPath("Muldraugh, KY")
		if muld then KnoxMapSpawnSelectFixOtherPyramid = muld end
	end
end

local function pyramidForItem(item)
	if not item then return nil, false end
	local dir = item.dir or ""
	local rname = (item.region and item.region.name) or ""
	local springfield = keepsSpringfieldPyramid(dir) or keepsSpringfieldPyramid(rname)
	if springfield then
		return KnoxMapSpawnSelectFixSpringfieldPyramid, true
	end
	-- Random / no region. A Springfield-only list stays on this picture.
	if (dir == "" or dir == nil) and (rname == "" or rname == nil) then
		if KnoxMapSpawnSelectFixSpringfieldOnly then
			return KnoxMapSpawnSelectFixSpringfieldPyramid, true
		end
		return KnoxMapSpawnSelectFixOtherPyramid, false
	end
	local path = resolvePyramidForDir(dir)
	if not path and rname ~= "" and rname ~= dir then
		path = resolvePyramidForDir(rname)
	end
	if path then return path, false end
	-- No pyramid for this town: caller must clear Springfield's image.
	return nil, false
end

local function applyPyramid(self, want)
	if not self.mapPanel then return false end
	if want and self.mapPanel.pyramidFileName == want then return false end
	self.mapPanel:clear()
	if want then
		self.mapPanel:setImagePyramid(want)
		print("[KnoxMap] pyramid -> " .. tostring(want))
	else
		print("[KnoxMap] pyramid cleared (no image for this region)")
	end
	self.mapPanel.hasResetView = false
	self.mapPanel.shownInitialLocation = false
	self.selectedMapIndex = nil
	return true
end

local function initMapDataForItem(self, item)
	if not self.mapPanel or not item then return end
	local dir = item.dir or ""
	if dir == "" and item.region then dir = item.region.name or "" end
	if dir == "" then return end
	self.mapPanel:clear()
	self.mapPanel:initMapData("media/maps/" .. dir)
	local info = getMapInfo(dir)
	if info and info.lots then
		for _, lotDir in ipairs(info.lots) do
			self.mapPanel:initMapData("media/maps/" .. lotDir)
		end
	end
	self.mapPanel.hasResetView = false
	self.mapPanel.shownInitialLocation = false
	self.selectedMapIndex = nil
	print("[KnoxMap] map data -> media/maps/" .. dir)
end

local function syncPyramidToSelection(self)
	if not KnoxMapSpawnSelectFixSpringfieldInList then return end
	if not self.mapPanel or not self.listbox or not self.listbox.items then return end
	if self.listbox.selected == self.selectedMapIndex then return end
	local entry = self.listbox.items[self.listbox.selected]
	if not entry or not entry.item then return end
	local item = entry.item
	local want, isSpringfield = pyramidForItem(item)
	if isSpringfield then
		if want then applyPyramid(self, want) end
		return
	end
	if want then
		-- Never leave Springfield's pyramid on a non-Springfield town.
		if want == KnoxMapSpawnSelectFixSpringfieldPyramid then
			want = KnoxMapSpawnSelectFixOtherPyramid
		end
		if want and want ~= KnoxMapSpawnSelectFixSpringfieldPyramid then
			applyPyramid(self, want)
			return
		end
	end
	-- Non-Springfield with no usable pyramid: drop Springfield image, show map data.
	if self.mapPanel.pyramidFileName == KnoxMapSpawnSelectFixSpringfieldPyramid
		or (self.mapPanel.pyramidFileName and isSpringfieldDir(
			string.match(self.mapPanel.pyramidFileName or "", "maps/([^/]+)/") or "")) then
		initMapDataForItem(self, item)
	elseif not self.mapPanel.pyramidFileName and not self.mapPanel:hasSomethingToDisplay() then
		initMapDataForItem(self, item)
	else
		-- Already showing a non-Springfield pyramid/data; let vanilla zoom handle it.
		-- Still mark selection so we do not re-enter every frame before vanilla does.
	end
end

-- Row label in the vanilla "Town, KY" style. Region names stay bare: they are keys.
local function townLabel(name)
	return name .. ", MO"
end

local function stampTownRows(self)
	if not self.listbox or not self.listbox.items then return end
	for i = 1, #self.listbox.items do
		local row = self.listbox.items[i]
		local item = row and row.item
		local region = item and item.region
		if region and SpringfieldTownStarts[region.name] then
			row.text = townLabel(region.name)
			item.name = townLabel(region.name)
			local centre = SpringfieldTownCentres[region.name]
			local points = region.points and region.points.unemployed
			local point = points and points[1]
			if centre then
				item.zoomX = centre[1]
				item.zoomY = centre[2]
				item.zoomS = 12
			elseif point then
				item.zoomX = point.posX
				item.zoomY = point.posY
				item.zoomS = 12
			end
			if item.desc == nil or item.desc == "" then
				item.desc = "A start in " .. region.name .. ", outside Springfield."
			end
		end
	end
end

local _fillList = MapSpawnSelect.fillList
function MapSpawnSelect:fillList()
	_fillList(self)
	local ok, err = pcall(function()
		capturePyramids(self:getSpawnRegions())
		if not KnoxMapSpawnSelectFixSpringfieldInList then
			return
		end
		stampTownRows(self)
		-- Vanilla just set the last pyramid (often Springfield). Re-sync to the
		-- currently selected list row so KY/RealUSA are not stuck on Springfield.
		self.selectedMapIndex = nil
		syncPyramidToSelection(self)
	end)
	if not ok then
		print("[KnoxMap] fillList pyramid error: " .. tostring(err))
	end
end

-- The list label is the town. The loaded map stays Springfield, Missouri.
-- setSelectedMap("Willard") would name a folder that does not exist.
local _clickNext = MapSpawnSelect.clickNext
function MapSpawnSelect:clickNext()
	_clickNext(self)
	if not KnoxMapSpawnSelectFixSpringfieldInList then return end
	local region = self.selectedRegion
	local name = region and region.name or ""
	if keepsSpringfieldPyramid(name) then
		getCore():setSelectedMap(KnoxMapSpawnSelectFixMapName)
	end
end

-- Bounds: vanilla setBoundsInSquares(0,0,w,h) blanks pyramids that do not
-- start at world (0,0). Springfield's picture covers the metro region in live
-- tiles (bounds=31232 33536 ... in pyramid.txt), so frame it by its own bounds.
function MapSpawnSelectImage:prerender()
	ISUIElement.prerender(self)
	if self:getWidth() < 1 then
		return
	end
	if not self.hasResetView and (self.mapAPI:getDataCount() > 0) and self.mapAPI:isDataLoaded() then
		self.hasResetView = true
		MapUtils.initDefaultStyleV1(self)
		local styleAPI = self.javaObject:getAPIv1():getStyleAPI()
		styleAPI:removeLayerById("forest")
		MapUtils.overlayPaper(self)
		self.mapAPI:setBoundsFromData()
		self.mapAPI:resetView()
	elseif self.pyramidFileName and not self.hasResetView then
		self.hasResetView = true
		local name = self.pyramidFileName
		local minX = self.mapAPI:getImagePyramidMinX(name)
		local minY = self.mapAPI:getImagePyramidMinY(name)
		local maxX = self.mapAPI:getImagePyramidMaxX(name)
		local maxY = self.mapAPI:getImagePyramidMaxY(name)
		if minX ~= nil and maxX ~= nil and maxX > minX then
			self.mapAPI:setBoundsInSquares(minX, minY, maxX, maxY)
		else
			self.mapAPI:setBoundsInSquares(0, 0,
				self.mapAPI:getImagePyramidWidthInSquares(name),
				self.mapAPI:getImagePyramidHeightInSquares(name))
		end
		self.mapAPI:resetView()
	end
	if self.hasResetView and not self.shownInitialLocation then
		self.shownInitialLocation = true
		local selectedItem = self.parent.listbox.items[self.parent.listbox.selected].item
		if selectedItem.zoomS ~= nil and selectedItem.zoomS ~= 0 then
			self.mapAPI:centerOn(selectedItem.zoomX, selectedItem.zoomY)
			self.mapAPI:setZoom(selectedItem.zoomS)
		end
	end
end

local _render = MapSpawnSelect.render
function MapSpawnSelect:render()
	local ok, err = pcall(function()
		syncPyramidToSelection(self)
	end)
	if not ok then
		print("[KnoxMap] render pyramid error: " .. tostring(err))
	end
	_render(self)
end

-- World Select: the right-hand list shows map folders, and this world has
-- only one. List its town starts there too, the way vanilla lists its towns.
require "OptionScreens/WorldSelect"

local _onSelectWorld = WorldSelect.onSelectWorld
function WorldSelect:onSelectWorld()
	_onSelectWorld(self)
	local ok, err = pcall(function()
		local entry = self.listbox.items[self.listbox.selected]
		local mapDirs = entry and entry.item and entry.item.mapDirs
		if not mapDirs then return end
		local here = false
		for i = 0, mapDirs:size() - 1 do
			if isSpringfieldDir(mapDirs:get(i)) then here = true end
		end
		if not here then return end
		local shown = {}
		for _, row in ipairs(self.mapListbox.items) do shown[row.text] = true end
		for name in pairs(SpringfieldTownStarts) do
			local label = townLabel(name)
			if not shown[label] then self.mapListbox:addItem(label, { name = label }) end
		end
		self.mapListbox:sort()
	end)
	if not ok then
		print("[KnoxMap] world select town list error: " .. tostring(err))
	end
end
