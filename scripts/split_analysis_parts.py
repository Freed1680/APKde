#!/usr/bin/env python3
"""Split a CleanSourceProject Actions artifact into small, searchable analysis parts."""
from __future__ import annotations
import argparse
import fnmatch
import os
from pathlib import Path
import shutil
import zipfile

PARTS = {
    # Engine-specific reports must be claimed before broad analysis/assets buckets.
    "04-Engine-e161": ("Engine 1.61 payload analysis and pseudocode", (
        "*/e161.bin/*", "*/e161/*", "*/engine/e161.bin",
    )),
    "05-Engine-e173": ("Engine 1.73 payload analysis and pseudocode", (
        "*/e173.bin/*", "*/e173/*", "*/engine/e173.bin",
    )),
    "01-Java-Smali": ("Java/JADX source, DEX and Smali classes", (
        "*/sources/*", "*/smali/*", "*/smali_classes*/*", "*/classes*.dex",
        "*/work/*/smali/*", "*/work/*/smali_classes*/*", "*/work/*/classes*.dex",
    )),
    "03-Native-Libraries": ("JNI libraries, ELF metadata, symbols and native reports", (
        "*/lib/*", "*/analysis/native/*", "*/native/*", "*/jni/*",
    )),
    "02-Manifest-Resources": ("Manifest, resources, assets and Android packaging metadata", (
        "*/AndroidManifest.xml", "*/res/*", "*/resources.arsc", "*/assets/*",
        "*/apktool.yml", "*/original/*", "*/unknown/*",
    )),
    "06-Reports-Indexes": ("Indexes, manifests, summaries, logs and remaining analysis metadata", (
        "*/manifest.json", "*/summary.md", "*/README*", "*/function-index.tsv",
        "*/engine-payload-build-ids.tsv", "*/analysis/*", "*/reports/*",
        "*/logs/*", "*.md", "*.tsv", "*.json", "*.txt",
    )),
}

def safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    root = dest.resolve()
    for info in zf.infolist():
        target = (dest / info.filename).resolve()
        if target != root and root not in target.parents:
            raise RuntimeError(f"Unsafe ZIP path: {info.filename}")
    zf.extractall(dest)

def matches(rel: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in patterns)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, type=Path, help="Downloaded Actions artifact ZIP")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    work = args.out / "_expanded"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.input) as outer:
        safe_extract(outer, work)
    nested = list(work.rglob("CleanSourceProject.zip"))
    if nested:
        source = work / "_clean_source"
        source.mkdir()
        with zipfile.ZipFile(nested[0]) as inner:
            safe_extract(inner, source)
        roots = [p for p in source.rglob("work") if p.is_dir()]
        scan = roots[0].parent if roots else source
    else:
        scan = work
    files = sorted(p for p in scan.rglob("*") if p.is_file())
    args.out.mkdir(parents=True, exist_ok=True)
    assigned: set[Path] = set()
    index = ["# Run artifact — partition index", "", f"Input: {args.input.name}", f"Files scanned: {len(files)}", ""]
    for part, (description, patterns) in PARTS.items():
        target = args.out / part
        target.mkdir(parents=True, exist_ok=True)
        selected = []
        for path in files:
            rel = path.relative_to(scan).as_posix()
            if path not in assigned and matches(rel, patterns):
                selected.append((path, rel))
                assigned.add(path)
        with zipfile.ZipFile(args.out / f"{part}.zip", "w", compression=zipfile.ZIP_STORED) as z:
            for path, rel in selected:
                z.write(path, rel)
        index += [f"## {part}", description, f"Files: {len(selected)}", f"Archive: {part}.zip", ""]
        index += [f"- {rel}" for _, rel in selected[:250]]
        if len(selected) > 250:
            index.append(f"- ... {len(selected)-250} more files (see files.txt)")
        (target / "files.txt").write_text("\n".join(rel for _, rel in selected) + "\n", encoding="utf-8")
    # Anything not classified remains available as a final catch-all part.
    remaining = [(p, p.relative_to(scan).as_posix()) for p in files if p not in assigned]
    with zipfile.ZipFile(args.out / "07-Other.zip", "w", compression=zipfile.ZIP_STORED) as z:
        for path, rel in remaining:
            z.write(path, rel)
    index += ["## 07-Other", "Files not matched by the predefined categories.", f"Files: {len(remaining)}", "Archive: 07-Other.zip", ""]
    index += [f"- {rel}" for _, rel in remaining[:250]]
    if len(remaining) > 250:
        index.append(f"- ... {len(remaining)-250} more files (see 07-Other-files.txt)")
    (args.out / "07-Other-files.txt").write_text("\n".join(rel for _, rel in remaining) + "\n", encoding="utf-8")
    (args.out / "PART-INDEX.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    shutil.rmtree(work)

if __name__ == "__main__":
    main()
