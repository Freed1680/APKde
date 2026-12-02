#!/usr/bin/env python3
"""Compare the ORIGINAL base APK of a split bundle with a MERGED single APK (read-only diagnosis, changes nothing).

Why: a merged APK installs but crashes at start (e.g. "Default FirebaseApp is not initialized").  This lists, from the
files themselves, what differs between the original base APK and the merged one:
  - the <application> attributes
  - manifest components (activity/service/receiver/provider/...), permissions and <meta-data> that exist only in one of them
    or whose attributes differ
  - how often a few resource names (Firebase / Google services) occur in resources.arsc of each
  - number and names of lib/ files, count of assets/ files, dex files

usage: diagnose_merge.py BUNDLE.xapk MERGED.apk --out report.json
exit:  0 report written | 2 error
"""
import argparse
import collections
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "analyzer"))
from apkanalyzer import axml                                    # noqa: E402

TAGS = ("activity", "activity-alias", "service", "receiver", "provider", "uses-library", "uses-feature",
        "uses-permission", "uses-permission-sdk-23", "permission", "uses-sdk", "uses-split", "queries")
TOKENS = ("google_app_id", "gcm_defaultSenderId", "google_api_key", "google_crash_reporting_api_key",
          "google_storage_bucket", "firebase_database_url", "project_id", "default_web_client_id",
          "com.google.firebase.crashlytics.mapping_file_id", "com.crashlytics.android.build_id")


def parse(z):
    return axml.parse_xml(z.read("AndroidManifest.xml"))


def components(root):
    comp, metas = {}, collections.Counter()
    for e in root.walk():
        if e.tag in TAGS:
            name = e.attrs.get("name") or e.attrs.get("authorities") or ""
            comp["%s|%s" % (e.tag, name)] = {k: str(v) for k, v in e.attrs.items()}
        elif e.tag == "meta-data":
            metas[(str(e.attrs.get("name")), str(e.attrs.get("value")), str(e.attrs.get("resource")))] += 1
    app = next(root.find_all("application"), None)
    return comp, metas, ({k: str(v) for k, v in app.attrs.items()} if app else {}), {k: str(v) for k, v in root.attrs.items()}


def tokens(data):
    return {t: {"utf8": data.count(t.encode("utf-8")), "utf16": data.count(t.encode("utf-16-le"))} for t in TOKENS}


def summarize(z):
    names = z.namelist()
    arsc = z.read("resources.arsc") if "resources.arsc" in names else b""
    return {"entries": len(names),
            "dex": sorted(n for n in names if n.startswith("classes") and n.endswith(".dex")),
            "lib_files": sorted(n for n in names if n.startswith("lib/") and not n.endswith("/")),
            "assets_files": sum(1 for n in names if n.startswith("assets/") and not n.endswith("/")),
            "res_files": sum(1 for n in names if n.startswith("res/") and not n.endswith("/")),
            "arsc_size": len(arsc), "arsc_tokens": tokens(arsc)}


def find_base(bundle, tmp):
    with zipfile.ZipFile(bundle) as z:
        for i in z.infolist():
            if i.is_dir() or not i.filename.lower().endswith(".apk"):
                continue
            p = z.extract(i, tmp)
            try:
                with zipfile.ZipFile(p) as a:
                    if not parse(a).attrs.get("split"):
                        return i.filename, p
            except (zipfile.BadZipFile, KeyError, axml.AxmlError):
                pass
            os.remove(p)
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("merged")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    tmp = tempfile.mkdtemp(prefix="diagmerge_")
    try:
        name, base_path = find_base(a.bundle, tmp)
        if not base_path:
            print("diagnose_merge: no base APK (manifest without split=) in %s" % a.bundle, file=sys.stderr)
            return 2
        with zipfile.ZipFile(base_path) as zb, zipfile.ZipFile(a.merged) as zm:
            cb, mb, appb, rootb = components(parse(zb))
            cm, mm, appm, rootm = components(parse(zm))
            changed = {k: {"original": cb[k], "merged": cm[k]} for k in cb.keys() & cm.keys() if cb[k] != cm[k]}
            rep = {
                "base_entry": name,
                "manifest_root_attrs": {"original": rootb, "merged": rootm},
                "application_attrs": {"original": appb, "merged": appm},
                "components_only_in_original": {k: cb[k] for k in sorted(cb.keys() - cm.keys())},
                "components_only_in_merged": {k: cm[k] for k in sorted(cm.keys() - cb.keys())},
                "components_changed": changed,
                "meta_data_only_in_original": [list(k) for k in (mb - mm)],
                "meta_data_only_in_merged": [list(k) for k in (mm - mb)],
                "providers_original": {k: v for k, v in cb.items() if k.startswith("provider|")},
                "providers_merged": {k: v for k, v in cm.items() if k.startswith("provider|")},
                "original": summarize(zb),
                "merged": summarize(zm),
            }
    except (zipfile.BadZipFile, KeyError, OSError, axml.AxmlError) as e:
        print("diagnose_merge: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)
    o, m = rep["original"], rep["merged"]
    print("base: %s" % name)
    print("components only in original: %d, only in merged: %d, changed: %d" % (
        len(rep["components_only_in_original"]), len(rep["components_only_in_merged"]), len(changed)))
    print("meta-data only in original: %d, only in merged: %d" % (len(rep["meta_data_only_in_original"]), len(rep["meta_data_only_in_merged"])))
    print("providers original/merged: %d/%d" % (len(rep["providers_original"]), len(rep["providers_merged"])))
    print("resources.arsc size original/merged: %d/%d" % (o["arsc_size"], m["arsc_size"]))
    for t in TOKENS:
        print("  %-48s original %s  merged %s" % (t, o["arsc_tokens"][t], m["arsc_tokens"][t]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
