-- Copy this into Zomboid/Server/ and rename the file to
-- <your server name>_spawnregions.lua - the name has to match
-- the server, not the map.
function SpawnRegions()
    return {
        { name = "Springfield, Missouri", file = "media/maps/Springfield, Missouri/spawnpoints.lua" },
        { name = "Nixa", file = "media/maps/Springfield, Missouri/spawn_nixa.lua" },
        { name = "Ozark", file = "media/maps/Springfield, Missouri/spawn_ozark.lua" },
        { name = "Republic", file = "media/maps/Springfield, Missouri/spawn_republic.lua" },
        { name = "Willard", file = "media/maps/Springfield, Missouri/spawn_willard.lua" },
        { name = "Strafford", file = "media/maps/Springfield, Missouri/spawn_strafford.lua" },
        { name = "Rogersville", file = "media/maps/Springfield, Missouri/spawn_rogersville.lua" }
    }
end
