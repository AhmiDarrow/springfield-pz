# Metro rebuild: what was found and what was decided

Design and step order: [METRO_REBUILD.md](METRO_REBUILD.md). This file is the
defect log from the installed-map reviews and the decisions that followed.

## Installed-map review (2026-11-23)

The owner reported "tons of buildings have missing roof pieces" on the map installed 2026-11-22.
Read-only scans of the installed copy, then four fixes. The installed copy was patched in place
(owner's request: no rebuild); backups are in `Zomboid\SpringfieldMO_backups\20261123-review`.
The build's lots (on the hub) still hold defects 2 and 3; the installer mends both on the copy it installs.

| # | Defect | Cause | Fix at source | Installed copy |
|---|---|---|---|---|
| 1 | In the 3D view every pitched roof lacks its west/north half and gable ends | Not the map: roof data is at vanilla's level or better (0.07% of top-storey room squares with nothing above; vanilla 0.70%). Proper Roofs fills those halves from a table of Kentucky's squares and switches Viewpoint's own roof builder off near the player; here it placed 0 pieces | `PatchProperRoofsOffMap` in `SpringfieldSave.jar` (docs/COMPATIBILITY.md) | new jar copied in; **not yet seen in game** |
| 2 | `objects.lua` did not parse (`'}' expected ... line 410301`): the game loaded none of the map's 446,316 zones (201,356 parking stalls, forage, town, zombie, ranch zones) | each tool's splice put the joining comma on the previous block's end marker, a comment | `tools/zone_block.py`, used by add_life, add_lake_resort, rural_life; any rerun mends every join | two joins mended; parses in Lua 5.1 with all zones |
| 3 | Five town stations (cells 143_136, 243_166) had no roof at all | `town_stations._paint` left the roof out when the cell's header had no level 1 | `town_stations._roof` raises `hi` | roofs laid, `hi` 0 -> 1 |
| 4 | 1.38 million cave floor, rock wall, stair, door and locker tiles missing in game (337 cells, 26 names) | the underground tools write zero-padded names (`carpentry_02_056`); the game looks names up exactly (`IsoCell.PlaceLot`, `IsoWorld.LoadTileDefinitions`), so they are "Missing tile definition". `SpringfieldCheese.lua` matched lockers by padded names too | `tools/unpad_names.py`, run by `install_metro.ps1` on the new copy; the Lua and its template in add_underground.py use the game's names | 337 name tables rewritten, Lua copied in |

| 5 | Grass over pavements, roads that read as river where water lies beside them, lakes, sand and pine woods in yards, dirt trails across fields cut at every road | Not the lots: what the game does with the squares `pack_ground.py` leaves out. A chunk with one empty ground square is grown as wilderness (`WorldGenChunk.generateChunks`: `hasEmptySquaresOnLevelZero`): its biome comes from noise, not from our biome maps (those are read for chunks stored whole only); every floor in it takes edge sprites from higher-ranking ground beside it (`AttachmentsHandler`, `worldgen.priorities`: water, grasses, roads last); random trails (`worldgen.roads`) and tree thinning (`Blending`) run too. 4.9 % of our chunks are whole, 28.7 % part empty (2.2 million of those hold paving; vanilla has 5, Real USA 27), 66.4 % empty | No ground stored (size stays 6.69 GiB), Real USA's way: `tools/WorldGenOverride.lua` (trails off, biomes `sgf_<grey>.` with our dark grass and trees at each grey level's share), `PatchMapBiome` and `PatchPavingAttachments` in `SpringfieldSave.jar`, `tools/SpringfieldNoBlend.lua` | all four copied in; **not yet seen in game** |
| 6 | Water edge tiles on 17,480 road squares beside water (vanilla: 438) | WorldEd blends water into every neighbour, a road too | `tools/dry_paving.py`, run by `install_metro.ps1` on the new copy | 511 packs rewritten |

| 7 | Grass over the pavements in the lots themselves: an edge piece on 38.8 % of pale concrete squares and a corner piece on 6.4 % (vanilla 6.9 % and 0.6 %) | WorldEd blends a lawn into the pavement beside it, and ours are one or two squares wide between lawns | `tools/dry_paving.py` takes them off too | 18,360,623 squares cleared in 18,713 packs, none left |

