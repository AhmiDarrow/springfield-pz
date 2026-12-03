# Mod and Viewpoint compatibility

## What the map expects

- **Project Zomboid Build 42.22** (`mod.info`: `versionMin=42.22`; checked on 42.22.2)
- **ZombieBuddy** (`ZombieBuddy.jar` in the game folder). Required: SpringfieldMO has `require=\ZombieBuddy` and ships `42/media/java/SpringfieldSave.jar` (ZBVersionMin 2.3.0), which raises the 10 MiB save buffer to 64 MiB.
- **Project Viewpoint** is optional. Shader packs live in the `Zomboid` user folder (`viewpoint-shaderpacks`). The map plays in the plain isometric view with Viewpoint off.

Springfield PZ ships as a **standalone map world**. Enable it together with ZombieBuddy; do not merge cells into Knox Country.

## Project Viewpoint

Viewpoint is optional. The map must load and play in the plain isometric view with no Viewpoint mod installed. Checked 2026-11-15:

- **`mod.info`** requires only ZombieBuddy.
- **`SpringfieldModels.lua`** registers our Viewpoint model packs only if the global `Viewpoint` exists, and wraps the calls in `pcall`.
- **Signs and props** are real 2D sprites in `SpringfieldSigns.pack` and `SpringfieldProps.pack`. The Viewpoint models are extra.
- **Load time.** `PatchVehicleZoneCheck` (package `springfield.savebuffer`) replaces Build 42's `IsoMetaGrid.checkVehiclesZones`. The game drops vehicle zones that repeat an earlier one's x, y, width and height by comparing every zone with every earlier one, once per map folder (`metazoneHandler.lua`). Springfield's 146,571 parking stalls made that about 10.7 billion comparisons, most of a 100-260 second world load (Kentucky's 9,686 stalls: 6 s for all zones). The patch keeps the same zones in the same order in one pass with a hash set, and falls back to the game's method if anything is unexpected. Checked against the game's algorithm on real `Zone` objects: identical result, 0.08 s against 405 s. The log says `vehicle zone check in one pass`.
- **Java.** `SpringfieldSave.jar` keeps its Viewpoint fixes in the package `springfield.viewpoint`:
  - `PatchSolidWallMesh`, the two-sided wall quads;
  - `PatchInteriorSurfacesObjects`, the Interior Surfaces 42.22 call;
  - `PatchProperRoofsOffMap`, the roofs with Proper Roofs loaded. Proper Roofs places the hidden roof halves and gable ends from a table of Kentucky's own squares (`media/properroofs/c_X_Y.txt`), and while loaded it answers Viewpoint's "Roofs built from their tiles" with false near the player. On Springfield it placed nothing (`[ProperRoofs] ... 0 placed`) and Viewpoint built nothing, so every pitched roof stood open on its west and north side (found 2026-11-23). Off the vanilla map's cells the patch hands the roofs back to Viewpoint's builder. The log says `Proper Roofs has no table for this map; Viewpoint builds the roofs here`. Kentucky is unchanged.

  ZombieBuddy scans only `springfield.savebuffer`. `PatchSolidWallMesh` names `viewpoint.world.TileMesh`, so while it sat in the scanned package, a game without Viewpoint threw `NoClassDefFoundError` during the scan. Now `Main` applies `springfield.viewpoint` with `PatchEngine.applyPatches` only when `viewpoint.world.TileMeshes` is loaded. The log says either `Viewpoint found; wall fixes on` or `Viewpoint not loaded; its wall fixes stay off`. That line alone proves nothing: from 2026-11-15 to 2026-11-23 `Main` passed the game's class loader, ZombieBuddy scanned nothing (`Scanned 0 classes in package springfield.viewpoint`) and none of the three patches ran. `Main` passes no loader now; the lines to look for are `Found patch class: springfield.viewpoint.*` and `patching properroofs.Patch_RoofBuilderOff.off`. ZombieBuddy loads Java mods in mod order, so Viewpoint must sit above SpringfieldMO for the fixes to switch on. If it doesn't, they just stay off.

In `springfield.savebuffer`, for the ground the game grows on squares the map leaves out (docs/METRO_HANDOFF.md, item 5): `PatchMapBiome` answers `WorldGenChunk.getBiome` with the biome `sgf_<grey>.` for the map's biome map there (the biomes are in the map folder's `WorldGenOverride.lua`); `PatchPavingAttachments` skips `AttachmentsHandler.attach` on a floor of paving. Both act only off the vanilla map's cells. The log says `generated ground takes its biome from the map's biome maps` and `generated ground lays no edge pieces on the map's paving`.

