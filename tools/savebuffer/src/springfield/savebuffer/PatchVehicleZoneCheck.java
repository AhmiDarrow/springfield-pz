package springfield.savebuffer;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;

import me.zed_0xff.zombie_buddy.Patch;

/**
 * Build 42's IsoMetaGrid.checkVehiclesZones drops vehicle zones that repeat an
 * earlier one's x, y, width and height. It does that by comparing every zone
 * with every zone before it, and media/lua/server/metazones/metazoneHandler.lua
 * runs it once per map folder. Kentucky's 9,686 parking stalls make that about
 * 47 million comparisons. Springfield's 146,571 make about 10.7 billion, which
 * was most of a 100-260 second world load.
 *
 * This does the same in one pass: walk the list in order, keep a zone the
 * first time its (x, y, w, h) is seen, drop it every later time. The same
 * zones survive in the same order. If anything here is not as expected, the
 * game's own method runs instead.
 */
@Patch(className = "zombie.iso.IsoMetaGrid", methodName = "checkVehiclesZones")
public final class PatchVehicleZoneCheck {
    private PatchVehicleZoneCheck() {}

    /** Returns true when the work is done here and the original must be skipped. */
    @Patch.OnEnter(skipOn = true)
    public static boolean enter(@Patch.This Object grid) {
        return VehicleZoneCheck.run(grid);
    }

    /** Public: ZombieBuddy copies the advice into IsoMetaGrid, another package. */
    public static final class VehicleZoneCheck {
        private static volatile boolean failed;
        private static volatile boolean announced;

        private VehicleZoneCheck() {}

        public static boolean run(Object grid) {
            if (failed || grid == null) {
                return false;
            }
            try {
                Field listField = grid.getClass().getField("vehiclesZones");
                @SuppressWarnings("unchecked")
                List<Object> zones = (List<Object>) listField.get(grid);
                int before = zones.size();
                if (before < 2) {
                    return true;
                }
                Class<?> zoneClass = Class.forName("zombie.iso.zones.Zone", false, grid.getClass().getClassLoader());
                Method getX = zoneClass.getMethod("getX");
                Method getY = zoneClass.getMethod("getY");
                Field w = zoneClass.getField("w");
                Field h = zoneClass.getField("h");
                HashSet<Key> seen = new HashSet<>(before * 2);
                ArrayList<Object> kept = new ArrayList<>(before);
                for (Object zone : zones) {
                    Key key = new Key((Integer) getX.invoke(zone), (Integer) getY.invoke(zone), w.getInt(zone), h.getInt(zone));
                    if (seen.add(key)) {
                        kept.add(zone);
                    }
                }
                if (kept.size() != before) {
                    zones.clear();
                    zones.addAll(kept);
                }
                if (!announced) {
                    announced = true;
                    System.out.println("[SpringfieldMO] vehicle zone check in one pass: " + before
                            + " zones, " + (before - kept.size()) + " duplicates dropped");
                }
                return true;
            } catch (Throwable t) {
                failed = true;
                System.err.println("[SpringfieldMO] one-pass vehicle zone check off, the game's own runs: " + t);
                return false;
            }
        }

        /** The four values the game compares, compared exactly. */
        public record Key(int x, int y, int w, int h) {}
    }
}
