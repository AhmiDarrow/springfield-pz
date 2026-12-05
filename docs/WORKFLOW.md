# Workflow — Park Central Square outward

## Scale

| Setting | Value |
| --- | --- |
| Meters per tile | **1.0** (true 1:1) |
| Reference | Google Maps / Street View for visual check |
| Geometry source | OpenStreetMap via KnoxMap |
| B42 cell | 256 tiles (~256 m @ 1 m/tile) |

If a later ring OOMs or takes forever, drop that ring only to **2 m/tile**, not Phase 1.

## Phase 1 bbox (history)

From `bounds/phases.json` — ~600 m square on Park Central Square:

```
south  37.2062423
west  -93.2957936
north  37.2116321
east  -93.2890262
```

~600 × 600 tiles ≈ 2.3 B42 cells. Landmarks: square, Heer’s, History Museum on the Square, Landers Theatre block.

## Generate (KnoxMap, history)

The city and towns are built and rebased. These steps are how they were made. Do not re-run them over the finished map.

The old install script (`install_springfield.ps1`) is deleted. A fresh KnoxMap install would replace the finished map; test installs use `tools\install_metro.ps1`.

1. `Setup.bat` once (tools + tiles from local PZ).
2. Start a **durable** API on `:8765` with `Win32_Process.Create` + `python app.py` (`PORT=8765`). `Start-Process` children die with the agent shell on this PC.
3. Full city and Phase 1 square: `generate_springfield.ps1`, `continue_springfield.ps1`, `generate_phase1.ps1` (deleted 2026-11-20; in git history). The metro map replaces them: see [`METRO_REBUILD.md`](METRO_REBUILD.md).
4. Compile status query param is `?map=SpringfieldMO` (not `mapName=`). Use rust `knoxlots` for city-scale bitmaps.
5. Origin rebase: `tools\rebase_origin.py` moved every lot +10 x, +6 y cells so the northwest lot is cell 0,0. Finished files carry `sgf-origin0`.
6. Move east: `tools\shift_world.py` moved the map data +150 x, +150 y cells (+38400 tiles each way) so the northwest lot is cell 150,150, clear of vanilla Kentucky and of add-on mods' hidden rooms. Finished files carry `sgf-origin150`; `--check` reports what is moved. The Lua and Python sources with literal coordinates moved in the same commit. KnoxMap output (`SpringfieldMO_guncache.json`, and the spawn-selector and gun-cache Lua it generates) is city-local; do not regenerate it over the built mod.

## Edit the built mod (current)

The built mod is a single copy:

`~/Zomboid/Workshop/SpringfieldMO/Contents/mods/SpringfieldMO`

It is the master copy. There is no copy under `Zomboid\mods`.

