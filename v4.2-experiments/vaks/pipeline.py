"""One retrieval path for deferred and eager association. No writes from compare."""
from __future__ import annotations
from .common import canonical
from .learning import require, text_of
from .policy import domains, validity
from .arrival_context import supplement
from .relations import assess


def prepare(book,p,cap):
    stats=supplement(book.ws,book.domain,book.view,p,cap)
    review=assess(book.ws,book.domain,p)
    p['assessment']=review
    stats['assessment_chars']=review['read_chars']
    if review['emit'] and not book.permits_navigation([p['trigger'],*p['related']]):
        review['emit']=False
        review['reasons'].append('已撤回的原文不进入新提案')
    return stats


def _on_demand(book,doc,cap,trace):
    from .association import discover
    out=discover(book.ws,book.domain,[doc],max_chars=cap)
    trace.update(out['metrics'])
    for p in out['proposals']:
        if all(book._guard(r,proof=False) for r in [p['trigger'],*p['related']]):
            trace['fast_context']=prepare(book,p,cap)
            if p['assessment']['emit']:
                return p


def _fast(book,seed,skip,trace):
    ids=sorted(k for k,n in book.snap.notes.items()
               if book.domain in domains(n,book.snap.space) and k!=seed['doc_id'])
    if not ids:
        return []
    args=dict(question=text_of(book.snap,seed),method='fast',domain=book.domain,
              mode='auto',use_memory=False,cross_sources=True)
    if len(ids)<=256:
        args['restrict_to']=ids
    hits=book.ws.invoke('search',args)['hits']
    trace.update(raw_chars=sum(len(h['text']) for h in hits),returned=len(hits),
                 draft_count=sum(h['validity']=='draft' for h in hits))
    return [h for h in hits if h['doc_id'] in ids and not (skip and h['validity']=='draft')]


def compare(book, doc_id, method, budget=1600, packet_budget=12000, *, trace=None, selection_budget=1600):
    """Compare evidence in one common wire format. Include the trigger exactly once.
    The text budget uses code points. The packet budget uses actual UTF-8 bytes
    of canonical JSON and its newline. Diagnostics stay outside the reader packet.
    """
    require(method in ('fast','draft','arrival','ondemand'),'不支持的对照方法')
    require(type(budget) is int and 1<=budget<=12000 and type(packet_budget) is int
            and packet_budget>=128 and type(selection_budget) is int and 1<=selection_budget<=12000,
            '无效的对照额度')
    trace={} if trace is None else trace
    with book._access():
        book._project()
        snap=book.snap
        require(doc_id in snap.notes and book.domain in domains(snap.notes[doc_id],snap.space),
                '未知文档或范围不符')
        p=next((v for v in reversed(book.pending.values()) if
                v['version']==book.version and v['trigger']['doc_id']==doc_id),None)
        if method=='ondemand':
            p=_on_demand(book,doc_id,selection_budget,trace)
        if p:
            seed=p['trigger']
        else:
            from .association import _Discovery
            reader=_Discovery(book.ws,book.domain,book.view,selection_budget)
            require(doc_id in reader.allowed,'非有效的触发原件')
            spans=reader.triggers(doc_id)
            require(bool(spans),'没有可展示的触发段')
            seed=spans[0][0].anchor(snap)
        require(book._guard(seed,proof=False) and book.permits_navigation([seed]),'触发原文已失效')
        if method in ('fast','draft'):
            rows=_fast(book,seed,method=='draft',trace)
            if p:
                require(all(book._guard(r,proof=False) for r in p['related']),'候选已失效')
        else:
            rows=p['related'] if p else []
            require(all(book._guard(r,proof=False) for r in rows) and book.permits_navigation(rows),'关联原文失效')
        result=dict(ok=True,trigger=None,hits=[],used=0,fact_authority=False)
        def fits(r):
            return r['used']<=budget and len(canonical(r).encode())+1<=packet_budget
        require(fits(result),'整包额度过低')
        for index,ref in enumerate([seed,*rows]):
            note=snap.verify(ref)
            hit=dict(note.anchor(ref['start'],ref['end']),relative_path=note.path,text=text_of(snap,ref),
                     validity=validity(note))
            tmp=dict(result,used=result['used']+len(hit['text']))
            if index:
                tmp['hits']=result['hits']+[hit]
            else:
                tmp['trigger']=hit
            if fits(tmp):
                result=tmp
            elif not index:
                break
        trace.update(wire_bytes=len(canonical(result).encode())+1,used=result['used'])
        return result
