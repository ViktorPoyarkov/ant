"""Recompute all tables from the ANT repository root, without writing inside the checkout by default."""
import argparse
from hashlib import sha256
from pathlib import Path
from subprocess import run
import sys

BASE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='Fresh, non-existing directory')
    parser.add_argument('--workers', type=int, default=4)
    options = parser.parse_args()
    if not Path('ant/n5repair/simulation.py').is_file():
        parser.error('Run this command from the ANT repository root')
    if options.workers < 1:
        parser.error('Use a positive worker count')
    result = options.out.resolve()
    result.mkdir(exist_ok=False, parents=True)
    for script, group in [('probe', 'data'), ('summarize', 'data'), ('plasticity', 'plastic'),
                          ('sender', 'plastic'), ('history', 'gate')]:
        command = [sys.executable, '-B', str(BASE / (script + '.py'))]
        if script in ('probe', 'plasticity', 'history'):
            command += ['--out']
        command += [str(result / group)]
        if script != 'summarize':
            command += ['--workers', str(options.workers)]
        run(command, check=True)
    checked = 0
    for group in ('data', 'plastic', 'gate'):
        for csv in sorted((BASE / group).glob('*.csv')):
            rel = csv.relative_to(BASE)
            actual = (result / rel).read_bytes()
            if sha256(actual).digest() != sha256(csv.read_bytes()).digest():
                raise ValueError(f'Byte-level difference in {rel}. Inspect the new output before use.')
            checked += 1
    if checked != 11:
        raise ValueError('Incomplete reference tables')
    print(f'Byte-identical results for {checked} CSV files')


if __name__ == '__main__':
    main()
