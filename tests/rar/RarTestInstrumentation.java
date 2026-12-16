package com.thegwchr.fuzzy.rartest;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import android.util.Base64;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

public final class RarTestInstrumentation extends Instrumentation {
    private static final String VALID_RAR =
        "UmFyIRoHAM+QcwAADQAAAAAAAAAJl3QggCkABwAAAAcAAAACun0Zem4DYz0d" +
        "MAkAIAAAAEZJTEUxLlRYVGZpbGUxDQo8d3QggCkABwAAAAcAAAAC48NfeHED" +
        "Yz0dMAkAIAAAAEZJTEUyLlRYVGZpbGUyDQrEPXsAQAcA";
    private static final String ENCRYPTED_RAR =
        "UmFyIRoHAM6Zc4AADQAAAAAAAAC5PWsXQCo7KTFMRRa743HEkQGnfYjGSpKH" +
        "t825oSyxCV2WDs3/AhC15uLyC1vdqD3ZMfc1QT5xF6bbvZU5vlm7C1ewuX2z" +
        "pB/y0IluICILdJAyPey4XXsY0qQOAhCYeXgNFqlwuBxUOrk9axdAKjspjUYt" +
        "P7PIL6k2eg0gENTs9Q==";

    private Method addMethod;
    private Field resultFiles;
    private int passed;
    private int failed;
    private final StringBuilder report = new StringBuilder();

