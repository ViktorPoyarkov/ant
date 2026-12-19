from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ant.pilot import dump
from tools.verify_n5 import audit_files, checksums


class PublishedChecks(unittest.TestCase):
    def test_normalize_line_endings_and_reject_mutation_or_loss(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            target = root/"metrics.csv"
            target.write_bytes(b"a,b\n0,1\n")
            dump(root/"checksums.json", checksums(root))
            target.write_bytes(b"a,b\r\n0,1\r\n")
            audit_files(root)
            target.write_bytes(b"a,b\n0,2\n")
            with self.assertRaises(ValueError):
                audit_files(root)
            target.unlink()
            with self.assertRaises(ValueError):
                audit_files(root)
