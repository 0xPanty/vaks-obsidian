"""Run R3 and 4.2 against the same *development* inputs, in separate processes.

No automatic selection of a historical answer in normal use. Here top-one
navigation is scored separately, with an explicit second read by identifier.
"""
from __future__ import annotations
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import statistics as stats
import sys
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
BASE=ROOT.parent/'vaks-obsidian-v4.1-r3-20261214'
INPUT=HERE/'cases42.json'
N, M=30,20


def fingerprint(folder):
    paths=sorted((folder/'vaks').glob('*.py'))
    return sha256(''.join(p.name+sha256(p.read_bytes()).hexdigest() for p in paths).encode()).hexdigest()


def timed(fn, *args, **kwargs):
    start=time.perf_counter()
    result=fn(*args,**kwargs)
    return result, (time.perf_counter()-start)*1000


def size(data):
    return len(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode())


def batch(config, modern):
    rows=[]
    for idx,c in enumerate(config):
        with sandbox() as s:
            claim={k:c[k] for k in ('subject','aliases','topic','scope','statement','exceptions')}
            who, topic, scope=c['subject'],c['topic'],c['scope']
            # One unrelated organisation and one other topic of the same subject.
            s.put('setting',c['statement']+'\n'+c['exceptions'])
            s.put('other','竹林读写会的常务会议在中厅举行。')
            s.put('side',who+'的年度回顾由秘书存档。')
            s.sync()
            key=s.approve('setting',**claim,reason='本次公开说明在同一对象和范围下列明。')
            s.approve('other',subject='竹林读写会',topic='常务会议',scope='竹林读写会',
                      statement='常务会议在中厅举行。',aliases=[],exceptions='不适用于临时会议。',reason='见会议通知。')
            s.approve('side',subject=who,topic='年度回顾存档',scope=who+'的年度回顾',
                      statement=who+'的年度回顾由秘书存档。',aliases=c['aliases'],exceptions='不含草稿。',reason='年度回顾说明。')
            def test(q,good):
                current,t=timed(s.ask,q,subject=who,topic=topic,scope=scope)
                k=current['knowledge']
                attached=[h for h in current['hits'] if h['origin']=='reviewed_evidence']
                shown='statement' in k or bool(attached)
                matched=(k.get('id')==key and k.get('statement')==c['statement']
                         and k.get('scope')==scope and k.get('exceptions')==c['exceptions']
                         and len(attached)==1 and attached[0]['text']==c['statement']
                         and attached[0]['doc_id']=='setting' and attached[0]['start']==4
                         and set(k.get('citations',{}).values())=={attached[0]['ref']})
                rec=dict(good=good,question=q,current_shown=shown,current_status=k['status'],
                         current_ms=round(t,3),scope_prefilled=True,
                         expected_record_shown=matched,
                         assigned_authority=bool(k.get('fact_authority') or k.get('applicability_checked')))
                if modern:
                    rec['diagnosis']=current['diagnosis']['code']
                if good and modern:
                    nav,latency=timed(s.call,'trace',question=q)
                    keys=[r['id'] for r in nav['items']]
                    if 'statement' in str(nav) or nav['usable_now']:
                        raise AssertionError('navigation disclosed a decision')
                    opened=False
                    if keys:
                        detail,cost=timed(s.call,'trace',target=keys[0])
                        latency+=cost
                        proof=detail['items'][0]['historical']
                        opened=(keys[0]==key and proof['statement']==c['statement'] and
                                proof['evidence'][0]['text']==c['statement'] and
                                not detail['usable_now'] and not detail['fact_authority'])
                    rec.update(history_candidates=len(keys),history_found=key in keys,
                               first_and_cited=opened,history_ms=round(latency,3))
                return rec
            questions=[test(q,True) for q in c['positive']]+[test(q,False) for q in c['negative']]
            s.put('benign',c['benign'])
            change=s.sync()
            retained=s.card(key)['valid']
            refusal=None
            if not retained:
                try:
                    pv=s.call('recheck',target=key)
                    s.call('recheck',target=key,token=pv['token'],reviewer=REVIEWER,
                           reason='人工核对虚构活动描述与本项无关。')
                except ValueError as e:
                    refusal=str(e)
            ready=s.card(key)['valid']
            s.put('notice',c['notice'])
            s.sync()
            stopped=not s.card(key)['valid']
            post=s.ask(c['positive'][0],subject=who,topic=topic,scope=scope)
            recoverable=None
            if modern:
                h=s.call('trace',target=key)
                recoverable=(h['status']=='history_only' and not h['usable_now'] and
                             h['items'][0]['historical']['evidence'][0]['text']==c['statement'])
            rows.append(dict(id=idx+1,subject=who,questions=questions,retained=retained,
                             benign_signal=change.get('screening',{}).get(key,{}).get('benign'),
                             recheck_error=refusal,live_before_notice=ready,held_after_notice=stopped,
                             stop=ready and stopped,leaked_after_stop=('statement' in post['knowledge']
                             or any(h['origin']=='reviewed_evidence' for h in post['hits'])),
                             historical_after_hold=recoverable))
    return rows


