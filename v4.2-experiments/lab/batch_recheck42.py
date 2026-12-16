"""Replay the original ceramic-studio question and follow the single-note miss to its full batch."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from lab.batch_challenge42 import study
from lab.batch_history42 import prior_hash
from lab.scenario42 import sandbox
from vaks.batch42 import BatchSession
from vaks.common import canonical
from vaks.initiative42 import NO_AUTHORITY
from vaks.learning import hash_text, require
from vaks.notebook import Book
from vaks.workspace import Workspace

HERE=Path(__file__).parent
DIGEST='247fb5c3ce78b5b70025fc27fbd0fc19e0883264af444783b30f1a53862ba9ef'
OLD=['陶艺馆周末只接待有效预约的社团。','星河社计划周六参观陶艺馆。']
SHORT=['星河社预约成功。','陶艺馆因设备检修，取消当天全部预约。']
CLEAR=['陶艺馆周四通知，星河社本周六的参观预约成功，预约号为 X27。',
       '陶艺馆周五发出检修通知，取消本周六全部参观预约，包含此前已确认的预约。']


@contextmanager
def sample(label):
    if label=='S':
        with study(10,2) as (book,rev,_):
            yield book,rev
    else:
        with sandbox(domain='见闻') as s:
            for i,text in enumerate(OLD,1):
                s.put(f'o{i}',text)
            s.sync()
            for name,text in zip('ab',CLEAR if label=='U' else SHORT):
                s.put(name,text)
            e=s.sync()
            with Workspace.open(s.run,semantic='off') as ws:
                yield Book(ws,s.domain),e['revision']
            require(not s.call('status')['cards'],'试读不应产生已审判断。')


def replay(label,steps):
    trace=[]
    with sample(label) as (book,rev):
        session=BatchSession(book,rev)
        def recorded(packet):
            step=steps[len(trace)]
            digest=prior_hash(packet) if label in ('T','S') else hash_text(packet)
            require(digest==step['packet_sha256'] and step['stage']==packet['stage'],'追查材料变动。')
            rows=packet['materials']
            trace.append(dict(stage=step['stage'],source=rows['C']['text'],
                              raw=[v['text'] for v in rows.values()],size=len(canonical(packet).encode()),
                              action=step['action']))
            return step['action']
        out=session.advance(recorded)
        require(session.done and out['status']=='complete' and len(trace)==len(steps)
                and not out['deferred'] and all(out[k] is False for k in NO_AUTHORITY),
                '整批复读不完整。')
        groups=out['groups']
        for g in groups:
            require(g['status']=='pending_review' and g['coverage']['complete'] and
                    not g['coverage']['unaccounted'] and all(g[k] is False for k in NO_AUTHORITY),
                    '合看越权或少了原件。')
        size=sum(r['size'] for r in trace)
        require(size==sum(r['metrics']['input_bytes'] for r in [*out['reviews'].values(),*groups]),
                '阅读费用口径与记录不一致。')
        if label!='S':
            expected=set(OLD+(CLEAR if label=='U' else SHORT))
            require(all(set(r['raw'])==expected for r in trace),'同批新文或旧文缺失。')
        if label in ('T','V'):
            require(not groups and len(trace)==2 and all(r['action']['action']=='skip' for r in trace),
                    '未交代日期的通知不可直接裁断。')
        if label=='U':
            require(len(groups)==1 and len(groups[0]['evidence'])==4 and len(trace)==3 and
                    'X27' in groups[0]['idea'],'补齐资料后的四处依据缺失。')
        if label=='S':
            original=json.loads((HERE/'batch_extra_reads42.json').read_text(encoding='utf-8'))
            require(len(trace)==7 and len(groups)==2 and
                    steps[4]['packet_sha256']==original[10]['wide']['steps'][0]['packet_sha256']
                    and '松门' not in ''.join(trace[4]['raw']) and '松门' in ''.join(trace[2]['raw']),
                    '起点或日期更正的原文查找结果改变。')
            require('东坪' in groups[0]['idea'] and '西坪' in groups[1]['idea'] and
                    {'C','N4','P1','P2','P3'}==set(groups[1]['evidence']) and
                    '松门借长卷纸' in groups[1]['evidence']['N4']['text'] and
                    '鹿青去松门借长卷纸' in groups[1]['idea'],'未能从同批的另一份资料补回原文。')
        return dict(size=size,calls=len(trace),trace=trace,ideas=[
            dict(idea=g['idea'],check=g['check'],risk=g['risk'],scope=g['scope'],
                 evidence={k:dict(text=v['text'],reason=g['basis'][k],file=v['relative_path'],line=v['start'])
                           for k,v in g['evidence'].items()})
            for g in groups])


def recheck():
    raw=(HERE/'batch_recheck42.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==DIGEST,'复读记录有变化。')
    cases=json.loads(raw)
    return {k:replay(k,cases[k]) for k in ('T','S','V','U')}


if __name__=='__main__':
    for key,item in recheck().items():
        print(key,item['calls'],'轮',item['size'],'字节',
              [x['idea'] for x in item['ideas']] or '暂不判断')
