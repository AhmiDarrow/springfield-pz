-- Standing signs for real Springfield places.
-- Loaded from common/ only. A copy under 42/ would add each sign twice.
if SpringfieldLandmarks and SpringfieldLandmarks.wired then return end
SpringfieldLandmarks = SpringfieldLandmarks or {}
SpringfieldLandmarks.wired = true

local SIGNS = {
  ["52677:47518"] = "signs_sgf_01_0",
  ["55244:44064"] = "signs_sgf_01_1",
  ["50290:47616"] = "signs_sgf_01_2",
  ["51897:45226"] = "signs_sgf_01_3",
  ["51901:47502"] = "signs_sgf_01_4",
  ["51732:47543"] = "signs_sgf_01_5",
  ["51425:50805"] = "signs_sgf_01_6",
  ["52579:48586"] = "signs_sgf_01_7",
  ["52624:47455"] = "signs_sgf_01_8",
  ["51692:47506"] = "signs_sgf_01_9",
  ["51842:47708"] = "signs_sgf_01_10",
  ["52267:47524"] = "signs_sgf_01_11",
  ["52320:46330"] = "signs_sgf_01_12",
  ["53954:45509"] = "signs_sgf_01_13",
  ["52058:47621"] = "signs_sgf_01_14",
  ["51672:51247"] = "signs_sgf_01_15",
  ["58058:44333"] = "signs_sgf_01_16",
  ["54100:52653"] = "signs_sgf_01_17",
  ["53850:48286"] = "signs_sgf_01_18",
  ["54265:50842"] = "signs_sgf_01_19",
}

-- x -> y -> sign, so a loaded square is a number lookup, not a new "x:y" string
-- (LoadGridsquare runs for every square the game loads: millions in a session).
local BY_X = {}
for key, name in pairs(SIGNS) do
  local x, y = key:match("^(%d+):(%d+)$")
  x, y = tonumber(x), tonumber(y)
  BY_X[x] = BY_X[x] or {}
  BY_X[x][y] = name
end

local function already(sq, name)
  local objs = sq:getObjects()
  for i = 0, objs:size() - 1 do
    local spr = objs:get(i):getSprite()
    if spr and spr:getName() == name then return true end
  end
  return false
end

local function onSquare(sq)
  local col = BY_X[sq:getX()]
  if not col or sq:getZ() ~= 0 then return end
  local name = col[sq:getY()]
  if not name or already(sq, name) then return end
  if sq:getModData().sgfSign == name then return end
  local sprite = getSprite(name)
  if not sprite or sprite:getName() ~= name then return end
  sq:AddTileObject(IsoObject.new(getCell(), sq, sprite))
  sq:getModData().sgfSign = name
end

Events.LoadGridsquare.Add(onSquare)
