# Springfield metro rebuild: blueprint

Branch `rebuild-metro`, worktree beside this checkout (`springfield-pz-metro`). The worktree was later folded in (`tools/fold_metro_worktree.ps1`).
Nothing in this rebuild writes to the game folder (`Zomboid\mods`, the Workshop
folder) until a test build is asked for. Everything runs inside the worktree.

## Why

The patched map carries KnoxMap's early mistakes: shells, orphan pieces,
roomless buildings, credit lettering, and towns stitched to the city's edges as
unconnected squares (packed in list order, not where they are). Patching each
fault found the next. This rebuild generates the region once, in one frame,
with every lesson below built into the pipeline and checked by gates.

## The region: one continuous map

- **The city keeps its frame exactly.** It uses the same projection as `SpringfieldMO_info.json`:
  - bbox S 37.0887889, W -93.4132228, N 37.2769839, E -93.1784958
  - UTM, rotated 1.3131578° about the city canvas centre
  - 1 m/tile, canvas 21000×21000
  - City canvas tile (0,0) is world tile (40960,39936), lot cell (160,156).

  So every hand-built coordinate inside the city stays valid: the Square, the mall, the Underground, cave legs, signs, legends and pins. Battlefield and the east edge of Republic and the SE edge of Willard lie inside this box, so they stay at 1:1 as part of the city. Battlefield was duplicated as a satellite before; it is not a separate town any more.
- **Outside the city canvas the ground stays 1:1; only the towns shrink.** The warp (`warp: discs`) is defined in city-canvas tile space, as (x, y) tiles from the canvas corner. The values below are the ones `tools/metro_region.json` holds (written by `tools/make_metro_region.py`, read through `tools/metro_warp.py`); tools always read that file and never hard-code them. See **Final warp parameters** below for why the first draft's compressed background was dropped and how the band was chosen.
  - **Countryside:** the identity, like the canvas, off the towns' zones. Real ground between the city and the towns keeps its real size.
  - **Towns** (Nixa, Ozark, Republic, Willard, Strafford, Rogersville): each is a disc round its real centre (the centre stays where it is). Inside radius `R` the map is a similarity at `s = 0.5` (`town_scale`), so the town's core comes out half size and isotropic. A band out to `Z = R + D`, `D = 9.5·R` (`band`), takes the map back to the identity radially: map radius `r·g(r)`, `g = s·(1/s)^P(t)`, `t = ln(r/R)/ln(Z/R)`. A radial band has no shear and no turn.
    - `P` is the C2 **plateau profile** (`profile`, `metro_warp.Profile`): its slope `P'` is flat over the middle of the band and rises and falls by smoothsteps over the first 0.1 and the last 0.2122 of it, in log radius. So the map is C2 with no crease at the disc's edge or the zone's, the shrink is spread evenly in log radius (the band widens with the distance from the town: ring roads stay rings, fields stay fields), and the long outer ramp holds down the radial stretch where `g` nears 1.
    - The ratio of singular values in the band is `1 + ln 2 · P'(t) / ln(Z/R)` and neither it nor the largest singular value depends on `R`, so `make_metro_region.py` tunes `band` and the outer ramp once (`tune_profile`): the least band whose profile stays under the targets, ratio ≤ 1.35 and largest ≤ 1.25 (0.0005 under each).
    - `R` is the town's 1993 built-up radius (`R_cap`: Nixa, Ozark, Republic 2000; Willard, Rogersville 1500; Strafford 1200 tiles), cut so each zone keeps 100 tiles (`canvas_gap`) off the canvas and 100 (`zone_gap`) off every other zone and off the Caverns crop; two zones that would touch share the room in proportion to their caps. The wide band therefore makes the half-size discs small beside the canvas: R = Nixa 394, Ozark 394, Republic 540, Willard 293, Strafford 479, Rogersville 1033 tiles (last round, band 2.2: Nixa 1293, Ozark 1293, Republic 1773, Willard 962, Strafford 1200, Rogersville 1500). The zones reach Z = Nixa 4137, Ozark 4137, Republic 5670, Willard 3076, Strafford 5030, Rogersville 10846 tiles from the centres.
    - `core_latlon` (the old sheet's real box, Ozark's trimmed to N of 37.0) decides which town a place belongs to (`town_index`, after the disc and inner band where `1 − P ≥ 0.5`); the warp itself uses the centre and `R`.
    - `world_box` is the box of the tiles drawn as that town (`town_at_world`, at least 75 % of them), clear of the city canvas and of the other towns' boxes (Nixa and Ozark are split on one line); `disc_world_box` is the half-size disc alone. The loot-map crops, spawn regions and `lots_target.towns()` use `world_box`, so they follow the json when it is rewritten.
  - **Fantastic Caverns** (37.283..37.2935, -93.366..-93.351) is a fixed crop at scale 1.0 on identity ground; no zone reaches it.
  - **Hard checks, all on a 25-tile grid over the whole region (real ground and map tiles):**
    - `det J > 0.15` everywhere (no folds)
    - largest singular value of `J` ≤ 1.25 (no ground stretched beyond 1.25× real size), ratio of singular values ≤ 1.35
    - the canvas is exactly the identity; town images do not overlap each other, the canvas or the Caverns
    - `f` is invertible (inverse within 0.01 tile)
