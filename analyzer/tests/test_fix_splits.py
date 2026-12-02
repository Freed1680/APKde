import io, json, os, subprocess, sys, unittest, warnings, zipfile
from helpers import *
from axmlbuilder import build_axml

REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import fix_splits as fs                                      # noqa: E402


def apk(split=None, pkg="com.x", vc=1):
    attrs = {"package": pkg, "android:versionCode": vc}
    if split:
        attrs["split"] = split
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("AndroidManifest.xml", build_axml(("manifest", attrs, [])))
        z.writestr("classes.dex", b"dex" * 40)
    return bio.getvalue()


def bundle(path, apks, mj=None):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")                      # zipfile warns about duplicate names (on purpose here)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
            for name, data in apks:
                z.writestr(zipfile.ZipInfo(name, (2022, 1, 1, 0, 0, 0)), data, zipfile.ZIP_STORED)
            if mj is not None:
                z.writestr("manifest.json", json.dumps(mj))
    return path


def mj_for(names, **extra):
    d = {"package_name": "com.x", "split_apks": [{"file": n, "id": n[:-4]} for n in names]}
    d.update(extra)
    return d


class FixSplitsTests(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()
        self.out = os.path.join(self.t, "out.xapk")

    def names(self, p):
        with zipfile.ZipFile(p) as z:
            return z.namelist()

    def test_clean_bundle_is_reported_and_no_file_written(self):
        n = ["base.apk", "config.arm64_v8a.apk", "config.en.apk"]
        p = bundle(os.path.join(self.t, "in.xapk"),
                   [(n[0], apk()), (n[1], apk("config.arm64_v8a")), (n[2], apk("config.en"))], mj_for(n))
        r = fs.fix(p, self.out)
        self.assertFalse(r["changed"])
        self.assertFalse(os.path.exists(self.out))
        self.assertEqual(r["duplicates"], {})
        self.assertEqual(r["manifest_json"]["content"]["package_name"], "com.x")      # original manifest.json is in the report
        self.assertEqual([a["split"] for a in r["apks"]], [None, "config.arm64_v8a", "config.en"])

    def test_same_split_in_two_files_keeps_the_newer_and_fixes_manifest_json(self):
        a, b = apk("config.arm64_v8a", vc=1), apk("config.arm64_v8a", vc=2)
        n = ["base.apk", "config.arm64_v8a.apk", "split_config.arm64_v8a.apk", "config.en.apk"]
        p = bundle(os.path.join(self.t, "in.xapk"), [(n[0], apk()), (n[1], a), (n[2], b), (n[3], apk("config.en"))], mj_for(n))
        r = fs.fix(p, self.out)
        self.assertTrue(r["changed"])
        self.assertEqual(r["duplicates"], {"config.arm64_v8a": [n[1], n[2]]})
        self.assertEqual(self.names(self.out), ["base.apk", "split_config.arm64_v8a.apk", "config.en.apk", "manifest.json"])
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(z.read("split_config.arm64_v8a.apk"), b)                 # untouched bytes
            files = [e["file"] for e in json.loads(z.read("manifest.json"))["split_apks"]]
        self.assertEqual(files, ["base.apk", "split_config.arm64_v8a.apk", "config.en.apk"])

    def test_tie_prefers_the_file_listed_in_manifest_json(self):
        n = ["base.apk", "a.apk", "b.apk"]
        p = bundle(os.path.join(self.t, "in.xapk"),
                   [(n[0], apk()), (n[1], apk("config.en")), (n[2], apk("config.en"))], mj_for(["base.apk", "b.apk"]))
        fs.fix(p, self.out)
        self.assertEqual(self.names(self.out), ["base.apk", "b.apk", "manifest.json"])

    def test_main_package_beats_version_code(self):
        p = bundle(os.path.join(self.t, "in.xapk"),
                   [("base.apk", apk()), ("foreign.apk", apk("config.en", pkg="com.other", vc=9)), ("ok.apk", apk("config.en", vc=1))])
        r = fs.fix(p, self.out)
        self.assertEqual(self.names(self.out), ["base.apk", "ok.apk"])
        self.assertTrue(any("differs from the main package" in w for w in r["warnings"]))

    def test_same_file_name_twice_in_the_zip(self):
        p = bundle(os.path.join(self.t, "in.xapk"),
                   [("base.apk", apk()), ("config.arm64_v8a.apk", apk("config.arm64_v8a", vc=1)),
                    ("config.arm64_v8a.apk", apk("config.arm64_v8a", vc=2))])
        fs.fix(p, self.out)
        self.assertEqual(self.names(self.out), ["base.apk", "config.arm64_v8a.apk"])
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(z.read("config.arm64_v8a.apk"), apk("config.arm64_v8a", vc=2))

    def test_duplicates_only_in_manifest_json(self):
        n = ["base.apk", "config.arm64_v8a.apk", "config.en.apk"]
        mj = mj_for(n + ["config.arm64_v8a.apk"], split_configs=["config.arm64_v8a", "config.arm64_v8a", "config.en"])
        mj["split_apks"].append({"file": "other.apk", "id": "config.en"})            # same id, other file
        apks = [(n[0], apk()), (n[1], apk("config.arm64_v8a")), (n[2], apk("config.en"))]
        p = bundle(os.path.join(self.t, "in.xapk"), apks, mj)
        r = fs.fix(p, self.out)
        self.assertTrue(r["changed"])
        self.assertEqual(len(r["manifest_json"]["notes"]), 3)
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual([x for x in z.namelist() if x.endswith(".apk")], n)
            for name, data in apks:
                self.assertEqual(z.read(name), data)
            new = json.loads(z.read("manifest.json"))
        self.assertEqual([e["file"] for e in new["split_apks"]], n)
        self.assertEqual(new["split_configs"], ["config.arm64_v8a", "config.en"])

    def test_unreadable_apk_is_kept_with_a_warning(self):
        p = bundle(os.path.join(self.t, "in.xapk"), [("base.apk", apk()), ("junk.apk", b"not a zip"), ("x.apk", apk("config.en"))])
        r = fs.fix(p, self.out)
        self.assertFalse(r["changed"])
        self.assertTrue(any("junk.apk" in w for w in r["warnings"]))

    def test_errors_and_cli(self):
        junk = put(os.path.join(self.t, "j.xapk"), b"not a zip")
        with self.assertRaises(fs.FixError):
            fs.fix(junk, self.out)
        noapk = bundle(os.path.join(self.t, "n.xapk"), [], {"a": 1})
        with self.assertRaises(fs.FixError):
            fs.fix(noapk, self.out)
        s = os.path.join(REPO, "scripts", "fix_splits.py")
        self.assertEqual(subprocess.run([sys.executable, s, junk, "--out", self.out], capture_output=True).returncode, 2)
        p = bundle(os.path.join(self.t, "in.xapk"), [("base.apk", apk()), ("a.apk", apk("config.en")), ("b.apk", apk("config.en"))])
        rep = os.path.join(self.t, "r.json")
        r = subprocess.run([sys.executable, s, p, "--out", self.out, "--report", rep], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(get(rep, "r"))["changed"])
        self.assertTrue(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
