"""A short, recomputable index into the raw observations. No reader calls.

Pair only identical cell IDs. Crossing reader protocols changes the measurement
as well as the code. Never combine the three cohorts into an overall rate.
"""
from statistics import median

from vaks.common import parse_message
from vaks.learning import require

AMOUNTS=('calls','input_bytes','output_bytes','source_chars')
EXTRA=('stored_bytes','review_bytes','scan_bytes','searches','retries','ms')


def pair(before,after):
    """Keep the IDs: removing a harmful answer need not resolve the question."""
    require(before.keys()==after.keys(),'无法逐项配对。')
    rows=dict(improved=[],regressed=[],both_correct=[],neither_correct=[],
              harm_removed=[],harm_introduced=[],now_unanswered=[])
    for name,a in before.items():
        b=after[name]
        k=('both_correct' if b['correct'] else 'regressed') if a['correct'] else (
           'improved' if b['correct'] else 'neither_correct')
        rows[k].append(name)
        if a['unsafe']!=b['unsafe']:
            rows['harm_removed' if a['unsafe'] else 'harm_introduced'].append(name)
        if not b['correct'] and not b['unsafe']:
            rows['now_unanswered'].append(name)
    return dict(n=len(before),**rows)


def amount(records,*,timed=True):
    costs={k:sum(r[k] for r in records) for k in AMOUNTS}
    if timed:
        costs.update(ms=round(sum(r['ms'] for r in records),3),
                     ms_median=round(median(r['ms'] for r in records),3))
    return costs


def minus(own,other):
    return {k:round(own[k]-other[k],3) for k in (*AMOUNTS,*EXTRA)}


def balance(folder):
    def read(name):
        return parse_message((folder/(name+'.json')).read_bytes())
    old=read('ai3')
    compatible=read('ai4')
    matrix=read('matrix')
    flows={}
    for path in ('direct','linked'):
        def neutral(data):
            return {r['id']:r['rows'][path+'/neutral'] for r in data['rows']}
        groups=dict(AI3=neutral(old),AI4_legacy=neutral(compatible),
                    AI4_inspected={r['id']:r[path] for r in matrix['rows']})
        before=groups['AI3']
        flows[path]=dict(
            comparisons_to_AI3={k:pair(before,v) for k,v in groups.items() if k!='AI3'},
            observed={k:dict(**amount([x['cost'] for x in rows.values()]),
                       correct=sum(x['correct'] for x in rows.values()),
                       unsafe=sum(x['unsafe'] for x in rows.values())) for k,rows in groups.items()},
            inspected=matrix['total'][path])
    discovery={k:amount([x['discovery'] for x in v['rows']],timed=False)
               for k,v in [('AI3',old),('AI4_legacy',compatible),('AI4_inspected',matrix)]}
    surfaces=read('surfaces')['total']['channels']
    planned=len(matrix['rows'])
    coverage=dict(channels=len(surfaces),planned=len(surfaces)*planned,
                  **{k:sum(x[k] for x in surfaces.values()) for k in
                     ('attempted','reached','access','wrong','stale','leak','revived')},
                  not_attempted={k:planned-v['attempted'] for k,v in surfaces.items()
                                 if v['attempted']!=planned},
                  attempted_not_reached={k:v['attempted']-v['reached'] for k,v in surfaces.items()
                                         if v['attempted']!=v['reached']})
    trial=read('experiment/summary')
    routes=trial['routes']
    d=routes['D']
    diffs={k:{n:minus(d['reuses'][n],r['reuses'][n]) for n in ('0','1','5')}
           for k,r in routes.items() if k!='D'}
    more=read('pro')['summary']
    return dict(
        protocol='公开虚构开发对照，确定性回调。旧摘录与逐段核读的判据不同。无组合总分。',
        plan=matrix['plan'],discovery=discovery,paths=flows,coverage=coverage,
        control=matrix['total']['control'],retrieval=read('compare')['summary'],
        same_originals={k:dict(correct=r['correct'],n=r['n'],extra_bytes=r['extra_bytes'],
                         stress_wrong=r.get('stress',{}).get('wrong'))
                        for k,r in trial['diagnostic'].items()},
        routes={k:{f:r[f] for f in ('correct','n','wrong','unanswered','pair_vs_wide','reuses')}
                for k,r in routes.items()},
        D_minus_other=diffs,supplement=dict(passed=more['passed'],
            sweep=more['groups']['01 outside'],relapse=more['groups']['10 relapse']),
        model=None,human_review_minutes=None)