- **What gets warped.**
  - Roads, rails, water and areas are densified (vertex every ≤ 20 m) on every segment that reaches a zone and then warped vertex by vertex, so they stay connected through the town bands.
  - Buildings move by centroid only. The footprint keeps its shape at `clip(smallest singular value of J at the centroid, 0.7, 1.0)`: 0.7 in a town's disc, rising toward 1.0 (unchanged) across the band; grown to a 9 m short side if smaller. Overlaps are dropped largest-first, the same as `tools/make_satellites.py`.
  - Rasters (landcover, elevation, spawn density) are sampled through the inverse warp, so a forest stays where its roads are.
- **Region bounds.** The box round the canvas, each town's image out to 1500 real tiles (`include`) beyond its 1993 built-up radius (`R_cap`, or the disc if larger) and its real core box, and the Caverns crop, plus 512 tiles, with its corner snapped down to lot cells. It must stay clear of vanilla KY (cells 0..77 × 0..62) and the RV Interior ring (87..97 × 46..49), and keep x and y ≥ 98.
  - Its size is set by where the towns really are (Republic 5.8 km west of the canvas, Willard 2.8 km north, Rogersville 11 km east, Ozark 7.3 km south), since the ground between them and the city is 1:1. The zones reach further than the region on the far side of a town; that real ground is warped but not drawn.
  - KnoxMap draws the region on `knoxmap_canvas` (46200 × 39000 tiles: the box rounded up to whole 300-tile KnoxMap cells, stored explicitly) from `region_world`'s corner, so the compile makes ceil(46200/256) × ceil(39000/256) = 181 × 153 lot cells.
  - `region_cells` / `region_world` cover that whole canvas: `[122, 131, 303, 284]` / `[31232, 33536, 77568, 72704]` (x1, y1 exclusive), about 46.3 × 39.2 km. `tools/place_metro.py` refuses a region narrower than `knoxmap_canvas` and any compiled lot outside `region_cells`.
  - The city canvas still starts at lot cell (160, 156): `region_cells` x0, y0 = (122, 131) is the KnoxMap project's tile (0, 0) (`lots_target.project_origin()`).

### Final warp parameters (tools/metro_region.json)

From the json's `notes`, `tradeoff` and `checks` (measured on the full 25-tile grid over the region):

| Parameter | Value | Why |
|---|---|---|
| `warp` | `discs` | the blueprint's compressed background `b = q + k·(p − q)` cannot meet the ratio limit round a half-size town beside the canvas: on the round-1 json (k 0.55, linear blend) the ratio reached 33.6 and the largest singular value 4.2, with 30–70 km² per town over the limits |
| `town_scale` `s` | 0.5 | half size, isotropic, as planned |
| `profile` | plateau, `ramp_in` 0.1, `ramp_out` 0.2122 | C2; the inner ramp keeps the disc's edge smooth, the outer ramp is fitted to the band |
| `band` (D / R) | 9.5 (Z = 10.50 R) | the least band (to 0.001) whose profile stays under ratio 1.35 / largest singular value 1.25 |
| `R` per town | Nixa 394, Ozark 394, Republic 540, Willard 293, Strafford 479, Rogersville 1033 | caps cut so the zones clear the canvas; Nixa and Ozark (8378 tiles apart) share the room between them |
| `canvas_gap`, `zone_gap` | 100, 100 tiles | zones clear of the canvas, each other and the Caverns crop |
| `include` | 1500 tiles | real ground round each town's built-up radius the region must hold |
| Caverns | scale 1.0, identity ground | no zone reaches it |
| det J min | 0.250 | gate is > 0.15 |
| largest singular value | 1.2495 | gate is ≤ 1.25 (last round 1.508, gate 1.6) |
| singular value ratio max | 1.3493 | gate is ≤ 1.35 (last round 1.894, gate 2.0) |
| inverse error | 1.0e-11 tile max | gate is 0.01 |
| canvas | 46200 × 39000 tiles, 1.80 G tiles | last round 43800 × 36900, 1.62 G tiles |

