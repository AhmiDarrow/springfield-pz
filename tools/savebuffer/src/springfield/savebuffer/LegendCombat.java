package springfield.savebuffer;

import java.lang.instrument.Instrumentation;

import me.zed_0xff.zombie_buddy.Exposer;

@Exposer.LuaClass(name = "SpringfieldLegendCombat")
public final class LegendCombat {
    private static boolean bitePatchBound;

    private LegendCombat() {}

    /** Rebind after the game's mod stack is loaded, including launchers that preload BodyDamage. */
    public static synchronized void bindGowrowBite() {
        if (bitePatchBound) {
            return;
        }
        try {
            Class<?> loader = Class.forName("me.zed_0xff.zombie_buddy.Loader");
            var field = loader.getDeclaredField("g_instrumentation");
            field.setAccessible(true);
            var instrumentation = (Instrumentation) field.get(null);
            var bodyDamage = Class.forName("zombie.characters.BodyDamage.BodyDamage");
            instrumentation.retransformClasses(bodyDamage);
            bitePatchBound = true;
        } catch (ReflectiveOperationException | java.lang.instrument.UnmodifiableClassException error) {
            System.err.println("[SpringfieldMO] Could not rebind Gowrow's bite patch: " + error);
        }
    }

    /** The native attack path assigns an opponent automatically for animal targets only. */
    public static void setGowrowOpponent(Object animal, Object player) throws ReflectiveOperationException {
        animal.getClass().getField("fightingOpponent").set(animal, player);
    }
}
