"""Order approved records within the same subject. Both methods see identical candidates."""
from pathlib import Path
from time import perf_counter
import json
from statistics import median

from .scenario42 import sandbox
from vaks.rerank import SPEC
from .compare42 import fingerprint, ROOT, INPUT

FILE=Path(__file__).with_suffix('.json')


def trial(s, label, q, expected, expected_text):
    row=dict(label=label,q=q,expected_source=expected_text)
    member_sets=[]
    for method in ('lexical','local'):
        start=perf_counter()
        packet=s.call('trace',question=q,method=method)
        elapsed=1000*(perf_counter()-start)
        items=packet['items']
        assert all('historical' not in item and not item['usable_now'] for item in items)
        ids=[it['id'] for it in items]
        member_sets.append(set(ids))
        correct=False
        if ids:
            detail=s.call('trace',target=ids[0])
            correct=(ids[0]==expected and not detail['usable_now'] and
                     detail['items'][0]['historical']['evidence'][0]['text']==expected_text)
        row[method]=dict(first_and_cited=correct,matched=len(ids),
                         titles=[it['topic'] for it in items],
                         position=1+ids.index(expected) if expected in ids else None,
                         reranked=packet['reranked'],ms=round(elapsed,3))
    assert member_sets[0]==member_sets[1]
    return row


def real_competition():
    rows=[]
    for who,alias,topics in json.loads(FILE.read_text()):
        with sandbox() as s:
            for i,(_,fact,_) in enumerate(topics):
                s.put('doc'+str(i),who+'规定，'+fact)
            s.sync()
            ids=[]
            for i,(topic,fact,_) in enumerate(topics):
                ids.append(s.approve('doc'+str(i),subject=who,aliases=[alias],topic=topic,scope=who,
                                     statement=fact,reason='原通知载有办理细则。',exceptions='其他事项须另行核对。'))
            for i,(topic,fact,q) in enumerate(topics):
                rows.append(trial(s,topic,q,ids[i],who+'规定，'+fact))
    return rows


def replay():
    rows=[]
    for group in json.loads(INPUT.read_text()):
        for c in group:
            claim={k:c[k] for k in ('subject','aliases','topic','scope','statement','exceptions')}
            who=c['subject']
            with sandbox() as s:
                s.put('setting',c['statement']+'\n'+c['exceptions'])
                s.put('other','竹林读写会的常务会议在中厅举行。')
                s.put('side',who+'的年度回顾由秘书存档。')
                s.sync()
                key=s.approve('setting',**claim,reason='本次公开说明在同一对象和范围下列明。')
                s.approve('other',subject='竹林读写会',topic='常务会议',scope='竹林读写会',
                          statement='常务会议在中厅举行。',aliases=[],exceptions='不适用于临时会议。',reason='见会议通知。')
                s.approve('side',subject=who,topic='年度回顾存档',scope=who+'的年度回顾',
                          statement=who+'的年度回顾由秘书存档。',aliases=c['aliases'],exceptions='不含草稿。',reason='年度回顾说明。')
                for q in c['positive']:
                    rows.append(trial(s,c['topic'],q,key,c['statement']))
    return rows


def summary(rows):
    return dict(count=len(rows),reranked_queries=sum(r['local']['reranked']>0 for r in rows),
                lexical=sum(r['lexical']['first_and_cited'] for r in rows),
                local=sum(r['local']['first_and_cited'] for r in rows),
                gains=sum(r['local']['first_and_cited'] and not r['lexical']['first_and_cited'] for r in rows),
                losses=sum(r['lexical']['first_and_cited'] and not r['local']['first_and_cited'] for r in rows),
                lexical_median_ms=round(median(r['lexical']['ms'] for r in rows),3),
                local_median_ms=round(median(r['local']['ms'] for r in rows),3))


if __name__=='__main__':
    same=real_competition()
    dev=replay()
    print(json.dumps(dict(engine=fingerprint(ROOT),model_spec=SPEC,
            separate_set=summary(same),replay=summary(dev),cold_ms=same[0]['local']['ms'],
            results=[same,dev]),indent=2,ensure_ascii=False))
