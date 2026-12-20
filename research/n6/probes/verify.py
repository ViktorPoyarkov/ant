"""Verify saved materials and optionally the byte identity of an independent run."""
import argparse
import csv
from hashlib import sha256
from math import isclose
from pathlib import Path

BASE=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repeat',nargs='?',type=Path)
    args=parser.parse_args()
    results=0
    for item in (BASE/'sha256.txt').read_text(encoding='utf8').splitlines():
        digest,rel=item.split('  ',1)
        if sha256((BASE/rel).read_bytes()).hexdigest()!=digest:
            raise ValueError('Changed bundle member '+rel)
        if rel.endswith(('.json','.csv')):
            results+=1
            if args.repeat and sha256((args.repeat/rel).read_bytes()).hexdigest()!=digest:
                raise ValueError('Replay differs in '+rel)
    if results!=6:
        raise ValueError('Incomplete bundle')
    with (BASE/'results/rare_pairs.csv').open(encoding='utf8',newline='') as f:
        paired=list(csv.DictReader(f))
    if len(paired)!=64:
        raise ValueError('Incomplete original streams')
    for row in paired:
        for a,b in [('before','after'),('current','history')]:
            if not isclose(float(row['gap']),float(row[a])+float(row[b]),abs_tol=1e-12):
                raise ValueError('Invalid decomposition')
    with (BASE/'pilot/pilot.csv').open(encoding='utf8',newline='') as f:
        data={(r['seed'],r['condition'],r['path'],r['arm']):r for r in csv.DictReader(f)}
    if len(data)!=960:
        raise ValueError('Missing pilot trials')
    for (seed,case,path,arm),row in data.items():
        if arm=='pause':
            if float(row['pulses'])!=float(data[seed,case,path,'random']['pulses']):
                raise ValueError('Unequal pulse budget')
    print('Checksums and paired identities OK')
    if args.repeat:
        print('All six files match the independent run')


if __name__=='__main__':
    main()
