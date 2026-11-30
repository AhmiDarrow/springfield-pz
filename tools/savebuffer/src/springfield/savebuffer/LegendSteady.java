package springfield.savebuffer;

import java.lang.reflect.Method;
import java.util.HashMap;
import java.util.concurrent.ThreadLocalRandom;

/**
 * The big Legends keep their feet. A street zombie goes down to any
 * critical hit and staggers to most blows; The Kept is about 9 ft and the
 * Blue Man about 8 ft. The two patches below ask this class whether a
 * knockdown or a stagger the game is about to set should stand.
 *
 * Game classes are reached by reflection (see PatchLegendScale).
 */
public final class LegendSteady {
    /** Chance in 100 that the Legend shrugs it off: {knockdown, stagger}. */
    private static final HashMap<String, int[]> RESIST = new HashMap<>();
    private static volatile boolean failed;
    private static volatile boolean announced;
    private static Class<?> zombie;
    private static Method hasModData;
    private static Method getModData;
    private static Method rawget;
    private static Method getHealth;

    static {
        RESIST.put("The Kept", new int[] {92, 80});
        RESIST.put("Blue Man", new int[] {85, 65});
    }

    private LegendSteady() {}

    /** @return the value the game should store. kind 0 knockdown, 1 stagger. */
    public static boolean filter(Object chr, boolean value, int kind) {
        if (!value || failed || chr == null) {
            return value;
        }
        try {
            if (zombie == null) {
                init(chr.getClass().getClassLoader());
            }
            if (!zombie.isInstance(chr) || !Boolean.TRUE.equals(hasModData.invoke(chr))) {
                return value;
            }
            Object title = rawget.invoke(getModData.invoke(chr), "sgfLegend");
            if (title == null) {
                return value;
            }
            int[] resist = RESIST.get(title.toString());
            if (resist == null) {
                return value;
            }
            // a dying Legend falls like anything else
            if (((Number) getHealth.invoke(chr)).floatValue() <= 0.0f) {
                return value;
            }
            if (!announced) {
                announced = true;
                System.out.println("[SpringfieldMO] Legend knockdown resistance active (" + title + ")");
            }
            return ThreadLocalRandom.current().nextInt(100) >= resist[kind];
        } catch (Throwable e) {
            failed = true;
            System.err.println("[SpringfieldMO] Legend knockdown resistance disabled: " + e);
            return value;
        }
    }

    private static synchronized void init(ClassLoader loader) throws Exception {
        Class<?> chr = Class.forName("zombie.characters.IsoGameCharacter", false, loader);
        hasModData = chr.getMethod("hasModData");
        getModData = chr.getMethod("getModData");
        getHealth = chr.getMethod("getHealth");
        rawget = Class.forName("se.krka.kahlua.vm.KahluaTable", false, loader).getMethod("rawget", Object.class);
        zombie = Class.forName("zombie.characters.IsoZombie", false, loader);
    }
}
