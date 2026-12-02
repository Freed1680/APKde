import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import fix_merged_arsc as fm                                     # noqa: E402


def pool(strings, flags=0):
    """A UTF-8 string pool chunk."""
    body, offs = bytearray(), []
    for s in strings:
        offs.append(len(body))
        raw = s.encode("utf-8")
        assert len(s) < 128 and len(raw) < 128
        body += bytes([len(s), len(raw)]) + raw + b"\x00"
    while len(body) % 4:
        body += b"\x00"
    hs = 28
    starts = hs + 4 * len(strings)
    head = struct.pack("<HHIIIIII", 1, hs, starts + len(body), len(strings), 0, flags | fm.UTF8, starts, 0)
    return head + struct.pack("<%dI" % len(strings), *offs) + bytes(body)


def config(extra=b""):
    return struct.pack("<I", 28) + b"\x00" * 24 if not extra else struct.pack("<I", 28) + extra.ljust(24, b"\x00")


def type_chunk(tid, mode, entries, spec_count, cfg=None):
    """entries: {idx: ('str', key_idx, string_idx) | ('map', key_idx)}; mode: dense | sparse | compact (offset16 + compact entries)"""
    cfg = cfg or config()
    hs = 20 + len(cfg)
    blobs = {}
    for i, e in entries.items():
        if e[0] == "str" and mode == "compact":
            blobs[i] = struct.pack("<HHI", e[1], (3 << 8) | fm.E_COMPACT, e[2])
        elif e[0] == "str":
            blobs[i] = struct.pack("<HHI", 8, 0, e[1]) + struct.pack("<HBBI", 8, 0, 3, e[2])
        else:   # complex: one map item (name 0x01010000, int value 7)
            blobs[i] = struct.pack("<HHIII", 16, fm.E_COMPLEX, e[1], 0, 1) + struct.pack("<I", 0x01010000) + struct.pack("<HBBI", 8, 0, 0x10, 7)
    body, offs = bytearray(), {}
    for i in sorted(blobs):
        offs[i] = len(body)
        body += blobs[i]
    if mode == "sparse":
        flags, n = fm.T_SPARSE, len(offs)
        table = b"".join(struct.pack("<I", i | ((o // 4) << 16)) for i, o in sorted(offs.items()))
    elif mode == "compact":
        flags, n = fm.T_OFFSET16, spec_count
        arr = [offs[i] // 4 if i in offs else 0xFFFF for i in range(n)]
        table = struct.pack("<%dH" % n, *arr)
        table += b"\x00\x00" * (n % 2)
    else:
        flags, n = 0, spec_count
        table = struct.pack("<%dI" % n, *[offs.get(i, fm.NO32) for i in range(n)])
    start = hs + len(table)
    return struct.pack("<HHIBBHII", fm.TYPE, hs, start + len(body), tid, flags, 0, n, start) + cfg + table + bytes(body)


def spec_chunk(tid, n):
    return struct.pack("<HHIBBHI", fm.SPEC, 16, 16 + 4 * n, tid, 0, 0, n) + b"\x00" * (4 * n)


def build_arsc(names, mode="dense", key_flags=0, extra_config_names=()):
    """Package 0x7f with type 'string' (id 1) holding `names` (index i -> value 'v_<name>') and one complex type 'style' (id 2).
    names are written in the given order into the key pool; key_flags=SORTED marks the pool as sorted whatever the order is."""
    values = ["v_" + n for n in names]
    keys = list(names) + ["Theme.X"]
    n = len(names) + 1                                           # one gap (idx 2 missing) to test NO_ENTRY
    idxs = [i for i in range(n) if i != 2][:len(names)]
    str_entries = {idx: ("str", k, k) for k, idx in enumerate(idxs)}
    ty = type_chunk(1, mode, str_entries, n)
    ty2 = type_chunk(2, mode, {0: ("map", len(names))}, 1)
    extra = b""
    if extra_config_names:
        ent = {idx: ("str", k, k) for k, idx in enumerate(idxs[:len(extra_config_names)])}
        extra = type_chunk(1, mode, ent, n, cfg=config(b"en"))
    typepool, keypool = pool(["string", "style"]), pool(keys, key_flags)
    pkg_hs = 288
    children = typepool + keypool + spec_chunk(1, n) + ty + extra + spec_chunk(2, 1) + ty2
    name = "com.example".encode("utf-16-le").ljust(256, b"\x00")
    pkg = struct.pack("<HHII", fm.PACKAGE, pkg_hs, pkg_hs + len(children), 0x7F) + name + struct.pack("<IIIII", pkg_hs, 2, pkg_hs + len(typepool), len(keys), 0)
    gp = pool(values)
    total = 12 + len(gp) + len(pkg) + len(children)
    return struct.pack("<HHII", fm.TABLE, 12, total, 1) + gp + pkg + children


GOOD = ["google_app_id", "gcm_defaultSenderId", "google_api_key", "project_id"]


class ArscTests(unittest.TestCase):
    def test_builder_dense_is_readable_and_sorted_names_are_found(self):
        b = build_arsc(sorted(GOOD))
        rep = fm.analyze(b)
        self.assertTrue(rep["legacy_compatible"], rep)
        self.assertEqual(rep["lookups_failed"], 0)
        self.assertTrue(all(r["found_by_name"] and r["readable_by_old_android"] for n, r in rep["firebase"].items() if n in GOOD))

    def test_compact_and_sparse_are_detected(self):
        c = fm.analyze(build_arsc(sorted(GOOD), "compact"))
        self.assertEqual((c["types_offset16"], c["compact_entries"], c["legacy_compatible"]), (2, len(GOOD), False))
        s = fm.analyze(build_arsc(sorted(GOOD), "sparse"))
        self.assertEqual((s["types_sparse"], s["legacy_compatible"]), (2, False))
        self.assertFalse(any(r["readable_by_old_android"] for r in c["firebase"].values()))

    def test_sorted_flag_on_unsorted_pool_breaks_lookups_and_is_detected(self):
        names = ["zeta", "google_app_id", "alpha", "project_id", "beta", "gcm_defaultSenderId", "google_api_key"]
        rep = fm.analyze(build_arsc(names, key_flags=fm.SORTED))
        self.assertGreater(rep["lookups_failed"], 0)
        self.assertFalse(rep["legacy_compatible"])
        self.assertFalse(rep["packages"][0]["key_pool"]["actually_sorted"])

    def test_repair_all_modes_keeps_every_resource_and_fixes_lookups(self):
        names = ["zeta", "google_app_id", "alpha", "project_id", "beta", "gcm_defaultSenderId", "google_api_key"]
        for mode in ("dense", "sparse", "compact"):
            for flags in (0, fm.SORTED):
                src = build_arsc(names, mode, flags, extra_config_names=("a", "b"))
                before = fm.analyze(src)
                fixed, info, changed = fm.repair(src)
                self.assertEqual(changed, mode != "dense" or flags == fm.SORTED, (mode, flags))
                after = fm.analyze(fixed)
                self.assertTrue(after["legacy_compatible"], (mode, flags, after))
                self.assertEqual(fm.semantic_dump(src), fm.semantic_dump(fixed), (mode, flags))
                self.assertEqual(after["lookups_checked"], before["lookups_checked"])
                self.assertTrue(all(r["found_by_name"] and r["readable_by_old_android"] for n, r in after["firebase"].items() if n in names))
                self.assertEqual(struct.unpack_from("<I", fixed, 4)[0], len(fixed))

    def test_nothing_to_fix_returns_same_bytes_and_repair_is_idempotent(self):
        dense = build_arsc(sorted(GOOD))
        out, _info, changed = fm.repair(dense)
        self.assertEqual((changed, out), (False, dense))
        src = build_arsc(["z", "google_app_id", "a"], "compact", fm.SORTED)
        once, _, c1 = fm.repair(src)
        twice, _, c2 = fm.repair(once)
        self.assertEqual((c1, c2, twice), (True, False, once))

    def test_gap_and_complex_entries_survive(self):
        src = build_arsc(sorted(GOOD), "compact")
        fixed, _info, _ = fm.repair(src)
        t = fm.Table(fixed)
        ty = [x for x in t.packages[0].types if x.id == 1][0]
        self.assertNotIn(2, ty.entries)                      # the gap is still a gap
        self.assertEqual(sorted(ty.entries), [0, 1, 3, 4][:len(GOOD)])
        cx = [x for x in t.packages[0].types if x.id == 2][0].entries[0]
        self.assertTrue(cx["complex"])

    def test_cli_on_apk_writes_arsc_only_when_verified(self):
        d = tempfile.mkdtemp()
        apk, out, js = os.path.join(d, "a.apk"), os.path.join(d, "fixed.arsc"), os.path.join(d, "r.json")
        with zipfile.ZipFile(apk, "w") as z:
            z.writestr("resources.arsc", build_arsc(["z", "google_app_id", "a", "project_id"], "compact", fm.SORTED))
        self.assertEqual(fm.main([apk, "--check"]), 1)
        self.assertEqual(fm.main([apk, "--out-arsc", out, "--json", js]), 0)
        with open(out, "rb") as f:
            self.assertTrue(fm.analyze(f.read())["legacy_compatible"])
        with open(js) as f:
            rep = json.load(f)
        self.assertTrue(rep["same_resources"])
        self.assertEqual(fm.main([out, "--check"]), 0)
        self.assertEqual(fm.main([out, "--out-arsc", os.path.join(d, "again.arsc")]), 3)
        self.assertFalse(os.path.exists(os.path.join(d, "again.arsc")))

    def test_garbage_is_an_error_not_a_crash(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "bad.arsc")
        with open(p, "wb") as f:
            f.write(b"not an arsc at all")
        self.assertEqual(fm.main([p, "--check"]), 2)


class WorkflowFileTests(unittest.TestCase):
    def test_fix_workflow_parses_and_inputs_only_in_job_env(self):
        import yaml
        path = os.path.join(REPO, ".github", "workflows", "fix-merged-apk.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        wf = yaml.safe_load(text)
        self.assertIn("workflow_dispatch", wf.get("on", wf.get(True)))
        for must in ("scripts/fix_merged_arsc.py", "--check", "aapt2", "uber-apk-signer", "hashFiles("):
            self.assertIn(must, text)
        lines = [l for l in text.splitlines() if "${{ inputs." in l]
        self.assertTrue(lines)
        self.assertTrue(all(l.strip().startswith(("FILE:", "TAG:", "OUT_NAME:")) for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
