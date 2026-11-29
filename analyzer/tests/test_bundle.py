import json, os, subprocess, sys, tempfile, unittest, zipfile
from helpers import *
from axmlbuilder import build_axml

REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import prepare_bundle                                        # noqa: E402
import pack_bundle                                           # noqa: E402

PKG = "com.example.game"
DEX = build_dex([cls("Lcom/example/game/Main;", "Landroid/app/Activity;", [meth("onCreate", "(Landroid/os/Bundle;)V")])])


def man(split=None, pkg=PKG):
    attrs = {"package": pkg}
    if split:
        attrs["split"] = split
    return build_axml(("manifest", attrs, []))


def base_apk(extra=None):
    e = {"AndroidManifest.xml": man(), "classes.dex": DEX, "resources.arsc": b"arsc", "lib/arm64-v8a/libbase.so": b"\x7fELFbase"}
    e.update(extra or {})
    return e


def abi_split(abi="arm64_v8a", extra=None):
    e = {"AndroidManifest.xml": man("config." + abi), "resources.arsc": b"x", "lib/%s/libhela.so" % abi.replace("_", "-"): b"HELA",
         "META-INF/CERT.SF": b"sig"}
    e.update(extra or {})
    return e


def dens_split():
    return {"AndroidManifest.xml": man("config.xxhdpi"), "resources.arsc": b"x", "res/drawable-xxhdpi/a.png": b"png"}


def apk_bytes(tmp, name, entries):
    p = os.path.join(tmp, "_t_" + name.replace("/", "_"))
    build_zip(p, entries)
    with open(p, "rb") as f:
        return f.read()


