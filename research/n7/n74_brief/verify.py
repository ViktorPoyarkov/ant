"""Verify integrity, tests and optionally reproduce the pilot against ANT dev."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent

def launch(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],cwd=ROOT,check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path)
    parser.add_argument('--data',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    hashes=(ROOT/'SHA256SUMS').read_text().splitlines()
    for line in hashes:
        digest,name=line.split('  ',1)
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('Mismatch '+name)
    print('SHA-256 valid:',len(hashes),'files',flush=True)
    launch('-m','unittest','-v','test_pilot')
    if args.repo:
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'tables'
            launch('pilot.py',args.repo.resolve(),output,'--workers',args.workers,
                   *(['--data',args.data.resolve()] if args.data else []))
            launch('score.py',output/'networks.csv',output/'dev_estimates.json','--split','dev')
            for ref in sorted((ROOT/'tables').iterdir()):
                if ref.read_bytes()!=(output/ref.name).read_bytes():
                    raise ValueError('Check platform/implementation: '+ref.name)
            print('All six dev files are byte-identical.')


if __name__=='__main__':
    main()
