#!/usr/bin/env python3
"""Apply the evidence-based side-by-side package identity patch to launcherV2."""
from __future__ import annotations
import argparse, hashlib, json, sys
import xml.etree.ElementTree as ET
from pathlib import Path

OLD = "com.thegwchr.fuzzy"
NEW = "com.thegwchr.fuzxy"
ROOT_REL = Path("work/launcherV2")
NATIVE_COUNTS = {
    "lib/arm64-v8a/libshv.so": 2,
    "lib/arm64-v8a/libs61.so": 2,
    "lib/arm64-v8a/libopn161.so": 12,
    "lib/arm64-v8a/libopeniv.so": 12,
}

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def patch(project):
    root = project / ROOT_REL
    manifest_path = root / "AndroidManifest.xml"
    update_path = root / "smali/com/thegwchr/fuzzy/UpdateActivity.smali"
    exit_path = root / "smali_classes5/com/thegwchr/fuzzy/CleanExitGameClick.smali"
    service_path = root / "smali_classes2/com/openiv/gtavloader/BhaiMenuService.smali"
    config_path = root / "assets/gwsc.properties"
    required = [manifest_path, update_path, exit_path, service_path, config_path]
    required += [root / p for p in NATIVE_COUNTS]
    missing = [str(p.relative_to(project)) for p in required if not p.is_file()]
    if missing:
        raise ValueError(f"Missing required launcherV2 inputs: {missing}")
    old_b, new_b = OLD.encode(), NEW.encode()
    if len(old_b) != len(new_b):
        raise ValueError("Package IDs must have equal byte lengths for safe in-place ELF patching")
    manifest = manifest_path.read_bytes()
    parsed = ET.fromstring(manifest)
    if parsed.attrib.get("package") != OLD:
        raise ValueError(f"Unexpected source package: {parsed.attrib.get('package')!r}")
    manifest_token = f'package="{OLD}"'.encode()
    if manifest.count(manifest_token) != 1:
        raise ValueError("Expected exactly one manifest package attribute")
    update = update_path.read_bytes()
    lookup = (
        b'    const-string v1, "drawable"\n\n'
        b'    invoke-virtual {p0}, Landroid/content/Context;->getPackageName()Ljava/lang/String;\n\n'
        b'    move-result-object v2\n\n'
        b'    const-string v3, "preload_check"'
    )
    lookup_new = (
        b'    const-string v1, "drawable"\n\n'
        b'    const-string v2, "com.thegwchr.fuzzy.bootstrap"\n\n'
        b'    const-string v3, "preload_check"'
    )
    if update.count(lookup) != 1:
        raise ValueError("Could not uniquely locate preload_check resource lookup")
    exit_data = exit_path.read_bytes()
    process_old, process_new = f'"{OLD}:game"'.encode(), f'"{NEW}:game"'.encode()
    if exit_data.count(process_old) != 1:
        raise ValueError("Expected exactly one hardcoded game process name")
    service = service_path.read_bytes()
    if service.count(old_b) != 4:
        raise ValueError(f"Expected 4 package-specific paths in BhaiMenuService, found {service.count(old_b)}")
    native_original = {}
    for rel, count in NATIVE_COUNTS.items():
        data = (root / rel).read_bytes()
        if data.count(old_b) != count:
            raise ValueError(f"{rel}: expected {count} embedded paths, found {data.count(old_b)}")
        native_original[rel] = data
    config_hash = sha256(config_path.read_bytes())
    manifest = manifest.replace(manifest_token, f'package="{NEW}"'.encode(), 1)
    update = update.replace(lookup, lookup_new, 1)
    exit_data = exit_data.replace(process_old, process_new, 1)
    service = service.replace(old_b, new_b)
    manifest_path.write_bytes(manifest)
    update_path.write_bytes(update)
    exit_path.write_bytes(exit_data)
    service_path.write_bytes(service)
    patched_native = {}
    for rel, data in native_original.items():
        changed = data.replace(old_b, new_b)
        if changed.count(old_b) or changed.count(new_b) < NATIVE_COUNTS[rel]:
            raise AssertionError(f"Native string patch verification failed: {rel}")
        (root / rel).write_bytes(changed)
        patched_native[rel] = {"replaced": NATIVE_COUNTS[rel], "sha256": sha256(changed)}
    if ET.fromstring(manifest_path.read_bytes()).attrib.get("package") != NEW:
        raise AssertionError("Final manifest package verification failed")
    if sha256(config_path.read_bytes()) != config_hash:
        raise AssertionError("Custom Server configuration changed unexpectedly")
    if old_b in service_path.read_bytes() or process_old in exit_path.read_bytes():
        raise AssertionError("Old package ID remains in patched fields")
    return {
        "source_package": OLD, "application_id": NEW, "manifest_package_verified": True,
        "resource_namespace_preserved": "com.thegwchr.fuzzy.bootstrap",
        "resource_lookup_patched": True, "game_process_name_patched": True,
        "external_storage_paths_patched": 4, "native_library_paths": patched_native,
        "custom_server_config": {"path": "assets/gwsc.properties", "sha256": config_hash, "preserved": True},
        "intentionally_preserved": [
            "Java/Smali class names and JNI descriptors under com.thegwchr.fuzzy",
            "GTAVNativeActivity original-package comparison used to enable clone status logs",
            "LauncherActivity .bank release checks", "LaunchProfiles preference key",
            "Android resource-table namespace com.thegwchr.fuzzy.bootstrap"
        ]
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path, default=Path("."))
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    try:
        report = patch(args.project.resolve())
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
