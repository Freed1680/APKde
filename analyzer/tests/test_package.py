import os, struct, unittest, warnings, zipfile
from helpers import *
from apkanalyzer import util
from apkanalyzer.package import Package, PackageError, unsafe_name, category


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()

    def test_unsafe_names_reported_and_never_extracted(self):
        hostile = {"../evil.txt": b"x", "/abs.txt": b"x", "a/../../b.txt": b"x", "C:\\win.txt": b"x", "ok/fine.txt": b"ok"}
        p = Package(build_zip(os.path.join(self.t, "h.apk"), hostile))
        codes = [(i["code"], i["entry"]) for i in p.issues]
        for n in ("../evil.txt", "/abs.txt", "a/../../b.txt", "C:\\win.txt"):
            self.assertIn(("unsafe-name", n), codes, n)
        dest = os.path.join(self.t, "dest")
        done = p.extract(dest)
        self.assertEqual(done, ["ok/fine.txt"])
        for root, _d, files in os.walk(self.t):                      # nothing escaped the destination
            for f in files:
                self.assertNotIn(f, ("evil.txt", "abs.txt", "b.txt", "win.txt"))
        self.assertFalse(os.path.exists(os.path.join(self.t, "evil.txt")))

    def test_unsafe_name_function(self):
        self.assertIsNone(unsafe_name("res/layout/a.xml"))
        self.assertIsNotNone(unsafe_name("..\\x"))
        self.assertIsNotNone(unsafe_name("a\x00b"))

    def test_duplicate_entries_reported(self):
        path = os.path.join(self.t, "d.apk")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("assets/x", b"one")
                z.writestr("assets/x", b"two")
        p = Package(path)
        self.assertEqual(p.duplicates(), {"assets/x": 2})
        self.assertIn("duplicate-entry", [i["code"] for i in p.issues])
        self.assertEqual(p.read("assets/x"), b"one")             # first one is used, deterministically
        self.assertEqual(p.read("assets/x", 1), b"two")

    def test_corrupt_and_missing_inputs(self):
        with self.assertRaises(PackageError):
            Package(os.path.join(self.t, "missing.apk"))
        junk = os.path.join(self.t, "junk.apk")
        put(junk, os.urandom(4096))
        with self.assertRaises(PackageError):
            Package(junk)
        empty = os.path.join(self.t, "empty.apk")
        put(empty, b"")
        with self.assertRaises(PackageError):
            Package(empty)
        good = build_zip(os.path.join(self.t, "g.apk"), {"AndroidManifest.xml": b"x" * 100})
        data = get(good)
        trunc = os.path.join(self.t, "t.apk")
        put(trunc, data[:len(data) // 2])
        with self.assertRaises(PackageError):
            Package(trunc)

    def test_corrupt_entry_crc_is_reported_not_fatal(self):
        path = build_zip(os.path.join(self.t, "c.apk"), {"AndroidManifest.xml": b"manifest", "assets/big": b"A" * 5000}, deflate=False)
        data = bytearray(get(path))
        i = data.index(b"A" * 100)
        data[i + 10] ^= 0xFF                                       # flip a byte inside the stored entry
        put(path, bytes(data))
        p = Package(path)
        self.assertIsNone(p.read("assets/big"))
        self.assertIn("entry-unreadable", [i["code"] for i in p.issues])
        self.assertEqual(p.read("AndroidManifest.xml"), b"manifest")

    def test_kinds_raw_dex_zip_of_dex_and_directory(self):
        dex = build_dex([cls("Lcom/x/A;")])
        raw = os.path.join(self.t, "one.dex")
        put(raw, dex)
        p = Package(raw)
        self.assertEqual((p.kind, p.dex_names()), ("dex", ["classes.dex"]))
        z = Package(build_zip(os.path.join(self.t, "dexes.zip"), {"classes.dex": dex, "classes2.dex": dex, "classes10.dex": dex}))
        self.assertEqual(z.kind, "zip")
        self.assertEqual(z.dex_names(), ["classes.dex", "classes2.dex", "classes10.dex"])   # numeric, not lexical, order
        d = os.path.join(self.t, "tree")
        os.makedirs(os.path.join(d, "lib", "arm64-v8a"))
        put(os.path.join(d, "classes.dex"), dex)
        put(os.path.join(d, "lib", "arm64-v8a", "hela.so"), b"\x7fELF")
        q = Package(d)
        self.assertEqual(q.kind, "dir")
        self.assertEqual(q.dex_names(), ["classes.dex"])
        self.assertEqual(q.lib_names(), ["lib/arm64-v8a/hela.so"])

    def test_size_limit(self):
        path = build_zip(os.path.join(self.t, "s.apk"), {"AndroidManifest.xml": b"m", "assets/huge": b"z" * 5000})
        old = util.MAX_ENTRY_BYTES
        util.MAX_ENTRY_BYTES = 1000
        try:
            p = Package(path)
            self.assertIn("too-large", [i["code"] for i in p.issues])
            self.assertIsNone(p.read("assets/huge"))
        finally:
            util.MAX_ENTRY_BYTES = old

    def test_input_not_modified(self):
        path = build_zip(os.path.join(self.t, "m.apk"), {"AndroidManifest.xml": b"m", "x": b"y"})
        before = util.sha256_file(path)
        p = Package(path)
        p.extract(os.path.join(self.t, "o"))
        p.sha256("x")
        p.close()
        self.assertEqual(before, util.sha256_file(path))

    def test_category(self):
        self.assertEqual(category("classes3.dex"), "dex")
        self.assertEqual(category("lib/arm64-v8a/hela.so"), "native")
        self.assertEqual(category("META-INF/CERT.SF"), "meta-inf")
        self.assertEqual(category("assets/a.json"), "assets")


if __name__ == "__main__":
    unittest.main()
