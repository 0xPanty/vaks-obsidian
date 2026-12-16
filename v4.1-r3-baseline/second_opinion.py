"""External review packet. An observation may point to evidence, never certify it."""
from vaks.common import canonical,digest
from vaks.learning import sources,require,live_index,slot
from vaks.blocks import inferred_role
from vaks.attribution import qualify
from vaks.policy import cues,validity


def present(ws,task,anchors):
    snap=ws.snapshot
    anchors=sources(snap,task['domain'],anchors)
    rows=[]
    for r in anchors:
        n=snap.notes[r['doc_id']]
        a,b=r['start'],r['end']
        loc=ws.engine.graph.location(n.doc_id,a) if ws.engine.graph else {}
        context=range(max(n.front_end+1,a-2),min(len(n.lines),b+2)+1)
        extra={i:n.lines[i-1][:160] for i in context if not a<=i<=b and n.lines[i-1].strip()}
        text=n.excerpt(a,b)
        rows.append(dict(path=n.path,heading=loc.get('heading',''),lines=[a,b],
                         role=inferred_role(n),flags=cues(text),validity=validity(n),
                         excerpt=text,adjacent=extra))
    signals=qualify(ws,task['domain'],task['subject'],anchors)
    body=dict(association=signals, approval_scope='navigation_only',subject=task['subject'],topic=task['topic'],question=task['question'],sources=rows)
    return dict(body,token=digest(canonical([snap.fingerprint,task['domain'],body,anchors])))


def release(loop,task,rid,token,decision):
    """An independent reviewer must be able to re-open the same evidence."""
    require(decision in ('hold','allow'),'复核意见不明确')
    j=loop.journal
    c=j.head(slot(task))
    require(c and c['id']==rid and c['outcome']=='candidate' and not j.stopped(rid),'需要当前待核版')
    require(c['snapshot']==loop.ws.snapshot.fingerprint and c['question_hash']==digest(task['question'])
            and c['timeline']==j.ledger(task)['timeline'][0] and live_index(loop.ws),'证据、日期或问题已变化')
    view=present(loop.ws,task,c['sources'])
    require(token==view['token'],'独立复核凭据不对应')
    if decision=='hold':
        return dict(saved=False,status='candidate')
    # Only evidence navigation may be released. Strip summaries and custom text.
    return loop.invoke(dict(op='learn',**task,sources=c['sources'],outcome='success',
                   ledger=j.ledger(task),snapshot=c['snapshot'],replace=rid))
