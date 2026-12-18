import tempfile
import unittest
from pathlib import Path
from ant.legacy.text import random_layout
from tools.vb_parity import compare, expected, n1_rows, text_rows


class TestComparator(unittest.TestCase):
    def test_extended_ordered_traces(self):
        rows = list(text_rows("abcde" * 200, *random_layout(7, 10), windows=201))
        self.assertTrue(rows[200].startswith("STATE|200|"))
        self.assertTrue(rows[-1].startswith("STATE|201|"))
        n1 = [line.split("|") for line in n1_rows("xYabc" * 20,
                                                  *random_layout(42, 50, supervised=False))]
        self.assertEqual([int(row[2]) for row in n1], list(range(1, 37)) + [36, 36, 36, 37])
        self.assertEqual([row[8] for row in n1[4:34]], [n1[3][8]] * 30)
        self.assertEqual(n1[-2][8], "")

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
