import os, shutil, struct, subprocess, unittest
from helpers import *
from elfbuilder import *
from apkanalyzer.jni import (analyze_library, decode_jni_symbol, jni_symbol, mangle, DexNativeIndex, split_descriptors,
                             find_native_tables)
from apkanalyzer.elfinfo import Elf, ElfError, decode_aps2
from apkanalyzer.analyze import _native
from apkanalyzer.dex import DexFile

CLS = "com/example/game/FloatMenu"
METHODS = [("nativeInit", "()V"), ("nativeAdd", "(I)I")]


def float_menu_index():
    return DexNativeIndex(DexFile(build_dex([cls("Lcom/example/game/FloatMenu;", methods=[native("nativeInit"), native("nativeAdd", "(I)I")])])).classes())


class MangleTests(unittest.TestCase):
    CASES = [("com.example.game", "MenuActivity", "openMenu", None), ("a.b", "C_d", "x_y", None), ("a.b", "$Inner", "m$", None),
             ("p", "K", "m", "Ljava/lang/String;[I"), ("p", "K", "h\u00e9llo", None), ("x", "Y", "_z", None), ("a.b", "_C", "f", None),
             ("p", "K", "f", ""), ("p", "K", "f", "[[JLa/b/C_d;")]

    def test_roundtrip_with_escape_sequences(self):
        for pkg, c, m, sig in self.CASES:
            fq = pkg + "." + c
            sym = jni_symbol(fq, m, sig)
            d = decode_jni_symbol(sym)
            self.assertEqual((d["fqcn"], d["method"]), (fq, m), sym)
            if sig is not None:
                self.assertEqual(d["arg_signature"], sig, sym)
                self.assertTrue(d["overloaded"])

    def test_documented_examples(self):
        d = decode_jni_symbol("Java_com_example_game_MenuActivity_openMenu")
        self.assertEqual((d["package"], d["class"], d["method"], d["overloaded"], d["escapes"]),
                         ("com.example.game", "MenuActivity", "openMenu", False, []))
        d = decode_jni_symbol("Java_com_example_game_Native_1Util_do_1it__ILjava_lang_String_2")
        self.assertEqual((d["class"], d["method"], d["arg_signature"], d["arg_types"]),
                         ("Native_Util", "do_it", "ILjava/lang/String;", ["I", "Ljava/lang/String;"]))
        self.assertEqual(d["escapes"], ["_1", "_1", "_2"])
        d = decode_jni_symbol("Java_p_K_m__Ljava_lang_String_2_3I")           # _3 = '[' escape
        self.assertEqual(d["arg_signature"], "Ljava/lang/String;[I")
        d = decode_jni_symbol("Java_a_b__00024Inner_m_00024")                  # _00024 = '$'
        self.assertEqual((d["class"], d["method"]), ("$Inner", "m$"))
        self.assertEqual(decode_jni_symbol("Java_Foo_bar")["fqcn"], "Foo")      # default package
        self.assertTrue(decode_jni_symbol("Java_x_Y__1z")["ambiguous"])         # '__1' is ambiguous: must be confirmed with the DEX
        self.assertIsNone(decode_jni_symbol("Java_x"))
        self.assertIsNone(decode_jni_symbol("JNI_OnLoad"))

    def test_simple_slash_replacement_would_be_wrong(self):
        sym = "Java_com_example_my_1pkg_Cls_do_1it"
        d = decode_jni_symbol(sym)
        self.assertEqual((d["fqcn"], d["method"]), ("com.example.my_pkg.Cls", "do_it"))
        self.assertNotEqual(d["fqcn"], sym[5:].replace("_", "."))

    def test_dex_remangling_resolves_ambiguity(self):
        idx = DexNativeIndex(DexFile(build_dex([cls("Lx/Y;", methods=[native("_z")])])).classes())
        hits = idx.match_symbol("Java_x_Y__1z")
        self.assertEqual([(h["class"], h["form"]) for h in hits], [("x.Y", "short")])

    def test_mangle_and_split(self):
        self.assertEqual(mangle("a/b_c;[d"), "a_b_1c_2_3d")
        self.assertEqual(split_descriptors("I[Ljava/lang/String;[[J"), ["I", "[Ljava/lang/String;", "[[J"])
        self.assertIsNone(split_descriptors("Lbroken"))


