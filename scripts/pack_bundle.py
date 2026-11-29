#!/usr/bin/env python3
"""Rebuild a split-APK bundle after the base APK was modified.

A rebuilt base APK is signed with a different key than the original splits, and Android refuses to install a split
set whose APKs are signed by different keys.  So every APK of the bundle is signed with the SAME key (done by the
workflow with uber-apk-signer) and the bundle is packed again.

  pack_bundle.py stage --bundle-json X.bundle.json --splits-dir DIR --built-base BUILT.apk --out DIR
      copy every APK of the bundle into --out (the rebuilt base replaces the original base) under their unique file names
  pack_bundle.py pack  --bundle-json X.bundle.json --original IN.xapk --signed-dir DIR --out OUT.xapk
      write OUT: the original bundle with each APK entry replaced by its signed file; all other entries
      (manifest.json, icon, OBB data, ...) are carried over unchanged

Signed file names are matched by the unique `NNN__name` stem (uber-apk-signer writes <stem>-aligned-debugSigned.apk).
The result has NOT been installed or run anywhere."""
import argparse
import json
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "analyzer"))
sys.path.insert(0, HERE)
from apkanalyzer.package import unsafe_name                    # noqa: E402
import verify_apk                                              # noqa: E402


class PackError(Exception):
    pass


def load(p):
    with open(p, encoding="utf-8") as f:
        info = json.load(f)
    if info.get("kind") != "bundle":
        raise PackError("%s is not a bundle description" % p)
    return info


def stage(bundle_json, splits_dir, built_base, out):
    info = load(bundle_json)
    if not os.path.isfile(built_base) or os.path.getsize(built_base) < 1024:
        raise PackError("the rebuilt base APK is missing or too small: %s" % built_base)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    n = 0
    for a in info["apks"]:
        src = os.path.join(splits_dir, a["file"])
        if a["role"] == "base":
            src = built_base
        if not os.path.isfile(src):
            raise PackError("missing file for %r: %s" % (a["entry"], src))
        shutil.copyfile(src, os.path.join(out, a["file"]))
        n += 1
    return n


def find_signed(signed_dir, file_name):
    stem = file_name[:-4] if file_name.lower().endswith(".apk") else file_name
    hits = sorted(f for f in os.listdir(signed_dir) if f.startswith(stem + "-") and f.lower().endswith(".apk"))
    if len(hits) != 1:
        raise PackError("expected exactly one signed file for %s in %s, found %d: %s" % (file_name, signed_dir, len(hits), hits))
    return os.path.join(signed_dir, hits[0])


def pack(bundle_json, original, signed_dir, out):
    info = load(bundle_json)
    by_entry = {a["entry"]: a for a in info["apks"]}
    signed = {e: find_signed(signed_dir, a["file"]) for e, a in by_entry.items()}
    for e, p in signed.items():
        with zipfile.ZipFile(p) as z:
            bad = z.testzip()
            if bad or "AndroidManifest.xml" not in z.namelist():
                raise PackError("signed file for %r is not a valid APK (%s)" % (e, bad or "no AndroidManifest.xml"))
    base_entry = next(e for e, a in by_entry.items() if a["role"] == "base")
    chk = verify_apk.check(signed[base_entry])                 # code + signature + ELF sanity of the rebuilt base
    if not chk["ok"]:
        raise PackError("the signed base APK failed verify_apk: %s" % "; ".join(chk["errors"]))
    tmp = out + ".part"
    written = set()
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(tmp, "w", allowZip64=True) as dst:
        for i in src.infolist():
            if i.is_dir() or unsafe_name(i.filename):
                continue
            if i.filename in written:
                continue
            written.add(i.filename)
            zi = zipfile.ZipInfo(i.filename, i.date_time)
            if i.filename in signed:
                zi.compress_type = zipfile.ZIP_STORED
                with open(signed[i.filename], "rb") as s, dst.open(zi, "w", force_zip64=True) as d:
                    shutil.copyfileobj(s, d)
            else:
                zi.compress_type = i.compress_type
                with src.open(i) as s, dst.open(zi, "w", force_zip64=True) as d:
                    shutil.copyfileobj(s, d)
    missing = [e for e in by_entry if e not in written]
    if missing:
        os.remove(tmp)
        raise PackError("APK entries not found in the original bundle: %s" % missing)
    os.replace(tmp, out)
    return {"output": out, "apks": len(signed), "other_entries": len(written) - len(signed), "size": os.path.getsize(out)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage")
    s.add_argument("--bundle-json", required=True)
    s.add_argument("--splits-dir", required=True)
    s.add_argument("--built-base", required=True)
    s.add_argument("--out", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--bundle-json", required=True)
    p.add_argument("--original", required=True)
    p.add_argument("--signed-dir", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "stage":
            print("staged %d APK(s) in %s" % (stage(a.bundle_json, a.splits_dir, a.built_base, a.out), a.out))
        else:
            print(json.dumps(pack(a.bundle_json, a.original, a.signed_dir, a.out), indent=2))
    except (PackError, OSError, zipfile.BadZipFile, ValueError) as e:
        print("pack_bundle: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
