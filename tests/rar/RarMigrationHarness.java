import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class RarMigrationHarness {
    private static final Method ADD;
    static {
        try {
            Class<?> owner = Class.forName("com.thegwchr.fuzzy.NSModFiles");
            ADD = owner.getDeclaredMethod("add", File.class, String.class, InputStream.class);
            ADD.setAccessible(true);
        } catch (Exception e) { throw new RuntimeException("Cannot load migrated NSModFiles.add", e); }
    }
    private static Object add(Path root, String name, byte[] bytes) throws Exception {
        Files.createDirectories(root);
        try { return ADD.invoke(null, root.toFile(), name, new ByteArrayInputStream(bytes)); }
        catch (InvocationTargetException e) {
            Throwable cause = e.getCause();
            if (cause instanceof Exception) throw (Exception) cause;
            throw new RuntimeException(cause);
        }
    }
    @SuppressWarnings("unchecked")
    private static List<String> files(Object result) throws Exception {
        Field f = result.getClass().getDeclaredField("files");
        f.setAccessible(true);
        return (List<String>) f.get(result);
    }
    private static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }
    private static void expectFailure(Path root, String name, byte[] bytes, String label) throws Exception {
        boolean failed = false;
        try { add(root, name, bytes); } catch (Exception expected) { failed = true; }
        check(failed, label + " unexpectedly imported");
        check(!Files.exists(root.resolve(".ns/stage")), label + " left staging directory behind");
    }
    private static void testRar(Path base, byte[] archive, String label) throws Exception {
        Path root = base.resolve(label).resolve("game");
        Object result = add(root, "fixture.rar", archive);
        check(files(result).contains("common.rpf"), label + " result omitted common.rpf");
        check(Files.readString(root.resolve("common.rpf"), StandardCharsets.US_ASCII).equals("file1\r\n"),
              label + " extracted content mismatch");
        check(!Files.exists(root.resolve(".ns/stage")), label + " left staging directory behind");
    }
    private static byte[] zipFixture() throws Exception {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
            zip.putNextEntry(new ZipEntry("common.rpf"));
            zip.write("zip-regression".getBytes(StandardCharsets.US_ASCII));
            zip.closeEntry();
        }
        return bytes.toByteArray();
    }
    public static void main(String[] args) throws Exception {
        Path base = Paths.get(args[0]).toAbsolutePath();
        byte[] valid = Files.readAllBytes(Paths.get(args[1]));
        byte[] traversal = Files.readAllBytes(Paths.get(args[2]));
        byte[] malformed = Files.readAllBytes(Paths.get(args[3]));
        byte[] encrypted = Files.readAllBytes(Paths.get(args[4]));

        testRar(base, valid, "valid-rar");

        Path traversalRoot = base.resolve("path-traversal").resolve("game");
        Path outside = traversalRoot.getParent().resolve("common.rpf");
        Files.deleteIfExists(outside);
        testRar(base, traversal, "path-traversal");
        check(!Files.exists(outside), "RAR path traversal wrote outside the game root");

        expectFailure(base.resolve("malformed").resolve("game"), "broken.rar", malformed, "malformed RAR");
        expectFailure(base.resolve("encrypted").resolve("game"), "encrypted.rar", encrypted, "encrypted RAR");

        Path zipRoot = base.resolve("zip-regression").resolve("game");
        Object zipResult = add(zipRoot, "regression.zip", zipFixture());
        check(files(zipResult).contains("common.rpf"), "ZIP result omitted common.rpf");
        check(Files.readString(zipRoot.resolve("common.rpf"), StandardCharsets.US_ASCII).equals("zip-regression"),
              "ZIP regression content mismatch");

        Path rpfRoot = base.resolve("rpf-regression").resolve("game");
        Object rpfResult = add(rpfRoot, "common.rpf", "rpf-regression".getBytes(StandardCharsets.US_ASCII));
        check(files(rpfResult).contains("common.rpf"), "RPF result omitted common.rpf");
        check(Files.readString(rpfRoot.resolve("common.rpf"), StandardCharsets.US_ASCII).equals("rpf-regression"),
              "RPF regression content mismatch");

        System.out.println("PASS valid RAR import");
        System.out.println("PASS traversal archive remains inside game root");
        System.out.println("PASS malformed RAR rejected and staging cleaned");
        System.out.println("PASS encrypted/header-protected RAR rejected and staging cleaned");
        System.out.println("PASS ZIP regression");
        System.out.println("PASS RPF regression");
    }
}
