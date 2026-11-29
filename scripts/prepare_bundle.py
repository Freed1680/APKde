#!/usr/bin/env python3
"""Prepare split-APK bundles (.xapk / .apks / .apkm, or any ZIP that holds .apk files) for the Analyze workflow.

A plain APK is left alone (exit 0, prints {"kind": "apk"}).  For a bundle this script writes, into --out-dir:

  <stem>.base.apk        the base APK, byte-for-byte as stored in the bundle (apktool decodes THIS one)
  <stem>.merged.apk      ANALYSIS ONLY: the base APK + lib/ and assets/ taken from the split APKs, so native
                         libraries that live in config.<abi>.apk splits (e.g. hela.so) are seen by the analyzer.
                         It is not installable and is never used for building.
  <stem>.splits/NNN__<name>.apk   every APK of the bundle (base included) under a unique, safe file name
  <stem>.bundle.json     what was found (roles, hashes, what was merged / skipped, warnings)
  <stem>.bundle.md       the same as a short human summary

Nothing is ever extracted under a name taken from the archive (names are only *read*), the input is never modified.
usage: prepare_bundle.py INPUT --out-dir DIR [--stem NAME]
exit:  0 ok (plain APK or bundle prepared) | 2 unusable input (message on stderr, JSON with "error" on stdout)"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "analyzer"))
from apkanalyzer import axml                                   # noqa: E402
from apkanalyzer.package import unsafe_name                    # noqa: E402

MAX_TOTAL_BYTES = 12 << 30      # refuse to read more than 12 GiB of uncompressed data (zip-bomb guard)
MAX_ENTRIES = 20000
MERGE_PREFIXES = ("lib/", "assets/")
SKIP_ALWAYS = ("AndroidManifest.xml", "resources.arsc")


class BundleError(Exception):
    pass


def safe_stem(s):
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)[:80] or "x"


def sha256_stream(fp):
    h = hashlib.sha256()
    for b in iter(lambda: fp.read(1 << 20), b""):
        h.update(b)
    return h.hexdigest()


def classify(name, split_attr):
    """Role of a split from its manifest `split` attribute (or, failing that, its file name)."""
    s = (split_attr or "") + " " + os.path.basename(name)
    low = s.lower()
    if re.search(r"(arm64[-_]v8a|armeabi[-_]v7a|armeabi|x86[-_]64|x86|mips)", low):
        return "abi"
    if re.search(r"(ldpi|mdpi|hdpi|xhdpi|xxhdpi|xxxhdpi|tvdpi|nodpi)", low):
        return "density"
    if re.search(r"config\.[a-z]{2}(_[a-z]{2,4})?(\b|\.apk|$)", low) or "split_config" in low:
        return "language_or_config"
    return "feature"


def looks_like_bundle(zf):
    """True when the ZIP holds .apk files and is not itself an APK / dex container."""
    names = [i.filename for i in zf.infolist() if not i.is_dir()]
    if "AndroidManifest.xml" in names:
        return False
    if any(re.fullmatch(r"classes\d*\.dex", n) for n in names):
        return False
    return any(n.lower().endswith(".apk") for n in names)


def manifest_split_info(apk_zf):
    """(package, split, is_split_required, has_dex) read from the APK's binary manifest, or Nones."""
    try:
        root = axml.parse_xml(apk_zf.read("AndroidManifest.xml"))
        attrs = root.attrs
        return attrs.get("package"), attrs.get("split"), attrs.get("isSplitRequired")
    except (KeyError, axml.AxmlError, ValueError, IndexError, zipfile.BadZipFile):
        return None, None, None


