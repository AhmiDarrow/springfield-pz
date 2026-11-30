# Springfield rebuild plan: vanilla feel, Springfield places

Goal: walking Springfield should feel like walking Muldraugh or West Point, but the streets, names and landmarks are Springfield's, and our lore (Legends, papers, caves, Ham Bone Towers, the Square) sits on top. Everything the vanilla map has, we have too. Then we add our own.

Measured 2026-11-15 with `tools/house_survey.py vanilla|realusa|ours` and summarised by `tools/house_survey_report.py` (any building with a bedroom, not cut by a cell edge). Vanilla: 4,121 houses across all of Kentucky. Ours: 101,197 houses across the city and towns. Pack metrics come from 250 random houses on each side.

## 1. What the numbers say

| Measure (median unless noted) | Vanilla | Ours | Feel |
|---|---|---|---|
| Footprint (tiles) | 82 | 209 | Ours are 2.5x too big. They read as warehouses. |
| Perfect rectangles | 18% | 90% | Vanilla houses have L-shapes, bump-outs and porches. Ours are boxes. |
| Outline corners | 6 | 4 | Same point. |
| Storeys | 2 | 1 | Vanilla is compact and two-storey. Ours sprawl on one floor. |
| Rooms on the ground floor | 5 | 10 | Ours are mazes. |
| Gap to nearest house | 9 tiles | 3 tiles | No yards. Houses look packed. |
| Exterior door tiles | 5 | 13 | Too many doors. |
| Windows | 6 | 14 | Too many windows. Walls look like a grid. |
| Bathroom area | 6 | 9 | Too big. |
| Laundry area | 6 | 12 | Too big. |
| Porch room (`emptyoutside`) | 44% of houses | 0% | No porches. |
| Closet | 64% | 14% | No closets. |
| L-shaped or irregular rooms | 42% | 16% | Rooms are all boxes. |
| `storage` / `office` in a house | 1% / 7% | 29% / 25% | Generator filler, not homes. |
| Outdoor lights near the house | 78% | 54% | Fewer porch lights. |
| Mailbox / location props | 43% | 15% | Missing frontage clutter. |
| Room types on the whole map | 517 | 100 | Most vanilla place types are absent. |
| Tilesets in use | 406 | 196 | Half of the vanilla look is missing. |

**RealUSA** (workshop 3829712469, 32,372 houses surveyed) is also built from OpenStreetMap, and it lands on vanilla's numbers:

| Measure | Vanilla | RealUSA | Ours |
|---|---|---|---|
| Footprint (median tiles) | 82 | 84 | 209 |
| Perfect rectangles | 18% | 33% | 90% |
| Outline corners | 6 | 6 | 4 |
| Ground-floor rooms | 5 | 5 | 10 |
| Gap to nearest house | 9 | 13 | 3 |
| Door tiles | 5 | 4 | 13 |
| Porch | 44% | 43% | 0% |
| Room types | 517 | 358 | 100 |
| Tilesets | 406 | 802 | 196 |

RealUSA's room names include vanilla one-offs such as `revpeterwattsbathroom`. That means it stamps real vanilla buildings onto OSM parcels instead of generating them. This is the approach section 2 takes. It also places the branded vanilla stores, curb blends matched to the ground beside the road (it adds its own ground blends), barns, farm accessories and crop tiles. The one place it is weaker than vanilla is closets (28% of houses). It is the proof that this plan works at map scale. We learn from its method only. None of its buildings or tiles are used.

Missing tilesets that carry the vanilla look:

- **Streets:** every `street_curbs_01_blend_*` grass, dirt, gravel and sand blend, the diagonal curbs, `street_trafficlines_curb_*`, `blends_streetoverlays_01`, `street_roadsigns_01`.
- **Houses:** `roofs_accents_01`, `roofs_05`, `roofs_shallow_01`, `walls_exterior_house_low_01` (porch half walls), `fixtures_railings_01`, `fixtures_fireplaces_01`, `walls_interior_bathroom_01`, `walls_garage_01`.
- **Wear:** `overlay_grime_floor_01`, `overlay_blood_*`, `d_wallcracks_1`, `d_trash_1`, `d_floorleaves_1`, `fencing_damaged_*`, `overlay_graffiti_*`, `trash_walls_01`.
- **Yards:** `vegetation_ornamental_01`, `vegetation_gardening_01`, `vegetation_farming_*`, `location_farm_accesories_01`.
- **Brands:** `location_shop_greenes_01`, `location_restaurant_spiffos_01..03`, `location_restaurant_pileocrepe_01`, `location_restaurant_seahorse_01`, `location_restaurant_pie_01`, `location_shop_bargNclothes_01`, `location_hospitality_sunstarmotel_*`, `location_business_bank_01`, `location_community_police_01`, `location_shop_mall_signs_*`, `location_trailer_02`.

