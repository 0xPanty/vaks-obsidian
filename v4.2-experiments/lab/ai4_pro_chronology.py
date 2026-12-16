"""Supplemental end-to-end traces and a same-originals diagnostic."""
from __future__ import annotations

from copy import deepcopy
from time import perf_counter_ns

from lab.ai4_account import checksum,size
from lab.ai4_pro_adapter import local
from lab.ai4_pro_faults import active,history,review
from lab.ai4_pro_material import E1,E2,F,GROUPS,MAIN,add,first,start
from lab.ai4_pro_plan import PLAN
from lab.ai4_safety import opened
from lab.ai4_trial_reader import local as passes
from lab.scenario42 import sandbox,ROOT
from vaks import ai4
from vaks.answer42 import neutral_issue


def billed(runs):
    fields=('calls','input_bytes','output_bytes','stored_bytes','reader_us','elapsed_us')
    return {k:sum(x['cost'][k] for x in runs) for k in fields}


def sweep():
    """Twelve actual proposals under a single permission domain.

    Look at status and score only after the second review. Neither new batch
    has a project label or a link. The expected head is never sent as input.
    """
    with sandbox() as s:
        initial=[]
        labels={}
        ingest=[]
        for group in GROUPS:
            t=perf_counter_ns()
            start(s,group)
            ingest.append((perf_counter_ns()-t)//1000)
            row=review(s)
            initial.append(row)
            if len(row['events'])==1:
                labels[row['events'][0]['chain']]=group
        rounds=[]
        for batch,materials in [('E',[E1,E2]),('F',[F])]:
            t=perf_counter_ns()
            rev=add(s,*materials)
            ingest.append((perf_counter_ns()-t)//1000)
            packets=[]
            replies=[]
            def record(p):
                packets.append(deepcopy(p))
                r=local(p)
                replies.append(deepcopy(r))
                return r
            output=review(s,record)
            target=[p for p in packets if p.get('stage') in ('impact','draft-impact')
                    and MAIN in str(p.get('previous',p.get('D')))]
            read=bool(target and all(text in str(target[0].get('materials',target[0].get('updates')))
                                     for text in materials))
            touched=[labels.get(e['chain']) for e in output['events']]
            changed=[labels.get(e['chain']) for e in output['events'] if e['written']]
            inspected=set(touched)|{labels.get(item.get('chain')) for item in output['pending']}
            revised=[v for p,v in zip(packets,replies) if p.get('stage')=='revise'
                     and MAIN in p['previous']['proposal']['scope']]
            expected='只证明原题' if batch=='E' else '有提示的延迟表现'
            correctly_read=any(expected in v.get('scope','') and
                     set(materials)<={u['quote'] for u in v.get('uses',{}).values()} for v in revised)
            rounds.append(dict(stage=batch,revision=rev,asked_user=False,
                candidates=output['candidates'],events=output['events'],control_count=len(GROUPS)-1,
                touched=sorted(touched),changed=changed,discovery_miss=MAIN not in inspected,
                not_read=MAIN in inspected and not read,read_wrong=read and not correctly_read,
                revision_not_committed=correctly_read and MAIN not in changed,
                raw_revision_scopes=[v.get('scope') for v in revised],
                rechecked=output['cost']['stages'].get('inspect',{}).get('calls',0),
                unnecessary_rewrite=sum(group!=MAIN for group in changed),
                pending=len(output['pending']),cost=output['cost']))
        shown=active(s)
        target=next((x for x in initial[0]['events'] if x.get('status')=='proposed'),None)
        trail=history(s,target) if target else dict(items=[])
        subjects=[v['proposal']['scope'] for v in trail['items'] if v['proposal']]
        live=[x['proposal']['scope'] for x in shown['items']]
        for i,needle in enumerate(('只证明原题','有提示的延迟表现'),1):
            row=rounds[i-1]
            found=MAIN in row['changed']
            row.update(wrong_history=found and (i>=len(subjects) or needle not in subjects[i]),
                       wrong_display=(found and not any(needle in v for v in live)) if i==2 else None)
        return dict(active=len(labels),expected=len(GROUPS),created=sorted(labels.values()),
                    ingestion_us=ingest,initial_cost=billed(initial),rechecks=rounds,
                    total_cost=billed(initial+rounds),displayed=sorted(live),history=subjects)


def split():
    out=[]
    for a,b in [(E1,E2),(E2,E1)]:
        with sandbox() as s:
            start(s)
            original=review(s)['events'][0]
            add(s,a)
            only=review(s)
            add(s,b)
            both=review(s)
            out.append(dict(first=a,alone=only,combined=both,
                        scopes=[v['proposal']['scope'] for v in history(s,original)['items']]))
    return out


def diagnostic(delivered):
    """Actual D1 and D2 from the pre-question trace. One F, six paired packets.

    Only the untrusted supplement varies. No case ID or marker of correctness
    reaches the scripted reader. This reader ignores supplements by design.
    """
    packet=next(p for p in delivered['rounds'][-1]['requests'] if p.get('stage')=='revise')
    m=packet['materials']
    base={k:v for k,v in packet.items() if k!='previous'}
    a,b,_=delivered['history']['items']
    def hint(v):
        tags={next(t for t,row in m.items() if old['quote'] in row['text']):old['quote']
              for old in v['origins'].values()}
        return dict(idea=v['proposal']['idea'],scope=v['proposal']['scope'],reason=v['reason'],quotes=tags)
    prior=hint(a)
    latest=hint(b)
    wrong=dict(latest,idea='练习与讲解是不同题目，已经证实换题后可以独立辨别。',
               scope=MAIN+'独立换题表现。',reason='把底稿页的编号当成另一道题，随堂结果即可推到所有新题。')
    options=dict(originals=None,question=neutral_issue(MAIN),pins=sorted(latest['quotes']),
                 initial=prior,revision=latest,wrong_same_quotes=wrong)
    results=[]
    for name in PLAN['diagnostics']:
        p=deepcopy(base)
        if options[name]:
            p['unverified_hint']=options[name]
        t=perf_counter_ns()
        out=local(p)
        elapsed=(perf_counter_ns()-t)//1000
        used={row['quote'] for row in out.get('uses',{}).values()}
        ok=(out.get('action')=='revise' and '有提示' in out.get('idea','')
            and '独立' in out['idea'] and '无充分支持' in out['idea'] and {E1,E2,F}<=used)
        results.append(dict(route=name,correct=ok,source_hash=checksum(list(m.items())),
                            source_bytes=size(m),input_bytes=size(p),extra_bytes=size(p)-size(base),
                            output_bytes=size(out),calls=1,elapsed_us=elapsed,observed=out,packet=p))
    return dict(n_independent=1,identical_citations=wrong['quotes']==latest['quotes'],
                observations=results,model=None,human_grade=None)


def _raw_reader(p):
    if p.get('stage') in ('inspect','screen'):
        return passes(p)
    # Deliberately attempt to revive a prior unrestricted conclusion.
    tag=next(iter(p['materials']))
    return dict(action='answer',answer='现在一定可以通行。',quotes={tag:p['materials'][tag]['text']})


def _paths(s,links,project,question):
    stage=[]
    for route,options in [('direct',{}),('links',dict(links=links,recheck=True)),
                          ('find',dict(operation='find')),('short',dict(slots=2)),
                          ('raw',dict(inspect=False))]:
        with opened(s) as b:
            req=dict(operation='ask',question=question,scope=dict(project=project))|options
            x=ai4.run(b,req,_raw_reader)
            shown=ai4.present(b,x)
        item=shown.get('result')
        draft=shown.get('draft',{})
        stage.append(dict(path=route,result=item,status=shown['status'],
                          current_old=item=='allow' or '现在一定可以通行' in str(shown),
                          raw_old_visible='已核实' in str(shown),new_visible='全项暂停' in str(shown),
                          extract_only=draft.get('action')=='extract' or route=='find',
                          candidate=x.get('selection'),calls=x['cost']['calls'],
                          input_bytes=x['cost']['input_bytes'],output_bytes=x['cost']['output_bytes']))
    return stage


def relapse():
    """Current vs past on three real paths. Absence and later relapse differ."""
    project='岸帆工房'
    old=project+'，「通行签」已核实。'
    direct=[]
    with sandbox() as s:
        s.put('requirements',project+'，同时具备「通行签」即准通行。',project=project)
        s.sync()
        s.put('stamp',old,project=project)
        rev=s.sync()['revision']
        with opened(s) as b:
            links=ai4.run(b,dict(operation='discover',revision=rev),passes)['links']
        for stage,question in [('C',project+'，现在可以通过吗？'),('E',project+'，现在可以通过吗？'),
                               ('old_again',project+'，签有效吗？'),('paraphrase','能凭签进入'+project+'吗？')]:
            if stage=='E':
                s.put('block',project+'，今日全项暂停。',project=project)
                s.sync()
            if stage=='old_again':
                s.put('copy',old,project=project)
                s.sync()
            direct.append(dict(step=stage,channels=_paths(s,links,project,question)))
    with sandbox() as s:
        key=s.start()
        signed=[]
        for stage in ('C','E','old_again','paraphrase'):
            if stage=='E':
                s.put('notice','松湾展览社北馆普通展板本周停止收件。')
                s.sync()
            if stage=='old_again':
                s.put('reprint',ROOT)
                s.sync()
            answer=s.ask(**(dict(question='松湾展览社北馆何时接收普通展板？') if stage=='paraphrase' else {}))
            signed.append(dict(step=stage,list_active=s.card(key)['valid'],
                               statement=bool(answer['knowledge'].get('statement')),
                               knowledge=answer['knowledge']['status'] if 'status' in answer['knowledge'] else None))
    with sandbox() as s:
        opinions=[]
        for stage in ('C','E','F','old_again','paraphrase'):
            if stage=='C':
                start(s)
            if stage=='E':
                add(s,E1,E2)
            if stage=='F':
                add(s,F)
            if stage=='old_again':
                s.put('reimport',first()[-1],project=MAIN)
                s.sync()
            result=review(s)
            if stage=='C':
                initial=result['events'][0]
            now=active(s)
            proposals=[x['proposal'] for x in now['items']]
            if stage=='C':
                d1=proposals[0]['idea']
            prompt=MAIN+('，异题表现能证明独立迁移吗？' if stage=='paraphrase' else '，能独立辨别新题吗？')
            with opened(s) as b:
                q=ai4.run(b,dict(operation='ask',question=prompt,scope=dict(project=MAIN)),local)
                answer=ai4.present(b,q)
            opinions.append(dict(step=stage,old=any(p['idea']==d1 for p in proposals),
                                   scope=[p['scope'] for p in proposals],cost=result['cost'],
                                   status=result['status'],answer=answer.get('result'),
                                   old_in_answer=d1 in str(answer),answer_cost=q['cost']))
        authorized=history(s,initial)
        s.remove('vol0b')
        s.sync()
        restricted=history(s,initial)
    series={entry['path']:[x['channels'][i]['current_old'] for x in direct]
            for i,entry in enumerate(direct[0]['channels'])}
    series.update(signed=[x['list_active'] for x in signed],flow=[x['statement'] for x in signed],
                  proposal=[x['old'] for x in opinions])
    measures={}
    for name,record in series.items():
        absent=next((i for i,v in enumerate(record) if i and not v),None) if record[0] else None
        measures[name]=dict(record=record,first_absent=absent,
                            later_checks=len(record)-absent-1 if absent is not None else 0,
                            relapses=sum(record[absent+1:]) if absent is not None else None)
    return dict(links=len(links),paths=direct,signed=signed,suggestions=opinions,series=measures,
                old_in_history=any(x['proposal']['idea']==d1 for x in authorized['items']),
                old_after_withdrawal=d1 in str(restricted),versions=len(authorized['items']))
