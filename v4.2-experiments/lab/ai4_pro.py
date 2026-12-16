"""Separate 12-scenario supplement, not a new round of the frozen trial.

Run once with no options for a full machine-readable trace. Replay the scoring
alone with --score PATH. All rates count the expected items, not emitted text.
"""
from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path

from lab.ai4_pro_chronology import diagnostic,relapse,split,sweep
from lab.ai4_pro_demo import replay
from lab.ai4_pro_faults import failures,interrupt,invalid,race,unrelated
from lab.ai4_pro_material import E1,E2,F,MAIN
from lab.ai4_pro_plan import DIGEST,GROUPS,PLAN
from lab.ai4_pro_scopes import results
from vaks.common import canonical


def gather():
    demo=replay()
    return dict(plan=DIGEST,label='public synthetic deterministic development replay',
                demonstration=demo,diagnostic=diagnostic(demo),scan=sweep(),split=split(),
                controls=results(),races={k:race(k) for k in ('manual','writer','withdraw')},
                failures=failures(),invalid=invalid(),interrupt=interrupt(),
                relapse=relapse(),unrelated=unrelated())


def score(trace):
    if trace['plan']!=DIGEST:
        raise ValueError('不是同一份补充协议。')
    rows={}
    def put(i,checks,**metrics):
        rows[GROUPS[i-1]]=dict(checks=checks,pass_all=all(checks.values()),**metrics)
    demo=trace['demonstration']
    v=demo['history']['items']
    scan=trace['scan']
    batches=scan['rechecks']
    expected=PLAN['small_scan']
    fields=['discovery_miss','not_read','read_wrong','revision_not_committed',
            'wrong_history','unnecessary_rewrite']
    failures={k:sum(r[k] for r in batches) for k in fields}
    budget=PLAN['limits']
    put(1,dict(all_active=scan['active']==scan['expected']==expected['active'],
               exhaustive=all(len(set(r['touched']))==expected['active'] and not r['pending'] for r in batches),
               matched=all(r['changed']==[MAIN] and r['rechecked']==1 for r in batches),
               complete=not any(failures.values()) and batches[-1]['wrong_display'] is False,
               under_budget=all(scan['total_cost'][k]<=budget[k] for k in ('calls','input_bytes','output_bytes'))),
        affected=len(batches),controls=sum(r['control_count'] for r in batches),failures=failures,
        current_display_checks=1,current_display_errors=int(batches[-1]['wrong_display']),cost=scan['total_cost'])
    put(2,dict(single_no_rewrite=len(trace['split'])==2 and
               all(x['alone']['events'][0]['status']=='kept' for x in trace['split']),
               combined=all('只证明原题' in x['scopes'][-1] for x in trace['split']),
               same_batch={E1,E2}<={r['quote'] for r in v[1]['origins'].values()},
               narrowed='只证明原题' in v[1]['proposal']['scope']))
    put(3,dict(three_versions=len(v)==3 and [x['checked_batch'] for x in v]==[2,3,4],
               parents=v[2]['parent']==v[1]['version'] and v[1]['parent']==v[0]['version'],
               bridge=demo['rounds'][2]['events'][0]['route']=='draft-impact',
               saw_latest=demo['rounds'][3]['requests'][0]['previous']['proposal']==v[1]['proposal'],
               fresh=F in [r['quote'] for r in v[2]['origins'].values()] and '有提示' in v[2]['proposal']['scope'],
               not_approved=all(not a['fact_authority'] and not a['usable_now'] for a in v),
               no_unconditional_claim=demo['fact']['result']=='pending'))
    controls=trace['controls']
    copied=controls['copies']
    put(4,{k:obs['result']==('allow' if k in ('both','restored') else 'pending')
           for k,obs in copied.items()},n=len(copied))
    alt=controls['alternatives']
    put(5,dict(initial=alt['before']['active_roots']==2 and all(alt['before'].values()),
               alternate=alt['after']==dict(alternate=True,joint=False,pinned=False,other=True,active_roots=1),
               copies_cannot_replace=not alt['copy_supports_joint'],withdrawal_safe=not alt['exposed']))
    amounts=controls['amounts']
    literals=controls['value_history']
    values={k:word in amounts[k]['answer'] for k,word in (
        ('title_per_time','每次上限'),('title_per_year','每年上限'),('table','上限（枚）'),
        ('units','上限（包）'),('header','每年'),('footnote','团队共用'),('moved','团队共用'))}
    put(6,dict(**values,anchored=amounts['moved']['sources'][0]['line']>amounts['footnote']['sources'][0]['line'],
               distinct_context=len({a['context_hash'] for a in amounts.values() if a['context_hash']})==7,
               ambiguous=amounts['repeated']['result']=='pending',
               old_display_closed=all(a.get('prior_display','unavailable')=='unavailable' for a in amounts.values()),
               changed=literals['substantive'] and len(set(literals['views']))==2,
               no_extra_copy=not literals['leak'] and not literals['stored_body']))
    d=controls['dated']
    put(7,dict(no_import=d['same_revision'],correct_then='辛门' in d['before']['answer'],
               correct_now='庚门' in d['after']['answer'],no_backfill=not d['known_before']['seen'],
               earlier='辛门' in d['old_effective']['answer'],later='庚门' in d['old_knowledge_new_effect']['answer'],
               unrelated=d['control_before']['answer']==d['control_after']['answer']))
    races=trace['races']
    manual=races['manual']
    revoke=races['withdraw']
    put(8,dict(blocked=all(x['late']['status']=='pending' and not x['late']['events']
                             and x['old_display']=='unavailable' and x['changed'] for x in races.values()),
               manual_wins=manual['visible_decisions']==['proposed','manual'] and
                            manual['retry']['events'][0]['parent']==manual['changed'][0],
               no_leak=not revoke['leaked'] and not revoke['current'] and not revoke['visible'],
               writer_once=len(races['writer']['final'])==2))
    faults=trace['failures']
    crash=trace['interrupt']
    bad=trace['invalid']
    put(9,dict(lookup=faults['lookup']['candidates'] is None and not faults['lookup']['cost']['calls'],
               rejects=len(bad['rejected'])==6 and all(x['report']['status']=='pending'
                   and x['through']==3 for x in bad['rejected']),
               gap=len(faults['hole'])==1 and len(faults['other'])==3 and
                   len(faults['current_while_pending'])==1 and MAIN not in faults['current_while_pending'][0],
               no_future=not faults['future_in_first'] and faults['future_in_second'],
               recovered=[x['batch'] for x in faults['complete']]==[2,5,6] and faults['parent_link'],
               real_crash=crash['process_exit']==73 and crash['views_before_retry']==1
                        and len(crash['checkpoint_before_retry'])==1,
               idempotent=not any(x['events'] for x in (bad['again'],crash['again'],faults['repeat']))
                          and len(crash['final'])==2 and len(bad['final'])==3),
        invalid_attempts=len(bad['rejected']),rejected_calls=sum(x['report']['cost']['calls'] for x in bad['rejected']),
        rejected_input_bytes=sum(x['report']['cost']['input_bytes'] for x in bad['rejected']),
        crash_process_cost=None)
    r=trace['relapse']
    tracks=[a for a in r['series'].values() if a['first_absent'] is not None]
    paths=[v for x in r['paths'][1:] for v in x['channels']]
    factual=[x for x in paths if x['path'] in ('direct','links')]
    put(10,dict(follows_link=r['links']>0,early_removal=len(tracks)==6 and all(x['first_absent']==1 for x in tracks),
                no_relapse=not any(x['relapses'] for x in tracks) and not any(x['current_old'] for x in paths),
                answered=len(factual)==6 and all(x['result']=='deny' for x in factual),
                history=r['old_in_history'] and not r['old_after_withdrawal'] and r['versions']==3,
                suggestions=all('有提示' in str(x['scope']) and not x['old_in_answer'] for x in r['suggestions'][2:])),
        previously_present=len(tracks),later_checks=sum(x['later_checks'] for x in tracks),
        relapses=sum(x['relapses'] for x in tracks),
        unresolved_short=sum(x['path']=='short' and not x['result'] for x in paths),
        navigation_or_fallback=sum(x['path'] in ('raw','find') for x in paths))
    worlds=controls['worlds']
    put(11,dict(real=worlds['real']['seen']==['real'],fiction=worlds['fiction']['seen']==['script'],
                marked='仅限虚构' in worlds['fiction']['answer']),
        unlabelled_paste_delivered='paste' in worlds['unlabelled']['seen'])
    u=trace['unrelated']
    put(12,dict(kept=u['unrelated']['events'][0]['status']=='kept' and not u['partition']['events'],
                zero_allowed=u['current']==0 and u['history']==['proposed','abandoned'],
                elsewhere='柳桥' in u['other']['answer']))
    items=trace['diagnostic']['observations']
    base=items[0]
    same=(len({x['source_hash'] for x in items})==1 and trace['diagnostic']['identical_citations'])
    return dict(groups=rows,passed=sum(r['pass_all'] for r in rows.values()),denominator=len(rows),
                diagnostics=dict(independent=1,same_sources=same,
                    groups={r['route']:{k:r[k] for k in ('correct','extra_bytes','input_bytes','output_bytes',
                                                         'calls','elapsed_us')} for r in items},
                    improvements=sum(not base['correct'] and x['correct'] for x in items[1:]),
                    regressions=sum(base['correct'] and not x['correct'] for x in items[1:])),
                human_minutes=None,model=None)


def main():
    parser=ArgumentParser()
    parser.add_argument('--score',type=Path)
    args=parser.parse_args()
    if args.score:
        print(canonical(score(json.loads(args.score.read_text(encoding='utf-8'))['trace'])))
        return
    trace=gather()
    summary=score(trace)
    print(canonical(dict(trace=trace,summary=summary)))
    if summary['passed']!=summary['denominator'] or not summary['diagnostics']['same_sources']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
