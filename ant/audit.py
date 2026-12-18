"""Read only the pinned VB sources and corpus in the original ZIP."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ARCHIVE_SHA256 = "73387579e566979d3efabe8093f7a51f389afeb2a9f674d9fdfd4b9c9da8b582"
ROOT = "aboutbrain-master/Факторы в тексте/Факторы в тексте/"
CORPUS = "bin/Debug/text.txt"
FILES = ("Факторы в тексте.vbproj", "Form1.vb", "Info_source_txt.vb",
         "Cortex_zone.vb", "Combinatorial_space.vb", "Supervised_learning.vb",
         "Unsupervised_learning.vb", CORPUS)


def load_archive(path: Path) -> tuple[dict, str]:
    with path.open("rb") as src:
        checksum = hashlib.file_digest(src, "sha256").hexdigest()
        if checksum != ARCHIVE_SHA256:
            raise ValueError("Unexpected ZIP digest. Use the original aboutbrain-master.zip.")
        with zipfile.ZipFile(src) as z:
            raw = {name: z.read(ROOT + name) for name in FILES}
            comment = z.comment.decode("ascii")
    # Preserve CR/LF, original offsets and every non-letter, including a bad byte.
    text = raw[CORPUS].decode("utf-8-sig", errors="replace")
    manifest = {
        "zip_sha256": checksum, "zip_comment": comment, "root": ROOT,
        "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in raw.items()},
        "corpus": {"characters": len(text), "decoder": "utf-8-sig/replace",
                   "replacement_offsets": [i for i, ch in enumerate(text) if ch == "\ufffd"]},
    }
    return manifest, text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(load_archive(args.archive)[0], ensure_ascii=False, indent=2))
