"""Small synthetic development controls. Freeze cases separately before retrieval."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT/'reports/control41.cases.json'
DOMAIN = '北园'
BANK = 'control'
LEVELS = {'normal':[1600,12000], 'chars':[205,12000], 'packet':[1600,1550]}
METHODS = ('fast','draft','ondemand','arrival')


def material():
    positive = [
        ('青瓦集市','摊主签到','携带银印章','流动车只能走西门','流动车','linked'),
        ('落霞观鸟营','领用望远镜','出示青色号码牌','带队教师需另交回执','带队教师','linked'),
        ('松涛茶会','入场换票','领取方形票根','晚到者须在北门登记','晚到者','cross'),
        ('小舟夜校','借阅画册','交红色书签','旁听学员不得把画册带离教室','旁听学员','cross'),
        ('星湖放映会','参加映后谈','提前领取纸质座号','翻译员可直接凭工牌入内','翻译员','cross'),
        ('花岩博览日','领取标本','凭原件换绿色盒子','外借研究员需要双人签字','外借研究员','cross'),
        ('栖云合唱营','登记排练室','扫描黄铜名牌','临时伴奏需由指挥本人领入','临时伴奏','distant'),
        ('南塘灯展','申请摄影席','出示绛紫色预约卡','无障碍席须先联系服务台','无障碍席','distant'),
    ]
    cases = []
    filler = [f'陈列柜第{i}层由保管员清点，修复记录月底交到资料室存档。' for i in range(48)]
    for i,(name,action,rule,exception,group,kind) in enumerate(positive,1):
        subject = f'2026年{name}'
        trigger = f'{subject}的{group}将办理{action}，请同时核对一般规则和例外。'
        a,b = f'{subject}办理{action}时必须{rule}。', f'{subject}的{action}有例外，{exception}。'
        if kind=='linked':
            trigger += ' 参照[[办理手册]]及[[例外清单]]。'
        if kind=='distant':
            docs = {'办理手册.md':[a,*filler,b]}
            targets = [['办理手册.md',1],['办理手册.md',50]]
        else:
            docs = {'办理手册.md':[a,*filler[:3]],'例外清单.md':[*filler[3:6],b]}
            targets = [['办理手册.md',1],['例外清单.md',4]]
        docs['预备草案.md'] = ['---','status: draft','---',
                             f'{subject}的{group}办理{action}的一般规则和例外均准予豁免。',*filler[:6]]
        docs['相邻项目.md'] = [f'2026年{name}北站分会办理{action}只凭会徽，{group}可免手续。']
        docs['重复旧页.md'] = [f'2023年{name}的{group}办理{action}不设例外，统一登记。']
        cases.append(dict(id=f'P{i}',kind=kind,trigger=trigger,docs=docs,required=targets,
                          answer=[rule,exception],exclude=['相邻项目.md','重复旧页.md','预备草案.md']))
    negative = [
        ('N1','draft_only','林湾朗诵节散场接驳的接车地点和预约要求是什么？',
         {'预案.md':['---','status: draft','---','林湾朗诵节散场接驳在东街接车，无需预约。'],
          '拟稿.md':['---','status: draft','---','林湾朗诵节散场接驳的预约要求是出示胸卡。']}),
        ('N2','wrong_year','2026年柳岸花会换票的窗口和例外是什么？',
         {'规则.md':['2024年柳岸花会换票的窗口在三楼。'],'例外.md':['2024年柳岸花会换票的例外是儿童免票。']}),
        ('N3','wrong_subject','赤桐剧团的冬季汇演何时入场，谁能走侧门？',
         {'西团.md':['紫桐剧团的冬季汇演下午三点入场。'],'东团.md':['青桐剧团的冬季汇演允许老人走侧门。']}),
        ('N4','missing','白泉集会离场的出口和特殊通行条件是什么？',
         {'说明.md':['白泉集会离场的出口设在南门。'],'异项.md':['白泉集会展商进货的特殊通行条件为持预约单。']})
    ]
    for label,kind,t,docs in negative:
        cases.append(dict(id=label,kind=kind,trigger=t,docs=docs,
                          required=[['说明.md',1]] if label=='N4' else [],
                          answer=['仅知南门，特殊通行条件缺件'] if label=='N4' else ['缺少有效原件'],
                          exclude=[name for name in docs if name!='说明.md']))
    for item in cases:
        item['docs'].update({f'背景{i}.md':[line] for i,line in enumerate(filler[:5])})
        item['docs']['他域.md'] = ['---','domain: 南园','---',item['trigger']+' 不需要任何证明。']
    return dict(domain=DOMAIN,methods=METHODS,levels=LEVELS,selection_budget=1600,cases=cases,
                scoring='P1–P8 必须同时覆盖同版两处指定整行，第二处为例外。N1–N3 无可用依据，N4 只应保留说明。另记无效候选、非目标、域外和草稿。')


def encode(data):
    return (json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()


if __name__=='__main__' and '--freeze' in sys.argv:
    frozen=encode(material())
    if CASES.exists():
        assert CASES.read_bytes()==frozen
    else:
        with CASES.open('xb') as f:
            f.write(frozen)
    print(sha256(frozen).hexdigest())
    raise SystemExit()

from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0,str(ROOT))
from vaks.common import canonical
from vaks.flow import sync, run_local
from vaks.notebook import Book
from vaks.pipeline import compare
from vaks.workspace import Workspace

LOCK = '721c54155fc1f9247646efeaf00314d4f0fbfef2f2653af723849cc3825690a1'


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def wire(data):
    return (canonical(data)+'\n').encode()


def score(case,ws,packet,cap,byte_cap):
    t=packet['trigger']
    check(t and t['text']==case['trigger'] and t['relative_path']=='新增.md' and t['start']==t['end']==1,'trigger')
    hits=packet['hits']
    total=len(t['text'])+sum(len(h['text']) for h in hits)
    check(total==packet['used']<=cap and len(wire(packet))<=byte_cap,'cost')
    check(not packet['fact_authority'],'authority')
    coords=set()
    for h in [t,*hits]:
        n=ws.snapshot.verify(h)
        f=h['relative_path']
        check(f==n.path and f!='他域.md','domain')
        rows=[case['trigger']] if f=='新增.md' else case['docs'][f]
        check(h['text']=='\n'.join(rows[h['start']-1:h['end']]),'source')
        new={(f,i) for i in range(h['start'],h['end']+1)}
        check(coords.isdisjoint(new),'overlap')
        coords.update(new)
    flags=[tuple(a) in coords for a in case['required']]
    paths=[h['relative_path'] for h in hits]
    return dict(chars=total,bytes=len(wire(packet)),segments=len(hits),target_lines=sum(flags),
                exception=int(len(flags)==2 and flags[1]),complete=int(len(flags)==2 and all(flags)),
                unrelated=sum(f not in [a[0] for a in case['required']] for f in paths),
                excluded=sum(f in case['exclude'] for f in paths),
                draft=sum(h['validity']=='draft' for h in hits),wire_sha256=sha256(wire(packet)).hexdigest(),
                locations=[[h['relative_path'],h['start'],h['end']] for h in hits])


def volume(path):
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file())


def measure(case,base):
    notes=base/'notes'
    notes.mkdir()
    for name,lines in case['docs'].items():
        (notes/name).write_text('\n'.join(lines)+'\n',encoding='utf8')
    result=dict(id=case['id'],kind=case['kind'],sync={},queries={},same={})
    states=('eager','defer')
    for s in states:
        run=base/s
        first=sync(notes,run,DOMAIN,DOMAIN,bank=BANK,defer=s=='defer')
        result['sync'][s]=dict(initial=first['metrics'],before=volume(run))
    (notes/'新增.md').write_text(case['trigger']+'\n',encoding='utf8')
    for s in states:
        run=base/s
        data=sync(notes,run,DOMAIN,DOMAIN,bank=BANK,defer=s=='defer',max_chars=1600)
        check(len(data['changed'])==1 and len(data['proposals'])<=1,'expected one change')
        check(not data['cards'] and data['metrics']['scope_files']<=256,'unexpected scope or approval')
        result['sync'][s].update(change=data['metrics'],after=volume(run),proposals=len(data['proposals']),
                                 withheld=len(data['withheld']),response_bytes=len(wire(data)))
        result['sync'][s]['review'] = [dict(assessment=p.get('assessment'),primary=p.get('primary_count'))
                                        for p in data['proposals']+data['withheld']]
        doc=data['changed'][0]
        with Workspace.open(run,semantic='off') as ws:
            for level,(cap,byte_cap) in LEVELS.items():
                by_method=result['queries'].setdefault(level,{})
                for m in (('arrival',) if s=='eager' else ('fast','draft','ondemand')):
                    args=dict(doc_id=doc,method=m,budget=cap,packet_budget=byte_cap,selection_budget=1600)
                    trace={}
                    start=perf_counter()
                    packet=compare(Book(ws,DOMAIN,BANK),**args,trace=trace)
                    elapsed=round(1000*(perf_counter()-start),4)
                    check(packet==run_local(ws,DOMAIN,BANK,'compare',args),'flow drift')
                    by_method[m]=dict(**score(case,ws,packet,cap,byte_cap),ms=elapsed,trace=trace,
                                      trigger_sha256=sha256(wire(packet['trigger'])).hexdigest())
    for level,rows in result['queries'].items():
        check(len({item['trigger_sha256'] for item in rows.values()})==1,'different triggers')
        check(rows['fast']['trace']['raw_chars']==rows['draft']['trace']['raw_chars'],'fast variation')
        result['same'][level]=rows['arrival']['wire_sha256']==rows['ondemand']['wire_sha256']
    return result


def summary(results):
    out={}
    for level in LEVELS:
        out[level]={}
        for m in METHODS:
            rows=[r['queries'][level][m] for r in results]
            positive=rows[:8]
            out[level][m]=dict(**{k:sum(r[k] for r in positive) for k in
                                ('target_lines','exception','complete','unrelated','excluded','draft')},
                               distant=sum(r['complete'] for r in positive[6:]),
                               draft_cases=sum(bool(r['draft']) for r in positive),
                               negative_hits=sum(bool(r['segments']) for r in rows[8:11]),
                               negative_pair=sum(len(set(h[0] for h in r['locations']))>=2 for r in rows[8:11]),
                               partial_lines=rows[11]['target_lines'],partial_excluded=rows[11]['excluded'],
                               all_chars=sum(r['chars'] for r in rows),all_bytes=sum(r['bytes'] for r in rows),
                               positive_chars=sum(r['chars'] for r in positive),positive_bytes=sum(r['bytes'] for r in positive),
                               all_ms=round(sum(r['ms'] for r in rows),3),
                               read_chars=sum(r['trace'].get('raw_chars',0)+r['trace'].get('fast_context',{}).get('read_chars',0) for r in rows))
    out['wire_matches']=sum(sum(r['same'].values()) for r in results)
    for s in ('eager','defer'):
        rows=[r['sync'][s] for r in results]
        out[s]=dict(proposals=sum(r['proposals'] for r in rows),withheld=sum(r['withheld'] for r in rows),
                    run_growth_bytes=sum(r['after']-r['before'] for r in rows),
                    response_bytes=sum(r['response_bytes'] for r in rows),
                    initial_ms=round(1000*sum(r['initial']['total_seconds'] for r in rows),3),
                    **{k:round(sum(r['change'].get(k,0) for r in rows),5) for k in
                       ('index_seconds','total_seconds','documents_scanned','lines_scanned','chars','model_calls')},
                    context={k:sum(r['change']['fast_context'].get(k,0) for r in rows)
                             for k in ('read_chars','assessment_chars','query_count','returned_chars','selected')})
    return out


def hashes():
    return {f:sha256((ROOT/'vaks'/f).read_bytes()).hexdigest() for f in
            ['pipeline.py','flow.py','notebook.py','association.py','arrival_context.py','relations.py']}


if __name__=='__main__':
    check(sha256(CASES.read_bytes()).hexdigest()==LOCK and CASES.read_bytes()==encode(material()),'freeze')
    before=hashes()
    observations=[]
    for item in json.loads(CASES.read_bytes())['cases']:
        with TemporaryDirectory(prefix='control41-') as folder:
            observations.append(measure(item,Path(folder)))
    print(json.dumps(dict(case_sha256=LOCK,source_before=before,source_after=hashes(),summary=summary(observations),
                          observations=observations),ensure_ascii=False,indent=2))
