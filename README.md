# Springfield, Missouri

Springfield, Missouri as a Project Zomboid Build 42 map. The city is 1 meter per tile, from Park Central Square outward, in its own world.

Mod id `SpringfieldMO`. Map folder `Springfield, Missouri`. In-game title `Springfield, MO`. `versionMin` is 42.22.

[Open Doors 1.1.0 changelog](CHANGELOG.md) | [Landmark gallery](#landmark-gallery)

## What is on the map

- Springfield at full scale, on the same frame as the city projection in `tools/lots_target.py` (canvas 21,000 by 21,000 tiles, city canvas tile 0,0 at world tile 40960, 39936). Battlefield sits inside that frame.
- The towns around it, joined by their roads and drawn smaller than the city: Nixa, Ozark, Republic, Willard, Strafford, and Rogersville. Fantastic Caverns stays full size.
- Springfield Underground (the Kearney Street cheese warehouse and the bunker under it) and the cave links.
- Mass Bro Shop, Batterfield Mall, and twelve visitor buildings including Python Castle Tours and Happy Stroll Glasshouse.
- July 1993 News-Leader issues, fliers, and paper maps for the city, the towns, and the caverns.
- Local Legends. Sandbox options `SpringfieldMO.LocalLegends` and `SpringfieldMO.LegendHours` (about how many game hours apart a player outdoors meets a legend or, more often, a sign of one, each in its home range; default 24, 0 leaves only the fixed sites). Caves are filled on dedicated servers too, through `SpringfieldRoomSeen.lua`. Plates and models are in `assets/legends/`.

The map does not paste into Knox Country. `map.info` has no `lots=` line. The northwest of the map sits clear of vanilla Kentucky.

ZombieBuddy is required. The mod ships `SpringfieldSave.jar` (source in `tools/savebuffer/`), which raises the game's save buffer. Project Viewpoint is optional: the map plays in the normal isometric view without it. Details are in [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Play

[Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3848345879).

This repository is the source, the tools, and the art. The compiled lot files are not in git. Subscribe on the Workshop, or install a built copy of `SpringfieldMO` (the game's `mods` folder, or `Zomboid/Workshop/SpringfieldMO`).

1. Enable **ZombieBuddy** and **SpringfieldMO**.
2. Quit Project Zomboid all the way and start it again. Build 42 reads mods at startup.
3. Start a new game on **Springfield, Missouri** or one of the town regions. A save from before the last map-data change still has the old chunks.

Any change to map data needs a new world.

Translated into every language Build 42 ships (29 folders, STREW included): sandbox options, map and paper names, legend notes and signs, items, recipes, and tooltips. Place names, legend names, and the News-Leader stay in English. Newspaper article bodies are English in every language. Fixes are welcome in `tools/translate/<LANG>/` and `assets/legends/map_bundle/common/media/lua/shared/Translate/<LANG>/`. `tests/test_translations.py` checks each one against EN.

## Work on it

Lua, scripts, and translations live in `tools/` and `assets/legends/map_bundle/`. The metro map (`tools/metro_region.json` is present) does not guess a destination: set `SPRINGFIELD_LOTS` to the map folder and `SPRINGFIELD_MOD` to the mod folder. Both must sit outside the game folders and outside the old KnoxMap projects (`tools/knoxmap/KnoxMap/output/SpringfieldMO` and `Sgf*`).

```bash
python tools/sync_mod.py --check
python tools/sync_mod.py
```

Tests are one file each:

```bash
python tests/test_lot_tools.py
python tests/test_sync_mod.py
python tests/test_lua_runtime.py   # needs lupa
```

`output/` (lot backups and generated maps), KnoxMap's download cache, and the built mod stay off git. See [docs/WORKFLOW.md](docs/WORKFLOW.md).

The city was first built with KnoxMap 1.8.5.7 (`tools/knoxmap/KnoxMap`). Do not run a fresh KnoxMap install over a finished map.

## Layout

```
assets/legends/     Local Legends plates, models, and the map bundle
assets/papers/      News-Leader and flier art
assets/viewpoint/   Viewpoint packs for the signs and props
bounds/             phase boxes and the old satellite-town record
docs/               workflow, compatibility, and the metro rebuild notes
tools/              generators, post tools, Lua, and SpringfieldSave
tools/knoxmap/      KnoxMap, the generator
tests/
```

## License and credit

Street and building geometry comes from OpenStreetMap (© OpenStreetMap contributors, ODbL). Tile artwork is The Indie Stone's, taken from your own copy of the game by KnoxMap's setup. Do not redistribute those tiles.

KnoxMap is included under its own license (`tools/knoxmap/KnoxMap/LICENSE-MIT.txt`). The newspaper face AhmiPrint is SIL OFL 1.1 (`assets/papers/fonts/AhmiPrint-OFL.txt`).

## Landmark gallery

Landmark | Isometric | Project Viewpoint
--- | --- | ---
Mass Bro Shop showroom | ![Mass Bro Shop showroom in isometric view](docs/landmarks/01-mass-bro-shop-isometric.jpg) | ![Mass Bro Shop showroom in third person](docs/landmarks/02-mass-bro-shop-viewpoint.jpg)
Batterfield Mall clothing department | ![Batterfield Mall clothing department in isometric view](docs/landmarks/03-batterfield-mall-isometric.jpg) | ![Batterfield Mall clothing department in third person](docs/landmarks/04-batterfield-mall-viewpoint.jpg)
Fantastic Caverns | ![Fantastic Caverns in isometric view](docs/landmarks/05-fantastic-caverns-isometric.jpg) | ![Fantastic Caverns in third person](docs/landmarks/06-fantastic-caverns-viewpoint.jpg)
Python Castle Tours | ![Python Castle Tours in isometric view](docs/landmarks/07-python-castle-isometric.jpg) | ![Python Castle Tours in third person](docs/landmarks/08-python-castle-viewpoint.jpg)
Happy Stroll Glasshouse | ![Happy Stroll Glasshouse in isometric view](docs/landmarks/09-happy-stroll-isometric.jpg) | ![Happy Stroll Glasshouse in third person](docs/landmarks/10-happy-stroll-viewpoint.jpg)