    @Override
    public void onStart() {
        super.onStart();
        Bundle result = new Bundle();
        try {
            Context target = getTargetContext();
            Class<?> owner = Class.forName("com.thegwchr.fuzzy.NSModFiles", true, target.getClassLoader());
            addMethod = owner.getDeclaredMethod("add", File.class, String.class, InputStream.class);
            addMethod.setAccessible(true);
            Class<?> resultType = Class.forName("com.thegwchr.fuzzy.NSModFiles$Result", true, target.getClassLoader());
            resultFiles = resultType.getDeclaredField("files");
            resultFiles.setAccessible(true);

            byte[] base = Base64.decode(VALID_RAR, Base64.DEFAULT);
            byte[] valid = renameRar4Member(base, "FILE1.TXT", "common.rpf");
            byte[] traversal = renameRar4Member(base, "FILE1.TXT", "../common.rpf");
            byte[] malformed = Arrays.copyOf(valid, Math.max(20, valid.length / 2));
            byte[] encrypted = Base64.decode(ENCRYPTED_RAR, Base64.DEFAULT);

            runCase("valid RAR import", new TestBody() { public void run() throws Exception { testRar(target, "valid-rar", valid); } });
            runCase("path traversal containment", new TestBody() { public void run() throws Exception { testTraversal(target, traversal); } });
            runCase("malformed RAR rejected and staging cleaned", new TestBody() { public void run() throws Exception { expectFailure(target, "malformed-rar", "broken.rar", malformed); } });
            runCase("encrypted RAR rejected and staging cleaned", new TestBody() { public void run() throws Exception { expectFailure(target, "encrypted-rar", "encrypted.rar", encrypted); } });
            runCase("ZIP regression", new TestBody() { public void run() throws Exception { testZip(target); } });
            runCase("RPF regression", new TestBody() { public void run() throws Exception { testRpf(target); } });
        } catch (Throwable t) {
            failed++;
            report.append("FAIL instrumentation setup: ").append(stack(t)).append('\n');
        }

        result.putInt("passed", passed);
        result.putInt("failed", failed);
        result.putString("stream", report.toString());
        result.putString("shortMsg", "RAR migration ART tests");
        finish(failed == 0 ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }

    private interface TestBody { void run() throws Exception; }

    private void runCase(String name, TestBody body) {
        try {
            body.run();
            passed++;
            report.append("PASS ").append(name).append('\n');
        } catch (Throwable t) {
            failed++;
            report.append("FAIL ").append(name).append(": ").append(stack(t)).append('\n');
        }
    }

    private static String stack(Throwable t) {
        StringBuilder b = new StringBuilder();
        b.append(t.getClass().getName()).append(": ").append(t.getMessage());
        Throwable c = t.getCause();
        if (c != null) b.append(" [cause: ").append(c.getClass().getName()).append(": ").append(c.getMessage()).append(']');
        return b.toString();
    }

    private Object invokeAdd(File root, String name, byte[] data) throws Exception {
        if (!root.exists() && !root.mkdirs()) throw new AssertionError("Cannot create test root " + root);
        try {
            return addMethod.invoke(null, root, name, new ByteArrayInputStream(data));
        } catch (InvocationTargetException e) {
            Throwable cause = e.getCause();
            if (cause instanceof Exception) throw (Exception) cause;
            throw new RuntimeException(cause);
        }
    }

    @SuppressWarnings("unchecked")
    private List<String> importedFiles(Object result) throws Exception {
        return (List<String>) resultFiles.get(result);
    }

    private File testRoot(Context target, String label) throws Exception {
        File base = new File(target.getFilesDir(), "rar-art-tests");
        File root = new File(new File(base, label), "game");
        deleteTree(new File(base, label));
        if (!root.mkdirs()) throw new AssertionError("Cannot create " + root);
        return root;
    }

    private static void deleteTree(File file) throws Exception {
        if (!file.exists()) return;
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) for (File child : children) deleteTree(child);
        }
        if (!file.delete()) throw new AssertionError("Cannot delete " + file);
    }

    private static byte[] read(File file) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[4096];
            int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
        }
        return out.toByteArray();
    }

    private static String readAscii(File file) throws Exception {
        return new String(read(file), StandardCharsets.US_ASCII);
    }

    private void testRar(Context target, String label, byte[] rar) throws Exception {
        File root = testRoot(target, label);
        Object result = invokeAdd(root, "fixture.rar", rar);
        assertTrue(importedFiles(result).contains("common.rpf"), "Result omitted common.rpf");
        assertEquals("file1\r\n", readAscii(new File(root, "common.rpf")), "RAR content mismatch");
        assertFalse(new File(root, ".ns/stage").exists(), "Successful RAR import left stage directory");
    }

    private void testTraversal(Context target, byte[] rar) throws Exception {
        File root = testRoot(target, "path-traversal");
        File outside = new File(new File(root, ".ns"), "common.rpf");
        if (outside.exists() && !outside.delete()) throw new AssertionError("Cannot clear outside sentinel");
        Object result = invokeAdd(root, "traversal.rar", rar);
        assertTrue(importedFiles(result).contains("common.rpf"), "Traversal-normalized RAR was not imported");
        assertEquals("file1\r\n", readAscii(new File(root, "common.rpf")), "Traversal-normalized content mismatch");
        assertFalse(outside.exists(), "RAR wrote outside the game root");
        assertFalse(new File(root, ".ns/stage").exists(), "Traversal RAR left stage directory");
    }

    private void expectFailure(Context target, String label, String archiveName, byte[] data) throws Exception {
        File root = testRoot(target, label);
        boolean rejected = false;
        try {
            invokeAdd(root, archiveName, data);
        } catch (Exception expected) {
            rejected = true;
        }
        assertTrue(rejected, label + " was unexpectedly accepted");
        assertFalse(new File(root, ".ns/stage").exists(), label + " left staging directory");
    }

    private void testZip(Context target) throws Exception {
        File root = testRoot(target, "zip-regression");
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
            zip.putNextEntry(new ZipEntry("common.rpf"));
            zip.write("zip-regression".getBytes(StandardCharsets.US_ASCII));
            zip.closeEntry();
        }
        Object result = invokeAdd(root, "regression.zip", bytes.toByteArray());
        assertTrue(importedFiles(result).contains("common.rpf"), "ZIP result omitted common.rpf");
        assertEquals("zip-regression", readAscii(new File(root, "common.rpf")), "ZIP content mismatch");
    }

    private void testRpf(Context target) throws Exception {
        File root = testRoot(target, "rpf-regression");
        Object result = invokeAdd(root, "common.rpf", "rpf-regression".getBytes(StandardCharsets.US_ASCII));
        assertTrue(importedFiles(result).contains("common.rpf"), "RPF result omitted common.rpf");
        assertEquals("rpf-regression", readAscii(new File(root, "common.rpf")), "RPF content mismatch");
    }

    private static void assertTrue(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void assertFalse(boolean condition, String message) {
        if (condition) throw new AssertionError(message);
    }

    private static void assertEquals(String expected, String actual, String message) {
        if (!expected.equals(actual)) throw new AssertionError(message + ": expected=" + expected + " actual=" + actual);
    }

    private static int u16(byte[] b, int p) {
        return (b[p] & 255) | ((b[p + 1] & 255) << 8);
    }

    private static long u32(byte[] b, int p) {
        return ((long) b[p] & 255L) |
               (((long) b[p + 1] & 255L) << 8) |
               (((long) b[p + 2] & 255L) << 16) |
               (((long) b[p + 3] & 255L) << 24);
    }

    private static void put16(byte[] b, int p, int value) {
        b[p] = (byte) value;
        b[p + 1] = (byte) (value >>> 8);
    }

    private static byte[] renameRar4Member(byte[] data, String from, String to) throws Exception {
        byte[] signature = new byte[] {0x52, 0x61, 0x72, 0x21, 0x1a, 0x07, 0x00};
        for (int i = 0; i < signature.length; i++) {
            if (data[i] != signature[i]) throw new AssertionError("Fixture is not RAR4");
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(data, 0, 7);
        int pos = 7;
        boolean found = false;
        while (pos + 7 <= data.length) {
            int type = data[pos + 2] & 255;
            int headerSize = u16(data, pos + 5);
            if (headerSize < 7 || pos + headerSize > data.length) throw new AssertionError("Invalid RAR4 header");
            byte[] header = Arrays.copyOfRange(data, pos, pos + headerSize);
            if (type == 0x74) {
                int nameSize = u16(header, 26);
                int nameStart = 32;
                if (nameStart + nameSize > header.length) throw new AssertionError("Invalid RAR4 filename size");
                String oldName = new String(header, nameStart, nameSize, StandardCharsets.US_ASCII);
                byte[] replacement = oldName.equals(from) ? to.getBytes(StandardCharsets.US_ASCII) :
                                     Arrays.copyOfRange(header, nameStart, nameStart + nameSize);
                if (oldName.equals(from)) found = true;
                byte[] newHeader = new byte[header.length - nameSize + replacement.length];
                System.arraycopy(header, 0, newHeader, 0, nameStart);
                System.arraycopy(replacement, 0, newHeader, nameStart, replacement.length);
                System.arraycopy(header, nameStart + nameSize, newHeader, nameStart + replacement.length,
                                 header.length - nameStart - nameSize);
                put16(newHeader, 5, newHeader.length);
                put16(newHeader, 26, replacement.length);
                CRC32 crc = new CRC32();
                crc.update(newHeader, 2, newHeader.length - 2);
                put16(newHeader, 0, (int) crc.getValue() & 0xffff);
                int packedSize = (int) u32(data, pos + 7);
                out.write(newHeader);
                out.write(data, pos + headerSize, packedSize);
                pos += headerSize + packedSize;
            } else {
                out.write(header);
                pos += headerSize;
                if (type == 0x7b) break;
            }
        }
        if (!found) throw new AssertionError("RAR fixture member not found: " + from);
        if (pos < data.length) out.write(data, pos, data.length - pos);
        return out.toByteArray();
    }
}
