#!/usr/bin/env python3
"""Apply the verified side-by-side package identity patch to a decoded launcher tree.

The app's Java/Smali and JNI class namespace deliberately remains
com.thegwchr.fuzzy. Only the application ID, package-specific external paths,
the game process name, and the preload resource lookup are changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

OLD = "com.thegwchr.fuzzy"
NEW = "com.thegwchr.fuzxy"
RESOURCE_NAMESPACE = "com.thegwchr.fuzzy.bootstrap"
NATIVE_COUNTS = {
    "lib/arm64-v8a/libshv.so": 2,
    "lib/arm64-v8a/libs61.so": 2,
    "lib/arm64-v8a/libopn161.so": 12,
    "lib/arm64-v8a/libopeniv.so": 12,
}
EXIT_CANDIDATES = (
    Path("smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali"),
    Path("smali_classes5/com/thegwchr/fuzzy/NSExitGameClick.smali"),
)

LOOKUP = (
    b'    const-string v1, "drawable"\n\n'
    b'    invoke-virtual {p0}, Landroid/content/Context;->getPackageName()Ljava/lang/String;\n\n'
    b'    move-result-object v2\n\n'
    b'    const-string v3, "preload_check"'
)
LOOKUP_PATCHED = (
    b'    const-string v1, "drawable"\n\n'
    + f'    const-string v2, "{RESOURCE_NAMESPACE}"\n\n'.encode()
    + b'    const-string v3, "preload_check"'
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def patch(project: Path, root_rel: Path) -> dict:
    root = project / root_rel
    manifest_path = root / "AndroidManifest.xml"
    apktool_path = root / "apktool.yml"
    update_path = root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali"
    service_path = root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali"
    config_path = root / "assets/gwsc.properties"

    required = [manifest_path, apktool_path, update_path, service_path, config_path]
    required += [root / rel for rel in NATIVE_COUNTS]
    missing = [str(path.relative_to(project)) for path in required if not path.is_file()]
    if missing:
        raise ValueError(f"Missing required launcher inputs: {missing}")

    present_exit = [root / rel for rel in EXIT_CANDIDATES if (root / rel).is_file()]
    if len(present_exit) != 1:
        raise ValueError(
            "Expected exactly one supported game-exit class "
            f"({[str(p.relative_to(root)) for p in present_exit]}); "
            f"candidates are {[str(p) for p in EXIT_CANDIDATES]}"
        )
    exit_path = present_exit[0]

    old_b = OLD.encode("ascii")
    new_b = NEW.encode("ascii")
    if len(old_b) != len(new_b):
        raise ValueError("Source and clone package IDs must have equal byte lengths for safe ELF patching")

    manifest_before = manifest_path.read_bytes()
    parsed_manifest = ET.fromstring(manifest_before)
    if parsed_manifest.attrib.get("package") != OLD:
        raise ValueError(f"Unexpected source package: {parsed_manifest.attrib.get('package')!r}")
    manifest_token = f'package="{OLD}"'.encode("ascii")
    if manifest_before.count(manifest_token) != 1:
        raise ValueError("Expected exactly one manifest package attribute")

    apktool_text = apktool_path.read_text(encoding="utf-8")
    if not re.search(
        rf"(?m)^\s*packageName:\s*{re.escape(RESOURCE_NAMESPACE)}\s*(?:#.*)?$",
        apktool_text,
    ):
        raise ValueError(
            "apktool resource namespace does not match the verified "
            f"{RESOURCE_NAMESPACE!r} preload-check namespace"
        )

    update_before = update_path.read_bytes()
    if update_before.count(LOOKUP) != 1:
        raise ValueError("Could not uniquely locate the preload_check resource lookup")

    exit_before = exit_path.read_bytes()
    process_old = f'"{OLD}:game"'.encode("ascii")
    process_new = f'"{NEW}:game"'.encode("ascii")
    if exit_before.count(process_old) != 1:
        raise ValueError(
            f"Expected exactly one {OLD}:game process name in {exit_path.relative_to(root)}"
        )

    service_before = service_path.read_bytes()
    if service_before.count(old_b) != 4:
        raise ValueError(
            "Expected exactly 4 package-specific paths in BhaiMenuService, "
            f"found {service_before.count(old_b)}"
        )

    native_before: dict[str, bytes] = {}
    for rel, expected_count in NATIVE_COUNTS.items():
        data = (root / rel).read_bytes()
        actual_count = data.count(old_b)
        if actual_count != expected_count:
            raise ValueError(f"{rel}: expected {expected_count} embedded package paths, found {actual_count}")
        native_before[rel] = data

    config_before = config_path.read_bytes()
    config_hash = sha256(config_before)
    signature_files = sorted(root.rglob("*CleanSignature*.smali"))
    signature_hashes = {p: sha256(p.read_bytes()) for p in signature_files}

    # Prepare all transformed bytes in memory before writing any file.
    manifest_after = manifest_before.replace(manifest_token, f'package="{NEW}"'.encode("ascii"), 1)
    update_after = update_before.replace(LOOKUP, LOOKUP_PATCHED, 1)
    exit_after = exit_before.replace(process_old, process_new, 1)
    service_after = service_before.replace(old_b, new_b)

    native_after: dict[str, bytes] = {}
    native_report: dict[str, dict] = {}
    for rel, data in native_before.items():
        changed = data.replace(old_b, new_b)
        if changed.count(old_b) != 0 or changed.count(new_b) < NATIVE_COUNTS[rel]:
            raise AssertionError(f"Native string patch preflight failed: {rel}")
        if len(changed) != len(data):
            raise AssertionError(f"Native file size changed unexpectedly: {rel}")
        native_after[rel] = changed
        native_report[rel] = {
            "replaced": NATIVE_COUNTS[rel],
            "size": len(changed),
            "sha256": sha256(changed),
        }

    # No new classes, JNI descriptors, resource files, or signature code are copied.
    # Only the verified package-specific fields above are changed.
    manifest_path.write_bytes(manifest_after)
    update_path.write_bytes(update_after)
    exit_path.write_bytes(exit_after)
    service_path.write_bytes(service_after)
    for rel, changed in native_after.items():
        (root / rel).write_bytes(changed)

    if ET.fromstring(manifest_path.read_bytes()).attrib.get("package") != NEW:
        raise AssertionError("Final manifest package verification failed")
    if LOOKUP_PATCHED not in update_path.read_bytes():
        raise AssertionError("Preload resource lookup patch verification failed")
    if process_old in exit_path.read_bytes() or process_new not in exit_path.read_bytes():
        raise AssertionError("Game process name patch verification failed")
    if old_b in service_path.read_bytes():
        raise AssertionError("Old package ID remains in BhaiMenuService paths")
    for rel in NATIVE_COUNTS:
        data = (root / rel).read_bytes()
        if old_b in data:
            raise AssertionError(f"Old package path remains in native library: {rel}")
        if len(data) != len(native_before[rel]):
            raise AssertionError(f"Native library size changed after patch: {rel}")
    if sha256(config_path.read_bytes()) != config_hash:
        raise AssertionError("Custom Server configuration changed unexpectedly")
    for path, before_hash in signature_hashes.items():
        if sha256(path.read_bytes()) != before_hash:
            raise AssertionError(f"Signature-related Smali changed unexpectedly: {path.relative_to(root)}")

    return {
        "root": root_rel.as_posix(),
        "source_package": OLD,
        "application_id": NEW,
        "manifest_package_verified": True,
        "resource_namespace_preserved": RESOURCE_NAMESPACE,
        "resource_lookup_patched": True,
        "game_exit_class": exit_path.relative_to(root).as_posix(),
        "game_process_name_patched": True,
        "external_storage_paths_patched": 4,
        "native_library_paths": native_report,
        "custom_server_config": {
            "path": "assets/gwsc.properties",
            "sha256": config_hash,
            "size": len(config_before),
            "preserved": True,
        },
        "signature_files_checked_unchanged": len(signature_hashes),
        "clean_signature_copied_or_invoked": False,
        "intentionally_preserved": [
            "Java/Smali class names and JNI descriptors under com.thegwchr.fuzzy",
            "GTAVNativeActivity original-package comparison",
            "LauncherActivity .bank release checks",
            "LaunchProfiles sandbox preference keys",
            "NSEngine activity alias, NSLocation and NSLanguage reflection class names",
            f"Android resource-table namespace {RESOURCE_NAMESPACE}",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("--root", type=Path, default=Path("work/launcherV2"),
                        help="Decoded APK root relative to --project (V2 or legacy)")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    try:
        report = patch(args.project.resolve(), args.root)
    except Exception as exc:
        print(f"PACKAGE PATCH FAILED: {exc}", file=sys.stderr)
        return 1

    rendered = json.dumps(report, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