def prepare(path, out_dir, stem=None):
    if not os.path.isfile(path):
        raise BundleError("input file not found: %s" % path)
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise BundleError("not a ZIP/APK file (%s)" % e)
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise BundleError("too many entries (%d)" % len(infos))
        if not looks_like_bundle(zf):
            return {"kind": "apk", "input": os.path.basename(path)}

        stem = safe_stem(stem or os.path.splitext(os.path.basename(path))[0])
        warnings, skipped_names = [], []
        seen, entries = {}, []
        for i in infos:
            if i.is_dir():
                continue
            why = unsafe_name(i.filename)
            if why:
                warnings.append("entry skipped (%s): %r" % (why, i.filename))
                skipped_names.append(i.filename)
                continue
            if i.filename in seen:
                raise BundleError("duplicate entry name in the bundle: %r (ambiguous, refusing to guess)" % i.filename)
            seen[i.filename] = i
            entries.append(i)
        if sum(i.file_size for i in entries) > MAX_TOTAL_BYTES:
            raise BundleError("bundle is larger than the %d GiB safety limit when unpacked" % (MAX_TOTAL_BYTES >> 30))

        apk_infos = [i for i in entries if i.filename.lower().endswith(".apk")]
        meta = None
        if "manifest.json" in seen and seen["manifest.json"].file_size < (4 << 20):
            try:
                meta = json.loads(zf.read("manifest.json").decode("utf-8", "replace"))
            except ValueError:
                warnings.append("manifest.json is not valid JSON (ignored)")

        os.makedirs(out_dir, exist_ok=True)
        splits_dir = os.path.join(out_dir, stem + ".splits")
        if os.path.isdir(splits_dir):
            shutil.rmtree(splits_dir)
        os.makedirs(splits_dir)

        apks = []
        for n, i in enumerate(sorted(apk_infos, key=lambda x: x.filename)):
            fname = "%03d__%s" % (n, safe_stem(os.path.basename(i.filename)))
            if not fname.lower().endswith(".apk"):
                fname += ".apk"
            dest = os.path.join(splits_dir, fname)
            with zf.open(i) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
            try:
                with zipfile.ZipFile(dest) as az:
                    bad = az.testzip()
                    if bad:
                        raise BundleError("%s: corrupt entry %r inside the APK" % (i.filename, bad))
                    pkg, split, req = manifest_split_info(az)
                    has_dex = any(re.fullmatch(r"classes\d*\.dex", x) for x in az.namelist())
            except zipfile.BadZipFile as e:
                raise BundleError("%s inside the bundle is not a valid APK (%s)" % (i.filename, e))
            with open(dest, "rb") as fp:
                digest = sha256_stream(fp)
            apks.append({"entry": i.filename, "file": fname, "path": dest, "size": os.path.getsize(dest), "sha256": digest,
                         "package": pkg, "split": split, "is_split_required": req, "has_dex": has_dex})
        if not apks:
            raise BundleError("the ZIP has no .apk files")

        # ---- choose the base APK: no `split` attribute in its manifest
        cands = [a for a in apks if not a["split"] and a["package"]]
        if not cands:
            raise BundleError("no base APK found: every APK has a `split` attribute or an unreadable manifest")
        base = None
        if len(cands) > 1 and isinstance(meta, dict):
            wanted = None
            for s in meta.get("split_apks") or []:
                if isinstance(s, dict) and s.get("id") == "base":
                    wanted = s.get("file")
            if wanted:
                base = next((a for a in cands if a["entry"] == wanted), None)
        if base is None:
            with_dex = [a for a in cands if a["has_dex"]] or cands
            base = max(with_dex, key=lambda a: a["size"])
            if len(cands) > 1:
                warnings.append("%d APKs have no `split` attribute; chose %r (largest with code). Check this is the right base."
                                % (len(cands), base["entry"]))
        if not base["has_dex"]:
            warnings.append("the base APK has no classes.dex (code may live in a feature split or be missing)")
        for a in apks:
            a["role"] = "base" if a is base else classify(a["entry"], a["split"])
            if a is not base and a["package"] and base["package"] and a["package"] != base["package"]:
                warnings.append("%r has package %r, base has %r" % (a["entry"], a["package"], base["package"]))
            if a is not base and a["has_dex"]:
                warnings.append("split %r contains classes*.dex: NOT merged into the analysis APK (feature-split code is not analysed)"
                                % a["entry"])

        base_copy = os.path.join(out_dir, stem + ".base.apk")
        shutil.copyfile(base["path"], base_copy)

        # ---- merged analysis APK: base entries + lib/ and assets/ of the splits
        merged_path = os.path.join(out_dir, stem + ".merged.apk")
        merged_from, skipped_counts, conflicts = [], {}, []
        with zipfile.ZipFile(base["path"]) as bz, zipfile.ZipFile(merged_path, "w", zipfile.ZIP_DEFLATED) as mz:
            have = set()
            for i in bz.infolist():
                if i.is_dir():
                    continue
                if unsafe_name(i.filename):
                    warnings.append("base APK entry skipped (unsafe name): %r" % i.filename)
                    continue
                if i.filename in have:
                    warnings.append("base APK has a duplicate entry %r (kept the first)" % i.filename)
                    continue
                have.add(i.filename)
                zi = zipfile.ZipInfo(i.filename, i.date_time)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = i.external_attr
                with bz.open(i) as s, mz.open(zi, "w", force_zip64=True) as d:
                    shutil.copyfileobj(s, d)
            for a in apks:
                if a is base:
                    continue
                with zipfile.ZipFile(a["path"]) as sz:
                    added = 0
                    for i in sz.infolist():
                        if i.is_dir():
                            continue
                        n = i.filename
                        if unsafe_name(n):
                            warnings.append("split %r entry skipped (unsafe name): %r" % (a["entry"], n))
                            continue
                        if n in SKIP_ALWAYS or n.startswith("META-INF/") or re.fullmatch(r"classes\d*\.dex", n):
                            skipped_counts["manifest/arsc/signature/dex"] = skipped_counts.get("manifest/arsc/signature/dex", 0) + 1
                            continue
                        if not n.startswith(MERGE_PREFIXES):
                            skipped_counts["other (res/, ...)"] = skipped_counts.get("other (res/, ...)", 0) + 1
                            continue
                        if n in have:
                            conflicts.append({"entry": n, "split": a["entry"]})
                            continue
                        have.add(n)
                        zi = zipfile.ZipInfo(n, i.date_time)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        with sz.open(i) as s, mz.open(zi, "w", force_zip64=True) as d:
                            shutil.copyfileobj(s, d)
                        added += 1
                    merged_from.append({"split": a["entry"], "role": a["role"], "entries_added": added})
        if conflicts:
            warnings.append("%d lib/assets entries existed in more than one APK; the base APK's copy was kept (first: %r)"
                            % (len(conflicts), conflicts[0]["entry"]))

        libs = []
        with zipfile.ZipFile(merged_path) as mz:
            libs = sorted(n for n in mz.namelist() if n.startswith("lib/") and n.endswith(".so"))
        extras = [i.filename for i in entries if not i.filename.lower().endswith(".apk")]
        big_extras = [{"entry": i.filename, "size": i.file_size} for i in entries
                      if not i.filename.lower().endswith(".apk") and i.file_size >= (50 << 20)]
        if big_extras:
            warnings.append("the bundle also holds large non-APK files (e.g. OBB data) that are carried through unchanged "
                            "when the bundle is re-packed: %s" % ", ".join(b["entry"] for b in big_extras[:3]))

        info = {"kind": "bundle", "input": os.path.basename(path), "stem": stem,
                "base_entry": base["entry"], "base_file": os.path.basename(base_copy), "merged_file": os.path.basename(merged_path),
                "splits_dir": os.path.basename(splits_dir), "package": base["package"],
                "has_manifest_json": meta is not None, "apks": [{k: v for k, v in a.items() if k != "path"} for a in apks],
                "merged_from": merged_from, "skipped_split_entries": skipped_counts, "native_libs_in_merged": libs,
                "non_apk_entries": extras, "skipped_unsafe_entries": skipped_names, "warnings": warnings,
                "note": "merged.apk is for ANALYSIS ONLY (not installable). apktool decodes base.apk; the splits are re-signed with the "
                        "same key as the rebuilt base so the set stays installable."}
    with open(os.path.join(out_dir, stem + ".bundle.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    with open(os.path.join(out_dir, stem + ".bundle.md"), "w", encoding="utf-8") as f:
        f.write(summary_md(info))
    return info


def summary_md(info):
    L = ["### Split bundle: %s" % info["input"], "",
         "- package: `%s` · base APK: `%s` · %d APK(s) in the bundle" % (info["package"], info["base_entry"], len(info["apks"]))]
    for a in info["apks"]:
        L.append("  - `%s` — %s, %.1f MB%s" % (a["entry"], a["role"], a["size"] / 1048576.0,
                                              (" (split `%s`)" % a["split"]) if a.get("split") else ""))
    if info["native_libs_in_merged"]:
        libs = info["native_libs_in_merged"]
        L.append("- native libraries visible to the analysis (base + splits): %d" % len(libs))
        for n in libs[:12]:
            L.append("  - `%s`" % n)
        if len(libs) > 12:
            L.append("  - ... and %d more" % (len(libs) - 12))
    else:
        L.append("- no native libraries found in the base APK or its splits")
    L.append("- the analysis used a merged copy (base + lib/ + assets/ of the splits); apktool decodes the base APK only")
    for w in info["warnings"]:
        L.append("- ⚠ %s" % w)
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stem")
    a = ap.parse_args(argv)
    try:
        info = prepare(a.input, a.out_dir, a.stem)
    except BundleError as e:
        print(json.dumps({"kind": "error", "error": str(e)}))
        print("prepare_bundle: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
