"""Structure comparison of two packages (APK, ZIP with extracted DEX, directory).

A file is "changed" only when its SHA-256 differs.  A different SIZE is never used as proof that code changed:
size is reported next to the hash, and for DEX files the verdict about code comes from dexdiff (classes and
methods).  Byte-level evidence (first differing offset, number of differing bytes) is added for changed files."""
import difflib
import re

from . import util
from .package import category

TEXT_EXT = (".xml", ".json", ".properties", ".cfg", ".conf", ".ini", ".txt", ".yml", ".yaml", ".plist", ".html", ".js", ".smali")
BYTE_DIFF_LIMIT = 64 * 1024 * 1024
TEXT_DIFF_LIMIT = 256 * 1024
SIGNING_RE = re.compile(r"^META-INF/[^/]+\.(SF|RSA|DSA|EC|MF)$", re.I)


def byte_diff(a: bytes, b: bytes) -> dict:
    """First differing offset, common prefix/suffix, and (same-size files) the number of differing bytes."""
    n = min(len(a), len(b))
    block = 4096
    first = n
    i = 0
    while i < n:
        j = min(i + block, n)
        if a[i:j] != b[i:j]:
            k = i
            while a[k] == b[k]:
                k += 1
            first = k
            break
        i = j
    suffix = 0
    max_suffix = n - first
    while suffix < max_suffix and a[len(a) - 1 - suffix] == b[len(b) - 1 - suffix]:
        suffix += 1
    out = {"first_diff_offset": first if (first < n or len(a) != len(b)) else None,
           "common_prefix_bytes": first, "common_suffix_bytes": suffix,
           "size_a": len(a), "size_b": len(b)}
    if len(a) == len(b):
        diff = 0
        for s in range(0, n, block):
            ba, bb = a[s:s + block], b[s:s + block]
            if ba != bb:
                diff += sum(1 for x, y in zip(ba, bb) if x != y)
        out["differing_bytes"] = diff
    return out


def _text_diff(a: bytes, b: bytes, name, lines=40):
    try:
        ta = a.decode("utf-8").splitlines()
        tb = b.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None
    d = list(difflib.unified_diff(ta, tb, "a/" + name, "b/" + name, lineterm="", n=1))
    return {"lines_shown": min(len(d), lines), "lines_total": len(d), "diff": d[:lines]}


def compare_structure(pa, pb, with_evidence=True):
    names = sorted(set(pa.names()) | set(pb.names()))
    entries = []
    summary = {"added": 0, "removed": 0, "changed": 0, "same": 0, "unreadable": 0}
    by_cat = {}
    for name in names:
        in_a, in_b = pa.has(name), pb.has(name)
        rec = {"name": name, "category": category(name)}
        if in_a:
            rec["size_a"] = pa.size(name)
            rec["sha256_a"] = pa.sha256(name)
        if in_b:
            rec["size_b"] = pb.size(name)
            rec["sha256_b"] = pb.sha256(name)
        if in_a and not in_b:
            rec["status"] = "removed"
        elif in_b and not in_a:
            rec["status"] = "added"
        elif rec["sha256_a"] is None or rec["sha256_b"] is None:
            rec["status"] = "unreadable"
            rec["note"] = "one side could not be read (corrupt entry or over the size limit); see errors"
        elif rec["sha256_a"] == rec["sha256_b"]:
            rec["status"] = "same"
        else:
            rec["status"] = "changed"
            rec["size_changed"] = rec["size_a"] != rec["size_b"]
            if not rec["size_changed"]:
                rec["note"] = "same size, different content (hash differs)"
            if SIGNING_RE.match(name):
                rec["note"] = "signing metadata: expected to differ when an APK is re-signed; not a code change by itself"
            if rec["category"] in ("dex", "dex-other"):
                rec["code_verdict"] = "see dex-diff.json: only classes/methods decide whether code changed"
            if with_evidence and rec["size_a"] <= BYTE_DIFF_LIMIT and rec["size_b"] <= BYTE_DIFF_LIMIT:
                da, db = pa.read(name), pb.read(name)
                if da is not None and db is not None:
                    rec["byte_diff"] = byte_diff(da, db)
                    if name.lower().endswith(TEXT_EXT) and len(da) <= TEXT_DIFF_LIMIT and len(db) <= TEXT_DIFF_LIMIT:
                        td = _text_diff(da, db, name)
                        if td:
                            rec["text_diff"] = td
        summary[rec["status"]] += 1
        c = by_cat.setdefault(rec["category"], {"added": 0, "removed": 0, "changed": 0, "same": 0, "unreadable": 0})
        c[rec["status"]] += 1
        entries.append(rec)
    dup_a, dup_b = pa.duplicates(), pb.duplicates()
    listed, truncated = util.cap(entries)
    return {
        "a": {"path": pa.path, "kind": pa.kind, "entries": len(pa.names())},
        "b": {"path": pb.path, "kind": pb.kind, "entries": len(pb.names())},
        "summary": summary,
        "by_category": by_cat,
        "added": [e["name"] for e in entries if e["status"] == "added"],
        "removed": [e["name"] for e in entries if e["status"] == "removed"],
        "changed": [e["name"] for e in entries if e["status"] == "changed"],
        "same_count": summary["same"],
        "duplicate_entries": {"a": dup_a, "b": dup_b},
        "issues": {"a": pa.issues, "b": pb.issues},
        "entries": listed,
        "entries_truncated": truncated,
    }