| 8 | **The roofs.** Roofs and upper floors missing in 8x8 blocks, rooms open to the sky, in the plain isometric view too (the owner's first in-game test, 2026-11-23, Strafford). This was the report all along; item 1 is real but is the 3D view's own matter | The game grows a chunk with an empty ground square as wilderness, and that path opens with `chunk.setMinMaxLevel(0, 0)` (`WorldGenChunk.genRandomChunk`), which clears every other level of the chunk. The packing left plain ground out square by square: 939,413 chunks cleared, part of 212,279 of 223,127 buildings, and 81,993 chunks of cave (vanilla: 1 chunk) | `pack_ground.py` leaves nothing out of a chunk that holds another level (`levels_mask`); `tools/whole_chunks.py` finds such chunks by the game's rule and `install_metro.ps1` refuses a map that has any | the ground of those chunks put back from the hub's unpacked copy (30 million squares, +0.34 GiB) |

| 9 | Town roads too wide for the towns (the owner, same test: "very large ones") | The six towns are at scale 0.5 but the generator lays every road at its real width in tiles (`generator/rendering/widths.py`: 6, 8, 12 m): median 6 squares in every town, 7 in the city core | **Not fixed at source**: the generator should scale road widths by the town's scale. `tools/narrow_roads.py` does it on a finished map: width to `max(4, round(width * (0.2 + 0.8 * scale)))`, the strip to grass, edge lines moved in, side roads kept joined | town cells rewritten (backup `wide_road_cells`); `worldmap.xml` still draws the old widths |
| 10 | Whole swaths of ground open down to the caves and basements (the owner, on the test server: "an entire swath of ground ... has no ground") | The packing also left plain ground out above squares that hold a lower level. The game does not count such a square as empty (`IsoChunk.hasEmptySquaresOnLevelZero`), so nothing grows there: 2,697,920 squares in 1,661 cells, nearly all of it in 544 cells over the cave system (cells 157..266 by 151..274) | `whole_chunks.py` (`open_above`) puts them back from the map as it was before packing, and only where that had a square: an opening the map had stays one. `pack_ground`'s `levels` rule already keeps such chunks whole | 2,691,910 squares put back in 544 cells (backup `open_ground_cells`); 6,010 were open before packing too (9,101 squares in 1,165 cells are small, stair-sized openings) and are left |
| 11 | "Tons of street lights that were too short, some randomly over roads ... sometimes like 10 in a row like a fence" (the owner, test server) | KnoxMap's road furniture lays its street lamp as the light's HEAD tile alone, on the ground (`worlded/patch_rules_roads.py`: `lighting_outdoor_01_8..11` on `0_Furniture`; `generator/rendering/furniture.py`, `LAMP_EVERY = 18` along both edges of every carriageway): 713,885 on the map, beside the 84,681 whole lights (pole `_16`, head on the level above) `street_life.py` set. 4,273 of the whole ones stood on a carriageway | **Not fixed at source** (the generator should lay no lamp; `street_life.py` sets the lights). `tools/short_lights.py` takes the heads off the ground and the whole lights off the carriageways; `install_metro.ps1` runs it | done on the installed copy (backup `short_light_packs`, 5.1 GB). Left: 80,408 whole lights, about 28 a cell where there are any (vanilla: 7,217 in 439 cells, 16 a cell); 43 % stand 10 to 12 squares from the next. Thin them if the owner still finds them too many |
| 12 | Streets named over empty land on the in-game map; 2,203 lines of `not adding suspicious zone "" "Nav"` at every load (review of 2026-11-24, from the play session's console.txt) | `streets.xml` is the whole region's network (cells 89..321 by 105..310); the map's cells are 122..302 by 131..283, and not all of that box. That the refused Nav zones come from this file is inferred from their extent, not read in the game's code | `tools/clip_streets.py`; `place_metro.shift_streets` clips as it writes, `install_metro.ps1` runs it on the new copy | 3,805 points and 312 streets taken out (backup `20261124-review`); **load log not yet re-read** |
| 13 | The owner never met a legend creature | `SpringfieldLegends.lua` spawned each once, at eleven 70-tile circles on a 39 by 34 km map | Roaming sightings in the same file (`onHour`): each legend keeps a home range (TERRITORY); about once per `SpringfieldMO.LegendHours` (default 24, 0 = only fixed sites) per player outdoors, one roll in three is a sighting 20 to 38 tiles ahead (14 to 24 at night), otherwise a sign (tracks, bones, howl); never twice inside half that time. Cave rooms and sealed wings also fill on dedicated servers via the `SpringfieldRoomSeen.lua` client relay | Lua, sandbox option and translation copied in; **not yet seen in game** |
| 14 | The cheese bunker nearly empty of its dead: about 20 of 240 (test server log of 2026-11-23: 220 lines of `No IsoSquare selected. Cannot spawn` in one frame) | `SpringfieldCheese.lua` `spawnHorde` asked for every room's dead at the first loaded square of the floor and marked the job done; the game drops each zombie whose square is not loaded and raises no error | The same function, by 32-square blocks, each once its four corners are loaded (`EveryOneMinute`); the template in `add_underground.py` too; `tests/test_bunker_horde.py` | Lua copied in; a world from before keeps what it got; **not yet seen in game** |
| 15 | A town start put the player up to 5 km out of the town, in farmland | `write_town_spawns.town_spots` took homes anywhere in the town's world box (7 to 12 km wide) and `pick_spread` takes the far corners | Homes within `DOWNTOWN_RADIUS` (700) of the town disc's centre only. **Not run here** (the project's footprints are on the hub) | the six files rewritten from the installed lot headers: 8 bedrooms each within 700 squares of the centre (also in `tools/spawns/map`; backup `20261124-review/spawns`) |
| 16 | The underground "doesn't look like caves", is dark, and its gate is a bare stair hole in a lawn (the owner, 2026-11-24) | The cave build's stand-ins: a wood plank floor (`carpentry_02_56`), sheet-metal walls (`industry_01_0..3`), and a light switch (`lighting_indoor_01_0`) where a lamp was meant: 33 switches and no lamp in the Kearney cell, none in the caves. Nothing was built over the stair | **Not fixed at source** (the owner: patch, do not rebuild). `tools/make_cave_tiles.py` draws sheet `cave_sgf_01` (pack and tiledef SpringfieldCaves, 5925) after Fantastic Caverns and Springfield Underground; `tools/polish_underground.py` retiles by the sgf_ room over each square, hangs lamps, dresses the caves, and builds the Kearney headhouse and yard; `install_metro.ps1` runs it | 333 cells: 676,108 floors, 260,188 walls, 6,619 lamps, 31,566 stalagmites, columns and rubble; the headhouse in 226_173 (backup `20261124-review/underground_cells`). **Not yet seen in game** |
| 17 | Twelve of the fourteen stairs that open on the surface reached no cave: every mouth and every breach cellar ended in its room on level -1 | The cave build laid one flight between a room on -1 and its cave on -3, on -3; it came up into nothing on -2. `cave_walk.py` counted any stair as a way up | **Not fixed at source.** `polish_underground.link_flights` builds the missing flight on the level between (in line where the room has floor to open, else under the opening the room already has, the lower flight moved four squares on); `tools/underground_walk.py` walks down from every surface stair and fails on one that stops short | 11 flights built; all 13 surface stairs of the underground reach level -3 (backup `20261124-review/underground_cells/links`) |
| 18 | The other ways in were bare stair holes too; the bunker was two open halls | Nothing was built over any stair; `add_underground` laid the bunker as two rectangles | `polish_underground.entrance`: a headhouse over the Le Compte gate and the lab's stair, a rock collar, clay apron and work lamp at the five cave mouths and the quarry (new sprite `cave_sgf_01_12`); `bunker_rooms`: a corridor down each hall and rooms 16 deep off both sides, walls only. `make_cave_tiles.py` also writes Viewpoint models for the eight standing pieces (pack `springfield_caves`) | built in seven cells; pack, tiledef, models and the register line copied in. **Not yet seen in game. Open: the surface seen from below (the owner's report); the breach houses' cellars were linked, not dressed** |
| 19 | From the caves, the underside of the ground in Project Viewpoint's 3D view (the owner, 2026-11-24) | Viewpoint ceils a room only where the square right above it has a floor (`viewpoint.world.Ceilings.below`, read in the jar). The caves (-3) had nothing on -2: 999,306 of 1,026,654 cave floor squares had nothing above | `polish_underground.ceilings` (after the flights): a floor on the level above every such square, never at level 0 or over a stair, walled off from walkable ground. Viewpoint draws its basement ceiling art (`floors_exterior_street_01_16`) there, not rock | 1,001,560 squares added; no cave square left open; all 13 surface stairs still reach -3. **Not yet seen in game** |
| 20 | Item 16's retile had missed 863,944 plank floors and 120,255 sheet-metal walls in 201 cells, and reported nothing left | `unpad_names.py` leaves one name in two slots of a cell's name table; the patch looked up one slot, and skipped any cell whose table named the new sheet | `polish_underground` matches every slot and judges a cell by its squares | done; counted by name over all 333 cells: no old tile left |
| 21 | The owner: no trace of the third-party tile mod anywhere (its name kept coming back) | The vendored KnoxMap used it by default whenever it was subscribed on the PC; we had only switched it off or renamed tiles after | Its support removed from the generator (catalog, furnishing, shop fronts, speed signs, setup, packaging, setting `vanilla_tiles`), tools and docs; output with the mod absent is unchanged (120 buildings, catalog data, both street painters). `tests/test_no_unwanted_mod_tiles.py` keeps it out | the installed map never named it; two real streets are called Erika Avenue |
| 22 | Bridges do not connect and most cannot be used (the owner, 2026-11-25) | `structures._lay_run` laid deck one level up on the square that should hold ramp piece 20 (height rounds to a whole level): every ramp stopped at 95 %. Flat bridges over water walked clean along every street | `structures._last_pieces`; `tools/ramp_tops.py` for a finished map, run by `install_metro.ps1`. It also walks every deck | 1,348 ramp tops mended (backup `20261124-review/ramp_cells`); 71 of 76 decks of 20 squares or more climbable from two ends. Open, 5 climbable from one end only: decks at (44823,45664), (49097,44012: a footbridge whose north ramp runs into a building), (49688,52166), (53253,54513), (57208,56387 level 2: a diagonal interchange). **Not yet driven in game** |
| 23 | The start screen's map reads as very clustered | The streets are Springfield's real grid; but cemetery drives, alleys, parking aisles and driveways were drawn as streets (in the city 2,207 of 4,583 minor road shapes have no named street) | `tools/quiet_map.py` (after clip_streets in `install_metro.ps1`): unnamed minor shapes are paths in `worldmap.xml`/`.bin` and painted out of the start picture; named side streets at half strength there. The world is unchanged: cemetery drives are still built full width | 32,438 shapes (backup `20261124-review/maps_view`) |
| 24 | Item 22's five one-ended decks | On angled approaches the rounding left lanes that jumped pieces (3, 3, 6) or started at 5 or 16 | `ramp_tops.straighten`: from each piece 20 that leads onto deck (north piece 20 is also the monuments' solid block), the lane is relaid 1..20 where nothing stands in it | 110 lanes; 74 of 76 decks from two ends. Open: (49097,44012), a footbridge into a building; (57208,56387) level 2, a diagonal interchange; 52 lanes blocked |
| 25 | The Le Compte headhouse's roof would have vanished in game | Its roof added a level to two chunks the packing had left part empty | `polish_underground.whole_ground` | 45 squares of grass; no incomplete chunk in any cell changed today |
| 26 | The bunker's new rooms and the breach cellars were bare | | `polish_underground.furnish_bunker` (barracks, command, stores, mess in turn) and `dress_cellars` | 377 pieces; all 13 ways down still walk |
| 27 | Landmark signs standing inside buildings and on a carriageway | `SpringfieldLandmarks.lua` stands each on its fixed square | 15 of 20 moved to the nearest open square (at most 50 away), in the Lua and in `make_springfield_signs.PLACES` | installed. A save that already loaded an old square keeps that sign |
| 28 | Parks were a name on the map: 1 park-like place had any park equipment | KnoxMap paints park ground and builds nothing; much of it is packed away and grows wild | `tools/make_parks.py` (in `install_metro.ps1`): 32 by 24 of lawn, walks, benches, playground, flowerbeds, shade trees | 63 parks (backup `20261124-review/parks`); every cemetery already had headstones. No open ground: 7 to 9 parks. Sports venues still bare: Evangel baseball field, Coryell Field, Allison South Stadium. **Not yet seen in game** |
| 29 | The owner: a polish pass over the whole map, additions only unless a bug | | Whole-map checks: every tile name in all 27,693 cells is one the game or the mod defines (8,325 names). `make_parks.py` gained pocket parks, ball fields and sports pitches for labels with nothing built by them | 3 pocket parks, 3 ball fields (Evangel baseball and softball, Coryell), 5 pitches (Allison, Harrison, Eagle stadiums, two soccer grounds); no open ground at Ozarks Jubilee, Westport, LA Wise, Pat Jones parks. **Not yet seen in game** |
| 30 | Batterfield Mall's inside "could use some love", and any other interiors (the owner, 2026-11-25) | Whole-map count: 275,219 rooms of 40+ squares, 10,265 under two pieces per hundred; 9,861 of them hallways (vanilla leaves those bare). The bare 'warehouses' are three-wide strips with no room for anything. The mall's stores were stocked; its concourse, a service hall and some back rooms were thin. All 585 custom sprite names in the lots are in their packs | `tools/furnish_rooms.py` (in `install_metro.ps1`): rows of the room's own pieces, and for a building with a food court and a department store, concourse islands and a fountain court; a piece only where it and every square round it is bare floor | 79 rooms, about 1,800 tiles; 3 malls got a fountain court (backup `20261124-review/rooms`). The mall's bare floor 1,755 to 800 squares before the court. **Not yet seen in game** |
| 31 | Left over: two parks with no room, two one-ended bridges | The footbridge's north ramp would land in a building; the interchange's only open sides are the viaduct's long edges | `make_parks.py` gained an 8 by 8 corner green (bird bath, bench, flowers, trees) | greens at Ozarks Jubilee and Westport parks; LA Wise and Pat Jones have no open 8 by 8. The two bridges stay climbable from one end |
| 32 | The owner: a better fix for the two bridges left one-ended | The footbridge's north ramp had ten squares before a building; the interchange's two flights came in at 45 degrees, which axis-aligned ramp pieces cannot follow. (Item 31 had left both) | `ramp_tops.turn_ends` (table `TURNED`): each relaid as straight flights east off the deck, the footbridge turning the corner; the interchange's foot joined to its old road by tarmac | **76 of 76 decks climbable from two ends** by the walker. **Not yet driven in game** |
| 33 | The malls' two big rest rooms held one cluster, with wall-hung sinks floating mid-room | | `furnish_rooms.mall_bathrooms` and `floating_sinks` | 17 fittings; 4 floating sinks off. Not checked: floating wall-hung fittings elsewhere on the map |
| 34 | About 28 whole street lights a lit cell against vanilla's 16 (item 11) | `street_life.py` | `tools/thin_lights.py` (in `install_metro.ps1`): crowded cells kept to 18, spread out | 37,219 taken out of 2,249 cells; 15.3 a lit cell (backup `20261124-review/lights`) |
| 35 | The in-game map still drew the towns' old road widths (item 9) | `narrow_roads.py` did the ground only | `tools/narrow_map_roads.py` (in `install_metro.ps1`) | 2,203 of 3,680 town road shapes and 1,162 street widths; the rest have no named street through them or would break. The start-screen picture is unchanged |
| 36 | Viewpoint ceiled our caves with its dark basement tile | `viewpoint.world.Ceilings` gives every basement one art | `CaveCeilings` with `PatchCaveCeilingRoom` and `PatchCaveCeilingArt` in `SpringfieldSave.jar`: rock over caves, limestone over the cold storage, the rest as before | jar installed (old one in `20261124-review/mod42`). **Not yet seen in game; ZombieBuddy may ask to approve the changed jar** |
| 37 | A look at the day's work in the game's own sprites (`tools/iso_view.py`) | | Faults it found, all from this review's own patches: swing sets with no far end (the base game's set is two squares deep at each end); 'chain link' that was concrete panel (`fencing_01_40..43`) on the Kearney yard and ball fields; `industry_bunker_01_24..27` half a storey high, so the headhouse roofs hung in the air and the bunker's walls were stubs | 63 swing sets mended; 107 fence pieces now chain link; 1,711 wall squares raised to `walls_commercial_01`; all 13 ways down still walk. The viewer draws no trees (the game makes them from `vegetation_trees_01`, as in 3,685 vanilla cells), light or Lua objects: it is not a playtest |
| 38 | The cave mouths looked like rows of square stacked blocks (seen with `tools/iso_view.py`; the owner asked for the redraw, 2026-11-25) | The collar was one two-box sprite (`cave_sgf_01_12`) eight times, in a rectangle of clay | `make_cave_tiles.py` draws four faceted boulders (`cave_sgf_01_12..15`, each with a Viewpoint model); `polish_underground.mouth_rocks` stands them low at the way in and tall at the back, with a broken skirt, and gives the clay's corners back to the surrounding lawn grass | the five mouths in 162_233, 178_151, 203_169, 221_211, 226_222 (backup `20261124-review/cave_rocks`). **Seen only in the viewer** |
| 39 | Roof review (the owner, 2026-11-25). Faults: none found that wants a patch. Flat roofs were bare tar with scattered cubes | `tbx._rooftop` places only air-conditioning cubes. A 3,000-cell scan against 1,500 vanilla cells: open gable ends 0.04 % east, 0.15 % south (vanilla 0.12, 0.24); room squares with nothing above 0.53 % (vanilla 16 %); cubes with no floor under them were on flat `roofs_01_54` or in one repeated house design | `tools/roof_plant.py` adds the base game's ducting to fan units, pipe runs and vent caps on tar over a building; takes nothing off; `install_metro.ps1` runs it | 949,192 pieces on the roofs of 4,561 cells; no chunk left incomplete; a second run adds none (backup `20261124-review/roof_plant`). **Seen only in the viewer** |

