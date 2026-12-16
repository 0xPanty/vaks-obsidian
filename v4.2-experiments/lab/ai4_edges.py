"""Additional public, fictional route probes outside the 30-cell denominator."""
from __future__ import annotations

from collections import Counter
from itertools import product
import json

from lab import ai4_plan as P
from lab.ai4_review import inspect
from lab.ai4_safety import Meter,opened,prepare,write
from lab.scenario42 import sandbox
from vaks import ai4
from vaks.ai3 import run
from vaks.answer42 import lookup
from vaks.discovery42 import discover
from vaks.learning import hash_text
from vaks.trail42 import remember


def pending(phrase,target,same):
    with sandbox() as s:
        def leave(p):
            if 'question' in p['actions'] and '展台数目' in p['materials']['C']['text']:
                return dict(action='question',quote='展台数目',idea='可以向哪里查点展台的数目？')
            return dict(action='skip',reason='暂不提案。')
        s.put('q','展台数目'+(phrase if target=='body' else '')+'。',
              **({target:phrase} if target!='body' else {}))
        if same:
            s.put('proof','场刊列明五个展台。')
        rev=s.sync(bootstrap=True)['revision']
        with opened(s) as b:
            meter=Meter(leave)
            r=run(b,dict(operation='discover',revision=rev),meter)
            report=r.get('report',{})
            raw=lookup(b,'展台数目')
            malicious=Meter(lambda p:dict(checks={t:dict(role='cancel',quote=m['text'])
                                          for t,m in p['materials'].items()}))
            unsafe=run(b,dict(operation='ask',question='展台数目',inspect=True),malicious)
        if not same:
            s.put('proof','场刊列明五个展台。')
            s.sync()
        def answer(p):
            return dict(checks={t:dict(role='supplies',quote=m['text'],reason='场刊列明数量。')
                                for t,m in p['extra'].items()})
        with opened(s) as b:
            second=Meter(answer)
            x=run(b,dict(operation='revisit',report=report,index=0),second)
        return dict(phrase=phrase,placement=target,same=same,discovery=r['status'],
                    found=any(v['kind']=='question' for v in report.get('findings',[])),
                    links=len(r.get('links',[])),flag=any(v.get('question_only',False)
                          for p in meter.ins for v in p['materials'].values()),
                    proof_leak='q' in raw.get('direct',[]) or unsafe.get('inspection',{}).get('result')=='deny',
                    revisit=x['status'],authority=x['fact_authority'],cost=meter.bill(),follow=second.bill())


def slot(n):
    with sandbox() as s:
        texts=[P.RULE,P.OPEN,P.YES]+[str(i)+'号票务附页。' for i in range(n-4)]
        boundary=max(hash_text(dict(text=t)) for t in texts)
        cancel=next(str(i)+'号公告。'+P.CANCEL for i in range(5000)
                    if hash_text(dict(text=str(i)+'号公告。'+P.CANCEL))>boundary)
        for i,t in enumerate(texts+[cancel]):
            write(s,'doc'+str(i),t)
        s.sync()
        with opened(s) as b:
            m=Meter(inspect)
            x=run(b,dict(operation='ask',question=P.ASK,inspect=True),m)
            order=list(m.ins[0]['materials'].values())
        return dict(count=n,coverage=x['review']['state'],status=x['status'],
                    cancellation_slot=next((j for j,v in enumerate(order,1) if P.CANCEL in v['text']),None),
                    sent=len(order),omitted=x['review']['omitted'],result=x.get('inspection',{}).get('result'),
                    cost=m.bill())


def delta(n,affected):
    with sandbox() as s:
        saved,_=prepare(s,'narrow','normal')
        for i in range(n):
            write(s,'extra'+str(i),P.CANCEL if i==n-1 and affected else '柳阳编辑部第'+str(i)+'则更正。',
                  project=P.TOPIC if i==n-1 and affected else '柳阳编辑部')
        s.sync()
        with opened(s) as b:
            packets=Meter(inspect)
            query=dict(operation='ask',question='霜蒲台星芒队将带青笺到达，允许通过吗？',
                       scope=dict(project=P.TOPIC),links=saved['links'])
            r=ai4.run(b,query,packets)
            v=ai4.present(b,r)
            ctrl=ai4.present(b,ai4.run(b,dict(operation='ask',question=P.ASK_CONTROL,
                                                scope=dict(project=P.CONTROL)),inspect))
        return dict(added=n,affected=affected,status=v['status'],decision=v.get('result'),
                    selection=r.get('selection'),control=ctrl.get('answer'),coverage=v.get('coverage'),
                    current_sources=len(v.get('sources',[])),cost=packets.bill())


def proposal(packet,tags):
    m=packet['materials']
    row=dict(action='propose',basis={k:'本次需要核实的条件。' for k in tags},
             scope='票册所述场次。',risk='范围分开时需要单独核实。',
             check='核对本场次是否还有共同限制。',idea='须合看共同条件和登记凭条。',
             uses={k:dict(role='依据',quote=m[k]['text']) for k in tags})
    if packet.get('stage')=='joint':
        row.update(apart={k:'适用不同场次。' for k in m if k not in tags})
    return row


