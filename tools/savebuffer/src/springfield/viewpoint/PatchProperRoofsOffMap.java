package springfield.viewpoint;

import me.zed_0xff.zombie_buddy.Patch;
import zombie.characters.IsoPlayer;

/**
 * "Viewpoint - Proper Roofs" (mod id ViewpointProperRoofs) finishes the roof
 * halves and gable ends the isometric camera never sees from a table made
 * from the vanilla map (its media/properroofs/c_X_Y.txt, Kentucky's cells
 * only). While it is loaded it also answers Viewpoint's "Roofs built from
 * their tiles" and "Vanilla roofs" settings with false near the player, so
 * its own pieces show instead of Viewpoint's. On any other map it has no
 * pieces to place (the log says "0 placed"), and with Viewpoint's builder
 * switched off every pitched roof stands open on its west and north side.
 * Off the vanilla map this hands the roofs back to Viewpoint's own builder,
 * as if Proper Roofs were not loaded. It does nothing in Kentucky, in the
 * menus, or when the add-on is absent.
 */
@Patch(className = "properroofs.Patch_RoofBuilderOff", methodName = "off")
public final class PatchProperRoofsOffMap {
    /** Vanilla Kentucky is cells 0..77 by 0..62 of 256 squares (media/maps/Muldraugh, KY). */
    static final int VANILLA_X = 78 * 256;
    static final int VANILLA_Y = 63 * 256;
    private static volatile boolean announced;

    private PatchProperRoofsOffMap() {}

    @Patch.OnExit
    public static void exit(@Patch.Return(readOnly = false) boolean off) {
        if (off && offVanillaMap()) {
            off = false;
        }
    }

    // Public on purpose: ZombieBuddy copies the exit advice into Proper Roofs' class.
    public static boolean offVanillaMap() {
        try {
            IsoPlayer player = IsoPlayer.getInstance();
            if (player == null || !outside(player.getX(), player.getY())) {
                return false;
            }
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] Proper Roofs has no table for this map; "
                        + "Viewpoint builds the roofs here");
            }
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    public static boolean outside(float x, float y) {
        return x >= VANILLA_X || y >= VANILLA_Y;
    }
}
