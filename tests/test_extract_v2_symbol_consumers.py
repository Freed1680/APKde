#!/usr/bin/env python3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from extract_v2_symbol_consumers import extract_engine, iter_functions


class RefreshRateConsumerExtractionTests(unittest.TestCase):
    def test_streams_function_blocks_and_finds_symbol_consumers(self):
        sample = """/* 00001000 Global::Writer */
void writer(void)
{
  DAT_0405fab8 = 1;
  DAT_0405fe28 = 1;
  DAT_04147358 = object_ptr;
}

/* 00002000 Global::Unrelated */
void unrelated(void)
{
  int value = 2;
}

/* 00003000 Global::Reader */
void reader(void)
{
  return DAT_0405fe28;
}

/* 00004000 Global::Caller */
void caller(void)
{
  FUN_019c5558();
}

/* 00005000 Global::FUN_019c5558 */
int * FUN_019c5558(void)
{
  return 0;
}

/* 019c1784 Global::FUN_019c1784 */
void pacing_caller(void)
{
  FUN_019c5558();
}

/* 007e8a98 Global::RefreshRateCallback */
void refresh_rate_callback(void)
{
  return;
}

/* 00006000 Global::VTableReference */
void vtable_reference(void)
{
  void *vptr = &PTR_FUN_03290360;
}

/* 00007000 Global::VTableSlotWriter */
void vtable_slot_writer(void)
{
  PTR_FUN_032903a0 = &FUN_00123456;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "functions.c"
            out = root / "out"
            source.write_text(sample, encoding="utf-8")

            blocks = list(iter_functions(source))
            self.assertEqual(len(blocks), 9)
            rows = extract_engine("e161", source, out)

            self.assertEqual([row[0] for row in rows], ["00001000", "00003000", "00004000", "019c1784", "007e8a98", "00006000", "00007000"])
            self.assertEqual(rows[0][2], "DAT_0405fab8,DAT_0405fe28,DAT_04147358")
            self.assertEqual(rows[1][2], "DAT_0405fe28")
            self.assertEqual(rows[2][2], "FUN_019c5558")
            self.assertEqual(rows[3][2], "EXACT_ADDRESS,FUN_019c5558")
            self.assertEqual(rows[4][2], "EXACT_ADDRESS")
            self.assertEqual(rows[5][2], "PTR_FUN_03290360")
            self.assertEqual(rows[6][2], "PTR_FUN_032903a0")
            output = (out / "e161-refresh-rate-consumers.txt").read_text(encoding="utf-8")
            self.assertIn("Global::Writer", output)
            self.assertIn("Global::Reader", output)
            self.assertNotIn("Global::Unrelated", output)
            self.assertIn("Global::Caller", output)
            self.assertNotIn("Global::FUN_019c5558", output)
            self.assertIn("Global::RefreshRateCallback", output)
            self.assertIn("Global::VTableReference", output)
            self.assertIn("Global::VTableSlotWriter", output)


if __name__ == "__main__":
    unittest.main()
