#!/usr/bin/env python3
"""Inventory ELF shared libraries in an Apktool project using GNU binutils.

Produces evidence only: headers, dependencies, exported/imported symbols, JNI exports,
strings and hashes. It does not decompile native machine code into original C/C++.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

def run(args):
    try:
        p = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)

def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def inspect(path, root):
    rel = path.relative_to(root).as_posix()
    result = {"path": rel, "size": path.stat().st_size, "sha256": digest(path)}
    rc, out, err = run(["readelf", "-h", "-d", "-W", str(path)])
    result["readelf_exit"] = rc
    result["elf"] = out[:30000]
    if err:
        result["readelf_error"] = err[:2000]
    rc, out, err = run(["nm", "-D", "--defined-only", str(path)])
    result["exported_symbols"] = out.splitlines()[:5000]
    result["nm_defined_exit"] = rc
    rc, out, err = run(["nm", "-D", "--undefined-only", str(path)])
    result["imported_symbols"] = out.splitlines()[:5000]
    result["nm_undefined_exit"] = rc
    result["jni_exports"] = [line for line in result["exported_symbols"] if re.search(r"Java_|JNI_OnLoad", line)]
    rc, out, err = run(["strings", "-a", "-n", "5", str(path)])
    vals = out.splitlines()
    result["strings_count"] = len(vals)
    # Main GTA engine companion libraries contain >16k strings. The old 3k
    # ceiling silently omitted most candidate endpoint/configuration literals.
    # Keep a generous hard cap to bound artifact growth while capturing all
    # strings observed in the current e161/e173 companion libraries.
    max_strings = 25000
    result["strings"] = vals[:max_strings]
    result["strings_truncated"] = len(vals) > max_strings
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="Apktool project root")
    ap.add_argument("--out", required=True, help="Output directory")
    a = ap.parse_args()
    root = Path(a.project).resolve()
    libdir = root / "lib"
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    paths = sorted(p for p in libdir.rglob("*") if p.is_file() and p.suffix == ".so") if libdir.is_dir() else []
    tools = {name: shutil.which(name) for name in ("readelf", "nm", "strings")}
    records = [inspect(p, root) for p in paths] if all(tools.values()) else []
    # Keep per-library plain-text copies so archive search tools can inspect
    # large inventories without skipping a multi-megabyte JSON document.
    strings_dir = outdir / "strings"
    strings_dir.mkdir(parents=True, exist_ok=True)
    for item in records:
        safe_name = item["path"].replace("/", "__")
        chunk_size = 4000
        values = item["strings"]
        for chunk_index in range(0, len(values), chunk_size):
            chunk = values[chunk_index:chunk_index + chunk_size]
            chunk_name = f"{safe_name}.part{chunk_index // chunk_size + 1:02d}.txt"
            (strings_dir / chunk_name).write_text("\n".join(chunk) + "\n", encoding="utf-8")
    report = {
        "schema": 1, "mode": "static-elf-inventory",
        "library_count": len(paths), "tools": tools, "libraries": records,
        "limitations": [
            "ELF metadata and symbols are evidence, not recovered C/C++ source.",
            "Stripped binaries may expose few or no useful symbols.",
            "Dynamic loading and runtime behavior are not observed.",
            "Disassembly/decompilation requires a dedicated native reverse-engineering tool."
        ],
    }
    (outdir / "native-elf-analysis.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Native ELF analysis", "", f"- Shared libraries: {len(paths)}", ""]
    for item in records:
        lines += [f"## {item['path']}", f"- Size: {item['size']} bytes", f"- SHA-256: `{item['sha256']}`",
                  f"- JNI exports: {len(item['jni_exports'])}", f"- Dynamic exports: {len(item['exported_symbols'])}",
                  f"- Dynamic imports: {len(item['imported_symbols'])}", f"- Strings captured: {min(item['strings_count'], 25000)} / {item['strings_count']}", ""]
    lines += ["## Limitations", *[f"- {x}" for x in report["limitations"]], ""]
    (outdir / "NATIVE-ELF-ANALYSIS.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"library_count": len(paths), "tools": tools, "output": str(outdir)}, indent=2))
    if paths and not all(tools.values()):
        raise SystemExit("GNU binutils (readelf, nm, strings) are required")
if __name__ == "__main__":
    main()