`install_metro.ps1` now also mends the new copy for defects 2 and 3 (`zone_block.py <objects.lua> --write`, `town_stations.py --roofs`), so an install from the build of 2026-11-22 cannot bring them back. That build's map folder on the hub is 24.9 GB: the ground as it was before packing. Keep it; it is the only copy.

`docs/MAP_SIZE_PLAN.md` said the game fills left-out squares from the biome maps; it does not (item 5). Its step 5, the in-game proof, was never run. Filling the part-empty paved and built chunks with ground instead would cost about 1.3 GiB (8.0 GiB, over the 7.62 target); all part-empty chunks, 3.6 GiB.

Also checked and clean: buildings across cell edges (0 unexplained roof gaps in 5.1 M squares),
all 60 starts in a home room, no unknown sprites once unpadded. `tools/audit_map.py`'s orphan
counts on this map are not defects: it looks one cell away for rooms and three squares for a
roof, so tall and multi-cell buildings read as roomless.

## Goal

One continuous Springfield, Missouri metro map for Project Zomboid B42: the city at
1 m a tile, the towns (Nixa, Ozark, Republic, Willard, Strafford, Rogersville) and
Fantastic Caverns joined by their real roads, towns shrunk with a smooth warp. July
1993. It must feel like vanilla PZ plus our lore, and lived in everywhere (farms,
fields, livestock, lake resort, fish camp, street life). Built in the repo worktree
on branch `rebuild-metro`; merged, installed for the user's test, and the old map
removed only when it is right.

