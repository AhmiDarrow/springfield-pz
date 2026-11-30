-- Springfield's towns hold more rooms than the game's 10 MiB save buffer.
-- The jar raises that buffer. This file only says whether it happened.
-- Loaded from common/ only. A copy under 42/ would log it twice.

if isClient() then return end

local function report()
    local api = SpringfieldSave
    if not api or not api.status then
        print("SpringfieldMO: save buffer is still the game's 10 MiB. Enable ZombieBuddy and approve SpringfieldSave.jar.")
        return
    end
    local ok, text = pcall(function() return api.status() end)
    print("SpringfieldMO: " .. tostring(ok and text or "status call failed"))
end

Events.OnGameStart.Add(report)
Events.OnServerStarted.Add(report)
