"""Evidence-based single-APK analysis, without fabricating a compare input."""
import os
from . import __version__, axml, dexdiff, keep, menu, util
from .analyze import Run, _layouts, _native
from .package import open_package


def run_single_analysis(base, out, lib_name="hela.so", custom_keep=None, custom_keep_files=(),
                       dep_depth=2, min_conf="Medium", max_classes=3000, native_budget=120):
    """Static single-APK inventory: no fake self-comparison and no target execution."""
    run = Run(out)
    os.makedirs(out, exist_ok=True)
    util.setup_logging(logfile=os.path.join(out, "analyzer.log"))
    package = open_package(base)
    index = {
        "tool": "apkanalyzer", "version": __version__, "mode": "single",
        "base": base, "other": None, "lib": lib_name,
        "inputs": {"base": {"kind": package.kind, "entries": len(package.names()),
                            "dex": package.dex_names(), "issues": package.issues}},
    }
    if package.kind in ("apk", "zip", "dex"):
        index["inputs"]["base"]["sha256"] = util.sha256_file(base)

    manifest = None
    with run.stage("manifest inspection"):
        if package.has("AndroidManifest.xml"):
            try:
                manifest = axml.parse_manifest(package.read("AndroidManifest.xml"))
            except (axml.AxmlError, ValueError, KeyError, IndexError) as exc:
                package.issue("error", "bad-manifest", "AndroidManifest.xml could not be parsed: %s" % exc)
        run.write("manifests.json", {"base": manifest} if manifest else {})
        index["manifest"] = {
            "package": (manifest or {}).get("package"),
            "permissions": (manifest or {}).get("uses_permissions", []),
            "components": sum(len(v) for v in ((manifest or {}).get("components") or {}).values()),
        }

    loaded = []
    classes = []
    with run.stage("DEX inventory"):
        loaded = dexdiff.load_all_dex(package)
        classes = [c for item in loaded for c in item.classes]
        dex_inventory = {
            "apk": os.path.basename(base),
            "files": [{
                "name": item.name, "size": item.size, "sha256": item.sha,
                "class_count": len(item.classes), "method_count": item.dex.counts["methods"] if item.dex else None,
                "dex_version": item.dex.header["version"] if item.dex else None,
                "error": item.error,
            } for item in loaded],
            "class_count": len({c.name for c in classes}),
            "method_count": sum(len(c.methods) for c in classes),
            "limitations": ["DEX metadata is statically parsed; dynamic loading and runtime-generated code are not covered."],
        }
        run.write("dex-inventory.json", dex_inventory)
        index["dex"] = {k: dex_inventory[k] for k in ("class_count", "method_count")}
        index["dex"]["files"] = len(loaded)

    layouts, resource_hints = {}, {}
    with run.stage("layouts and resources"):
        layouts, resource_hints = _layouts(package)
        run.write("resource-hints.json", resource_hints)

    native = {"target": [], "inventory": []}
    with run.stage("native libraries and JNI"):
        native = _native(package, classes, lib_name, native_budget)
        native_report = {
            "target_library": lib_name,
            "target_found": bool(native["target"]),
            "available_libraries": sorted(r["entry"] for r in native["inventory"]),
            "base": native,
            "limitations": [
                "Static analysis only; dynamically loaded or generated native code may not be present.",
                "JNI symbol evidence does not prove runtime reachability or behavior.",
            ],
        }
        run.write("native-report.json", native_report)
        index["native"] = {
            "target_found": bool(native["target"]),
            "libraries": len(native["inventory"]),
            "jni_methods": sum(len(r.get("native_methods", [])) for r in native["target"]),
            "abis": sorted({r.get("abi_dir") for r in native["target"]}),
        }

    candidates = {"candidates": [], "unresolved_native": []}
    with run.stage("menu candidate discovery"):
        candidates = menu.discover(
            [{"label": "base", "classes": classes, "manifest": manifest,
              "layouts": layouts, "native": native["target"]}],
            lib_basename=lib_name, dex_diff=None,
        )
        document = {
            "schema": 1, "generated_by": "apkanalyzer " + __version__,
            "base": os.path.basename(base), "other": None, "library": lib_name,
            "mode": "single",
            "disclaimer": "Candidates are evidence-ranked investigation leads, not proof of a feature or runtime behavior.",
            "resource_hints": {"base": resource_hints},
        }
        document.update(candidates)
        run.write("menu-candidates.json", document)
        index["menu_candidates"] = {
            "total": candidates["candidates_total"],
            "high": sum(c["confidence"] == "High" for c in candidates["candidates"]),
            "medium": sum(c["confidence"] == "Medium" for c in candidates["candidates"]),
        }

    with run.stage("keep lists"):
        class_map = {}
        for item in classes:
            class_map.setdefault(item.name, item)
        user = keep.parse_user_entries(custom_keep or "")
        for filename in custom_keep_files:
            user += keep.parse_user_entries(util.read_list_file(filename))
        jni_classes = {
            method.get("class")
            for report in native["target"]
            for method in report.get("native_methods", [])
            if method.get("class")
        }
        packages = [(manifest or {}).get("package")]
        app_classes = [((manifest or {}).get("application") or {}).get("name")]
        result = keep.generate(
            class_map, candidates["candidates"], jni_classes, packages, app_classes, user,
            dep_depth=dep_depth, min_conf=min_conf, max_classes=max_classes,
        )
        jni_lines = sorted({
            "%s\t%s\t%s\t%s\t%s\t%s [%s]" % (
                method.get("symbol") or "-", method.get("class") or "?",
                method.get("method") or "?", method.get("signature") or "?",
                method.get("confidence"), report["name"], report.get("abi"),
            )
            for report in native["target"] for method in report.get("native_methods", [])
        })
        keep.write_outputs(result, out, jni_lines)
        run.files += ["keep-packages.txt", "keep-classes.txt", "jni-symbols.txt", "keep-report.json"]
        index["keep"] = {
            "packages": len(result["packages"]), "classes": len(result["classes"]),
            "user_entries": len(user), "unmatched_user_entries": len(result["unmatched_user_entries"]),
            "dependency_truncated": result["dependency_truncated"],
        }

    package.close()
    index["stage_seconds"] = run.stage_times
    index["errors"] = [{"stage": e["stage"], "error": e["error"]} for e in run.errors]
    if run.errors:
        with open(os.path.join(out, "errors.log"), "w", encoding="utf-8") as handle:
            for error in run.errors:
                handle.write(error["error"] + "\\n" + error["traceback"] + "\\n\\n")
        run.files.append("errors.log")
    summary = [
        "# สรุปผลวิเคราะห์ APK เดี่ยว (Single APK Analysis)", "",
        "- APK: `%s`" % os.path.basename(base),
        "- SHA-256: `%s`" % index["inputs"]["base"].get("sha256", "ไม่พร้อมใช้งาน"),
        "- DEX: %d ไฟล์ · %d classes · %d methods" % (
            index.get("dex", {}).get("files", 0), index.get("dex", {}).get("class_count", 0),
            index.get("dex", {}).get("method_count", 0)),
        "- Native libraries: %d · target `%s`: %s" % (
            index.get("native", {}).get("libraries", 0), lib_name,
            "พบ" if index.get("native", {}).get("target_found") else "ไม่พบ"),
        "- Menu candidates: %d (High %d / Medium %d)" % (
            index.get("menu_candidates", {}).get("total", 0),
            index.get("menu_candidates", {}).get("high", 0),
            index.get("menu_candidates", {}).get("medium", 0)),
        "- Keep list: %d classes · %d packages" % (
            index.get("keep", {}).get("classes", 0), index.get("keep", {}).get("packages", 0)),
        "", "> เป็นการวิเคราะห์แบบ static เท่านั้น ไม่ได้รัน APK, ยืนยันลายเซ็น หรือพิสูจน์พฤติกรรมขณะทำงาน.", "",
    ]
    if index["errors"]:
        summary += ["## ขั้นตอนที่มีข้อผิดพลาด", ""] + ["- %s" % e["error"] for e in index["errors"]] + [""]
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(summary) + "\n")
    index["files"] = sorted(set(run.files + ["summary.md", "analysis.json"]))
    util.write_json(os.path.join(out, "analysis.json"), index)
    return index
