"""Build a self-contained viewer of the recorded pilot. No API requests."""
import csv,json
from pathlib import Path
from statistics import fmean
from collections import defaultdict
root=Path(__file__).resolve().parent
def table(file):
    with (root/file).open(newline='') as fp:return list(csv.DictReader(fp))
def build():
    timelines={'H':{},'witness':{}}
    for r in table('raw/restart.csv'):
        t=timelines[r['reader']].setdefault(r['seed'],{'start':int(r['pre_shock'])})
        t.setdefault(r['variant'],[]).append([int(r['after']),int(r['take']),int(r['delta'])])
    metrics={a:[] for a in timelines}
    for src in ['dev/networks.csv','dev/timeouts.csv']:
        rows=table(src)
        for arm in timelines:
            modes=['sign_chosen','cut_chosen'] if 'networks' in src else ['cut_blind','cut_learn']
            for mode in modes:
                group=[r for r in rows if r['branch']==arm+'_'+mode]
                assert len(group)==32
                metrics[arm].append([fmean(float(r['main_cost']) for r in group),
                   round(sum(float(r['main_harms']) for r in group)*192),
                   round(sum(float(r['main_actions']) for r in group)*192),
                   sum(int(r.get('free_actions',0))>0 for r in group)])
    src=(root/'view.template').read_text(encoding='utf-8')
    data=json.dumps([timelines,metrics],separators=(',',':'))
    (root/'ANT_N77_PILOT.html').write_bytes(src.replace('@@ROWS@@',data).encode())
if __name__=='__main__':build()
