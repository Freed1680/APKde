#!/usr/bin/env python3
"""Change android:minSdkVersion (and optionally targetSdkVersion) of an APK by editing the two integer values
DIRECTLY inside the binary AndroidManifest.xml, then copy every other entry of the APK unchanged.

Why this exists: decoding an app with Apktool and building it again can lose data. For some apps Apktool cannot
resolve every resource reference (it logs "Unresolved resource reference"), and the rebuilt APK then has a broken
manifest (for example a <meta-data> without android:value / android:resource, which Android refuses to install:
INSTALL_PARSE_FAILED_MANIFEST_MALFORMED) or silently lost resources.  Here nothing is decoded or rebuilt:

  * the manifest keeps its size and layout; only the 4-byte value of the two attributes inside <uses-sdk> changes
  * every other file of the APK is copied byte for byte (same compression method)
  * the old signature files (META-INF/MANIFEST.MF, *.SF, *.RSA, *.DSA, *.EC) are dropped because they no longer match;
    the output is UNSIGNED and must be signed afterwards (the workflow does it with uber-apk-signer)

LIMITATION (same as before): lowering minSdkVersion only lets the installer accept the app on an older Android. Code that
calls APIs missing on that Android version still crashes at run time.

The attribute must already exist in the binary manifest (every normal APK has minSdkVersion).  If it does not, or a
targetSdkVersion change is requested but the attribute is absent, the script stops with an error instead of guessing,
because adding an attribute would change the size of the file.

usage: patch_minsdk_binary.py IN.apk OUT.apk --min-sdk N [--target-sdk N] [--json OUT.json]
exit:  0 patched | 2 error (nothing is written)
"""
import argparse
import json
import os
import re
import shutil
import struct
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "analyzer"))
from apkanalyzer import axml                                    # noqa: E402
from apkanalyzer.package import unsafe_name                     # noqa: E402

MIN_ID = 0x0101020C        # android:minSdkVersion
TARGET_ID = 0x01010270     # android:targetSdkVersion
NO_ENTRY = 0xFFFFFFFF
SIGNATURE_RE = re.compile(r"^META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))$", re.I)


class PatchError(Exception):
    pass


def _old_value(raw, dtype, data, pool):
    if raw != NO_ENTRY and 0 <= raw < len(pool):
        return pool[raw]
    if dtype == 0x10:
        return str(struct.unpack("<i", struct.pack("<I", data))[0])
    return "type%02x:0x%x" % (dtype, data)


