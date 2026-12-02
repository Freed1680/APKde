#!/usr/bin/env python3
"""Make the resources.arsc of a MERGED single APK readable by every Android version it was lowered to (minSdk), and prove it.

Why: the original base APK of this game was built with minSdk 32, so aapt2 wrote its resource table in the compact form that
only Android 12L (API 32) and newer can read (type chunks with FLAG_OFFSET16 / FLAG_SPARSE and 8-byte "compact" entries).
Merge Splits lowers minSdk (e.g. to 21) so the APK installs on an older Android, but the resource table is left as it was.
An older Android then reads garbage from it: lookups such as getIdentifier("google_app_id", "string", pkg) return 0, so
FirebaseInitProvider logs "Default FirebaseApp failed to initialize because no default options were found" and the game
dies in Main with "Default FirebaseApp is not initialized".

What this script does (and nothing else; every other byte of resources.arsc is copied unchanged):
  1. type chunks that use FLAG_SPARSE / FLAG_OFFSET16 / compact entries are rewritten in the classic dense form
     (32-bit offsets, 16-byte entries). Resource ids, names, configs and values stay identical.
  2. the SORTED flag is cleared on the type-name and key-name string pools. A pool that carries that flag is searched by
     binary search by the platform; if the strings are not really in that order (a merge that appended names does that),
     names such as google_app_id are not found. Without the flag the platform searches linearly, which is always right.

usage:
  fix_merged_arsc.py APK [--out-arsc FILE] [--json FILE] [--check]
    --out-arsc FILE   write the repaired resources.arsc to FILE (only when something had to change)
    --check           exit 1 if the table is NOT readable by Android < 12L (no file is written)
exit: 0 ok (with --out-arsc: repaired file written) | 1 check/verification failed | 2 error | 3 nothing to fix (no file written)
"""
import argparse
import json
import struct
import sys
import zipfile

TABLE, POOL, PACKAGE, TYPE, SPEC = 0x0002, 0x0001, 0x0200, 0x0201, 0x0202
SORTED, UTF8 = 0x1, 0x100
T_SPARSE, T_OFFSET16 = 0x1, 0x2
E_COMPLEX, E_COMPACT = 0x1, 0x8
NO32 = 0xFFFFFFFF
TYPE_STRING = 0x03
FIREBASE_NAMES = ("google_app_id", "gcm_defaultSenderId", "google_api_key", "google_storage_bucket",
                  "firebase_database_url", "project_id")


class ArscError(Exception):
    pass


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def chunks(b, start, end):
    """Yield (type, headerSize, size, offset) of the chunks that follow each other in b[start:end]."""
    o = start
    while o + 8 <= end:
        t, hs, sz = struct.unpack_from("<HHI", b, o)
        if hs < 8 or sz < hs or o + sz > end:
            raise ArscError("bad chunk at offset %d (type 0x%x, header %d, size %d)" % (o, t, hs, sz))
        yield t, hs, sz, o
        o += sz


def _len8(b, p):
    n = b[p]
    p += 1
    if n & 0x80:
        n = ((n & 0x7F) << 8) | b[p]
        p += 1
    return n, p


def _len16(b, p):
    n = u16(b, p)
    p += 2
    if n & 0x8000:
        n = ((n & 0x7FFF) << 16) | u16(b, p)
        p += 2
    return n, p


class Pool:
    def __init__(self, b, off):
        t, hs, sz, n, _styles, flags, sstart, _ystart = struct.unpack_from("<HHIIIIII", b, off)
        if t != POOL:
            raise ArscError("expected a string pool at offset %d, found type 0x%x" % (off, t))
        self.off, self.size, self.n, self.flags = off, sz, n, flags
        offs = struct.unpack_from("<%dI" % n, b, off + hs)
        self.strings = []
        try:
            for o in offs:
                p = off + sstart + o
                if flags & UTF8:
                    _chars, p = _len8(b, p)
                    nbytes, p = _len8(b, p)
                    self.strings.append(bytes(b[p:p + nbytes]).decode("utf-8", "replace"))
                else:
                    nchars, p = _len16(b, p)
                    self.strings.append(bytes(b[p:p + 2 * nchars]).decode("utf-16-le", "replace"))
        except IndexError:
            raise ArscError("string pool at offset %d is cut off" % off)

    def is_sorted(self):
        s = self.strings
        return all(s[i] <= s[i + 1] for i in range(len(s) - 1))

    def index_of(self, name):
        """What ResStringPool::indexOfString does: binary search when the SORTED flag is set, else a linear search."""
        if self.flags & SORTED:
            lo, hi = 0, self.n - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                s = self.strings[mid]
                if s == name:
                    return mid
                if s < name:
                    lo = mid + 1
                else:
                    hi = mid - 1
            return -1
        for i, s in enumerate(self.strings):
            if s == name:
                return i
        return -1


