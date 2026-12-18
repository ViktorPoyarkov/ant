import json
import tempfile
import unittest
from pathlib import Path

from ant.audit import ARCHIVE_SHA256, CORPUS, load_archive


class TestArchive(unittest.TestCase):
    def test_manifest(self):
        data = json.loads((Path(__file__).parents[1] / "source_manifest.json").read_text("utf-8"))
        self.assertEqual(data["zip_sha256"], ARCHIVE_SHA256)
        self.assertEqual(data["files"][CORPUS]["bytes"], 334575)
        self.assertEqual(data["corpus"]["characters"], 334575)
        self.assertEqual(len(data["corpus"]["replacement_offsets"]), 5)

    def test_bad_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.zip"
            path.write_bytes(b"not the reference")
            with self.assertRaisesRegex(ValueError, "digest"):
                load_archive(path)
