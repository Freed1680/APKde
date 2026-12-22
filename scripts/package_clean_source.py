#!/usr/bin/env python3
"""Create a buildable, source-focused workspace from a full Apktool project."""
import argparse
import csv
import json
import re
import shutil
from pathlib import Path


def copy_native_reconstruction(project: Path, output: Path):
    source = project / "analysis" / "ghidra"
    destination = output / "native-reconstruction"
    destination.mkdir(parents=True, exist_ok=True)
    copied_c = 0
    copied_indexes = 0
    symbol_only = []
    summaries = []

    # Copy all Ghidra indexes and pseudocode that are present in this ModifiedProject.
    if source.is_dir():
        for index in sorted(source.rglob("function-index.tsv")):
            relative = index.relative_to(source)
            target_index = destination / relative
            target_index.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(index, target_index)
            copied_indexes += 1

            with index.open(encoding="utf-8", errors="replace", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            has_file_backed_code = any(
                int(row.get("body_addresses") or row.get("body_bytes") or 0) > 1 for row in rows
            )
            pseudocode = index.with_name("functions-and-pseudocode.c")
            if pseudocode.is_file() and has_file_backed_code:
                shutil.copy2(pseudocode, target_index.with_name(pseudocode.name))
                copied_c += 1
            elif pseudocode.is_file():
                symbol_only.append(index.parent.name)

            summaries.append({
                "program": index.parent.name,
                "functions_seen": len(rows),
                "decompiled": sum(row.get("decompile_status") == "ok" for row in rows),
                "failed": sum(row.get("decompile_status") == "failed" for row in rows),
                "no_instruction_body": sum(row.get("decompile_status") == "no_instruction_body" for row in rows),
                "deferred": sum(str(row.get("decompile_status", "")).startswith("deferred_") for row in rows),
                "pseudocode_bytes": pseudocode.stat().st_size if pseudocode.is_file() else 0,
            })

    native_report = project / "analysis" / "native" / "NATIVE-ELF-ANALYSIS.md"
    if native_report.is_file():
        shutil.copy2(native_report, destination / native_report.name)
    payload_report = source / "engine-payload-build-ids.tsv"
    if payload_report.is_file():
        shutil.copy2(payload_report, destination / payload_report.name)

    # Always include the independently authored native workspace, even when this
    # ModifiedProject has no Ghidra output. This keeps declarations, source,
    # build configuration and tests in the clean workspace without pretending
    # that missing Ghidra pseudocode was recovered.
    repo_native = Path(__file__).resolve().parents[1] / "native-reconstruction"
    for doc_name in (
        "README.md",
        "RECOVERY-STATUS.md",
        "ENGINE-ENTRYPOINTS.md",
        "engine-jni-map.tsv",
        "CMakeLists.txt",
    ):
        doc_path = repo_native / doc_name
        if doc_path.is_file():
            shutil.copy2(doc_path, destination / doc_name)
    for folder in ("include", "reconstructed", "tests"):
        source_folder = repo_native / folder
        if source_folder.is_dir():
            for item in source_folder.rglob("*"):
                if item.is_file():
                    target = destination / folder / item.relative_to(source_folder)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)

    if copied_indexes:
        lines = [
            "# Ghidra native export",
            "",
            "The files in this section are static decompiler output from the ELF payloads. "
            "They are not original C/C++ source and may contain incomplete or incorrect decompilation.",
            "",
            "Ghidra targets are the native shared libraries and any bundled engine ELF payloads "
            "that were present in this APK. Read each index path as its actual source path.",
            "",
            "When an e161.bin/e173.bin payload and its named companion are both present, "
            "engine-payload-build-ids.tsv records whether their GNU Build IDs match. A missing "
            "payload or a mismatch means version-specific addresses and offsets must not be transferred.",
            "",
            "The exporter indexes discovered functions and resumes later passes from cached Ghidra "
            "projects. Rows marked deferred remain indexed but do not contain pseudocode. Full raw "
            "Ghidra logs remain in the separate AnalysisReport artifact.",
            "",
            "## Export summary",
            "",
            "| ELF | Seen | Decompiled | Failed | No-body | Deferred | Pseudocode bytes |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for item in sorted(summaries, key=lambda x: x["program"]):
            lines.append(
                f"| {item['program']} | {item['functions_seen']} | {item['decompiled']} | "
                f"{item['failed']} | {item['no_instruction_body']} | {item['deferred']} | "
                f"{item['pseudocode_bytes']:,} |"
            )
        if symbol_only:
            lines.extend([
                "",
                "## Symbol-index only",
                "",
                "These binaries have function indexes but no useful file-backed pseudocode:",
                "",
            ])
            lines.extend(f"- {name}" for name in sorted(symbol_only))
        (destination / "GHIDRA-EXPORT-README.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

    return copied_c, copied_indexes, symbol_only, summaries


def copy_jni_binding_report(project: Path, destination: Path):
    """Copy a compact, evidence-preserving JNI map into the clean source workspace."""
    source = project / "analysis" / "apkanalyzer" / "native-report.json"
    if not source.is_file():
        return 0, 0
    try:
        report = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0, 0
    base = report.get("base") or {}
    libraries = base.get("target") or []
    bindings = []
    registrations = []
    for library in libraries:
        name = library.get("entry", "unknown")
        abi = library.get("abi_dir", "unknown")
        for item in library.get("native_methods") or []:
            bindings.append({
                "library": name, "abi": abi, "how": item.get("how"),
                "class": item.get("class"), "method": item.get("method"),
                "signature": item.get("signature"), "symbol": item.get("symbol"),
                "address": item.get("address"), "confidence": item.get("confidence"),
                "class_candidates": item.get("class_candidates", []),
            })
        for item in library.get("registered_methods") or []:
            registrations.append({
                "library": name, "abi": abi, "native_method": item.get("native_method"),
                "signature": item.get("signature"), "class": item.get("class"),
                "class_candidates": item.get("class_candidates", []),
                "function_symbol": item.get("function_symbol"),
                "function_address": item.get("function_address"),
                "confidence": item.get("confidence"), "evidence": item.get("evidence", []),
            })
    document = {
        "schema": 1,
        "analysis_mode": "all-libraries" if report.get("target_library") == "all" else "selected-library",
        "target_library": report.get("target_library"),
        "libraries_analyzed": [
            {"entry": lib.get("entry"), "abi": lib.get("abi_dir"),
             "jni_export_count": len(lib.get("jni_exports") or []),
             "registered_method_count": len(lib.get("registered_methods") or [])}
            for lib in libraries
        ],
        "bindings": bindings,
        "registrations": registrations,
        "limitations": report.get("limitations", []),
        "authenticity": "Static symbol/table evidence only; confidence labels are preserved and no unknown class is invented.",
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "JNI-BINDINGS.json").write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    lines = [
        "# JNI binding reconstruction",
        "",
        "This is an evidence map derived from DEX declarations, ELF exports and recovered JNINativeMethod tables. "
        "It is not proof that a library is loaded or a native method is invoked at runtime.",
        "",
        f"- Mode: {document['analysis_mode']}",
        f"- Libraries analyzed: {len(libraries)}",
        f"- Binding records: {len(bindings)}",
        f"- RegisterNatives table records: {len(registrations)}",
        "",
        "| Library | ABI | Java class | Method | JNI signature | Confidence | Evidence type |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in bindings:
        vals = [item.get("library"), item.get("abi"), item.get("class") or "unknown",
                item.get("method") or "unknown", item.get("signature") or "unknown",
                item.get("confidence") or "unknown", item.get("how") or "unknown"]
        lines.append("| " + " | ".join(str(v).replace("|", "\\|").replace("\n", " ") for v in vals) + " |")
    if registrations:
        lines.extend(["", "## RegisterNatives evidence", ""])
        for item in registrations:
            lines.append(
                f"- {item.get('library')} {item.get('native_method')}{item.get('signature')} "
                f"-> {item.get('class') or 'unknown'} ({item.get('confidence') or 'unknown'})"
            )
            for evidence in item.get("evidence") or []:
                lines.append(f"  - {evidence}")
    if report.get("limitations"):
        lines.extend(["", "## Limitations", ""])
        lines.extend(f"- {value}" for value in report["limitations"])
    (destination / "JNI-BINDINGS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(bindings), len(libraries)


def package(project: Path, output: Path, require_native: bool = False):
    project, output = project.resolve(), output.resolve()
    if not (project / "work").is_dir() or not (project / ".github/workflows/build.yml").is_file():
        raise SystemExit("ModifiedProject is incomplete: work/ or build workflow missing")
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(project, output)

    native_c, native_indexes, symbol_only, native_summaries = copy_native_reconstruction(project, output)
    jni_binding_count, jni_library_count = copy_jni_binding_report(project, output / "native-reconstruction")
    if require_native:
        apktool_roots = sorted((project / "work").glob("*/apktool.yml"))
        if len(apktool_roots) != 1:
            raise SystemExit(
                f"Expected exactly one Apktool source root for native validation; found {len(apktool_roots)}"
            )
        source_name = apktool_roots[0].parent.name
        ghidra_root = project / "analysis" / "ghidra" / source_name / "assets" / "engine"
        for payload in ("e161.bin", "e173.bin"):
            root = ghidra_root / payload
            if not (root / "ghidra.exit").is_file() or (root / "ghidra.exit").read_text().strip() != "0":
                raise SystemExit(
                    f"Required Ghidra run failed for {payload} under source project {source_name}"
                )
            index = root / "function-index.tsv"
            source = root / "functions-and-pseudocode.c"
            if not index.is_file() or not source.is_file() or source.stat().st_size < 1000:
                raise SystemExit(f"Required Ghidra pseudocode missing for {payload}")
            with index.open(encoding="utf-8", errors="replace", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            meaningful = sum(int(row.get("body_addresses") or 0) > 1 for row in rows)
            decompiled = sum(
                int(row.get("body_addresses") or 0) > 1 and row.get("decompile_status") == "ok"
                for row in rows
            )
            if meaningful < 100 or decompiled < 100:
                raise SystemExit(
                    f"Insufficient native recovery for {payload}: "
                    f"{meaningful} code-bearing functions, {decompiled} decompiled"
                )

    # Keep only source navigation and explicit recovery limitations in analysis/.
    analysis = output / "analysis"
    if analysis.exists():
        for child in list(analysis.iterdir()):
            if child.name not in {"source-index", "REA-LIMITATIONS.md"}:
                shutil.rmtree(child) if child.is_dir() else child.unlink()

    # JADX's copied manifest/resources/assets/libs duplicate the authoritative Apktool tree.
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
        content = content.replace("# ModifiedProject: launcher", "# launcher-source-reconstruction")
        content = content.replace(
            "โปรเจกต์นี้สร้างอัตโนมัติจากการ **Full Decompile** ของ APK ฐาน (`launcher`) ด้วย Apktool — แก้ไขแล้ว Build ต่อได้เลย",
            "โปรเจกต์นี้เป็น **reconstructed source workspace** จาก APK: ใช้ Full Apktool decode เป็นฐานที่แก้ไขและ Build ต่อได้ พร้อม Java/JNI/native pseudocode ที่สร้างกลับเพื่ออ่านประกอบ ไม่ใช่ source ต้นฉบับ"
        )
        content = content.replace(
            "| `analysis/` | รายงานวิเคราะห์ทั้งหมด (`summary.md` อ่านก่อน) |",
            "| `analysis/` | ดัชนี Java source และข้อจำกัดการกู้คืนเท่านั้น; รายงานดิบอยู่ใน AnalysisReport แยก |"
        )
        content = content.replace(
            "| `keep/` | Keep list",
            "| `java-source/` | Java ที่ JADX สร้างกลับจาก DEX เพื่ออ่านประกอบ ไม่ใช่ original source |\n| `native-reconstruction/` | C++/JNI workspace, CMake, tests และ Ghidra pseudocode/indexes พร้อม provenance; ไม่ใช่ source ต้นฉบับ |\n| `keep/` | Keep list"
        )
        readme.write_text(content, encoding="utf-8")

    manifest = {
        "package_type": "clean-source-workspace",
        "apktool_project": "work/",
        "jadx_java_files": java_count,
        "jadx_resource_duplicates_removed": True,
        "native_pseudocode_files": native_c,
        "native_function_indexes": native_indexes,
        "native_symbol_only_indexes": symbol_only,
        "independently_reconstructed_sources": sorted(
            "native-reconstruction/" + str(path.relative_to(output / "native-reconstruction"))
            for path in (output / "native-reconstruction" / "reconstructed").rglob("*")
            if path.is_file() and path.suffix in {".cpp", ".hpp", ".h"}
        ),
        "native_reconstruction_build_files": [
            path for path in (
                "native-reconstruction/CMakeLists.txt",
                "native-reconstruction/include/gtav_jni_contract.hpp",
                "native-reconstruction/README.md",
            ) if (output / path).is_file()
        ],
        "native_reconstruction_tests": sorted(
            "native-reconstruction/tests/" + path.name
            for path in (output / "native-reconstruction" / "tests").glob("*") if path.is_file()
        ),
        "native_recovery_status": "native-reconstruction/RECOVERY-STATUS.md",
        "engine_entrypoint_map": "native-reconstruction/engine-jni-map.tsv",
        "native_export_summaries": native_summaries,
        "jni_binding_records": jni_binding_count,
        "jni_libraries_analyzed": jni_library_count,
        "raw_analysis_reports": "separate AnalysisReport artifact",
        "source_authenticity": "Smali is decoded from DEX; Java is reconstructed by JADX; Ghidra pseudocode and independently authored C++ modules are reconstructed artifacts. None is claimed as original source."
    }
    (output / "CLEAN-SOURCE-MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    if not list((output / "work").glob("*/apktool.yml")):
        raise SystemExit("Clean source validation failed: no apktool.yml under work/")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--require-native", action="store_true")
    args = parser.parse_args()
    print(json.dumps(package(Path(args.project), Path(args.out), args.require_native), indent=2))