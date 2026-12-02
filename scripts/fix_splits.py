#!/usr/bin/env python3
"""Find and remove DUPLICATE splits inside a split-APK bundle (.xapk / .apks / .apkm).

Android refuses to install a set of APKs in which two files declare the same split name
(INSTALL_FAILED_INVALID_APK: Split config.arm64_v8a was defined multiple times).  This script looks for the
three ways a bundle can end up like that, and fixes them WITHOUT touching the APK files themselves
(so their signatures stay valid and nothing is re-signed):

  1. two .apk entries whose AndroidManifest declares the same `split` name (or two base APKs)
       -> keep ONE per name: the one of the main package, then the highest versionCode, then the one
          listed in manifest.json, then the first in the file; the others are left out of the new bundle
  2. the same file name twice in the zip  (handled by rule 1: both entries declare the same split)
  3. manifest.json (xapk) lists the same file or the same id twice in `split_apks`, or repeats a name in
     `split_configs`, or lists an APK that was removed by rule 1 -> the list is cleaned

If nothing is found the report says so and NO output file is written: the cause is then not inside the file.
Every APK that is read is listed in the report (name, split, package, versionCode, size, what was done) and the
original manifest.json is copied into the report, so the content can be checked.

usage: fix_splits.py IN.xapk --out OUT.xapk [--report REPORT.json]
exit:  0 done (see "changed" in the report; OUT is written only when it is true) | 2 error
"""
import argparse
import collections
import copy
import json
import os
import shutil
import struct
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "analyzer"))
from apkanalyzer import axml                                    # noqa: E402
from apkanalyzer.package import unsafe_name                     # noqa: E402


class FixError(Exception):
    pass


def _int(v):
    for base in (10, 0):
        try:
            return int(v, base)
        except (TypeError, ValueError):
            pass
    return -1


def _read_manifest(z, info, tmp):
    path = os.path.join(tmp, "cur.apk")
    try:
        with z.open(info) as s, open(path, "wb") as d:
            shutil.copyfileobj(s, d, 1024 * 1024)
        with zipfile.ZipFile(path) as a:
            return axml.parse_xml(a.read("AndroidManifest.xml")), None
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError, axml.AxmlError, struct.error) as e:
        return None, "%s: %s" % (type(e).__name__, e)
    finally:
        if os.path.exists(path):
            os.remove(path)


def _scan(z, infos, listed):
    recs = []
    tmp = tempfile.mkdtemp(prefix="fixsplits_")
    try:
        for idx, i in enumerate(infos):
            if i.is_dir() or not i.filename.lower().endswith(".apk") or unsafe_name(i.filename):
                continue
            root, err = _read_manifest(z, i, tmp)
            rec = {"index": idx, "entry": i.filename, "size": i.file_size,
                   "listed_in_manifest_json": i.filename in listed, "action": "keep", "reason": None}
            if root is None:
                rec.update(readable=False, package=None, split=None, config_for_split=None, version_code=-1, error=err)
            else:
                rec.update(readable=True, package=root.attrs.get("package"), split=root.attrs.get("split") or None,
                           config_for_split=root.attrs.get("configForSplit") or None,
                           version_code=_int(root.attrs.get("versionCode")), error=None)
            recs.append(rec)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return recs


def _clean_manifest_json(mj, dropped_names):
    """Remove duplicates / entries of dropped APKs from manifest.json.  Returns (changed, notes)."""
    notes, changed = [], False
    sa = mj.get("split_apks")
    if isinstance(sa, list):
        seen_files, seen_ids, new = set(), set(), []
        for e in sa:
            if not isinstance(e, dict):
                new.append(e)
                continue
            f, i = e.get("file"), e.get("id")
            if f in dropped_names:
                notes.append("split_apks: removed %r (its APK was left out as a duplicate)" % f)
            elif f in seen_files:
                notes.append("split_apks: removed the repeated file %r" % f)
            elif i is not None and i in seen_ids:
                notes.append("split_apks: removed the repeated id %r (file %r)" % (i, f))
            else:
                seen_files.add(f)
                seen_ids.add(i)
                new.append(e)
                continue
            changed = True
        if changed:
            mj["split_apks"] = new
    sc = mj.get("split_configs")
    if isinstance(sc, list):
        new_sc = list(collections.OrderedDict.fromkeys(x for x in sc if isinstance(x, str)))
        new_sc += [x for x in sc if not isinstance(x, str)]
        if len(new_sc) != len(sc):
            notes.append("split_configs: removed %d repeated name(s)" % (len(sc) - len(new_sc)))
            mj["split_configs"] = new_sc
            changed = True
    return changed, notes


