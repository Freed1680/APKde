#!/usr/bin/env python3
"""Compare selected class descriptors in legacy and HOTFIX APK DEX files."""
from __future__ import annotations
import argparse
import struct
import zipfile
from pathlib import Path

TARGET_PREFIXES = ("Lcom/thegwchr/fuzzy/Clean", "Lcom/github/junrar/")

def uleb(data: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        b = data[pos]
        pos += 1
        value |= (b & 0x7f) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
        if shift > 28:
            raise ValueError("invalid ULEB128")

def dex_classes(path: Path) -> set[str]:
    data = path.read_bytes()
    if len(data) < 112 or data[:4] != b"dex\\n":
        raise ValueError(f"Not a DEX file: {path}; header={data[:8].hex()}")
    string_count, string_off = struct.unpack_from("<II", data, 0x38)
    type_count, type_off = struct.unpack_from("<II", data, 0x40)
    class_count, class_off = struct.unpack_from("<II", data, 0x60)
    if max(string_off + string_count * 4, type_off + type_count * 4, class_off + class_count * 32) > len(data):
        raise ValueError(f"DEX table outside file: {path}")
    strings: list[str] = []
    for i in range(string_count):
        off = struct.unpack_from("<I", data, string_off + i * 4)[0]
        _, pos = uleb(data, off)
        end = data.index(b"\\0", pos)
        strings.append(data[pos:end].decode("utf-8", errors="replace"))
    type_desc = []
    for i in range(type_count):
        idx = struct.unpack_from("<I", data, type_off + i * 4)[0]
        type_desc.append(strings[idx])
    result = set()
    for i in range(class_count):
        class_idx = struct.unpack_from("<I", data, class_off + i * 32)[0]
        desc = type_desc[class_idx]
        if desc.startswith(TARGET_PREFIXES):
            result.add(desc)
    return result

def find_source(root: Path, hint: str) -> Path:
    candidates = sorted(root.rglob("CleanSourceProject.zip"))
    if candidates:
        extract = root / (hint + "_expanded")
        extract.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(candidates[0]) as z:
            for info in z.infolist():
                dest = (extract / info.filename).resolve()
                if extract.resolve() not in dest.parents and dest != extract.resolve():
                    raise ValueError("Unsafe nested ZIP path")
            z.extractall(extract)
        root = extract
    dex_files = [p for p in root.rglob("classes*.dex") if p.is_file()]
    if not dex_files:
        raise FileNotFoundError(f"No classes*.dex files found for {hint}")
    return root

def scan(root: Path) -> tuple[set[str], list[str]]:
    found: set[str] = set()
    files = []
    for dex in sorted(root.rglob("classes*.dex")):
        names = dex_classes(dex)
        found |= names
        files.append(f"{dex.relative_to(root)}: {len(names)} target classes")
    return found, files

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy", type=Path, required=True)
    ap.add_argument("--v2", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    legacy_root = find_source(a.legacy, "legacy")
    v2_root = find_source(a.v2, "v2")
    legacy, legacy_files = scan(legacy_root)
    v2, v2_files = scan(v2_root)
    lines = [
        "# DEX class inventory: legacy vs launcherV2", "",
        "Scope: class definitions in classes*.dex matching:",
        *[f"- `{p}`" for p in TARGET_PREFIXES], "",
        "## Legacy DEX files", *[f"- {x}" for x in legacy_files],
        f"Total matching classes: {len(legacy)}", "",
        "## launcherV2 DEX files", *[f"- {x}" for x in v2_files],
        f"Total matching classes: {len(v2)}", "",
        "## Matching classes present in both", *[f"- `{x}`" for x in sorted(legacy & v2)], "",
        "## V2-only classes", *[f"- `{x}`" for x in sorted(v2 - legacy)], "",
        "## Legacy-only classes", *[f"- `{x}`" for x in sorted(legacy - v2)], "",
    ]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

if __name__ == "__main__":
    main()
