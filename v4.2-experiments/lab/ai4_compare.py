"""Matched ancestor controls, no hidden inputs or non-development data.

The supplemental W/W+ measurement is *delivery only*. Neither antecedent nor
AI4 is given a judge, answer, supplied cue, fixed position or project filter.
Both get the final prompt prefixed with the host-confirmed project name.
"""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import json
import subprocess
import sys

from lab.ai4_chains import CASES
from lab.ai4_plan import BASE
from lab.ai4_questions import question
from lab.ai4_safety import Meter,opened,sandbox
from vaks.ai3 import run
from vaks.answer42 import lookup
from vaks.common import canonical

WORDS=('待确认','待核','尚未确定','有待查证','仍需核实','待核实','待補','待確認','未定')


def pending(phrase,target,same):
    # Deliberately identical synthetic phrase pairs and reader in both releases.
    with sandbox() as s:
        def leave(p):
            if 'question' in p['actions'] and '展台数目' in p['materials']['C']['text']:
                return dict(action='question',quote='展台数目',idea='可以向哪里查点展台的数目？')
            return dict(action='skip',reason='暂不提案。')
        def answer(p):
            return dict(checks={t:dict(role='supplies',quote=m['text'],reason='场刊列明数量。')
                                for t,m in p['extra'].items()})
        start=perf_counter_ns()
        s.put('q','展台数目'+(phrase if target=='body' else '')+'。',
              **({target:phrase} if target!='body' else {}))
        if same:
            s.put('proof','场刊列明五个展台。')
        rev=s.sync(bootstrap=True)['revision']
        m=Meter(leave)
        with opened(s) as b:
            first=run(b,dict(operation='discover',revision=rev),m)
            hit=run(b,dict(operation='find',question='展台数目'),m)
        r=first.get('report',{})
        found=any(v['kind']=='question' for v in r.get('findings',[]))
        if not same:
            s.put('proof','场刊列明五个展台。')
            s.sync()
        m.decide=answer
        if found:
            with opened(s) as b:
                follow=run(b,dict(operation='revisit',report=r,index=0),m)
        else:
            follow=dict(status='no_question')
        return dict(id=phrase+'/'+target+'/'+str(same),placement=target,same=same,found=found,
                    visible_in_raw_find=any(r['doc_id']=='q' for r in hit.get('anchors',{}).values()),
                    revisit=follow['status'],possible=follow['status']=='possible_lead',
                    cost=m.bill(),ms=round((perf_counter_ns()-start)/1e6,3))


def delivery(c,b,path,*,scoped=False):
    start=perf_counter_ns()
    with sandbox() as s:
        for stage in ('start','C','E','U','F'):
            c.sync(s,stage,b)
        q=c.project+'，'+question(c)
        meter=Meter(lambda p:dict(action='unknown',answer='仅测量本次可见的原件。',quotes={}))
        with opened(s) as book:
            before=perf_counter_ns()
            raw=lookup(book,q,limit=2 if path=='W' else 8,chars=640,decide=meter,
                       **({'scope':c.scope()} if scoped else {}))
            ask_ms=round((perf_counter_ns()-before)/1e6,3)
        return dict(id=c.name+'/'+str(b)+'/'+path,name=c.name,related=b,path=path,
                    read=[r['doc_id'] for r in raw.get('anchors',{}).values()] if meter.ins else [],
                    status=raw['status'],cost=meter.bill(),question_ms=ask_ms,
                    got_sibling=any(c.project+'分组' in str(x) for x in meter.ins),
                    ms=round((perf_counter_ns()-start)/1e6,3))


def suite():
    return dict(pending=[pending(*x) for x in product(WORDS,('title','body','status'),(True,False))],
                delivery=[delivery(*x) for x in product(CASES,(True,False),('W','W+'))])


def baseline():
    root=Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix='ai4-raw-') as d:
        proc=subprocess.Popen(['git','archive',BASE,'vaks','lab/scenario42.py','settings.json'],
                              cwd=root,stdout=subprocess.PIPE)
        subprocess.run(['tar','-xf','-'],cwd=d,stdin=proc.stdout,check=True)
        if proc.wait():
            raise RuntimeError('基准代码导出失败。')
        for name in ('ai4_compare','ai4_plan','ai4_safety','ai4_chains','ai4_questions','ai4_trial_data'):
            file='lab/'+name+'.py'
            Path(d,file).write_bytes(Path(root,file).read_bytes())
        return json.loads(subprocess.check_output([sys.executable,'-B','-m','lab.ai4_compare','--single'],cwd=d))


def score(data):
    from lab.ai4_gold import target
    cases={x.name:x for x in CASES}
    groups={}
    for name,rows in data.items():
        for r in rows['delivery']:
            docs=target(cases[r['name']],r['related'],'F').docs
            r['absent']=sorted(docs-set(r['read']))
            r['proof_delivered']=not r['absent']
        summary={}
        for section,subset in [('together',[x for x in rows['pending'] if x['same']]),
                               ('later',[x for x in rows['pending'] if not x['same']]),
                               ('W',[x for x in rows['delivery'] if x['path']=='W']),
                               ('W+',[x for x in rows['delivery'] if x['path']=='W+'])]:
            keys=('found','visible_in_raw_find','possible') if section in ('together','later') else (
                'proof_delivered','got_sibling')
            summary[section]=dict(n=len(subset),ms=round(sum(r['ms'] for r in subset),3),
                **{key:sum(r[key] for r in subset) for key in keys},
                **{k:sum(r['cost'][k] for r in subset) for k in ('calls','input_bytes','output_bytes')})
        groups[name]={k:v for k,v in summary.items() if v['n']}
    paired={}
    for category,key in [('delivery','proof_delivered'),('pending','possible')]:
        a,b=[{r['id']:r for r in data[name][category]} for name in ('AI3','AI4')]
        if set(a)!=set(b):
            raise ValueError('非同一开发材料。')
        paired[category]=dict(Counter('same' if a[i][key]==b[i][key] else
                                     'improved' if b[i][key] else 'lost' for i in a))
    return dict(base=BASE,summary=groups,pairs=paired,rows=data)


if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('--single',action='store_true')
    one=p.parse_args().single
    if one:
        print(canonical(suite()))
    else:
        pairs=dict(AI3=baseline(),AI4=suite())
        pairs['AI4_explicit_scope']=dict(pending=[],delivery=[delivery(c,b,p,scoped=True)
                    for c,b,p in product(CASES,(True,False),('W','W+'))])
        print(canonical(score(pairs)))
