-- Springfield's stops for Map to Map Bus. Keep these IDs and positions in
-- sync with the bus mod's built-in Springfield presets.
-- Without the bus mod enabled it does nothing.
-- Coordinates are live tiles of the one-region metro map (tools/metro_region.json).
local function busModOn()
	local mods = getActivatedMods and getActivatedMods()
	return mods and (mods:contains("MapToMapBus") or mods:contains("\\MapToMapBus"))
end
if not busModOn() then return end
require "MapToMapBus/MapToMapBus_Core"
if not (MapToMapBus and MapToMapBus.addStop) then return end

local MAP = "Springfield, Missouri"

-- Each town's stop is on its real centre road (the Square at Park Central Square):
-- the main road nearest the town centre lat, lon below, placed through the metro
-- warp by tools/metro_remap.py (output/metro/remap_coords.json). Battlefield is part
-- of the city now and its stop sits on the city's own West 3rd Street. x, y is the
-- booth's kerb. Each booth site is picked on the generated metro ground by Map to Map
-- Bus's own rules (review_stops.py, in metro_remap.booth_site): booth and kerb on a
-- sidewalk or open ground, the bus bay on the road with a lane beyond, a kerb line
-- between, near the centre road. Run review_stops.py on the built map to confirm.
-- lat, lon are the real places: they set how long a ride from another map takes
-- (Muldraugh, KY to the Square is 648 km, about 10 hours by bus).
local stops = {
	{ "sgf_square",      "Springfield, MO - Park Central Square", 51728, 47579, { "SlowHound", "Trailwaze" }, 37.2089, -93.2924, { 51727, 47578, "E" }, true },
	{ "sgf_commercial",  "Springfield, MO - Commercial Street", 51943, 45219, { "SlowHound", "Trailwaze" }, 37.22987, -93.28939, { 51942, 45219, "E" } },
	{ "sgf_fairgrounds", "Springfield, MO - Ozark Empire Fairgrounds", 50796, 42976, { "SlowHound", "Trailwaze" }, 37.25029, -93.30182, { 50795, 42976, "E" } },
	{ "sgf_westport",    "Springfield, MO - Westport Park", 47422, 47850, { "SlowHound", "Trailwaze" }, 37.20696, -93.34092, { 47421, 47850, "E" } },
	{ "sgf_evangel",     "Springfield, MO - Evangel University", 53750, 45978, { "SlowHound", "Trailwaze" }, 37.22271, -93.26920, { 53749, 45977, "S" } },
	{ "sgf_massbro",     "Springfield, MO - Mass Bro Shop", 51465, 50484, { "SlowHound", "Trailwaze" }, 37.18251, -93.29595, { 51464, 50483, "S" } },
	{ "sgf_mall",        "Springfield, MO - Batterfield Mall", 53820, 52556, { "SlowHound", "Trailwaze" }, 37.16341, -93.26990, { 53819, 52555, "S" } },
	{ "sgf_battlefield", "Battlefield, MO", 45007, 58018, { "Trailwaze", "Megabust" }, 37.1156, -93.3702, { 45006, 58017, "S" } },
	{ "sgf_nixa",        "Nixa, MO",        51854, 65916, { "Trailwaze" }, 37.0434, -93.2944, { 51853, 65915, "S" } },
	{ "sgf_ozark",       "Ozark, MO",       59812, 68257, { "Trailwaze" }, 37.0209, -93.206, { 59811, 68256, "E" } },
	{ "sgf_republic",    "Republic, MO",    35234, 57755, { "SlowHound" }, 37.12, -93.4802, { 35233, 57754, "S" } },
	{ "sgf_rogersville", "Rogersville, MO", 72922, 57150, { "SlowHound" }, 37.117, -93.0558, { 72921, 57149, "S" } },
	{ "sgf_strafford",   "Strafford, MO",   67111, 40578, { "SlowHound" }, 37.2684, -93.1171, { 67110, 40577, "S" } },
	{ "sgf_willard",     "Willard, MO",     39456, 37115, { "SlowHound" }, 37.305, -93.4285, { 39455, 37114, "E" } },
}

-- Routes: the Square is the hub, where Doxson Sprint (the express) leaves for
-- other maps' hubs. Slow Hound serves the towns north and west of the city,
-- Trailwaze those to the south, both from the Square. Megabust, the cheap
-- link to other maps, leaves from Battlefield.
for _, s in ipairs(stops) do
	MapToMapBus.addStop{ id = s[1], name = s[2], map = MAP, x = s[3], y = s[4], z = 0, lines = s[5], lat = s[6], lon = s[7],
		booth = s[8] and { x = s[8][1], y = s[8][2], f = s[8][3] }, hub = s[9] }
end
