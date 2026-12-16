"""Pre-extension control. Probe an actual AI3 finding through flow.draft-impact.

No experimental scheduler, synthetic ticket, forged sync or change of date in
the application. The simulation day changes only in the test harness.
"""
from copy import deepcopy
from time import perf_counter_ns

from lab.ai4_pro_material import add,E1,E2,F,Z,start
from lab.ai4_pro_reader import read
from lab.ai4_safety import opened
from lab.scenario42 import as_day,sandbox
from vaks import ai3
from vaks.common import canonical
from vaks.draft42 import inspect_update,judge_update
from vaks.trail42 import Originals


def study(case):
    with sandbox() as s:
        tick=perf_counter_ns()
        rev=start(s)
        def decide(p):
            out=read(p)
            if case=='transfer' and 'uses' in out:
                out['uses']['C']['role']='启发'
            return out
        with opened(s) as b:
            first=ai3.run(b,dict(operation='discover',revision=rev),decide)
        item=first['report']['findings'][0]
        draft=item['review']
        if case in ('eight','nine','large'):
            for i in range(9 if case=='nine' else 8):
                s.put('new'+str(i),'寄件台附注第'+str(i+1)+'条。'+('芦'*600 if case=='large' else ''))
            s.sync()
        elif case=='revoked':
            s.remove('vol0b')
            s.put('e',E1)
            s.sync()
        elif case=='edited':
            s.put('vol0b','新编讲解使用其他底本。')
            s.sync()
        elif case=='derived':
            s.put('e',E1,kind='generated')
            s.sync()
        elif case=='ordinary':
            s.put('e',E1)
            s.put('n',E2)
            s.sync(defer=False)
        elif case=='later':
            add(s,E1,E2)
            add(s,F)
        elif case=='unrelated':
            add(s,Z)
        else:
            add(s,E1,E2)
        options=dict(batch=case!='one_only')
        with as_day('2026-12-30' if case=='different_day' else '2026-12-29'):
            history=s.call('history')
            gate=s.call('draft-impact',draft=draft,**options)
            with opened(s) as b:
                stricter=inspect_update(Originals(b),draft,**options)
                result=dict(case=case,kind=item['kind'],flow=gate['status'],
                            originals=stricter['status'],calls=0,input_bytes=0,output_bytes=0)
                if gate['packet']:
                    reply=read(gate['packet'])
                    result.update(input_bytes=len(canonical(gate['packet']).encode()),calls=1)
                    if case=='missing':
                        reply['checks'].pop('E1')
                    result.update(output_bytes=len(canonical(reply).encode()))
                    if case=='stale':
                        add(s,F)
                    try:
                        out=s.call('draft-impact',draft=deepcopy(draft),ticket=gate['ticket'],
                                   reply=reply,**options)
                        result.update(judge=out['verdict'],usable=out['usable_now'],
                                      authorized=out['fact_authority'])
                        if stricter['packet']:
                            shadow=judge_update(Originals(b),draft,stricter['ticket'],reply,**options)
                            result['matched']=shadow==out
                    except ValueError:
                        result['judge']='rejected'
            result['unchanged']=s.call('history')==history
            result['elapsed_us']=(perf_counter_ns()-tick)//1000
        return result


CASES=('pair','transfer','unrelated','one_only','ordinary','edited','revoked','derived',
       'later','different_day','missing','stale','eight','nine','large')


if __name__=='__main__':
    print(canonical([study(i) for i in CASES]))
