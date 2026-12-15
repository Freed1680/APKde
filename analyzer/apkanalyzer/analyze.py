"""Runs the whole analysis for a base APK and a compare APK and writes the reports.

Every stage is isolated: if one stage fails the error is written to errors.log / analysis.json and the remaining
stages still run.  Only unusable inputs (missing, not a ZIP/DEX) abort the run."""
import os
import re
import shutil
import subprocess
import tempfile
import time
import traceback

from . import __version__, apkdiff, axml, dexdiff, jni, keep, menu, smalidiff, util
from .package import PackageError, open_package
from .util import log

HINT_RES = re.compile(r"menu|hack|cheat|overlay|float|mod[_ ]?menu|settings|dialog", re.I)


class Run:
    def __init__(self, out):
        self.out = out
        self.errors = []
        self.stage_times = {}
        self.files = []

    def stage(self, name):
        run = self

        class _S:
            def __enter__(s):
                s.t = time.monotonic()
                log.info("== stage: %s", name)
                return s

            def __exit__(s, et, ev, tb):
                run.stage_times[name] = round(time.monotonic() - s.t, 2)
                if ev is not None:
                    msg = "stage '%s' failed: %s: %s" % (name, et.__name__, ev)
                    log.error(msg)
                    run.errors.append({"stage": name, "error": msg, "traceback": "".join(traceback.format_exception(et, ev, tb))[-4000:]})
                    return True       # swallow: later stages still run
                return False
        return _S()

    def write(self, name, obj):
        util.write_json(os.path.join(self.out, name), obj)
        self.files.append(name)


def _layouts(pkg, limit=3000):
    """custom view class -> [layout file], plus layout/strings hints."""
    custom, texts, hint_layouts = {}, set(), []
    names = [n for n in pkg.names() if re.match(r"res/layout[^/]*/[^/]+\.xml$", n)][:limit]
    for n in names:
        data = pkg.read(n)
        if data is None:
            continue
        if HINT_RES.search(n.rsplit("/", 1)[-1]):
            hint_layouts.append(n)
        try:
            s = axml.layout_summary(axml.parse_xml(data))
        except axml.AxmlError:
            continue
        for cv in s["custom_views"]:
            custom.setdefault(cv, []).append(n)
        texts.update(s["texts"])
    strings = []
    if pkg.has("resources.arsc"):
        data = pkg.read("resources.arsc")
        if data:
            strings = [s for s in menu.arsc_strings(data) if HINT_RES.search(s) and len(s) < 100][:100]
    return custom, {"layouts_parsed": len(names), "layouts_with_hint_names": hint_layouts[:50],
                    "layout_texts_with_hints": sorted(t for t in texts if HINT_RES.search(t))[:50],
                    "string_resources_with_hints": strings}


def _native(pkg, classes, lib_name, deep_budget):
    """Deep-scan the selected library, or every library when lib_name is "all"; inventory the rest shallowly."""
    idx = jni.DexNativeIndex(classes)
    libs = pkg.lib_names()
    target, inventory = [], []
    for n in libs:
        base = n.rsplit("/", 1)[-1]
        abi_dir = n.split("/")[1]
        is_target = lib_name == "all" or base == lib_name
        size = pkg.size(n) or 0
        rec = {"entry": n, "abi_dir": abi_dir, "size": size, "sha256": pkg.sha256(n)}
        if is_target or size <= 64 * 1024 * 1024:
            data = pkg.read(n)
            if data is None:
                rec["error"] = "unreadable"
            else:
                rep = jni.analyze_library(data, base, idx, budget_seconds=deep_budget, deep=is_target)
                rep["entry"], rep["abi_dir"], rep["sha256"] = n, abi_dir, rec["sha256"]
                if is_target:
                    rep["tool_crosscheck"] = _crosscheck(data, rep)
                    target.append(rep)
                rec.update({"abi": rep.get("abi"), "jni_exports": len(rep.get("jni_exports", [])),
                            "has_jni_onload": rep.get("jni_onload", {}).get("present"), "stripped": rep.get("stripped"),
                            "error": rep.get("error")})
        else:
            rec["note"] = "larger than 64 MB: inventory only"
        inventory.append(rec)
    return {"target": target, "inventory": inventory}


