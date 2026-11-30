# Map size plan: smaller on disk than RealUSA

Goal (user, 2026-11-22): the installed Springfield map takes less disk than
RealUSA (workshop 3829712469), which is **7.62 GB** in total. Ours is **24.9 GB**.

**Corrected 2026-11-23** (docs/METRO_HANDOFF.md, installed-map review, item 5): the game does not grow left-out ground from the biome maps. A chunk with any empty ground square is wilderness from noise, with edge sprites laid on our paving, random trails and tree thinning. The packing stays as it is; `WorldGenOverride.lua`, two patches in `SpringfieldSave.jar` and `SpringfieldNoBlend.lua` make the game grow our land there (Real USA's way). Step 5 below is still owed.

**And 2026-11-23, the first in-game test:** a chunk grown that way first loses every level but the ground (`genRandomChunk`: `setMinMaxLevel(0, 0)`), so option B as packed took the roof off 95 % of the buildings. The rule now: nothing is left out of a chunk that holds a roof, a storey or a cave (`pack_ground.levels_mask`, `tools/whole_chunks.py`). It costs 0.34 GiB on this map (6.94 GiB installed).

## Measured (2026-11-22)

| | RealUSA | Springfield (this build) |
|---|---|---|
| Cells | 72,000 | 27,693 |
| Lotpacks | 5.61 GB | 24.23 GB |
| Lotheaders | 0.41 GB | 0.47 GB |
| Median lotpack | 38 KB | 906 KB |
| Ground squares stored, median cell | 1,341 of 65,536 | 65,536 of 65,536 |
| Whole mod folder | 7.62 GB | 24.9 GB |

- Vanilla KY stores every square too (median 1,049 KB per cell). Our cost per
  cell is vanilla's; the size is the cell count.
- RealUSA stores whole 8x8 chunks wherever something is built and leaves the
  other chunks out; some cells are empty files. Build 42's world generator
  (`zombie/iso/worldgen`, `media/lua/server/WorldGen`) makes the ground of the
  chunks that are not stored, from the map's `maps/biomemap_X_Y.png`
  (256x256, grey levels per `media/lua/server/metazones/BiomeMapConfig.lua`:
  forest kinds, farm, town, water; they also set the foraging zones). Vanilla
  ships 4,914 biome maps; we ship none.
- Our map, sampled on 600 cells: what keeps a chunk from being plain natural
  ground is crops (`vegetation_farm_01`, 38%), roads (26%), fences (17%) and
  rooms (12%).

| Option | Lotpacks | Whole install |
|---|---|---|
| A. Leave out chunks of natural ground only (RealUSA's way) | ~8.4 GB | ~9.1 GB, **over** the target |
| B. Also leave out plain natural squares inside the chunks kept (16.5% of squares stay) | ~4.9 GB | ~5.6 GB, **under** the target |

"Plain natural" = level 0, no room, and only `blends_natural_01`,
`blends_grassoverlays_01`, trees (`e_`, `jumbo_tree`, `vegetation_trees`),
foliage, ground cover and bushes. Water (`blends_natural_02`), crops, roads,
fences and everything built stay.

## Rehearsed (2026-11-22, hub, copies of the lots)

- 300 random cells packed: lot files 0.2587 of their size, **6.39 GB for the whole
  map** with biome maps (~6.6 GB installed). Level-0 squares left out: 84.1%.
  The ring of ground kept is round buildings and fences only (no generated tree
  outside a door); a ring round roads and fields too gave 7.20 GB, none 5.97 GB.
- 200 cells (a downtown block, a rural block) audited before and after packing:
  the same findings both times, and --check clean; a second --write skips every cell.

## Plan

1. **Biome maps.** A tool writes `maps/biomemap_X_Y.png` for every cell from
   the KnoxMap project's landscape and vegetation bitmaps (forest -> the forest
   kinds, fields -> farm, towns -> townhouse, water -> water), in vanilla's grey
   levels. About 30 MB. Unit test: known bitmap colours give the config's pixel
   values.
2. **Ground packing, the last writer.** A post step after zombie density and
   before the final audit leaves out plain natural squares (option B), and the
   whole cell's squares where nothing else stands. It is an encoding of the
   finished map, not a repair: it changes no tile that stays. The ledger allows
   it only to remove squares that are plain natural by the list above; anything
   else stops the run. Unit tests on a synthetic cell: kept squares are
   byte-identical, removed ones were all plain natural.
3. **Audit and gates.** The final audit and the gates read a missing square as
   generated ground (not a hole, not a road break). New gate: the install's
   size on disk must be under RealUSA's 7.62 GB, or the run stops.
4. **Hub rehearsal on one slice** (a rural and a town section): measured size,
   audit clean, the packing's checks clean.
5. **In-game proof (G checks, needs the user's go for a test install):**
   - the game fills both left-out chunks and left-out squares inside kept chunks
     (no black holes, no void to fall through);
   - generated ground meets our ground without seams (`worldgen/blending`);
   - foraging, zombies and vehicles behave in generated ground;
   - load time and frame rate are no worse than now;
   - a save and reload keeps the ground.
6. **Full build** with the packing step; the size gate and the final audit
   decide.

## Fallback

If step 5 shows the game does not fill squares left out inside a stored chunk,
option B is not possible as stated. Then: option A, plus the measured savings
inside kept chunks (one tile per plain square instead of two, fields stored as
crop rows only). Each would be measured on the slice before choosing; the size
gate stays at 7.62 GB.

## Risks

- Generated wild ground will not look like our hand-laid ground (tree density,
  grass mix). The biome maps keep forest where our bitmap has forest and fields
  where it has fields.
- World generation runs as chunks load, which costs CPU while playing.
  RealUSA does the same; step 5 measures it.
- We do not use or depend on RealUSA's Java part (ZombieBuddy) or any of its
  files; only the game's own generator.