We already use a little of `gas2go`, `fossoil`, `zippee` and `pizzawhirled`, but only as wall tiles on generated boxes. Vanilla uses them as whole buildings with forecourts.

**Root cause.** KnoxMap stretches each OSM footprint into a rectangle, splits it into rooms of about 56 tiles, and furnishes those rooms. Later passes (`map_sense.py`, `polish_house_lots.py`, `fix_building_gaps.py`) patch the result. Patching cannot turn a 209-tile box into a vanilla house. The houses have to be replaced, not tuned.

### Placement, learned from vanilla and RealUSA

Measured with `tools/placement_study.py` on 120 random house cells per map.

| | Vanilla | RealUSA | Ours |
|---|---|---|---|
| Curb tiles per cell | 1,575 | 1,647 | 555 |
| Sidewalk and patio paving per cell | 1,655 | 2,335 | 550 |
| Houses with no curb within 13 tiles | 24% | 6% | 82% |
| House front to curb (p10 / median / p90) | 0 / 6 / 9 | 2 / 4 / 7 | 0 / 6 / 11 |
| Front door on the street side | 76% | 73% | 84% (only the houses near a curb) |
| Uses of the most repeated design per ~5,000 houses | 39 | 260 | 12 |
| Repeated designs given a second siding | 17% | 10% | 5% |

What we take from this:

1. **Curb every street, and add sidewalks in town.** Our streets have a third of vanilla's curbs, and four of five houses have no curb in sight. This, more than anything else, is why our streets feel unfinished. Vanilla and RealUSA put a plain curb against sidewalks and lots, and a grass blend (`_blend_dark_grass` or `_medium_grass`) where the ground beside the road is open grass.
2. **A front yard of about 4 to 6 tiles**, with the front door facing the street on three houses in four. Downtown stays at 0, right on the sidewalk.
3. **A small pool of good designs, used again and again.** Vanilla and RealUSA both repeat their best houses many times. RealUSA's most used house is 4% of a town. Ours are all one-offs, and it shows. The answer is a curated library, not more variety from the generator.
4. **Repainting is optional.** Both maps rarely give a repeated design a second siding. We will repaint lightly, per block, so the reuse is less obvious in the 1:1 city.

## 2. The approach: stamp real vanilla buildings and lots

`polish_house_lots.py` already stamps a shed copied from the vanilla map. This plan scales that idea up.

