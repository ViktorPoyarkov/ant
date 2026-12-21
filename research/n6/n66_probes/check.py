from hashlib import sha256
from pathlib import Path
import sys

root=Path(__file__).resolve().parent
items=(root/"SHA256SUMS").read_text().splitlines()
for row in items:
    digest,name=row.split("  ",1)
    path=root/name
    if len(sys.argv)==2 and name.startswith("results/"):
        path=Path(sys.argv[1])/path.name
    if sha256(path.read_bytes()).hexdigest()!=digest:
        raise ValueError(name)
print("Verified",len(items),"files")