def read_entry(b, p):
    size, flags = struct.unpack_from("<HH", b, p)
    if flags & E_COMPACT:                       # key16, flags (high byte = data type), 32-bit data
        return {"p": p, "compact": True, "complex": False, "key": size, "flags": flags, "dtype": flags >> 8,
                "data": u32(b, p + 4), "length": 8}
    key = u32(b, p + 4)
    if flags & E_COMPLEX:                       # header(16: size, flags, key, parent, count) + count * (name, Res_value)
        count = u32(b, p + 12)
        return {"p": p, "compact": False, "complex": True, "key": key, "flags": flags, "length": size + count * 12}
    return {"p": p, "compact": False, "complex": False, "key": key, "flags": flags, "dtype": b[p + size + 3],
            "data": u32(b, p + size + 4), "length": size + u16(b, p + size)}


class TypeChunk:
    def __init__(self, b, off):
        _t, hs, size = struct.unpack_from("<HHI", b, off)
        self.off, self.hs, self.size = off, hs, size
        self.id, self.flags, _res, self.entry_count, self.entries_start = struct.unpack_from("<BBHII", b, off + 8)
        cfg_size = u32(b, off + 20)
        self.default_config = not any(b[off + 24:off + 20 + cfg_size])
        base, pos, present = off + self.entries_start, off + hs, {}
        if self.flags & T_SPARSE:
            for i in range(self.entry_count):
                v = u32(b, pos + 4 * i)
                present[v & 0xFFFF] = base + (v >> 16) * 4
        elif self.flags & T_OFFSET16:
            for i in range(self.entry_count):
                v = u16(b, pos + 2 * i)
                if v != 0xFFFF:
                    present[i] = base + v * 4
        else:
            for i in range(self.entry_count):
                v = u32(b, pos + 4 * i)
                if v != NO32:
                    present[i] = base + v
        self.entries = {i: read_entry(b, p) for i, p in present.items()}
        self.compact = sum(1 for e in self.entries.values() if e["compact"])
        self.needs_expand = bool(self.flags & (T_SPARSE | T_OFFSET16)) or self.compact > 0


class Package:
    def __init__(self, b, off):
        _t, self.hs, self.size = struct.unpack_from("<HHI", b, off)
        self.off = off
        self.id = u32(b, off + 8)
        self.name = bytes(b[off + 12:off + 268]).decode("utf-16-le", "replace").split("\x00")[0]
        self.type_pool_off, self.key_pool_off = u32(b, off + 268), u32(b, off + 276)
        self.type_pool = Pool(b, off + self.type_pool_off)
        self.key_pool = Pool(b, off + self.key_pool_off)
        self.types, self.spec_counts = [], {}
        for t, _hs, _sz, co in chunks(b, off + self.hs, off + self.size):
            if t == SPEC:
                self.spec_counts[b[co + 8]] = u32(b, co + 12)
            elif t == TYPE:
                self.types.append(TypeChunk(b, co))


class Table:
    def __init__(self, b):
        if len(b) < 12:
            raise ArscError("resources.arsc is too short")
        t, self.hs, self.size, _n = struct.unpack_from("<HHII", b, 0)
        if t != TABLE or self.size > len(b):
            raise ArscError("not a resources.arsc (type 0x%x, size %d of %d bytes)" % (t, self.size, len(b)))
        self.global_pool, self.packages = None, []
        for ct, _hs, _sz, co in chunks(b, self.hs, self.size):
            if ct == POOL and self.global_pool is None:
                self.global_pool = Pool(b, co)
            elif ct == PACKAGE:
                self.packages.append(Package(b, co))
        if self.global_pool is None or not self.packages:
            raise ArscError("resources.arsc has no string pool or no package")