def make_xapk(tmp, name="game.xapk", apks=None, extra=None, manifest_json=True):
    apks = apks if apks is not None else {
        PKG + ".apk": base_apk(), "config.arm64_v8a.apk": abi_split(), "config.xxhdpi.apk": dens_split()}
    entries = {n: apk_bytes(tmp, n, e) for n, e in apks.items()}
    if manifest_json:
        entries["manifest.json"] = json.dumps({"package_name": PKG, "split_apks": [{"file": PKG + ".apk", "id": "base"}]}).encode()
    entries.update(extra or {})
    p = os.path.join(tmp, name)
    build_zip(p, entries)
    return p


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "out")

    def test_plain_apk_untouched(self):
        p = os.path.join(self.tmp, "a.apk")
        build_zip(p, base_apk())
        info = prepare_bundle.prepare(p, self.out)
        self.assertEqual(info["kind"], "apk")
        self.assertFalse(os.path.exists(self.out))

    def test_dex_only_zip_is_not_a_bundle(self):
        p = os.path.join(self.tmp, "d.zip")
        build_zip(p, {"classes.dex": DEX, "x.apk": b"junk"})
        self.assertEqual(prepare_bundle.prepare(p, self.out)["kind"], "apk")

    def test_apk_that_embeds_an_apk_is_not_a_bundle(self):
        p = os.path.join(self.tmp, "r.apk")
        build_zip(p, {"AndroidManifest.xml": man(), "assets/inner.apk": b"x" * 10})      # no classes.dex on purpose
        self.assertEqual(prepare_bundle.prepare(p, self.out)["kind"], "apk")

    def test_bundle_base_and_roles(self):
        info = prepare_bundle.prepare(make_xapk(self.tmp), self.out)
        self.assertEqual(info["kind"], "bundle")
        self.assertEqual(info["base_entry"], PKG + ".apk")
        roles = {a["entry"]: a["role"] for a in info["apks"]}
        self.assertEqual(roles, {PKG + ".apk": "base", "config.arm64_v8a.apk": "abi", "config.xxhdpi.apk": "density"})
        self.assertEqual(info["package"], PKG)
        self.assertEqual(info["warnings"], [])
        for a in info["apks"]:
            self.assertTrue(os.path.isfile(os.path.join(self.out, info["stem"] + ".splits", a["file"])))

    def test_base_copy_is_byte_identical(self):
        p = make_xapk(self.tmp)
        info = prepare_bundle.prepare(p, self.out)
        with zipfile.ZipFile(p) as z:
            orig = z.read(PKG + ".apk")
        with open(os.path.join(self.out, info["base_file"]), "rb") as f:
            self.assertEqual(f.read(), orig)

    def test_merged_has_split_libs_not_resources(self):
        info = prepare_bundle.prepare(make_xapk(self.tmp), self.out)
        with zipfile.ZipFile(os.path.join(self.out, info["merged_file"])) as z:
            names = set(z.namelist())
            self.assertIn("lib/arm64-v8a/libhela.so", names)
            self.assertEqual(z.read("lib/arm64-v8a/libhela.so"), b"HELA")
            self.assertIn("lib/arm64-v8a/libbase.so", names)
            self.assertIn("classes.dex", names)
            self.assertNotIn("res/drawable-xxhdpi/a.png", names)
            self.assertFalse([n for n in names if n.startswith("META-INF/")])
            self.assertEqual(z.read("resources.arsc"), b"arsc")          # base's, not the split's
        self.assertIn("lib/arm64-v8a/libhela.so", info["native_libs_in_merged"])
        self.assertTrue(info["skipped_split_entries"])

    def test_merged_is_readable_by_the_analyzer(self):
        info = prepare_bundle.prepare(make_xapk(self.tmp), self.out)
        r = subprocess.run([sys.executable, "-m", "apkanalyzer", "validate", os.path.join(self.out, info["merged_file"])],
                           cwd=os.path.dirname(HERE), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_lib_conflict_keeps_base_and_warns(self):
        apks = {PKG + ".apk": base_apk({"lib/arm64-v8a/libhela.so": b"FROM_BASE"}), "config.arm64_v8a.apk": abi_split()}
        info = prepare_bundle.prepare(make_xapk(self.tmp, apks=apks), self.out)
        with zipfile.ZipFile(os.path.join(self.out, info["merged_file"])) as z:
            self.assertEqual(z.read("lib/arm64-v8a/libhela.so"), b"FROM_BASE")
        self.assertTrue(any("more than one APK" in w for w in info["warnings"]))

    def test_apks_layout_without_manifest_json(self):
        apks = {"splits/base-master.apk": base_apk(), "splits/base-arm64_v8a.apk": abi_split()}
        info = prepare_bundle.prepare(make_xapk(self.tmp, "g.apks", apks=apks, manifest_json=False,
                                                extra={"toc.pb": b"\x00"}), self.out)
        self.assertEqual(info["base_entry"], "splits/base-master.apk")
        self.assertIn("lib/arm64-v8a/libhela.so", info["native_libs_in_merged"])
        self.assertFalse(info["has_manifest_json"])

    def test_two_candidates_use_manifest_json_id(self):
        small = base_apk()
        big = base_apk({"assets/pad": b"x" * 5000})
        apks = {"a.apk": big, "b.apk": small}
        entries = {n: apk_bytes(self.tmp, n, e) for n, e in apks.items()}
        entries["manifest.json"] = json.dumps({"split_apks": [{"file": "b.apk", "id": "base"}]}).encode()
        p = os.path.join(self.tmp, "m.xapk")
        build_zip(p, entries)
        info = prepare_bundle.prepare(p, self.out)
        self.assertEqual(info["base_entry"], "b.apk")
        self.assertFalse(any("no `split` attribute" in w for w in info["warnings"]))

    def test_two_candidates_without_hint_warns(self):
        apks = {"a.apk": base_apk({"assets/pad": b"x" * 5000}), "b.apk": base_apk()}
        info = prepare_bundle.prepare(make_xapk(self.tmp, apks=apks, manifest_json=False), self.out)
        self.assertEqual(info["base_entry"], "a.apk")
        self.assertTrue(any("no `split` attribute" in w for w in info["warnings"]))

    def test_split_with_dex_warns_and_is_not_merged(self):
        apks = {PKG + ".apk": base_apk(), "feat.apk": {"AndroidManifest.xml": man("feat"), "classes.dex": DEX}}
        info = prepare_bundle.prepare(make_xapk(self.tmp, apks=apks), self.out)
        self.assertTrue(any("NOT merged" in w for w in info["warnings"]))
        self.assertEqual([a["role"] for a in info["apks"] if a["entry"] == "feat.apk"], ["feature"])

    def test_no_base_is_an_error(self):
        apks = {"config.arm64_v8a.apk": abi_split()}
        with self.assertRaises(prepare_bundle.BundleError):
            prepare_bundle.prepare(make_xapk(self.tmp, apks=apks), self.out)

    def test_corrupt_inner_apk_is_an_error(self):
        p = os.path.join(self.tmp, "c.xapk")
        build_zip(p, {"base.apk": b"this is not a zip", "manifest.json": b"{}"})
        with self.assertRaises(prepare_bundle.BundleError):
            prepare_bundle.prepare(p, self.out)

    def test_not_a_zip_is_an_error(self):
        p = os.path.join(self.tmp, "n.xapk")
        with open(p, "wb") as f:
            f.write(b"hello")
        with self.assertRaises(prepare_bundle.BundleError):
            prepare_bundle.prepare(p, self.out)

    def test_hostile_entry_names_are_never_used(self):
        p = make_xapk(self.tmp, extra={"../evil.apk": apk_bytes(self.tmp, "_e", base_apk()), "/abs.txt": b"x"})
        info = prepare_bundle.prepare(p, self.out)
        self.assertEqual(len(info["apks"]), 3)
        self.assertEqual(sorted(info["skipped_unsafe_entries"]), ["../evil.apk", "/abs.txt"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.apk")))

    def test_duplicate_entry_is_an_error(self):
        p = os.path.join(self.tmp, "dup.xapk")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("base.apk", apk_bytes(self.tmp, "_b", base_apk()))
            z.writestr("base.apk", apk_bytes(self.tmp, "_b2", base_apk()))
        with self.assertRaises(prepare_bundle.BundleError):
            prepare_bundle.prepare(p, self.out)

    def test_cli_exit_codes_and_summary(self):
        script = os.path.join(REPO, "scripts", "prepare_bundle.py")
        ok = subprocess.run([sys.executable, script, make_xapk(self.tmp), "--out-dir", self.out], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["kind"], "bundle")
        with open(os.path.join(self.out, "game.bundle.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("libhela.so", md)
        bad = subprocess.run([sys.executable, script, os.path.join(self.tmp, "missing"), "--out-dir", self.out],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(json.loads(bad.stdout)["kind"], "error")


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "out")
        self.orig = make_xapk(self.tmp, extra={"icon.png": b"ICON", "Android/obb/x/main.1.obb": b"O" * 4096})
        self.info = prepare_bundle.prepare(self.orig, self.out)
        self.bj = os.path.join(self.out, "game.bundle.json")
        self.splits = os.path.join(self.out, "game.splits")
        self.built = os.path.join(self.tmp, "built.apk")
        build_zip(self.built, base_apk({"assets/modified": b"yes", "assets/pad.bin": os.urandom(3000)}))
        self.stage = os.path.join(self.tmp, "stage")

    def fake_sign(self, d, suffix="-aligned-debugSigned.apk"):
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(self.stage):
            with zipfile.ZipFile(os.path.join(self.stage, f)) as z:
                ents = {n: z.read(n) for n in z.namelist()}
            ents["META-INF/DEBUG.SF"] = b"signed"
            ents["META-INF/DEBUG.RSA"] = b"signed"
            build_zip(os.path.join(d, f[:-4] + suffix), ents)

    def test_stage_replaces_only_the_base(self):
        n = pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        self.assertEqual(n, 3)
        base_file = self.info["base_file"]
        staged_base = [a["file"] for a in self.info["apks"] if a["role"] == "base"][0]
        with zipfile.ZipFile(os.path.join(self.stage, staged_base)) as z:
            self.assertIn("assets/modified", z.namelist())
        other = [a["file"] for a in self.info["apks"] if a["role"] == "abi"][0]
        with open(os.path.join(self.stage, other), "rb") as a, open(os.path.join(self.splits, other), "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_pack_round_trip(self):
        pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        signed = os.path.join(self.tmp, "signed")
        self.fake_sign(signed)
        out = os.path.join(self.tmp, "ModifiedProject.xapk")
        res = pack_bundle.pack(self.bj, self.orig, signed, out)
        self.assertEqual(res["apks"], 3)
        with zipfile.ZipFile(out) as z, zipfile.ZipFile(self.orig) as o:
            self.assertEqual(sorted(z.namelist()), sorted(o.namelist()))
            self.assertEqual(z.read("manifest.json"), o.read("manifest.json"))
            self.assertEqual(z.read("icon.png"), b"ICON")
            self.assertEqual(z.read("Android/obb/x/main.1.obb"), b"O" * 4096)
            inner = os.path.join(self.tmp, "inner.apk")
            with open(inner, "wb") as f:
                f.write(z.read(PKG + ".apk"))
            with zipfile.ZipFile(inner) as iz:
                self.assertIn("assets/modified", iz.namelist())
                self.assertIn("META-INF/DEBUG.SF", iz.namelist())
            self.assertEqual(z.getinfo(PKG + ".apk").compress_type, zipfile.ZIP_STORED)
        self.assertFalse(os.path.exists(out + ".part"))

    def test_pack_accepts_other_signer_suffix(self):
        pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        signed = os.path.join(self.tmp, "signed")
        self.fake_sign(signed, "-debugSigned.apk")
        res = pack_bundle.pack(self.bj, self.orig, signed, os.path.join(self.tmp, "o.xapk"))
        self.assertEqual(res["apks"], 3)

    def test_pack_missing_signed_file_fails_and_leaves_nothing(self):
        pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        signed = os.path.join(self.tmp, "signed")
        self.fake_sign(signed)
        os.remove(os.path.join(signed, sorted(os.listdir(signed))[0]))
        out = os.path.join(self.tmp, "o.xapk")
        with self.assertRaises(pack_bundle.PackError):
            pack_bundle.pack(self.bj, self.orig, signed, out)
        self.assertFalse(os.path.exists(out))

    def test_pack_ambiguous_signed_files_fail(self):
        pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        signed = os.path.join(self.tmp, "signed")
        self.fake_sign(signed)
        f = sorted(os.listdir(signed))[0]
        with open(os.path.join(signed, f), "rb") as a, open(os.path.join(signed, f.replace(".apk", "-copy.apk")), "wb") as b:
            b.write(a.read())
        with self.assertRaises(pack_bundle.PackError):
            pack_bundle.pack(self.bj, self.orig, signed, os.path.join(self.tmp, "o.xapk"))

    def test_pack_rejects_unsigned_base(self):
        pack_bundle.stage(self.bj, self.splits, self.built, self.stage)
        signed = os.path.join(self.tmp, "signed")
        self.fake_sign(signed)
        base_file = [a["file"] for a in self.info["apks"] if a["role"] == "base"][0]
        bp = os.path.join(signed, base_file[:-4] + "-aligned-debugSigned.apk")
        with zipfile.ZipFile(bp) as z:
            ents = {n: z.read(n) for n in z.namelist() if not n.startswith("META-INF/")}
        build_zip(bp, ents)
        with self.assertRaises(pack_bundle.PackError):
            pack_bundle.pack(self.bj, self.orig, signed, os.path.join(self.tmp, "o.xapk"))

    def test_stage_rejects_tiny_built_base(self):
        tiny = os.path.join(self.tmp, "tiny.apk")
        with open(tiny, "wb") as f:
            f.write(b"x")
        with self.assertRaises(pack_bundle.PackError):
            pack_bundle.stage(self.bj, self.splits, tiny, self.stage)

    def test_stage_rejects_plain_apk_description(self):
        p = os.path.join(self.tmp, "plain.json")
        with open(p, "w") as f:
            json.dump({"kind": "apk"}, f)
        with self.assertRaises(pack_bundle.PackError):
            pack_bundle.stage(p, self.splits, self.built, self.stage)


if __name__ == "__main__":
    unittest.main()


class WorkflowBase(unittest.TestCase):
    """Loads the steps of analyze.yml."""

    @classmethod
    def setUpClass(cls):
        try:
            import yaml
        except ImportError:
            raise unittest.SkipTest("PyYAML not installed")
        with open(os.path.join(REPO, ".github", "workflows", "analyze.yml"), encoding="utf-8") as f:
            cls.steps = yaml.safe_load(f)["jobs"]["analyze"]["steps"]

    def step(self, prefix):
        return next(s for s in self.steps if s.get("name", "").startswith(prefix))


class WorkflowWiringTests(WorkflowBase):
    """Runs the real 'Prepare split bundles' shell step from analyze.yml in a scratch directory."""

    def run_prepare(self, base_name, cmp_name, put):
        tmp = tempfile.mkdtemp()
        for d in ("inputs", "logs"):
            os.makedirs(os.path.join(tmp, d))
        for d in ("scripts", "analyzer"):
            os.symlink(os.path.join(REPO, d), os.path.join(tmp, d))
        put(os.path.join(tmp, "inputs"))
        genv = os.path.join(tmp, "genv")
        open(genv, "w").close()
        env = dict(os.environ, BASE=base_name, CMP=cmp_name, GITHUB_ENV=genv)
        r = subprocess.run(["bash", "-e", "-c", self.step("Prepare split bundles")["run"]], cwd=tmp, env=env,
                           capture_output=True, text=True)
        with open(genv) as f:
            lines = [l.strip() for l in f if l.strip()]
        return r, dict(l.split("=", 1) for l in lines), tmp

    def test_bundle_base_plain_compare(self):
        def put(d):
            make_xapk(d, "game.xapk")
            build_zip(os.path.join(d, "other.apk"), base_apk())
        r, env, tmp = self.run_prepare("game.xapk", "other.apk", put)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(env["BASE_AN"], "prepared/base.merged.apk")
        self.assertEqual(env["BASE_APK"], "prepared/base.base.apk")
        self.assertEqual(env["BASE_BUNDLE"], "logs/bundle-base.json")
        self.assertEqual(env["COMPARE_AN"], "inputs/other.apk")
        self.assertEqual(env["COMPARE_APK"], "inputs/other.apk")
        self.assertEqual(env["COMPARE_BUNDLE"], "")
        for f in ("prepared/base.merged.apk", "prepared/base.base.apk", "prepared/base.bundle.json", "prepared/base.bundle.md"):
            self.assertTrue(os.path.isfile(os.path.join(tmp, f)), f)
        self.assertFalse(os.path.exists(os.path.join(tmp, "prepared", "compare.bundle.json")))

    def test_two_plain_apks_are_untouched(self):
        def put(d):
            build_zip(os.path.join(d, "a.apk"), base_apk())
            build_zip(os.path.join(d, "b.apk"), base_apk())
        r, env, tmp = self.run_prepare("a.apk", "b.apk", put)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((env["BASE_AN"], env["COMPARE_APK"], env["BASE_BUNDLE"]), ("inputs/a.apk", "inputs/b.apk", ""))

    def test_broken_bundle_fails_the_step(self):
        def put(d):
            build_zip(os.path.join(d, "bad.xapk"), {"base.apk": b"not a zip"})
            build_zip(os.path.join(d, "b.apk"), base_apk())
        r, env, tmp = self.run_prepare("bad.xapk", "b.apk", put)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Cannot use 'bad.xapk'", r.stdout + r.stderr)

    def test_other_steps_use_the_prepared_paths(self):
        by = {s["name"]: s.get("run", "") for s in self.steps if "name" in s}
        self.assertIn('"$BASE_AN" "$COMPARE_AN"', self.step("Check inputs")["run"])
        dec = self.step("Decode both APKs")["run"]
        self.assertIn('d "$BASE_APK"', dec)
        self.assertIn('"$COMPARE_APK"', dec)
        self.assertIn('--base "$BASE_AN" --other "$COMPARE_AN"', self.step("Analyze (compare")["run"])
        self.assertIn("--source-apk \"$BASE_APK\"", self.step("Assemble the buildable")["run"])
        for n, r in by.items():
            if not n.startswith("Prepare split bundles") and "ModifiedProject.xapk" not in n:
                self.assertNotIn('"inputs/$BASE"', r.replace('--original "inputs/$BASE"', ""), n)

    def test_plain_sign_step_skips_bundles_and_bundle_step_requires_one(self):
        self.assertIn("env.BASE_BUNDLE == ''", self.step("Sign + verify the test APK")["if"])
        self.assertIn("env.BASE_BUNDLE != ''", self.step("Sign every APK of the bundle")["if"])


FAKE_JAVA = '''#!/usr/bin/env python3
# Stand-in for `java -jar uber-apk-signer.jar` (NOT the real signer): "signs" by adding META-INF/DEBUG.{SF,RSA}.
import os, sys, zipfile
a = sys.argv[1:]
if "--onlyVerify" in a:
    sys.exit(int(os.environ.get("FAKE_VERIFY_EXIT", "0")))
src, out = a[a.index("-a") + 1], a[a.index("-o") + 1]
os.makedirs(out, exist_ok=True)
for f in sorted(os.listdir(src)):
    with zipfile.ZipFile(os.path.join(src, f)) as z:
        ents = {n: z.read(n) for n in z.namelist()}
    ents["META-INF/DEBUG.SF"] = b"s"; ents["META-INF/DEBUG.RSA"] = b"s"
    with zipfile.ZipFile(os.path.join(out, f[:-4] + "-aligned-debugSigned.apk"), "w") as z:
        for n, d in ents.items():
            z.writestr(n, d)
'''


class BundleSignStepTests(WorkflowBase):
    """Runs the real 'Sign every APK of the bundle' step with a fake signer (the real signer is not available here)."""

    def run_step(self, verify_exit="0"):
        tmp = tempfile.mkdtemp()
        for d in ("scripts", "analyzer"):
            os.symlink(os.path.join(REPO, d), os.path.join(tmp, d))
        for d in ("inputs", "logs", "prepared", "build", "bin", "out"):
            os.makedirs(os.path.join(tmp, d))
        orig = make_xapk(os.path.join(tmp, "inputs"), "game.xapk", extra={"icon.png": b"I"})
        prepare_bundle.prepare(orig, os.path.join(tmp, "prepared"), "base")
        build_zip(os.path.join(tmp, "build", "ModifiedProject.apk"),
                  base_apk({"assets/modified": b"yes", "assets/pad.bin": os.urandom(3000)}))
        fj = os.path.join(tmp, "bin", "java")
        with open(fj, "w") as f:
            f.write(FAKE_JAVA)
        os.chmod(fj, 0o755)
        genv = os.path.join(tmp, "genv")
        open(genv, "w").close()
        env = dict(os.environ, PATH=os.path.join(tmp, "bin") + os.pathsep + os.environ["PATH"], BASE="game.xapk", OUT="out",
                   GITHUB_ENV=genv, FAKE_VERIFY_EXIT=verify_exit)
        r = subprocess.run(["bash", "-e", "-c", self.step("Sign every APK of the bundle")["run"]], cwd=tmp, env=env,
                           capture_output=True, text=True)
        with open(genv) as f:
            return r, f.read(), tmp

    def test_success_produces_the_xapk(self):
        r, genv, tmp = self.run_step()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("APK_OK=true", genv)
        with zipfile.ZipFile(os.path.join(tmp, "out", "ModifiedProject.xapk")) as z:
            self.assertEqual(sorted(z.namelist()), sorted(["manifest.json", "icon.png", PKG + ".apk", "config.arm64_v8a.apk", "config.xxhdpi.apk"]))

    def test_failed_verification_publishes_nothing(self):
        r, genv, tmp = self.run_step(verify_exit="1")
        self.assertEqual(r.returncode, 0)                      # the step records the failure; the final step turns the run red
        self.assertIn("APK_OK=false", genv)
        self.assertFalse(os.path.exists(os.path.join(tmp, "out", "ModifiedProject.xapk")))

    def test_assemble_records_the_bundle(self):
        import assemble_project
        from test_scripts import make_tree
        tmp = tempfile.mkdtemp()
        dec = os.path.join(make_tree(tmp), "work", "app")
        with open(os.path.join(dec, "apktool.yml"), "w") as f:
            f.write("version: 3\n")
        bdir = os.path.join(tmp, "b")
        orig = make_xapk(tmp, "g.xapk")
        prepare_bundle.prepare(orig, bdir, "base")
        meta = assemble_project.assemble(dec, "app", None, os.path.join(tmp, "proj"), bundle_json=os.path.join(bdir, "base.bundle.json"))
        self.assertEqual(meta["bundle"]["apks"], 3)
        self.assertTrue(os.path.isfile(os.path.join(tmp, "proj", "bundle-info.json")))
        self.assertTrue(any("split bundle" in p for p in meta["problems"]))
        plain = assemble_project.assemble(dec, "app", None, os.path.join(tmp, "proj2"))
        self.assertIsNone(plain["bundle"])
