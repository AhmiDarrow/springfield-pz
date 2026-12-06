-- Side details that are not buildings.
-- One revolver on the east side of Park Central Square, for the 1865
-- gunfight. Once per save. Loaded from common/ only.

if isClient() then return end
if SpringfieldSide and SpringfieldSide.wired then return end
SpringfieldSide = SpringfieldSide or {}
SpringfieldSide.wired = true

-- East side of the Square, on the brick just east of Halprin's fountain basin
-- (tools/build_square.py lays the basin over the old spot, 51758,47548).
local X, Y, Z = 51762, 47548, 0

local onSquare
onSquare = function(square)
    if square:getZ() ~= Z or square:getX() ~= X or square:getY() ~= Y then return end
    local data = ModData.getOrCreate("SpringfieldSide")
    if data.square1865 then return end
    data.square1865 = true
    -- placed once per save: stop hearing about every square from now on
    if Events.LoadGridsquare.Remove then Events.LoadGridsquare.Remove(onSquare) end
    pcall(function()
        square:AddWorldInventoryItem("Base.Revolver", 0.35, 0.5, 0)
        square:AddWorldInventoryItem("Base.Bullets357Box", 0.65, 0.5, 0)
    end)
end

Events.LoadGridsquare.Add(onSquare)
