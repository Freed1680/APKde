import struct, unittest
from helpers import *
from apkanalyzer.dex import DexFile, DexError, mutf8_decode, WIDTH, KIND


class DexTests(unittest.TestCase):
    def test_single_dex_roundtrip(self):
        code = (Code(3, 1, 1).const_string(0, "hello ÄÖ \u4e2d").new_instance(1, "Lcom/x/B;")
                .invoke_static("Ljava/lang/System;", "loadLibrary", "(Ljava/lang/String;)V", [0]).return_void())
        d = build_dex([cls("Lcom/x/A;", interfaces=["Ljava/lang/Runnable;"], fields=[("count", "I", 2), ("TAG", "Ljava/lang/String;", 9)],
                           methods=[meth("<init>", "()V", 0x10001), meth("run", code=code), native("nat", "(ILjava/lang/String;)V")]),
                      cls("Lcom/x/B;")])
        f = DexFile(d)
        self.assertTrue(f.header["checksum_ok"] and f.header["signature_ok"] and f.header["size_matches"])
        a = next(c for c in f.classes() if c.name == "com.x.A")
        self.assertEqual((a.package, a.superclass, a.interfaces), ("com.x", "Ljava/lang/Object;", ["Ljava/lang/Runnable;"]))
        self.assertEqual(sorted(a.fields), [("TAG", "Ljava/lang/String;", 9), ("count", "I", 2)])
        self.assertEqual(sorted(m.key for m in a.methods), ["<init>()V", "nat(ILjava/lang/String;)V", "run()V"])
        self.assertEqual([m.name for m in a.native_methods], ["nat"])
        self.assertIn("Ljava/lang/System;->loadLibrary", a.method_refs)
        self.assertIn("hello ÄÖ 中", a.strings)
        self.assertIn("Lcom/x/B;", a.type_refs)
        self.assertNotIn("I", a.type_refs)                          # primitives are not class dependencies

    def test_integrity_flags(self):
        d = bytearray(build_dex([cls("Lcom/x/A;")]))
        d[-1] ^= 1                                                  # corrupt one data byte: checksum and signature must notice
        f = DexFile(bytes(d))
        self.assertFalse(f.header["checksum_ok"])
        self.assertFalse(f.header["signature_ok"])

    def test_malformed_inputs(self):
        with self.assertRaises(DexError):
            DexFile(b"not a dex" + b"\0" * 200)
        d = build_dex([cls("Lcom/x/A;", methods=[meth("m")])])
        with self.assertRaises(DexError):
            DexFile(d[:0x60])
        with self.assertRaises(DexError):
            DexFile(d[:len(d) // 2])                                # tables run past the end

    def test_bad_code_item_marks_method_not_crash(self):
        d = bytearray(build_dex([cls("Lcom/x/A;", methods=[meth("m", code=Code().const_string(0, "s").return_void())])]))
        i = d.index(b"\x1a\x00")                                    # const-string opcode word: point it at a bad string index
        struct.pack_into("<H", d, i + 2, 0xFFFF)
        f = DexFile(bytes(d))
        a = f.classes()[0]
        self.assertEqual(len(a.methods), 1)
        self.assertIsNotNone(a.methods[0].code_error)

    def test_payload_pseudo_instructions_have_correct_width(self):
        c = Code().const4(0, 1).packed_switch_payload(3).fill_array_payload(1, b"\x01\x02\x03").fill_array_payload(4, bytes(range(8))).return_void()
        f = DexFile(build_dex([cls("Lcom/x/A;", methods=[meth("m", code=c)])]))
        m = f.classes()[0].methods[0]
        self.assertIsNone(m.code_error)
        self.assertEqual(m.ninsn, 5)                                # const4, 3 payloads, return-void

    def test_jumbo_string_and_width_table(self):
        c = Code().const_string_jumbo(0, "big").return_void()
        m = DexFile(build_dex([cls("Lcom/x/A;", methods=[meth("m", code=c)])])).classes()[0].methods[0]
        self.assertIsNone(m.code_error)
        self.assertEqual(WIDTH[0x1B], 3)
        self.assertEqual(WIDTH[0x18], 5)
        self.assertEqual(WIDTH[0x6E], 3)
        self.assertEqual(WIDTH[0xFA], 4)
        self.assertEqual(len(WIDTH), 256)

    def test_code_hash_is_independent_of_pool_layout(self):
        code = lambda: Code(2, 1, 1).const_string(0, "same").invoke_static("Lx/Y;", "f", "()V").return_void()
        d1 = DexFile(build_dex([cls("Lcom/x/A;", methods=[meth("m", code=code())])]))
        # same method, but the DEX has many more strings/types/methods first => every index differs
        extra = [cls("Lcom/a/Z%d;" % i, methods=[meth("zz%d" % i)]) for i in range(5)]
        d2 = DexFile(build_dex(extra + [cls("Lcom/x/A;", methods=[meth("m", code=code())])]))
        h1 = next(c for c in d1.classes() if c.name == "com.x.A").methods[0].code_hash
        h2 = next(c for c in d2.classes() if c.name == "com.x.A").methods[0].code_hash
        self.assertEqual(h1, h2)
        self.assertNotEqual(d1.sha256, d2.sha256)
        # and a real change in operand is detected
        d3 = DexFile(build_dex([cls("Lcom/x/A;", methods=[meth("m", code=Code(2, 1, 1).const_string(0, "other").invoke_static("Lx/Y;", "f", "()V").return_void())])]))
        self.assertNotEqual(h1, d3.classes()[0].methods[0].code_hash)

    def test_mutf8(self):
        self.assertEqual(mutf8_decode(b"abc"), "abc")
        self.assertEqual(mutf8_decode(b"a\xc0\x80b"), "a\x00b")
        self.assertEqual(mutf8_decode("é中".encode("utf-8")), "é中")
        self.assertEqual(mutf8_decode(b"\xed\xa0\xbd\xed\xb8\x80"), "\U0001F600")   # surrogate pair encoded as two 3-byte units


if __name__ == "__main__":
    unittest.main()
