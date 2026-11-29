import os, unittest
from helpers import *
from apkanalyzer.package import Package
from apkanalyzer import apkdiff, dexdiff


def apk(t, name, entries):
    return Package(build_zip(os.path.join(t, name), entries))


def dex_with(*classes):
    return build_dex(list(classes))


class StructureDiffTests(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()

    def test_added_removed_changed_same(self):
        a = apk(self.t, "a.apk", {"AndroidManifest.xml": b"m", "res/x.xml": b"1", "assets/same": b"s", "old.txt": b"o", "META-INF/CERT.RSA": b"a"})
        b = apk(self.t, "b.apk", {"AndroidManifest.xml": b"m", "res/x.xml": b"2", "assets/same": b"s", "new.txt": b"n", "META-INF/CERT.RSA": b"b"})
        r = apkdiff.compare_structure(a, b)
        self.assertEqual(r["added"], ["new.txt"])
        self.assertEqual(r["removed"], ["old.txt"])
        self.assertEqual(sorted(r["changed"]), ["META-INF/CERT.RSA", "res/x.xml"])
        self.assertEqual(r["same_count"], 2)
        e = {x["name"]: x for x in r["entries"]}
        self.assertEqual(e["res/x.xml"]["sha256_a"] == e["res/x.xml"]["sha256_b"], False)
        self.assertIn("size_a", e["res/x.xml"])
        self.assertIn("signing metadata", e["META-INF/CERT.RSA"]["note"])

    def test_same_size_different_hash_is_changed_and_different_size_alone_is_not_proof(self):
        a = apk(self.t, "a.apk", {"classes.dex": b"A" * 100, "assets/p": b"x" * 10, "assets/q": b"same"})
        b = apk(self.t, "b.apk", {"classes.dex": b"B" * 100, "assets/p": b"x" * 10 + b"y", "assets/q": b"same"})
        r = apkdiff.compare_structure(a, b)
        e = {x["name"]: x for x in r["entries"]}
        self.assertEqual(e["classes.dex"]["status"], "changed")
        self.assertIn("same size, different content", e["classes.dex"]["note"])
        self.assertIn("dex-diff.json", e["classes.dex"]["code_verdict"])         # size/hash never decide "code changed"
        self.assertEqual(e["classes.dex"]["byte_diff"]["differing_bytes"], 100)
        self.assertEqual(e["assets/q"]["status"], "same")

    def test_identical_content_different_compression_is_same(self):
        a = Package(build_zip(os.path.join(self.t, "a.apk"), {"x": b"data" * 1000}, deflate=True))
        b = Package(build_zip(os.path.join(self.t, "b.apk"), {"x": b"data" * 1000}, deflate=False))
        self.assertEqual(apkdiff.compare_structure(a, b)["summary"]["same"], 1)

    def test_byte_diff_and_text_diff(self):
        d = apkdiff.byte_diff(b"abcdefgh", b"abcXefgh")
        self.assertEqual((d["first_diff_offset"], d["differing_bytes"], d["common_prefix_bytes"], d["common_suffix_bytes"]), (3, 1, 3, 4))
        d2 = apkdiff.byte_diff(b"abc", b"abcdef")
        self.assertEqual((d2["first_diff_offset"], d2["common_prefix_bytes"]), (3, 3))
        a = apk(self.t, "a.apk", {"assets/c.json": b'{"v": 1}\n'})
        b = apk(self.t, "b.apk", {"assets/c.json": b'{"v": 2}\n'})
        td = apkdiff.compare_structure(a, b)["entries"][0]["text_diff"]
        self.assertTrue(any(l.startswith("-{") for l in td["diff"]) and any(l.startswith("+{") for l in td["diff"]))

    def test_unreadable_entry_is_reported(self):
        path = build_zip(os.path.join(self.t, "c.apk"), {"AndroidManifest.xml": b"m", "assets/big": b"A" * 5000}, deflate=False)
        data = bytearray(get(path)); data[data.index(b"A" * 100) + 10] ^= 0xFF; put(path, bytes(data))
        r = apkdiff.compare_structure(Package(path), apk(self.t, "ok.apk", {"AndroidManifest.xml": b"m", "assets/big": b"A" * 5000}))
        self.assertEqual(r["summary"]["unreadable"], 1)


class DexDiffTests(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()

    def cmp(self, ea, eb):
        return dexdiff.compare_dex(apk(self.t, "a.apk", ea), apk(self.t, "b.apk", eb))

    def test_single_dex_identical(self):
        d = dex_with(cls("Lcom/x/A;", methods=[meth("f")]))
        r = self.cmp({"classes.dex": d}, {"classes.dex": d})
        self.assertEqual(r["structural"]["dex_same"], ["classes.dex"])
        self.assertEqual(r["class"]["unchanged_count"], 1)
        self.assertEqual(r["class"]["added"]["count"] + r["class"]["removed"]["count"] + r["class"]["changed"]["count"], 0)

    def test_dex_added_and_removed_multi_dex(self):
        d1 = dex_with(cls("Lcom/x/A;")); d2 = dex_with(cls("Lcom/x/B;")); d3 = dex_with(cls("Lcom/x/C;"))
        r = self.cmp({"classes.dex": d1, "classes2.dex": d2}, {"classes.dex": d1, "classes3.dex": d3})
        s = r["structural"]
        self.assertEqual((s["dex_added"], s["dex_removed"], s["dex_same"]), (["classes3.dex"], ["classes2.dex"], ["classes.dex"]))
        self.assertEqual([c["class"] for c in r["class"]["added"]["items"]], ["com.x.C"])
        self.assertEqual([c["class"] for c in r["class"]["removed"]["items"]], ["com.x.B"])
        self.assertEqual(s["total_classes"], {"a": 2, "b": 2})

    def test_class_and_method_level_changes(self):
        a = dex_with(cls("Lcom/x/A;", methods=[meth("keep"), meth("gone"), meth("edit", code=Code().const4(0, 1).return_void()), meth("acc", access=1)],
                         fields=[("f", "I", 1)]))
        b = dex_with(cls("Lcom/x/A;", methods=[meth("keep"), meth("added"), meth("edit", code=Code().const4(0, 2).return_void()), meth("acc", access=2)],
                         fields=[("f", "I", 1), ("g", "I", 1)]))
        r = self.cmp({"classes.dex": a}, {"classes.dex": b})
        ch = r["class"]["changed"]["items"][0]
        self.assertEqual(ch["class"], "com.x.A")
        self.assertIn("fields changed", ch["reasons"])
        m = r["method"]["by_class"]["com.x.A"]
        self.assertEqual((m["added"], m["removed"]), (["added()V"], ["gone()V"]))
        reasons = {c["method"]: c["reasons"] for c in m["changed"]}
        self.assertEqual(sorted(reasons), ["acc()V", "edit()V"])
        self.assertIn("instructions differ", reasons["edit()V"])
        self.assertTrue(reasons["acc()V"][0].startswith("access"))
        self.assertEqual((r["method"]["added_total"], r["method"]["removed_total"], r["method"]["changed_total"]), (1, 1, 2))
        self.assertIn("classes.dex", r["byte_level"])                              # byte-level evidence is kept separate

    def test_only_a_string_constant_changed_is_detected_at_method_level(self):
        mk = lambda text: dex_with(cls("Lcom/x/A;", methods=[meth("m", code=Code(2, 1, 1).const_string(0, text).return_void())]))
        r = self.cmp({"classes.dex": mk("v1")}, {"classes.dex": mk("v2")})
        self.assertEqual([c["method"] for c in r["method"]["by_class"]["com.x.A"]["changed"]], ["m()V"])

    def test_hash_differs_but_classes_identical(self):
        c1, c2 = cls("Lcom/x/A;", methods=[meth("f")]), cls("Lcom/x/B;", methods=[meth("g")])
        r = self.cmp({"classes.dex": dex_with(c1, c2)}, {"classes.dex": dex_with(c2, c1)})     # class_defs reordered
        self.assertEqual(r["structural"]["dex_changed"], ["classes.dex"])
        self.assertEqual(r["raw_hash_differs_but_classes_identical"], ["classes.dex"])
        self.assertEqual(r["class"]["changed"]["count"], 0)

    def test_class_moved_between_dex(self):
        a, b = cls("Lcom/x/A;", methods=[meth("f")]), cls("Lcom/x/B;")
        r = self.cmp({"classes.dex": dex_with(a, b)}, {"classes.dex": dex_with(b), "classes2.dex": dex_with(a)})
        self.assertEqual([(m["class"], m["dex_a"], m["dex_b"]) for m in r["class"]["moved_between_dex"]["items"]],
                         [("com.x.A", "classes.dex", "classes2.dex")])

    def test_zip_containing_extracted_dex(self):
        d1 = dex_with(cls("Lcom/x/A;")); d2 = dex_with(cls("Lcom/x/A;"), cls("Lcom/x/N;"))
        r = self.cmp({"classes.dex": d1}, {"classes.dex": d2})                     # plain ZIPs, no manifest
        self.assertEqual([c["class"] for c in r["class"]["added"]["items"]], ["com.x.N"])

    def test_malformed_dex_is_reported_and_others_still_compared(self):
        good = dex_with(cls("Lcom/x/A;"))
        r = self.cmp({"classes.dex": good, "classes2.dex": b"dex\n035\0" + b"\0" * 20}, {"classes.dex": good, "classes2.dex": good})
        files = {f["name"]: f for f in r["structural"]["files"]}
        self.assertIn("error_a", files["classes2.dex"])
        self.assertEqual(r["structural"]["total_classes"]["a"], 1)

    def test_packages_added_removed(self):
        r = self.cmp({"classes.dex": dex_with(cls("Lold/pkg/A;"), cls("Lcom/keep/K;"))}, {"classes.dex": dex_with(cls("Lnew/pkg/A;"), cls("Lcom/keep/K;"))})
        self.assertEqual((r["class"]["packages_added"], r["class"]["packages_removed"]), (["new.pkg"], ["old.pkg"]))


if __name__ == "__main__":
    unittest.main()
