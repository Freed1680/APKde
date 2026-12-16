import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/patch_clone_package.py"
spec = importlib.util.spec_from_file_location("patch_clone_package", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PackagePatchTests(unittest.TestCase):
    def make_project(self, base):
        root = base / "work/launcherV2"
        (root / "smali/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes5/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes2/com/openiv/gtavloader").mkdir(parents=True)
        (root / "lib/arm64-v8a").mkdir(parents=True)
        (root / "assets").mkdir()
        (root / "AndroidManifest.xml").write_text('<manifest package="com.thegwchr.fuzzy"/>')
        (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").write_text(
            '    const-string v1, "drawable"\n\n'
            '    invoke-virtual {p0}, Landroid/content/Context;->getPackageName()Ljava/lang/String;\n\n'
            '    move-result-object v2\n\n'
            '    const-string v3, "preload_check"\n'
        )
        (root / "smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali").write_text(
            '    const-string v2, "com.thegwchr.fuzzy:game"\n'
        )
        paths = "\n".join(f'"/sdcard/Android/data/{mod.OLD}/files/x{i}"' for i in range(4))
        (root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").write_text(paths)
        (root / "assets/gwsc.properties").write_text("custom.server.enabled=true\n")
        for rel, count in mod.NATIVE_COUNTS.items():
            (root / rel).write_bytes(b"ELF" + mod.OLD.encode() * count)
        return root

    def test_patch_and_preserve_custom_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self.make_project(base)
            config = (root / "assets/gwsc.properties").read_bytes()
            report = mod.patch(base)
            self.assertEqual(report["application_id"], mod.NEW)
            self.assertEqual(report["external_storage_paths_patched"], 4)
            self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config)
            self.assertIn(f'package="{mod.NEW}"', (root / "AndroidManifest.xml").read_text())
            self.assertIn("com.thegwchr.fuzzy.bootstrap", (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_text())
            self.assertIn(f'"{mod.NEW}:game"', (root / "smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali").read_text())
            for rel in mod.NATIVE_COUNTS:
                self.assertNotIn(mod.OLD.encode(), (root / rel).read_bytes())

    def test_preflight_fails_without_partial_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self.make_project(base)
            (root / "lib/arm64-v8a/libshv.so").write_bytes(b"ELF" + mod.OLD.encode())
            with self.assertRaises(ValueError):
                mod.patch(base)
            self.assertIn(mod.OLD, (root / "AndroidManifest.xml").read_text())


if __name__ == "__main__":
    unittest.main()
