"""Public synthetic stress cases authored after the first six-passage design."""
from contextlib import contextmanager
import json
from pathlib import Path
from random import Random

from lab.batch_history42 import prior_hash
from lab.batch_selection42 import noise
from lab.scenario42 import sandbox
from vaks.common import canonical
from vaks.batch42 import reading_options
from vaks.initiative42 import Inquiry, NO_AUTHORITY
from vaks.learning import hash_text,require
from vaks.notebook import Book
from vaks.workspace import Workspace

HERE=Path(__file__).parent
CASES=json.loads((HERE/'batch_challenge42.json').read_text(encoding='utf-8'))
MODES={k:reading_options(k) for k in ('fixed','wide','active')}


@contextmanager
def study(index,split):
    record=CASES[index]
    all_items=record['facts']+record['extras']+list(noise)
    permutation=list(range(len(all_items)))
    Random(20140427+index).shuffle(permutation)
    ids=[f'r{x:02d}' for x in permutation]
    with sandbox(domain='见闻') as s:
        newer=set(range(split))|{3,6}
        for i,body in enumerate(all_items):
            if i not in newer:
                s.put(ids[i],body)
        s.sync()
        s.put('seed',record['seed'])
        for i,body in enumerate(all_items):
            if i in newer:
                s.put(ids[i],body)
        rev=s.sync()['revision']
        with Workspace.open(s.run,semantic='off') as ws:
            yield Book(ws,s.domain),rev,ids[:3]


def task(book,rev,mode):
    return Inquiry(book,'seed',revision=rev,**MODES[mode])


def assignment(reader,i):
    return list(MODES)[(reader+i)%3]


def requests(reader,answers):
    packets={}
    for i in range(len(CASES)):
        key='Q'+str(i+1)
        with study(i,i%4) as (book,rev,needed):
            t=task(book,rev,assignment(reader,i))
            for a in answers.get(key,[]):
                t.step(a)
            if not t.finished:
                packets[key]=t.packet()
    return packets


def selection():
    profiles={k:dict(MODES[k],batch=True) for k in ('fixed','wide')}
    profiles.update({k+'_old':dict(v,batch=False) for k,v in list(profiles.items())})
    reports={k:dict(full=0,found=0,chars=0,input_bytes=0,by_split=[0]*4,misses=[]) for k in profiles}
    for index,record in enumerate(CASES):
        for split in range(4):
            with study(index,split) as (book,rev,needed):
                for k,opts in profiles.items():
                    t=Inquiry(book,'seed',revision=rev,**opts)
                    size=len(canonical(t.packet()).encode())
                    got={r['doc_id'] for r in t.refs.values()}
                    n=len(got&set(needed))
                    report=reports[k]
                    report['full']+=int(n==3)
                    report['found']+=n
                    report['chars']+=t.read
                    report['input_bytes']+=size
                    report['by_split'][split]+=int(n==3)
                    if n!=3 and record['name'] not in report['misses']:
                        report['misses'].append(record['name'])
    return reports


def readers():
    log=json.loads((HERE/'batch_extra_reads42.json').read_text(encoding='utf-8'))
    require(len(log)==len(CASES) and hash_text(log)=='8b7af72029ce3f62228eaec47f841a267c27a2a93115737b8c852bfd20d4faef','加测记录有变化。')
    totals={k:dict(calls=0,visible=0,cited=0,input_bytes=0,skips=0) for k in MODES}
    rows=[]
    for i,entry in enumerate(log):
        require(set(entry)==set(MODES),'对照缺项。')
        result={}
        with study(i,i%4) as (book,rev,needed):
            for k in MODES:
                record=entry[k]
                require(record['reader'] in (1,2,3) and assignment(record['reader']-1,i)==k,'阅读者不匹配。')
                t=task(book,rev,k)
                outcome=None
                size=0
                rounds=[]
                for step in record['steps']:
                    packet=t.packet()
                    require(prior_hash(packet)==step['packet_sha256'],'加测输入变化。')
                    rounds.append(list(packet['materials']))
                    size+=len(canonical(packet).encode())
                    outcome=t.step(step['action'])
                require(outcome and outcome['metrics']['input_bytes']==size and
                        all(outcome.get(key) is False for key in NO_AUTHORITY),
                        '加测未完成或越权。')
                for tag,ref in outcome.get('evidence',{}).items():
                    require(ref['text']==t.rows[tag]['text'],'引用不匹配。')
                chosen={r['doc_id'] for r in t.refs.values()}
                used={item['doc_id'] for item in outcome.get('evidence',{}).values()}
                visible=set(needed)<=chosen
                cited=set(needed)<=used and outcome['status']=='needs_reconciliation' and not outcome.get('conflict')
                totals[k]['calls']+=len(t.log)
                totals[k]['visible']+=int(visible)
                totals[k]['cited']+=int(cited)
                totals[k]['input_bytes']+=size
                totals[k]['skips']+=int(outcome['status']=='skipped')
                result[k]=dict(visible=visible,cited=cited,bytes=size,reader=record['reader'],rounds=rounds,
                               missing=len(set(needed)-used),required=[k for k,v in t.refs.items() if v['doc_id'] in needed],
                               action=record['steps'][-1]['action'],rows=t.rows,questions=t.questions,
                               missed=[v for v,doc in zip(CASES[i]['facts'],needed) if doc not in used])
        case=CASES[i]
        rows.append(dict(title=case['name'],goal=case['why'],methods=result,seed=case['seed'],kind='近似材料',
                         peers=case['facts'][:i%4]+[case['extras'][0],case['extras'][3]]))
    return dict(totals=totals,cases=rows)


if __name__=='__main__':
    print(readers()['totals'])
    print(selection())
