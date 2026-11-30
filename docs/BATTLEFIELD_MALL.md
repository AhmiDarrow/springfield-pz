# Batterfield Mall

Batterfield Mall (2825 S Glenstone Ave) is rebuilt as an indoor mall, set around 1993. The mall is single storey; three anchors have two floors. The build follows the conventions of vanilla's Louisville mall.

**Every store has a made-up pun name**, in the house style of `tools/make_springfield_signs.py` (Giggle Oz Theatre, Dreary University, Here's Building): a sound-alike of the kind of store that stood there, or a plain pun. No real store or brand is named in game or here.

- **Vanilla's own parody brands stay as they are:** Spiffo's, Jay's Chicken, and the generic mall signs on vanilla tiles.
- **Each store keeps its shop type and its vanilla room name**, so the loot is unchanged.
- **Pun names never reach the lots.** The room names and the signs are vanilla. The pun names are the builder's labels and this document's names.

The builder is `tools/build_mall.py`:

- `--plan` draws the before/after picture and the upper floors.
- `--write` writes a copy to `output/restamp/lots/`.
- `--write --base DIR` starts the copy from the lots in DIR. Now that the mall is live, that is the pre-mall backup `output/lot_backups/restamp/20261115-193301_mall/`.
- `--write --live` writes the Workshop map, and only after the user's OK.

## What was there

The OSM building outline (way 268205433) covers world tiles x 15379–15937, y 14042–14474, in cells 60–62 × 54–56. It encloses about 101,000 tiles: the real mall at 1 m per tile. KnoxMap never built it. The whole outline was bare car-park asphalt.

The three buildings found around it:

| Building | Where | Kept? |
|---|---|---|
| 32-tile clothing store (cell 60,55) | A separate tiny OSM building in a notch of the west edge | **Removed.** It stood against the Sneers wall. |
| 10,578-tile "general store", 24 store rooms (cell 60,56) | x 15481–15609, y 14421–14502 | **Kept.** This is a separate OSM discount store (`shop=pottery`) south of the mall, outside the outline. |
| 63-bedroom apartment block (cell 60,55) | x 15384–15441, y 14084–14132 | **Kept.** This is a separate OSM building north-west of the mall, outside the outline. |

The discount store and the apartment block are wrong for the area. They are not part of the mall, though, so the housing restamp should handle them (as a store and as an office or retail block).

## The real mall, about 1993, and its pun names

Sources: the mall's Wikipedia article, ozarks-history.blogspot.com (construction of the mall), Springfield Business Journal, and OSM POIs. "Inferred" means not documented.

- **Shape.** The 1970 mall is a north–south block along Glenstone Ave, on the east side. The 1982 expansion added about 85 stores in a long **west wing** that runs WSW toward Fremont Ave. The outline is an inverted L, and the west wing runs at about 25° to the tile grid.
- **Storeys.** One floor. Only the department stores had two.
- **Anchors in 1993, under their pun names.** Each pun is a sound-alike of the department store that stood there:

| Pun name | Position | Floors | Notes |
|---|---|---|---|
| **Infamous-Barr** | North end of the east block | 2 | St. Louis department store. |
| **Monotony Ward** | South end of the east block | 1 | Catalogue chain. Position inferred. |
| **J.C. Penury** | Where the west wing meets the east block | 2 | Has escalators. Its court is **Penury Court**. |
| **Dullard's** | North side of the west wing | 2 | 1982; the octagonal block in OSM. |
| **Sneers** | West end of the west wing | 1 | 1982; catalogue and tools chain. |
| **Here's** | Junior anchor, west of the cinema | 1 | The local department store, which also had the downtown store the map already calls the Here's Building. Real location unknown. |

- **Food court.** Added in 1982 in the west wing, west of centre (OSM POI). No 1990s eateries are documented; the stalls are period types under pun names.
- **Cinema.** The 1982 expansion added a six-screen cinema, here the **Batterfield Six**. Its location is not documented.
- **Entrances.** Photo captions and the owner's site name the East / East Main (Glenstone), West and Southwest entrances, plus one at each anchor. There are car parks on all sides.
- **In-line shops.** The local clothiers and drug store that are documented, and the rest of the 1993 shop types, all appear as puns below.

## Store names

### Food court and kiosks

| Pun name | Vanilla room | Where |
|---|---|---|
| Pander Express | `chinesekitchen` | Food court, west side |
| Taco Belch | `tacokitchen` | Food court, west side |
| Long Jawn Silver's | `fishchipskitchen` | Food court, west side |
| Sorrow's Pizza | `pizzakitchen` | Food court, south side |
| Spiffo's (vanilla) | `spiffoskitchen` | Food court, south side |
| Jay's Chicken (vanilla) | `jayschicken_kitchen` | Food court, south side |
| Basking Robbins | `icecreamkitchen` | Food court, south side |
| Batterfield Six | `lobby`, `theatrekitchen`, `theatrestorage`, `theatre` × 6 | Cinema |
| Hot Dog on a Schtick | `hotdogstand` | Kiosk, east concourse north |
| Sunglass Hutch kiosk | `glassesstore` | Kiosk, east concourse south |
| Spec-tacular | `glassesstore` | Kiosk, by Dullard's |
| Frank Admiration | `hotdogstand` | Kiosk, Penury Court |
| Weiner Takes All | `hotdogstand` | Kiosk, west wing |

### In-line shops

The in-line shops take 28 slots in turn (`TENANT_SLOTS` in the builder). A slot fixes the shop type, the vanilla room and stockroom, and the mall sign. Each time round the slots, a shop gets the slot's next name, so no name repeats.

| Slot | Shop type (room, stockroom) | Names |
|---|---|---|
| 1 | `bookstore`, `bookstorage` | Woulden Books, B. Doltin' Books, Readers Digressed |
| 2 | `clothesstore`, `clothesstorage` | Berth's, The Gape, Victoria's Regret |
| 3 | `jewelrystore`, `jewelrystorage` | Okay Jewelers, Glare's, Bling Theory |
| 4 | `giftstore`, `giftstorestorage` | Hallmock Cards, Hickory Harms, Gift of Grab |
| 5 | `shoestore`, `shoestorage` | Skinny Shoes, Pointless ShoeSource, Hush Pupils Shoes |
| 6 | `toystore`, `toystorestorage` | Toys Were Us, Kay-Flea Toys, Toyed Away |
| 7 | `musicstore`, `musicstorage` | Sam Goofy, Wrecked Town Records, Tape Worm Records |
| 8 | `clothesstore`, `clothesstorage` | The Limpet, Wilting Leather, Depress |
| 9 | `optometrist`, `optometriststorage` | Peril Vision, Sunglass Hutch, Optical Delusion |
| 10 | `electronicsstore`, `electronicsstorage` | Radio Shock, Cabbage's Software, Circuit Bored |
| 11 | `candystore`, `candystorage` | Fanny Charmer Candies, Sweet Tooth Decay, Lolly Gagging |
| 12 | `sportstore`, `sportstorage` | Chumps Sports, Champion Chumps Athletics, Bat Out of Heck Sports |
| 13 | `clothesstore`, `clothesstorage` | Chest King, Lame Bryant, Eddie Sour |
| 14 | `aesthetic`, `aestheticstorage` | Merle No-Man, Bath & Bawdy Works, Pout & About Cosmetics |
| 15 | `movierental`, `storage` | Flopbuster Video, Sunburnt Video, Rewind & Grind Video |
| 16 | `sewingstore`, `sewingstorage` | Jo-Yawn Fabrics, Sew Fourth Fabrics, Notions of Grandeur |
| 17 | `clothesstore`, `clothesstorage` | Gown & Country, Merry-Go-Rot, Scrunchie Business |
| 18 | `cdstore`, `storage` | Musicbland, Came-a-Lot Music, Disc Jockeying |
| 19 | `tobaccostore`, `tobaccostorage` | Cinder Box, Smoke Signals Tobacco, Puff Love |
| 20 | `petstore`, `storage` | Petulant Pets, Pettiland, Fur Real Pets |
| 21 | `camerastore`, `storage` | Blitz Camera, Photomutt, Snap Judgment Cameras |
| 22 | `housewarestore`, `storage` | Kitsch Collection, Lecturers Housewares, Pots & Panic |
| 23 | `comicstore`, `storage` | Comic Grief, Panel Discussion Comics, Spandex Appeal Comics |
| 24 | `shoestore`, `shoestorage` | Foot Lacker, Floorshame Shoes, Sole Searching |
| 25 | `jewelrystore`, `jewelrystorage` | Wails Jewelers, Overthoughts, Carat & Stick |
| 26 | `bakery`, `storage` | Grate American Cookie, Crumb & Get It Bakery, Knead to Know Bakery |
| 27 | `giftstore`, `giftstorestorage` | Things Dismembered, Crookstone, Knick-Knack Paddy-Whack |
| 28 | `clothesstore`, `clothesstorage` | Contempt Casuals, The Clothes Call, Hot Topical |

## Layout as built

All coordinates are live world tiles, inclusive. Corridors are 16 tiles wide; vanilla's Louisville corridors are 14.

### Outline

The OSM outline runs at an angle in the west wing, around Dullard's octagon and at the Sneers end. Following it square by square gave walls that stair-step one or two tiles at a time, which vanilla never does. The footprint is now 36 rectangles (`OUTLINE_RECTS`), drawn the way a vanilla mapper draws an angled building: long straight walls with a few big steps.

- The cinema and Here's step down the angled south wall in 16-tile steps.
- Dullard's octagon has two chamfer steps.
- Sneers has four blocks.
- 1,483 tiles (1.5 %) overhang into the car park, and 5,084 tiles (5 %) of the OSM outline stay car park. Both are at most half a step at the angled walls.

### East block (1970)

- **East concourse:** a corridor running north–south, x 15858–15873, from Infamous-Barr (y 14047–14106) to Monotony Ward (y 14392–14472).
- **Both sides:** in-line shops, each a sales room at the front with its stockroom behind.
- **East side, behind the shops:** a 3-tile service corridor, then the mall's back rooms: restrooms, janitor, security, offices, a break room, an electric room and storage.
- **West side, south of the court:** a service corridor runs behind the J.C. Penury side.
- **East Entrance** (Glenstone): an 8-tile entrance corridor at y 14244–14251 out to the east wall.

### Junction (Penury Court)

- **Concourse:** the west-wing concourse (y 14190–14205) meets the east concourse here.
- **J.C. Penury:** x 15743–15812, south of the court.
- **North of the court:** a row of shops.

### West wing (1982)

| Section | Concourse (y) | x |
|---|---|---|
| A | 14190–14205 | 15572–15857 |
| B | 14198–14213 | 15482–15571 |
| C | 14205–14221 | 15436–15481 |

- **Dullard's:** north of section A, x 15600–15698.
- **North Entrance:** between Dullard's and the shops west of it.
- **Food court:** south of section A. The `foodcourt` seating is open to the concourse.
  - West side: `chinesekitchen`, `tacokitchen`, `fishchipskitchen`.
  - South side: `pizzakitchen`, `spiffoskitchen`, `jayschicken_kitchen`, `icecreamkitchen`.
  - Every kitchen has a counter opening onto the seating or the concourse.
  - The corner behind them is the food court's `storage`, with doors to the fish-and-chips and pizza kitchens. (The pizza kitchen used to sit fourth in the west column, where it touched neither the seating nor a corridor and had no way in.)
- **South Entrance:** between the food court and the shops to the east.
- **Section B, south side:** the six-screen cinema (inferred position). It has a `lobby` with `theatrekitchen` concessions, `theatrestorage`, and six `theatre` screens.
- **Here's:** a junior department store west of the cinema.
- **Section B, north side:** shops.
- **West Entrance:** in the north wall of section C.
- **Southwest Entrance:** an 8-tile corridor running south, with shops on both sides.
- **Sneers:** at the west end, x 15388–15443.

### Anchors

Each anchor is one big open sales floor split into vanilla departments (rooms with no walls between them):

- **Front strip, 20 deep:** `jewelrystore`, `aesthetic`, `shoestore`, `electronicsstore`.
- **Middle:** `clothesstore`, `departmentstore`, `housewarestore`, `toolstore`, `furniturestore`, `gardenstore`.
- **Back strip, behind a wall:** `departmentstorage`, `office` and `bathroom`.

The departments face the concourse with 16-tile openings. Each anchor also has two glass double doors to its own car park.

### Upper floors and escalators

**Infamous-Barr, J.C. Penury and Dullard's have a second floor on z2.** It covers the whole store, with its own departments and its own walled back strip:

| Anchor | Upper-floor departments |
|---|---|
| Infamous-Barr | `clothesstore`, `furniturestore`, `housewarestore` |
| J.C. Penury | `clothesstore`, `aesthetic` (salon), `housewarestore`, `furniturestore` |
| Dullard's | `clothesstore`, `housewarestore`, `furniturestore` |

Each of the three has an escalator pair in the middle of the sales floor. It is the Louisville mall's escalator, copied tile for tile:

| Level | What is there |
|---|---|
| z0 | A 5-tile flight (`fixtures_escalators_01`, which are real stairs: `stairsBN/MN/TN`) and the closed box under the landing (`walls_garage_01`). |
| z1 | The landing, a `hall` room with `location_shop_mall_01_22` floor and railings, and the second flight. |
| z2 | The top plates. |

On z2 the escalator stands in a railed well: `location_shop_mall_01_24` (W) and `_25` (N) railings, left open across the escalator exit as vanilla does.

| Anchor | Escalator top-left on z2 |
|---|---|
| Infamous-Barr | (15872, 14059) |
| J.C. Penury | (15775, 14238) |
| Dullard's | (15647, 14138) |

The roof over a two-storey anchor is on z4. Monotony Ward, Sneers and Here's stay single storey, as they were.

### Store signs

**Every store carries its pun name over its entrance.** That covers the six anchors, all 73 in-line shops, the seven food-court kitchens, the five kiosks and the cinema: 92 signs, one sprite per tile, 550 tiles in all.

| Where the store is | Sign |
|---|---|
| North or west of the corridor (its front faces the camera) | A fascia board on the storefront wall, in the lintel band over the opening. This is where vanilla hangs its mall signs. |
| South or east of the corridor (the game never shows the corridor face of that wall) | A double-faced board hung from the ceiling on two rods, one square in front of the entrance. |
| Kiosk | A board over the south counter, under the canopy. |

- **Width:** the board spans the opening, at most 6 tiles. Anchors and the cinema get 8 tiles, kitchens 6.
- **Look:**
  - Each board has a period colour pair fixed by its name, a keyline, and the name in heavy capitals.
  - Anchors add "DEPARTMENT STORE" under the name.
  - The cinema board has a row of bulbs.
  - It is the landmark signs' painter (`tools/sgf_art.py`).
- **Who places what:** `tools/build_mall.py` places the signs, numbers their sprites and writes them into the lots and into `output/restamp/mall_signs.json`. `tools/make_mall_signs.py` draws exactly that list.
- **Own sheet:** `mallsigns_sgf_01` is a pack and tile definition of its own (`SpringfieldMallSigns`, tiledef 5923, free across the 501 installed mods), with Viewpoint models in `42/media/modelpacks/springfield_mallsigns`. The landmark signs (`signs_sgf_01`) and the shop posters (`props_sgf_01`) keep every sprite number. `remap_sgf_props.py` and `remap_sgf_shelves.py` only rename `props_sgf_01_*` names, so they never touch these signs.
- **No vanilla mall signs:** the generic `location_shop_mall_signs_*` tiles are no longer put up (`VANILLA_SIGNS = False`).
- **Preview:** `output/battlefield_mall_signs_preview.png` shows every sign as the game lays out its tiles.

### Corridors

- **Kiosks:** five vanilla 6 × 6 kiosks, each copied with its counters, railings, back door and canopy roof.

| Kiosk | Where |
|---|---|
| `hotdogstand` | East concourse north |
| `glassesstore` | East concourse south |
| `glassesstore` | By Dullard's and the food court |
| `hotdogstand` | Penury Court |
| `hotdogstand` | West wing section B |

- **Furniture down the middle:** 41 clusters about every 14 tiles. They are cut from the vanilla mall corridors: planters (`location_shop_mall_01_28`–`34`), benches (`furniture_seating_indoor_03_66/67` + `location_shop_mall_01_47`), plants and vending machines.
- **Kept clear:** shop fronts, doors, entrances, kiosks and escalators.

### In-line shop

A shop is the vanilla store pair:

- the sales room (for example `bookstore`, `clothesstore`, `jewelrystore`, `optometrist`, `musicstore`, `toystore`);
- its vanilla stockroom (`bookstorage`, `clothesstorage`, `jewelrystorage`, ...; plain `storage` where vanilla has no matching stockroom);
- a back `storage` room where the strip is deeper still.

Frontages repeat a 15/12/18/10/16/14/12/20-tile pattern. Tenant types cycle through a list of 28 in `TENANTS`.

## Vanilla conventions used

Read from the Louisville mall (cells 52_4 and 52_5; second mall in 54_22) with `polish_house_lots.read_header` and `read_pack`:

- **Room names.** The corridor is `hall`, including the 2-tile back service corridor. Other names: `foodcourt`, `departmentstore` and `departmentstorage`, `<shop>` plus `<shop>storage`, the kitchen names above, `janitor`, `security`, `office`, `breakroom`, `bathroom`, `hotdogstand`, `glassesstore`.
- **Corridor sizes.** Corridors are 14 wide. Shop bays are 15 wide, sales rooms 15–20 deep with a 6–8 deep stockroom behind, and front openings 6 tiles. The food court is 49 × 34 with 12 × 16 kitchens.
- **Corridor floor.** `location_shop_mall_01_22`, with `_23` along the walls (`_20` and `_21` are accents).
- **The `location_shop_mall_01` sheet:**

| Index | What it is |
|---|---|
| 0–19 | Walls and trim |
| 20–23 | Floor |
| 24 (W), 25 (N) | Railings |
| 26–27 | Railing corners |
| 28 and up | Planters, benches and food-court tables |
| 56–61 | Railing ends |

- **Storefronts.**
  - The wall is the shop's interior wall set: `walls_interior_house_03_32/33`, `01_48/49`, `04_20/21` and others (W, N, NW corner, post).
  - On the corridor face, the trim is `location_shop_mall_01_4` (W) and `_5` (N).
  - Each shop edge has a pilaster, `walls_commercial_01_16/17` + `location_shop_mall_01_7`.
  - The opening is a 6-tile gap with a post at the end of the wall run.
  - Fronts on the far side of a corridor (store south or east of the corridor) carry the wall on the store's own squares, with no trim and no sign.
- **Mall signs** (`location_shop_mall_signs_01`, `_02`):
  - Each sign is four tiles on the upper half of the storefront wall (z1), centred over the opening.
  - W-facing signs use indices b..b+3, laid with y increasing and index decreasing. N-facing signs use b+4..b+7, laid with x increasing.
  - Signs only go on fronts facing the camera (store north or west of the corridor).
  - Each sign is matched to the store type it hangs over in vanilla:

| Sign | Sheet | W | N |
|---|---|---|---|
| Chinese | 01 | 8 | 12 |
| Taco | 01 | 16 | 20 |
| Clothes A | 01 | 24 | 28 |
| Fish & chips | 01 | 48 | 52 |
| Gift | 01 | 56 | 60 |
| Candy / bakery | 01 | 64 | 68 |
| Shoe | 01 | 72 | 76 |
| Sewing | 01 | 80 | 84 |
| Clothes B | 01 | 88 | 92 |
| Jewelry | 01 | 96 | 100 |
| Pharmacy | 01 | 104 | 108 |
| Toy | 01 | 112 | — |
| Book | 01 | 120 | 124 |
| Clothes C | 01 | 128 | 132 |
| Optometrist | 02 | 8 | 12 |
| Sport | 02 | 16 | 20 |
| Aesthetic | 02 | 32 | — |
| Furniture | 02 | — | 44 |

- **Storeys are double height.**
  - Ground floor z0. On z1 the walls repeat, with the signs.
  - The next floor is z2.
  - The flat roof `roofs_04_54` sits two levels above the top floor.
  - The Louisville escalators climb z0 → z1 landing → z2.
- **Outer walls.** `walls_commercial_01_48` (W), `_49` (N), `_50` (NW corner) and `_51` (post).
- **Entrance doors.** Glass double doors: `fixtures_doors_02_40` + `_44` in `fixtures_doors_frames_01_25/24` (W), and `_41` + `_45` in `_26/27` (N).
- **Back doors.** `walls_interior_house_02_58/59` door walls with `fixtures_doors_01_52/53`.
- **B42 coordinates.** Vanilla room rects are cell-local but may run past 256 into the neighbouring cell; the mall's rooms all live in the 52_4 header. The per-square room ids in vanilla lotpacks do not line up with the rects: they are offset by (−112, −124) in 52_4. So vanilla rooms must be read from the header rects (`build_mall.vanilla_world`), not from the pack.

## Build result (copy only)

`py -3 -I tools/build_mall.py --write` writes cells 60_55, 61_54, 61_55, 61_56, 62_54, 62_55 and 62_56 into `output/restamp/lots/`. The rectangle outline no longer reaches 60_56. The outputs:

| File | What it holds |
|---|---|
| `output/battlefield_mall_plan.png` | Before/after picture of the ground floor |
| `output/battlefield_mall_upper.png` | The upper floors |
| `output/battlefield_mall_plan.json` | The numbers |

- **Size:** 97,546 ground-floor tiles and 20,185 upper-floor tiles.
- **Rooms:** 600 room pieces after splitting at cell edges and into rectangles of at most 64 tiles.
- **Contents:**
  - 6 anchors, three of them on two floors;
  - 3 escalator pairs;
  - 73 in-line shops;
  - 7 food-court kitchens, all furnished;
  - a six-screen cinema;
  - 5 kiosks and 41 corridor furniture clusters;
  - 92 pun-name store signs (550 sign tiles) and about 410 lights.
- **Entrances:** 10, with glass double doors.
- **Removed:** the 32-tile clothing store, a separate tiny OSM building in a notch of the outline's west edge. Its ground outside the new walls was re-paved from the car park around it.
- **Checks:**
  - `restamp_lots.verify_cell` is clean on every written cell.
  - `fix_room_only_squares`, `drop_empty_rooms`, `fix_room_floors`, `fix_building_gaps` and `add_missing_beds`, each run as `--check --lots output/restamp/lots`, report the written cells clean.
- **Rewrites start from the live map:** the builder records the hashes of the copy cells it writes (`output/restamp/mall_written.json`). A rerun starts those cells again from the live map. It refuses if anyone else has changed them since.
- **Not written:** the live Workshop map has not been changed. That needs `--write --live`, with Project Zomboid closed. Each cell is backed up to `output/lot_backups/mall/` first.

## Differences from vanilla, and limits

- **No `empty` room on z1.** The double-height walls and signs are there, but `tools/fix_room_floors.py --check` counts room squares with no floor as faults, so z1 carries walls with no room. The escalator landings are real rooms with floors.
- **Furniture** is copied whole from vanilla rooms of the same name (`output/restamp/mall_templates.json.gz`).
  - It is never cut at a template edge.
  - It is kept clear of doorways, escalators and the two rows behind a storefront.
  - Template orientation is not matched to the shop's front.
  - Stockrooms that vanilla never furnished take plain `storage` shelving.
  - The taco kitchen also draws on vanilla's `mexicankitchen` layouts.
  - Kitchens and the food court may drop a single furniture tile that would block a counter opening.
- **Lights** are `lighting_indoor_01_0/1`: one per room, and one every 12 tiles of corridor wall.
- **Upper floors** are reached only by the escalators; there are no stairwells or freight lifts.
- **No new art.** Every tile is vanilla.
- **The car park** around the mall is left as KnoxMap drew it. Car-park lines and curbs against the new walls were not reworked.
