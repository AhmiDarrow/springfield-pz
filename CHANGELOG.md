# Changelog

## Unreleased: the big-building update

Everything since the public release.

### Buildings
- **Big buildings rebuilt to make sense.** The generator used to cut big buildings into
  hundreds of tiny rooms joined by winding one-square passages. More than 4,500 floors
  (offices, schools, hospitals, warehouses, factories, churches, the police station) now
  have real layouts: a lobby by the entrance, corridors with rooms on both sides, cross
  corridors to the stairs, and bathrooms, break rooms and storerooms where you'd expect them.
- **Warehouses and distribution centres** are open floors with rows of racking, aisles and
  a front office, instead of a honeycomb of closets.
- **The police station at Chestnut Expressway and Jefferson** is no longer a spiral of
  73 tiny rooms. It has a lobby, offices, holding cells, a locker room, an armory and evidence storage.
- **Sliver buildings removed.** 352 free-standing buildings only 2-3 squares wide and dozens
  long (stretched houses, lone stair towers) are gone; the ground is grass again. Real
  sheds, barns and garages stay.
- **Every room has a way in.** Rooms with no door, and upstairs flats cut off from their
  stairs, get a door to the hall or to a neighbouring room. Furniture that blocked a doorway
  makes way.
- Thin strip rooms down the side of shops are merged into the rooms beside them.
- Shops and malls keep their sales floors.

### Loot
- Furniture and containers fit the room: racking in warehouses, desks and filing cabinets
  in offices, lockers in locker rooms and police rooms, beds and medicine cabinets in clinics,
  fridges only in kitchens, break rooms and grocery back rooms. Stock rooms are lined with
  shelving that scales with the room.
- Rebuilt floors have about a fifth of their old container count. The old honeycombs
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
