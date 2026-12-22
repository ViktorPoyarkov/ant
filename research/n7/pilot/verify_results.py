"""Read the untouched summaries. Fail if any decision disagrees with the report."""
import json
from pathlib import Path

def load(folder):
    path=Path(__file__).resolve().parent/'results'/folder/'summary.json'
    return json.loads(path.read_text(encoding='utf8'))

def status(series,passed,failed):
    bad={k for k,v in passed.items() if not v}
    print(series, sum(passed.values()),'/',len(passed), 'failed:',sorted(bad))
    if bad!=set(failed):
        raise ValueError('The report is inconsistent with the data.')

def main():
    a=load('audit')
    b=load('split_fresh')
    c=load('thermal')
    if not (a['networks']==b['n']==c['n']==256 and len(a['checks'])==11):
        raise ValueError('Incorrect sample size or check count')
    status('original',{k:(r['low']>r['threshold'] if r['side']=='>' else r['high']<r['threshold'])
                         for k,r in a['checks'].items()},['background'])
    v,d=b['split'],b['split_minus_base']
    status('two records',dict(
        background=v['learn_N_strong']['high']<.20,
        primary_auc=d['learn_P_auc']['low']>0,
        primary_accuracy=d['learn_P_accuracy']['low']>-.02,
        transfer_no_feedback=v['split_no_feedback_margin']['low']>.10,
        transfer_shuffle=v['split_shuffle_pair_margin']['low']>.10,
        secondary_auc=v['link_S_auc']['low']>.50),['secondary_auc'])
    for stage in ('first_','reverse_'):
        measures=('S_both','S_both_over_shuffle','S_both_over_isolated',
                  'saving_vs_stay','saving_vs_blind','saving_vs_shuffle')
        expected={k:c['estimates'][stage+k]['low']>(.50 if k=='S_both' else 0.) for k in measures}
        status('thermal '+stage[:-1],expected,[])
        if c['means']['no_links'][stage+'S_zero']!=1.0:
            raise ValueError('unexpected signal without a link')
if __name__=='__main__':
    main()
