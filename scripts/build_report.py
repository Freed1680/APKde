#!/usr/bin/env python3
"""Turn an apktool build log into a short, honest status (build-status.json + build-error.txt).
usage: build_report.py --log build.log --exit-code N --out DIR [--apk path]
The classification is a heuristic over well-known apktool messages; the full log is always kept next to it."""
import argparse
import json
import os
import re
import sys

PATTERNS = [
    (r"Could not find framework|framework-res|Unable to find framework|--frame-path", "missing-framework",
     "The app needs a non-standard framework (device/vendor APK). Put the framework APK(s) in frameworks/ and rebuild."),
    (r"No resource identifier found for attribute|error: resource .* not found|aapt2.*(error|failed)|AAPT: error", "resource-error",
     "aapt2 rejected a resource (a layout/style references something that does not exist, or a resource edit is invalid)."),
    (r"Could not decode arsc|Expected: 0x001c0001|ARSC", "arsc-decode",
     "resources.arsc uses a protection/obfuscation apktool cannot decode; try building with 'apktool b --use-aapt1' or keep resources.arsc raw."),
    (r"smali.*(error|Exception)|Could not smali file|mismatched input|extraneous input|no viable alternative", "smali-syntax",
     "A .smali file you edited has a syntax error (see the file and line in the log)."),
    (r"OutOfMemoryError|Java heap space", "out-of-memory", "apktool ran out of memory; the runner has limited RAM."),
    (r"Unsupported major.minor|UnsupportedClassVersionError", "java-version", "Wrong Java version for this apktool."),
    (r"timed out|Terminated", "timeout", "The build exceeded its time limit."),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--exit-code", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--apk")
    a = ap.parse_args()
    text = open(a.log, encoding="utf-8", errors="replace").read() if os.path.isfile(a.log) else ""
    status = {"build_succeeded": a.exit_code == 0, "exit_code": a.exit_code, "cause": None, "hint": None}
    if a.exit_code == 0 and a.apk and not (os.path.isfile(a.apk) and os.path.getsize(a.apk) > 0):
        status.update({"build_succeeded": False, "cause": "no-output", "hint": "apktool exited 0 but produced no APK"})
    elif a.exit_code != 0:
        for pat, cause, hint in PATTERNS:
            if re.search(pat, text, re.I):
                status.update({"cause": cause, "hint": hint})
                break
        else:
            status.update({"cause": "unknown", "hint": "No known pattern matched; read the end of build.log."})
        os.makedirs(a.out, exist_ok=True)
        lines = text.splitlines()
        errs = [l for l in lines if re.search(r"error|exception|fail|could not", l, re.I)][-40:]
        with open(os.path.join(a.out, "build-error.txt"), "w", encoding="utf-8") as f:
            f.write("Build FAILED (exit code %d). Cause class: %s\n%s\n\n--- error lines ---\n%s\n\n--- last 60 log lines ---\n%s\n" % (
                a.exit_code, status["cause"], status["hint"], "\n".join(errs), "\n".join(lines[-60:])))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "build-status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2)
    print(json.dumps(status))
    return 0


if __name__ == "__main__":
    sys.exit(main())
