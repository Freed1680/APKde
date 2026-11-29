"""Compare every DEX of two packages (classes.dex, classes2.dex, ... and any other *.dex).

Four kinds of difference are kept apart:
  structural  - which DEX files exist, their size / SHA-256 / header / counts
  class       - classes added, removed, changed, or moved to another DEX file
  method      - methods added, removed or changed inside a changed class
  byte_level  - where the raw bytes of a same-named DEX start to differ
A DEX whose raw hash differs but whose classes are all identical is reported as such (re-packing / reordering)."""
from collections import defaultdict

from . import util
from .apkdiff import byte_diff
from .dex import DexError, DexFile
from .util import log


class LoadedDex:
    def __init__(self, name, size, sha, dex=None, classes=None, error=None):
        self.name, self.size, self.sha, self.dex, self.classes, self.error = name, size, sha, dex, classes or [], error


def load_all_dex(pkg):
    """Parse every DEX in a package.  A DEX that cannot be parsed is kept (with .error) instead of aborting."""
    out = []
    for name in pkg.dex_names():
        data = pkg.read(name)
        if data is None:
            out.append(LoadedDex(name, pkg.size(name) or 0, None, error="unreadable"))
            continue
        try:
            dex = DexFile(data, name)
            out.append(LoadedDex(name, len(data), dex.sha256, dex, dex.classes()))
        except (DexError, ValueError, OverflowError) as e:
            log.warning("%s: %s is not a valid DEX: %s", pkg.label, name, e)
            pkg.issue("error", "bad-dex", f"malformed DEX: {e}", name)
            out.append(LoadedDex(name, len(data), util.sha256(data), error=str(e)))
    return out


def class_map(loaded):
    """descriptor -> DexClass (first definition wins); also returns descriptors defined more than once."""
    m, dups = {}, defaultdict(list)
    for ld in loaded:
        for c in ld.classes:
            if c.descriptor in m:
                dups[c.descriptor].append(ld.name)
            else:
                m[c.descriptor] = c
    return m, dict(dups)


def _method_changes(ca, cb):
    ma = {m.key: m for m in ca.methods}
    mb = {m.key: m for m in cb.methods}
    added = sorted(k for k in mb if k not in ma)
    removed = sorted(k for k in ma if k not in mb)
    changed = []
    for k in sorted(set(ma) & set(mb)):
        x, y = ma[k], mb[k]
        reasons = []
        if x.access != y.access:
            reasons.append("access 0x%x -> 0x%x" % (x.access, y.access))
        if x.has_code != y.has_code:
            reasons.append("code added" if y.has_code else "code removed")
        elif x.code_hash != y.code_hash:
            reasons.append("instructions differ")
        if reasons:
            changed.append({"method": k, "reasons": reasons, "insns_a": x.ninsn, "insns_b": y.ninsn})
    return added, removed, changed


