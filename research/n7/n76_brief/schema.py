from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'protocol.json').read_text(encoding='utf8'))
ARMS=CFG['arms']
TRACE=['accessible','compatible','top2','conflict','changed','changed_first','clash_count','witness_count']
HEADER=['seed','scenario','phase','step','pattern','rep','d','truth','tape',*ARMS,*TRACE,'alive','frames']
TRIP_HEADER=['seed','mode','trials','eligible','direct_only','side_only','both','neither']
MODES=('noisy','clean','blind')
FORK=('side','same','zero','flip')
PATTERNS=('11','10','01')
def check(ok,msg):
    if not ok:
        raise ValueError(msg)
