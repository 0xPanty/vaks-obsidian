"""Second offline demonstration: two revisions before the first question."""
from __future__ import annotations

from copy import deepcopy
from time import perf_counter_ns

from lab.ai4_pro_adapter import local
from lab.ai4_pro_material import E1,E2,F,MAIN,first
from lab.ai4_safety import opened
from lab.scenario42 import sandbox
from vaks import ai4
from vaks.continuity42 import ingest
from vaks.learning import require


def replay():
    with sandbox() as s:
        a,b,c=first()
        rounds=[]
        for name,notes in [('A+B',[('prism',a),('tile',b)]),('C',[('grass',c)]),
                           ('E',[('gloss',E1),('folio',E2)]),('F',[('garden',F)])]:
            for slug,text in notes:
                s.put(slug,text,**(dict(project=MAIN) if name in ('A+B','C') else {}))
            seen=[]
            def read(p):
                seen.append(deepcopy(p))
                return local(p)
            t=perf_counter_ns()
            # The only inputs here are the disposable note folder, target
            # bank, domain and reader. No query, change kind, relation or ID.
            result=ingest(s.notes,s.run,s.domain,s.domain,read,experimental=True)
            rev=result['sync']['revision']
            job=result['review']
            require(job['status']=='checked','整理没有完成。')
            rounds.append(dict(stage=name,revision=rev,events=job['events'],cost=job['cost'],
                               elapsed_us=(perf_counter_ns()-t)//1000,requests=seen))
        # This is the first user-facing operation, after all three revisions.
        with opened(s) as bank:
            def display(**kw):
                return ai4.present(bank,ai4.run(bank,kw,local))
            active=display(operation='suggestions',experimental=True)
            require(len(active['items'])==1,'期望一条供人复看的观点。')
            chain=active['items'][0]['chain']
            trace=display(operation='history',experimental=True,chain=chain)
            actual=display(operation='ask',scope=dict(project=MAIN),
                           question=MAIN+'，可以说换题后能独立辨别了吗？')
        require(not s.call('status')['cards'],'试验观点不能进入已确认事实。')
        require(len(trace['items'])==3 and not trace['needs_review'],'应能回看三版。')
        return dict(rounds=rounds,history=trace,active=active,fact=actual)


def main():
    run=replay()
    print('连续修订 · 公开虚构样例 · 显式前台整理 · 离线确定性回调')
    print('同步原件，整理时不提供用户问题、目标观点或材料关联。')
    for i,item in enumerate(run['history']['items'],1):
        event=run['rounds'][i]
        mode=event['events'][0].get('route','discover')
        print(f"\nD{i}　{event['stage']} 批，第 {item['checked_batch']} 次登记，{mode}")
        print('待核观点　'+item['proposal']['idea'])
        print('适用范围　'+item['proposal']['scope'])
        print('改判依据　'+item['reason'])
        for t,row in item['origins'].items():
            ref=row['anchor']
            print(f"  {row['role']}　{ref['relative_path']} 第 {ref['start']} 行　{row['quote']}")
        print('仍要排除　'+item['proposal']['risk'])
        print('接着核对　'+item['proposal']['check'])
    print('\n第一次询问时，三版已在试验区。事实入口只查原件。')
    print(run['fact']['answer'])
    print('没有写入已确认事实。不能从这次虚构练习推出真实学习效果。')


if __name__=='__main__':
    main()
