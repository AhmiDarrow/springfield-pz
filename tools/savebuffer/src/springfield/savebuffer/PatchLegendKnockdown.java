package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.Patch;

/** Knockdowns on The Kept and the Blue Man mostly do not take. */
@Patch(className = "zombie.characters.IsoGameCharacter", methodName = "setKnockedDown")
public final class PatchLegendKnockdown {
    private PatchLegendKnockdown() {}

    @Patch.OnEnter
    public static void enter(@Patch.This Object self,
                             @Patch.Argument(value = 0, readOnly = false) boolean knockedDown) {
        knockedDown = LegendSteady.filter(self, knockedDown, 0);
    }
}
