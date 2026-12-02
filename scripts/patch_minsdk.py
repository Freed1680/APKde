#!/usr/bin/env python3
"""Patch android:minSdkVersion (and optionally targetSdkVersion) in a decoded apktool project's
AndroidManifest.xml, so the rebuilt APK can be INSTALLED on an older Android version than the
original declared.

IMPORTANT LIMITATION (read this before relying on the result):
Lowering minSdkVersion only changes what the installer (PackageManager) checks before it allows the
install on an older Android version. It does NOT make code written against newer APIs behave
correctly on that older platform - a class or method that does not exist on the older Android
version will still crash the app at RUN time, not at install time. This script (and the workflow
that calls it) only perform the install-time check patch; they cannot add missing platform APIs.

apktool decodes <uses-sdk android:minSdkVersion="..." android:targetSdkVersion="..."/> into a normal
TEXT XML attribute (not binary AXML), so this is a plain, safe, line-level text edit - apktool's own
`b` (build) step re-compiles the whole manifest back into binary AXML. No binary XML is parsed or
written here; if that step is ever needed, analyzer/apkanalyzer/axml.py is the binary XML reader.

usage: patch_minsdk.py MANIFEST_PATH --min-sdk N [--target-sdk N] [--json OUT.json]
exit:  0 patched | 1 manifest not found / no <manifest> root element | 2 usage error
"""
import argparse
import json
import os
import re
import sys


class PatchError(Exception):
    pass


def patch(manifest_path, min_sdk, target_sdk=None):
    if not os.path.isfile(manifest_path):
        raise PatchError("manifest not found: %s" % manifest_path)
    with open(manifest_path, encoding="utf-8") as f:
        text = f.read()

    result = {"file": manifest_path, "min_sdk": {"old": None, "new": str(min_sdk)},
              "target_sdk": {"old": None, "new": None}, "added_uses_sdk": False}

    uses_sdk_re = re.compile(r"<uses-sdk\b[^>]*/>|<uses-sdk\b[^>]*>.*?</uses-sdk>", re.DOTALL)
    m = uses_sdk_re.search(text)

    def set_attr(tag_text, attr, value):
        attr_re = re.compile(r'(android:%s\s*=\s*)(["\'])(\d+)\2' % re.escape(attr))
        am = attr_re.search(tag_text)
        if am:
            old = am.group(3)
            new_tag = tag_text[:am.start(3)] + value + tag_text[am.end(3):]
            return new_tag, old
        # attribute absent on an existing <uses-sdk>: add it right after the tag name
        new_tag = re.sub(r"^(<uses-sdk\b)", r'\1 android:%s="%s"' % (attr, value), tag_text, count=1)
        return new_tag, None

    if m:
        tag = m.group(0)
        tag, old_min = set_attr(tag, "minSdkVersion", str(min_sdk))
        result["min_sdk"]["old"] = old_min
        if target_sdk is not None:
            tag, old_target = set_attr(tag, "targetSdkVersion", str(target_sdk))
            result["target_sdk"]["old"] = old_target
            result["target_sdk"]["new"] = str(target_sdk)
        text = text[:m.start()] + tag + text[m.end():]
    else:
        # no <uses-sdk> at all (rare): insert one right after <manifest ...> opens
        manifest_open_re = re.compile(r"(<manifest\b[^>]*>)")
        mm = manifest_open_re.search(text)
        if not mm:
            raise PatchError("no <manifest> root element found in %s" % manifest_path)
        attrs = ' android:minSdkVersion="%s"' % min_sdk
        if target_sdk is not None:
            attrs += ' android:targetSdkVersion="%s"' % target_sdk
            result["target_sdk"]["new"] = str(target_sdk)
        text = text[:mm.end()] + "\n    <uses-sdk%s/>" % attrs + text[mm.end():]
        result["added_uses_sdk"] = True

    with open(manifest_path, "w", encoding="utf-8") as f:
        f.write(text)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--min-sdk", required=True, type=int)
    ap.add_argument("--target-sdk", type=int)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        info = patch(a.manifest, a.min_sdk, a.target_sdk)
    except PatchError as e:
        print(json.dumps({"error": str(e)}))
        print("patch_minsdk: %s" % e, file=sys.stderr)
        return 1
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=2)
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