def fix(src, out):
    try:
        zf = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError) as e:
        raise FixError("cannot open %s as a zip: %s" % (src, e))
    with zf as z:
        infos = z.infolist()
        mj, mj_idx, mj_error = None, None, None
        for idx, i in enumerate(infos):
            if i.filename == "manifest.json":
                mj_idx = idx
                try:
                    mj = json.loads(z.read(i).decode("utf-8-sig"))
                except (ValueError, UnicodeDecodeError, OSError) as e:
                    mj_error = str(e)
                if mj is not None and not isinstance(mj, dict):
                    mj, mj_error = None, "manifest.json is not a JSON object"
                break
        mj_original = copy.deepcopy(mj)
        listed = set()
        if mj and isinstance(mj.get("split_apks"), list):
            listed = {e.get("file") for e in mj["split_apks"] if isinstance(e, dict)}
        recs = _scan(z, infos, listed)
        if not recs:
            raise FixError("no .apk entry found in %s" % src)

        warnings = ["%s: manifest unreadable (%s); kept as it is" % (r["entry"], r["error"]) for r in recs if not r["readable"]]
        if mj_error:
            warnings.append("manifest.json unreadable (%s); not changed" % mj_error)
        base_pkgs = [r["package"] for r in recs if r["readable"] and r["split"] is None]
        all_pkgs = [r["package"] for r in recs if r["readable"]]
        pool = base_pkgs or all_pkgs
        main_pkg = collections.Counter(pool).most_common(1)[0][0] if pool else None
        for r in recs:
            if r["readable"] and main_pkg and r["package"] != main_pkg:
                warnings.append("%s: package %s differs from the main package %s" % (r["entry"], r["package"], main_pkg))

        groups = collections.OrderedDict()
        for r in recs:
            if r["readable"]:
                groups.setdefault(r["split"], []).append(r)
        duplicates, dropped = {}, set()
        for split, g in groups.items():
            if len(g) < 2:
                continue
            keep = min(g, key=lambda r: (0 if r["package"] == main_pkg else 1, -r["version_code"],
                                         0 if r["listed_in_manifest_json"] else 1, r["index"]))
            duplicates[split or "<base>"] = [r["entry"] for r in g]
            for r in g:
                if r is not keep:
                    r["action"] = "drop"
                    r["reason"] = "same split name as %s (kept)" % keep["entry"]
                    dropped.add(r["index"])
        kept_names = {r["entry"] for r in recs if r["index"] not in dropped}
        dropped_names = {r["entry"] for r in recs if r["index"] in dropped} - kept_names

        mj_changed, mj_notes = False, []
        if mj is not None:
            mj_changed, mj_notes = _clean_manifest_json(mj, dropped_names)
        changed = bool(dropped) or mj_changed

        report = {"input": os.path.basename(src), "changed": changed, "main_package": main_pkg, "duplicates": duplicates,
                  "apks": [{k: r[k] for k in ("entry", "split", "config_for_split", "package", "version_code", "size",
                                              "listed_in_manifest_json", "action", "reason", "error")} for r in recs],
                  "zip_entries": [i.filename for i in infos],
                  "manifest_json": {"present": mj_idx is not None, "parse_error": mj_error, "content": mj_original,
                                    "updated": mj_changed, "notes": mj_notes},
                  "warnings": warnings, "output": None}
        if not changed:
            return report

        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        tmp_out = out + ".part"
        try:
            with zipfile.ZipFile(tmp_out, "w", allowZip64=True) as w:
                for idx, i in enumerate(infos):
                    if i.is_dir() or unsafe_name(i.filename) or idx in dropped:
                        continue
                    zi = zipfile.ZipInfo(i.filename, i.date_time)
                    zi.compress_type = i.compress_type
                    zi.external_attr = i.external_attr
                    zi.file_size = i.file_size
                    if idx == mj_idx and mj_changed:
                        w.writestr(zi, json.dumps(mj, ensure_ascii=False, indent=2).encode("utf-8"))
                    else:
                        with z.open(i) as s, w.open(zi, "w", force_zip64=i.file_size > 0x7FFFFFFF) as d:
                            shutil.copyfileobj(s, d, 1024 * 1024)
            with zipfile.ZipFile(tmp_out) as chk:
                bad = chk.testzip()
                n_apk = sum(1 for n in chk.namelist() if n.lower().endswith(".apk"))
            if bad:
                raise FixError("the written bundle is corrupt (entry %s)" % bad)
            if n_apk != len(recs) - len(dropped):
                raise FixError("the written bundle has %d APK(s), expected %d" % (n_apk, len(recs) - len(dropped)))
            os.replace(tmp_out, out)
        finally:
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
        report["output"] = out
        return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    try:
        rep = fix(a.bundle, a.out)
    except (FixError, OSError) as e:
        print("fix_splits: %s" % e, file=sys.stderr)
        return 2
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=2, ensure_ascii=False)
    print("changed: %s" % rep["changed"])
    for r in rep["apks"]:
        print("  %-8s %-45s split=%s package=%s versionCode=%s" % (r["action"], r["entry"], r["split"], r["package"], r["version_code"]))
    for k, v in rep["duplicates"].items():
        print("duplicate split %s: %s" % (k, v))
    for n in rep["manifest_json"]["notes"] + rep["warnings"]:
        print("note: %s" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
