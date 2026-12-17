import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/patch_clone_package.py"
spec = importlib.util.spec_from_file_location("patch_clone_package", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PackagePatchTests(unittest.TestCase):
    def make_project(self, base: Path, root_rel: Path, exit_name: str):
        root = base / root_rel
        (root / "smali/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes5/com/thegwchr/fuzzy").mkdir(parents=True)
        (root / "smali_classes2/com/openiv/gtavloader").mkdir(parents=True)
        (root / "lib/arm64-v8a").mkdir(parents=True)
        (root / "assets").mkdir()
        (root / "AndroidManifest.xml").write_text(
            '<manifest package="com.thegwchr.fuzzy"/>', encoding="utf-8"
        )
        (root / "apktool.yml").write_text(
            "resourcesInfo:\n  packageId: 127\n  packageName: com.thegwchr.fuzzy.bootstrap\n",
            encoding="utf-8",
        )
        (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").write_bytes(
            b'    const-string v1, "drawable"\n\n'
            b'    invoke-virtual {p0}, Landroid/content/Context;->getPackageName()Ljava/lang/String;\n\n'
            b'    move-result-object v2\n\n'
            b'    const-string v3, "preload_check"'
        )
        (root / "smali_classes5/com/thegwchr/fuzzy" / exit_name).write_bytes(
            f'    const-string v2, "{mod.OLD}:game"\n'.encode()
        )
        paths = "\n".join(
            f'"/sdcard/Android/data/{mod.OLD}/files/x{i}"' for i in range(4)
        )
        (root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").write_text(
            paths, encoding="utf-8"
        )
        config = (
            "SERVER_NAME=Example Server\n"
            "SERVER_HOST=server.example.invalid\n"
            "WEB_URL=https://server.example.invalid/\n"
            "SELF_SIGNED_CERT=1\n"
        ).encode()
        (root / "assets/gwsc.properties").write_bytes(config)
        # These values must remain untouched: Java/JNI namespace and known prefs.
        (root / "smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali").write_text(
            f'    const-string v0, "{mod.OLD}"\n', encoding="utf-8"
        )
        (root / "smali_classes4").mkdir(parents=True, exist_ok=True)
        (root / "smali_classes4/com.thegwchr.fuzzy").mkdir(parents=True, exist_ok=True)
        (root / "smali_classes5/com/thegwchr/fuzzy/CleanSignature.smali").write_text(
            ".class Lcom/thegwchr/fuzzy/CleanSignature;\n", encoding="utf-8"
        )
        for rel, count in mod.NATIVE_COUNTS.items():
            (root / rel).write_bytes(b"\x7fELF" + mod.OLD.encode() * count)
        return root, config

    def assert_package_patched(self, root: Path, config: bytes, exit_name: str):
        report = mod.patch(root.parent.parent, root.relative_to(root.parent.parent))
        self.assertEqual(report["application_id"], mod.NEW)
        self.assertEqual(report["external_storage_paths_patched"], 4)
        self.assertEqual(report["game_exit_class"], f"smali_classes5/com/thegwchr/fuzzy/{exit_name}")
        self.assertEqual(report["custom_server_config"]["sha256"], mod.sha256(config))
        self.assertTrue(report["custom_server_config"]["preserved"])
        self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config)
        self.assertIn(f'package="{mod.NEW}"', (root / "AndroidManifest.xml").read_text())
        update = (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_text()
        self.assertIn(mod.RESOURCE_NAMESPACE, update)
        exit_text = (root / "smali_classes5/com/thegwchr/fuzzy" / exit_name).read_text()
        self.assertIn(f'"{mod.NEW}:game"', exit_text)
        service_text = (root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").read_text()
        self.assertNotIn(f"/Android/data/{mod.OLD}/", service_text)
        self.assertIn(f'const-string v0, "{mod.OLD}"',
                      (root / "smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali").read_text())
        self.assertTrue((root / "smali_classes5/com/thegwchr/fuzzy/CleanSignature.smali").is_file())
        self.assertEqual(report["clean_signature_copied_or_invoked"], False)
        for rel in mod.NATIVE_COUNTS:
            data = (root / rel).read_bytes()
            self.assertNotIn(mod.OLD.encode(), data)
            self.assertEqual(len(data), 4 + len(mod.NEW) * mod.NATIVE_COUNTS[rel])

    def test_patch_legacy_launcher_keeps_namespace_and_custom_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, config = self.make_project(
                base, root_rel, "NSExitGameClick.smali"
            )
            mod.patch(base, root_rel)
            # The actual legacy exit class is the only process-name site.
            self.assert_package_result(root, config, "NSExitGameClick.smali")

    def test_patch_v2_launcher_keeps_namespace_and_custom_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcherV2")
            root, config = self.make_project(
                base, root_rel, "CleanExitGameClick.smali"
            )
            mod.patch(base, root_rel)
            self.assert_package_result(root, config, "CleanExitGameClick.smali")

    def assert_package_result(self, root: Path, config: bytes, exit_name: str):
        self.assertEqual(
            (root / "AndroidManifest.xml").read_text().count(f'package="{mod.NEW}"'),
            1,
        )
        self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config)
        self.assertIn(
            mod.RESOURCE_NAMESPACE,
            (root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali").read_text(),
        )
        exit_text = (root / "smali_classes5/com/thegwchr/fuzzy" / exit_name).read_text()
        self.assertIn(f'"{mod.NEW}:game"', exit_text)
        self.assertNotIn(f'"{mod.OLD}:game"', exit_text)
        for rel in mod.NATIVE_COUNTS:
            data = (root / rel).read_bytes()
            self.assertNotIn(mod.OLD.encode(), data)
            self.assertEqual(len(data), 4 + len(mod.NEW) * mod.NATIVE_COUNTS[rel])
        self.assertIn(
            f'const-string v0, "{mod.OLD}"',
            (root / "smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali").read_text(),
        )

    def test_preflight_fails_without_partial_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, config = self.make_project(base, root_rel, "NSExitGameClick.smali")
            manifest_before = (root / "AndroidManifest.xml").read_bytes()
            config_before = (root / "assets/gwsc.properties").read_bytes()
            (root / "lib/arm64-v8a/libshv.so").write_bytes(
                b"\x7fELF" + mod.OLD.encode()
            )
            with self.assertRaises(ValueError):
                mod.patch(base, root_rel)
            self.assertEqual((root / "AndroidManifest.xml").read_bytes(), manifest_before)
            self.assertEqual((root / "assets/gwsc.properties").read_bytes(), config_before)

    def test_preflight_requires_exactly_one_exit_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root_rel = Path("work/launcher")
            root, _ = self.make_project(base, root_rel, "NSExitGameClick.smali")
            (root / "smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali").write_text(
                f'    const-string v2, "{mod.OLD}:game"\n', encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                mod.patch(base, root_rel)


if __name__ == "__main__":
    unittest.main()
