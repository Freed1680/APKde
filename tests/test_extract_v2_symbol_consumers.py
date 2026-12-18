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
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "functions.c"
            out = root / "out"
            source.write_text(sample, encoding="utf-8")

            blocks = list(iter_functions(source))
            self.assertEqual(len(blocks), 3)
            rows = extract_engine("e161", source, out)

            self.assertEqual([row[0] for row in rows], ["00001000", "00003000"])
            self.assertEqual(rows[0][2], "DAT_0405fab8,DAT_0405fe28")
            self.assertEqual(rows[1][2], "DAT_0405fe28")
            output = (out / "e161-refresh-rate-consumers.txt").read_text(encoding="utf-8")
            self.assertIn("Global::Writer", output)
            self.assertIn("Global::Reader", output)
            self.assertNotIn("Global::Unrelated", output)


if __name__ == "__main__":
    unittest.main()
