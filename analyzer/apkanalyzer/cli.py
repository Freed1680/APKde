"""Command line: python -m apkanalyzer {validate,analyze,smalidiff} ..."""
import argparse
import json
import sys

from . import analyze as an
from .single import run_single_analysis
from . import smalidiff, util
from .package import PackageError, open_package


def cmd_validate(a):
    ok, files = True, []
    for path in a.apk:
        try:
            p = open_package(path)
            rec = {"path": path, "ok": True, "kind": p.kind, "entries": len(p.names()), "dex_files": p.dex_names(),
                   "native_libs": p.lib_names()[:50], "has_manifest": p.has("AndroidManifest.xml"),
                   "issues": p.issues, "duplicate_entries": p.duplicates()}
            if p.kind == "apk" and not p.dex_names():
                rec["issues"].append({"level": "warning", "code": "no-dex", "message": "APK has no classes*.dex"})
            if any(i["code"] == "unsafe-name" for i in p.issues):
                rec["issues"].append({"level": "warning", "code": "unsafe-entries",
                                      "message": "entries with path-traversal names exist; they are reported, never extracted"})
            p.close()
        except PackageError as e:
            ok = False
            rec = {"path": path, "ok": False, "error": str(e)}
        files.append(rec)
    names = [f["path"].rsplit("/", 1)[-1] for f in files]
    if len(set(names)) != len(names):
        files.append({"warning": "two inputs share the same file name; they are told apart by path"})
    print(json.dumps({"ok": ok, "files": files}, indent=2, ensure_ascii=False))
    return 0 if ok else 2


def cmd_analyze(a):
    util.setup_logging(a.verbose)
    try:
        idx = an.run_analysis(a.base, a.other, a.out, lib_name=a.lib, custom_keep=a.custom_keep,
                              custom_keep_files=a.custom_keep_file or [], smali_base=a.smali_base, smali_other=a.smali_other,
                              dep_depth=a.dep_depth, min_conf=a.min_confidence, max_classes=a.max_classes,
                              native_budget=a.native_budget)
    except PackageError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print("analysis written to %s (%d stage error(s))" % (a.out, len(idx["errors"])))
    return 0


def cmd_analyze_single(a):
    util.setup_logging(a.verbose)
    try:
        idx = run_single_analysis(a.base, a.out, lib_name=a.lib, custom_keep=a.custom_keep,
                                  custom_keep_files=a.custom_keep_file or [], dep_depth=a.dep_depth,
                                  min_conf=a.min_confidence, max_classes=a.max_classes,
                                  native_budget=a.native_budget)
    except PackageError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print("single-APK analysis written to %s (%d stage error(s))" % (a.out, len(idx["errors"])))
    return 0


def cmd_smali(a):
    util.setup_logging(a.verbose)
    util.write_json(a.out, smalidiff.compare_trees(a.a, a.b))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="apkanalyzer")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check that inputs are usable APK/ZIP/DEX files")
    v.add_argument("apk", nargs="+")
    v.set_defaults(fn=cmd_validate)
    s = sub.add_parser("analyze", help="full analysis of a base APK and a compare APK")
    s.add_argument("--base", required=True)
    s.add_argument("--other", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--lib", default="hela.so")
    s.add_argument("--custom-keep", default="", help="comma/newline separated classes or packages")
    s.add_argument("--custom-keep-file", action="append", help="file with one class/package per line (repeatable)")
    s.add_argument("--smali-base"), s.add_argument("--smali-other")
    s.add_argument("--dep-depth", type=int, default=2)
    s.add_argument("--max-classes", type=int, default=3000)
    s.add_argument("--min-confidence", choices=["High", "Medium", "Low"], default="Medium")
    s.add_argument("--native-budget", type=int, default=120, help="seconds per native library")
    s.set_defaults(fn=cmd_analyze)
    one = sub.add_parser("analyze-single", help="static analysis of one APK (no comparison input)")
    one.add_argument("--base", required=True)
    one.add_argument("--out", required=True)
    one.add_argument("--lib", default="all", help="native library basename, or all to deeply inspect every library")
    one.add_argument("--custom-keep", default="")
    one.add_argument("--custom-keep-file", action="append")
    one.add_argument("--dep-depth", type=int, default=2)
    one.add_argument("--max-classes", type=int, default=3000)
    one.add_argument("--min-confidence", choices=["High", "Medium", "Low"], default="Medium")
    one.add_argument("--native-budget", type=int, default=120)
    one.set_defaults(fn=cmd_analyze_single)
    m = sub.add_parser("smalidiff", help="compare two apktool-decoded trees")
    m.add_argument("a"), m.add_argument("b"), m.add_argument("--out", required=True)
    m.set_defaults(fn=cmd_smali)
    a = ap.parse_args(argv)
    return a.fn(a)