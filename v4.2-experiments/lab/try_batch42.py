"""Exercise AI2 only on disposable, fictional text. No vault or remote model."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.batch_history42 import prior_hash
from lab.scenario42 import Sandbox
from lab.try_ai42 import ask, receive
from vaks.batch42 import BatchSession, DEFAULT_METHOD, reading_options
from vaks.common import canonical
from vaks.initiative42 import Inquiry, NO_AUTHORITY
from vaks.learning import clean, hash_text, require
from vaks.notebook import Book
from vaks.workspace import Workspace, params


def inputs(data):
    params(data, ('old','arrivals'), ('updates','page_size','method'))
    for key,low,high in [('old',0,80),('arrivals',2,50),('updates',0,8)]:
        group=data.get(key,[])
        require(type(group) is list and low<=len(group)<=high,'资料数量不符。')
        for text in group:
            clean(text,4096)
    page=data.get('page_size',8)
    method=data.get('method',DEFAULT_METHOD)
    require(type(page) is int and 1<=page<=50,'分页不符。')
    return page,reading_options(method)


def _export(value):
    # Never export ephemeral ledger capabilities or clock-dependent metrics.
    if isinstance(value,dict):
        return {k:_export(v) for k,v in value.items() if k not in
                ('ticket','checksum','ledger','revision','generation','proposal_sha256','model_ms')}
    if isinstance(value,list):
        return [_export(v) for v in value]
    return value


def trial(data, decide):
    page,opts=inputs(data)
    counts=Counter()
    sizes=Counter()
    def read(packet):
        stage=packet.get('stage','draft-impact')
        counts[stage]+=1
        sizes[stage]+=len(canonical(packet).encode())
        return decide(stage,packet)

    with TemporaryDirectory(prefix='vaks-batch-') as directory:
        s=Sandbox(directory,domain='书院')
        for i,text in enumerate(data['old'],1):
            s.put(f'old{i:02d}',text)
        if data['old']:
            s.sync()
        for i,text in enumerate(data['arrivals'],1):
            s.put(f'new{i:02d}',text)
        revision=s.sync(bootstrap=not data['old'])['revision']
        pages=[]
        with Workspace.open(s.run,semantic='off') as ws:
            batch=BatchSession(Book(ws,s.domain),revision,**opts)
            while not batch.done:
                out=batch.advance(read,max_docs=page)
                pages.append(dict(status=out['status'],read=len(out['reviews']),
                                  left=len(out['deferred']),groups=len(out['groups'])))
        if data.get('updates'):
            for i,text in enumerate(data['updates'],1):
                s.put(f'change{i:02d}',text)
            revision=s.sync(defer=False)['revision']
        result=[]
        for draft in out['groups']:
            impact=None
            if data.get('updates') and draft['status']=='pending_review':
                view=s.call('draft-impact',draft=draft)
                if view['packet']:
                    reply=read(view['packet'])
                    impact=s.call('draft-impact',draft=draft,ticket=view['ticket'],reply=reply)
                else:
                    impact=dict(status='paused',reason=view['reason'],**NO_AUTHORITY)
            result.append(dict(status=(impact or draft)['status'],draft=draft,update=impact))
        final=s.call('status')
        require(not final['cards'] and final['revision']==revision,'有额外的写入或版本不符。')
        return _export(dict(status=out['status'],pages=pages,groups=result,reviews=out['reviews'],
                            calls=dict(counts),input_bytes=dict(sizes),approved_count=0,**NO_AUTHORITY))


def _recorded(filename,digest):
    raw=Path(__file__).with_name(filename).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==digest,'原始合看记录有变化。')
    case=json.loads(raw)
    steps=iter(case['steps'])
    trace=[]
    def recorded(stage,packet):
        step=next(steps)
        require(stage==step['stage'] and prior_hash(packet)==step['packet_sha256'],
                '阅读输入已变化，请重新测试。')
        # For the offline explanation only. Never feed this trace to a reader.
        trace.append(dict(stage=stage,rows=packet.get('materials',{}),
                          extra=packet.get('extra',{}),answer=step['action']))
        return step['action']
    out=trial(case['input'],recorded)
    require(next(steps,None) is None and out['status']=='complete' and len(out['groups'])==1
            and len(out['pages'])==2 and out['pages'][0]['groups']==0,'阅读记录不完整。')
    require(out['approved_count']==0 and all(out[k] is False for k in NO_AUTHORITY),
            '不应有已审批结果。')
    return dict(inputs=case['input'],output=out,trace=trace)


def replay():
    item=_recorded('batch_live42.json','47109ed5b8674cb8c2374a78c88f7c90b563f0711f450f0ddddd9afb4baf1e9a')
    group=item['output']['groups'][0]
    require(group['draft']['status']=='pending_review' and group['status']=='paused'
            and group['draft']['coverage']['copies']=={'new04':'new03'}
            and group['update']['checks']['E1']['verdict']=='hold'
            and group['update']['checks']['E2']['verdict']=='keep','更正复测未通过。')
    return item


def replay_large():
    item=_recorded('batch_large42.json','2410e46515b8a6aeb6c7b9d7cc6ff1cb6dad8d96c161bd23ad35652dca9699d0')
    out=item['output']
    first,last=item['trace'][0],item['trace'][8]
    d=out['groups'][0]['draft']
    require(out['calls']==dict(source=9,screen=2,joint=1)
            and first['rows']['C'] not in last['rows'].values()
            and last['rows']['C'] not in first['rows'].values()
            and d['status']=='pending_review' and len(d['screen_quotes'])==7
            and {r['doc_id'] for r in d['evidence'].values()}=={'new01','new09','old01','old02'}
            and d['coverage']['unaccounted']==0,'跨页联想未能复现。')
    return item


def replay_transfer():
    filename='batch_transfer42.json'
    item=_recorded(filename,'aa8231731c999a171795457d7e0ee0493a7f14963818a913429e5f8cdb138bcf')
    data=item['inputs']
    controls=json.loads(Path(__file__).with_name(filename).read_text(encoding='utf-8'))['controls']
    item['controls']=[]
    # Each original AI1 reader saw only its own new text and the two older sources.
    with TemporaryDirectory(prefix='vaks-control-') as directory:
        s=Sandbox(directory,domain='书院')
        for i,t in enumerate(data['old'],1):
            s.put(f'old{i:02d}',t)
        s.sync()
        for i,t in enumerate(data['arrivals'],1):
            s.put(f'new{i:02d}',t)
        rev=s.sync()['revision']
        with Workspace.open(s.run,semantic='off') as ws:
            for i,step in enumerate(controls,1):
                task=Inquiry(Book(ws,s.domain),f'new{i:02d}',revision=rev,limit=6,initial=6,
                             rounds=0,compact=True,batch=False)
                require(hash_text(task.packet())==step['packet_sha256'],'单独阅读的材料发生变化。')
                d=task.step(step['action'])
                require(d['status']=='control_only' and set(d['basis'])=={'C','N1','N2'},
                        '单份对照的依据发生变化。')
                item['controls'].append(dict(text=task.rows['C']['text'],first=d['idea'],
                                             check=d['check'],size=d['metrics']['input_bytes'],
                                             rows=[r['text'] for k,r in task.rows.items() if k!='C']))
    d=item['output']['groups'][0]['draft']
    require(len(item['controls'])==2 and d['status']=='pending_review' and
            {r['doc_id'] for r in d['evidence'].values()}=={'new01','new02','old01','old02'},
            '跨领域合看未能复现。')
    return item


def demo(large=False,transfer=False):
    item=replay_transfer() if transfer else replay_large() if large else replay()
    out=item['output']
    group=out['groups'][0]
    print('虚构演示 · 重新检索原文并回放记录，未调用在线模型')
    for page in out['pages']:
        print(f"已读 {page['read']} 份，还有 {page['left']} 份，已合看 {page['groups']} 组。")
    for key,ref in group['draft']['evidence'].items():
        print(key,ref['text'])
    if large or transfer:
        if large:
            print('七份单独核对，未用作依据。')
        else:
            for c in item['controls']:
                print('原版分开读　'+c['first'])
        print('待核想法　'+group['draft']['idea'])
        print('怎么核对　'+group['draft']['check'])
        print('没有加入已审判断，临时资料已清除。')
        return
    print('原待核想法　'+group['draft']['idea'])
    for k,check in group['update']['checks'].items():
        print(k,check['quote'],check['reason'])
    print('结论已暂停。没有加入已审判断，临时资料已清除。')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--live',action='store_true',help='由本机宿主逐轮接收并回答请求')
    mode.add_argument('--large',action='store_true',help='回放九份原文的灯会示例')
    mode.add_argument('--transfer',action='store_true',help='回放咖啡、相声与广播剧的跨领域联想')
    args=p.parse_args()
    if not args.live:
        demo(args.large,args.transfer)
    else:
        try:
            result=trial(receive(1800000),ask)
        except (ValueError,TypeError,KeyError,IndexError,OSError,RuntimeError,EOFError):
            result=dict(status='not_completed',**NO_AUTHORITY)
        print(canonical(dict(result=result)),flush=True)
        if result['status'] in ('not_completed','incomplete','stale_batch'):
            raise SystemExit(1)
