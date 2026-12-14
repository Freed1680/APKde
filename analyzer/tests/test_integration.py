import json, os, subprocess, sys, unittest
from helpers import *
from apkanalyzer.analyze import run_analysis
from apkanalyzer.single import run_single_analysis
from apkanalyzer import cli


@unittest.skipUnless(have_gcc(), "gcc not available (native part of the scenario needs a real library)")
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls_):
        cls_.t = tmpdir()
        cls_.paths = scenario(cls_.t)
        cls_.out = os.path.join(cls_.t, "out")
        cls_.index = run_analysis(cls_.paths["base"], cls_.paths["other"], cls_.out, lib_name="hela.so",
                                  custom_keep="com.example.game.menu, com.nope.Missing")

    def j(self, name):
        return json.loads(get(os.path.join(self.out, name), "r"))

    def test_all_expected_files_exist_and_parse(self):
        for f in ("analysis.json", "structure-diff.json", "dex-diff.json", "native-report.json", "menu-candidates.json", "manifests.json",
                  "manifest-diff.json", "keep-report.json"):
            self.j(f)
        for f in ("summary.md", "keep-packages.txt", "keep-classes.txt", "jni-symbols.txt", "analyzer.log"):
            self.assertTrue(os.path.getsize(os.path.join(self.out, f)) > 0, f)
        self.assertEqual(self.index["errors"], [])

    def test_structure_and_dex_results(self):
        s = self.j("structure-diff.json")
        self.assertEqual(s["added"], ["classes2.dex", "res/layout/float_menu.xml"])
        self.assertIn("lib/x86_64/hela.so", s["changed"])
        self.assertIn("classes.dex", s["changed"])
        d = self.j("dex-diff.json")
        self.assertEqual(d["structural"]["dex_added"], ["classes2.dex"])
        self.assertEqual(sorted(c["class"] for c in d["class"]["added"]["items"]),
                         ["com.example.game.FloatMenu", "com.example.game.FloatMenu$Item", "com.example.game.MenuActivity", "com.example.game.menu.Theme"])
        self.assertEqual([c["class"] for c in d["class"]["removed"]["items"]], ["com.lib.Third"])
        self.assertEqual([c["class"] for c in d["class"]["changed"]["items"]], ["com.example.game.MainActivity"])
        self.assertEqual(d["method"]["by_class"]["com.example.game.MainActivity"]["changed"][0]["method"], "onCreate(Landroid/os/Bundle;)V")

    def test_manifest_diff(self):
        m = self.j("manifest-diff.json")
        self.assertEqual(m["permissions_added"], ["android.permission.SYSTEM_ALERT_WINDOW"])
        self.assertEqual(sorted(c["name"] for c in m["components_added"]), ["com.example.game.FloatService", "com.example.game.MenuActivity"])

    def test_native_report_base_and_other(self):
        n = self.j("native-report.json")
        self.assertTrue(n["target_found"])
        base, other = n["base"]["target"][0], n["other"]["target"][0]
        self.assertEqual((base["abi"], base["stripped"]), ("x86_64", True))
        self.assertTrue(n["base"]["target"][0]["tool_crosscheck"].get("match", True))
        confirmed = {m["method"]: m for m in other["native_methods"] if m["confidence"] == "Confirmed"}
        for need in ("nativeInit", "nativeAdd", "openMenu", "do_it"):
            self.assertIn(need, confirmed)
        self.assertTrue(all(m["class"] is None for m in base["native_methods"] if m["how"] == "RegisterNatives table"))   # base DEX has no FloatMenu
        diff = n["diff"][0]
        self.assertEqual(diff["status"], "changed")
        self.assertIn("Java_com_example_game_Extra_added", diff["jni_symbols_added"])

    def test_menu_candidates_have_required_fields_and_evidence(self):
        doc = self.j("menu-candidates.json")
        self.assertIn("hints only", doc["disclaimer"].lower().replace("search ", ""))
        top = doc["candidates"][0]
        for k in ("package", "class", "methods", "source_dex", "native_libraries", "reasons", "evidence", "confidence", "score"):
            self.assertIn(k, top)
        names = [c["class"] for c in doc["candidates"]]
        self.assertIn("com.example.game.MenuActivity", names)
        self.assertEqual(next(c for c in doc["candidates"] if c["class"] == "com.example.game.MenuActivity")["confidence"], "High")
        self.assertEqual(doc["candidates"][0]["confidence"], "High")

    def test_keep_lists(self):
        pk = [l for l in get(os.path.join(self.out, "keep-packages.txt"), "r").splitlines() if not l.startswith("#")]
        kc = [l for l in get(os.path.join(self.out, "keep-classes.txt"), "r").splitlines() if not l.startswith("#")]
        self.assertIn("com.example.game", pk)                              # manifest package
        self.assertIn("com.example.game.menu", pk)                         # user package merged in
        self.assertIn("com.nope.Missing", kc)                              # user class kept even if unmatched
        self.assertIn("com.example.game.MenuActivity", kc)
        self.assertIn("com.example.game.FloatMenu$Item", kc)               # nested
        self.assertNotIn("com.example.game.Extra", kc)                     # decoded from a symbol but absent from DEX: not invented
        rep = self.j("keep-report.json")
        self.assertEqual([u["entry"] for u in rep["unmatched_user_entries"]], ["com.nope.Missing"])
        self.assertEqual([u["class"] for u in rep["unmatched_auto_entries"]], ["com.example.game.Extra"])
        jl = get(os.path.join(self.out, "jni-symbols.txt"), "r")
        self.assertIn("Java_com_example_game_MenuActivity_openMenu\tcom.example.game.MenuActivity\topenMenu", jl)

    def test_summary_is_readable(self):
        s = get(os.path.join(self.out, "summary.md"), "r")
        self.assertIn("MenuActivity", s)
        self.assertIn("hash", s)