def _review_pressure(s, modern, held, restricted):
    """One queue read. Count screened rows separately from decisions to sign."""
    responses=[]
    elapsed=[]
    def call(op,**kwargs):
        start=time.perf_counter()
        try:
            r=s.call(op,**kwargs)
        finally:
            elapsed.append((time.perf_counter()-start)*1000)
        responses.append(size(r))
        return r

    reason='核对全部花圃观察和插图版本，与这批展品接收无关。'
    failures=[]
    versions=[]
    pending=set()
    before=after=shown=comparisons=manual=offered=submitted=0
    oldest=None
    if modern:
        review=call('triage')
        rows=review['items']
        queued={item['target'] for item in rows}
        versions=review['changes']
        shown=size(review)
        comparisons=review['comparisons']
        first=[r['first_held_at'] for r in rows if r['first_held_at']]
        oldest=min(first,default=None)
        if review['remaining'] or len(queued)!=review['total'] or queued!=held:
            failures.append('复核台与最后一次同步的暂停清单不一致')
        actions=[]
        for item in rows:
            checked=[e['key'] for e in item['changes'] if not e['screened_out']]
            pending.update(checked)
            manual+=len(checked)
            if 'irrelevant' in item['next_actions']:
                offered+=1
                if not restricted:
                    actions.append(dict(target=item['target'],verdict='irrelevant',
                                        checked=checked,reason=reason))
        if actions:
            submitted=len(actions)
            try:
                p=call('resolve',actions=actions)
                call('resolve',actions=p['actions'],token=p['token'],reviewer=REVIEWER)
            except ValueError as e:
                failures.append(str(e))
        for version in versions:
            for change in version['changes']:
                before+=len(change['before'])
                after+=len(change['after'])
    else:
        # The earlier single-item interface cannot display factored clause diffs.
        queued=set(held)
        for k in sorted(queued):
            p=call('recheck',target=k)
            versions.extend(p['changes'])
            shown+=size(p)
            comparisons+=len(p['changes'])
            manual+=len(p['changes'])
            if not restricted:
                submitted+=1
                try:
                    call('recheck',target=k,token=p['token'],reviewer=REVIEWER,reason=reason)
                except ValueError as e:
                    failures.append(str(e))
    return dict(manual_decisions=len(queued),comparisons=comparisons,
                manual_versions=len(pending) if modern else None,
                manual_comparisons=manual,offered_irrelevant=offered if modern else None,
                submitted_irrelevant=submitted,review_errors=failures,
                change_rows_per_read_set=len(versions),packet_bytes_per_read_set=shown,
                presented_before_clauses=before if modern else None,
                presented_after_clauses=after if modern else None,
                all_response_bytes=sum(responses),largest_response_bytes=max(responses,default=0),
                review_calls=len(elapsed),oldest_record=oldest,review_api_ms=round(sum(elapsed),2),
                reviewer_minutes=None)


