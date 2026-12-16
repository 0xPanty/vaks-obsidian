"""Transfer procedures only to fresh evidence. Derived text never enters a query.

A method is a set of searches by example, one per distinct verified passage.
No query terms or model-written instructions are executed. Transfer intersects
the current subject's tokens with a source profile before ranking real lines.
"""
from __future__ import annotations
from collections import Counter
import math
import re
from .blocks import inferred_role
from .cellproof import markup_risks
from .common import digest
from .language import norm,terms
from .learning import usable,text_of,slot
from .policy import cues, validity
from .evidence import ranges_outside


def tokens(s):
    return {t for t in terms(s) if not t.startswith(':') and t.isalpha() and len(t)>1}


def mention(label,text):
    q=norm(label)
    if len(q)<2:
        return False
    return re.search(r'(?<![a-z0-9])'+re.escape(q)+r'(?![a-z0-9])',text) if q.isascii() else q in text


def original(ws,doc,start,end,origin):
    note=ws.snapshot.notes[doc]
    return note.hit(start,end,origin=origin,role_hint=inferred_role(note),
                    flags=cues(note.excerpt(start,end)),validity=validity(note),
                    source_space=ws.snapshot.space,memory_ids=[],
                    location=ws.engine.graph.location(doc,start) if ws.engine.graph else None)


def profile(snap,card):
    deny=tokens(card['subject'])
    for obs in card['observations']:
        raw=norm(text_of(snap,card['sources'][obs['sources'][0]]))
        for check in card['checks']:
            if check in raw:
                yield ('term',check)
        features=tokens(raw.replace(norm(card['subject']),' '))-deny
        if features:
            yield ('example',features)


def reusable(ws,card,a,other_labels):
    """Match a new subject explicitly. Old values and old documents are not copied."""
    s=ws.snapshot
    subject=a['subject']
    examples=list(profile(s,card))
    if not examples:
        return []
    old={r['doc_id'] for r in card['sources']}
    query=tokens(a['question'])-tokens(subject)
    idf=ws.engine.lexical.idf
    winners={}
    for d,n in s.notes.items():
        if d in old or not usable(n,a['domain'],s.space):
            continue
        body=norm(n.path+'\n'+'\n'.join(n.lines[n.front_end:]))
        if not mention(subject,body):
            continue
        # A file mixing two known objects needs human disambiguation.
        masked=body.replace(norm(subject),'')
        if any(mention(other,masked) or (norm(subject) in norm(other) and mention(other,body))
               for other in other_labels if other!=subject):
            continue
        if not s.current(d):
            continue
        for i,line in enumerate(n.lines[n.front_end:],n.front_end+1):
            raw=norm(line)
            if not raw.strip() or 'draft' in cues(line):
                continue
            ft=tokens(raw.replace(norm(subject),' '))
            if not ft:
                continue
            for j,(kind,p) in enumerate(examples):
                if kind=='term':
                    if p not in raw:
                        continue
                    relevance=1.
                else:
                    overlap=ft & p
                    if len(overlap)<2 and not (overlap & query):
                        continue
                    relevance=sum(idf(k) for k in sorted(overlap))/math.sqrt(len(ft)*len(p))
                score=(relevance,len(ft & query),int(bool(mention(subject,raw))))
                if j not in winners or score>winners[j][0]:
                    winners[j]=(score,d,i)
    results=[]
    # Explicit facets first, then the best match for each example.
    for j in sorted(winners,key=lambda k:(examples[k][0]!='term',k)):
        _,d,i=winners[j]
        if not markup_risks(s.notes[d],i,i) and not any(r['doc_id']==d and r['start']<=i<=r['end'] for r in results):
            results.append(original(ws,d,i,i,'method'))
    return results[:12]


def fit(hits,budget):
    selected=[]
    for h in hits:
        if len(h['text'])<=budget:
            selected.append(h)
            budget-=len(h['text'])
    return selected


