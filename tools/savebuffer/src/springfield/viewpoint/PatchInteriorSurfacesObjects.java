package springfield.viewpoint;

import java.lang.reflect.Method;
import java.util.List;

import me.zed_0xff.zombie_buddy.Patch;

/**
 * "Viewpoint - Interior Surfaces" (mod id ViewpointSurface, jar 1.3.1.118)
 * was compiled against 42.21, where IsoGridSquare.getObjects() returned
 * PZArrayList. On 42.22 it returns java.util.List, so the add-on's one
 * call to it throws NoSuchMethodError from inside Viewpoint's chunk mesher,
 * the level's mesh build aborts, and walls go missing in the 3D view.
 * This answers that call with the 42.22 method. It does nothing when the
 * add-on is absent or has been updated.
 */
@Patch(className = "vpinteriors.Pz", methodName = "objects")
public final class PatchInteriorSurfacesObjects {
    private static volatile Method getObjects;
    private static volatile boolean announced;

    private PatchInteriorSurfacesObjects() {}

    @Patch.OnEnter(skipOn = true)
    public static boolean enter() {
        return true;
    }

    @Patch.OnExit(onThrowable = Throwable.class)
    public static void exit(@Patch.Argument(0) Object square,
                            @Patch.Return(readOnly = false) List<?> objects,
                            @Patch.Thrown(readOnly = false) Throwable thrown) {
        List<?> answer = objects(square);
        if (answer != null) {
            objects = answer;
            thrown = null;
        }
    }

    public static List<?> objects(Object square) {
        if (square == null) {
            return null;
        }
        try {
            Method m = getObjects;
            if (m == null) {
                m = square.getClass().getMethod("getObjects");
                getObjects = m;
            }
            Object out = m.invoke(square);
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldSave] Interior Surfaces getObjects shim active");
            }
            return out instanceof List ? (List<?>) out : null;
        } catch (Throwable t) {
            return null;
        }
    }
}
