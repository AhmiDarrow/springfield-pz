package springfield.viewpoint;

import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.util.IdentityHashMap;

import me.zed_0xff.zombie_buddy.Patch;
import viewpoint.world.TileMesh;

/**
 * Build 42 writes WallN, WallW and WallNW with {@code set(name, "", false)}.
 * That stores the name and does not set the IsoFlagType bit. Viewpoint's
 * wall mesh looks only at the bit, misses, and builds the depth-map shell.
 * That shell is the isometric face, so the other side of the wall is open.
 * The edge quad is the mesh Viewpoint uses when the bit is set.
 * That quad is single-sided: the fragment shader discards it when the
 * stored normal faces away from the camera, so a room's outer wall is
 * invisible from inside. The copy below is the same quad with the
 * triangle order reversed and the normal flipped, which is the face
 * the room sees. Roof sheets keep their depth meshes. Windows, doors
 * and translucent rails never carry these solid-wall names.
 */
@Patch(className = "viewpoint.world.TileMeshes", methodName = "create")
public final class PatchSolidWallMesh {
    private static volatile boolean failed;
    private static volatile boolean announced;
    private static final int STRIDE = 8;
    private static final IdentityHashMap<TileMesh, TileMesh> BOTH_SIDES = new IdentityHashMap<>();
    private static Method wall;
    private static Method hasName;
    private static Method properties;
    private static Method spriteName;
    private static Constructor<TileMesh> meshCtor;

    private PatchSolidWallMesh() {}

    @Patch.OnExit
    public static void exit(@Patch.Argument(0) Object sprite,
                            @Patch.Return(readOnly = false) TileMesh mesh) {
        TileMesh solid = quad(sprite);
        if (solid != null) {
            mesh = solid;
        }
    }

    // Public on purpose. ZombieBuddy copies the exit advice into
    // viewpoint.world.TileMeshes, a different package. A package-private
    // method then throws IllegalAccessError and Viewpoint shuts the view off.
    public static TileMesh quad(Object sprite) {
        if (failed || sprite == null) {
            return null;
        }
        try {
            String name = (String) spriteName().invoke(sprite);
            if (!solidSheet(name)) {
                return null;
            }
            Object props = properties().invoke(sprite);
            if (props == null) {
                return null;
            }
            Method has = hasName(props);
            if (named(has, props, "WallNTrans") || named(has, props, "WallWTrans")
                    || named(has, props, "WallNWTrans")) {
                return null;
            }
            boolean north = named(has, props, "WallN") || named(has, props, "WallNW");
            boolean west = named(has, props, "WallW") || named(has, props, "WallNW");
            if (!north && !west) {
                return null;
            }
            TileMesh quad = (TileMesh) wall().invoke(null, north, west);
            TileMesh both = bothSides(quad);
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] solid Viewpoint wall quads, inside and outside");
            }
            return both;
        } catch (Exception e) {
            failed = true;
            System.err.println("[SpringfieldMO] solid wall quads disabled: " + e);
            return null;
        }
    }

    /** Roof sheets are sloped depth meshes that also carry WallN or WallW. */
    static boolean solidSheet(String name) {
        if (name == null) {
            return false;
        }
        String n = name.toLowerCase();
        return n.startsWith("walls_") && !n.contains("roof");
    }

    private static boolean named(Method has, Object props, String key) throws Exception {
        return Boolean.TRUE.equals(has.invoke(props, key));
    }

    private static Method spriteName() throws Exception {
        Method m = spriteName;
        if (m == null) {
            m = Class.forName("zombie.iso.sprite.IsoSprite").getMethod("getName");
            spriteName = m;
        }
        return m;
    }

    private static Method properties() throws Exception {
        Method m = properties;
        if (m == null) {
            m = Class.forName("zombie.iso.sprite.IsoSprite").getMethod("getProperties");
            properties = m;
        }
        return m;
    }

    private static Method hasName(Object props) throws Exception {
        Method m = hasName;
        if (m == null) {
            m = props.getClass().getMethod("has", String.class);
            hasName = m;
        }
        return m;
    }

    /** The outside quad plus the same triangles wound the other way. */
    private static TileMesh bothSides(TileMesh face) throws Exception {
        synchronized (BOTH_SIDES) {
            TileMesh hit = BOTH_SIDES.get(face);
            if (hit != null) {
                return hit;
            }
            float[] src = face.data;
            if (src.length % (STRIDE * 3) != 0) {
                return face;
            }
            float[] doubled = new float[src.length * 2];
            System.arraycopy(src, 0, doubled, 0, src.length);
            int tri = STRIDE * 3;
            for (int t = 0; t < src.length; t += tri) {
                int dst = src.length + t;
                System.arraycopy(src, t, doubled, dst, STRIDE);
                System.arraycopy(src, t + 2 * STRIDE, doubled, dst + STRIDE, STRIDE);
                System.arraycopy(src, t + STRIDE, doubled, dst + 2 * STRIDE, STRIDE);
                flipNormal(doubled, dst);
                flipNormal(doubled, dst + STRIDE);
                flipNormal(doubled, dst + 2 * STRIDE);
            }
            hit = meshCtor().newInstance(doubled);
            BOTH_SIDES.put(face, hit);
            return hit;
        }
    }

    private static void flipNormal(float[] data, int vert) {
        data[vert + 5] = -data[vert + 5];
        data[vert + 6] = -data[vert + 6];
        data[vert + 7] = -data[vert + 7];
    }

    private static Constructor<TileMesh> meshCtor() throws Exception {
        Constructor<TileMesh> ctor = meshCtor;
        if (ctor == null) {
            ctor = TileMesh.class.getDeclaredConstructor(float[].class);
            ctor.setAccessible(true);
            meshCtor = ctor;
        }
        return ctor;
    }

    private static Method wall() throws Exception {
        Method m = wall;
        if (m == null) {
            m = Class.forName("viewpoint.world.TileMeshes")
                    .getDeclaredMethod("wall", boolean.class, boolean.class);
            m.setAccessible(true);
            wall = m;
        }
        return m;
    }
}