def _crosscheck(data, rep):
    """Compare our exported-function count with readelf's, when readelf exists (independent tool)."""
    exe = shutil.which("readelf")
    if not exe or not rep.get("supported"):
        return {"available": False}
    with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        r = subprocess.run([exe, "--dyn-syms", "-W", path], capture_output=True, text=True, timeout=60)
        defined = 0
        java = 0
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 8 and parts[0].rstrip(":").isdigit() and parts[6] != "UND":
                defined += 1
                if parts[7].startswith("Java_"):
                    java += 1
        ours = rep["exports"]["count"]
        ours_java = len([j for j in rep.get("jni_exports", []) if j["table"] == "dynsym"])
        return {"available": True, "tool": "readelf --dyn-syms", "readelf_defined_symbols": defined, "analyzer_defined_symbols": ours,
                "readelf_java_symbols": java, "analyzer_java_symbols": ours_java, "match": defined == ours and java == ours_java}
    except (subprocess.SubprocessError, OSError) as e:
        return {"available": True, "error": str(e)}
    finally:
        os.unlink(path)


def _native_diff(ra, rb):
    out = []
    by_a = {r["abi_dir"]: r for r in ra}
    by_b = {r["abi_dir"]: r for r in rb}
    for abi in sorted(set(by_a) | set(by_b)):
        a, b = by_a.get(abi), by_b.get(abi)
        rec = {"abi_dir": abi}
        if not a or not b:
            rec["status"] = "only in " + ("compare APK" if b else "base APK")
            out.append(rec)
            continue
        rec["status"] = "same" if a["sha256"] == b["sha256"] else "changed"
        if rec["status"] == "changed":
            ea = {s["name"] for s in a.get("exports", {}).get("functions", [])}
            eb = {s["name"] for s in b.get("exports", {}).get("functions", [])}
            ja = {j["symbol"] for j in a.get("jni_exports", [])}
            jb = {j["symbol"] for j in b.get("jni_exports", [])}
            ma = {(m["native_method"], m["signature"]) for m in a.get("registered_methods", [])}
            mb = {(m["native_method"], m["signature"]) for m in b.get("registered_methods", [])}
            ia, ib = set(a.get("imports", {}).get("names", [])), set(b.get("imports", {}).get("names", []))
            rec.update({"size_a": a["size"], "size_b": b["size"],
                        "exports_added": sorted(eb - ea), "exports_removed": sorted(ea - eb),
                        "jni_symbols_added": sorted(jb - ja), "jni_symbols_removed": sorted(ja - jb),
                        "registered_natives_added": sorted(map(list, mb - ma)), "registered_natives_removed": sorted(map(list, ma - mb)),
                        "imports_added": sorted(ib - ia), "imports_removed": sorted(ia - ib),
                        "note": "a changed library hash with no symbol/JNI difference means the machine code or data changed; "
                                "that is not visible at symbol level"})
        out.append(rec)
    return out


