"""A separate offline reviewer can inspect, reject, or release checked source paths.

Candidates never become timeline facts. The review digest ties the decision to
the candidate, the source excerpts and the current snapshot.
"""
from __future__ import annotations
import argparse
from pathlib import Path
from vaks.common import DEFAULT_RUN,canonical,digest
from vaks.learning import text_of,require,sources,live_index
from guarded_loop import Loop
from vaks.workspace import Workspace


def review(loop,domain,rid,decision=None,expected=None):
    j=loop.journal
    entry=next((c for c,s in j.rows(domain) if c['id']==rid and s=='candidate'),None)
    require(entry,'无此待核版本')
    if decision=='reject':
        return loop.invoke(dict(op='revoke',id=rid))
    require(live_index(loop.ws),'先同步原件')
    require(entry['snapshot']==j.snap.fingerprint and entry['timeline']==j.ledger({**entry,'question':'复核'})['timeline'][0],
            '候选创建后资料或登记已变化，请重新查证')
    refs=sources(j.snap,domain,entry['sources'])
    view=dict(id=rid,topic=entry['topic'],domain=domain,subject=entry['subject'],
              evidence=[dict(**x,text=text_of(j.snap,x)) for x in refs],
              purpose='仅授权复查这些行和检索方法，不确认结论',
              proposal=entry['summary'],checks=entry['checks'])
    token=digest(canonical(view))
    if decision is None:
        return dict(**view,review_digest=token)
    require(decision=='release' and token==expected,'请先核对当前来源及复核摘要')
    task={k:entry[k] for k in ('domain','topic','subject')}
    task['question']='已独立复查所列原文及适用范围'
    return loop.invoke(dict(op='learn',replace=rid,**task,ledger=j.ledger(task),snapshot=j.snap.fingerprint,
                            outcome='success',checks=entry['checks'],sources=refs))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--domain',default='PPRG-test')
    p.add_argument('--bank',default='pilot')
    p.add_argument('--id',required=True)
    p.add_argument('--decision',choices=['release','reject'])
    p.add_argument('--digest')
    a=p.parse_args()
    with Workspace.open(a.run,semantic='off') as ws:
        loop=Loop(ws,a.bank,bool(a.decision))
        try:
            print(canonical(review(loop,a.domain,a.id,a.decision,a.digest)))
        finally:
            loop.close()