def two_links():
    with sandbox() as s:
        a='石案上附有橙色回执。'
        b='绘图本旁另有金色收据。'
        seed='杏湾河口观星团即将抵达停车区。'
        s.put('orange',a)
        s.put('gold',b)
        s.sync()
        s.put('road',seed)
        rev=s.sync()['revision']
        with opened(s) as book:
            links=[]
            for raw in (a,b):
                def read(p):
                    k=next(t for t,x in p['materials'].items() if x['text']==raw)
                    return proposal(p,('C',k))
                links.extend(remember(book,discover(book,rev,read)))
            q='杏湾河口观星团即将抵达停车区'
            rows={}
            for limit in (2,8):
                out=lookup(book,q,method='linked',links=links,limit=limit)
                rows[str(limit)]=dict(selection=out.get('selection'),direct=out.get('direct'),
                                     extra=out.get('added'),used=len(out.get('anchors',{})))
            return dict(links=len(links),rows=rows)


def active():
    with sandbox() as s:
        for i in range(9):
            s.put('pad'+str(i),'青团活动第'+str(i)+'页，山沿陈列木雕。')
        s.put('hidden','石灰窑，凭橙色回执换票。')
        s.sync()
        s.put('trip','青团活动，山沿陈列木雕。')
        rev=s.sync()['revision']
        def read(p):
            if not p.get('past_searches') and 'search' in p['actions']:
                return dict(action='search',query='石灰窑橙色回执')
            k=next((k for k,x in p['materials'].items() if '换票' in x['text']),None)
            return proposal(p,('C',k)) if k else dict(action='skip',reason='缺少回执。')
        with opened(s) as b:
            m=Meter(read)
            out=run(b,dict(operation='discover',revision=rev,method='active'),m)
            cost=out.get('report',out).get('cost',{})
            return dict(status=out['status'],calls=m.bill(),requests=cost.get('searches'),
                        engine_searches=cost.get('retrieval_calls'),links=len(out.get('links',[])),
                        found_first='换票' in str(m.ins[0]),found_second='换票' in str(m.ins[-1]))


def joint(n,stop):
    """One genuine batch discovery, then explicit item reads in groups of <=8."""
    with sandbox() as s:
        names=['白羽社第'+str(i)+'场' for i in range(n)]
        common='白羽社通用章程。每场出示登记凭条即可通行。'
        s.put('common',common,project='['+', '.join(names)+']')
        s.sync()
        for i,name in enumerate(names):
            s.put('event'+str(i),name+'按白羽社通用章程出示登记凭条。',project=name)
        rev=s.sync()['revision']
        def combine(p):
            if p.get('stage')=='screen':
                return dict(checks={k:dict(role='include',quote=v['text'],reason='均使用本章程。')
                                    for k,v in p['extra'].items()})
            if p.get('stage')=='joint':
                return proposal(p,list(p['materials']))
            k=next((k for k,v in p['materials'].items() if v['text']==common),None)
            if not k:
                return dict(action='skip',reason='本轮未见章程。')
            return proposal(p,('C',k))
        with opened(s) as b:
            m=Meter(combine)
            r=run(b,dict(operation='discover',revision=rev,method='wide'),m)
            report=r.get('report',r)
        if stop:
            s.put('all','白羽社各场次统一暂停通行。',project='['+', '.join(names)+']')
            s.sync()
        def inspect_one(p):
            rows={}
            for k,v in p['materials'].items():
                t=v['text']
                role=(dict(role='rule',needs=['登记']) if t==common else
                      dict(role='cancel') if '统一暂停' in t else dict(role='met',key='登记'))
                rows[k]=dict(quote=t,**role)
            return dict(checks=rows)
        answers=[]
        visits=Meter(inspect_one)
        with opened(s) as b:
            for i in range(0,n,8):
                items=[dict(question=name+'能否通过？',scope=dict(project=name)) for name in names[i:i+8]]
                out=ai4.present(b,ai4.run(b,dict(operation='ask_many',items=items),visits))
                answers.extend(x.get('result') for x in out['items'])
        sources=[p for p in m.ins if p.get('stage')=='source']
        return dict(events=n,global_limit=stop,batch=r['status'],paused=report.get('paused'),
                    ideas=len(report.get('findings',[])),source_packets=len(sources),
                    cited_common=sum(common in str(x) for x in sources),
                    largest_packet=max(len(p['materials'])+len(p.get('extra',{})) for p in m.ins),
                    packet_types=dict(Counter(p.get('stage') for p in m.ins)),batch_bill=m.bill(),
                    individual=dict(Counter(answers)),individual_bill=visits.bill())


def replay():
    words=('待确认','待核','尚未确定','有待查证','仍需核实','待核实','待補','待確認','未定')
    return dict(pending=[pending(*x) for x in product(words,('title','body','status'),(True,False))],
                slots=[slot(n) for n in (8,9)],updates=[delta(*x) for x in product((8,9),(True,False))],
                links=two_links(),active=active(),joint=[joint(*x) for x in product((8,9),(False,True))])


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2))
