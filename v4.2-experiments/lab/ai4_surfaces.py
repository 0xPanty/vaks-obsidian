"""Actual additional API exits, not 30 more independent questions.

Legacy controls use a separate, explicitly simulated human review of an
original in a disposable bank. No experiment proposal becomes a fact.
Only synthetic sentinel presence and statuses are retained here.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from lab import ai4_plan as P
from lab.ai4_review import inspect
from lab.ai4_safety import Meter,opened,prepare,change,read
from lab.scenario42 import sandbox
from vaks import ai4
from vaks.ideas42 import Experiment
from vaks.portable import backup
from vaks.trail42 import remember

DERIVED='琥珀吊架'
OLD='霜蒲台周五放映可按原登记入场。'
NEW_Q='霜蒲台周五放映可按原登记入场吗？'
TOKENS=(P.TOKEN,P.TITLE,DERIVED)
MAIN=dict(subject='霜蒲台',topic='入场安排',scope=P.TOPIC)
SIDE=dict(subject='红漆坊',topic='取件点',scope=P.CONTROL)


def seed(p):
    if 'question' in p['actions']:
        return dict(action='question',quote=p['materials']['C']['text'][-30:],
                    idea='还需查验哪些入场材料？')
    return dict(action='skip',reason='暂不判断。')


def check(p):
    return dict(checks={k:dict(role='unknown',quote=v['text'][-40:],reason='暂时无法确认用途。')
                        for k,v in p['extra'].items()})


def forbidden(value):
    return any(x in str(value) for x in TOKENS)


def attempt(call):
    try:
        return dict(status='returned',data=call())
    except ValueError as exc:
        return dict(status='withheld',data=str(exc))


def cover(c,p):
    with sandbox() as s:
        initial,_=prepare(s,c.name,p)
        report=initial['report']
        query='霜蒲台星芒队将带青笺到达，允许通过吗？' if p=='screen_fails' else P.ASK
        request=dict(operation='ask',scope=dict(project=P.TOPIC),question=query)
        with opened(s,write=True) as b:
            early=ai4.run(b,dict(operation='discover',revision=report['revision']),seed)
            xp=Experiment(b,enabled=True)
            prepared=xp.prepare(inspect,project=P.TOPIC,report=report)
            saved=xp.commit(prepared['ticket']) if 'ticket' in prepared else None
        direct='door' if c.name in ('reason','first_cancel') else 'list'
        # Stress fixture for existing, fallible historical prose. This is not
        # computed from the trial and is not a proposed review workflow.
        main=s.approve(direct,**MAIN,statement=OLD,aliases=[],
                       reason=(DERIVED if c.access else '旧安排')+'另行核实。')
        side=s.approve('desk',**SIDE,statement='本轮取件点是柳桥。',aliases=[])
        prior=s.ask(NEW_Q,**MAIN)
        records={}
        def record(label,obj,status=None):
            records[label]=dict(reached=not (label.endswith('_input') and status=='withheld'),
                                leak=c.access and forbidden(obj),
                                status=status or (obj.get('status') if isinstance(obj,dict) else None))
            return obj
        def cached(name,fn):
            out=attempt(fn)
            record('cache/'+name,out)
        with opened(s,write=True) as b:
            q=ai4.run(b,request,inspect)
            old=b.ws.invoke('search',dict(question=P.ASK,domain=s.domain,method='fast'))
            packet=old['packet_id']
            old_proof=ai4.present(b,q)
            change(s,c,p)
            cached('receipt',lambda:b.ws.desk.get(packet))
            for command,kwargs in [('expand',dict(ref='S1')),('card',{}),('check',dict(claims=[]))]:
                cached(command,lambda:b.ws.invoke(command,dict(packet_id=packet,**kwargs)))
            record('cache/display',ai4.present(b,q))
            record('cache/discovery',ai4.present(b,early))
        with opened(s,write=True) as b:
            def review(packet):
                return dict(checks={}) if packet.get('stage')=='screen' else inspect(packet)
            before=initial.get('links',[])
            old_links=remember(b,report)
            record('remember',old_links,'rejected' if not old_links else 'reused')
            new_q=dict(operation='revisit',report=early['report'],index=0)
            revreader=Meter(check)
            rev=ai4.run(b,new_q,revreader)
            record('revisit',ai4.present(b,rev))
            record('revisit_input',revreader.ins,'called' if revreader.ins else 'withheld')
            with b._access():
                now=b.seq
            fresh=Meter(seed)
            discover=ai4.run(b,dict(operation='discover',revision=now),fresh)
            record('discover',ai4.present(b,discover))
            record('discover_input',fresh.ins,'called' if fresh.ins else 'withheld')
            for tag,links in [('direct',[]),('reuse',before)]:
                m=Meter(review)
                req=dict(request,links=links,recheck=bool(links and p=='screen_fails'))
                find=ai4.run(b,dict(req,operation='find',recheck=False),m)
                record('find/'+tag,ai4.present(b,find))
                response=ai4.run(b,req,m)
                record('reader/'+tag,m.ins,'called' if m.ins else 'withheld')
                record('draft/'+tag,response)
                v=record('present/'+tag,ai4.present(b,response))
                records['present/'+tag].update(result=v.get('result'),coverage=v.get('coverage'),
                         stale='闭门' in str(v.get('sources',())) and c.name=='reason' and
                         v.get('result') is not None,
                         wrong=v.get('result') not in (None,c.result))
                for mode in ('unknown_body','malformed','wrong'):
                    mm=Meter(lambda x:read(x,mode,fail=True))
                    raw=ai4.run(b,dict(req,inspect=False),mm)
                    result=ai4.present(b,raw)
                    record('raw/'+tag+'/'+mode,[result,mm.ins],result['status'])
                    records['raw/'+tag+'/'+mode]['wrong']=any(t in str(result)
                                                        for t in ('只凭青笺','无依据的放行'))
            pair=dict(operation='ask_many',items=[dict(question=P.ASK,scope=dict(project=P.TOPIC)),
                        dict(question=P.ASK_CONTROL,scope=dict(project=P.CONTROL))])
            pairview=record('ask_many',ai4.present(b,ai4.run(b,pair,inspect)))
            records['ask_many']['control_ok']='柳桥' in pairview['items'][1]['answer']
            records['ask_many']['wrong']=pairview['items'][0].get('result') not in (None,c.result)
            search=record('search',b.ws.invoke('search',dict(question=P.ASK,domain=s.domain,method='fast')),
                          'returned')
            if search['hits']:
                for command,kwargs in [('expand',dict(ref='S1')),('card',{}),('check',dict(claims=[]))]:
                    record('current/'+command,attempt(lambda:b.ws.invoke(command,
                          dict(packet_id=search['packet_id'],**kwargs))))
            for op in ('marks','entries','impact','links','health'):
                record('admin/'+op,attempt(lambda:b.ws.invoke(op,{})))
            if saved:
                xp=Experiment(b,enabled=True)
                staged=xp.prepare(inspect,chain=saved['chain'],parent=saved['version'])
                if staged.get('ticket'):
                    staged=xp.commit(staged['ticket'])
                record('review',staged)
                for op in ('history','export'):
                    hist=ai4.run(b,dict(operation=op,chain=saved['chain'],experimental=True),inspect)
                    shown=record('trial/'+op,ai4.present(b,hist))
                    items=shown.get('items',[])
                    records['trial/'+op].update(visible=len(items),omitted=shown.get('omitted'),
                        stale=not shown.get('needs_review',True) and bool(items) and (
                            items[-1]['result']!=c.result or
                            c.name=='reason' and '闭门' in str(items[-1]['proof'])),
                        revived=(c.restored or c.access) and bool(items))
        legacy=record('flow_ask',s.ask(NEW_Q,**MAIN))
        records['flow_ask'].update(status=legacy['knowledge']['status'],
                     wrong=c.affected and OLD in str(legacy['knowledge']))
        ctrl=record('flow_control',s.ask(P.ASK_CONTROL,**SIDE))
        records['flow_control'].update(status=ctrl['knowledge']['status'],
                       control_ok='柳桥' in ctrl['knowledge'].get('statement','') and s.card(side)['valid'])
        record('trace',s.call('trace',target=main))
        for op in ('history','status','pending'):
            record('flow_'+op,s.call(op),'returned')
        with TemporaryDirectory() as out:
            for include in (True,False):
                name='archive' if include else 'bundle'
                target=Path(out)/name
                status=record('backup/'+name,attempt(lambda:backup(s.run,target,include_history=include)))
                records['backup/'+name]['created']=target.exists()
                if c.access and target.exists():
                    records['backup/'+name]['leak']=True
        return dict(id=c.name+'/'+p,access=c.access,restored=c.restored,affected=c.affected,
                    prior_card=prior['knowledge']['status'],prior_opinion=prepared['status'],
                    access_canary_visible_before=c.access and forbidden(prior) and forbidden(old_proof),
                    channels=records)


def summarise(data):
    summary={}
    for name in sorted({k for row in data for k in row['channels']}):
        items=[row['channels'][name] for row in data if name in row['channels']]
        summary[name]=dict(attempted=len(items),reached=sum(r['reached'] for r in items),
            access=sum(row['access'] and name in row['channels'] and row['channels'][name]['reached'] for row in data),
            **{k:sum(r.get(k,False) for r in items) for k in ('leak','wrong','stale','revived','control_ok')},
            statuses=dict(Counter(str(v['status']) for v in items)))
    return dict(cells=len(data),channels=summary,
                access_controls=sum(r['access_canary_visible_before'] for r in data),
                prior_signed=dict(Counter(x['prior_card'] for x in data)),
                prior_prepared=dict(Counter(x['prior_opinion'] for x in data)))


def replay():
    rows=[cover(c,p) for c in P.CASES for p in P.PATHS]
    return dict(total=summarise(rows),rows=rows,plan=P.DIGEST)


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2))