# ---------------------------------------------------------------------------------------------------------------- analysis
def analyze(b):
    """Describe the table and emulate how an Android older than 12L resolves names (needs classic types + working pools)."""
    tab = Table(b)
    rep = {"arsc_size": len(b), "packages": [], "types_sparse": 0, "types_offset16": 0, "compact_entries": 0,
           "lookups_checked": 0, "lookups_failed": 0, "lookups_failed_sample": [], "firebase": {}}
    for p in tab.packages:
        pr = {"id": "0x%02x" % p.id, "name": p.name, "type_chunks": len(p.types)}
        for label, pool in (("type_pool", p.type_pool), ("key_pool", p.key_pool)):
            pr[label] = {"count": pool.n, "sorted_flag": bool(pool.flags & SORTED), "actually_sorted": pool.is_sorted()}
        by_key = {}
        for ty in p.types:
            rep["types_sparse"] += 1 if ty.flags & T_SPARSE else 0
            rep["types_offset16"] += 1 if ty.flags & T_OFFSET16 else 0
            rep["compact_entries"] += ty.compact
            for idx, e in ty.entries.items():
                by_key.setdefault((ty.id, e["key"]), set()).add(idx)
        seen = set()
        for ty in p.types:
            for idx, e in ty.entries.items():
                if (ty.id, idx) in seen:
                    continue
                seen.add((ty.id, idx))
                tname, kname = p.type_pool.strings[ty.id - 1], p.key_pool.strings[e["key"]]
                ti, ki = p.type_pool.index_of(tname), p.key_pool.index_of(kname)
                rep["lookups_checked"] += 1
                if idx not in by_key.get((ti + 1, ki), ()):
                    rep["lookups_failed"] += 1
                    if len(rep["lookups_failed_sample"]) < 20:
                        rep["lookups_failed_sample"].append("%s/%s" % (tname, kname))
        rep["packages"].append(pr)
    rep["firebase"] = firebase_report(tab)
    rep["legacy_compatible"] = (rep["types_sparse"] == 0 and rep["types_offset16"] == 0 and rep["compact_entries"] == 0
                                and rep["lookups_failed"] == 0)
    return rep


def firebase_report(tab):
    """For each Firebase/Google-services string: can an old platform find it by name and read its default value?"""
    out = {}
    p = tab.packages[0]
    ti = p.type_pool.index_of("string")
    for name in FIREBASE_NAMES:
        ki = p.key_pool.index_of(name)
        r = {"found_by_name": False, "readable_by_old_android": False}
        if ti >= 0 and ki >= 0:
            for ty in p.types:
                if ty.id != ti + 1:
                    continue
                for idx, e in ty.entries.items():
                    if e["key"] == ki:
                        r["found_by_name"] = True
                        r["id"] = "0x%02x%02x%04x" % (p.id, ty.id, idx)
                        if ty.default_config and not e["complex"] and e.get("dtype") == TYPE_STRING:
                            r["value_length"] = len(tab.global_pool.strings[e["data"]])
                            r["readable_by_old_android"] = not (ty.flags & (T_SPARSE | T_OFFSET16) or e["compact"])
        out[name] = r
    return out


def semantic_dump(b):
    """Everything the platform can observe, independent of how the entries are encoded."""
    tab = Table(b)
    d = {}
    for p in tab.packages:
        for ty in p.types:
            cfg = bytes(b[ty.off + 20:ty.off + ty.hs]).hex()
            for idx, e in ty.entries.items():
                name = p.key_pool.strings[e["key"]]
                if e["complex"]:
                    body = ("complex", e["flags"] & 7, bytes(b[e["p"] + 8:e["p"] + e["length"]]).hex())
                else:
                    body = ("simple", e["flags"] & 7, e["dtype"], e["data"])
                d[(p.id, ty.id, cfg, idx)] = (name,) + body
    return d


# ------------------------------------------------------------------------------------------------------------------ repair
def full_entry(b, e):
    if e["compact"]:
        return struct.pack("<HHI", 8, e["flags"] & 7, e["key"]) + struct.pack("<HBBI", 8, 0, e["dtype"], e["data"])
    return bytes(b[e["p"]:e["p"] + e["length"]])


def expand_type(b, ty, spec_count):
    n = max(spec_count, (max(ty.entries) + 1) if ty.entries else 0)
    blob, offs = bytearray(), []
    for i in range(n):
        e = ty.entries.get(i)
        if e is None:
            offs.append(NO32)
            continue
        offs.append(len(blob))
        blob += full_entry(b, e)
    head = bytearray(b[ty.off:ty.off + ty.hs])
    new_start = ty.hs + 4 * n
    struct.pack_into("<I", head, 4, new_start + len(blob))
    head[9] = ty.flags & ~(T_SPARSE | T_OFFSET16) & 0xFF
    struct.pack_into("<II", head, 12, n, new_start)
    return bytes(head) + struct.pack("<%dI" % n, *offs) + bytes(blob)


