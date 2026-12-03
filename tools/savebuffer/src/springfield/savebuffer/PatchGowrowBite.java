package springfield.savebuffer;

import java.lang.reflect.Method;
import java.util.List;

import me.zed_0xff.zombie_buddy.Patch;

/** Add a non-Knox bite to the body part injured by a confirmed Gowrow attack. */
@Patch(className = "zombie.characters.BodyDamage.BodyDamage", methodName = "DamageFromAnimal")
public final class PatchGowrowBite {
    private PatchGowrowBite() {}

    @Patch.OnEnter
    public static void enter(@Patch.This Object body, @Patch.Argument(0) Object animal,
                             @Patch.Local("gowrowHealthBefore") float[] before) {
        try {
            before = snapshot(body, animal);
        } catch (ReflectiveOperationException error) {
            System.err.println("[SpringfieldMO] Could not inspect Gowrow's hit: " + error);
        }
    }

    @Patch.OnExit
    public static void exit(@Patch.This Object body, @Patch.Local("gowrowHealthBefore") float[] before) {
        if (before != null) {
            try {
                bite(body, before);
            } catch (ReflectiveOperationException error) {
                System.err.println("[SpringfieldMO] Could not apply Gowrow's bite: " + error);
            }
        }
    }

    public static float[] snapshot(Object body, Object animal) throws ReflectiveOperationException {
        if (animal == null || !"sgfgowrow".equals(animal.getClass().getMethod("getAnimalType").invoke(animal))) {
            return null;
        }
        Object target = body.getClass().getMethod("getParentChar").invoke(body);
        if (target != null && Boolean.TRUE.equals(target.getClass().getMethod("isGodMod").invoke(target))) {
            return null;
        }
        List<?> parts = parts(body);
        Method health = parts.get(0).getClass().getMethod("getHealth");
        float[] before = new float[parts.size()];
        for (int i = 0; i < before.length; i++) {
            before[i] = ((Number) health.invoke(parts.get(i))).floatValue();
        }
        return before;
    }

    public static void bite(Object body, float[] before) throws ReflectiveOperationException {
        List<?> parts = parts(body);
        Class<?> type = parts.get(0).getClass();
        Method health = type.getMethod("getHealth");
        for (int i = 0; i < before.length; i++) {
            Object part = parts.get(i);
            if (((Number) health.invoke(part)).floatValue() < before[i]) {
                type.getMethod("SetBitten", boolean.class, boolean.class).invoke(part, true, false);
                float existing = ((Number) type.getMethod("getBiteTime").invoke(part)).floatValue();
                type.getMethod("setBiteTime", float.class).invoke(part, Math.max(existing, 24f));
                type.getMethod("generateBleeding").invoke(part);
                body.getClass().getMethod("ReduceGeneralHealth", float.class).invoke(body, 16f);
                return;
            }
        }
    }

    private static List<?> parts(Object body) throws ReflectiveOperationException {
        return (List<?>) body.getClass().getMethod("getBodyParts").invoke(body);
    }
}
