import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/migrate_addon_skins.py"
spec = importlib.util.spec_from_file_location("migrate_addon_skins", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class AddonSkinsMigrationTests(unittest.TestCase):
    def make_project(self, root: Path):
        legacy = root / "legacy/work/launcher"
        v2 = root / "v2/work/launcherV2"

        legacy_pkg = legacy / "smali_classes5/com/thegwchr/fuzzy"
        legacy_pkg.mkdir(parents=True)
        (legacy / "smali_classes2/com/openiv/gtavloader").mkdir(parents=True)
        skin_dir = legacy / "smali_classes3/com/openiv/gtavloader"
        skin_dir.mkdir(parents=True)
        (legacy / "AndroidManifest.xml").write_text(
            '<manifest package="com.thegwchr.fuzzy"/>', encoding="utf-8"
        )
        (legacy_pkg / "NSMenu.smali").write_text(
            ".class public Lcom/thegwchr/fuzzy/NSMenu;\n"
            ".method static font(Landroid/content/Context;)Landroid/graphics/Typeface;\n"
            ".end method\n",
            encoding="utf-8",
        )
        (legacy_pkg / "NSLanguage.smali").write_text(
            ".class public Lcom/thegwchr/fuzzy/NSLanguage;\n"
            ".method static text(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;\n"
            ".end method\n",
            encoding="utf-8",
        )
        (legacy / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").write_text(
            ".class Lcom/openiv/gtavloader/BhaiMenuService;\n", encoding="utf-8"
        )
        (legacy_pkg / "NSRefreshHost.smali").write_text(
            ".class Lcom/thegwchr/fuzzy/NSRefreshHost;\n", encoding="utf-8"
        )

        old_skin = (
            ".class Lcom/openiv/gtavloader/SkinPage;\n"
            ".method private static apply(Lcom/openiv/gtavloader/BhaiMenuService;Ljava/lang/String;Ljava/lang/String;)V\n"
            "    .locals 7\n"
            f"    {mod.OLD_RANDOM_CALL}\n"
            "    return-void\n"
            ".end method\n"
            ".method static render(Lcom/openiv/gtavloader/BhaiMenuService;Landroid/widget/LinearLayout;)V\n"
            "    .locals 10\n"
            f"    {mod.OLD_RANDOM_CALL}\n"
            "    return-void\n"
            ".end method\n"
        )
        (skin_dir / "SkinPage.smali").write_text(old_skin, encoding="utf-8")

        v2_pkg = v2 / "smali_classes5/com/thegwchr/fuzzy"
        v2_pkg.mkdir(parents=True)
        (v2 / "smali_classes3/com/openiv/gtavloader").mkdir(parents=True)
        for name in mod.ADDON_SKIN_FILES:
            base = name.removesuffix(".smali")
            if name == "CleanAddonSkins.smali":
                content = (
                    ".class public final Lcom/thegwchr/fuzzy/CleanAddonSkins;\n"
                    '    const-string v0, "bhai_trainer"\n'
                    "    invoke-static {p0}, Lcom/thegwchr/fuzzy/CleanLanguage;->text(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;\n"
                    "    invoke-static {p0}, Lcom/thegwchr/fuzzy/CleanKit;->section(Ljava/lang/String;)V\n"
                )
            elif name == "CleanKit.smali":
                content = (
                    ".class public final Lcom/thegwchr/fuzzy/CleanKit;\n"
                    "    invoke-static {p0}, Lcom/thegwchr/fuzzy/CleanMenu;->font(Landroid/content/Context;)Landroid/graphics/Typeface;\n"
                    "    invoke-static {p0}, Lcom/thegwchr/fuzzy/CleanMenu;->font(Landroid/content/Context;)Landroid/graphics/Typeface;\n"
                )
            else:
                content = f".class public final Lcom/thegwchr/fuzzy/{base};\n"
            (v2_pkg / name).write_text(content, encoding="utf-8")

        v2_skin = (
            ".class Lcom/openiv/gtavloader/SkinPage;\n"
            ".method private static apply(Lcom/openiv/gtavloader/BhaiMenuService;Ljava/lang/String;Ljava/lang/String;)V\n"
            "    .locals 7\n"
            f"    {mod.NEW_RANDOM_CALL}\n"
            "    return-void\n"
            ".end method\n"
            ".method static render(Lcom/openiv/gtavloader/BhaiMenuService;Landroid/widget/LinearLayout;)V\n"
            "    .locals 10\n"
            f"    {mod.ADDON_RENDER_CALL}\n"
            "    return-void\n"
            ".end method\n"
        )
        (v2 / "smali_classes3/com/openiv/gtavloader/SkinPage.smali").write_text(
            v2_skin, encoding="utf-8"
        )
        return legacy, v2

    def test_port_preserves_legacy_helpers_and_skinpage_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy, v2 = self.make_project(Path(tmp))
            manifest_before = (legacy / "AndroidManifest.xml").read_bytes()
            service_before = (
                legacy / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali"
            ).read_bytes()
            host_before = (
                legacy / "smali_classes5/com/thegwchr/fuzzy/NSRefreshHost.smali"
            ).read_bytes()

            result = mod.patch(legacy, v2)

            skin = (
                legacy / "smali_classes3/com/openiv/gtavloader/SkinPage.smali"
            ).read_text(encoding="utf-8")
            apply_block = mod.method_block(skin, ".method private static apply(")
            render_block = mod.method_block(skin, ".method static render(")

            self.assertEqual(result["copied_count"], 25)
            self.assertEqual(result["menu_adapter_rewrites"], 2)
            self.assertEqual(result["language_adapter_rewrites"], 1)
            self.assertEqual(result["unresolved_app_descriptors"], [])
            self.assertIn(mod.NEW_RANDOM_CALL, apply_block)
            self.assertNotIn(mod.OLD_RANDOM_CALL, apply_block)
            self.assertIn(mod.ADDON_RENDER_CALL, render_block)
            self.assertIn(mod.OLD_RANDOM_CALL, render_block)
            self.assertIn(
                "NSMenu;->font(",
                (legacy / "smali_classes5/com/thegwchr/fuzzy/CleanKit.smali").read_text(),
            )
            self.assertIn(
                "NSLanguage;->text(",
                (legacy / "smali_classes5/com/thegwchr/fuzzy/CleanAddonSkins.smali").read_text(),
            )
            self.assertEqual((legacy / "AndroidManifest.xml").read_bytes(), manifest_before)
            self.assertEqual(
                (legacy / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali").read_bytes(),
                service_before,
            )
            self.assertEqual(
                (legacy / "smali_classes5/com/thegwchr/fuzzy/NSRefreshHost.smali").read_bytes(),
                host_before,
            )
            self.assertFalse(list(legacy.rglob("*CleanSignature*.smali")))

    def test_preflight_refuses_overwrite_without_modifying_skinpage(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy, v2 = self.make_project(Path(tmp))
            skin = legacy / "smali_classes3/com/openiv/gtavloader/SkinPage.smali"
            before = skin.read_bytes()
            (legacy / "smali_classes5/com/thegwchr/fuzzy/CleanAddonSkins.smali").write_text(
                ".class Lcom/thegwchr/fuzzy/CleanAddonSkins;\n", encoding="utf-8"
            )
            with self.assertRaises(FileExistsError):
                mod.patch(legacy, v2)
            self.assertEqual(skin.read_bytes(), before)

    def test_missing_dependency_fails_before_partial_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy, v2 = self.make_project(Path(tmp))
            skin = legacy / "smali_classes3/com/openiv/gtavloader/SkinPage.smali"
            before = skin.read_bytes()
            (
                v2
                / "smali_classes5/com/thegwchr/fuzzy/CleanKit$$ExternalSyntheticLambda11.smali"
            ).unlink()
            with self.assertRaises(FileNotFoundError):
                mod.patch(legacy, v2)
            self.assertEqual(skin.read_bytes(), before)
            self.assertFalse(
                (legacy / "smali_classes5/com/thegwchr/fuzzy/CleanAddonSkins.smali").exists()
            )


if __name__ == "__main__":
    unittest.main()