def run_analysis(base, other, out, lib_name="hela.so", custom_keep=None, custom_keep_files=(), smali_base=None,
                 smali_other=None, dep_depth=2, min_conf="Medium", max_classes=3000, native_budget=120):
    run = Run(out)
    os.makedirs(out, exist_ok=True)
    util.setup_logging(logfile=os.path.join(out, "analyzer.log"))
    pa = open_package(base)
    pb = open_package(other)
    if os.path.abspath(base) == os.path.abspath(other) or (pa.kind != "dir" and pb.kind != "dir" and util.sha256_file(base) == util.sha256_file(other)):
        pa.issue("warning", "identical-inputs", "both inputs are byte-identical: every comparison will report no difference")
    index = {"tool": "apkanalyzer", "version": __version__, "base": base, "other": other, "lib": lib_name,
             "inputs": {"base": {"kind": pa.kind, "entries": len(pa.names()), "dex": pa.dex_names(), "issues": pa.issues},
                        "other": {"kind": pb.kind, "entries": len(pb.names()), "dex": pb.dex_names(), "issues": pb.issues}}}
    for tag, p, path in (("base", pa, base), ("other", pb, other)):
        if p.kind in ("apk", "zip", "dex"):
            index["inputs"][tag]["sha256"] = util.sha256_file(path)
    # ---------------------------------------------------------------- 1 structure
    with run.stage("structure comparison"):
        sd = apkdiff.compare_structure(pa, pb)
        run.write("structure-diff.json", sd)
        index["structure"] = sd["summary"]
    # ---------------------------------------------------------------- 2 manifest
    man = {}
    with run.stage("manifest"):
        for tag, p in (("base", pa), ("other", pb)):
            if p.has("AndroidManifest.xml"):
                try:
                    man[tag] = axml.parse_manifest(p.read("AndroidManifest.xml"))
                except (axml.AxmlError, ValueError, KeyError, IndexError) as e:
                    p.issue("error", "bad-manifest", "AndroidManifest.xml could not be parsed: %s" % e)
        run.write("manifests.json", man)
        if "base" in man and "other" in man:
            run.write("manifest-diff.json", axml.diff_manifest(man["base"], man["other"]))
    # ---------------------------------------------------------------- 3 DEX
    la = lb = []
    dd = None
    with run.stage("DEX comparison"):
        la, lb = dexdiff.load_all_dex(pa), dexdiff.load_all_dex(pb)
        dd = dexdiff.compare_dex(pa, pb, la, lb)
        run.write("dex-diff.json", dd)
        index["dex"] = {"files_added": dd["structural"]["dex_added"], "files_removed": dd["structural"]["dex_removed"],
                        "files_changed": dd["structural"]["dex_changed"], "classes_added": dd["class"]["added"]["count"],
                        "classes_removed": dd["class"]["removed"]["count"], "classes_changed": dd["class"]["changed"]["count"],
                        "methods_added": dd["method"]["added_total"], "methods_removed": dd["method"]["removed_total"],
                        "methods_changed": dd["method"]["changed_total"],
                        "raw_hash_differs_but_classes_identical": dd["raw_hash_differs_but_classes_identical"]}
    cls_a = [c for ld in la for c in ld.classes]
    cls_b = [c for ld in lb for c in ld.classes]
    # ---------------------------------------------------------------- 4 layouts / resources
    lay_a, lay_b, res_hints = {}, {}, {}
    with run.stage("layouts and resources"):
        lay_a, ha = _layouts(pa)
        lay_b, hb = _layouts(pb)
        res_hints = {"base": ha, "other": hb}
    # ---------------------------------------------------------------- 5 native
    nat = {"base": {"target": [], "inventory": []}, "other": {"target": [], "inventory": []}}
    with run.stage("native libraries and JNI"):
        nat["base"] = _native(pa, cls_a, lib_name, native_budget)
        nat["other"] = _native(pb, cls_b, lib_name, native_budget)
        found = bool(nat["base"]["target"] or nat["other"]["target"])
        report = {"target_library": lib_name, "target_found": found,
                  "available_libraries": {"base": sorted({r["entry"] for r in nat["base"]["inventory"]}),
                                          "other": sorted({r["entry"] for r in nat["other"]["inventory"]})},
                  "base": nat["base"], "other": nat["other"], "diff": _native_diff(nat["base"]["target"], nat["other"]["target"]),
                  "confidence_levels": {"Confirmed": "exported Java_* symbol, or RegisterNatives table entry proven by cross-reference + unique DEX match",
                                        "Strong Evidence": "complete JNINativeMethod entry plus a RegisterNatives call in JNI_OnLoad / unique DEX match, no cross-reference proof",
                                        "Candidate": "partial evidence", "Unknown": "dynamic registration suspected, nothing recoverable"},
                  "limitations": ["static analysis only: methods registered from code that is encrypted, generated at runtime or "
                                  "hidden behind indirect calls cannot be resolved here",
                                  "Ghidra is not part of this pipeline; ELF/JNI analysis is done by apkanalyzer (cross-checked with readelf when present)"]}
        if not found:
            report["warning"] = "library %s was not found in either input" % lib_name
        run.write("native-report.json", report)
        index["native"] = {"target_found": found, "abis": sorted({r["abi_dir"] for t in ("base", "other") for r in nat[t]["target"]})}
    # ---------------------------------------------------------------- 6 menu candidates
    cand = {"candidates": [], "unresolved_native": []}
    with run.stage("menu candidate discovery"):
        cand = menu.discover(
            [{"label": "base", "classes": cls_a, "manifest": man.get("base"), "layouts": lay_a, "native": nat["base"]["target"]},
             {"label": "other", "classes": cls_b, "manifest": man.get("other"), "layouts": lay_b, "native": nat["other"]["target"]}],
            lib_basename=lib_name, dex_diff=dd)
        doc = {"schema": 1, "generated_by": "apkanalyzer " + __version__, "base": os.path.basename(base), "other": os.path.basename(other),
               "library": lib_name,
               "disclaimer": "Name hints (menu, overlay, hack, ...) are search hints only. Confidence comes from the evidence listed per candidate.",
               "resource_hints": res_hints}
        doc.update(cand)
        run.write("menu-candidates.json", doc)
        index["menu_candidates"] = {"total": cand["candidates_total"],
                                    "high": sum(1 for c in cand["candidates"] if c["confidence"] == "High"),
                                    "medium": sum(1 for c in cand["candidates"] if c["confidence"] == "Medium")}
    # ---------------------------------------------------------------- 7 keep lists
    with run.stage("keep lists"):
        classes = {}
        for c in cls_a + cls_b:
            classes.setdefault(c.name, c)
        user = keep.parse_user_entries(custom_keep or "")
        for f in custom_keep_files:
            user += keep.parse_user_entries(util.read_list_file(f))
        jclasses = {m["class"] for t in ("base", "other") for rep in nat[t]["target"] for m in rep.get("native_methods", []) if m.get("class")}
        pkgs = [m.get("package") for m in man.values()]
        apps = [(m.get("application") or {}).get("name") for m in man.values()]
        res = keep.generate(classes, cand["candidates"], jclasses, pkgs, apps, user, dep_depth=dep_depth, min_conf=min_conf,
                            max_classes=max_classes)
        jl = set()
        for t in ("base", "other"):
            for rep in nat[t]["target"]:
                for m in rep.get("native_methods", []):
                    jl.add("%s\t%s\t%s\t%s\t%s\t%s [%s]" % (m.get("symbol") or "-", m.get("class") or "?", m.get("method") or "?",
                                                         m.get("signature") or "?", m.get("confidence"), rep["name"], rep.get("abi")))
        keep.write_outputs(res, out, sorted(jl))
        run.files += ["keep-packages.txt", "keep-classes.txt", "jni-symbols.txt", "keep-report.json"]
        index["keep"] = {"packages": len(res["packages"]), "classes": len(res["classes"]), "user_entries": len(user),
                         "unmatched_user_entries": len(res["unmatched_user_entries"]), "dependency_truncated": res["dependency_truncated"]}
    # ---------------------------------------------------------------- 8 smali
    with run.stage("smali comparison"):
        if smali_base and smali_other and os.path.isdir(smali_base) and os.path.isdir(smali_other):
            sm = smalidiff.compare_trees(smali_base, smali_other)
            run.write("smali-diff.json", sm)
            index["smali"] = {"classes_added": sm["added"]["count"], "classes_removed": sm["removed"]["count"],
                              "classes_changed": sm["changed"]["count"]}
        else:
            index["smali"] = "skipped (no apktool-decoded trees supplied)"
    pa.close()
    pb.close()
    index["stage_seconds"] = run.stage_times
    index["errors"] = [{"stage": e["stage"], "error": e["error"]} for e in run.errors]
    index["files"] = sorted(set(run.files))
    if run.errors:
        with open(os.path.join(out, "errors.log"), "w", encoding="utf-8") as f:
            for e in run.errors:
                f.write(e["error"] + "\n" + e["traceback"] + "\n\n")
    from .report import write_summary
    write_summary(out, index, sd if "structure" in index else None, dd, cand, nat, man)
    util.write_json(os.path.join(out, "analysis.json"), index)
    return index