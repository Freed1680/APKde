#!/usr/bin/env python3
"""Port the V2.6 add-on-skins manager into the legacy SkinPage safely.

Only the add-on-skins UI slice is migrated. Existing NSMenu/NSLanguage helpers,
launcher preferences, manifest, application lifecycle, native libraries, and
Custom Server paths remain owned by the legacy build.
"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

FUZZY = "Lcom/thegwchr/fuzzy/"
ADDON_SKIN_FILES = (
    ["CleanAddonSkins.smali"]
    + [f"CleanAddonSkins$$ExternalSyntheticLambda{i}.smali" for i in range(9)]
    + ["CleanKit.smali", "CleanKit$1.smali", "CleanKit$1$1.smali", "CleanKit$2.smali"]
    + [f"CleanKit$$ExternalSyntheticLambda{i}.smali" for i in range(12)]
)

OLD_RANDOM_CALL = (
    "invoke-static {p0}, Lcom/openiv/gtavloader/SkinPage;"
    "->randomOutfit(Lcom/openiv/gtavloader/BhaiMenuService;)Z"
)
NEW_RANDOM_CALL = (
    "invoke-static/range {p0 .. p1}, "
    "Lcom/thegwchr/fuzzy/CleanAddonSkins;->random(Landroid/app/Service;Ljava/lang/String;)Z"
)
ADDON_RENDER_CALL = (
    "invoke-static/range {p0 .. p1}, "
    "Lcom/thegwchr/fuzzy/CleanAddonSkins;->extras(Landroid/app/Service;Landroid/widget/LinearLayout;)Z"
)
RENDER_GATE = (
    "    " + ADDON_RENDER_CALL + "\n"
    "    move-result v0\n"
    "    if-eqz v0, :cond_addon_skins_fallback\n"
    "    return-void\n"
    "    :cond_addon_skins_fallback"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def method_block(text: str, signature: str) -> str:
    start = text.find(signature)
    if start < 0:
        raise ValueError(f"Missing method: {signature}")
    end = text.find(".end method", start)
    if end < 0:
        raise ValueError(f"Unterminated method: {signature}")
    return text[start : end + len(".end method")]


def class_descriptor(text: str, path: Path) -> str:
    match = re.search(r"^\.class\b.*?\s(L[^;\s]+;)", text, re.MULTILINE)
    if not match:
        raise ValueError(f"Missing .class descriptor: {path}")
    return match.group(1)


def collect_fuzzy_classes(root: Path) -> set[str]:
    result: set[str] = set()
    for path in root.rglob("*.smali"):
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        match = re.search(r"^\.class\b.*?\s(Lcom/thegwchr/fuzzy/[^;\s]+;)", content, re.MULTILINE)
        if match:
            result.add(match.group(1))
    return result


def patch(legacy: Path, v2: Path) -> dict:
    legacy_package = legacy / "smali_classes5/com/thegwchr/fuzzy"
    v2_package = v2 / "smali_classes5/com/thegwchr/fuzzy"
    legacy_skin = legacy / "smali_classes3/com/openiv/gtavloader/SkinPage.smali"
    v2_skin = v2 / "smali_classes3/com/openiv/gtavloader/SkinPage.smali"
    manifest = legacy / "AndroidManifest.xml"
    legacy_menu = legacy_package / "NSMenu.smali"
    legacy_language = legacy_package / "NSLanguage.smali"

    for path in (legacy_package, v2_package, legacy_skin.parent):
        if not path.is_dir():
            raise FileNotFoundError(f"Missing expected Smali directory: {path}")
    for path in (legacy_skin, v2_skin, manifest, legacy_menu, legacy_language):
        if not path.is_file():
            raise FileNotFoundError(f"Missing required migration input: {path}")

    # Verify the legacy adapter APIs are present and compatible before copying.
    menu_text = legacy_menu.read_text(encoding="utf-8")
    language_text = legacy_language.read_text(encoding="utf-8")
    if ".method static font(Landroid/content/Context;)Landroid/graphics/Typeface;" not in menu_text:
        raise ValueError("Legacy NSMenu.font(Context) adapter is unavailable")
    if ".method static text(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;" not in language_text:
        raise ValueError("Legacy NSLanguage.text(String,String) adapter is unavailable")

    sources: dict[str, str] = {}
    for name in ADDON_SKIN_FILES:
        source = v2_package / name
        target = legacy_package / name
        if not source.is_file():
            raise FileNotFoundError(f"Missing V2.6 add-on-skins dependency: {source}")
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite existing legacy class: {target}")
        content = source.read_text(encoding="utf-8")
        if "CleanSignature" in content:
            raise ValueError(f"Signature-gate code is not part of this feature slice: {name}")
        sources[name] = content

    # Adapt the two helper classes to the existing legacy utility classes.
    menu_rewrites = 0
    language_rewrites = 0
    for name, content in list(sources.items()):
        if name.startswith("CleanKit"):
            count = content.count(FUZZY + "CleanMenu;")
            menu_rewrites += count
            content = content.replace(FUZZY + "CleanMenu;", FUZZY + "NSMenu;")
        if name.startswith("CleanAddonSkins"):
            count = content.count(FUZZY + "CleanLanguage;")
            language_rewrites += count
            content = content.replace(FUZZY + "CleanLanguage;", FUZZY + "NSLanguage;")
        sources[name] = content

    if menu_rewrites != 2:
        raise ValueError(f"Unexpected CleanKit→NSMenu dependency count: {menu_rewrites}")
    if language_rewrites < 1:
        raise ValueError("CleanAddonSkins has no expected CleanLanguage adapter references")
    if any(FUZZY + "CleanMenu;" in c or FUZZY + "CleanLanguage;" in c for c in sources.values()):
        raise ValueError("Unadapted Clean utility dependency remains in the copied slice")

    # Validate both donor call sites and patch only their corresponding legacy methods.
    donor_text = v2_skin.read_text(encoding="utf-8")
    donor_apply = method_block(donor_text, ".method private static apply(")
    donor_render = method_block(donor_text, ".method static render(")
    if NEW_RANDOM_CALL not in donor_apply or ADDON_RENDER_CALL not in donor_render:
        raise ValueError("V2.6 donor SkinPage does not match the expected add-on-skins integration")

    skin_text = legacy_skin.read_text(encoding="utf-8")
    apply_block = method_block(skin_text, ".method private static apply(")
    if apply_block.count(OLD_RANDOM_CALL) != 1:
        raise ValueError("Legacy SkinPage.apply randomOutfit call is missing or ambiguous")
    patched_apply = apply_block.replace(OLD_RANDOM_CALL, NEW_RANDOM_CALL, 1)
    skin_text = skin_text.replace(apply_block, patched_apply, 1)

    render_block = method_block(skin_text, ".method static render(")
    if "CleanAddonSkins" in render_block or "cond_addon_skins_fallback" in render_block:
        raise ValueError("Legacy SkinPage.render already contains an add-on-skins hook")
    locals_anchor = "    .locals 10\n"
    if render_block.count(locals_anchor) != 1:
        raise ValueError("Unexpected legacy SkinPage.render local-register layout")
    patched_render = render_block.replace(locals_anchor, locals_anchor + RENDER_GATE + "\n", 1)
    skin_text = skin_text.replace(render_block, patched_render, 1)

    # Resolve every newly introduced app-package class descriptor before writing.
    new_descriptors: set[str] = set()
    for name, content in sources.items():
        source_path = v2_package / name
        descriptor = class_descriptor(content, source_path)
        if descriptor in new_descriptors:
            raise ValueError(f"Duplicate class descriptor in feature slice: {descriptor}")
        new_descriptors.add(descriptor)

    existing_descriptors = collect_fuzzy_classes(legacy)
    duplicates = sorted(new_descriptors & existing_descriptors)
    if duplicates:
        raise ValueError(f"Add-on-skins classes already exist in legacy project: {duplicates}")

    required_descriptors: set[str] = set()
    for content in sources.values():
        required_descriptors.update(re.findall(r"(Lcom/thegwchr/fuzzy/[^;\s]+;)", content))
    required_descriptors.update(re.findall(r"(Lcom/thegwchr/fuzzy/[^;\s]+;)", skin_text))
    unresolved = sorted(required_descriptors - existing_descriptors - new_descriptors)
    if unresolved:
        raise ValueError(f"Unresolved add-on-skins app descriptors: {unresolved}")

    # Record guard files; only SkinPage plus the new class set may change.
    manifest_hash = sha256(manifest)
    protected = [
        legacy / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali",
        legacy / "smali_classes5/com/thegwchr/fuzzy/NSRefreshHost.smali",
    ]
    protected_hashes = {p: sha256(p) for p in protected if p.is_file()}
    signature_files = list(legacy.rglob("*CleanSignature*.smali"))
    signature_hashes = {p: sha256(p) for p in signature_files}

    # All preflight checks are complete. Apply the bounded change.
    for name, content in sources.items():
        (legacy_package / name).write_text(content, encoding="utf-8")
    legacy_skin.write_text(skin_text, encoding="utf-8")

    if sha256(manifest) != manifest_hash:
        raise ValueError("AndroidManifest.xml changed unexpectedly")
    for path, before in protected_hashes.items():
        if sha256(path) != before:
            raise ValueError(f"Protected legacy integration file changed: {path}")
    for path, before in signature_hashes.items():
        if sha256(path) != before:
            raise ValueError(f"Legacy signature-related file changed: {path}")

    final_skin = legacy_skin.read_text(encoding="utf-8")
    if final_skin.count(NEW_RANDOM_CALL) != 1 or final_skin.count(ADDON_RENDER_CALL) != 1:
        raise ValueError("SkinPage integration post-check failed")

    return {
        "copied_files": list(ADDON_SKIN_FILES),
        "copied_count": len(ADDON_SKIN_FILES),
        "menu_adapter_rewrites": menu_rewrites,
        "language_adapter_rewrites": language_rewrites,
        "new_class_count": len(new_descriptors),
        "app_descriptors_checked": len(required_descriptors),
        "unresolved_app_descriptors": unresolved,
        "manifest_sha256_unchanged": manifest_hash,
        "protected_files_unchanged": [str(p.relative_to(legacy)) for p in protected_hashes],
        "signature_files_unchanged": len(signature_hashes),
        "preferences_store": "bhai_trainer (existing V-Clean store)",
        "new_preferences_keys": ["clean_auto_peds", "clean_skins", "clean_skins_off"],
        "skin_page_hooks": ["CleanAddonSkins.random", "CleanAddonSkins.extras"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy", type=Path, required=True)
    parser.add_argument("--v2", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    result = patch(args.legacy, args.v2)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# V2.6 add-on-skins migration",
        "",
        "- Ported the V2.6 add-on-skins manager into the existing legacy SkinPage.",
        f"- Smali files copied: {result['copied_count']}.",
        f"- New app class descriptors checked: {result['new_class_count']}.",
        f"- App descriptors checked: {result['app_descriptors_checked']}; unresolved: {len(result['unresolved_app_descriptors'])}.",
        f"- Reused legacy helpers: NSMenu.font ({result['menu_adapter_rewrites']} references) and NSLanguage.text ({result['language_adapter_rewrites']} references).",
        "- Preserved the existing bhai_trainer SharedPreferences store and the legacy skin_random_outfit setting.",
        "- AndroidManifest.xml, BhaiMenuService, NSRefreshHost, native libraries, and all existing signature-related files were left unchanged.",
        "- CleanSignature was not copied or invoked.",
        "- Static Smali integration only; APK build and device behavior are verified separately.",
        "",
        "## Copied classes",
        *[f"- {name}" for name in result["copied_files"]],
        "",
    ]
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
