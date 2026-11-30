package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.Patch;
import zombie.iso.IsoWorld;
import zombie.iso.worldgen.WorldGenChunk;
import zombie.iso.worldgen.biomes.Biome;
import zombie.iso.worldgen.biomes.IBiome;
import zombie.iso.worldgen.maps.BiomeMap;

/**
 * The land the game grows on the squares the map leaves out, from the map's
 * own biome maps instead of from noise.
 *
 * The map stores what is built and leaves plain ground to the game
 * (tools/pack_ground.py). The game grows every 8x8 chunk that has an empty
 * square as wilderness (WorldGenChunk.generateChunks) and asks getBiome for
 * the kind of land, which answers from simplex noise: a lake, a sand bank or
 * a pine wood, wherever the noise falls. The biome maps the map ships
 * (maps/biomemap_X_Y.png) are only read for chunks stored whole. So a back
 * yard came up as water, and a road that crossed it took the water's edge
 * pieces (found 2026-11-23).
 *
 * Off the vanilla map this answers getBiome with the biome named
 * "sgf_<grey>." for the biome map's grey level on that square. The biomes
 * are in the map's WorldGenOverride.lua, each with the map's own ground.
 * Where the map has no biome map, or no biome of that name, the game's answer
 * stands. The way is Real USA's (its BiomePatch).
 */
@Patch(className = "zombie.iso.worldgen.WorldGenChunk", methodName = "getBiome")
public final class PatchMapBiome {
    private static volatile boolean broken;
    private static volatile boolean announced;
    private static volatile Zones last;

    private PatchMapBiome() {}

    /** One chunk's grey levels, kept for the 64 squares that ask one after another. */
    private static final class Zones {
        final int cx;
        final int cy;
        final int[] grey;

        Zones(int cx, int cy, int[] grey) {
            this.cx = cx;
            this.cy = cy;
            this.grey = grey;
        }
    }

    @Patch.OnExit
    public static void exit(@Patch.This Object self, @Patch.Argument(0) int x, @Patch.Argument(1) int y,
                            @Patch.Return(readOnly = false) IBiome biome) {
        IBiome own = at(self, x, y);
        if (own != null) {
            biome = own;
        }
    }

    // Public on purpose: ZombieBuddy copies the exit advice into the game's class.
    public static IBiome at(Object self, int x, int y) {
        if (broken || !PatchPavingAttachments.offVanillaMap(x, y)) {
            return null;
        }
        try {
            int cx = Math.floorDiv(x, 8);
            int cy = Math.floorDiv(y, 8);
            Zones z = last;
            if (z == null || z.cx != cx || z.cy != cy) {
                BiomeMap map = IsoWorld.instance.getBiomeMap();
                int[] grey = map == null ? null : map.getZones(cx, cy, BiomeMap.Type.BIOME);
                z = new Zones(cx, cy, grey);
                last = z;
            }
            if (z.grey == null) {
                return null;
            }
            IBiome own = ((WorldGenChunk) self).getMapBiome(x, y, name(z.grey[Math.floorMod(y, 8) * 8 + Math.floorMod(x, 8)]));
            if (own == null || own == Biome.DEFAULT_BIOME) {
                return null;
            }
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] generated ground takes its biome from the map's biome maps");
            }
            return own;
        } catch (Throwable t) {
            broken = true;
            System.err.println("[SpringfieldMO] biome maps not used for generated ground: " + t);
            return null;
        }
    }

    /** The dot ends the name: the game matches a map biome by the start of its name. */
    public static String name(int grey) {
        return "sgf_" + grey + ".";
    }
}
