package springfield.savebuffer;

import me.zed_0xff.zombie_buddy.Exposer;

@Exposer.LuaClass(name = "SpringfieldSave")
public final class Api {
    private Api() {}

    public static String status() {
        return SaveBuffer.status;
    }
}
