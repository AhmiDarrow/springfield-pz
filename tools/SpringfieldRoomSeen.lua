-- Multiplayer relay for "a player saw this room for the first time".
-- OnSeeNewRoom fires only where the player's view is drawn: in single player
-- that is the same Lua as the server scripts (SpringfieldCaves.lua and
-- SpringfieldLegends.lua handle it themselves), but on a dedicated server it
-- never fires, so the caves stayed empty and the sealed-wing legends never
-- came. A multiplayer client sends the server one square of each Springfield
-- room (sgf_*) it sees; the server looks the room up and runs the same
-- handlers. Each handler keeps its own once-per-save record in global ModData,
-- so a room is never filled twice, and single player never sends anything.

SpringfieldRoomSeen = SpringfieldRoomSeen or {}
local MODULE, COMMAND = "SgfRoom", "seen"
local REACH = 120          -- tiles: a client can only report a room near its player

local function roomName(room)
    local name = room.getName and room:getName()
    if name and name ~= "" then return name end
    local def = room.getRoomDef and room:getRoomDef()
    return def and def.getName and def:getName() or nil
end

-- handlers: fn(room), registered by the server scripts
SpringfieldRoomSeen.handlers = SpringfieldRoomSeen.handlers or {}
function SpringfieldRoomSeen.register(key, fn)
    SpringfieldRoomSeen.handlers[key] = fn
end

if isClient() and not SpringfieldRoomSeen.clientWired then
    SpringfieldRoomSeen.clientWired = true
    local sent = {}
    Events.OnSeeNewRoom.Add(function(room)
        if room == nil then return end
        local name = roomName(room)
        if name == nil or string.sub(name, 1, 4) ~= "sgf_" then return end
        local squares = room.getSquares and room:getSquares()
        if squares == nil or squares:size() == 0 then return end
        local sq = squares:get(0)
        local key = sq:getX() .. ":" .. sq:getY() .. ":" .. sq:getZ()
        if sent[key] then return end
        sent[key] = true
        local player = getPlayer and getPlayer()
        if player then
            sendClientCommand(player, MODULE, COMMAND, { x = sq:getX(), y = sq:getY(), z = sq:getZ() })
        end
    end)
end

if isServer() and not SpringfieldRoomSeen.serverWired then
    SpringfieldRoomSeen.serverWired = true
    Events.OnClientCommand.Add(function(module, command, player, args)
        if module ~= MODULE or command ~= COMMAND or type(args) ~= "table" then return end
        local x, y, z = tonumber(args.x), tonumber(args.y), tonumber(args.z)
        if not (x and y and z) or player == nil then return end
        local dx, dy = player:getX() - x, player:getY() - y
        if dx * dx + dy * dy > REACH * REACH then return end
        local ok, err = pcall(function()
            local def = getWorld():getMetaGrid():getRoomAt(math.floor(x), math.floor(y), math.floor(z))
            local room = def and def:getIsoRoom()
            if room == nil then
                local sq = getCell():getGridSquare(math.floor(x), math.floor(y), math.floor(z))
                room = sq and sq:getRoom()
            end
            if room == nil then return end
            for _, fn in pairs(SpringfieldRoomSeen.handlers) do
                pcall(fn, room)
            end
        end)
        if not ok then print("[Springfield] room relay: " .. tostring(err)) end
    end)
end