**The trade-off.** The targets cannot be met with last round's half-size discs. Beside the canvas (Republic, Willard) or each other (Nixa, Ozark) the zones have only 3.2 R of room at last round's R, and a radial band of Z/R cannot do better than ratio 1 + ln 2 / ln(Z/R) even with an ideal flat profile; the largest singular value alone needs ln(Z/R) ≥ 1.1. Not even the best possible warp of any kind does it at that R with the centre fixed: the conformal modulus of the ring between a half-size disc and the canvas bounds the ratio at about 1.38 for Republic and Willard (1.35 for Nixa). A wider band in the same room means a smaller disc, so the targets are met by cutting R. Narrower bands keep bigger discs (`make_metro_region.py --tune` prints this table; the targets `TARGET_ANISO` / `TARGET_SIGMA` set the band):

| band D/R | Z/R | outer ramp | ratio max | largest max | Nixa | Ozark | Republic | Willard | Strafford | Rogersville |
|---|---|---|---|---|---|---|---|---|---|---|
| 2.2 (last round's band, best plateau profile) | 3.20 | 0.3385 | 1.763 | 1.545 | 1293 | 1293 | 1773 | 962 | 1200 | 1500 |
| 3 | 4.00 | 0.3052 | 1.627 | 1.448 | 1034 | 1034 | 1418 | 769 | 1200 | 1500 |
| 4 | 5.00 | 0.2775 | 1.531 | 1.379 | 827 | 827 | 1134 | 615 | 1006 | 1500 |
| 5 | 6.00 | 0.2581 | 1.471 | 1.337 | 689 | 689 | 945 | 513 | 838 | 1500 |
| 6.5 | 7.50 | 0.2377 | 1.414 | 1.296 | 551 | 551 | 756 | 410 | 671 | 1446 |
| 9.5 (tuned) | 10.50 | 0.2122 | 1.349 | 1.250 | 394 | 394 | 540 | 293 | 479 | 1033 |

Optimised warps that also move the towns toward the city and turn the countryside (ADMM on a B-spline displacement field) were tried: at last round's R they reach about ratio 1.6–1.7 / largest 1.36, with turns of 20° and towns moved up to 1.8 km, so they were not adopted.

**Memory and disk.** Sections are 3000-tile squares (about 1 GB each, whatever the canvas), so a bigger canvas means more sections, not bigger ones: 208 sections (last round 195). The full-size bitmaps the sections write into take 21.9 GiB on disk (last round 19.6 GiB). If the warp is retuned, `make_metro_region.py` rewrites the file and its `notes`; this section must follow them, and so must the Lua constants that `tests/test_remap_constants.py` and `tests/test_loot_map_bounds.py` check (`py -3 -I tools/metro_remap.py --table`). Town centres and bus stops sit in the half-size discs, so they move only if a disc stops holding them; the region box, the loot-map crops and the region cells move with the band. `metro_remap.py` reads the old satellite sheets' KnoxMap output from the main checkout; for a sheet whose output is gone it reads `tools/metro_remap_places.json` (the real places of the old map's hand-placed tiles on that sheet and each town stop's real centre road, frozen from a run with every sheet on disk; they do not depend on the warp).

## One map, not pieces

- **One generate**, under one projection. Buildings and compile are parallel inside, through KnoxMap workers and banded Rust compile.
- **Sectioned generation.** The region (1.80 G tiles on the 46200 × 39000 KnoxMap canvas, 4.1× the city) is too big to raster in one pass on this machine (about 16 GB free; a job stays under ~8 GB and 6–8 processes). `tools/generate_metro.py` therefore generates it in sections of the one `knoxmap_canvas`, every section under the same anchored projection and warp, and writes one standalone project (`SpringfieldMetro`, worldOrigin 0,0). Sections are a memory measure only: they share the projection and canvas, so they leave no seam and nothing downstream sees them. The compile is likewise banded (`tools/compile_bands.py`, a few lot rows per band).
- **No `stitch_satellites`, `rebase_origin` or `shift_world`.** The output is placed straight into the live frame.
- **The paper map, `streets.xml`, the spawn-select picture and the loot maps all come from the one region.** There are no inset squares at the edges.
  - Spawn regions stay per town: Springfield, Nixa, Ozark, Republic, Willard, Strafford, Rogersville, with Battlefield as part of the Springfield spawns.
  - Each region's points come from that town's real homes.

## Lessons built in (each one is a gate, not a hope)

1. **Every building has rooms.** Every square that has a floor and walls belongs to a room in its cell's header, and the pack carries the room id. A square under a roof but outside every room is an error.
2. **No shells or fragments.** A wall, floor or roof piece not inside or touching a room (±1 square, same level; ±3 squares on any lower level) is an orphan. Clearing keeps fences, props, rail, sewer, curbs and stairs-down.
3. **No credit lettering** on the ground. It is switched off in the generator, not cleaned up afterwards.
4. **Houses come from the vanilla library**, stamped at build time: `tools/vanilla_houses.py` cuts them, knoxbuild's setting `house_library` puts one on each detached house plot it fits, facing the street (restamp is gone).
5. **Starts are in homes:** a bedroom or living room, on a clear indoor floor square, in the right town.
6. **No duplicated header rooms**, and **no ghost rooms over lawn** (`drop_ghost_rooms --check` gates it).
7. **Parking density** stays at the generator's 1.0. The vehicle-zone patch in `SpringfieldSave.jar` keeps load times down.
8. **The mall** uses two sign tilesets of at most 512 tiles each.
9. **The Square** is the 1993 Halprin layout, with custom models, and the fountain is a water source.
10. **Period:** July 1993. The Zenith plant and the large 1993 sites (`output/fix/big_areas_osm.json`) are rebuilt as buildings with rooms.
11. **Labels read ", MO"**, and the RV Interior compatibility shim stays.

## Pipeline (ordered)

| # | Step | Tool |
|---|------|------|
| 1 | Warp + anchored projector | `knoxmap/.../generator/warp.py`, `tools/metro_region.json` |
| 2 | Generate (one region) | `tools/generate_metro.py` (no HTTP install, explicit placement) |
| 3 | Buildings (room solver on) | `python -m knoxbuild`, or block by block after finalize: `tools/metro_blocks.py` (12 × 12 lot-cell blocks, downtown first; global plan, prewarm and finish, per-block layout, compile and audit). Countryside farms: `knoxbuild/farms.py` (farmhouse, barns, sheds; silos left out; no flats in open country); suburban houses: `build.suburban_house` keeps an untagged, house-sized (≤ 300 m², under 2.5:1), not-three-storey building in a residential area or none a house rather than the footprint roll's flats (setting `suburb_houses`); vanilla barns stamped where they fit once `tools/vanilla_barns.py` has cut them into `output/vanilla_library/barns` (both drivers pass `barn_library`) |
| 4 | Compile (Rust, banded) | `tools/compile_bands.py` (per block under `metro_blocks.py`) |
| 5 | Place into live frame (lot rename only) | `tools/place_metro.py` |
| 6 | Life zones | `tools/add_life.py` (live frame; forage zones and town chickens, the farm livestock is 11c's) |
| 7 | Mall, Square | `build_mall.py`, `make_mall_signs.py`, `make_square_props.py`, `build_square.py` |
| 9 | Gates (read only, `--check`; any finding fails the run - a bug at its source) | `fix_building_gaps`, `fix_room_only_squares`, `drop_empty_rooms`, `fix_room_floors`, `add_missing_beds` |
| 10 | Underground + caves (runs right after 6, before 7: it round-trips its cells through knoxlots and refuses cells the mall or Square rewrote) | `add_underground`, `add_deep_leg`, `add_cave_links`, `cave_squares` (writes `output/restamp/cave_squares.json`; before `pentagram`), `pentagram`/`add_breaches`, `vanilla_camps`, `cave_caverns`, `cave_walk` |
| 11 | Gate | `drop_ghost_rooms --check` |
| 11b | Lake sites: Fellows Lake Lodge & Marina (lodge, 22 cabins, marina, campground, beach) and the McDaniel Lake fish camp, from vanilla buildings | `tools/add_lake_resort.py` (every `tools/lake_*.json`; after the gates) |
| 11c | Rural life: fields, fences and gates, B42 livestock (Ranch zones), farmyards, roadside stands, ZombiesType zones by room | `tools/rural_life.py` (after the lake resort, 11b; see `output/metro/BUILD_PLAN.md` section 8) |
| 11d | Street life: litter, dumpsters and bins, benches (bus stops, walks, parks), payphones, post boxes, hydrants, street lights, yard clutter and missing porch lights, at the densities measured on vanilla Kentucky's downtown, strip and residential blocks | `tools/street_life.py` (after rural life, 11c; see `output/metro/BUILD_PLAN.md` section 8) |
| 12 | Town services, at least three gas stations per satellite town, four Springfield fuel districts, and four rural highway truck stops, starts, signs, A-Life sites | `town_stations`, `move_starts`, sign tools, `gen_sites`/`verify_sites` |
| 12b | Zombie density: every chunk's density byte (the lot header's last 1024 bytes, the only per-map density the game reads) set to vanilla Kentucky's distribution for its kind of place (downtown, strip, industrial, residential, farmstead, country house, road, forest, open, water, mall, school, prison, military, hospital, motel), through a smooth noise field so hot spots and quiet patches clump as vanilla's do; the lake sites' density rects stay a floor. town kinds follow the vanilla town each place stands for: downtown Springfield as Louisville's busy core, the rest of the city easing to West Point, Nixa/Ozark/Republic/Rogersville as Muldraugh, Willard/Strafford as Rosewood (the earlier flat city boost was two to four times vanilla's busiest and was removed 2026-12-05) | `tools/zombie_density.py` (last lot writer: after the lake resort, rural and street life and `town_stations`, the last step that adds rooms; see `output/metro/BUILD_PLAN.md` section 8) |
| 13 | Final audit vs vanilla sample, by section | `audit_map.py` + section reviewers |

Steps 6 onward run on `SPRINGFIELD_LOTS` = `output/metro/Springfield, Missouri/media/maps/Springfield, Missouri` inside the worktree. The map folder carries the shipped mod's name, `Springfield, Missouri`, and `place_metro.py` writes its `map.info` exactly as the shipped one (`title=Springfield, MO`, `fixed2x`, `description`, `zoomX/Y/S`; no `lots=` line).

### Where the tools write (tools/lots_target.py)

- On the metro map (`tools/metro_region.json` present) every post tool resolves its folders through `tools/lots_target.py`:
  - `SPRINGFIELD_LOTS` is required; unset, the tool exits `REFUSED` before reading or writing anything. There is no fallback to the installed Workshop map.
  - `SPRINGFIELD_MOD` is required by the tools whose job is the mod folder (sign, mall, Square and props tools, `sync_mod.py` when copying). Optional side copies (`SpringfieldCheese.lua`, `SpringfieldCars.lua`, the server spawnregions) are skipped when it is unset; `sync_mod.py` copies them later.
  - A lots or mod folder inside the game folders (`~/Zomboid`, any Steam `workshop` or `common\ProjectZomboid`) or inside the main checkout is refused, from the environment or from `--lots` / `--mod-root`. `SPRINGFIELD_MAIN` names that checkout when this copy is not a git worktree of it.
  - Map labels (`add_underground.py`, `make_springfield_signs.py`) go only into live-frame annotation files (`SPRINGFIELD_LOTS`, the mod's map copies), never the KnoxMap project's copy, which is in project tiles.
  - `osm_areas.py` needs `SpringfieldMetro`'s own OSM cache (`--old-caches` to use the old maps' caches).
  - `rebase_origin`, `shift_world` and `make_satellites` refuse (`stitch_satellites` and `generate_satellites` are deleted).
- `tests/test_lots_target.py` runs every tool's target resolution with the variables unset and checks each refuses.
- Spawn regions: Springfield (Battlefield included), Nixa, Ozark, Republic, Willard, Strafford, Rogersville. There is no `spawn_battlefield.lua`; its starts are Springfield starts (`write_town_spawns.py`, `move_starts.py`).

## Done means

- Every gate above passes on the whole region, and the audit's per-building numbers sit within the vanilla sample's range.
- Section reviewers find no shell, hole or missing wall in their section.
- Battlefield, Nixa, Ozark, Republic, Willard, Strafford and Rogersville are reachable by their real roads from the city, with no seams at the blend bands.