Rebuild the jar with JDK 17+, targeting Java 17. Viewpoint ships Java 25 class files, so the build compiles against the stand-in in `tools/savebuffer/stubs/` rather than `Viewpoint.jar`. The stand-in is never packaged.

```bash
cd tools/savebuffer && rm -rf classes stubclasses && mkdir classes stubclasses
javac --release 17 -d stubclasses stubs/viewpoint/world/TileMesh.java
javac --release 17 -d classes -cp "$PZ/ZombieBuddy.jar;$PZ/projectzomboid.jar;stubclasses" $(find src -name "*.java")
jar --create --file SpringfieldSave.jar -C classes . && rm -rf stubclasses
```

Then `python tools/sync_mod.py`.

Viewpoint swaps the isometric camera for first/third person. Map implications:

| Concern | What we do |
| --- | --- |
| Vanilla furniture/tiles | Prefer stock B42 tiles so Viewpoint’s 3D model packs cover them |
| Custom map furniture | Invisible in 3D unless a shape/model companion exists (e.g. “Viewpoint Map Mod Furniture”) |
| Incomplete cell layers | Can cause mid/far terrain holes; avoid partial cell overrides; keep cells self-contained |
| Height / roofs | Real OSM heights (KnoxMap) help; keep roofs and outer walls complete for eye-level viewing |
| Multiplayer | Viewpoint is MP-capable; map must still be a normal Workshop-style map mod on the server |

Recommended client load order (then SpringfieldMO last among these):

1. ZombieBuddy
2. Viewpoint (0.1.6.2, Build 42.22 only)
3. 6301 3D models for Viewpoint (PZVoxelStudioViewpoint)
4. Viewpoint - Proper Roofs
5. Viewpoint - 3D Fences
6. 3D Curtains & Blinds (DGVCurtains)
7. Viewpoint: Living Props / Viewpoint - Visible Loot (optional)
8. SpringfieldMO

Leave "Viewpoint - Interior Surfaces" off on 42.22.2 (see below).

The map ships SpringfieldSigns (5921) and SpringfieldProps (5922) and registers their Viewpoint packs from SpringfieldModels.lua.

### Included-mod versions on 42.22.2

- Rolling Hills (Workshop 3815630947, v0.2.25) and Rolling Hills Physics (3817555882) are still versionMin=versionMax=42.21. No official 42.22 build as of 13 Nov 2026. Core Viewpoint terrain relief still works without them. An unofficial stopgap, Viewpoint getObjects Fix (3837103588), rewrites the old PZArrayList call some 42.21 Java addons crash on; it is not from the Rolling Hills author. Prefer waiting for an official 42.22 Rolling Hills update, or test the unofficial fix in a copy of the save.
- Blood FX for Viewpoint (3811472160) is also capped at 42.21. A community 42.22 port is '3d Blood VFX for Viewpoint B42.22 UPDATED BY GLINA' (Workshop 3838353811, same Mod ID ViewpointBloodFX, updated 12 Nov 2026). Disable or unsubscribe the original before enabling the port so the IDs do not clash. The Blood FX - Fixes addon (3813801053) is still marked 42.21.
- Viewpoint - Interior Surfaces (mod id `ViewpointSurface`, Workshop 3814398576, jar 1.3.1.118) breaks interior walls on 42.22.2. It calls the 42.21 signature `IsoGridSquare.getObjects()` returning `PZArrayList` from inside Viewpoint's chunk mesher, and the level's mesh build aborts. Walls go missing inside buildings. Disable it until it is updated for 42.22.
- PoolPit (Workshop 3816856700) fails on 42.22.2 with a `SecurityException` on every tick. It is unrelated to the walls but fills the log.

Playtest checklist after each phase:

1. New save with Springfield map only (iso first). Confirm cells load (no lotheader errors).
2. Same save with ZombieBuddy + Viewpoint + 6301 models + Proper Roofs + 3D Fences + 3D Curtains, then SpringfieldMO. Walk Park Central Square, enter Heer's / a shop / a house.
3. Confirm roads, sidewalks, and building shells visible at mid distance.
4. Confirm loot rooms still resolve (pharmacy loot in pharmacies, etc.).
5. Our own art: the shop posters and the 20 landmark signs should be real 3D meshes with the same lettering as the sprites. Shelves, crates, plants, coolers and house wall art are vanilla tiles now.
6. Roofs: walk around a 30-degree KnoxMap roof (outside and attic). Proper Roofs has no pieces for this map; Viewpoint's own builder closes the west/north halves (`PatchProperRoofsOffMap`). Note any open walls_exterior_roofs_30_* sides.
7. Underground: descend the Kearney warehouse (cell 76_23, z=-1/-2) and one cave mouth (e.g. 28_3, 53_19, 12_83). Watch for terrain relief clipping the stairs or cave.
8. Legends (if the option is on): Subject / Graft should animate on the human rig; Howler on a boar, Snawfus on a deer. Gowrow uses its own reptile mesh on the quadruped pig rig (see `assets/legends/MANIFEST.md`).

