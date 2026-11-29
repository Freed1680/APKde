#!/usr/bin/env python3
"""Check that a file really is a usable APK (not an empty/fake placeholder).

Checks: valid ZIP and CRCs, AndroidManifest.xml present and parseable, at least one classes*.dex with a valid DEX
header (checksum + SHA-1 verified), and - with --require-signed (default) - a signature (v1 META-INF files or a v2+
"APK Sig Block 42" block).  It does NOT run apksigner's cryptographic verification; the workflow also runs
`uber-apk-signer --onlyVerify` for that.  Exit code 0 = all checks passed, 1 = failed, 2 = usage error.
usage: verify_apk.py [--no-require-signed] [--json out.json] file.apk [...]"""
import argparse
import hashlib
import json
import os
import re
import struct
import sys
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
for cand in (os.path.join(HERE, "..", "analyzer"), os.path.join(HERE, "..", "..", "analyzer")):
    if os.path.isdir(os.path.join(cand, "apkanalyzer")):
        sys.path.insert(0, cand)
        break


def check(path, require_signed=True, min_size=1024):
    res = {"file": path, "ok": False, "checks": {}, "errors": []}
    err = res["errors"].append
    if not os.path.isfile(path):
        err("file does not exist")
        return res
    size = os.path.getsize(path)
    res["size"] = size
    if size < min_size:
        err("file is only %d bytes: not a real APK" % size)
        return res
    with open(path, "rb") as f:
        data = f.read()
    res["sha256"] = hashlib.sha256(data).hexdigest()
    if not zipfile.is_zipfile(path):
        err("not a ZIP file")
        return res
    try:
        z = zipfile.ZipFile(path)
        bad = z.testzip()
    except (zipfile.BadZipFile, OSError) as e:
        err("corrupt ZIP: %s" % e)
        return res
    res["checks"]["zip_crc"] = bad is None
    if bad:
        err("CRC error in entry %s" % bad)
    names = set(z.namelist())
    res["entries"] = len(names)
    res["checks"]["manifest_present"] = "AndroidManifest.xml" in names
    if "AndroidManifest.xml" not in names:
        err("AndroidManifest.xml missing")
    dex = sorted(n for n in names if re.fullmatch(r"classes\d*\.dex", n))
    res["dex_files"] = dex
    res["checks"]["has_dex"] = bool(dex)
    if not dex:
        err("no classes*.dex")
    for n in dex:
        d = z.read(n)
        ok = d[:4] == b"dex\n" and len(d) >= 0x70
        if ok:
            ok = struct.unpack_from("<I", d, 8)[0] == (zlib.adler32(d[12:]) & 0xFFFFFFFF) and hashlib.sha1(d[32:]).digest() == d[12:32]
        res["checks"]["dex_header_" + n] = ok
        if not ok:
            err("%s has an invalid DEX header/checksum" % n)
    libs = sorted(n for n in names if re.match(r"lib/[^/]+/[^/]+\.so$", n))
    res["native_libs"] = libs
    for n in libs:
        if z.read(n)[:4] != b"\x7fELF":
            err("%s is not an ELF file" % n)
    v1 = any(re.match(r"META-INF/[^/]+\.(RSA|DSA|EC)$", n) for n in names) and any(n.endswith(".SF") for n in names)
    v2 = b"APK Sig Block 42" in data
    res["signature"] = {"v1": v1, "v2_plus": v2}
    res["checks"]["signed"] = v1 or v2
    if require_signed and not (v1 or v2):
        err("no signature found (neither META-INF v1 files nor an APK Signing Block)")
    try:                                         # manifest parse via the analyzer, when it is importable
        from apkanalyzer.axml import parse_manifest
        m = parse_manifest(z.read("AndroidManifest.xml"))
        res["package"] = m["package"]
        res["checks"]["manifest_parses"] = True
    except ImportError:
        pass
    except Exception as e:                       # noqa: BLE001 - report any parse failure
        res["checks"]["manifest_parses"] = False
        err("AndroidManifest.xml cannot be parsed: %s" % e)
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--no-require-signed", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    results = [check(f, not a.no_require_signed) for f in a.files]
    out = {"ok": all(r["ok"] for r in results), "results": results}
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
