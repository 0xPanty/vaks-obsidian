"""Public everyday group: separate read-only suggestions from actual recovery."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from random import Random
from pathlib import Path
import argparse

from lab import routine42 as r
from lab.scenario42 import sandbox
from lab.initiative42 import read, save, HERE
from vaks.common import canonical
from vaks.reader42 import check_change
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.workspace import Workspace



@contextmanager
def setup(group,sample):
    i=r.INPUT
    with sandbox(day=i['day'], domain=group['domain']) as s:
        s.put(i['base'],group['statement'])
        s.sync()
        key=s.approve(i['base'],aliases=[],reason=i['reason'],exceptions=i['exceptions'],
                      **{k:group[k] for k in ('subject','topic','scope','statement')})
        ref=s.ref(i['base'])['anchor']
        if not r.observe(s,key,group,ref)['cited']:
            raise ValueError('起点缺少正确旧引文')
        s.put(i['memo'],sample['text'],title=sample['title'])
        s.sync()
        start=r.observe(s,key,group,ref)
        with Workspace.open(s.run,semantic='off') as ws:
            b=Book(ws,s.domain)
            view=check_change(b,dict(target=key))
            yield b,key,view
        if start!=r.observe(s,key,group,ref):
            raise ValueError('阅读建议改变了原有判断')


def run(replies=None):
    r.verify()
    cases=list(r.trials())
    Random(11427).shuffle(cases)
    prompts={}
    rows={}
    for n,(trial,group,_,expected,sample) in enumerate(cases,1):
        rid=f'T{n:02}'
        with setup(group,sample) as (book,key,view):
            row=rows[rid]=dict(trial=trial,expected=expected)
            if not view['packet']:
                row.update(verdict='unavailable',reason=view['reason'])
                continue
            packet=dict(instructions=view['instructions'],materials=view['packet'])
            prompts[rid]=packet
            if replies is None:
                continue
            raw=replies[rid]
            if raw['packet_sha256']!=hash_text(packet):
                raise ValueError('材料变化，不能沿用旧判断')
            result=check_change(book,dict(target=key,ticket=view['ticket'],reply=raw['action']))
            if result['fact_authority'] or result['usable_now'] or result['semantic_support_checked']:
                raise ValueError('阅读越权')
            row.update(verdict=result['verdict'],reason=result['reason'],quote=result['quote'])
    if replies is None:
        return prompts
    if set(prompts)!=set(replies):
        raise ValueError('回放不完整')
    counts={k:dict(Counter(row['verdict'] for row in rows.values() if row['expected']==k))
            for k in ('keep','hold','unknown')}
    return dict(counts=counts,rows=rows,packet_bytes=sum(len(canonical(p).encode()) for p in prompts.values()))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch',type=Path)
    p.add_argument('--full',action='store_true')
    args=p.parse_args()
    if args.batch:
        request=args.batch/'request.json'
        if not request.exists():
            save(request,run())
            print(request)
        else:
            supplied=read(args.batch/'answer.json')
            logs={k:dict(packet_sha256=hash_text(v),action=supplied[k]) for k,v in read(request).items()}
            if set(supplied)!=set(logs):
                raise ValueError('答卷和输入的数量不一致')
            result=run(logs)
            print(result['counts'])
            save(args.batch/'replay.json',logs)
    else:
        result=run(read(HERE/'change_replay42.json'))
        print(canonical(result if args.full else result['counts']))