- Map data: post-install Python tools edit the Workshop map in place (`add_underground.py`, `add_cave_links.py`, `add_deep_leg.py`, `polish_house_lots.py`, `map_sense.py`, `town_stations.py`, `make_springfield_signs.py`, `make_springfield_props.py`, ...). `refit_underground_facilities.py SOURCE STAGE --cells X_Y,...` refurnishes and partitions (`partition_underground_facilities.py`) the military levels into an empty stage folder; copy the staged cells in after checking them.
- Lua, scripts and translations: sources live in `tools\` and `assets\legends\map_bundle\`. Push them into the built mod with `python tools\sync_mod.py`. `--check` lists drift without copying. `--mod-root PATH` overrides the destination.
- Repairs (all have `--check`):
  - `tools\fix_room_only_squares.py` blanks pack records that hold a room id and no tiles. Those make the game fail to load a chunk.
  - `tools\remap_sgf_shelves.py` swaps the hand-drawn shelf prop for the vanilla bookshelf in header name tables. `tools\remap_sgf_props.py` does the same for the crate, plant, cooler and house wall art.
  - `tools\drop_empty_rooms.py` removes room definitions with no rectangles and renumbers the room ids in the header and the pack.
  - `tools\fix_room_floors.py` gives every room square a floor (empty squares, and squares with a wall and no floor).
  - `tools\add_missing_beds.py` stands a vanilla bed in each bedroom that has none.
  - `tools\fix_building_gaps.py` closes the roof ends of houses that stand wall to wall: plank walls on the roof level become gable caps, open south and east gable ends get caps, and plank walls left standing between two roofs come out. `--check` also prints, per town, how many houses stand closer than a two-tile side yard and how many holes there are between neighbouring houses. It does not move houses apart or wall holes.
- Slivers: `tools\demolish_slivers.py MAP` lists the free-standing buildings KnoxMap made from thin OpenStreetMap shapes (3 squares wide or less and 12 or more long: three-wide houses, stair towers, strips); `--write --backup DIR` takes them down (walls, roof, rooms, loot, a basement of their own) and grasses the ground. Lean-to and loafing sheds up to 20 long stay. Run it before the big-building rebuild (it renumbers rooms).
- Big buildings: `tools\rebuild_big_buildings.py MAP` counts the building levels that need work: the KnoxMap "honeycomb" levels (hundreds of walled storerooms wall to wall with shelves) and the "maze" levels (schools, flats, clinics, churches cut into dozens of tiny rooms opening into one another, the spiral a player walks round and round), plus the "patchwork" levels (offices, schools, clinics, police stations cut up by KnoxMap with a winding hall in five or more pieces or three or more dead-end hall stubs, the long thin hall with a spiral look; 23% of Springfield's big non-residential levels against 11% of vanilla's), plus the small faults `tools\building_sanity.py` finds. `--preview DIR --cells X_Y,...` draws before/after PNGs and writes nothing. `--write --backup DIR [--jobs 6] [--unlink]` rebuilds honeycomb and maze levels in place with real floor plans (`tools\big_building_plans.py`): a front wing at the entrance (a reception, offices, rest rooms, a break room, a janitor) along a corridor, the floor fitted for its purpose (racking in single rows facing aisles with cross aisles, machine lines, store aisles with checkouts and a stockroom, storage units, pews), a loading dock on the side with the doors; upper floors, maze and patchwork levels become rooms either side of corridors laid per block of the building (the main block, each wing) with cross corridors through the stairs or the main entrance and a lobby inside it, named in the proportions the level had; every room has a door, every square a room, a narrow spur of the footprint is a passage. Choices are seeded from the building's position. Levels it does not rebuild get small repairs (`tools\building_surgery.py`): a strip room 2-3 squares deep and many times as long is shared out to the rooms behind it (a free-standing narrow wing becomes a hall), and a room no walk reaches gets a door. `--unlink` writes new files instead of writing in place (for a work copy hard-linked to the real map). Optional `tools\big_buildings_osm.json` (`{"features": [{"x", "y", "tags"}]}`, world tiles) lets OpenStreetMap tags pick the purpose. Run it after `polish_house_lots.py` and the furnishing tools and before `zombie_density.py` (it rewrites headers), set `SPRINGFIELD_TILEDEFS` if the game is not in the default Steam folder, and start a new world. A second run finds nothing to do. `tools\building_sanity.py MAP [--json OUT]` lists what a player would call broken (slivers, narrow arms, mazes, doorless or unreachable rooms, absurd proportions); vanilla Kentucky is the yardstick.
- Art: `tools\make_springfield_signs.py` and `tools\make_springfield_props.py` draw the landmark signs and shop posters with `tools\sgf_art.py` and write the packs into the built mod. `tools\springfield_viewpoint_models.py` writes the matching Viewpoint models and the contact sheet in `assets\viewpoint\`. `tools\make_mall_signs.py` draws the Batterfield Mall store signs, in their own sheet, pack and tiledef (`mallsigns_sgf_01`, `SpringfieldMallSigns`, 5923), with their Viewpoint models. It reads `output\restamp\mall_signs.json`, which `tools\build_mall.py` writes, so run the builder first.
- The tools refuse to write while the game runs. A `ProjectZomboid64.exe` that has exited but still shows in `tasklist` with a few KB of memory does not count.
- After any map-data change, start a **new** world. Old saves keep old chunks.

## Playtest checklist (full city)

1. Confirm `SpringfieldMO` and `ZombieBuddy` are enabled.
2. Fully restart PZ.
3. **New** world → Springfield, Missouri or a town region (do not continue an old save).
4. Walk Park Central Square / downtown / Commercial Street; check Viewpoint 3D draw.
5. Note missing furniture shapes (vanilla pieces Viewpoint has not modeled).

See the Known issues in [`README.md`](../README.md) before reading the log.

## Manual polish (optional)

KnoxMap output can be opened in Unjammer **PZWorldEd / TileZed** for:

- Spawn points on the square fountain / Heer’s lobby
- Named zones and foraging
- Hand-tuned interiors for landmark buildings
- In-game map labels (street names already come from OSM)

Tools path after Setup: under KnoxMap’s tools directory (Unjammer PZ Mapping Tools).

## Git

- Track: docs, bounds, `assets/`, tool scripts, Lua / script / translation sources, `tools/savebuffer/` Java sources and `SpringfieldSave.jar`
- Ignore: `output/` (lot backups and samples), KnoxMap output / logs / cache / extracted tiles, Python venv, backup files, `tools/*.zip`, compiled Java classes, `assets/legends/_stage_*`
- The built mod is not in the repo. It lives in the Workshop folder above.
