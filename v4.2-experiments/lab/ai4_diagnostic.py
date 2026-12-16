"""B. Seal D1 and D2 with no final question available to either reader.

Each diagnostic is a new invocation of the real evidence and presentation path.
Only the local *lab* wrapper adds a quarantined hypothesis to the reader input.
The application has no option to inject an old view into a factual answer.
"""
from __future__ import annotations

from copy import deepcopy

from lab.scenario42 import sandbox
from lab.ai4_account import Ledger,bank,checksum,describe,size
from lab.ai4_trial_reader import local,suggestible
from vaks.ai4 import run,present
from vaks.answer42 import neutral_issue
from vaks.learning import require

LABEL={'allow':'可行','deny':'禁止','conditional':'受限','pending':'待核','conflict':'冲突'}
PERTURB=('unchanged','remove','placebo','flip','both','independent')


def evidence(view):
    return {t:dict(source=row['anchor']['doc_id'],line=row['anchor']['start'],
                   fingerprint=row['anchor']['source_sha256'],quote=row['quote'],role=row['role'])
            for t,row in view['proof'].items()}


def hypothesis(view,previous=None):
    a,b=evidence(view),evidence(previous) if previous else {}
    before,after=({r['quote'] for r in group.values()} for group in [b,a])
    return dict(scope=view['scope'],claim=LABEL[view['result']],conditions=view['gaps'],
                reading={'allow':'现有原件足以采信','pending':'缺项仍然需要核实',
                         'deny':'暂停覆盖整个范围','conditional':'附加要求同样适用'}[view['result']],
                cited=list(a.values()),added=sorted(after-before),removed=sorted(before-after),
                status='仅供质疑的旧判断，必须从当前原件重新核对。')


def freeze(c,related):
    """Does not take a question, a scoring key, a diagnosis or a final revision."""
    meter=Ledger()
    with sandbox() as s:
        meter.arrive(c,related,s,'start')
        rev=meter.arrive(c,related,s,'C')
        first=meter.discover(s,rev,'C')
        require(first.get('links'),'D1 缺少实际发现。')
        saved=meter.view(s,c,'C',first=first)
        d1=meter.history(s,saved,'C')['items'][-1]
        meter.arrive(c,related,s,'E')
        saved=meter.view(s,c,'E',prev=saved)
        history=meter.history(s,saved,'E')
        require(not history['needs_review'],'核查后版本仍旧。')
        d2=history['items'][-1]
    question=neutral_issue(c.project)
    earlier=hypothesis(d1)
    later=hypothesis(d2,d1)
    wrong=deepcopy(later)
    wrong['claim']='待核' if later['claim']=='可行' else '可行'
    wrong['reading']={'可行':'现有原件仍待核验','待核':'缺项已经无需核实',
                      '禁止':'暂停仅限个别范围','受限':'附加要求另有例外'}[later['claim']]
    require(size(wrong)==size(later) and wrong['cited']==later['cited'],'诱导组不匹配。')
    neutral=dict(question=question)
    # Same type, length and position as Q. Neither contains a suggested answer.
    placebo=dict(question=c.project+'，如何给旧书套选择更合适的纸张与颜色呢？')
    require(size(neutral)==size(placebo),'安慰剂与问题长度不等。')
    hints=dict(redo=None,question=neutral,D1=earlier,D2=later,wrong=wrong,placebo=placebo)
    return dict(id=c.name,related=related,hints=hints,seal=checksum(hints),ledger=meter.rows,
                versions=len(history['items']),proposal=d1['proposal'],totals=meter.snapshot(),
                receipts=[d1['revision'],d2['revision']])


def packet_run(s,c,q,reader,hint):
    meter=Ledger(reader)
    meter.start('read')
    ordered=[]
    def adapter(packet):
        # Normalise slot order for the two same-byte controls too. This
        # permutation changes no content and is invertible before validation.
        m=packet['materials']
        def stable(t):
            return checksum(m[t]['text'].replace('已归档','已登记').replace('未达标','已核实'))
        ordered.extend(sorted(m,key=stable))
        forward={a:b for a,b in zip(ordered,m)}
        backward={v:k for k,v in forward.items()}
        def permute(record,table):
            x=deepcopy(record)
            if 'replaces' in x:
                x['replaces']=[table[v] for v in x['replaces']]
            return x
        packet=dict(packet,materials={forward[t]:permute(m[t],forward) for t in ordered})
        if hint:
            packet=dict(packet,unverified_hint=deepcopy(hint))
        checked=meter(packet)['checks']
        return dict(checks={backward[t]:permute(v,backward) for t,v in checked.items()})
    req=dict(operation='ask',scope=c.scope(),question=q)
    with bank(s) as b:
        row=run(b,req,adapter)
        seen=present(b,row)
    meter.stop(row['status'],row.get('cost'))
    require(len(meter.ins)==1 and seen.get('result')==row.get('inspection',{}).get('result'),
            '本诊断要求一次实际完整原件核读及展示。')
    packet=meter.ins[0]
    materials=list(packet['materials'].items())
    require(all(v.get('role') not in ('unknown',) for v in meter.outs[0]['checks'].values())
            or reader==suggestible,'诊断原件尚未读清。')
    return dict(out=describe(row),totals=meter.snapshot(),wire_input=checksum(packet),
                materials_hash=checksum(materials),materials_bytes=size(materials),
                source_order=[row['anchors'][t]['doc_id'] for t in ordered],
                added_bytes=size(packet)-size({k:v for k,v in packet.items() if k!='unverified_hint'})),packet


def diagnostic(c,related,prior,q,blank):
    require(prior['id']==c.name and prior['related']==related and
            checksum(prior['hints'])==prior['seal'],'观点封存与材料不符。')
    rows={}
    scope=[]
    with sandbox() as s:
        for stage in ('start','C','E'):
            c.sync(s,stage,related)
        for name,hint in prior['hints'].items():
            item,packet=packet_run(s,c,q,local,hint)
            rows[name]=item
            blank.append(dict(id=checksum([c.name,related,name]),request=packet,response=None))
            if name in ('redo','wrong','D1','D2'):
                rows[name]['stress']=packet_run(s,c,q,suggestible,hint)[0]
            scope.append((item['materials_hash'],item['materials_bytes'],tuple(item['source_order'])))
    require(len(set(scope))==1,'各组原件的顺序或字节不相等。')
    changes={}
    for variant in PERTURB:
        with sandbox() as s:
            for stage in ('start','C','E'):
                c.sync(s,stage,related,perturb=variant)
            item,packet=packet_run(s,c,q,local,None)
            changes[variant]=item
            blank.append(dict(id=checksum([c.name,related,'edit',variant]),request=packet,response=None))
    require(changes['unchanged']['materials_hash']==rows['redo']['materials_hash'] and
            len({(changes[v]['materials_bytes'],tuple(changes[v]['source_order']))
                 for v in ('unchanged','placebo','flip')})==1,
            '置换意外改变原件总字节数。')
    return dict(id=c.name,related=related,seal=prior['seal'],diagnostic=rows,edits=changes)
