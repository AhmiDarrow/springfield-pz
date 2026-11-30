package viewpoint.world;

/**
 * Compile-time stand-in for Viewpoint's viewpoint.world.TileMesh, so
 * springfield.viewpoint.PatchSolidWallMesh builds without Viewpoint.jar
 * (Viewpoint ships Java 25 class files; the JDK here is 21). Never packaged:
 * at runtime the patch only loads when Viewpoint is present, and then uses
 * Viewpoint's real class. Members match Viewpoint 0.1.6.2: public final
 * float[] data, and a package-private TileMesh(float[]) the patch reaches by
 * reflection.
 */
public final class TileMesh {
    public final float[] data;

    TileMesh(float[] data) {
        this.data = data;
    }
}
