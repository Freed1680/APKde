import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import package_clean_source


class CleanSourcePackageTests(unittest.TestCase):
    def make_modified_project(self, root: Path) -> Path:
        project = root / "ModifiedProject"
        (project / "work" / "launcher").mkdir(parents=True)
        (project / ".github" / "workflows").mkdir(parents=True)
        (project / "work" / "launcher" / "apktool.yml").write_text("version: 2\n", encoding="utf-8")
        (project / ".github" / "workflows" / "build.yml").write_text("name: build\n", encoding="utf-8")
        return project

    def test_includes_native_workspace_without_ghidra_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = self.make_modified_project(root)
            output = root / "CleanSourceProject"

            manifest = package_clean_source.package(project, output, require_native=False)
            native = output / "native-reconstruction"

            self.assertEqual(manifest["native_pseudocode_files"], 0)
            self.assertEqual(manifest["native_function_indexes"], 0)
            self.assertTrue((native / "README.md").is_file())
            self.assertTrue((native / "CMakeLists.txt").is_file())
            self.assertTrue((native / "include" / "gtav_jni_contract.hpp").is_file())
            self.assertTrue((native / "reconstructed" / "GTAVNativeActivityNoopHandlers.cpp").is_file())
            self.assertTrue((native / "tests" / "gtav_noop_handlers_test.cpp").is_file())
            self.assertFalse((native / "GHIDRA-EXPORT-README.md").exists())
            self.assertIn(
                "native-reconstruction/reconstructed/GTAVNativeActivityNoopHandlers.cpp",
                manifest["independently_reconstructed_sources"],
            )
            stored = json.loads((output / "CLEAN-SOURCE-MANIFEST.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["native_pseudocode_files"], 0)

    def test_require_native_still_rejects_missing_engine_pseudocode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = self.make_modified_project(root)
            with self.assertRaises(SystemExit) as caught:
                package_clean_source.package(project, root / "CleanSourceProject", require_native=True)
            self.assertIn("Required Ghidra run failed for e161.bin", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
