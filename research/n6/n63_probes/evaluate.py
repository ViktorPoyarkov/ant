"""Score the locked two-arm run. No changes to pilot's existing 13-criterion function."""
from pathlib import Path
import sys,json,argparse
from hashlib import sha256
from statistics import fmean
from sys import getsizeof
import summarize as stats
from holdout import SEEDS,CONDITIONS,MODELS
from pilot import LocalRule,CFG
from ant.n5sensor.cell import Pair
from ant.n63.sender import Pause,budget

def size(mode='three'):
    pair=Pair(CFG['policy'],'split')
    ctl=LocalRule(mode)
    old=budget(pair,False)
    removed=Pause(False).budget()
    added=sum(map(getsizeof,(ctl,ctl.state,ctl.mode)))
    return dict(n63=old,old_guard=removed,new_guard=added,total=old-removed+added,limit=CFG['byte_limit'])

def check_files():
    base=Path(__file__).parent
    for line in (base/'fixed.sha256').read_text().splitlines():
        digest,file=line.split()
        if file=='summarize.py':
            locked=base/'locked'/file
            adjusted=locked.read_text().replace("'mixed_ABA')}","'mixed_ABA') if c in cases}")
            assert (base/file).read_text()==adjusted
            file='locked/'+file
        assert sha256((base/file).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,file

def analyze(rows):
    check_files()
    old=stats.IDS,stats.SCENARIOS,stats.RULES
    try:
        stats.IDS=SEEDS
        stats.SCENARIOS={c:('AAA','ABA') for c in CONDITIONS}
        stats.RULES=MODELS
        result=stats.pilot(rows)
    finally:
        stats.IDS,stats.SCENARIOS,stats.RULES=old
    assert len(rows)==44*len(SEEDS)
    for r in rows:
        for key in ('brier','late','change_positive','return_positive','change_negative','return_negative'):
            assert 0<=r[key]<=1
        for w in ('change','return'):
            assert 0<=r[w+'_tp']<=r[w+'_n']<=1024
            assert abs(r[w+'_tp']/r[w+'_n']-r[w+'_recall'])<1e-12
            assert 0<=r[w+'_fp']<=1024-r[w+'_n']
    result['state']=size()
    checks=result['checks']['three']
    passed=all(x['inside'] for x in checks.values()) and result['state']['total']<=result['state']['limit']
    result['decision']=dict(rule='three',n=len(SEEDS),inside=sum(int(x['inside']) for x in checks.values()),
                            original_conditions_and_budget=passed,
                            mixed_harm=result['model_minus_gate']['three']['mixed_ABA']['return_positive']['low']>0)
    # Extra descriptive diagnostics only, the decision above is independent of these.
    data={(r['seed'],r['case'],r['model']):r for r in rows}
    desc={}
    for case in ('rare_ABA','mixed_ABA','mixed_AAA','noisy_ABA'):
        table={}
        for key in ('return_negative','return_recall','change_recall','return_tp','return_fp','pulses_ac'):
            table[key]=stats.contrast([data[s,case,'three'][key]-data[s,case,'gate'][key] for s in SEEDS])
        desc[case]=table
    result['other_three_minus_gate']=desc
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    folder=parser.parse_args().folder
    result=analyze(stats.readfile(folder/'holdout.csv'))
    print(result['decision'],result['state'])
    (folder/'holdout.json').write_bytes((json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
