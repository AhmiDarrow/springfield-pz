package springfield.viewpoint;

import me.zed_0xff.zombie_buddy.Patch;
import zombie.iso.areas.IsoRoom;

/** Notes which of our rooms Viewpoint is about to ceil (see CaveCeilings). */
@Patch(className = "viewpoint.world.Ceilings", methodName = "basement")
public final class PatchCaveCeilingRoom {
    private PatchCaveCeilingRoom() {}

    @Patch.OnExit
    public static void exit(@Patch.Argument(0) IsoRoom room) {
        note(room);
    }

    // Public on purpose: ZombieBuddy copies the exit advice into Viewpoint's class.
    public static void note(IsoRoom room) {
        try {
            CaveCeilings.room(room == null ? null : room.getName());
        } catch (Throwable t) {
            CaveCeilings.room(null);
        }
    }
}