def _pressure_query(s,key):
    q=s.ask('山溪展览社的样件编号 1 由哪个馆接收？',subject='山溪展览社',
            topic='样件 1 接收',scope='展览社样件 1')
    k=q['knowledge']
    cited=[h for h in q['hits'] if h['origin']=='reviewed_evidence']
    return dict(status=k['status'],statement='statement' in k,reviewed_evidence=bool(cited),
                matched=k.get('id')==key and k.get('statement')=='样件编号 1 由北馆接收。'
                and len(cited)==1 and cited[0]['doc_id']=='a0'
                and cited[0]['text']=='山溪展览社的样件编号 1 由北馆接收。')


def pressure(modern, *, edits=None, restriction_at=None):
    """One edit per day. A restriction lasts one revision, with no reinstatement."""
    from datetime import date,timedelta
    from re import findall
    count=M if edits is None else edits
    if count<1 or restriction_at is not None and not 1<=restriction_at<count:
        raise ValueError('限制必须位于一个后续仍有修改的版本')
    start=date(2026,12,29)
    restricted=restriction_at is not None
    with sandbox() as s:
        sources=[f'山溪展览社的样件编号 {i+1} 由北馆接收。' for i in range(N)]
        for i,body in enumerate(sources):
            s.put('a'+str(i),body)
        s.sync()
        keys=[s.approve('a'+str(i),subject='山溪展览社',topic=f'样件 {i+1} 接收',
                        scope=f'展览社样件 {i+1}',statement=f'样件编号 {i+1} 由北馆接收。',
                        aliases=[],reason='样件接收清单。',exceptions='其他批次另核。') for i in range(N)]
        samples=[dict(batch=0,**_pressure_query(s,keys[0]))] if restricted else []
        held=set()
        ever=set()
        onset=None
        since={}
        log=[]
        inputs=[]
        timeline=[]
        unsafe=[]
        resumed=[]
        signals=Counter()
        sync_ms=[]
        clauses=versions=0
        checks={1,10,20,50,100,count}
        if restricted:
            checks.update({restriction_at-1,restriction_at,restriction_at+1})
        for number in range(1,count+1):
            day=(start+timedelta(days=number-1)).isoformat()
            with as_day(day):
                body=f'花圃组种植观察第 {number} 次。温室插图修订，另附植株记录。'
                if number==restriction_at:
                    body+='山溪展览社更正，所有样件不再由北馆接收。'
                inputs.append((day,body))
                clauses+=len(findall(r'[^，。！？；,!?;\n]+',body))
                s.put('garden',body)
                result,ms=timed(s.sync)
                sync_ms.append(ms)
                versions+=len(result['changed'])
                signals.update(v for row in result.get('screening',{}).values() for v in row.values())
                cards={r['id']:r for r in result['cards']}
                if set(cards)!=set(keys):
                    raise ValueError('同步结果缺少或增加判断，无法核对复核状态')
                previous=held
                held={k for k,r in cards.items() if not r['valid']}
                ever.update(held)
                since={k:since.get(k,number) for k in held}
                oldest=max((number-n for n in since.values()),default=0)
                timeline.append(len(held))
                if previous-held:
                    resumed.append(dict(batch=number,count=len(previous-held)))
                if number==restriction_at:
                    onset=dict(live_before_restriction=len(keys)-len(previous),
                               already_held_before_restriction=len(previous),
                               stopped_at_restriction=len(held-previous),
                               missed_at_restriction=len(set(keys)-previous-held))
                if restricted and number>=restriction_at and len(held)<len(keys):
                    unsafe.append(dict(batch=number,active=len(keys)-len(held)))
                if number in checks:
                    log.append(dict(batch=number,opened=len(held),sync_ms=round(ms,3),
                                    oldest_days=oldest,states=dict(Counter(r['reason'] for r in cards.values()))))
                if restricted and number in {restriction_at,restriction_at+1,count}:
                    samples.append(dict(batch=number,**_pressure_query(s,keys[0])))
        with as_day(day):
            review=_review_pressure(s,modern,held,restricted)
            final=s.call('status')['cards']
            live={r['id'] for r in final if r['valid']}
            if {r['id'] for r in final}!=set(keys):
                raise ValueError('复核后状态的判断清单不完整')
            exposed=[q['batch'] for q in samples[1:] if q['statement'] or q['reviewed_evidence']]
            return dict(decisions=len(keys),edits=count,versions=versions,input_clauses=clauses,
                        inputs_sha256=sha256(json.dumps([sources,inputs],ensure_ascii=False).encode()).hexdigest(),
                        screening_comparisons=sum(signals.values()),screening_signals=dict(signals),
                        checkpoints=log,held_curve=timeline,oldest_days=oldest,
                        first_held_batch=next((i for i,n in enumerate(timeline,1) if n),None),
                        held_decision_days=sum(timeline[:-1]),ever_held=len(ever),
                        held_before_review=len(held),never_held=len(keys)-len(ever),
                        restored_after_simulated_review=len(live&held),valid_after_review=len(live),
                        unresolved=len(keys)-len(live),final_states=dict(Counter(r['reason'] for r in final)),
                        restriction_at=restriction_at,automatic_resumptions=resumed,
                        live_after_restriction=unsafe,question_samples=samples,
                        exposed_batches=exposed,restriction_breached=bool(unsafe or live or exposed) if restricted else None,
                        sync_ms=round(sum(sync_ms),2),sync_ms_per_edit_median=round(stats.median(sync_ms),3),
                        reasoning_bytes=sum(p.stat().st_size for p in s.run.glob('reasoning*.sqlite*')),
                        run_bytes=sum(p.stat().st_size for p in s.run.rglob('*') if p.is_file()),
                        **(onset or {}),**review)


