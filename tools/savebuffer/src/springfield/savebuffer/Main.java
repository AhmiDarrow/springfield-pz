package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.PatchEngine;

/** ZombieBuddy calls this when the mod's jar loads, before a world is saved. */
public final class Main {
    /** Viewpoint's patches live outside this package, so ZombieBuddy's own
     *  scan of springfield.savebuffer never reads them. They name Viewpoint
     *  classes (viewpoint.world.TileMesh), and without Viewpoint installed
     *  reading them throws NoClassDefFoundError. */
    static final String VIEWPOINT_PATCHES = "springfield.viewpoint";
    static final String VIEWPOINT_CLASS = "viewpoint.world.TileMeshes";

    private Main() {}

    public static void main(String[] args) {
        SaveBuffer.enlarge();
        System.out.println("[SpringfieldMO] " + SaveBuffer.status);
        viewpoint();
    }

    /** The Viewpoint wall fixes, only when Viewpoint is loaded. ZombieBuddy
     *  loads Java mods in mod order, so Viewpoint must sit above SpringfieldMO
     *  for this to see it; if it does not, the fixes stay off and nothing else
     *  changes. Nothing here can stop the save buffer above. */
    static void viewpoint() {
        ClassLoader loader = Main.class.getClassLoader();
        try {
            Class.forName(VIEWPOINT_CLASS, false, loader);
        } catch (Throwable absent) {
            System.out.println("[SpringfieldMO] Viewpoint not loaded; its wall fixes stay off");
            return;
        }
        try {
            // No loader: ZombieBuddy then scans the mod jars it knows, as it does for its own scan.
            // Given the game's loader it finds nothing ("Scanned 0 classes") and says no more.
            PatchEngine.applyPatches(VIEWPOINT_PATCHES, null);
            System.out.println("[SpringfieldMO] Viewpoint found; wall fixes on");
        } catch (Throwable t) {
            System.err.println("[SpringfieldMO] Viewpoint wall fixes not applied: " + t);
        }
    }
}
