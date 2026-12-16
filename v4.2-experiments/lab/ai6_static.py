"""Offline arithmetic on the nine public AI5 hint snapshots. Never replay a changed prompt."""
from pathlib import Path

from lab.ai5_audit import locked
from lab.ai5_wire import check
from vaks.lens42 import Budget, Page, choose

OLD = Path(__file__).resolve().parents[2]/'vaks-obsidian-v4.2-ai5-hints-20261216'/'AI5交付'/'线索'
LIMITS = [(5,192),(6,224),(7,272),(8,320),(9,355)]


def compare(folder=OLD):
    rows = []
    for project in ('relay','count','move'):
        today = locked(folder/(project+'-today.json'))['payload']
        pages = [Page(**p) for p in today['originals']]
        lengths = {p.id:len(p.text) for p in pages}
        for i,task in enumerate(today['tasks'],1):
            name = f'{project}-q{i}'
            groups = locked(folder/(name+'.json'))['payload']['groups']
            required = set(task['required'])
            check(len(required)<=5 and sum(lengths[k] for k in required)<=192,'final_too_big')
            for arm in 'AB':
                step = groups[arm]['actions'][0]
                command = {key:step['raw'][key] for key in ('read','find')}
                check(step['executed'] and step['selection']==command,'action_drift')
                initial = [p['id'] for p in step['returned']]
                def need(ids):
                    union = set(ids)|required
                    return (len(union),sum(lengths[k] for k in union))
                def possible(ids):
                    count,size = need(ids)
                    return count<=slots and size<=chars
                budgets = []
                for slots,chars in LIMITS:
                    _,out = choose(pages,[],command,Budget(chars,slots))
                    if slots==5:
                        check(out['returned']==step['returned'] and out['too_large']==step['too_large'],
                              'original_drift')
                    received = [p['id'] for p in out['returned']]
                    budgets.append(dict(limit=(slots,chars),fixed=possible(initial),refill=possible(received),
                                        received=received,miss=out['too_large'],need=need(received)))
                if not required<=set(initial):
                    rows.append(dict(name=name+arm,command=command,initial=initial,need=need(initial),
                                     budgets=budgets))
    check(len(rows)==8,'wrong_cohort')
    return rows


if __name__=='__main__':
    rows = compare()
    for r in rows:
        print(r['name'],r['command'],r['initial'],r['need'])
    for i,limit in enumerate(LIMITS):
        print(limit)
        for metric in ('fixed','refill'):
            print(metric,[r['name'] for r in rows if r['budgets'][i][metric]])
        for r in rows:
            v = r['budgets'][i]
            if v['received']!=r['initial']:
                print(r['name'],v['received'],v['need'])
