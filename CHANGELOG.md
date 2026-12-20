# Changelog

## 1.1.0 - Open Doors (2026-12-20)

Back up your saves and start a new world. Existing worlds can retain old rooms and terrain. Server hosts should update the mod before creating a new world. Tested on Project Zomboid 42.22.2. ZombieBuddy is required. Project Viewpoint is optional.

### Twelve new places to explore

- Eight landmark signs now lead to buildings you can enter. Four more outdoor stops have furnished interiors. The original signs remain for wayfinding.
- Visit the orrery at Dreary University Observatory, the miniature castle at Python Castle Tours, the bird rescue at Wanders Wildlife and the orchid displays at Happy Stroll Glasshouse.
- Explore Green Park Ranger Post, the Signal 66 radio studio, North 66 Motor Works and West 66 Malt Shop. Look for the model watchtower, studio equipment, vintage fuel pump and jukebox.
- Stop by McDaniel Trail Lodge, Lake Bean Coffee House, Fellows Swim Club and East Pier Sailing School.

### Shops and landmarks

- Mass Bro Shop has a refitted showroom, camping and tackle displays, canoes and a more detailed aquarium.
- Batterfield Mall has new storefronts, kiosks, a furnished food court and store-specific stock, from clothing racks to toy displays.
- Added wall and ceiling details around Park Central Square and across city businesses. Replaced repeated posters with displays and props suited to each location.
- Added matching isometric art and Viewpoint models, including 72 new pieces for the visitor buildings.

### Map fixes

- Closed the ceiling seam in Fantastic Caverns. Replaced grass with planks inside both Fellows Lake boathouses and cleared the tree clipping through the west window.
- Corrected ceiling coverage in 1,253 rooms, repaired four doorways and two staircases, and fixed a bedroom spawn.
- Repaired 93,957 invalid room references across 70 cells. Of those, 93,849 were linked to rooms and 108 were cleared.

## Earlier changes - The big-building update

### Buildings
- **Big buildings laid out the way vanilla lays them out.** The generator used to cut big
  buildings into hundreds of tiny rooms joined by winding one-square passages. More than
  4,500 floors now have real layouts, built from the rooms and furniture of vanilla's own
  buildings (the room names, loot tables and furniture sets of Muldraugh, West Point and
  Louisville), not just open floors with shelves.
- **Factories** have a walled front office block (reception, offices, a meeting room, break
  room, rest rooms, locker room, security), one big production hall fitted out like vanilla's
  own factory floors, and the support rooms round its walls in their own sizes: a metal shop,
  welding booths, a paint shop, a QC lab, a tool crib, machinery and parts stores. Electronics
  plants and cabinet works get their own mix.
- **Warehouses and distribution centres** keep their racked floors, now with vanilla's front
  of house: the office block, a loading dock with staging lanes of loaded pallets, a caged
  store and cold rooms along the walls. Food warehouses are produce stores, cold rooms and
  freezers of mixed sizes on walkways.
- **Big-box stores** have one layout: checkouts and a customer service desk by the doors, rest
  rooms, the manager's office and a break room beside them, the pharmacy in a front corner,
  a racetrack aisle, then departments of their own sizes (clothing, shoes, electronics, toys,
  housewares, hardware, garden), each once and stocked like the vanilla shop, the grocery
  block across the back with its coolers on the back wall, and the stockroom and receiving
  dock behind.
- **Upper floors and basements** are offices, meeting rooms, records and store rooms on
  corridors, never racking. The few giant floors (KnoxMap blocks 300 squares across) are
  offices along the front and walled offices, meeting rooms, records and store rooms of mixed
  sizes behind, instead of thousands of closets.
- Building purposes come from OpenStreetMap where it knows them, then from where the building
  stands: downtown is offices, department stores and shops; the industrial belts are
  factories, works and warehouses.
- **The Springfield Underground** (the business park in the old limestone mine under
  Kearney Street) is laid out like the real one: tenant warehouses, offices and cold storage
  in blocks along wide truck lanes, hung lamps over the lanes, its cave floor, rubble and
  work lamps left as they were. It was a honeycomb of more than 600 rooms on two levels.
- **The police station at Chestnut Expressway and Jefferson** is no longer a spiral of
  73 tiny rooms. It has a lobby, offices, holding cells, a locker room, an armory and evidence storage.
- **Sliver buildings removed.** 352 free-standing buildings only 2-3 squares wide and dozens
  long (stretched houses, lone stair towers) are gone; the ground is grass again. Real
  sheds, barns and garages stay.
