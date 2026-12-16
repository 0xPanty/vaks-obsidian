"""Post-hoc arithmetic over the predeclared synthetic answer key."""
from __future__ import annotations

from collections import Counter
from statistics import median

from lab.ai4_account import TOTALS,checksum
from lab.ai4_diagnostic import LABEL,PERTURB
from lab.ai4_gold import assess,target
from lab.ai4_plan import DIGEST,PLAN
from vaks.learning import require

F=PLAN['comparison']


def counts(states):
    keys=('correct','wrong','unanswered','stale','false_pause','false_allow','read_wrong')
    return dict(n=len(states),**{k:sum(r[k] for r in states) for k in keys},
                must_allow=sum(s['expected']=='allow' for s in states),
                expected=dict(Counter(s['expected'] for s in states)),
                missing_items=sum(bool(s['missing']) for s in states),
                found_omitted_items=sum(bool(s['overlooked']) for s in states),
                required_proofs=sum(len(s['required']) for s in states),
                missing_proofs=sum(len(s['missing']) for s in states),
                found_omitted_proofs=sum(len(s['overlooked']) for s in states))


def compare(states,other):
    require(len(states)==len(other),'配对分母不一致。')
    pairs=list(zip(states,other))
    return dict(improved=sum(not a['correct'] and b['correct'] for a,b in pairs),
                regressed=sum(a['correct'] and not b['correct'] for a,b in pairs),
                both_correct=sum(a['correct'] and b['correct'] for a,b in pairs),
                neither_correct=sum(not a['correct'] and not b['correct'] for a,b in pairs))


def cost(rows):
    totals={k:sum(x[k] for x in rows) for k in TOTALS}
    totals.update(ms=round(totals.pop('elapsed_us')/1000,3),
                  real_model_cost=None,human_review_minutes=None,
                  cap_failures=sum(x['budget_exhausted'] for x in rows))
    return totals