## Other mods

Safe by design (standard map API):

- Spawn Selector (named landmarks as starts)
- Elevators (tall buildings ≥5 floors)
- Springfield’s own sign and prop packs ship inside the mod.
- Most loot / vehicle / skill mods (they do not replace map cells)

Watch for conflicts:

- Other **full-world** map mods enabled together (cell ID clashes)
- Mods that keep hidden rooms on their own lot cells. Springfield sits on cells 150..253 x 150..249, clear of the ring beside vanilla Kentucky (cells 0..77 x 0..62) where these usually go
- Tile packs that replace vanilla sheets Viewpoint models assume
- Map-layer merge mods only needed if we later inject into Knox Country

## Map mod contract

The built mod is a single copy at `Zomboid\Workshop\SpringfieldMO\Contents\mods\SpringfieldMO`. KnoxMap Install used to write under `Zomboid\mods\`; that step and its script are gone; test installs use `tools\install_metro.ps1`. Expected pieces:

- `mod.info` / `common\media\maps\Springfield, Missouri\`
- `map.info` (no `lots=` line), `spawnpoints.lua`, one `spawn_<town>.lua` per satellite town, `objects.lua`
- `worldmap.xml`, `worldmap-forest.xml`
- `.lotpack` / `.lotheader` / `chunkdata_*.bin` per cell
- `42\media\java\SpringfieldSave.jar`

Keep the **unique map folder name** (`Springfield, Missouri`, mod id `SpringfieldMO`) so Workshop and local mods never collide.

## Project A-Life [ALIFE NPCS] (ProjectALifeNPCs)

A-Life froze a new Willard start: its car-arrival site search (`VehicleArrivalSites.find`) took 4+ s per try on this map, ran twice per arrival, and the game hung. Springfield ships a fix on our side; A-Life's files and the map data are untouched.

- File: `42\media\lua\server\SpringfieldCompat\ALifeSpringfield.lua` in SpringfieldMO (source copy in `assets\legends\map_bundle`, pushed into the built mod with `python tools\sync_mod.py`). Only acts when A-Life is enabled and the map is "Springfield, Missouri".
- Car arrivals use a table of designated road sites (`M.SITES` at the top of the file: town, x, y, heading, len). Each was checked against the installed lots as street tiles. The nearest site at least 70 tiles from every player and within 170 tiles of the target is used; if none, the car arrival is cancelled instead of searching.
- The new-game A-Life helicopters (meta crewed heli and first helicopter pass) are skipped for the first 24 world hours.
- Safety net: if a car arrival still takes over 1.5 s twice, A-Life car arrivals switch off for that session.
- Log lines start with `[SpringfieldCompat]`; look for `A-Life patch active: ...` after load.
- Wrapped A-Life functions: `VehicleArrivals.prepare/enabled/findSite/siteAdvance/presolveBegin`, `VehicleArrivalSites.find/advance/road`, `HeliNatural.metaLaunch`, `HeliCombatServer.firstPassLaunch`. Re-check these names if A-Life updates.

## [B42] PROJECT RV Interior (PROJECTRVInterior42, Workshop 3543229299)

- RV Interior keeps its RV rooms in its own map folder, `map_distanciado`, on lot cells 87..97 x 46..49 (rooms at tiles 22560..24780 x 12060..12420 and up). The game loads that folder into a Springfield world too; it is the `map_distanciado` row on the world list.
- Before the move to cell 150,150 those cells were inside Springfield. Now they sit northwest of the city in empty ground, and RVs work in Springfield.
- RV Interior treats `x > 22500 and y > 12000` as "inside an RV", which is true everywhere in Springfield. `tools/SpringfieldRVCompat.lua` (client, common only) limits it to the room cells: it replaces the multiplayer global `CheckIfInRV`, and in single player removes the stray "Get Out From RV" right-click entry outside the rooms. It does nothing without the mod. Tested by `tests/test_rv_compat.py`.