@unittest.skipUnless(have_gcc(), "gcc not available")
class RealX86_64Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls_):
        cls_.t = tmpdir()
        cls_.plain = build_hela(cls_.t, "libhela.so")
        cls_.stripped = build_hela(cls_.t, "libhela_s.so", strip=True)

    def idx(self):
        return DexNativeIndex(DexFile(build_dex([
            cls("Lcom/example/game/FloatMenu;", methods=[native("nativeInit"), native("nativeAdd", "(I)I")]),
            cls("Lcom/example/game/MenuActivity;", methods=[native("openMenu", "()I")]),
            cls("Lcom/example/game/Native_Util;", methods=[native("do_it", "(I)I")])])).classes())

    def test_exports_match_nm_and_readelf(self):
        r = analyze_library(self.plain, "libhela.so", self.idx())
        p = os.path.join(self.t, "libhela.so")
        nm = subprocess.run(["nm", "-D", "--defined-only", p], capture_output=True, text=True).stdout.split()
        names_nm = sorted(x for x in nm if x.startswith(("Java_", "JNI_")))
        names_us = sorted(s["name"] for s in r["exports"]["functions"])
        self.assertEqual(names_us, names_nm)
        self.assertEqual((r["abi"], r["bits"], r["stripped"], r["has_section_headers"]), ("x86_64", 64, False, True))
        self.assertEqual(sorted(r["imports"]["names"]), sorted(n for n in subprocess.run(["nm", "-D", "--undefined-only", p], capture_output=True, text=True).stdout.split()[1::2] if n))

    def test_jni_exports_and_confirmed(self):
        r = analyze_library(self.plain, "libhela.so", self.idx())
        got = {j["symbol"]: j for j in r["jni_exports"]}
        self.assertEqual(sorted(got), ["Java_com_example_game_MenuActivity_openMenu", "Java_com_example_game_Native_1Util_do_1it__I"])
        j = got["Java_com_example_game_Native_1Util_do_1it__I"]
        self.assertEqual((j["decoded"]["fqcn"], j["decoded"]["method"], j["confidence"]), ("com.example.game.Native_Util", "do_it", "Confirmed"))
        self.assertTrue(any("re-mangling" in e for e in j["evidence"]))
        methods = {m["method"]: m for m in r["native_methods"]}
        self.assertEqual(methods["do_it"]["arg_signature"], "I")
        self.assertIsNone(methods["do_it"]["signature"])  # JNI long-name encodes args only; never fabricate return type

    def test_register_natives_table_with_cross_reference_is_confirmed(self):
        r = analyze_library(self.plain, "libhela.so", self.idx())
        self.assertTrue(r["jni_onload"]["present"])
        rn = r["register_natives"]
        self.assertEqual((rn["call_sites_total"], rn["call_sites_in_jni_onload"], rn["status"]), (1, 1, "Confirmed"))
        reg = {m["native_method"]: m for m in r["registered_methods"]}
        self.assertEqual(sorted(reg), ["nativeAdd", "nativeInit"])
        for m in reg.values():
            self.assertEqual((m["class"], m["confidence"]), ("com.example.game.FloatMenu", "Confirmed"))
            self.assertTrue(any("cross-reference" in e for e in m["evidence"]))
        self.assertIn("com/example/game/FloatMenu", r["class_name_strings"]["app_like"])

    def test_register_natives_class_can_be_crosschecked_with_same_library_export(self):
        def text_fn(info):
            t = bytearray(a64_lea_ref(1, info["text_base"], info["class_addr"][CLS]))
            t += a64_ldr_x(8, 0, 0) + a64_ldr_x(9, 8, 1720)
            t += a64_lea_ref(2, info["text_base"] + len(t), info["table"]) + a64_blr(9)
            onload_size = len(t)
            native_offset = len(t)
            t += A64_RET
            return bytes(t), [
                ("JNI_OnLoad", 0, onload_size),
                ("Java_com_example_game_FloatMenu_nativeInit", native_offset, 4),
            ], [native_offset]

        data, _ = build_elf(M_A64, text_fn, [("nativeInit", "()V")], [CLS], "rela")
        result = analyze_library(data, "libbridge.so", None)
        registered = result["registered_methods"]
        self.assertEqual(len(registered), 1)
        self.assertEqual((registered[0]["class"], registered[0]["confidence"]),
                         ("com.example.game.FloatMenu", "Strong Evidence"))
        self.assertTrue(any("same ELF exports" in item for item in registered[0]["evidence"]))

    def test_without_dex_class_is_not_invented(self):
        r = analyze_library(self.plain, "libhela.so", None)
        for m in r["registered_methods"]:
            self.assertIsNone(m["class"])
            self.assertEqual(m["confidence"], "Strong Evidence")               # entry is complete, class unknown
        self.assertTrue(r["jni_exports"])                                      # Java_ symbols still decode without a DEX

    def test_wrong_dex_signature_gives_no_class(self):
        idx = DexNativeIndex(DexFile(build_dex([cls("Lcom/other/Z;", methods=[native("nativeInit", "(J)V")])])).classes())
        r = analyze_library(self.plain, "libhela.so", idx)
        self.assertTrue(all(m["class"] is None for m in r["registered_methods"]))

    def test_stripped_library_still_found_via_dynsym_and_relocations(self):
        r = analyze_library(self.stripped, "libhela.so", self.idx())
        self.assertTrue(r["stripped"])
        self.assertEqual(len(r["jni_exports"]), 2)
        self.assertEqual(r["register_natives"]["status"], "Confirmed")
        self.assertEqual(len(r["registered_methods"]), 2)

    def test_no_section_headers_uses_pt_dynamic(self):
        for blob in (self.plain, self.stripped):
            d = bytearray(blob)
            struct.pack_into("<Q", d, 0x28, 0)                                 # e_shoff
            struct.pack_into("<HHH", d, 0x3A, 64, 0, 0)                        # e_shentsize, e_shnum, e_shstrndx
            r = analyze_library(bytes(d), "x.so", self.idx())
            self.assertFalse(r["has_section_headers"])
            self.assertEqual(r["symbols_source"], "PT_DYNAMIC (no usable section headers)")
            self.assertEqual(len(r["jni_exports"]), 2)
            self.assertEqual(r["register_natives"]["status"], "Confirmed")
            self.assertTrue(any("no usable section headers" in l for l in r["limitations"]))

    def test_library_without_jni(self):
        c = os.path.join(self.t, "plain.c")
        put(c, "int add(int a,int b){return a+b;}\n", "w")
        out = os.path.join(self.t, "libplain.so")
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", out, c], check=True)
        r = analyze_library(get(out), "libplain.so", self.idx())
        self.assertEqual((r["jni_exports"], r["registered_methods"], r["jni_onload"]["present"]), ([], [], False))
        self.assertEqual(r["register_natives"]["status"], "None found")
        self.assertTrue(any("no Java_* symbol" in l for l in r["limitations"]))

    def test_shallow_mode(self):
        r = analyze_library(self.plain, "libhela.so", self.idx(), deep=False)
        self.assertFalse(r["deep"])
        self.assertEqual(len(r["jni_exports"]), 2)
        self.assertNotIn("registered_methods", r)

    def test_unreadable_libraries_do_not_raise(self):
        for blob in (b"", b"\x7fELF", b"NOTELF" * 50, self.plain[:100], self.plain[:2000], b"\x7fELF\x02\x02" + b"\0" * 80, os.urandom(300)):
            r = analyze_library(blob, "bad.so", None)
            self.assertTrue("error" in r or r.get("supported") is not None, r)
        mangled = bytearray(self.plain)
        for off in range(0x40, 0x200, 7):                                      # damage the program headers / dynamic info
            mangled[off] ^= 0xA5
        analyze_library(bytes(mangled), "damaged.so", None)                    # must not raise

    def test_readelf_crosscheck_counts(self):
        p = os.path.join(self.t, "libhela.so")
        out = subprocess.run(["readelf", "--dyn-syms", "-W", p], capture_output=True, text=True).stdout
        n = sum(1 for l in out.splitlines() if l.split()[:1] and l.split()[0].rstrip(":").isdigit() and l.split()[6] != "UND")
        r = analyze_library(self.plain, "libhela.so", None)
        self.assertEqual(n, r["exports"]["count"])

 
class NativeAllModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls_):
        cls_.tmp = tmpdir()
        cls_.plain = build_hela(cls_.tmp, "libone.so")
        cls_.stripped = build_hela(cls_.tmp, "libtwo.so", strip=True)

    def test_all_mode_deep_scans_every_library(self):
        class Package:
            def __init__(self, blobs):
                self.blobs = blobs
            def lib_names(self):
                return list(self.blobs)
            def size(self, name):
                return len(self.blobs[name])
            def sha256(self, name):
                import hashlib
                return hashlib.sha256(self.blobs[name]).hexdigest()
            def read(self, name):
                return self.blobs[name]

        pkg = Package({
            "lib/arm64-v8a/libone.so": self.plain,
            "lib/arm64-v8a/libtwo.so": self.stripped,
        })
        result = _native(pkg, [], "all", 10)
        self.assertEqual(len(result["target"]), 2)
        self.assertEqual(len(result["inventory"]), 2)
        self.assertTrue(all(item.get("deep") is True for item in result["target"]))
        self.assertTrue(all(item.get("jni_exports") is not None for item in result["target"]))


class SyntheticArchTests(unittest.TestCase):
    @staticmethod
    def text_a64(info, call=True):
        tb = info["text_base"]
        t = bytearray()
        if call:
            t += a64_lea_ref(1, tb + len(t), info["class_addr"][CLS])
            t += a64_ldr_x(8, 0, 0) + a64_ldr_x(9, 8, 1720)
            t += a64_lea_ref(2, tb + len(t), info["table"])
            t += a64_blr(9)
        t += A64_RET
        size = len(t)
        n1 = len(t); t += A64_RET; n2 = len(t); t += A64_RET
        return bytes(t), [("JNI_OnLoad", 0, size)], [n1, n2]

    def check(self, machine, fn, reloc, expect, thumb=False):
        data, _ = build_elf(machine, fn, METHODS, [CLS], reloc, thumb=thumb, undefined=["__android_log_print"])
        r = analyze_library(data, "x.so", float_menu_index())
        self.assertEqual(r["has_section_headers"], False)
        self.assertEqual(len(r["registered_methods"]), 2, r.get("limitations"))
        self.assertEqual({m["confidence"] for m in r["registered_methods"]}, {expect}, r["registered_methods"][0]["evidence"])
        self.assertTrue(all(m["class"] == "com.example.game.FloatMenu" for m in r["registered_methods"]))
        return r

    def test_arm64_all_relocation_kinds(self):
        for reloc in ("rela", "relr", "aps2"):
            r = self.check(M_A64, self.text_a64, reloc, "Confirmed")
            self.assertEqual(r["abi"], "arm64-v8a")
            self.assertEqual(r["register_natives"]["call_sites_in_jni_onload"], 1)

    def test_armv7_arm_and_thumb(self):
        def text(thumb):
            def f(info):
                t = bytearray(b"\xd0\xf8\x5c\x13" if thumb else b"\x5c\x13\x90\xe5") + b"\0" * 8
                size = len(t); n1 = len(t); t += b"\x70\x47\x70\x47"
                return bytes(t), [("JNI_OnLoad", 0, size)], [n1, n1 + 2]
            return f
        for reloc in ("rel", "relr", "aps2"):
            r = self.check(M_ARM, text(False), reloc, "Strong Evidence")        # no cross-reference engine for 32-bit ARM: honest cap
            self.assertEqual(r["abi"], "armeabi-v7a")
        r = self.check(M_ARM, text(True), "rel", "Strong Evidence", thumb=True)
        self.assertTrue(r["jni_onload"]["thumb"])
        self.assertEqual(r["register_natives"]["call_sites_in_jni_onload"], 1)

    def test_x86(self):
        def f(info):
            t = bytearray(b"\x8b\x80\x5c\x03\x00\x00" + b"\x90" * 6)
            size = len(t); n1 = len(t); t += b"\xc3\xc3"
            return bytes(t), [("JNI_OnLoad", 0, size)], [n1, n1 + 1]
        r = self.check(M_X86, f, "rel", "Strong Evidence")
        self.assertEqual(r["abi"], "x86")

    def test_table_without_registernatives_call_is_only_candidate(self):
        r = self.check(M_A64, lambda i: self.text_a64(i, call=False), "rela", "Candidate")
        self.assertEqual(r["register_natives"]["call_sites_total"], 0)

    def test_call_site_but_no_table_is_unknown_not_invented(self):
        def f(info):
            t = bytearray(a64_ldr_x(8, 0, 0) + a64_ldr_x(9, 8, 1720) + a64_blr(9) + A64_RET)
            return bytes(t), [("JNI_OnLoad", 0, len(t))], []
        data, _ = build_elf(M_A64, f, [], [], "rela")
        r = analyze_library(data, "x.so", None)
        self.assertEqual(r["registered_methods"], [])
        self.assertEqual(r["register_natives"]["status"], "Unknown")
        self.assertTrue(any("dynamic registration suspected" in l for l in r["limitations"]))

    def test_aps2_decoder_roundtrip(self):
        rel = [(0x4000, 1027, 0x100), (0x4008, 1027, 0x180), (0x4010, 1027, 0x190)]
        for relo in (rel,):
            got = decode_aps2(aps2_encode(relo, True, True), True)
            self.assertEqual(got, relo)
        with self.assertRaises(ValueError):
            decode_aps2(b"XXXX", True)


if __name__ == "__main__":
    unittest.main()