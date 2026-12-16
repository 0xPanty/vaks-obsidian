"""Supplement an arrival with ordinary search, never score a candidate as a fact."""
from __future__ import annotations
from collections import defaultdict

from .association import _Discovery, _words, _without_links
from .common import IntegrityError
from .evidence import ranges_outside
from .learning import sources, text_of


def supplement(ws,domain,view,proposal,cap):
    """Primary anchors go first. Use only the remaining original-text budget.

    Existing fast search is deliberately the control. The context is a reading
    queue, never an extra premise of the proposed inference.
    """
    seed = proposal['trigger']
    snap = ws.snapshot
    text = text_of(snap, seed)
    refs = [seed, *proposal['related']]
    space = cap - sum(len(text_of(snap,r)) for r in refs)
    audit = dict(query_count=0, returned_chars=0, read_chars=0, documents_scanned=0,
                 lines_scanned=0,selected=0)
    if space<=0 or len(text)>2000:
        return audit
    reader = _Discovery(ws,domain,view,cap)
    pool = sorted(reader.allowed-{seed['doc_id']})
    if not pool:
        return audit
    covered = defaultdict(list)
    known = set()
    for r in refs:
        doc = r['doc_id']
        reader.lines(doc)
        covered[doc].append((r['start'],r['end']))
        known.update(reader.origin[doc])
    query = dict(question=text, method='fast',use_memory=False,domain=domain,
                 cross_sources=False,supplement=False)
    if len(pool)<=256:
        query['restrict_to'] = pool
    response = ws.invoke('search',query)
    audit['query_count'] = 1
    hits = response['hits']
    audit['read_chars'] = sum(len(h['text']) for h in hits)
    words = _words(_without_links(text))
    primary = len(proposal['related'])
    for h in hits:
        d = h['doc_id']
        if d not in reader.allowed or d==seed['doc_id'] or h.get('review_status'):
            continue
        reader.lines(d)
        if d not in covered and known & reader.origin[d]:
            continue
        for a,b in ranges_outside(h['start'],h['end'],covered.get(d,[])):
            for block in reader.spans(d,a,b,space):
                if len(proposal['related'])>=11 or len(block.text)>space:
                    continue
                # Fresh documents require lexical evidence of relevance.
                # A second passage of a known source is supporting context.
                if d not in covered and not (words & _words(_without_links(block.text))):
                    continue
                ref=block.anchor(snap)
                try:
                    sources(snap,domain,[ref])
                except IntegrityError:
                    continue
                proposal['related'].append(ref)
                covered[d].append((block.start,block.end))
                known.update(reader.origin[d])
                audit['returned_chars']+=len(block.text)
                audit['selected']+=1
                space-=len(block.text)
    proposal['primary_count']=primary
    if audit['selected']:
        proposal['signals'].append('fast_context')
    for k in ('documents_scanned','lines_scanned'):
        audit[k]=reader.metrics[k]
    return audit
