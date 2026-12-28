from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent
SPEC=json.loads((ROOT/'protocol.json').read_bytes())
ARMS=tuple(SPEC['readings'])
STAGES=tuple(SPEC['levels'])
TH=SPEC['theta']
N=SPEC['phase_length']
DEV=tuple(range(973030000,973030032))
def require(flag,msg):
    if not flag:
        raise ValueError(msg)

def key(arm,policy,mode):return arm+'_'+policy+'_'+mode
CORE=tuple((a,p,m) for a in ARMS for p in SPEC['decisions'] for m in SPEC['feedback'])
EXTRA=tuple((a,'cut',m) for a in ('H','witness') for m in SPEC['interventions'])
BASELINES=(('stay','base','base'),('oracle','base','base'))
DESIGN=CORE+EXTRA+BASELINES
PLAN={key(*r):r for r in DESIGN}
COLUMNS=('seed','branch','phase','step','d','pattern','shock','slot','delta','frame','delay',
         'before','z','intent','take','observed','after')
def signed_truth(phase,pat,d):
    if phase=='flip':d=-d
    if pat=='10':return -d
    if pat==('00' if phase=='swap' else '11'):return d
    return 0
def intent(e,z,policy):
    return int(e*z<0 and (policy=='sign' or abs(z)>=TH))
def intervene(mode,phase,slot,want):
    mark=phase=='swap' and slot
    take=int(want or (mode in ('force','sham') and mark))
    reveal=bool(mode=='full' or want or (mode in ('watch','force') and mark))
    return take,reveal