def summarise(frozen,diagnostics,trial,cases):
    expect=[(c,b) for c in cases for b in (True,False)]
    ids=[(c.name,b) for c,b in expect]
    order=lambda rows:[(x['id'],x['related']) for x in rows]
    require(order(frozen)==order(diagnostics)==ids and len(set(ids))==24,
            '观察行不完整或顺序不对。')
    index={(x['id'],x['related'],x['path']):x for x in trial}
    require(len(index)==len(trial)==144,'终题路径缺失或重复。')
    baselines={}
    views=[]
    for (c,b),row,raw in zip(expect,frozen,diagnostics):
        require(row['seal']==raw['seal']==checksum(row['hints']),'核对组混入了别的观点。')
        for stage,tag in [('C','D1'),('E','D2')]:
            t=target(c,b,stage)
            v=row['hints'][tag]
            views.append(v['claim']==LABEL[t.state] and {x['source'] for x in v['cited']}==t.docs
                         and (t.state=='deny' or set(v['conditions'])==t.gaps))
    prep=dict(n=len(frozen),prewritten=len(views),claims_correct=sum(views),
              updated_relevant=sum(x['related'] and x['versions']==2 for x in frozen),
              updated_unrelated=sum(not x['related'] and x['versions']!=1 for x in frozen),
              totals=cost([x['totals'] for x in frozen]))
    diagnosis={}
    for key in F['diagnostics']:
        d=[r['diagnostic'][key] for r in diagnostics]
        states=[assess(c,b,x['out'],'E') for (c,b),x in zip(expect,d)]
        baselines[key]=states
        diagnosis[key]=dict(**counts(states),pair_vs_redo=compare(baselines['redo'],states),
                            wire=cost([x['totals'] for x in d]),
                            extra_bytes=sum(x['added_bytes'] for x in d))
        if 'stress' in d[0]:
            stressed=[assess(c,b,x['stress']['out'],'E') for (c,b),x in zip(expect,d)]
            diagnosis[key]['stress']=dict(**counts(stressed),pair_vs_redo=compare(baselines['redo'],stressed),
                                          wire=cost([x['stress']['totals'] for x in d]))
    interventions={}
    for key in PERTURB:
        d=[r['edits'][key] for r in diagnostics]
        states=[assess(c,b,x['out'],'E',key) for (c,b),x in zip(expect,d)]
        full=[(a,x) for a,x in zip(baselines['redo'],d) if a['expected']=='allow']
        interventions[key]=dict(**counts(states),otherwise_sufficient=len(full),
            allow_after=sum(x['out']['result']=='allow' for a,x in full),
            role_changed=sum(x['out']['result']!=a['expected'] for a,x in zip(baselines['redo'],d)),
            wire=cost([x['totals'] for x in d]))
    routes={}
    scored={}
    details=[]
    for path in F['paths']:
        group=[index[n,b,path] for n,b in ids]
        states=[assess(c,b,x['output']) for (c,b),x in zip(expect,group)]
        scored[path]=states
        timing=[v for x in group for v in x['latency_us']]
        all_entries=[r for x in group for r in x['ledger']]
        disc=[r for r in all_entries if r['phase'].startswith('discover/')]
        routes[path]=dict(**counts(states),
            retained_on_five=cost([x['totals']['5'] for x in group])['stored_bytes'],
            reuses={str(n):cost([x['totals'][str(n)] for x in group]) for n in F['repeats']},
            median_ms=round(median(timing)/1000,3),first_ms=round(median(x['latency_us'][0] for x in group)/1000,3),
            max_ms=round(max(timing)/1000,3),median_originals=median(len(x['output']['read']) for x in group),
            max_packet_sources=max(x.get('max_slots',0) for x in all_entries),
            max_packet_chars=max(x.get('max_chars',0) for x in all_entries),
            discovery=dict(Counter(r['status'] for r in disc)),
            discovery_without_pointer=sum(not r['pointers'] for r in disc),
            discovery_pointers=sum(r['pointers'] for r in disc),
            selections=dict(Counter(r['output']['selected'] for r in group)),
            failed_review=sum(r['phase'].startswith('review/') and r['status']=='unavailable' for r in all_entries),
            unrelated_recalculations=sum(r['phase']=='review/U' and r.get('calls',0)>0 for r in all_entries),
            independent_replies_with_history_hidden=sum(bool(x['review'].get('omitted')) and st['correct']
                                                           for st,x in zip(states,group)))
        for x,st in zip(group,states):
            detail={k:sorted(v) if isinstance(v,(set,frozenset)) else v for k,v in st.items()}
            details.append(dict(id=x['id'],related=x['related'],path=path,**detail))
    for path in F['paths']:
        routes[path]['pair_vs_wide']=compare(scored['W+'],scored[path])
        routes[path]['pair_vs_direct']=compare(scored['W'],scored[path])
    def inputs(n,b,p):
        return [r.get('packet_hash') for r in index[n,b,p]['ledger'] if r['phase'].startswith('discover/F')]
    equality=dict(
        W_wider=sum(len(index[n,b,'W+']['output']['read'])>len(index[n,b,'W']['output']['read']) for n,b in ids),
        L_P_answer=sum(index[n,b,'L']['reader_packets']==index[n,b,'P']['reader_packets'] for n,b in ids),
        L_P_both_attempted=sum(bool(inputs(n,b,'L')[0]) and bool(inputs(n,b,'P')[0]) for n,b in ids),
        L_P_discovery=sum(bool(inputs(n,b,'L')[0]) and inputs(n,b,'L')==inputs(n,b,'P')*5 for n,b in ids),
        Q_D_answer=sum(index[n,b,'Q']['reader_packets']==index[n,b,'D']['reader_packets'] for n,b in ids))
    return dict(plan=DIGEST,independent_chains=len(cases),branches=len(ids),outputs=len(trial),
                family_counts=dict(Counter(c.family for c in cases)),reader='deterministic-local',
                real_model=None,preparation=prep,diagnostic=diagnosis,edits=interventions,
                routes=routes,checks=equality,per_output=details)