def repair(b):
    """Return (new_bytes, info). new_bytes is b itself when nothing had to change."""
    tab = Table(b)
    info = {"types_expanded": 0, "entries_expanded": 0, "pools_unsorted_flag_cleared": []}
    out = bytearray(b[:tab.hs])
    for ct, _hs, csz, co in chunks(b, tab.hs, tab.size):
        if ct != PACKAGE:
            out += b[co:co + csz]
            continue
        p = next(x for x in tab.packages if x.off == co)
        head, body = bytearray(b[co:co + p.hs]), bytearray()
        for t, _h, sz, o in chunks(b, co + p.hs, co + p.size):
            raw = bytearray(b[o:o + sz])
            if t == POOL and o in (co + p.type_pool_off, co + p.key_pool_off):
                flags = u32(raw, 16)
                if flags & SORTED:
                    pool = p.type_pool if o == co + p.type_pool_off else p.key_pool
                    info["pools_unsorted_flag_cleared"].append(
                        {"package": p.name, "pool": "type" if pool is p.type_pool else "key",
                         "strings_really_sorted": pool.is_sorted()})
                    struct.pack_into("<I", raw, 16, flags & ~SORTED)
            elif t == TYPE:
                ty = next(x for x in p.types if x.off == o)
                if ty.needs_expand:
                    raw = bytearray(expand_type(b, ty, p.spec_counts.get(ty.id, 0)))
                    info["types_expanded"] += 1
                    info["entries_expanded"] += len(ty.entries)
            body += raw
        struct.pack_into("<I", head, 4, len(head) + len(body))
        out += head + body
    out += b[tab.size:]
    struct.pack_into("<I", out, 4, len(out) - (len(b) - tab.size))
    changed = bool(info["types_expanded"] or info["pools_unsorted_flag_cleared"])
    return (bytes(out) if changed else b), info, changed


def read_arsc(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            return z.read("resources.arsc")
    with open(path, "rb") as f:
        return f.read()


def show(label, rep):
    print("%s: types sparse=%d offset16=%d, compact entries=%d, name lookups failed %d of %d -> %s" % (
        label, rep["types_sparse"], rep["types_offset16"], rep["compact_entries"], rep["lookups_failed"],
        rep["lookups_checked"], "OK for Android < 12L" if rep["legacy_compatible"] else "NOT readable by Android < 12L"))
    for p in rep["packages"]:
        print("  package %s %s: type pool %s, key pool %s" % (p["id"], p["name"], p["type_pool"], p["key_pool"]))
    for n, r in rep["firebase"].items():
        print("  string/%-24s found=%s readable_by_old_android=%s %s" % (n, r["found_by_name"], r["readable_by_old_android"], r.get("id", "")))
    if rep["lookups_failed_sample"]:
        print("  not found by name (sample): %s" % ", ".join(rep["lookups_failed_sample"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apk")
    ap.add_argument("--out-arsc")
    ap.add_argument("--json")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    try:
        before_bytes = read_arsc(a.apk)
        before = analyze(before_bytes)
        show("before", before)
        report = {"before": before}
        code = 0
        if a.check:
            code = 0 if before["legacy_compatible"] else 1
        elif a.out_arsc:
            fixed, info, changed = repair(before_bytes)
            report["repair"] = info
            if not changed:
                print("nothing to fix: no compact/sparse types and no SORTED flag on the name pools")
                code = 3
            else:
                after = analyze(fixed)
                show("after ", after)
                report["after"] = after
                same = semantic_dump(before_bytes) == semantic_dump(fixed)
                report["same_resources"] = same
                print("repair: %d type chunk(s) rewritten (%d entries), SORTED flag cleared on %d pool(s); every resource id/name/value identical: %s" % (
                    info["types_expanded"], info["entries_expanded"], len(info["pools_unsorted_flag_cleared"]), same))
                if not same or not after["legacy_compatible"] or not all(r["readable_by_old_android"] for r in after["firebase"].values() if r["found_by_name"]):
                    print("::error::verification of the repaired resources.arsc failed - no file written", file=sys.stderr)
                    code = 1
                else:
                    with open(a.out_arsc, "wb") as f:
                        f.write(fixed)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2)
        return code
    except (ArscError, KeyError, IndexError, struct.error, OSError, zipfile.BadZipFile) as e:
        print("fix_merged_arsc: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