def compare_dex(pa, pb, la=None, lb=None):
    la = la if la is not None else load_all_dex(pa)
    lb = lb if lb is not None else load_all_dex(pb)
    A = {d.name: d for d in la}
    B = {d.name: d for d in lb}
    files = []
    byte_level = {}
    for name in sorted(set(A) | set(B), key=lambda n: (len(n), n)):
        a, b = A.get(name), B.get(name)
        rec = {"name": name}
        for tag, d in (("a", a), ("b", b)):
            if d:
                rec["size_" + tag] = d.size
                rec["sha256_" + tag] = d.sha
                if d.error:
                    rec["error_" + tag] = d.error
                if d.dex:
                    rec["classes_" + tag] = len(d.classes)
                    rec["methods_" + tag] = d.dex.counts["methods"]
                    rec["version_" + tag] = d.dex.header["version"]
                    rec["integrity_ok_" + tag] = bool(d.dex.header["checksum_ok"] and d.dex.header["signature_ok"])
        if a and not b:
            rec["status"] = "removed"
        elif b and not a:
            rec["status"] = "added"
        elif a.sha == b.sha:
            rec["status"] = "same"
        else:
            rec["status"] = "changed"
            da, db = pa.read(name), pb.read(name)
            if da is not None and db is not None and len(da) <= 64 * 1024 * 1024 and len(db) <= 64 * 1024 * 1024:
                byte_level[name] = byte_diff(da, db)
        files.append(rec)

    ca, dupa = class_map(la)
    cb, dupb = class_map(lb)
    added = sorted(set(cb) - set(ca))
    removed = sorted(set(ca) - set(cb))
    changed, moved, same = [], [], 0
    method_diff = {}
    tot_added = tot_removed = tot_changed = 0
    for desc in sorted(set(ca) & set(cb)):
        x, y = ca[desc], cb[desc]
        if x.error or y.error:
            changed.append({"class": x.name, "dex_a": x.dex_name, "dex_b": y.dex_name,
                            "reasons": ["class could not be fully parsed: %s" % (x.error or y.error)]})
            continue
        if x.signature() == y.signature():
            same += 1
            if x.dex_name != y.dex_name:
                moved.append({"class": x.name, "dex_a": x.dex_name, "dex_b": y.dex_name})
            continue
        reasons = []
        if x.access != y.access:
            reasons.append("class access 0x%x -> 0x%x" % (x.access, y.access))
        if x.superclass != y.superclass:
            reasons.append("superclass %s -> %s" % (x.superclass, y.superclass))
        if x.interfaces != y.interfaces:
            reasons.append("interfaces changed")
        if sorted(x.fields) != sorted(y.fields):
            reasons.append("fields changed")
        madd, mrem, mchg = _method_changes(x, y)
        if madd or mrem or mchg:
            reasons.append("methods: +%d -%d ~%d" % (len(madd), len(mrem), len(mchg)))
            method_diff[x.name] = {"added": madd, "removed": mrem, "changed": mchg}
            tot_added += len(madd)
            tot_removed += len(mrem)
            tot_changed += len(mchg)
        rec = {"class": x.name, "dex_a": x.dex_name, "dex_b": y.dex_name, "reasons": reasons or ["signature differs"]}
        if x.dex_name != y.dex_name:
            rec["moved"] = True
        changed.append(rec)

    # raw-hash-different DEX files whose classes are all identical (reordered / re-packed)
    sem_equal = []
    for rec in files:
        if rec["status"] != "changed":
            continue
        n = rec["name"]
        ids_a = {c.descriptor: c.signature() for c in A[n].classes if not c.error}
        ids_b = {c.descriptor: c.signature() for c in B[n].classes if not c.error}
        if A[n].dex and B[n].dex and ids_a == ids_b and len(ids_a) == len(A[n].classes) == len(B[n].classes):
            sem_equal.append(n)
            rec["semantic_note"] = "raw bytes differ but every class and every method is identical (re-pack / pool reordering)"

    def pkgs(cm):
        d = defaultdict(int)
        for c in cm.values():
            d[c.package] += 1
        return d
    pa_, pb_ = pkgs(ca), pkgs(cb)
    pkg_added = sorted(set(pb_) - set(pa_))
    pkg_removed = sorted(set(pa_) - set(pb_))
    pkg_delta = sorted(({"package": p, "classes_a": pa_.get(p, 0), "classes_b": pb_.get(p, 0)}
                        for p in set(pa_) | set(pb_) if pa_.get(p, 0) != pb_.get(p, 0)),
                       key=lambda r: -abs(r["classes_b"] - r["classes_a"]))

    def cap_(x):
        v, t = util.cap(x)
        return {"count": len(x), "items": v, "truncated": t}
    return {
        "structural": {
            "dex_added": [r["name"] for r in files if r["status"] == "added"],
            "dex_removed": [r["name"] for r in files if r["status"] == "removed"],
            "dex_changed": [r["name"] for r in files if r["status"] == "changed"],
            "dex_same": [r["name"] for r in files if r["status"] == "same"],
            "files": files,
            "total_classes": {"a": len(ca), "b": len(cb)},
            "total_methods": {"a": sum(len(c.methods) for c in ca.values()), "b": sum(len(c.methods) for c in cb.values())},
            "duplicate_class_definitions": {"a": dupa, "b": dupb},
        },
        "class": {
            "added": cap_([{"class": cb[d].name, "dex": cb[d].dex_name} for d in added]),
            "removed": cap_([{"class": ca[d].name, "dex": ca[d].dex_name} for d in removed]),
            "changed": cap_(changed),
            "moved_between_dex": cap_(moved),
            "unchanged_count": same,
            "packages_added": pkg_added,
            "packages_removed": pkg_removed,
            "package_class_count_delta": pkg_delta[:500],
        },
        "method": {
            "added_total": tot_added, "removed_total": tot_removed, "changed_total": tot_changed,
            "by_class": dict(list(method_diff.items())[:util.MAX_LIST]),
            "by_class_truncated": len(method_diff) > util.MAX_LIST,
            "note": "Methods of classes that were added or removed as a whole are not listed here; see class.added/removed.",
        },
        "byte_level": byte_level,
        "raw_hash_differs_but_classes_identical": sem_equal,
        "not_compared": "annotations, static initial values and debug info are not part of the class signature",
    }
