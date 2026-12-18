import tempfile
import unittest
from pathlib import Path
from tools.vb_parity import compare, expected


class TestComparator(unittest.TestCase):
    def test_python_side_of_probe(self):
        rows = list(expected())
        self.assertEqual(len(rows), 30)
        self.assertTrue(rows[16].startswith("17|0|0|2|"))
        self.assertTrue(rows[17].startswith("18|1|2|2|"))
        self.assertEqual(rows[18], "19|1|2|0|")
        self.assertTrue(rows[19].startswith("20|0|0|2|"))
        self.assertEqual(rows[20], "F|1060477463,1064103115,1061936909,1064899677,1065353216,1049241445")
        self.assertEqual(rows[21], "NUM|2|True")
        self.assertEqual(rows[22:], ["ERROR|equal|1", "ERROR|full|0", "ERROR|partial|0",
                                    "HISTORY|1|0|1|15", "REPEAT|1|63|15|16",
                                    "REPEAT|2|15|15|16", "DUPLICATE|1|on_deliting|15", "INDEX|2|3"])

    def test_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mismatch.txt"
            path.write_text("1|0|0|0", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "1\\|0\\|0\\|0"):
                compare(path)
