"""Repeatable, synthetic association comparison. No user paths or model credentials."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import time

from lab.scenario42 import sandbox
from vaks.common import canonical
from vaks.initiative42 import Inquiry
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.pipeline import compare
from vaks.workspace import Workspace

HERE=Path(__file__).parent
FIXTURE='494d486a4bb5c47d553db8e98223090eb72e997e4d84af0ce86e90e219358041'
FRESH='429693b35379d55d803457481861aa70507c4d0273165043b7bfd65ac3e2a6be'
CAP=640
LIMIT=4
MODES={'active':dict(initial=2,rounds=2),'direct':dict(initial=4,rounds=0),
       'compact':dict(initial=4,rounds=0,compact=True),
       'mixed_active':dict(initial=2,rounds=2),'mixed_direct':dict(initial=4,rounds=0),
       'mixed_reserve':dict(initial=4,rounds=1),'mixed_six':dict(initial=6,rounds=0)}
MODES.update(fresh_reserve=dict(initial=4,rounds=1),fresh_six=dict(initial=6,rounds=0))


def cases(fresh=False):
    data=(HERE/('fresh_cases42.json' if fresh else 'initiative_cases42.json')).read_bytes()
    if sha256(data).hexdigest()!=(FRESH if fresh else FIXTURE):
        raise ValueError('合成开发材料已变化')
    values=json.loads(data)
    Random(721045).shuffle(values)
    return {f'R{i:02}':c for i,c in enumerate(values,1)}


def group(mode):
    """Same arrivals in a common pool. No domain tags or task labels in the IDs."""
    base=cases(fresh=mode.startswith('fresh_'))
    if not mode.startswith(('mixed_','fresh_')):
        return base
    rows=[(rid,name,text) for rid,c in base.items() for name,text in c['documents'].items()]
    Random(43219).shuffle(rows)
    keys={(rid,name):f'doc{i}' for i,(rid,name,_) in enumerate(rows,1)}
    docs={keys[rid,name]:text for rid,name,text in rows}
    return {rid:dict(c,documents=docs,needed=[keys[rid,k] for k in c['needed']])
            for rid,c in base.items()}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, value):
    with Path(path).open('x',encoding='utf-8') as fh:
        json.dump(value,fh,ensure_ascii=False,indent=2,allow_nan=False)
        fh.write('\n')


@contextmanager
def setup(c):
    with sandbox(domain='读书会') as s:
        for k,v in c['documents'].items():
            s.put(k,v)
        s.sync()
        s.put('arrival',c['arrival'])
        event=s.sync(defer=False,max_chars=CAP)
        with Workspace.open(s.run,semantic='off') as ws:
            yield s,Book(ws,s.domain),event


def resume(task, actions):
    out=None
    for entry in actions:
        if out or entry['packet_sha256']!=hash_text(task.packet()):
            raise ValueError('回放的阅读材料、顺序或预算不一致')
        out=task.step(entry['action'])
    return out


def replay(c, mode, actions, *, probe=False):
    with setup(c) as (s,b,event):
        start=time.monotonic()
        limit=6 if mode.endswith(('_reserve','_six')) else 5 if mode=='compact' else LIMIT
        task=Inquiry(b,'arrival',revision=event['revision'],chars=CAP,limit=limit,**MODES[mode])
        if mode=='compact' and not task.compact:
            raise ValueError('通读组存在未读到的完整原件')
        out=resume(task,actions)
        if probe:
            return None if out else task.packet()
        if not out:
            raise ValueError('缺少最终决定')
        ms=round((time.monotonic()-start)*1000,2)
        old=compare(b,'arrival','arrival',budget=CAP,selection_budget=CAP)
        if task.refs['C']['excerpt_sha256']!=old['trigger']['excerpt_sha256']:
            raise ValueError('触发段不一致')
        if s.call('status')['revision']!=event['revision'] or out['usable_now'] or out['fact_authority']:
            raise ValueError('联想改变了账本或权限')
        old_refs=[h['doc_id'] for h in old['hits'][:limit]]
        seen=[ref['doc_id'] for k,ref in task.refs.items() if k!='C']
        selected=[ref['doc_id'] for k,ref in out.get('evidence',{}).items() if k!='C']
        needed=set(c['needed'])
        return dict(id=c['id'], proposal=out['status']=='pending_review',
                    positive=bool(needed), old_packet=old_refs, seen=seen, selected=selected,
                    old_covers=bool(needed) and needed<=set(old_refs),
                    covers=bool(needed) and needed<=set(seen),
                    exact=bool(needed) and needed==set(selected),
                    skipped=out['status']=='skipped', local_ms=ms,
                    result={k:v for k,v in out.items() if k not in {'checksum','ticket','ledger'}},
                    metrics=out['metrics'])


def batch(folder, mode):
    """Read previously supplied plain JSON decisions. Only public packets leave here."""
    folder=Path(folder)
    dataset=group(mode)
    logs={key:[] for key in dataset}
    for n in range(1,5):
        requests={}
        for rid,c in dataset.items():
            packet=replay(c,mode,logs[rid],probe=True)
            if packet is not None:
                requests[rid]=packet
        if not requests:
            save(folder/'replay.json',logs)
            return
        request=folder/f'request{n}.json'
        if request.exists():
            if read(request)!=requests:
                raise ValueError('待答材料不一致')
        else:
            save(request,requests)
        response=folder/f'answer{n}.json'
        if not response.exists():
            print(request,len(requests))
            return
        supplied=read(response)
        if set(supplied)!=set(requests):
            raise ValueError('多答或漏答')
        for k,v in supplied.items():
            logs[k].append(dict(action=v,packet_sha256=hash_text(requests[k])))
    raise ValueError('阅读回合超出上限')


def score(mode,logs):
    data=group(mode)
    if set(data)!=set(logs):
        raise ValueError('回放不完整')
    rows={k:replay(c,mode,logs[k]) for k,c in data.items()}
    stats={k:sum(int(row[k]) for row in rows.values())
           for k in ('positive','proposal','old_covers','covers','exact')}
    stats['negative_skips']=sum(not r['positive'] and r['skipped'] for r in rows.values())
    stats['false_proposals']=sum(not r['positive'] and r['proposal'] for r in rows.values())
    stats['unmet']=sum(r['positive'] and not r['exact'] for r in rows.values())
    for k in ('reader_calls','read_chars','search_calls','input_bytes','output_bytes','raw_hits'):
        stats[k]=sum(r['metrics'][k] for r in rows.values())
    return dict(stats=stats,rows=rows)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch',type=Path)
    p.add_argument('--mode',choices=MODES)
    p.add_argument('--full',action='store_true')
    args=p.parse_args()
    if args.batch:
        if not args.mode:
            p.error('缺少 --mode')
        batch(args.batch,args.mode)
    else:
        records=read(HERE/'initiative_replay42.json')
        records.update(read(HERE/'fresh_replay42.json'))
        for mode in MODES:
            report=score(mode,records[mode])
            print(mode,canonical(report if args.full else report['stats']))