## Rules from the user (binding)

- **Build it right, no repair passes.** The build must produce correct output.
  Steps that patch finished lots are the old way and are being removed. Any defect
  found is fixed at its source, not patched.
- **Plan first, then run once.** A long run waits until the known risks are
  fixed, rehearsed or accepted. No "discovering" problems by running.
  Anything new found is reported before time is spent on it.
- **Quality over speed**, but no wasted passes; don't redo things.
- **At most 4 processes** (user's limit) until they say otherwise; **no subagents**;
  don't run other heavy jobs during a build.
- **Never write to the game or Workshop folders** except through
  `tools/install_metro.ps1 -Apply`, and only for a test install the user asked for,
  with the game closed. Never write to the old map's KnoxMap projects
  (`tools/knoxmap/KnoxMap/output/SpringfieldMO`, `Sgf*`).
- **One folder (2026-11-21, user's decision):** the rebuild was merged into master
  and the worktree folded into the main checkout (`tools/fold_metro_worktree.ps1`).
  Run from the main checkout, `tools/lots_target.py` treats it as the workspace and
  only the old map's KnoxMap projects stay read only; from any other checkout the
  whole main checkout is still read only.
- Keep messages short; report results with evidence (logs, counts), not narration.
- Delete all scratch/build space when done.

## Branch state

The rebuild branch was `rebuild-metro`, in a worktree beside this checkout
(`springfield-pz-metro`), later folded in. Generated map
(the global generate, 208 sections, 230,663 buildings) is in
`tools/knoxmap/KnoxMap/output/SpringfieldMetro` and is good; it does **not** need
regenerating.

### Done and proven

| Area | State |
|---|---|
| Warp, one continuous region, smoothed town edges (aniso <= 1.35) | committed, user accepted |
| Sectioned generate (byte-identical to monolithic), full generate | done |
| Block-by-block build pipeline `tools/metro_blocks.py` (byte-identical to whole-map) | done |
| Farmsteads (knoxbuild/farms.py, vanilla barns via barn_library) | done |
| Suburban houses stay houses (build.suburban_house) | done |
| Vanilla-proportion buildings (knoxbuild/pzscale.py, setting pz_scale) | done |
| Save buffer budget 56 MB (SpringfieldSave.jar = 64 MiB); fitted room estimate | done, rehearsed: no thinning |
| Scale-safe caches, progress logs in every stage | done, rehearsed |
| Gable caps survive a neighbour's ceiling/roof/wall (compose_lots) | done, unit test; **not yet measured on real lots** |
| Audit finds rooms up to 3 cells away; mall atria not shells | done, rehearsal blocks clean |
| Lake resort (Fellows) + fish camp (McDaniel), rural life, street life, zombie density | tools done and unit/test-lot tested; **not yet run on real metro lots** |
| Post driver `tools/post_metro.py` (fixed order, write flags, stamps, state guard) | done, tested |
| Test install `tools/install_metro.ps1` (backup, staged, restore) | tested on a fake folder |
| Worktree self-contained (knoxlots, knoxroute, config, mapping tools copied in) | done |

### Rehearsal results (quarter map, 53,073 buildings, 4 processes)

- Block build: 2 h 52 min, exit OK. Audit: 0 overlaps, 0 floorless rooms, 0 road
  breaks, 0 roomless (after the far-rooms fix), 0 shells (after the atrium fix). 10 buildings on
  roads (4 tiny edge clips; one cluster of big untagged buildings on a paved lot).
- Post steps run once on those lots: place, add_life OK. Restamp +
  curbs 3 h 41 min. Then the "repairs" showed what restamp breaks: 22,161 floorless
  room squares, 15,937 ghost rooms, 2,353 holes between units, 12,409 bedrooms
  without beds. Generator output before restamp had none of the floor/ghost issues.
  add_underground refused (cells rewritten by restamp/repairs).

## Decisions made (2026-11-19 morning)

1. **Restamp is removed.** It was the old map's after-the-fact swap of generated
   houses for vanilla designs and it caused the ghost rooms, floorless squares and
   holes. Instead **vanilla houses are stamped at build time**, the same way vanilla
   barns already are (user: "YES").
2. **The repair/cleanup steps that only clean up after restamp go too**
   (fix_building_gaps as a fixer, fix_room_only_squares, drop_empty_rooms,
   fix_room_floors, add_missing_beds, drop_ghost_rooms, trim_room_overlaps,
   add_rooms, clear_orphans). They may stay as **read-only checks** that stop the
   run if they find anything (each has --check); a finding means a source bug.
3. Underground chain runs right after add_life (committed 351d124). Re-check it is
   still needed early once restamp is gone (it refused cells other tools rewrote).
4. Process limit stays 4 until the user changes it.
5. Large untagged buildings (~1,900 over 1,000 m^2 become giant houses): **not
   decided** - ask the user (proposal: commercial/paved ground -> warehouse/shop,
   residential -> flats).

## Next steps, in order

1. **Vanilla houses at build time** (not started; no code written for it yet):
   - Cut vanilla houses from the library into building files, as
     `tools/vanilla_barns.py` does for barns (library: `output/vanilla_library`,
     3,100 kind "house" entries with `front` = door side N/E/S/W, footprint,
     storeys, rooms). Write e.g. `output/vanilla_library/houses/` + index.json with
     the ground outline and the front side. z >= 0 only (no vanilla basements).
   - In knoxbuild/build.py, where the barn library is applied (search
     `barn_library`, `choose_fitting`, `farm_made["vanilla barn"]`), add a house
     library for detached house plots (not attached, not flats, pzscale class
     "house"): `presets.choose_fitting` among houses whose front faces the plot's
     street side (the job's street_side), min fill ~0.6, never rotated. Plots
     nothing fits keep the generated house. A setting, e.g. house_library, passed by
     generate_metro/metro_blocks like barn_library; part of the plan hash.
   - Keep the random stream unchanged (as farms.py and suburbs did) and the block
     and whole-map paths byte-identical; add tests.
   - Measure on one rehearsal block: share of houses that got a vanilla design,
     audit clean, beds/floors present (vanilla designs bring their own).
2. **Remove restamp_city and the restamp-only cleanup steps** from tools/post_metro.py
   and docs/METRO_REBUILD.md; keep fix_building_gaps/fix_room_floors/
   add_missing_beds/drop_ghost_rooms as --check gates that fail the run on any
   finding (driver must parse their counts; their --check exit codes need checking).
   Curbs/sidewalks were restamp's second phase: decide if KnoxMap's own curbs are
   enough or keep a curbs-only step (check what restamp_city's curbs phase adds).
3. **One rehearsal of the changed parts only**: one block (layout, compile, audit
   with gable/bed/floor checks), then the post steps on it
   (place -> lake/rural/street/stations/spawns/density -> final audit). Use
   `--archive-state` first (R1).
4. Settle the open decisions (large untagged buildings, process limit, town edges).
5. **The build, once**: tag the commit; `tools/metro_blocks.py --room-solver 1
   --max-procs 4` on SpringfieldMetro; then `tools/post_metro.py --archive-state`
   with SPRINGFIELD_LOTS/SPRINGFIELD_MOD set to the worktree output
   (`output/metro/Springfield, Missouri/media/maps/Springfield, Missouri`) and
   SPRINGFIELD_REBUILD=1; final audit.
6. Test install (`tools/install_metro.ps1 -Apply`, game closed), then the in-game
   checks, merge to master, and remove the old map and the build leftovers.

## Known traps (do not relearn these)

- **Code edits during a run** stop metro_blocks ("code changed during the run");
  its pool workers reload files. Commit, then run; don't edit what a run uses.
- **Post state outside the lots** (output/restamp, output/fix, output/audit,
  output/metro/post): post_metro refuses another lots folder's state; use
  --archive-state. The rehearsal's state is still there now.
- **Write flags**: several tools exit 0 having done nothing without --live/--write/
  --apply/--lua; post_metro.FLAGGED and tests/test_post_metro.py guard this.
- **Rooms live in the north-west cell** of a touching building group, up to 3 cells
  away; any per-cell tool must look that far.
- **RAM**: another project's builds on this PC (RemedyUI cargo) took RAM to 0 GB
  overnight; check free RAM > 20 GB before a run.
- The main checkout's `output/` is empty (cause unknown); nothing should read it.
- Free space on C: swings by 100+ GB on its own; post_metro stops under 30 GB.
- The watchdog script (session scratchpad) needs every process's CPU, not only the
  repo's: pool workers' command lines don't name the repo.

## Timing (4 processes)

- Block build, full map: ~9-12 h (compile + audit are the long pole, ~10 blocks/h).
- Restamp + curbs would have been ~40 h; removing restamp removes most of that.
- The rest of the post pipeline on the quarter map was minutes per step; full map
  a few hours.

## Scratch to clean up at the end

Deleted 2026-11-20 (user's decision): `output/metro/rehearsal`, `output/metro/postrehearsal`,
`output/metro/post`, `output/restamp`, `output/fix`, `output/audit`, the old map's
KnoxMap outputs (SgfBattlefield, SgfCaverns, SgfStrafford, SpringfieldMO_Square) and
the old `mod/SpringfieldMO_Square` package. `tools/metro_remap.py` now reads every old
satellite sheet from `tools/metro_remap_places.json` (checked: run on the pre-rebuild
Lua from git it rebuilds `output/metro/remap_coords.json` exactly). Still to clean
at the end: the session scratchpad. The generated map
`tools/knoxmap/KnoxMap/output/SpringfieldMetro` is needed for the build; delete it
after the merge.
