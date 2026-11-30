package springfield.savebuffer;

import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;

/** Replaces the game's fixed 10 MiB save buffer. Rooms, alarms, keys and
 *  safehouses are written through it; the buffer does not grow on its own. */
public final class SaveBuffer {
    public static final int SIZE = 64 * 1024 * 1024;
    public static String status = "save buffer not changed yet";

    private SaveBuffer() {}

    public static void enlarge() {
        try {
            Class<?> slice = Class.forName("zombie.iso.SliceY");
            Field bufferF = slice.getField("SliceBuffer");
            Field readerF = slice.getField("sliceBufferReader");
            Field writerF = slice.getField("sliceBufferWriter");
            Field lockF = slice.getField("SliceBufferLock");
            Object lock = lockF.get(null);
            synchronized (lock) {
                ByteBuffer current = (ByteBuffer) bufferF.get(null);
                int have = current.capacity();
                if (have >= SIZE) {
                    status = "save buffer already " + (have / (1024 * 1024)) + " MiB";
                    return;
                }
                ByteBuffer bigger = ByteBuffer.allocate(SIZE);
                Object reader = newBufferHelper(
                        "zombie.core.network.ByteBufferReader", bigger);
                Object writer = newBufferHelper(
                        "zombie.core.network.ByteBufferWriter", bigger);
                putStatic(bufferF, bigger);
                putStatic(readerF, reader);
                putStatic(writerF, writer);
                ByteBuffer now = (ByteBuffer) bufferF.get(null);
                if (now.capacity() < SIZE) {
                    status = "save buffer NOT changed (still "
                            + (now.capacity() / (1024 * 1024)) + " MiB)";
                    return;
                }
                status = "save buffer 64 MiB (the game's "
                        + (have / (1024 * 1024)) + " MiB)";
            }
        } catch (Throwable t) {
            status = "save buffer unchanged (" + t.getClass().getSimpleName()
                    + ": " + t.getMessage()
                    + "): towns with more rooms than 10 MiB holds lose room state on save";
        }
    }

    private static Object newBufferHelper(String className, ByteBuffer buffer) throws Exception {
        Class<?> type = Class.forName(className);
        Constructor<?> ctor = type.getConstructor(ByteBuffer.class);
        return ctor.newInstance(buffer);
    }

    private static void putStatic(Field field, Object value) throws Exception {
        field.setAccessible(true);
        try {
            field.set(null, value);
            return;
        } catch (IllegalAccessException ignored) {
            // Java 12+ refuses a plain set on a static final field.
        }
        Field unsafeField = Class.forName("sun.misc.Unsafe").getDeclaredField("theUnsafe");
        unsafeField.setAccessible(true);
        Object unsafe = unsafeField.get(null);
        Method base = unsafe.getClass().getMethod("staticFieldBase", Field.class);
        Method offset = unsafe.getClass().getMethod("staticFieldOffset", Field.class);
        Method put = unsafe.getClass().getMethod("putObject", Object.class, long.class, Object.class);
        Object owner = base.invoke(unsafe, field);
        long where = (Long) offset.invoke(unsafe, field);
        put.invoke(unsafe, owner, where, value);
    }
}
