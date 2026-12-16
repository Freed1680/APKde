#!/usr/bin/env python3
"""Create an emulator-only Java APK copy with native libraries removed."""
from __future__ import annotations
import argparse
import hashlib
import zipfile
from pathlib import Path

SIGNATURE_SUFFIXES = (".RSA", ".DSA", ".EC", ".SF", ".MF")

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    removed = []
    copied = 0
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(a.apk, "r") as src, zipfile.ZipFile(a.output, "w") as dst:
        names = set(src.namelist())
        if "classes5.dex" not in names:
            raise RuntimeError("Source APK does not contain classes5.dex")
        for info in src.infolist():
            name = info.filename
            if name.startswith("lib/"):
                removed.append(name)
                continue
            if name.startswith("META-INF/") and name.upper().endswith(SIGNATURE_SUFFIXES):
                continue
            dst.writestr(info, src.read(name))
            copied += 1
    with zipfile.ZipFile(a.output) as check:
        if any(n.startswith("lib/") for n in check.namelist()):
            raise RuntimeError("Native library entries remain in emulator test APK")
        if "classes5.dex" not in check.namelist():
            raise RuntimeError("DEX payload missing from emulator test APK")
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(
        "# Emulator-only target APK preparation\n\n"
        f"- Original APK SHA-256: {hashlib.sha256(a.apk.read_bytes()).hexdigest()}\n"
        f"- Copied APK entries: {copied}\n"
        f"- Native library entries removed for x86_64 emulator only: {len(removed)}\n"
        "- DEX, resources, and AndroidManifest.xml are preserved byte-for-byte; this test copy is not a deliverable APK.\n",
        encoding="utf-8",
    )
    print(f"Prepared emulator-only APK; removed {len(removed)} native library entries.")

if __name__ == "__main__":
    main()