1. **Vanilla lot library** (`tools/vanilla_library.py`). Read every vanilla lotheader and lotpack. Cut out each building **with its lot**: porch, driveway, fence, mailbox, yard lights, hedges, garden, shed. Record per entry:
   - kind, from room names (house, trailer, farmhouse, barn, gas station and brand, Spiffo's, store type, and so on);
   - footprint and lot size;
   - **front side** (N/E/S/W), taken from the side with the front door and the porch;
   - storeys, room list and tile families.

   PZ buildings cannot be rotated, so we pick by front side instead of rotating. Kentucky has 4,121 houses that face every direction, which is plenty of choice.
2. **Parcel reader.** For each Springfield building we keep its centroid, its street and which side of the street it faces (from the road tiles already in the lot), and the free ground around it, measured up to the neighbours and the road.
3. **Restamp pass** (`tools/restamp_lots.py`), run in place on the finished Workshop map, like the other post-install tools. It:
   - clears the generated building and its yard;
   - stamps a library entry whose front faces the street and whose lot fits the parcel;
   - keeps roads, terrain, water, caves, the underground, Legends sites, signs and landmarks untouched (see section 6);
   - rewrites the header rooms and buildings, then runs the existing repairs (`fix_room_only_squares`, `drop_empty_rooms`, `fix_room_floors`, `add_missing_beds`).

   We do not regenerate the city. The rebuild has to keep all the post-install work.
4. **Variety.** The same vanilla house reused about 25 times across 100k parcels is fine: vanilla repeats its houses too. On top of that, each neighbourhood block swaps the siding colour, roof colour, trim and fence style from vanilla's own palettes, the same way KnoxMap chose styles by block. Houses on one street look like they went up together.
5. **Fallback.** A parcel that no library entry fits, such as the dense blocks downtown, keeps a generated building, but generated under vanilla rules (section 3). Tall and landmark buildings stay bespoke: Ham Bone Towers, Heer's, the History Museum, the Landers Theatre, hospitals, MSU and the other large buildings Springfield has and Kentucky does not.

### Status 2026-11-15: library built, dry run on three cells

`tools/vanilla_library.py` cuts 7,485 entries out of Kentucky in about a minute:
- 3,099 houses, 284 row houses, 398 trailers and 305 barns;
- 1,181 detached garages;
- 8 Gas 2 Go, 12 Fossoil and 14 unbranded gas stations;
- 11 Spiffo's, 15 Zippee, 12 Pizza Whirled, 22 motels, and others.

House fronts come out evenly spread across N, E, S and W. The front is taken from three clues, in order: a door on the side nearest the curb, the side where the driveway reaches the lot edge, and the door alone. `tools/library_sheet.py` draws the entries so the fronts can be checked by eye.

`tools/restamp_lots.py --plan CX CY` plans one cell and draws before and after. It writes nothing to the map.

| Cell | Houses | Fitted | Old median footprint | New median footprint | Designs used |
|---|---|---|---|---|---|
| 39,40 | 67 | 58 (87%) | 128 | 96 | 41 |
| 45,40 | 68 | 50 (74%) | 110 | 78 | 38 |
| 41,36 | 70 | 58 (83%) | 128 | 100 | 44 |

What the dry runs taught us:
- **A stamp only needs its house, a one-tile ring and its front yard.** Demanding the whole vanilla lot fitted 30%. Back and side yard extras (fences, gardens) are stamped where the parcel has room.
- **Our driveways join the road.** A street square must sit in a 3x3 block of street, or the drives cut parcels in half and point houses the wrong way.
- **Narrow city lots need narrow houses.** Filtering by width along the street and depth before ranking by size raised 45,40 from 28 fits to 50.
- **Under 45 ground tiles is not a house to stamp.** Those entries are cabins, or houses whose rooms are mostly upstairs.
- **A store is a site, not a building.** Vanilla gas stations are a store plus separate canopy and pump buildings. Commercial stamps must group the buildings on one lot and keep a bigger margin for parking.
### Status 2026-11-15, later: the write pass works on a copy

`tools/restamp_lots.py --write CX CY` writes a cell into `output/restamp/lots/`. Adding `--live` writes into the Workshop map instead, after backing the cell up to `output/lot_backups/restamp/`. `--live` refuses while the game runs.

What it now does:
- **Streets** come from the map's own `streets.xml` centrelines, buffered by each street's width. They are indexed 30 tiles past each cell, so a house on a cell edge sees the street in the next cell. Unnamed lanes are added from asphalt that sits in a 3×3 block of asphalt, except near a business, where that asphalt is its car park.
- **Yards are cleared:** our sheds and small garages in the lot, our driveway stubs and the house's own KnoxMap basement (stored as a separate building) go with the house. A basement that reaches past the lot stays, and so does the ground above it.
- **Wealth** (`tools/wealth.py`) picks the size, garage and storeys, and sometimes a derelict house on poor blocks. Tiers follow ZIP-area median income:
  - downtown, West Central and Midtown: poor;
  - north side: working;
  - west and central: middle;
  - southeast: upper;
  - far south and east-southeast: affluent;
  - satellite towns: one tier per town.
- **Apartments and terraces** (old buildings with 3 or more kitchens) take vanilla row houses.
- **Stores** take whole vanilla sites, rotating brands by a hash of the lot:
  - gas station: Gas 2 Go, Fossoil or an unbranded station;
  - convenience store: Zippee;
  - burger restaurant: Spiffo's;
  - pizza place: Pizza Whirled;
  - grocery: Greene's, or a vanilla grocery;
  - diner, bank, motel and mechanic: the matching vanilla building.

  Their lots reach 16 tiles, over the old car park. A site must contain more than a pump island.
- **Fallbacks**, in order:
  1. a normal fit;
  2. a loose fit (the house and a one-tile ring);
  3. merging the lot with a neighbour on the same street that also found nothing;
  4. keeping the old house.
- **Never touched:**
  - `sgf_` rooms on any level, and the columns above and below them;
  - `props_sgf` buildings;
  - buildings of 5 or more storeys, or over 600 tiles;
  - houses on a cell edge. These are halves of houses that continue into the next cell, and need a cross-cell pass.

Six city cells written to the copy:

| Cell | Tier | Houses stamped | Kept | Median footprint before → after |
|---|---|---|---|---|
| 39,40 | middle | 60 | 3 | 128 → 93 |
| 45,40 | poor | 57 | 8 | 110 → 70 |
| 41,36 | middle | 59 | 2 | 128 → 95 |
| 38,36 | middle | 62 + Gas 2 Go | 7 | 130 → 90 |
| 40,36 | middle | 66 + Fossoil, Zippee | 5 | 104 → 95 |
| 49,37 | poor | 53 + Fossoil, Zippee, grocery | 1 | 126 → 71 |

The kept count leaves out protected and edge houses.

Checks on the copy:
- The read-back finds no bad room ids, no empty rooms, no room in two buildings, and no tile past the name table.
- `fix_room_only_squares` and `drop_empty_rooms` report clean.
- Kept rooms have no more bare squares than before.
- New bare squares are all on the first floor. These are vanilla stair openings (vanilla's own houses leave 3.7% bare), which `fix_room_floors` leaves open.
- `fix_room_floors` and `add_missing_beds` have their usual work to do: 48 beds across the six cells.

### Status 2026-11-15, later still: cells, trailer parks, farms, curbs

**Across cell edges.** `restamp_lots.py` plans each cell inside the 3×3 block of cells around it, in world tiles:
- Lots and stamps can run into a neighbouring cell. A stamp's rooms are split at the cell edge into one room and one building per cell, the way WorldEd writes them.
- Each house belongs to the cell that holds its north-west square, so a city-wide run stamps every house once. Neighbouring houses still take their share of the ground.
- KnoxMap never actually split a house across two cells (none found in 5 sample blocks). What was missing were houses standing on a cell edge, which the old rule kept. They are now restamped.
- Halves of a building that touch across an edge are joined anyway, as a safeguard.

**Where trailer parks and farms are.** `tools/osm_areas.py` reprojects KnoxMap's cached OSM land use into live tiles. It is KnoxMap's own projector (UTM plus the map's 1.3° turn), rewritten because KnoxMap's virtualenv ships pyproj without its Python files. Projected roads land a median 0.6 tiles from our asphalt, against 7 tiles without the turn. It finds:
- 21 trailer parks: 15 in the city, 2 in Ozark, 1 each in Willard, Republic and Strafford;
- 56 static caravans;
- 12 farmyards, 6 rural estates, 238 farmland areas and 173 meadows.

**Trailer parks.** Houses inside a trailer park take vanilla trailers (398 in the library) on 6-tile lots. Cell 29,33 went from 178-tile houses to 40 trailers with a median of 62 tiles.

**Farms.** These count as farms:
- houses in a farmyard or on rural land;
- houses on farmland or meadow;
- lone houses next to farmland.

Each gets a 20-tile lot, may sit up to 90 tiles back from its road, and faces the road even when it lies at an angle. Each also gets:
- a vanilla barn with its paddock on the nearest open ground;
- up to 1,400 squares of crop rows on the OSM farmland within 70 tiles. These are real vanilla crop squares (plants over dirt), copied in vanilla's pattern: rows two apart, plants next to each other along the row.

**Curbs and sidewalks.** `tools/curbs_sidewalks.py` runs after the restamp, so new drives get their curb cuts. It places vanilla's own curb pieces:
- 11 on the last asphalt square of a road's east edge, and 10 on its south edge;
- 9 on the ground beside a road's west edge, and 8 beside its north edge;
- 0 on outer corners.

It works only on:
- named streets, plus unnamed lanes at least 5 tiles wide (drives and car parks get no curb, and KnoxMap's 3–4-tile dead-end drives are left out);
- built-up blocks: 200 buildings in the 3×3 block for curbs, 600 for a one-tile walk (`floors_exterior_tilesandstone_01_3`, the curb over it).

Vanilla leaves 60% of its curbs with no walk behind, and so do rural roads here: the farm block at 17,46 gets none.

### Status 2026-11-15, night: the whole map is restamped

The 9 test cells (32 with their neighbours) went live first. Then `tools/restamp_city.py --live` ran over all 7,425 cells, 20:35 to 23:34, with 10 workers:
- A cell edits only its own 3×3 block, so cells three apart never touch the same files. The run works through the nine `cx mod 3`, `cy mod 3` colour groups, one group in parallel at a time.
- Every restamp finished before any curbs went down.
- The whole map was copied first to `output/lot_backups/city_20261115-203500/`.
- `output/restamp/city_done.json` records each finished cell, so the run can resume. The test cells are seeded in it as already done, because running a cell twice restamps its new houses again.
- The cells around Battlefield Mall were held back until the mall's signs went live, then run.

Results, with no failures:

| | |
|---|---|
| Lots stamped with a vanilla house or store | 104,159 |
| Kept (nothing fit, or no street in reach) | 5,762 |
| Farms with barn and crops | 185 |
| Trailer-park lots | 834 |
| Curb squares | 7.85 million |
| Sidewalk squares | 928,000 |

A 60-cell dry run (`--dry 60`) had predicted 96% stamped; the run came out at 95%. Ranking candidates had been opening every candidate's entry file to look for a garage, which cost about half the planning time. It now reads the rooms listed in the library index, and a median cell plans in about 5 seconds.

Afterwards, every cell reads back clean (`restamp_city.py --verify`), and `fix_room_only_squares` and `drop_empty_rooms` are clean map-wide. The map-wide repairs then ran: `fix_building_gaps` capped the open roof ends where a stamp's roof met its lot edge, `fix_room_floors` floored room squares (leaving stair openings), and `add_missing_beds` placed beds.

### The underground, 2026-11-16

**What went wrong and how it was fixed.** The restamp cleared every level under a replaced lot, so the cave rock and floor that ran under yards went with the houses: 6,663 squares of the deep cave leg (z=−3) and the bunker's surroundings (z=−1), in 106 cells. The `sgf_` rooms themselves and everything at ground level were untouched.
- `tools/restore_underground.py` put back every square that is ours, from the backup taken before each cell first changed. A square is ours if it was in an `sgf_` room, carries a tile written by the underground tools (they write zero-padded names such as `industry_01_000`; KnoxMap writes `industry_01_0`), or is an unroomed wall square beside an `sgf_` room.
- KnoxMap house basements under replaced houses stay gone, as intended.
- A second check finds nothing left to restore.
- `restamp_lots.py` now clears lots from the ground up only, and a stamp brings its vanilla basement only onto empty ground. A test pins both.
- `fix_room_floors.py` no longer floors a square with a stair directly below it on any level. A check found it had sealed no stairs.

**Five secret ways in.** `tools/pentagram.py` lays a regular five-pointed star across the city (5.5 km radius) whose points land on houses as close to the caves as the star allows. `tools/add_breaches.py` gives each of those houses:
- a stair down to a cellar with one wall broken out, with rubble at the gap;
- a rough rock pocket beyond it, with a stair down to z=−3;
- a passage that wanders to the network the way the legs do. The passages are 8, 62, 1,727, 2,348 and 2,427 tiles long.

All five walk through in the lot data, house to network. The real entrances are unchanged.

**Caverns.** `tools/cave_caverns.py` turned the long single legs into natural caverns:
- 800 chambers, from grottos to great halls 35–55 tiles across, some on the leg so it swells into rooms;
- 688 braided strands and loops that split from the legs, weave and rejoin;
- 326 dead-end crawlways ending in grottos, plus alcoves that roughen the walls. That makes 589,000 new squares.

They are dressed with:
- 158 campsites lifted whole from vanilla (`tools/vanilla_camps.py` pulled 1,958 vanilla campsites; only all-camp ones are used), with 606 candles around them;
- 15,738 pieces of trash and debris, and 1,040 bloodstains.

`tools/cave_walk.py` walks the whole z=−3 level with walls respected. All 930,203 walkable squares sit in three connected systems with 24, 6 and 6 stairs up, and no pocket is cut off. It opened 46 walls and cut short passages to join 38 sealed alcoves, and removed one alcove pressed against the sealed wing.

**The dead below.** `tools/SpringfieldCaves.lua` fills a cave room with zombies the first time a player sees it, once per save:
- chambers have a 70% chance of 1–3, mostly vagrant, camper, survivalist, hunter and bandit outfits;
- passages sometimes have one, and breach cellars half the time.

They go only on free squares of the room itself. `tests/test_caves_lua.py` checks it.

Still to do:
- a playtest in a new world, including going down through one of the pentagram houses and walking a cavern with a camp;
- the 24-room "general store" south of Battlefield Mall and the 63-bedroom apartment block north-west of it. Both stand outside the mall's outline and are wrong for the area; the restamp should turn them into a store and an office or retail block. The mall itself is built and live (see [BATTLEFIELD_MALL.md](BATTLEFIELD_MALL.md)).

## 3. Rules for buildings that are still generated

These apply where no vanilla stamp fits. Targets come from the vanilla medians above.

- 5 ground-floor rooms. A second storey above 70 tiles of footprint. No `storage` or `office` filler in houses.
- Outline: an L-shape or a bump-out on 80% of houses. A porch (`emptyoutside`, half walls, railings, porch light) on about half.
- One front door on the street side, one back or side door. Windows about 2 per 10 tiles of wall, centred in rooms, none in closets or bathrooms that face the street.
- A closet for each bedroom. Bathroom 4 to 9 tiles. Laundry folded into the kitchen or a 2x3 nook.
- Pitched roofs with accents. Vanilla roof sets first (`roofs_01`, `roofs_02` and `roofs_05` make up 75% of vanilla). The 30-degree sets stay rare.
- A 9-tile median side yard. Thin the parcels the way `procedural.py` does rather than packing houses.

## 4. Streets and frontage

1. **Curbs.** Replace bare road edges with `street_curbs_01_blend_*`, matched to what is beside the road: grass, dirt, gravel or sand. Use the diagonal pieces on diagonal streets.
2. **Sidewalks** on town and city residential streets. None on rural roads (vanilla rural roads have none).
3. **Driveways** from every garage or side yard to the street, with a curb cut.
4. **Paint:** centre lines and faded curb paint by street class (`street_trafficlines_curb_*_faded`). **Signs:** stop signs at minor-to-major junctions and speed signs on arterials (`street_roadsigns_01`).
5. **Frontage props** per house: a mailbox, a porch light, a bin, hedges or a garden.
6. **Wear:** street cracks, leaves, litter and occasional blood, at vanilla density.

## 5. Vanilla parity: everything Kentucky has, Springfield gets

Mapped from OpenStreetMap tags and names to the vanilla building that stands in for each. Brand matching works by OSM `brand`, `name` and `amenity`, and falls back to a hash so a town gets a mix.

| Springfield place (OSM) | Vanilla stand-in, stamped whole with its frontage |
|---|---|
| Fuel (QuikTrip, Casey's, Kum & Go, Conoco and others) | **Gas 2 Go** or **Fossoil** station: canopy, pumps, store, parking lines, price sign |
| Convenience store | **Zippee Market** |
| Burger and fast food | **Spiffo's** |
| Pizza | **Pizza Whirled** |
| Fried chicken | **Jay's Chicken** |
| Pancakes and breakfast | **Pile o' Crepe** |
| Seafood | **Seahorse** |
| Diner and cafe | vanilla diner, pie shop |
| Bar | vanilla bar (`bar_smutz` and the generic bars) |
| Grocery | **Greene's** (small towns); **Gigamart** (large stores) |
| Clothing | **Barg-N-Clothes**; mall signs inside malls |
| Motel | **Sunstar Motel** |
| Bank, post office, police, fire station, library, church | vanilla buildings and their signs |
| School | elementary or secondary school from vanilla (`elementaryclassroom`, `secondaryclassroom`), gym and cafeteria |
| MSU, Drury, Evangel | vanilla university rooms (`universityclassroom`, `universityoffice`) inside our bespoke shells |
| Hospital and clinics | vanilla `medclinic`, `morgue`, `hospitalhallway` layouts |
| Mobile home parks (`static_caravan`, "Mobile Home Park" in the name) | **Trailer parks**: rows of vanilla trailers (`location_trailer_01/02`), gravel lanes, skirting, sheds, laundry lines |
| Farmland and farmyards at the edge of town | **Farmsteads**: farmhouse, barn, stable, `farmstorage`, chicken coop, greenhouse, silo, fenced paddocks, crop rows (`vegetation_farming_*`), horse boxes |
| Industrial | vanilla factory, `metalshop`, `railroadrepair`, `whiskeybottling` (stands in for a brewery or distillery), storage units, `slaughterhousepork` and `knoxbutcher` on the edges |
| Rail yard and BNSF line | vanilla train cars and railroad repair |
| Car dealers, auto parts, mechanics | vanilla car dealership, `carsupply`, `racetrackmechanic` garages |
| Parks | picnic shelters, playgrounds, `campingstorage` at lakes and campgrounds |
| Small shops | pawn shop, comic store, gun store, tool store, electronics, gardening, fishing and camping, army surplus, furniture, laser tag, gallery |
| Story houses vanilla scatters | derelict houses, construction sites, a drug shack, a cultist house, a band house: a few per town, so the random building stories have rooms to fire in |

Our map has 100 room types and vanilla has 517. When this table is done, that gap should be closed. The game's loot tables and random building stories key off those exact room names, so closing it gives vanilla loot and vanilla stories in Springfield.

**Our additions on top:** the Legends creatures and their lairs, Fantastic Caverns and the cave links, the papers and print media, the Springfield landmark signs and posters, Ham Bone Towers and the other real tall buildings, and the cheese and loot maps. None of these are restamped. The rebuild works around them.

## 6. What the restamp must never touch

- Every building listed in `tools/SpringfieldLandmarks.lua`, and anything carrying `props_sgf_01` signs.
- Legends sites (`assets/legends/alife_sites/`), cave and underground entries (`tools/underground_layout.json`), spawn points (`tools/spawns/`, `spawn_*.lua`) and loot-map targets.
- Roads, rail and water tiles. Section 4 edits roads as its own step.
- Buildings of 5 or more storeys and buildings over 600 tiles, unless they are named in the brand table.

A spawn point or loot target that sits inside a restamped house is moved to the matching room of the new house, and the move is logged.

## 7. Order of work

1. **Library.** Write `vanilla_library.py`. Its output is a JSON index plus a contact sheet that shows each entry's front, so we can check the front-side detection by eye.
2. **Pilot.** Restamp one cell of plain housing near Phase 1, then one satellite town, then one strip of commercial road with a gas station, a Spiffo's and a Zippee. Run `house_survey.py` on the pilot. It passes when:
   - median footprint is 70 to 110 tiles;
   - fewer than 30% of houses are perfect rectangles;
   - median ground rooms is 4 to 6;
   - median gap is at least 6 tiles;
   - median door tiles is 6 or fewer;
   - porches are on at least 35% of houses.

   Then you playtest it in a new world, using the checklist in `WORKFLOW.md`.
3. **Streets pass** (section 4), first on the pilot cells.
4. **Trailer parks and farms.** Find them from OSM landuse and names, then stamp them.
5. **Brands and civic** (section 5), city-wide.
6. **City-wide restamp**, town by town, with `--check` first and a lot backup in `output/`.
7. **Wear and dressing pass:** grime, leaves, damaged fences, blood, at vanilla density.
8. **RealUSA is a reference only.** None of its buildings, lots or `realusa_*` tiles are used. Before step 1, study its output to learn its method, then build our own version:
   - how it picks a building for a parcel;
   - how it turns the front toward the street;
   - its setbacks and side yards;
   - how it picks a curb blend from the ground beside the road;
   - how it spreads branded stores, trailer parks and farms.
9. Update `WORKFLOW.md` and `README.md`.

## 8. Open decisions

- **Reusing vanilla buildings.** Copying vanilla lot data into a map mod is common practice, and the mod still requires the game to run. Nothing from RealUSA is copied. It is only studied for its method.
- **Scale in the 1:1 city.** Real Springfield parcels are larger than vanilla lots. Stamping a vanilla-sized house on a real parcel gives vanilla-sized yards, which is the goal. The alternative is to thin parcels as `procedural.py` does. The recommendation is to stamp and keep every parcel, so real streets keep real house counts.
