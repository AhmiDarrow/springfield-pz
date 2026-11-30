package springfield.viewpoint;

import me.zed_0xff.zombie_buddy.Patch;
import zombie.iso.sprite.IsoSprite;
import zombie.iso.sprite.IsoSpriteManager;

/** Gives the cave rock in place of Viewpoint's dark basement tile (see CaveCeilings). */
@Patch(className = "viewpoint.world.BuildingFacades", methodName = "sprite")
public final class PatchCaveCeilingArt {
    private static volatile boolean announced;

    private PatchCaveCeilingArt() {}

    @Patch.OnExit
    public static void exit(@Patch.Argument(0) String asked,
                            @Patch.Return(readOnly = false) IsoSprite sprite) {
        IsoSprite ours = swap(asked);
        if (ours != null) {
            sprite = ours;
        }
    }

    // Public on purpose: ZombieBuddy copies the exit advice into Viewpoint's class.
    public static IsoSprite swap(String asked) {
        try {
            String art = CaveCeilings.take(asked);
            if (art == null) {
                return null;
            }
            IsoSprite ours = IsoSpriteManager.instance.getSprite(art);
            if (ours != null && !announced) {
                announced = true;
                System.out.println("[SpringfieldMO] cave ceilings in rock");
            }
            return ours;
        } catch (Throwable t) {
            return null;
        }
    }
}
