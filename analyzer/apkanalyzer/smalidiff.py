"""Method / instruction level comparison of two apktool-decoded trees (smali/, smali_classes2/, ...).

The smali text comes from apktool (which embeds baksmali) - the GitHub workflow decodes both APKs and calls this.
Comparison is per class and per method; line-number and prologue directives are ignored so that a changed
debug line table does not look like a code change."""
import difflib
import os
import re

from . import util

IGNORE = re.compile(r"^\s*(\.line\b|\.prologue\b|\.source\b|#)")
METHOD_RE = re.compile(r"^\.method\s+(.*)$")


def smali_dirs(root):
    return sorted(d for d in os.listdir(root) if d == "smali" or re.fullmatch(r"smali_classes\d+", d)
                  or re.fullmatch(r"smali_.+", d)) if os.path.isdir(root) else []


def scan_classes(root):
    """class name (dotted) -> (relative file path, smali dir name)."""
    out = {}
    for sd in smali_dirs(root):
        base = os.path.join(root, sd)
        for dp, _dn, files in os.walk(base):
            for fn in files:
                if fn.endswith(".smali"):
                    rel = os.path.relpath(os.path.join(dp, fn), base).replace(os.sep, "/")
                    out.setdefault(rel[:-6].replace("/", "."), (os.path.join(sd, rel).replace(os.sep, "/"), sd))
    return out


def parse_methods(text):
    """-> (header lines outside methods, {method key: normalised body lines})"""
    methods, header, cur, key = {}, [], None, None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = METHOD_RE.match(line)
        if m and cur is None:
            key = m.group(1).split()[-1]
            cur = []
            continue
        if line.startswith(".end method"):
            if cur is not None:
                methods[key] = cur
            cur, key = None, None
            continue
        if IGNORE.match(line) or not line.strip():
            continue
        (cur if cur is not None else header).append(line.strip())
    return header, methods


def compare_trees(root_a, root_b, diff_lines=60, max_class_diffs=200):
    ca, cb = scan_classes(root_a), scan_classes(root_b)
    added = sorted(set(cb) - set(ca))
    removed = sorted(set(ca) - set(cb))
    changed, moved, same = [], [], 0
    shown = 0
    for name in sorted(set(ca) & set(cb)):
        pa, pb = os.path.join(root_a, *ca[name][0].split("/")), os.path.join(root_b, *cb[name][0].split("/"))
        try:
            ta = open(pa, encoding="utf-8", errors="replace").read()
            tb = open(pb, encoding="utf-8", errors="replace").read()
        except OSError as e:
            changed.append({"class": name, "error": str(e)})
            continue
        ha, ma = parse_methods(ta)
        hb, mb = parse_methods(tb)
        if ha == hb and ma == mb:
            same += 1
            if ca[name][1] != cb[name][1]:
                moved.append({"class": name, "dir_a": ca[name][1], "dir_b": cb[name][1]})
            continue
        madd = sorted(set(mb) - set(ma))
        mrem = sorted(set(ma) - set(mb))
        mchg = []
        for k in sorted(set(ma) & set(mb)):
            if ma[k] != mb[k]:
                rec = {"method": k, "instructions_a": len(ma[k]), "instructions_b": len(mb[k])}
                if shown < max_class_diffs:
                    d = list(difflib.unified_diff(ma[k], mb[k], "a", "b", lineterm="", n=1))
                    rec["diff"] = d[:diff_lines]
                    rec["diff_truncated"] = len(d) > diff_lines
                mchg.append(rec)
        shown += 1
        changed.append({"class": name, "header_changed": ha != hb, "methods_added": madd, "methods_removed": mrem,
                        "methods_changed": mchg})

    def cap_(x):
        v, t = util.cap(x)
        return {"count": len(x), "items": v, "truncated": t}
    return {"a_root": root_a, "b_root": root_b, "classes_a": len(ca), "classes_b": len(cb),
            "added": cap_(added), "removed": cap_(removed), "changed": cap_(changed), "moved_between_smali_dirs": cap_(moved),
            "unchanged_count": same,
            "note": "line-number / prologue / comment lines are ignored; register renumbering by a different apktool or baksmali version "
                    "can show as instruction changes"}