class RobustnessTests(unittest.TestCase):
    def test_corrupt_dex_and_lib_do_not_stop_the_run(self):
        t = tmpdir()
        good = build_dex([cls("Lcom/x/A;", methods=[meth("f")])])
        a = build_zip(os.path.join(t, "a.apk"), {"AndroidManifest.xml": manifest("com.x", activities=[".A"]), "classes.dex": good,
                                                  "lib/arm64-v8a/hela.so": b"\x7fELF" + b"\x02\x01\x01" + b"\0" * 20})
        b = build_zip(os.path.join(t, "b.apk"), {"AndroidManifest.xml": b"corrupt manifest", "classes.dex": good[:150], "classes2.dex": good,
                                                  "lib/arm64-v8a/hela.so": os.urandom(500)})
        idx = run_analysis(a, b, os.path.join(t, "out"))
        self.assertEqual(idx["errors"], [])
        d = json.loads(get(os.path.join(t, "out", "dex-diff.json"), "r"))
        files = {f["name"]: f for f in d["structural"]["files"]}
        self.assertIn("error_b", files["classes.dex"])
        n = json.loads(get(os.path.join(t, "out", "native-report.json"), "r"))
        self.assertTrue(all("error" in r for r in n["base"]["target"] + n["other"]["target"]))
        self.assertTrue(any(i["code"] == "bad-manifest" for i in idx["inputs"]["other"]["issues"]))

    def test_no_native_library_and_identical_inputs(self):
        t = tmpdir()
        a = build_zip(os.path.join(t, "a.apk"), {"AndroidManifest.xml": manifest("com.x", activities=[".A"]), "classes.dex": build_dex([cls("Lcom/x/A;")])})
        import shutil
        shutil.copy(a, os.path.join(t, "b.apk"))
        idx = run_analysis(a, os.path.join(t, "b.apk"), os.path.join(t, "out"))
        self.assertEqual(idx["structure"]["changed"], 0)
        self.assertTrue(any(i["code"] == "identical-inputs" for i in idx["inputs"]["base"]["issues"]))
        n = json.loads(get(os.path.join(t, "out", "native-report.json"), "r"))
        self.assertFalse(n["target_found"])
        self.assertIn("not found", n["warning"])

    def test_two_zips_of_extracted_dex(self):
        t = tmpdir()
        a = build_zip(os.path.join(t, "a.zip"), {"classes.dex": build_dex([cls("Lcom/x/A;")])})
        b = build_zip(os.path.join(t, "b.zip"), {"classes.dex": build_dex([cls("Lcom/x/A;"), cls("Lcom/x/B;")])})
        idx = run_analysis(a, b, os.path.join(t, "out"))
        self.assertEqual(idx["dex"]["classes_added"], 1)
        self.assertEqual(idx["errors"], [])

    def test_inputs_are_not_modified(self):
        t = tmpdir()
        p = scenario(t, gcc=False)
        before = {k: sha for k, sha in ((k, __import__("hashlib").sha256(get(v)).hexdigest()) for k, v in p.items())}
        run_analysis(p["base"], p["other"], os.path.join(t, "out"))
        after = {k: __import__("hashlib").sha256(get(v)).hexdigest() for k, v in p.items()}
        self.assertEqual(before, after)


