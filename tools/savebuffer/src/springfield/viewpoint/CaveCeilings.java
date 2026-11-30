package springfield.viewpoint;

/**
 * Which ceiling art Viewpoint lays over an underground room. Viewpoint ceils every room
 * below ground with one dark tile (viewpoint.world.Ceilings: floors_exterior_street_01_16,
 * fetched straight after Ceilings.basement(room) answers). Our caves get their rock and
 * the cold storage its limestone (sheet cave_sgf_01, tools/make_cave_tiles.py); the
 * bunker, and every house's own basement, keep Viewpoint's. The two patches either side
 * are PatchCaveCeilingRoom and PatchCaveCeilingArt.
 */
public final class CaveCeilings {
    public static final String VIEWPOINT_ART = "floors_exterior_street_01_16";
    public static final String ROCK = "cave_sgf_01_0";
    public static final String LIMESTONE = "cave_sgf_01_20";
    // set by the room patch and used up by the art patch; per thread, as chunks may be built on workers
    private static final ThreadLocal<String> NEXT = new ThreadLocal<>();

    private CaveCeilings() {}

    /** The art for a room of this name, or null to leave Viewpoint's. */
    public static String artFor(String room) {
        if (room == null || !room.startsWith("sgf_")) {
            return null;
        }
        switch (room) {
            case "sgf_cheesebunker":
            case "sgf_arms":
            case "sgf_sealed":
            case "sgf_lab":
            case "sgf_cages":
            case "sgf_albinolab":
            case "sgf_gatehouse":
                return null;
            case "sgf_warehouse":
            case "sgf_leaseoffice":
            case "sgf_stairwell":
            case "sgf_cheesecold":
            case "sgf_lecompte":
                return LIMESTONE;
            default:
                return ROCK;
        }
    }

    public static void room(String name) {
        String art = artFor(name);
        if (art == null) {
            NEXT.remove();
        } else {
            NEXT.set(art);
        }
    }

    /** The art to give instead of the asked-for tile, or null. */
    public static String take(String asked) {
        if (!VIEWPOINT_ART.equals(asked)) {
            return null;
        }
        String art = NEXT.get();
        NEXT.remove();
        return art;
    }
}
