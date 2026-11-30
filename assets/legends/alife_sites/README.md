# A-Life designated arrival sites (work files)

Not shipped. The shipped patch is assets/legends/map_bundle/42/media/lua/server/SpringfieldCompat/ALifeSpringfield.lua; ALifeSpringfield.lua here is its work copy (kept identical).

The map is now the one-region metro map (tools/metro_region.json). The old satellite towns' sites were in the old stitched frame, so M.SITES holds only the city's (Downtown) sites until the metro map is built. Then, with SPRINGFIELD_LOTS set to the map folder (output/metro/Springfield, Missouri/media/maps/Springfield, Missouri; required: unset, every A-Life tool refuses):

    py -3 -I assets/legends/alife_sites/gen_sites.py
    py -3 -I assets/legends/alife_sites/verify_sites.py --lua
    py -3 -I assets/legends/alife_sites/test_patch.py

- streets.py: the map folder's streets.xml (live tiles, shifted by place_metro.py).
- gen_sites.py: candidate sites near every start point of the map folder (spawnpoints.lua and spawn_<town>.lua): 78-125 tiles out, a straight run of 45+ tiles, heading toward the start, inside region_world. Writes output/metro/alife_sites/sites_raw.json.
- verify_sites.py: read-only check against the lots (copies each lot to %TEMP%, exports with knoxlots); a site passes when every 4th tile along the line is a street tile. --lua writes the passing sites as M.SITES into the shipped patch and the work copy.
- sites_checked.json / sites_extra_checked.json / sites_table.lua: the old stitched map's verifier output and table (old frame; history only).
- test_patch.py: Lua 5.1 (lupa) syntax check and mock test of the shipped patch.
