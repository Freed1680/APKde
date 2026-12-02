#!/usr/bin/env python3
"""Assemble the ModifiedProject repository from a FULL apktool decode of the base APK.

  ModifiedProject/
    work/<name>/            the apktool project (AndroidManifest.xml, smali*/, res/, assets/, lib/, unknown/, apktool.yml, ...)
    .github/workflows/build.yml   the repository's normal Build workflow (builds every folder in work/, signs, uploads)
    scripts/verify_apk.py, scripts/build_report.py
    keep/                   keep lists + JNI symbols + menu candidates from the analysis
    analysis/               the full analysis report
    frameworks/             (only if the app needs a non-standard framework) drop framework APKs here
    signing/README.md, .gitignore, README.md, project.json
    trainer-menu/           blank trainer-menu smali template (floating button + empty panel). Outside work/: nothing in the game is changed

The decoded tree is copied unchanged: smali/, smali_classes2/, ... keep their numbering, lib/ keeps every ABI.
Nothing here ever creates or copies a keystore.
usage: assemble_project.py --decoded DIR --name NAME --analysis DIR --out DIR [--source-apk FILE] [--bundle-json FILE] [--repo-root DIR]

--bundle-json: description of a split bundle (.xapk/.apks/.apkm) the base APK came from (written by prepare_bundle.py); it is
copied to bundle-info.json and noted in project.json.  The project itself is still only the base APK."""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def smali_dirs(path):
    return sorted((d for d in os.listdir(path) if re.fullmatch(r"smali(_classes\d+)?", d)),
                  key=lambda d: int(re.sub(r"\D", "", d) or 1))


def framework_ids(apktool_yml):
    txt = read_text(apktool_yml)
    m = re.search(r"usesFramework:\s*\n\s*ids:\s*\n((?:\s*-\s*\d+\s*\n?)+)", txt)
    return [int(x) for x in re.findall(r"-\s*(\d+)", m.group(1))] if m else []


def read_text(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def assemble(decoded, name, analysis, out, source_apk=None, repo_root=ROOT, apktool_version=None, bundle_json=None):
    problems = []
    decoded = os.path.abspath(decoded)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise SystemExit("--name may only contain letters, digits, '.', '_' and '-'")
    for req in ("AndroidManifest.xml", "apktool.yml"):
        if not os.path.isfile(os.path.join(decoded, req)):
            raise SystemExit("decoded tree is not a full apktool project: %s is missing (a slim tree cannot be built)" % req)
    sd = smali_dirs(decoded)
    if not sd:
        problems.append("no smali*/ directory: the APK has no DEX code (resource-only APK?)")
    if os.path.exists(out):
        shutil.rmtree(out)
    proj = os.path.join(out, "work", name)
    shutil.copytree(decoded, proj, symlinks=True)
    for sub in (os.path.join(".github", "workflows"), "scripts", "keep", "analysis", "signing"):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    shutil.copy2(os.path.join(repo_root, ".github", "workflows", "build.yml"), os.path.join(out, ".github", "workflows", "build.yml"))
    for s in ("verify_apk.py", "build_report.py"):
        shutil.copy2(os.path.join(repo_root, "scripts", s), os.path.join(out, "scripts", s))
    tpl = os.path.join(repo_root, "project-template")
    shutil.copy2(os.path.join(tpl, ".gitignore"), os.path.join(out, ".gitignore"))
    shutil.copy2(os.path.join(tpl, "signing", "README.md"), os.path.join(out, "signing", "README.md"))
    tm = os.path.join(tpl, "trainer-menu")
    if os.path.isdir(tm):
        shutil.copytree(tm, os.path.join(out, "trainer-menu"))
    fw = [i for i in framework_ids(os.path.join(proj, "apktool.yml")) if i != 1]
    if fw:
        os.makedirs(os.path.join(out, "frameworks"), exist_ok=True)
        with open(os.path.join(out, "frameworks", "README.md"), "w", encoding="utf-8") as f:
            f.write("This app declares framework id(s) %s (not the standard Android framework, id 1).\n"
                    "Put the matching framework APK file(s) in this folder (frameworks/*.apk). The Build workflow installs them with "
                    "`apktool if` before building.\nWithout them `apktool b` may fail with 'Could not find framework'.\n" % fw)
        problems.append("app uses non-standard framework id(s) %s: add the framework APK(s) to frameworks/" % fw)
    kept = []
    if analysis and os.path.isdir(analysis):
        for fn in ("keep-packages.txt", "keep-classes.txt", "jni-symbols.txt", "menu-candidates.json", "keep-report.json"):
            p = os.path.join(analysis, fn)
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(out, "keep", fn))
                kept.append(fn)
        for fn in os.listdir(analysis):
            p = os.path.join(analysis, fn)
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(out, "analysis", fn))
    bundle = None
    if bundle_json and os.path.isfile(bundle_json):
        with open(bundle_json, encoding="utf-8") as f:
            b = json.load(f)
        shutil.copy2(bundle_json, os.path.join(out, "bundle-info.json"))
        bundle = {"input": b.get("input"), "base_entry": b.get("base_entry"), "apks": len(b.get("apks", [])),
                  "split_entries": [a["entry"] for a in b.get("apks", []) if a.get("role") != "base"]}
        problems.append("the base APK came from a split bundle (%d APKs): this project holds the BASE APK only. The splits are not part of it; "
                        "the Analyze workflow builds the re-signed set as ModifiedProject.xapk." % bundle["apks"])
    abis = sorted(os.listdir(os.path.join(proj, "lib"))) if os.path.isdir(os.path.join(proj, "lib")) else []
    libs = sorted(os.path.relpath(os.path.join(dp, f), proj).replace(os.sep, "/")
                  for dp, _d, fs in os.walk(os.path.join(proj, "lib")) for f in fs) if abis else []
    meta = {"name": name, "created": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source_apk_sha256": sha256_file(source_apk) if source_apk and os.path.isfile(source_apk) else None,
            "apktool_version": apktool_version, "smali_dirs": sd, "native_abis": abis, "native_libs": libs,
            "framework_ids_needing_files": fw, "keep_files": kept, "problems": problems, "bundle": bundle,
            "note": "work/%s is a FULL apktool decode of the base APK (buildable). Slim output is never used here." % name}
    with open(os.path.join(out, "project.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    pkg = ""
    m = re.search(r'package="([^"]+)"', read_text(os.path.join(proj, "AndroidManifest.xml")))
    if m:
        pkg = m.group(1)
    readme = read_text(os.path.join(tpl, "README.md"))
    for k, v in {"NAME": name, "PACKAGE": pkg or "(ดูใน AndroidManifest.xml)", "SMALI_DIRS": ", ".join(sd) or "-",
                 "ABIS": ", ".join(abis) or "ไม่มี native library", "DATE": meta["created"]}.items():
        readme = readme.replace("{{%s}}" % k, v)
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decoded", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--analysis")
    ap.add_argument("--out", required=True)
    ap.add_argument("--source-apk")
    ap.add_argument("--repo-root", default=ROOT)
    ap.add_argument("--apktool-version")
    ap.add_argument("--bundle-json")
    a = ap.parse_args()
    print(json.dumps(assemble(a.decoded, a.name, a.analysis, a.out, a.source_apk, a.repo_root, a.apktool_version, a.bundle_json), indent=2))


if __name__ == "__main__":
    sys.exit(main())
