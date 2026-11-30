package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.Patch;

/** Staggers on The Kept and the Blue Man mostly do not take. */
@Patch(className = "zombie.characters.IsoZombie", methodName = "setStaggerBack")
public final class PatchLegendStagger {
    private PatchLegendStagger() {}

    @Patch.OnEnter
    public static void enter(@Patch.This Object self,
                             @Patch.Argument(value = 0, readOnly = false) boolean staggerBack) {
        staggerBack = LegendSteady.filter(self, staggerBack, 1);
    }
}