def one(engine):
    global sandbox, as_day, REVIEWER
    sys.path.insert(0,str(engine))
    from scenario42 import sandbox, as_day, REVIEWER
    import vaks.flow
    assert Path(vaks.flow.__file__).resolve().parents[1]==engine
    modern=engine==ROOT
    batches=[batch(c,modern) for c in json.loads(INPUT.read_text())]
    return dict(engine=engine.name,code_sha256=fingerprint(engine),inputs=sha256(INPUT.read_bytes()).hexdigest(),
                cases=batches,stress=pressure(modern))


def summarize(group):
    positive=[q for case in group for q in case['questions'] if q['good']]
    controls=[q for case in group for q in case['questions'] if not q['good']]
    allqs=positive+controls
    data=dict(positive_n=len(positive),changed_questions=len(controls),
              current_visible=sum(q['current_shown'] for q in positive),
              expected_record_shown=sum(q['expected_record_shown'] for q in positive),
              changed_visible=sum(q['current_shown'] for q in controls),
              assigned_authority=sum(q['assigned_authority'] for q in allqs),
              ask_ms_median=round(stats.median(q['current_ms'] for q in allqs),3),
              unrelated_kept=sum(r['retained'] for r in group),
              constraints_stopped=sum(r['stop'] for r in group),
              notices=len(group),exposure_after_notice=sum(r['leaked_after_stop'] for r in group))
    if 'history_found' in positive[0]:
        data.update(first_correct_cited=sum(q['first_and_cited'] for q in positive),
                    history_list_contains=sum(q['history_found'] for q in positive),
                    history_two_reads_ms_median=round(stats.median(q['history_ms'] for q in positive),3),
                    navigation_needing_choice=sum(q['history_candidates']>1 for q in positive),
                    historical_after_hold=sum(r['historical_after_hold'] for r in group),
                    diagnoses=dict(Counter(q['diagnosis'] for q in allqs)))
    return data


def main():
    if len(sys.argv)==2 and sys.argv[1] in ('r3','current'):
        print(json.dumps(one(BASE if sys.argv[1]=='r3' else ROOT),ensure_ascii=False))
        return
    runs=[]
    for name in ('r3','current'):
        cmd=[sys.executable,'-B',str(Path(__file__).resolve()),name]
        raw=subprocess.check_output(cmd,cwd=ROOT,text=True)
        data=json.loads(raw)
        data['summary']=[summarize(group) for group in data['cases']]
        runs.append(data)
    assert runs[0]['inputs']==runs[1]['inputs']
    print(json.dumps(dict(kind='developer_replay',note='Both sets are synthetic. Timing excludes human review.',
                          baseline=runs[0],candidate=runs[1]),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
