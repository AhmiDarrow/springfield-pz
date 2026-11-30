package springfield.savebuffer;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.HashMap;

import me.zed_0xff.zombie_buddy.Patch;

/**
 * The game draws every zombie at one size; only animals have a size of
 * their own (ModelSlotRenderData.finalScale, set from the animal's data).
 * A Local Legend is a zombie wearing a whole-body mesh, so its mesh has to
 * fit the standard skeleton. This sets the draw scale for the Legends that
 * are not man-sized, from the sgfLegend tag the map's Lua puts in the
 * zombie's mod data. A standard zombie is taken as 6 ft.
 *
 * The game's classes are reached by reflection: they are compiled for a
 * newer Java than this jar is built with.
 */
@Patch(className = "zombie.core.skinnedmodel.model.ModelSlotRenderData", methodName = "initModel")
public final class PatchLegendScale {
    private static final HashMap<String, Float> SCALE = new HashMap<>();
    private static volatile boolean failed;
    private static volatile boolean announced;
    private static Field character;
    private static Field finalScale;
    private static Class<?> zombie;
    private static Method hasModData;
    private static Method getModData;
    private static Method rawget;

    static {
        SCALE.put("The Kept", 1.5f);    // about 9 ft
        SCALE.put("Blue Man", 1.33f);   // about 8 ft
        SCALE.put("Ratman", 0.8f);      // hunched, under 5 ft
    }

    private PatchLegendScale() {}

    @Patch.OnExit
    public static void exit(@Patch.This Object self) {
        apply(self);
    }

    // Public: the advice above is copied into the game's class.
    public static void apply(Object self) {
        if (failed || self == null) {
            return;
        }
        try {
            if (character == null) {
                init(self.getClass());
            }
            Object chr = character.get(self);
            if (!zombie.isInstance(chr) || !Boolean.TRUE.equals(hasModData.invoke(chr))) {
                return;
            }
            Object table = getModData.invoke(chr);
            Object title = rawget.invoke(table, "sgfLegend");
            if (title == null) {
                return;
            }
            Float scale = SCALE.get(title.toString());
            if (scale == null) {
                return;
            }
            finalScale.setFloat(self, finalScale.getFloat(self) * scale);
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] Legend draw scale active (" + title + " x" + scale + ")");
            }
        } catch (Throwable e) {
            failed = true;
            System.err.println("[SpringfieldMO] Legend draw scale disabled: " + e);
        }
    }

    private static synchronized void init(Class<?> data) throws Exception {
        ClassLoader loader = data.getClassLoader();
        zombie = Class.forName("zombie.characters.IsoZombie", false, loader);
        Class<?> chr = Class.forName("zombie.characters.IsoGameCharacter", false, loader);
        hasModData = chr.getMethod("hasModData");
        getModData = chr.getMethod("getModData");
        rawget = Class.forName("se.krka.kahlua.vm.KahluaTable", false, loader).getMethod("rawget", Object.class);
        finalScale = data.getField("finalScale");
        character = data.getField("character");
    }

    /** The scale a Legend title is drawn at (1 for the man-sized ones). */
    public static float scaleFor(String title) {
        Float s = SCALE.get(title);
        return s == null ? 1.0f : s;
    }
}
