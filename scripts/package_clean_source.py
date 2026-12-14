#!/usr/bin/env python3
"""Create a source-focused, buildable workspace from a full Apktool project."""
import argparse
import json
import shutil
from pathlib import Path

def package(project: Path, output: Path):
    project, output = project.resolve(), output.resolve()
    if not (project / "work").is_dir() or not (project / ".github/workflows/build.yml").is_file():
        raise SystemExit("ModifiedProject is incomplete: work/ or build workflow missing")
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(project, output)

    # Keep only source navigation and recovery limitations in this package.
    analysis = output / "analysis"
    if analysis.exists():
        for child in list(analysis.iterdir()):
            if child.name not in {"source-index", "REA-LIMITATIONS.md"}:
                shutil.rmtree(child) if child.is_dir() else child.unlink()

    # JADX's copied manifest/resources/assets/libs duplicate the Apktool tree.
    java_root, java_count = output / "java-source", 0
    if java_root.exists():
        for path in sorted(java_root.rglob("*"), reverse=True):
            if path.is_file():
                if path.suffix == ".java":
                    java_count += 1
                elif path.name != "README.md":
                    path.unlink()
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()

    readme = output / "README.md"
    if readme.exists():
        content = readme.read_text(encoding="utf-8", errors="replace")
        content = content.replace(
            "โปรเจกต์นี้สร้างอัตโนมัติจากการ **Full Decompile** ของ APK ฐาน (`launcher`) ด้วย Apktool — แก้ไขแล้ว Build ต่อได้เลย",
            "โปรเจกต์นี้เป็น **reconstructed source workspace** จาก APK: ใช้ Full Apktool decode เป็นฐานที่แก้ไขและ Build ต่อได้ พร้อม Java ที่ JADX สร้างเพื่ออ่านประกอบ ไม่ใช่ source ต้นฉบับ"
        )
        content = content.replace(
            "| `analysis/` | ดัชนี Java source และข้อจำกัดการกู้คืนเท่านั้น; รายงานดิบอยู่ใน artifact แยก",
            "| `analysis/` | ดัชนี Java source และข้อจำกัดการกู้คืนเท่านั้น; รายงานดิบอยู่ใน artifact แยก"
        )
        readme.write_text(content, encoding="utf-8")

    manifest = {
        "package_type": "clean-source-workspace",
        "apktool_project": "work/",
        "jadx_java_files": java_count,
        "jadx_resource_duplicates_removed": True,
        "raw_analysis_reports": "separate AnalysisReport artifact",
        "source_authenticity": "Smali is decoded from DEX; Java is reconstructed by JADX; native source is not recovered unless separately present."
    }
    (output / "CLEAN-SOURCE-MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if not list((output / "work").glob("*/apktool.yml")):
        raise SystemExit("Clean source validation failed: no apktool.yml under work/")
    return manifest

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    print(json.dumps(package(Path(args.project), Path(args.out)), indent=2))