def pack(ws,base,leads,budget):
    """Keep full lines and the base context around an explicitly promoted span."""
    selected=fit(leads,budget)
    used=sum(len(h['text']) for h in selected)
    for h in base:
        d=h['doc_id']
        covered=[(p['start'],p['end']) for p in selected if p['doc_id']==d]
        left=ranges_outside(h['start'],h['end'],covered)
        if left==[[h['start'],h['end']]]:
            if len(h['text'])<=budget-used:
                selected.append(h)
                used+=len(h['text'])
            continue
        # Recover context only as complete, newly hashed original spans.
        for lo,hi in left:
            n=ws.snapshot.notes[d]
            if n.excerpt(lo,hi).strip() and len(n.excerpt(lo,hi))<=budget-used:
                part=original(ws,d,lo,hi,'context')
                selected.append(part)
                used+=len(part['text'])
    return selected


def reroute(journal,a,base,budget,guard):
    ws=journal.ws
    ordinary=fit(base,budget)
    strategy=a.get('strategy','learned')
    if strategy=='off' or guard:
        return ordinary,dict(state='off' if strategy=='off' else guard)
    rows=list(journal.rows(a['domain'],a['topic']))
    labels={c['subject'] for c,_ in rows}
    live=[c for c,status in rows if status=='active']
    exact=next((c for c in live if c['subject']==a['subject']),None)
    memory=dict(state='unmatched',inactive=dict(Counter(st for _,st in rows if st!='active')))
    # A correction or a negative result for this object cannot be bypassed
    # by borrowing a method from another object in the same topic.
    if any(c['subject']==a['subject'] and st!='active' for c,st in rows):
        memory['state']='suspended'
        return ordinary,memory
    card=None
    leads=[]
    conflicting=any(label!=a['subject'] and mention(label,norm(a['question']).replace(norm(a['subject']),'')) for label in labels)
    if conflicting:
        return ordinary,dict(state='ambiguous_subject')
    if exact and strategy in ('paths','learned'):
        card=exact
        leads=[original(ws,r['doc_id'],r['start'],r['end'],'path') for r in card['sources']]
    elif strategy in ('method','learned'):
        # Only exposure followed by externally evaluated use counts here.
        def feedback(c):
            return journal.db.execute("SELECT count(*) FROM feedback WHERE id=? AND result='useful' AND attested=1",
                                      (c['id'],)).fetchone()[0]
        for other in sorted((c for c in live if c['subject']!=a['subject']),key=feedback,reverse=True)[:3]:
            leads=reusable(ws,other,a,labels)
            if leads:
                card=other
                break
    if not leads:
        return ordinary,memory
    def gaps(lead):
        return ranges_outside(lead['start'],lead['end'],[(h['start'],h['end']) for h in ordinary
                                                       if h['doc_id']==lead['doc_id']])
    if not any(gaps(r) for r in leads):
        memory.update(state='already_visible',matched=len(leads))
        return ordinary,memory
    # On transfer, preserve the first matched excerpt if the supplement fits.
    arranged=pack(ws,base,leads,budget)
    if leads[0]['origin']=='method' and ordinary:
        first=ordinary[0]
        if not any(h['doc_id']==first['doc_id'] and h['start']<=first['end'] and first['start']<=h['end']
                   for h in leads):
            arranged=pack(ws,base[base.index(first)+1:],[first,*leads],budget)
    shown=[h for h in arranged if h.get('origin') in ('method','path')]
    if not shown:
        memory.update(state='no_fit',matched=len(leads))
        return ordinary,memory
    memory.update(state='applied',kind=leads[0]['origin'],id=card['id'],matched=len(leads),
                  displayed=len(shown),omitted=len(leads)-len(shown),receipt=dict(
                    scope=slot(a),question=digest(a['question']),proof=journal.proof(card,a)))
    return arranged,memory
