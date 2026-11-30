package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.Patch;
import zombie.iso.IsoCell;
import zombie.iso.IsoGridSquare;
import zombie.iso.IsoObject;

/**
 * No generated edge pieces on the map's paving.
 *
 * In every chunk the game grows (one with an empty ground square, which is
 * most chunks of a map that stores only what is built) it runs
 * AttachmentsHandler.applyAttachments over all 64 squares: each floor takes an
 * edge sprite from every neighbour whose ground ranks above its own
 * (worldgen.priorities: Water, the grasses, sand, dirt, and the roads last).
 * So a pavement between two lawns took grass on both sides, and a road with
 * water beside it took the water's edge and looked like river while it still
 * walked like road (found 2026-11-23). Vanilla's streets never see this: its
 * chunks are stored whole (5 paved chunks with an empty square in all of
 * Kentucky, 2.2 million here).
 *
 * Off the vanilla map this skips attach for a square whose floor is paving
 * (FloorMaterial Road_*). The edge pieces the map itself laid are tiles of the
 * lot and stay.
 */
@Patch(className = "zombie.iso.worldgen.attachments.AttachmentsHandler", methodName = "attach")
public final class PatchPavingAttachments {
    /** Vanilla Kentucky is cells 0..77 by 0..62 of 256 squares (media/maps/Muldraugh, KY). */
    static final int VANILLA_X = 78 * 256;
    static final int VANILLA_Y = 63 * 256;
    private static volatile boolean announced;

    private PatchPavingAttachments() {}

    @Patch.OnEnter(skipOn = true)
    public static boolean enter(@Patch.Argument(0) IsoCell cell, @Patch.Argument(1) int x, @Patch.Argument(2) int y) {
        return paved(cell, x, y);
    }

    // Public on purpose: ZombieBuddy copies the enter advice into the game's class.
    public static boolean paved(IsoCell cell, int x, int y) {
        if (cell == null || !offVanillaMap(x, y)) {
            return false;
        }
        try {
            IsoGridSquare square = cell.getGridSquare(x, y, 0);
            IsoObject floor = square == null ? null : square.getFloor();
            if (floor == null || floor.getSprite() == null) {
                return false;
            }
            if (!paving(floor.getSprite().getProperties().get("FloorMaterial"))) {
                return false;
            }
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] generated ground lays no edge pieces on the map's paving");
            }
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    public static boolean paving(String floorMaterial) {
        return floorMaterial != null && floorMaterial.startsWith("Road_");
    }

    public static boolean offVanillaMap(int x, int y) {
        return x >= VANILLA_X || y >= VANILLA_Y;
    }
}