- **Every building has its walls.** A map-wide audit of building shells (`tools/building_shell.py`)
  found 721 room edges open to the outside above ground. 439 were holes of 1-3 squares in an
  otherwise straight wall line (walled at both ends, the level at least 70% walled, a door
  already in it) and are closed with that building's own commonest wall of the same
  orientation. The other 282 are left open on purpose: open barns, stables, garages, carports,
  porches, pavilions and the few open structures (parking decks, an elevator shaft) whose
  levels are mostly unwalled. Stair wells are never closed; nothing underground is touched, so
  the cheese bunker, military bunker and labs chain and the caves stay as they were.
- **85,262 doubled pieces removed:** the same roof, wall, window trim or light placed twice on one
  square.
- **Every room has a way in.** Rooms with no door, and upstairs flats cut off from their
  stairs, get a door to the hall or to a neighbouring room. Furniture that blocked a doorway
  makes way.
- Thin strip rooms down the side of shops are merged into the rooms beside them.
- Shops and malls keep their sales floors.

### Streets and lots
- **Street furniture out of the traffic lanes.** Benches, bins and street lights standing on
  or beside a lane line, or in a street or driveway, move to the nearest free sidewalk or
  verge square within 8 (street lights to a square at the curb, with their lamp heads, never
  back on the walk or by a door); the ones out in the middle of a wide road go. About 340
  street lights, 370 bins and 180 benches moved; 130 lights, 160 bins and 100 benches
  removed. Car parks keep theirs.
- **Vacant lots grown over.** 396 bare dirt lots and blank paved pads with nothing on
  them (not the striped fields, tracks, car parks or a building's yard) are now, 305 of them
  (about 83,000 squares), grassed lots with
  vanilla's grass, tall grass, scattered trees, bushes and weeds, kept clear of the curb and
  walls; the other 91 stay dirt or gravel with weeds, so not every lot looks the same.
- The ground the game grows between houses and works (town land) gets more grass tufts,
  trees and bushes, so empty town land no longer reads as a blank lawn.

### Performance
- **Stutter under the Springfield Underground fixed at the source.** Each of its two levels
  held 314 rooms, 5,100 containers and 400 lights in one building. It now has about 150
  rooms, under 1,000 containers and two thirds of the lights a level.
- Giant floors that the generator made as honeycombs of offices are laid out as offices, meeting rooms and records rooms of mixed sizes, instead of thousands of closets.
- Repeated vanilla furniture sets bring their lamps once per room, not once per copy.
- **Fewer containers in the most crowded buildings.** Building floors with more than 12
  containers per 100 squares lose the excess, spare boxes and crates first, then extra shelves,
  counters and desks; every room keeps its last ones of a kind, bedrooms keep all their own
  furniture, and fridges, stoves, sinks, washers, tills, displays and anything underground are
  never touched. 13,400 floors, 219,000 containers: the map goes from 8.6 to 8.1 containers per
  100 room squares (vanilla 7.2), with fewer loot rolls when a chunk first loads.
- Lighter scripts: the landmark signs check each loaded square with a number lookup instead
  of building a text key for every square, and the 1865 revolver and the bunker horde stop
  listening once they are placed.

### Loot
- Furniture and containers fit the room: racking in warehouses, desks and filing cabinets
  in offices, lockers in locker rooms and police rooms, beds and medicine cabinets in clinics,
  fridges only in kitchens, break rooms and grocery back rooms. Stock rooms are lined with
  shelving that scales with the room.
- Rebuilt floors have about a quarter of their old container count (5.4 million down to 1.4 million). The old honeycombs
  had a shelf in every closet, so they were far richer than any vanilla building.
- A hidden gun cache no longer prints its location to the console.

### Zombies
- Zombie density matches vanilla: downtown Springfield is as busy as Louisville's core,
  the rest of the city as West Point, and the small towns as Muldraugh and Rosewood.

### Springfield Legends
- Legends have home ranges. Sightings happen when one is actually in view, and signs of
  them (tracks, leavings) turn up in the world.
- The Gowrow lives in the caves: its leavings in the caverns, and very rarely the beast itself,
  now with a proper quadruped model and bite.
- Removed the legends lineup test tool and its Ctrl+Shift hotkeys, along with other
  testing leftovers (KnoxMapResetLoot) and debug console spam.

### Multiplayer and compatibility
- Caves and sealed wings now fill with loot and zombies on dedicated servers. Clients
  report the special rooms they see to the server.
- RV Interior compatibility: entering an RV is cancelled safely when its interior map is
  missing, instead of breaking the game.

### Translations
- Sandbox options, map and paper names, legend notes and signs, items, recipes and tooltips
  are now in all 29 Build 42 languages.
