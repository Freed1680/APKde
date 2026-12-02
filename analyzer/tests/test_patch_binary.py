import json, os, subprocess, sys, unittest, zipfile
from helpers import *
from axmlbuilder import build_axml

REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import patch_minsdk_binary as pb                             # noqa: E402
from apkanalyzer import axml                                 # noqa: E402

RES = {"minSdkVersion": 0x0101020C, "targetSdkVersion": 0x01010270}


def sdk_only(**attrs):
    return build_axml(("manifest", {"package": "com.x"}, [("uses-sdk", attrs, [])]))


class PatchManifestTests(unittest.TestCase):
    def test_only_the_two_values_change(self):
        for kw in ({}, {"utf8": True}, {"resource_ids": RES}):
            src = manifest("com.x", activities=[".A"], launcher=".A", permissions=["android.permission.INTERNET"], **kw)
            out, info = pb.patch_manifest(src, 14, 19)
            self.assertEqual(len(out), len(src), kw)
            a, b = axml.parse_manifest(src), axml.parse_manifest(out)
            self.assertEqual((b["min_sdk"], b["target_sdk"]), ("14", "19"), kw)
            a["min_sdk"], a["target_sdk"] = b["min_sdk"], b["target_sdk"]
            self.assertEqual(a, b, kw)                                     # nothing else in the manifest changed
            self.assertLessEqual(sum(1 for x, y in zip(src, out) if x != y), 8, kw)
            self.assertEqual((info["min_sdk"], info["target_sdk"]), ({"old": "21", "new": "14"}, {"old": "33", "new": "19"}), kw)

    def test_target_untouched_when_not_requested(self):
        out, info = pb.patch_manifest(manifest("com.x"), 16)
        m = axml.parse_manifest(out)
        self.assertEqual((m["min_sdk"], m["target_sdk"]), ("16", "33"))
        self.assertEqual(info["target_sdk"], {"old": None, "new": None})

    def test_cases_that_cannot_be_patched_in_place_are_errors(self):
        no_sdk = build_axml(("manifest", {"package": "com.x"}, [("application", {}, [])]))
        with self.assertRaises(pb.PatchError):
            pb.patch_manifest(no_sdk, 21)
        with self.assertRaises(pb.PatchError):
            pb.patch_manifest(sdk_only(**{"android:targetSdkVersion": 30}), 21)           # no minSdkVersion
        with self.assertRaises(pb.PatchError):
            pb.patch_manifest(sdk_only(**{"android:minSdkVersion": 14}), 21, 21)          # target requested but absent
        out, _ = pb.patch_manifest(sdk_only(**{"android:minSdkVersion": 14}), 21)
        self.assertEqual(axml.parse_manifest(out)["min_sdk"], "21")
        with self.assertRaises(pb.PatchError):
            pb.patch_manifest(b"<manifest/>", 21)


class PatchApkTests(unittest.TestCase):
    def make(self, t):
        src = os.path.join(t, "in.apk")
        with zipfile.ZipFile(src, "w") as z:
            def add(name, data, method):
                z.writestr(zipfile.ZipInfo(name, (2021, 5, 6, 7, 8, 10)), data, method)
            add("AndroidManifest.xml", manifest("com.x", activities=[".A"], launcher=".A"), zipfile.ZIP_DEFLATED)
            add("classes.dex", b"dex" * 500, zipfile.ZIP_DEFLATED)
            add("resources.arsc", b"arsc" * 100, zipfile.ZIP_STORED)
            add("lib/arm64-v8a/liba.so", b"\x7fELF" + bytes(300), zipfile.ZIP_STORED)
            add("META-INF/services/keep.me", b"keep", zipfile.ZIP_DEFLATED)
            for sig in ("META-INF/MANIFEST.MF", "META-INF/CERT.SF", "META-INF/CERT.RSA"):
                add(sig, b"old-signature", zipfile.ZIP_DEFLATED)
        return src

    def test_everything_else_is_copied_unchanged(self):
        t = tmpdir()
        src, out = self.make(t), os.path.join(t, "out.apk")
        info = pb.patch_apk(src, out, 21, 21)
        self.assertEqual(info["dropped_signature_files"], ["META-INF/CERT.RSA", "META-INF/CERT.SF", "META-INF/MANIFEST.MF"])
        self.assertEqual((info["min_sdk"]["old"], info["target_sdk"]["old"], info["package"]), ("21", "33", "com.x"))
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(out) as b:
            expected = [n for n in a.namelist() if not n.startswith("META-INF/C") and n != "META-INF/MANIFEST.MF"]
            self.assertEqual(b.namelist(), expected)
            for n in expected:
                if n != "AndroidManifest.xml":
                    self.assertEqual(a.read(n), b.read(n), n)
                self.assertEqual(a.getinfo(n).compress_type, b.getinfo(n).compress_type, n)     # stored stays stored
            m = axml.parse_manifest(b.read("AndroidManifest.xml"))
            self.assertEqual((m["min_sdk"], m["target_sdk"]), ("21", "21"))
            self.assertEqual(len(a.read("AndroidManifest.xml")), len(b.read("AndroidManifest.xml")))
        self.assertFalse(os.path.exists(out + ".part"))

    def test_errors_leave_no_output(self):
        t = tmpdir()
        bad = os.path.join(t, "bad.apk")
        build_zip(bad, {"AndroidManifest.xml": build_axml(("manifest", {"package": "x"}, [])), "classes.dex": b"d"})
        out = os.path.join(t, "o.apk")
        with self.assertRaises(pb.PatchError):
            pb.patch_apk(bad, out, 21)
        self.assertFalse(os.path.exists(out) or os.path.exists(out + ".part"))
        nomf = build_zip(os.path.join(t, "n.apk"), {"classes.dex": b"d"})
        with self.assertRaises(pb.PatchError):
            pb.patch_apk(nomf, out, 21)
        junk = put(os.path.join(t, "j.apk"), b"not a zip")
        with self.assertRaises(pb.PatchError):
            pb.patch_apk(junk, out, 21)

    def test_cli(self):
        t = tmpdir()
        src, out, js = self.make(t), os.path.join(t, "o.apk"), os.path.join(t, "o.json")
        s = os.path.join(REPO, "scripts", "patch_minsdk_binary.py")
        r = subprocess.run([sys.executable, s, src, out, "--min-sdk", "19", "--json", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(get(js, "r"))["min_sdk"], {"old": "21", "new": "19"})
        r2 = subprocess.run([sys.executable, s, src, os.path.join(t, "x.apk"), "--min-sdk", "19", "--target-sdk", "abc"],
                            capture_output=True, text=True)
        self.assertNotEqual(r2.returncode, 0)


if __name__ == "__main__":
    unittest.main()
