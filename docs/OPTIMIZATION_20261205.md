# World optimization: measured 2026-12-05 (box)

Applied (safe):
- Lua LoadGridsquare: SpringfieldLandmarks built an "x:y" string for EVERY loaded square (millions per session);
  now a numeric x->y table lookup (no allocation on the 99.99% of squares that are not signs).
- SpringfieldSide (1865 revolver) unhooks LoadGridsquare once placed; SpringfieldCheese bunker horde unhooks
  EveryOneMinute once data.done. (Commit "Lua: landmark signs ...")
- Earlier in this update: rebuilt big floors (containers 5.40M -> 1.42M on rebuilt levels), Underground lights 407 -> ~275/level.

Measured, fine (no action):
- Lights: ours 2.66 per 100 room squares, 1.25 per room; vanilla (147 ref cells) 2.71 and 1.14. Whole map lights 1.344M -> 1.228M.
- Duplicate stacked objects (same sprite twice on one square): ~83k of 659M objects (0.013%), vanilla ref 0.04%. Not worth a pass.
- Other per-minute Lua: Legends onMinute loops 11 sites only when Springfield + legends on; RVCompat OnTick removes itself after the first tick.
- Zombie density already matched to vanilla per area kind (zombie_density.py).

Remaining, with expected payoff:
1. Containers outside the rebuilt buildings: ours 8.62 per 100 room squares vs vanilla 7.17 (+20%). Levels over 20/100 sq hold 20.5% of
   our containers (vanilla 8.9%): 3,328 levels, ~470k containers above a 10/100 sq cap. Capping those (furnish_rooms/house stamps)
   would cut ~12% of all containers -> less loot-roll work on chunk load and smaller saves. Loot-balance change: needs Joe's OK.
2. worldmap.xml (126.9 MB) ships beside worldmap.xml.bin (14.4 MB). The game reads the .bin; vanilla Muldraugh also ships both
   (6.1 MB xml / 0.9 MB bin), and the map-files scan may look for the .xml, so dropping it is NOT safe without an in-game test.
   Payoff if it works: -127 MB download/install (Workshop compresses, so maybe -20..30 MB actual transfer). Test: copy the mod,
   delete worldmap.xml, open the world map in a test save.
3. Giant rooms that hurt pathing/lighting: the biggest remaining levels are apartment towers like 210_208 b12 (1,080 rooms,
   16 sq/room), which look like real flats; nothing obviously wrong. A pathing check (rooms > 2,000 sq with no internal walls)
   would be next.
4. Empty town ground is grown by the game each time a chunk first loads (worldgen); the vacant-lot pass writes only ~125k squares,
   so map size impact is small (+~2 MB). Writing all empty town ground instead would add ~1 GB: not recommended.
