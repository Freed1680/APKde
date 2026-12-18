#!/usr/bin/env python3
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from extract_v2_vtable_slots import ELF64


class ELF64VTableSlotTests(unittest.TestCase):
    def test_maps_virtual_address_and_reads_vtable_slots(self):
        blob = bytearray(0x400)
        blob[:4] = b"\x7fELF"
        blob[4] = 2
        blob[5] = 1
        struct.pack_into("<Q", blob, 32, 64)  # e_phoff
        struct.pack_into("<H", blob, 54, 56)  # e_phentsize
        struct.pack_into("<H", blob, 56, 1)   # e_phnum
        # PT_LOAD: file offset 0x100 maps VA 0x1000; executable, 0x200 bytes.
        struct.pack_into("<IIQQQQQQ", blob, 64, 1, 5, 0x100, 0x1000, 0, 0x200, 0x200, 0x1000)
        # vtable slot 8 at VA 0x1040 points into executable code at VA 0x1080.
        struct.pack_into("<Q", blob, 0x140, 0x1080)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fake.bin"
            path.write_bytes(blob)
            elf = ELF64(path)
            self.assertEqual(elf.virtual_to_offset(0x1040, 8), 0x140)
            rows = list(elf.vtable_slots(0x1000, count=9))
            self.assertEqual(len(rows), 9)
            self.assertEqual(rows[8][2], 0x1080)
            self.assertEqual(rows[8][4], 0x1080)
            self.assertTrue(rows[8][5])
            self.assertFalse(rows[7][5])

            elf.relocations[0x1080] = type("Reloc", (), {"kind": 1027, "symbol_index": 0, "addend": 0x1088})()
            relocation_rows = list(elf.relocation_slots(0x1040, count=9))
            self.assertEqual(relocation_rows[8][3], 0x1088)
            self.assertTrue(relocation_rows[8][4])


if __name__ == "__main__":
    unittest.main()
