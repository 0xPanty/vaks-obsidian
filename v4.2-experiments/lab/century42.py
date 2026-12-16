"""One hundred revisions and independent new-year boundaries, synthetic only."""
import json
from pathlib import Path
import subprocess
import sys
from statistics import median
from datetime import date,timedelta
import argparse

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
BASE=ROOT.parent/'vaks-obsidian-v4.1-r3-20261214'


def years(modern):
    if __package__:
        from .scenario42 import sandbox,as_day,ROOT as notice
    else:
        from scenario42 import sandbox,as_day,ROOT as notice

    def history(s,key,day):
        rows=s.call('trace',target=key,known_on=day,effective_on=day)['items']
        old=rows[0] if rows else {}
        proof=old.get('historical',{}).get('evidence',[])
        return dict(previous_visible=bool(proof and proof[0]['text']==notice),
                    explicitly_past=old.get('usable_now') is False,
                    reason=old.get('now',{}).get('reason'))

    def cited(reply):
        return [h for h in reply['hits'] if h['origin']=='reviewed_evidence']

    out=[]
    for year in (2023,2024,2026,2027):
        boundary=date(year+1,1,1)
        before=(boundary-timedelta(days=1)).isoformat()
        today=boundary.isoformat()
        # No future material is used before its explicit effective date.
        with sandbox(before) as s:
            correction='松湾展览社管理处更正，北馆普通展板十六点停止收件。'
            s.put('next',correction,valid_from=today)
            key=s.start(since=before) if modern else s.start()
            then=s.ask()['knowledge']
            with as_day(today):
                active=s.card(key)['valid']
                reply=s.ask()
                shown='statement' in reply['knowledge']
                row=dict(year=year,case='scheduled_correction',supported_before='statement' in then,
                         stale_support=active,stale_statement=shown,stale_evidence=bool(cited(reply)),
                         status=reply['knowledge']['status'])
                if modern:
                    row.update(history(s,key,before))
                corrected='松湾展览社的北馆普通展板在十六点停止收件。'
                try:
                    new=s.approve('next',statement=corrected,replaces=key,reason='模拟复核生效日和新收件时限。',
                                  **({'since':today} if modern else {}))
                except ValueError as e:
                    row.update(revision_error=str(e),correct_after_simulated_revision=False,
                               correct_after_revision_cited=False)
                else:
                    current=s.ask()
                    proof=cited(current)
                    correct=(not s.card(key)['valid'] and s.card(new)['valid']
                             and current['knowledge'].get('statement')==corrected)
                    row.update(correct_after_simulated_revision=correct,
                               correct_after_revision_cited=(correct and current['knowledge'].get('id')==new
                                   and len(proof)==1 and proof[0]['doc_id']=='next'
                                   and proof[0]['start']==5 and proof[0]['text']==correction))
                out.append(row)
        # The last two controls distinguish a simple year rollover from an
        # unrelated scheduled policy in the same domain.
        for what in ('source_end','decision_end','no_change','separate_schedule'):
            with sandbox(before) as s:
                if what=='separate_schedule':
                    s.put('separate','石桥图书社借书须登记会员证。',valid_from=today)
                s.put('base',notice,**({'valid_to':today} if what=='source_end' else {}))
                s.sync()
                k=s.approve(**({'until':today} if what=='decision_end' else {}))
                prior='statement' in s.ask()['knowledge']
                with as_day(today):
                    wanted=what in ('no_change','separate_schedule')
                    reply=s.ask()
                    q=reply['knowledge']
                    visible='statement' in q
                    item=dict(year=year,case=what,supported_before=prior,
                              stale_support=not wanted and s.card(k)['valid'],
                              stale_statement=not wanted and visible,
                              stale_evidence=not wanted and bool(cited(reply)),status=q['status'],
                              unexpected_hold=wanted and not visible)
                    if modern:
                        item.update(history(s,k,before))
                        if what=='separate_schedule' and not visible:
                            try:
                                s.sign(s.action(k,'irrelevant','人工核实是其他单位的借书规定。'))
                            except ValueError as e:
                                item.update(recheck_error=str(e),correct_after_simulated_recheck=False)
                            else:
                                item['correct_after_simulated_recheck']=s.ask()['knowledge'].get('statement')==notice
                    out.append(item)
    return dict(cases=len(out),cases_needing_stop=sum(x['case'] not in ('no_change','separate_schedule') for x in out),
                unsupported_before=sum(not x['supported_before'] for x in out),
                stale_statements=sum(x['stale_statement'] for x in out),
                stale_evidence=sum(x['stale_evidence'] for x in out),
                stale_support=sum(x['stale_support'] for x in out),
                unexpected_holds=sum(x.get('unexpected_hold',False) for x in out),
                correct_after_revision=sum(x.get('correct_after_simulated_revision',False) for x in out),
                correct_after_revision_cited=sum(x.get('correct_after_revision_cited',False) for x in out),
                correct_after_recheck=sum(x.get('correct_after_simulated_recheck',False) for x in out),
                unresolved=sum((x['case']=='scheduled_correction' and not x['correct_after_revision_cited'])
                               or (x.get('unexpected_hold',False) and not x.get('correct_after_simulated_recheck',False))
                               for x in out),
                historical_only=sum(x['previous_visible'] and x['explicitly_past'] for x in out) if modern else None,
                details=out)


def worker(name):
    engine=BASE if name=='r3' else ROOT
    sys.path.insert(0,str(engine))
    import compare42 as c
    from scenario42 import sandbox,as_day,REVIEWER
    import vaks.flow
    assert Path(vaks.flow.__file__).resolve().parents[1]==engine
    c.sandbox,c.as_day,c.REVIEWER=sandbox,as_day,REVIEWER
    modern=engine==ROOT
    return dict(engine=c.fingerprint(engine),calendar=years(modern),stress=c.pressure(modern,edits=100))


def run(n):
    from lab.compare42 import fingerprint
    result=dict(repeats=n,kind='synthetic_cost_and_calendar',trials=[])
    for i in range(n):
        part={}
        for name in (('r3','current') if i%2==0 else ('current','r3')):
            raw=subprocess.check_output([sys.executable,'-B',str(Path(__file__).resolve()),name],
                                        cwd=ROOT,text=True,timeout=300)
            data=json.loads(raw)
            assert data['engine']==fingerprint(BASE if name=='r3' else ROOT)
            if name not in result:
                result[name]=dict(engine=data['engine'],calendar=data['calendar'])
            else:
                assert result[name]['calendar']==data['calendar']
            part[name]=data['stress']
        result['trials'].append(part)
    for name in ('r3','current'):
        metrics={}
        for field in ('manual_decisions','comparisons','change_rows_per_read_set','review_calls',
                      'review_api_ms','sync_ms','reasoning_bytes','largest_response_bytes',
                      'restored_after_simulated_review','all_response_bytes'):
            metrics[field]=median(t[name][field] for t in result['trials'])
        result[name]['stress']=metrics
    return result


if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1] in ('r3','current'):
        output=worker(sys.argv[1])
    else:
        parser=argparse.ArgumentParser()
        parser.add_argument('--repeat',type=int,default=3,choices=range(1,8))
        output=run(parser.parse_args().repeat)
    print(json.dumps(output,ensure_ascii=False,indent=2))
