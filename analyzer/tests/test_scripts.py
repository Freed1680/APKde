import json, os, shutil, subprocess, sys, unittest, zipfile
from pathlib import Path
from helpers import *

REPO = os.path.dirname(os.path.dirname(HERE))
SLIM = os.path.join(REPO, "scripts", "slim.sh")
ORIG = os.path.join(HERE, "slim_original.sh")
sys.path.insert(0, os.path.join(REPO, "scripts"))
import verify_apk                                            # noqa: E402
import assemble_project                                      # noqa: E402
import package_clean_source                                   # noqa: E402\nimport package_clean_source                                   # noqa: E402


def make_tree(root):
    """A SYNTHETIC apktool-style tree (written by hand - not produced by apktool)."""
    r = os.path.join(root, "work", "app")
    for d in ("smali/com/example/game/menu", "smali/com/lib/third", "smali_classes2/com/example/game", "smali_classes2/com/other",
              "res/layout", "res/drawable", "assets", "lib/x86_64", "unknown", "original"):
        os.makedirs(os.path.join(r, d))
    put(os.path.join(r, "AndroidManifest.xml"), '<manifest package="com.example.game"/>', "w")
    for f in ("smali/com/example/game/Main", "smali/com/example/game/menu/Theme", "smali/com/lib/third/T",
              "smali_classes2/com/example/game/MenuActivity", "smali_classes2/com/example/game/MenuActivity$Inner",
              "smali_classes2/com/example/game/MenuActivity$Inner$Deep", "smali_classes2/com/example/game/MenuActivityOther",
              "smali_classes2/com/other/O"):
        put(os.path.join(r, f + ".smali"), ".class L%s;\n" % f, "w")
    put(os.path.join(r, "res/layout/a.xml"), "<x/>", "w"); put(os.path.join(r, "res/drawable/b.png"), b"bin")
    put(os.path.join(r, "assets/x"), b"a"); put(os.path.join(r, "lib/x86_64/h.so"), b"so"); put(os.path.join(r, "unknown/u"), b"u")
    put(os.path.join(r, "original/o"), b"o")
    return root


def files(root):
    return sorted(os.path.relpath(os.path.join(dp, f), root) for dp, _d, fs in os.walk(root) for f in fs)