def patch_manifest(data, min_sdk, target_sdk=None):
    """Return (new_manifest_bytes, info). The new manifest has exactly the same length as the old one."""
    if len(data) < 8 or struct.unpack_from("<H", data, 0)[0] != axml.RES_XML:
        raise PatchError("AndroidManifest.xml is not binary XML")
    d = bytearray(data)
    pool, res_ids, seen = [], [], {}
    sdk_found = False
    off = struct.unpack_from("<H", d, 2)[0]
    total = min(struct.unpack_from("<I", d, 4)[0], len(d))
    while off + 8 <= total and not sdk_found:
        ctype, hsize, size = struct.unpack_from("<HHI", d, off)
        if size < 8 or off + size > len(d):
            raise PatchError("chunk at 0x%x has a bad size" % off)
        if ctype == axml.RES_STRING_POOL:
            pool = axml._string_pool(bytes(d), off)
        elif ctype == axml.RES_XML_RESOURCE_MAP:
            res_ids = list(struct.unpack_from("<%dI" % ((size - hsize) // 4), d, off + hsize))
        elif ctype == axml.RES_START_ELEMENT:
            _ns, name, a_start, a_size, a_count = struct.unpack_from("<IIHHH", d, off + 16)
            if 0 <= name < len(pool) and pool[name] == "uses-sdk":
                sdk_found = True
                p = off + 16 + a_start
                for _ in range(a_count):
                    aname = struct.unpack_from("<I", d, p + 4)[0]
                    ident = None
                    if aname < len(res_ids) and res_ids[aname] in (MIN_ID, TARGET_ID):
                        ident = "minSdkVersion" if res_ids[aname] == MIN_ID else "targetSdkVersion"
                    elif aname < len(pool) and pool[aname] in ("minSdkVersion", "targetSdkVersion"):
                        ident = pool[aname]
                    if ident:
                        seen[ident] = p
                    p += a_size or 20
        off += size
    if not sdk_found:
        raise PatchError("the manifest has no <uses-sdk> element, so there is no value to change in place")
    if "minSdkVersion" not in seen:
        raise PatchError("<uses-sdk> has no minSdkVersion attribute, so there is no value to change in place")
    if target_sdk is not None and "targetSdkVersion" not in seen:
        raise PatchError("<uses-sdk> has no targetSdkVersion attribute; adding one would change the file size, "
                         "so run again without a target SDK")

    def set_value(ident, value):
        p = seen[ident]
        raw, _vsize, _r0, dtype, val = struct.unpack_from("<IHBBI", d, p + 8)
        old = _old_value(raw, dtype, val, pool)
        struct.pack_into("<IHBBI", d, p + 8, NO_ENTRY, 8, 0, 0x10, value)      # plain decimal integer
        return old

    info = {"min_sdk": {"old": None, "new": str(min_sdk)}, "target_sdk": {"old": None, "new": None}}
    info["min_sdk"]["old"] = set_value("minSdkVersion", min_sdk)
    if target_sdk is not None:
        info["target_sdk"]["old"] = set_value("targetSdkVersion", target_sdk)
        info["target_sdk"]["new"] = str(target_sdk)
    assert len(d) == len(data)
    return bytes(d), info


def patch_apk(src_path, out_path, min_sdk, target_sdk=None):
    tmp = out_path + ".part"
    try:
        with zipfile.ZipFile(src_path) as zin:
            try:
                manifest = zin.read("AndroidManifest.xml")
            except KeyError:
                raise PatchError("the APK has no AndroidManifest.xml")
            patched, info = patch_manifest(manifest, min_sdk, target_sdk)
            dropped, written = [], set()
            with zipfile.ZipFile(tmp, "w", allowZip64=True) as zout:
                for i in zin.infolist():
                    if i.is_dir() or unsafe_name(i.filename) or i.filename in written:
                        continue
                    if SIGNATURE_RE.match(i.filename):
                        dropped.append(i.filename)
                        continue
                    written.add(i.filename)
                    zi = zipfile.ZipInfo(i.filename, i.date_time)
                    zi.compress_type = i.compress_type
                    zi.external_attr = i.external_attr
                    zi.file_size = i.file_size
                    if i.filename == "AndroidManifest.xml":
                        zout.writestr(zi, patched)
                    else:
                        with zin.open(i) as s, zout.open(zi, "w", force_zip64=i.file_size > 0x7FFFFFFF) as w:
                            shutil.copyfileobj(s, w, 1024 * 1024)
            entries = len(written)
        # check the result before it is handed on
        with zipfile.ZipFile(tmp) as z:
            bad = z.testzip()
            if bad:
                raise PatchError("the written APK is corrupt (entry %s)" % bad)
            m = axml.parse_manifest(z.read("AndroidManifest.xml"))
        if m["min_sdk"] != str(min_sdk) or (target_sdk is not None and m["target_sdk"] != str(target_sdk)):
            raise PatchError("the patched manifest does not show the requested values (min=%s target=%s)"
                             % (m["min_sdk"], m["target_sdk"]))
        os.replace(tmp, out_path)
    except (zipfile.BadZipFile, OSError, axml.AxmlError, struct.error) as e:
        raise PatchError(str(e))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    info.update({"input": os.path.basename(src_path), "output": out_path, "entries": entries,
                 "dropped_signature_files": sorted(dropped), "size": os.path.getsize(out_path),
                 "package": m["package"]})
    return info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("apk")
    ap.add_argument("out")
    ap.add_argument("--min-sdk", required=True, type=int)
    ap.add_argument("--target-sdk", type=int)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        info = patch_apk(a.apk, a.out, a.min_sdk, a.target_sdk)
    except PatchError as e:
        print("patch_minsdk_binary: %s" % e, file=sys.stderr)
        return 2
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=2)
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
