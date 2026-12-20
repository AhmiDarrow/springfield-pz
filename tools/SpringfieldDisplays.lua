-- Landmark displays for the Springfield metro map.
if isClient() or SpringfieldDisplays then return end
SpringfieldDisplays = true

-- Small displays on the mapped floors only. Build the index once so a
-- streamed square outside these four sites costs just two table lookups.
local details = {}
local function place(x, y, z, floor, sprite)
  details[z] = details[z] or {}
  local col = details[z][x] or {}
  details[z][x] = col
  col[y] = {floor = floor, sprite = sprite}
  return col[y]
end

-- Park Central. Frame the crosswalk to the fountain without narrowing it.
local brick = "floors_exterior_tilesandstone_01_"
local function terrace(x, y)
  place(x, y, 0, brick, "vegetation_indoor_01_8")
  place(x + 1, y, 0, brick, "furniture_seating_outdoor_01_8")
  place(x + 2, y, 0, brick, "furniture_seating_outdoor_01_9")
  place(x + 3, y, 0, brick, "vegetation_indoor_01_8")
  place(x, y - 1, 0, brick, "lighting_outdoor_01_5")
end
terrace(51739, 47538)
terrace(51745, 47538)
for _, y in ipairs({47543, 47546}) do
  place(51746, y, 0, brick, "vegetation_indoor_01_8")
end

-- Batterfield. Directories face both approaches to the central court.
local function court(x, y, tile)
  place(x, y, 0, "location_shop_mall_01_22", "location_shop_mall_01_" .. tile)
end
court(54263, 52593, 45)
court(54264, 52593, 34)
court(54265, 52593, 35)
court(54266, 52593, 46)
for _, x in ipairs({54262, 54267}) do
  place(x, 52593, 0, "location_shop_mall_01_22", "vegetation_indoor_01_8")
  place(x, 52594, 0, "location_shop_mall_01_22", "vegetation_indoor_01_7")
end
court(54263, 52598, 44)

-- Mass Bro Shop. Three pitched tents, a picnic set and log stacks with a
-- walk-through gap between the mock campsites and the existing rugs.
local function display(x, y, tile)
  place(x, y, 0, "location_shop_generic_01_4", "camping_01_" .. tile)
end
for _, x in ipairs({51401, 51411}) do
  display(x, 50799, 2)
  display(x + 1, 50799, 3)
  display(x, 50801, 28)
  display(x + 1, 50801, 29)
  place(x + 2, 50799, 0, "location_shop_generic_01_4", "vegetation_indoor_01_8")
end
display(51411, 50805, 9)
display(51412, 50805, 11)
display(51411, 50806, 8)
display(51412, 50806, 10)
display(51402, 50805, 6)
display(51401, 50807, 1)
display(51401, 50808, 0)

for _, x in ipairs({51401, 51411}) do
  local variant = x == 51401 and 0 or 8
  for i = 0, 1 do
    place(x + i, 50803, 0, "location_shop_generic_01_4", "camping_02_" .. (variant + i))
  end
end

-- The original showroom has two low tables. Only stock the original
-- surfaces, once per save, so moving a table never respawns merchandise.
local gear = {
  [50801] = "Base.Bag_NormalHikingBag", [50802] = "Base.Lantern_Hurricane",
  [50805] = "Base.Tacklebox", [50806] = "Base.Bag_FishingBasket",
}
for y, name in pairs(gear) do
  local top = "furniture_tables_low_01_" .. (y % 2)
  place(51406, y, 0, "location_shop_generic_01_4", top).stock = name
end

-- The north door at 51407 opens onto the main aisle. Keep the paths
-- around the central tables and through the fishing department open.
local function fixture(x, y, floor, slot)
  place(x, y, 0, floor, "square_sgf_01_" .. slot)
end

local function retail(x, y, slots)
  for i, slot in ipairs(slots) do
    fixture(x + i - 1, y, "location_shop_generic_01_4", slot)
  end
end

-- Timber storefront, antler mount, tackle and fishing rods.
retail(51402, 50798, {24, 16, 23, 31, 24})
retail(51409, 50798, {24, 17, 18, 18, 17, 24})
retail(51397, 50799, {19, 27, 19})
retail(51415, 50799, {27, 19})
retail(51404, 50801, {25})
retail(51409, 50801, {17})
retail(51415, 50803, {18, 17})
retail(51398, 50804, {28})
retail(51409, 50806, {25})

-- The three glass panels form one stream panorama on the south aisle.
retail(51402, 50809, {24, 20, 21, 22, 24})
retail(51409, 50809, {24, 19, 27, 27, 19, 24})
retail(51398, 50811, {17, 18, 17})
retail(51410, 50812, {26, 25, 26})
retail(51415, 50812, {28})

-- Flower troughs along the plaza, local maps at the concourse junction.
for _, x in ipairs({51739, 51742, 51745, 51748}) do
  fixture(x, 47539, brick, 30)
end
fixture(51736, 47538, brick, 28)
fixture(54259, 52595, "location_shop_mall_01_22", 29)
fixture(54269, 52603, "location_shop_mall_01_22", 29)

-- Fantastic Caverns. A cold fire ring and a bedroll tucked against the
-- west wall. The central path and the squeeze to the south stay open.
local function cave(x, y, sprite)
  place(x, y, -3, "cave_sgf_01_", sprite)
end
cave(45702, 38921, "camping_01_2")
cave(45703, 38921, "camping_01_3")
cave(45702, 38923, "camping_02_0")
cave(45703, 38923, "camping_02_1")
cave(45704, 38924, "camping_01_6")
cave(45702, 38925, "constructedobjects_01_2")
cave(45704, 38921, "constructedobjects_01_1")

local function dress(sq)
  local level = details[sq:getZ()]
  local col = level and level[sq:getX()]
  local item = col and col[sq:getY()]
  if not item then return end
  local floor = sq:getFloor()
  local name = floor and floor:getSprite() and floor:getSprite():getName()
  if not name then return end
  if item.floor:sub(-1) == "_" then
    if name:sub(1, #item.floor) ~= item.floor then return end
  elseif name ~= item.floor then
    return
  end
  local data = sq:getModData()
  if data.sgfDisplay then return end
  local objects = sq:getObjects()
  if item.stock then
    local top = objects:get(objects:size() - 1)
    if not top or not top:getSprite() or top:getSprite():getName() ~= item.sprite then return end
    sq:AddWorldInventoryItem(item.stock, 0.5, 0.5, top:getSurfaceOffsetNoTable() / 96)
  else
    if objects:size() ~= 1 then return end
    local sprite = getSprite(item.sprite)
    if not sprite or sprite:getName() ~= item.sprite then return end
    sq:AddTileObject(IsoObject.new(getCell(), sq, sprite))
  end
  data.sgfDisplay = true
end
Events.LoadGridsquare.Add(dress)