def run_slim(script, root, args=(), env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(["bash", script, "app", *args], cwd=root, env=e, capture_output=True, text=True)


class SlimTests(unittest.TestCase):
    def tree(self):
        return make_tree(os.path.join(tmpdir(), "t"))

    def test_legacy_usage_identical_to_original_script(self):
        for args in ((), ("com.example.game.menu,com.lib",), ("com.example.game",)):
            a, b = self.tree(), self.tree()
            ra, rb = run_slim(ORIG, a, args), run_slim(SLIM, b, args)
            self.assertEqual((ra.returncode, rb.returncode), (0, 0), (ra.stderr, rb.stderr))
            self.assertEqual(files(a), files(b), args)

    def test_package_and_class_keep_files(self):
        t = self.tree()
        kp, kc = os.path.join(t, "kp.txt"), os.path.join(t, "kc.txt")
        put(kp, "# auto\ncom.lib.third\n", "w")
        put(kc, "com.example.game.MenuActivity\ncom.example.game.menu.Theme # inline\ncom.nope.Missing\n", "w")
        r = run_slim(SLIM, t, env={"KEEP_PACKAGES_FILE": kp, "KEEP_CLASSES_FILE": kc})
        self.assertEqual(r.returncode, 0, r.stderr)
        got = [f for f in files(t) if f.startswith("work")]
        self.assertEqual(got, sorted([
            "work/app/AndroidManifest.xml", "work/app/res/layout/a.xml", "work/app/smali/com/example/game/menu/Theme.smali",
            "work/app/smali/com/lib/third/T.smali", "work/app/smali_classes2/com/example/game/MenuActivity$Inner$Deep.smali",
            "work/app/smali_classes2/com/example/game/MenuActivity$Inner.smali", "work/app/smali_classes2/com/example/game/MenuActivity.smali"]))

    def test_nested_keep_does_not_match_prefix_siblings(self):
        t = self.tree()
        r = run_slim(SLIM, t, env={"KEEP_CLASSES_FILE": self._w(t, "com.example.game.MenuActivity\n")})
        got = files(os.path.join(t, "work"))
        self.assertNotIn("app/smali_classes2/com/example/game/MenuActivityOther.smali", got)
        self.assertIn("app/smali_classes2/com/example/game/MenuActivity$Inner$Deep.smali", got)

    def _w(self, t, text):
        p = os.path.join(t, "k.txt")
        put(p, text, "w")
        return p

    def test_slim_drops_libs_assets_binaries_by_design(self):
        t = self.tree()
        run_slim(SLIM, t)
        for gone in ("lib", "assets", "unknown", "original"):
            self.assertFalse(os.path.exists(os.path.join(t, "work", "app", gone)))
        self.assertFalse(os.path.exists(os.path.join(t, "work", "app", "res", "drawable", "b.png")))

    def test_custom_work_dir_and_no_package_detection_error(self):
        t = self.tree()
        os.rename(os.path.join(t, "work"), os.path.join(t, "slimroot"))
        r = run_slim(SLIM, t, env={"SLIM_WORK_DIR": "slimroot"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(t, "slimroot", "app", "smali", "com", "example", "game", "Main.smali")))
        t2 = self.tree()
        os.remove(os.path.join(t2, "work", "app", "AndroidManifest.xml"))
        put(os.path.join(t2, "work", "app", "AndroidManifest.xml"), b"\x03\x00binary", "wb")
        r2 = run_slim(SLIM, t2)
        self.assertNotEqual(r2.returncode, 0)                    # same failure mode as the original (no package detectable)
        self.assertIn("Cannot detect the app package", r2.stdout)

    def test_jadx_tree_keeps_outer_java_for_nested_class(self):
        t = self.tree()
        j = os.path.join(t, "java", "app", "sources", "com", "example", "game")
        os.makedirs(j)
        for f in ("MenuActivity.java", "Other.java"):
            put(os.path.join(j, f), "class X{}", "w")
        r = run_slim(SLIM, t, env={"KEEP_CLASSES_FILE": self._w(t, "com.example.game.MenuActivity$Inner\n")})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(files(os.path.join(t, "java")), ["app/sources/com/example/game/MenuActivity.java"])


def fake_apk(path, signed=True, dex=True, manifest_ok=True, so=True, bad_so=False, bad_dex=False):
    e = {"AndroidManifest.xml": manifest("com.example.game", activities=[".Main"], launcher=".Main") if manifest_ok else b"junk"}
    if dex:
        d = build_dex([cls("Lcom/example/game/Main;", methods=[meth("f")])])
        e["classes.dex"] = d[:-1] + bytes([d[-1] ^ 1]) if bad_dex else d
    if so:
        e["lib/arm64-v8a/hela.so"] = b"notelf" * 10 if bad_so else b"\x7fELF" + b"\0" * 100
    if signed:
        e.update({"META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\n", "META-INF/CERT.SF": b"sf", "META-INF/CERT.RSA": b"rsa"})
    e["assets/pad"] = bytes(range(256)) * 8
    return build_zip(path, e)


class VerifyApkTests(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()

    def chk(self, **kw):
        return verify_apk.check(fake_apk(os.path.join(self.t, "x.apk"), **kw))

    def test_good_apk_passes(self):
        r = self.chk()
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual((r["package"], r["dex_files"], r["native_libs"]), ("com.example.game", ["classes.dex"], ["lib/arm64-v8a/hela.so"]))

    def test_each_defect_is_caught(self):
        self.assertIn("no signature", " ".join(self.chk(signed=False)["errors"]))
        self.assertIn("no classes*.dex", " ".join(self.chk(dex=False)["errors"]))
        self.assertIn("invalid DEX", " ".join(self.chk(bad_dex=True)["errors"]))
        self.assertIn("not an ELF", " ".join(self.chk(bad_so=True)["errors"]))
        self.assertIn("cannot be parsed", " ".join(self.chk(manifest_ok=False)["errors"]))
        self.assertTrue(verify_apk.check(fake_apk(os.path.join(self.t, "u.apk"), signed=False), require_signed=False)["ok"])

    def test_fake_or_empty_apk_is_rejected(self):
        for name, data in (("empty.apk", b""), ("tiny.apk", b"PK\x03\x04"), ("text.apk", b"hello" * 500)):
            p = put(os.path.join(self.t, name), data)
            self.assertFalse(verify_apk.check(p)["ok"], name)
        self.assertFalse(verify_apk.check(os.path.join(self.t, "nope.apk"))["ok"])

    def test_cli_exit_codes(self):
        good = fake_apk(os.path.join(self.t, "g.apk"))
        bad = put(os.path.join(self.t, "b.apk"), b"")
        s = os.path.join(REPO, "scripts", "verify_apk.py")
        self.assertEqual(subprocess.run([sys.executable, s, good], capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run([sys.executable, s, good, bad], capture_output=True).returncode, 1)


class AssembleTests(unittest.TestCase):
    def decoded(self, root, framework=False, smali=("smali", "smali_classes2", "smali_classes3")):
        d = os.path.join(root, "dec")
        for s in smali:
            os.makedirs(os.path.join(d, s, "com", "x"))
            put(os.path.join(d, s, "com", "x", "A.smali"), ".class La;\n", "w")
        for sub in ("res/values", "assets", "lib/arm64-v8a", "lib/armeabi-v7a", "unknown"):
            os.makedirs(os.path.join(d, sub))
        put(os.path.join(d, "AndroidManifest.xml"), '<manifest package="com.x"/>', "w")
        put(os.path.join(d, "res/values/strings.xml"), "<resources/>", "w")
        put(os.path.join(d, "assets/a.bin"), b"a"); put(os.path.join(d, "unknown/u"), b"u")
        put(os.path.join(d, "lib/arm64-v8a/hela.so"), b"\x7fELF1"); put(os.path.join(d, "lib/armeabi-v7a/hela.so"), b"\x7fELF2")
        ids = "usesFramework:\n  ids:\n  - 1\n" + ("  - 127\n" if framework else "")
        put(os.path.join(d, "apktool.yml"), "version: 3.0.2\n" + ids, "w")
        return d

    def an(self, root):
        a = os.path.join(root, "analysis")
        os.makedirs(a)
        for f in ("keep-packages.txt", "keep-classes.txt", "jni-symbols.txt", "menu-candidates.json", "keep-report.json", "summary.md"):
            put(os.path.join(a, f), "x", "w")
        return a

    def test_project_layout_and_everything_preserved(self):
        root = tmpdir()
        d = self.decoded(root)
        out = os.path.join(root, "MP")
        meta = assemble_project.assemble(d, "base", self.an(root), out, repo_root=REPO)
        w = os.path.join(out, "work", "base")
        self.assertEqual(meta["smali_dirs"], ["smali", "smali_classes2", "smali_classes3"])        # numbering kept, not merged
        self.assertEqual(meta["native_abis"], ["arm64-v8a", "armeabi-v7a"])
        self.assertEqual(files(d), files(w))                                                       # byte-for-byte same file set
        self.assertEqual(get(os.path.join(d, "lib/arm64-v8a/hela.so")), get(os.path.join(w, "lib/arm64-v8a/hela.so")))
        for f in (".github/workflows/build.yml", "scripts/verify_apk.py", "keep/keep-classes.txt", "analysis/summary.md", "README.md",
                  "signing/README.md", ".gitignore", "project.json"):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        self.assertIn("base", get(os.path.join(out, "README.md"), "r"))
        self.assertNotIn("{{", get(os.path.join(out, "README.md"), "r"))
        self.assertEqual(meta["framework_ids_needing_files"], [])
        self.assertFalse(any(f.endswith((".jks", ".keystore")) for f in files(out)))

    def test_nonstandard_framework_is_flagged(self):
        root = tmpdir()
        meta = assemble_project.assemble(self.decoded(root, framework=True), "base", None, os.path.join(root, "MP"), repo_root=REPO)
        self.assertEqual(meta["framework_ids_needing_files"], [127])
        self.assertTrue(os.path.exists(os.path.join(root, "MP", "frameworks", "README.md")))

    def test_slim_tree_is_refused_as_build_source(self):
        root = tmpdir()
        d = self.decoded(root)
        os.remove(os.path.join(d, "apktool.yml"))
        with self.assertRaises(SystemExit):
            assemble_project.assemble(d, "base", None, os.path.join(root, "MP"), repo_root=REPO)

    def test_bad_name_rejected(self):
        root = tmpdir()
        with self.assertRaises(SystemExit):
            assemble_project.assemble(self.decoded(root), "../evil", None, os.path.join(root, "MP"), repo_root=REPO)



class JniCleanReportTests(unittest.TestCase):
    def test_jni_report_preserves_confidence_and_evidence(self):
        root = Path(tmpdir())
        report = {
            "target_library": "all",
            "limitations": ["Static only"],
            "base": {"target": [{
                "entry": "lib/arm64-v8a/libnsmem.so",
                "abi_dir": "arm64-v8a",
                "jni_exports": [{"symbol": "Java_x_Y_read"}],
                "native_methods": [{
                    "how": "exported Java_* symbol", "class": "x.Y", "method": "read",
                    "signature": "([J)Z", "symbol": "Java_x_Y_read", "confidence": "Confirmed",
                }],
                "registered_methods": [{
                    "native_method": "read", "signature": "([J)Z", "class": "x.Y",
                    "confidence": "Strong Evidence", "evidence": ["JNI_OnLoad call"],
                }],
            }]},
        }
        src = root / "analysis" / "apkanalyzer"
        src.mkdir(parents=True)
        (src / "native-report.json").write_text(json.dumps(report), encoding="utf-8")
        count, libs = package_clean_source.copy_jni_binding_report(root, root / "native-reconstruction")
        self.assertEqual((count, libs), (1, 1))
        data = json.loads((root / "native-reconstruction" / "JNI-BINDINGS.json").read_text())
        self.assertEqual(data["analysis_mode"], "all-libraries")
        self.assertEqual(data["bindings"][0]["confidence"], "Confirmed")
        self.assertIn("JNI_OnLoad call", data["registrations"][0]["evidence"])
        self.assertIn("Static only", (root / "native-reconstruction" / "JNI-BINDINGS.md").read_text())


class BuildReportTests(unittest.TestCase):
    def run_report(self, log, code):
        t = tmpdir()
        lp = put(os.path.join(t, "b.log"), log, "w")
        subprocess.run([sys.executable, os.path.join(REPO, "scripts", "build_report.py"), "--log", lp, "--exit-code", str(code), "--out", t,
                        "--apk", os.path.join(t, "none.apk")], check=True, capture_output=True)
        return json.loads(get(os.path.join(t, "build-status.json"), "r")), t

    def test_classification(self):
        s, t = self.run_report("W: Could not find framework resources\nException in thread", 1)
        self.assertEqual((s["build_succeeded"], s["cause"]), (False, "missing-framework"))
        self.assertTrue(os.path.exists(os.path.join(t, "build-error.txt")))
        self.assertEqual(self.run_report("error: resource android:attr/foo not found", 1)[0]["cause"], "resource-error")
        self.assertEqual(self.run_report("Could not smali file: A.smali\nmismatched input", 1)[0]["cause"], "smali-syntax")
        self.assertEqual(self.run_report("something odd", 1)[0]["cause"], "unknown")

    def test_exit_zero_without_output_is_not_success(self):
        s, _ = self.run_report("ok", 0)
        self.assertEqual((s["build_succeeded"], s["cause"]), (False, "no-output"))


class WorkflowFileTests(unittest.TestCase):
    def test_workflows_parse_and_keep_original_jobs(self):
        import yaml
        wf = os.path.join(REPO, ".github", "workflows")
        for n in ("analyze", "build", "decompile"):
            self.assertIsInstance(yaml.safe_load(get(os.path.join(wf, n + ".yml"), "r")), dict, n)
        b = get(os.path.join(wf, "build.yml"), "r")
        for must in ("apktool.jar b", "uber-apk-signer.jar -a build -o output --allowResign", "name: signed-apk", "paths: ['work/**']"):
            self.assertIn(must, b)
        d = get(os.path.join(wf, "decompile.yml"), "r")
        self.assertIn("bash scripts/slim.sh", d)
        self.assertIn("KEEP_PACKAGES_FILE=\"$kp\"", d)          # optional keep-list hook (empty = original behaviour)
        self.assertNotIn("KEYSTORE", d)
        a = get(os.path.join(wf, "analyze.yml"), "r")
        for must in ("repo/release/output", "ModifiedProject.zip", "ModifiedProject.apk", "AnalysisReport.zip", "scripts/assemble_project.py",
                     "hashFiles('repo/release/output/ModifiedProject.apk')"):
            self.assertIn(must, a)
        # user inputs may only be referenced in the job-level env block, never inside a run: script (no script injection)
        run_blocks = [l for l in a.splitlines() if "${{ inputs." in l]
        self.assertTrue(all(l.strip().startswith(("BASE:", "CMP:", "TAG:", "LIB:", "CUSTOM_KEEP:", "MODE:", "DEP_DEPTH:", "WITH_JADX:")) for l in run_blocks), run_blocks)

    def test_single_apk_rea_workflow_contract(self):
        import yaml
        p = os.path.join(REPO, ".github", "workflows", "analyze-single.yml")
        raw = get(p, "r")
        self.assertIsInstance(yaml.safe_load(raw), dict)
        for must in (
            "workflow_dispatch:", "name: Analyze Single APK (REA)", "input/analyze/$APK_FILE",
            "python3 -m apkanalyzer analyze-single", "node scripts/rea_android_batch.mjs",
            "REA_BUILD_OK", "REA_CONFIG_OK", "ModifiedProject.zip", "CleanSourceProject.zip", "AnalysisReport.zip",
            "scripts/package_clean_source.py", "secrets.EXPORT_GITHUB_TOKEN", "gh repo create", "actions/upload-artifact@v4",
            "if: always()", "Enforce build result after preserving diagnostics",
            "with_ghidra:", "Ghidra_12.2_build", "sha256sum -c -", "ExportNativeReport.java",
            '"$ghidra_project_root"', 'ghidra_project_root="$GITHUB_WORKSPACE/ghidra-projects"', "assets/engine/*.bin",
            "engine-payload-build-ids.tsv", "Missing meaningful Ghidra output", "Validated {payload}", "--require-native", "contents: read", "cp -a jadx-source/sources/.",
            "actions/cache@v4", "ghidra-projects", "-process", "-noanalysis",
            "tools/uber-apk-signer.jar", "Reusing cached Ghidra installation", "rea-main/node_modules",
            "rea-main/.turbo", "steps.rea-cache.outputs.cache-hit", "Reusing cached REA node_modules",
            "id: source_apk", 'echo "sha256=$source_sha" >> "$GITHUB_OUTPUT"',
            "ghidra-engine-${{ steps.source_apk.outputs.sha256 }}-v12.2-${{ github.run_id }}",
            "ghidra-engine-${{ steps.source_apk.outputs.sha256 }}-v12.2-",
            "zip -qr9 \"$GITHUB_WORKSPACE/$OUT/JADX-Java-Source.zip\" sources",
            "Resources, assets, manifest and native libraries are kept there once",
        ):
            self.assertIn(must, raw)
        exporter = get(os.path.join(REPO, "scripts", "ghidra", "ExportNativeReport.java"), "r")
        for must in ("budgetNanos", "110L * 60L", "512L * 1024L * 1024L", "decompileFunction(fn, 10, monitor)", "body_addresses",
                     "no_instruction_body", "deferred_time_budget", "deferred_byte_budget",
                     "source.flush()", "listing.flush()"):
            self.assertIn(must, exporter)
        self.assertNotIn("maxFunctions", exporter)
        for must in ("completedEntries", "appendReport", "completedEntries.contains", "new FileWriter(report, StandardCharsets.UTF_8, appendReport"):
            self.assertIn(must, exporter)
        self.assertNotIn("-deleteProject", raw)
        clean = get(os.path.join(REPO, "scripts", "package_clean_source.py"), "r")
        for must in ("native-reconstruction", "functions-and-pseudocode.c", "body_addresses", "require_native", "CLEAN-SOURCE-MANIFEST.json", "decompile_status", "independently_reconstructed_sources", "RECOVERY-STATUS.md", "ENGINE-ENTRYPOINTS.md", "engine-jni-map.tsv"):
            self.assertIn(must, clean)
        # Workflow inputs are first copied to job-level env variables; they are never interpolated into shell source.
        input_refs = [line for line in raw.splitlines() if "${{ inputs." in line]
        allowed = ("APK_FILE:", "TAG:", "LIB:", "CUSTOM_KEEP:", "DEP_DEPTH:", "WITH_JADX:", "WITH_GHIDRA:",
                   "PUBLISH_REPO:", "REQUESTED_REPO_NAME:")
        self.assertTrue(input_refs, "expected explicit input-to-env bindings")
        self.assertTrue(all(line.strip().startswith(allowed) for line in input_refs), input_refs)
        self.assertIn("persist-credentials: false", raw)
        batch = get(os.path.join(REPO, "scripts", "rea_android_batch.mjs"), "r")
        self.assertIn('inspect_android_jni_bindings', batch)
        self.assertIn("permissions:", raw)
        self.assertIn("contents: read", raw)

    def test_no_keystore_committed(self):
        bad = [f for f in files(REPO) if f.endswith((".jks", ".keystore", ".p12", ".pfx"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()