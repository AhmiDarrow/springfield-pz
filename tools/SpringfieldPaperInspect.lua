-- Springfield papers: make "Inspect" work on every local issue.
-- A News-Leader issue is stamped onto whatever Kentucky paper the loot roll
-- produced. The old Base.Newspaper and the Nolan's business card carry the
-- "uninteresting" tag, and vanilla onLiteratureItems silently drops tagged
-- items, so Inspect did nothing on them. Stamped papers are read directly.
require "ISUI/ISInventoryPaneContextMenu"

if SpringfieldPaperInspect and SpringfieldPaperInspect.wired then return end
SpringfieldPaperInspect = SpringfieldPaperInspect or {}
SpringfieldPaperInspect.wired = true

local function stampedButSkipped(item)
    if not item or not item.hasModData or not item:hasModData() then return false end
    local md = item:getModData()
    if not md.sgfPaper or not md.printMedia then return false end
    return item:hasTag(ItemTag.UNINTERESTING)
end

local _onLiteratureItems = ISInventoryPaneContextMenu.onLiteratureItems
ISInventoryPaneContextMenu.onLiteratureItems = function(items, player)
    local ok, err = pcall(function()
        for _, item in ipairs(ISInventoryPane.getActualUniqueItems(items)) do
            if stampedButSkipped(item) then
                ISInventoryPaneContextMenu.readItem(item, player)
            end
        end
    end)
    if not ok then
        print("[SpringfieldMO] paper inspect failed: " .. tostring(err))
    end
    return _onLiteratureItems(items, player)
end
