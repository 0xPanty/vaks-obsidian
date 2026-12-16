"""Fork each tentative association into two independent changes in fresh lab runs."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from random import Random

from lab.initiative42 import HERE, Inquiry, group, read, save, setup, resume
from vaks.learning import hash_text


def load_draft(s, b, revision, log, mode):
    if mode == 'active':
        return resume(Inquiry(b, 'arrival', revision=revision), log)
    if mode not in ('mixed_reserve', 'compact'):
        raise ValueError('未复跑的阅读方式')
    turns=[]
    payload=dict(doc_id='arrival', revision=revision, turns=turns)
    for item in log:
        step=s.call('inquire', payload)
        if hash_text(step['request'])!=item['packet_sha256']:
            raise ValueError('默认入口与模型实际阅读的材料不一致')
        turns.append(dict(packet_sha256=step['packet_sha256'], action=item['action']))
    return s.call('inquire', payload)


def evaluate(replies=None, *, mode='active'):
    queries={}
    rows={}
    logs=read(HERE/'initiative_replay42.json')[mode]
    items=[(key,c,v) for key,c in group(mode).items() for v in c['changes']]
    Random(561212).shuffle(items)
    for i,(key,c,v) in enumerate(items,1):
        rid=f'V{i:02}'
        row=rows[rid]=dict(case=key,expected=v['impact'],verdict='unavailable')
        with setup(c) as (s,b,event):
            draft=load_draft(s,b,event['revision'],logs[key],mode)
            if draft['status']!='pending_review':
                continue
            s.put('e',v['body'])
            e=s.sync(defer=False)
            view=s.call('draft-impact', draft=draft)
            packet=view['packet']
            if not packet:
                row['reason']=view['reason']
                continue
            queries[rid]=packet
            if replies is None:
                continue
            record=replies[rid]
            if hash_text(packet)!=record['packet_sha256']:
                raise ValueError('待核推论或更新材料改变')
            result=s.call('draft-impact', draft=draft,ticket=view['ticket'],reply=record['action'])
            if result['usable_now'] or result['fact_authority'] or s.call('status')['revision']!=e['revision']:
                raise ValueError('推论被写入或越权')
            row.update({k:result[k] for k in ('status','quote','affected','reason','verdict','citation')})
    if replies is None:
        return queries
    if set(queries)!=set(replies):
        raise ValueError('更新回放不完整')
    return dict(counts={tag:dict(Counter(v['verdict'] for v in rows.values() if v['expected']==tag))
                        for tag in ('hold','keep')},rows=rows)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--batch',type=Path)
    p.add_argument('--mode',choices=('active','mixed_reserve','compact'),default='active')
    args=p.parse_args()
    if args.batch:
        request=args.batch/'request.json'
        if not request.exists():
            prompts=evaluate(mode=args.mode)
            save(request,prompts)
            print(len(prompts),'次变动')
        else:
            actions=read(args.batch/'answer.json')
            logs={k:dict(packet_sha256=hash_text(v),action=actions[k]) for k,v in read(request).items()}
            if set(actions)!=set(logs):
                raise ValueError('答卷和输入的数量不一致')
            print(evaluate(logs,mode=args.mode)['counts'])
            save(args.batch/'replay.json',logs)
    else:
        path='after_replay42.json' if args.mode=='active' else 'after_'+args.mode+'42.json'
        print(evaluate(read(HERE/path),mode=args.mode)['counts'])