class SingleAnalysisTests(unittest.TestCase):
    def test_single_apk_emits_inventory_native_candidates_and_keep_outputs(self):
        t = tmpdir()
        paths = scenario(t, gcc=False)
        out = os.path.join(t, "single")
        index = run_single_analysis(paths["base"], out, lib_name="hela.so")
        self.assertEqual(index["mode"], "single")
        self.assertIsNone(index["other"])
        self.assertGreater(index["dex"]["class_count"], 0)
        self.assertIn("dex-inventory.json", index["files"])
        for name in ("analysis.json", "manifests.json", "dex-inventory.json", "native-report.json",
                     "menu-candidates.json", "keep-report.json", "keep-classes.txt", "summary.md"):
            path = os.path.join(out, name)
            self.assertTrue(os.path.isfile(path), name)
            if name.endswith(".json"):
                json.loads(get(path, "r"))
        summary = get(os.path.join(out, "summary.md"), "r")
        self.assertIn("Single APK Analysis", summary)
        self.assertNotIn("Compare APK:", summary)

    def test_single_cli_command_accepts_one_input(self):
        t = tmpdir()
        paths = scenario(t, gcc=False)
        out = os.path.join(t, "cli-single")
        result = subprocess.run([sys.executable, "-m", "apkanalyzer", "analyze-single",
                                 "--base", paths["base"], "--out", out],
                               cwd=os.path.dirname(HERE), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.isfile(os.path.join(out, "analysis.json")))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "apkanalyzer", *args], cwd=os.path.dirname(HERE), capture_output=True, text=True)

    def test_validate_exit_codes(self):
        t = tmpdir()
        p = scenario(t, gcc=False)
        ok = self.run_cli("validate", p["base"], p["other"])
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(json.loads(ok.stdout)["ok"])
        junk = put(os.path.join(t, "junk.apk"), os.urandom(2000))
        bad = self.run_cli("validate", p["base"], junk)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("not a ZIP", bad.stdout)

    def test_validate_reports_hostile_names(self):
        t = tmpdir()
        z = build_zip(os.path.join(t, "h.apk"), {"AndroidManifest.xml": b"x", "../../etc/x": b"y", "classes.dex": b"dex\n035\0" + b"\0" * 200})
        r = self.run_cli("validate", z)
        self.assertEqual(r.returncode, 0)
        self.assertIn("unsafe-entries", r.stdout)

    def test_analyze_cli_and_custom_keep_files(self):
        t = tmpdir()
        p = scenario(t, gcc=False)
        kf = put(os.path.join(t, "custom-keep.txt"), "# mine\ncom.example.game.Util\ncom.lib\n", "w")
        r = self.run_cli("analyze", "--base", p["base"], "--other", p["other"], "--out", os.path.join(t, "o"), "--custom-keep-file", kf,
                         "--custom-keep", "com.example.game.menu.Theme")
        self.assertEqual(r.returncode, 0, r.stderr)
        kc = get(os.path.join(t, "o", "keep-classes.txt"), "r")
        kp = get(os.path.join(t, "o", "keep-packages.txt"), "r")
        self.assertIn("com.example.game.Util", kc)
        self.assertIn("com.example.game.menu.Theme", kc)
        self.assertIn("com.lib", kp)
        bad = self.run_cli("analyze", "--base", os.path.join(t, "nope.apk"), "--other", p["other"], "--out", os.path.join(t, "o2"))
        self.assertEqual(bad.returncode, 2)

    def test_smali_diff_cli(self):
        t = tmpdir()
        for side, body in (("a", ".method public f()V\n    .locals 1\n    .line 5\n    const/4 v0, 0x1\n    return-void\n.end method\n"),
                           ("b", ".method public f()V\n    .locals 1\n    .line 9\n    const/4 v0, 0x2\n    return-void\n.end method\n.method public g()V\n    return-void\n.end method\n")):
            d = os.path.join(t, side, "smali", "com", "x")
            os.makedirs(d)
            put(os.path.join(d, "A.smali"), ".class public Lcom/x/A;\n" + body, "w")
        out = os.path.join(t, "s.json")
        self.assertEqual(self.run_cli("smalidiff", os.path.join(t, "a"), os.path.join(t, "b"), "--out", out).returncode, 0)
        r = json.loads(get(out, "r"))
        ch = r["changed"]["items"][0]
        self.assertEqual((ch["class"], ch["methods_added"]), ("com.x.A", ["g()V"]))
        self.assertEqual(ch["methods_changed"][0]["method"], "f()V")
        self.assertTrue(any("0x2" in l for l in ch["methods_changed"][0]["diff"]))
        # a pure line-number change is NOT a change
        put(os.path.join(t, "a", "smali", "com", "x", "A.smali"), ".class public Lcom/x/A;\n.method public f()V\n    .locals 1\n    .line 99\n    const/4 v0, 0x1\n    return-void\n.end method\n", "w")
        put(os.path.join(t, "b", "smali", "com", "x", "A.smali"), ".class public Lcom/x/A;\n.method public f()V\n    .locals 1\n    .line 3\n    const/4 v0, 0x1\n    return-void\n.end method\n", "w")
        self.run_cli("smalidiff", os.path.join(t, "a"), os.path.join(t, "b"), "--out", out)
        self.assertEqual(json.loads(get(out, "r"))["changed"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
