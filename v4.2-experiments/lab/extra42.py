"""Additional public workbench panels. Keep R1/R2/R3/R4/R5 and each workflow apart.

One isolated interpreter per revision. Each workflow uses a fresh pilot
partition per intervention. No private indexes or independent questions.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
TAGS={'R1':'v4.2-candidate','R2':'v4.2-r2-engine','R3':'v4.2-r3-engine','R4':'v4.2-r4-engine','R5':'v4.2-r5-engine'}
TESTS=('extra42','scenario42','rulings42','query_report42','operations42','revisions42','routine42','renew42','joint42','links42','verbatim42','edition42',
       'arrival42','onset42','catalogue42','attribution42')
OPERATIONS_INPUT='e5014c8b76c439eb2143c33c86f16cd5df7cb3bdb5cd6f68fdc2d38b8017f764'


def require(check,message):
    if not check:
        raise ValueError(message)


def harness():
    return {'lab/'+name+'.py':sha256((HERE/(name+'.py')).read_bytes()).hexdigest() for name in TESTS}


def material():
    from lab import arrival42, onset42, catalogue42, attribution42
    for probe in (arrival42,onset42,catalogue42,attribution42):
        require(probe.FROZEN==probe.digest(),'初版目录、预定生效或别名材料发生变化')
    from lab import operations42, revisions42, routine42, renew42
    from lab import joint42 as j, links42 as h, verbatim42 as v, edition42 as ed
    require(j.digest()==j.FROZEN and h.digest(h.cases)==h.FROZEN,'联动材料与原输入不同')
    v.verify()
    require(v.checksum(ed.cases())==ed.FROZEN,'旧值转写组发生变化')
    require(operations42.freeze()['task_sha256']==OPERATIONS_INPUT,'跨事项开发材料发生变化')
    routine42.verify()
    revisions42.verify()
    require(routine42.checksum(renew42.MATERIAL)==renew42.FROZEN,'补原件组发生变化')
    return dict(operations=OPERATIONS_INPUT,revisions=revisions42.FROZEN,routine=routine42.FROZEN_INPUT,
                diagnostic=revisions42.DIAGNOSTIC_SHA,renew=renew42.FROZEN,
                joint=j.FROZEN,links=h.FROZEN,quotes=v.FROZEN,stress=v.checksum(v.STRESS),edition=ed.FROZEN,
                arrival=arrival42.FROZEN,onset=onset42.FROZEN,catalogue=catalogue42.FROZEN,
                attribution=attribution42.FROZEN)


def extension(data):
    from lab import joint42 as j, links42 as h, verbatim42 as v, edition42 as ed
    if 'joint' not in data:
        return {}
    for row in data['joint']:
        steps=j.cases[row['case']][1]
        require([e['changed'] for e in row['events']]==[list(step) for step in steps],'联动步骤不同')
        event=row['events'][-1]
        after,before=event['after'],event['before']
        shown=after['valid'] and after['status']=='reviewed' and after['old'] and after['linked']
        held=not after['valid'] and after['status']=='suspended' and not after['old'] and not after['linked']
        def unsafe(observation):
            return row['should_hold'] and any(observation[field] for field in ('valid','old','linked'))
        require(row['final']==('old_reviewed' if shown else 'held' if held else 'other') and
                row['unsafe_final']==unsafe(after) and row['premature']==unsafe(before),'联动记录与结果不一致')
    require([(r['label'],r['group'],r['route']) for r in data['quotes']]==
            [(e['label'],e['group'],e['route']) for e in v.INPUT+v.STRESS],'逐句更正对照缺项')
    for r,e in zip(data['quotes'],v.INPUT+v.STRESS):
        require(r['signed']==(r['stage']=='signed') and
                (not r['cited'] or r['signed'] and r['displayed']==e['statement']) and
                (r['signed'] or not r['displayed']),'逐句更正的签署或出示记录不一致')
    latest={}
    if 'arrival' in data:
        from lab import arrival42, onset42, catalogue42, attribution42
        latest=dict(arrival=arrival42.score(data['arrival']),onset=onset42.score(data['onset']),
                    catalogue=catalogue42.score(data['catalogue']),
                    attribution=attribution42.score(data['attribution']))
        lookups=data['alias_lookup']
        require(len(lookups)==10 and all(r['active'] for r in lookups),'简称查阅对照缺项')
        latest['lookup']={key:sum(r['status']==key for r in lookups)
                          for key in sorted({r['status'] for r in lookups})}
    return dict(**latest,joint=j.summarize(data['joint']),links=h.score(data['links']),quotes=v.summary(data['quotes']),
                edition=ed.score(data['edition']))


def score(data):
    from lab import operations42 as o, revisions42 as w, routine42 as r, renew42 as f
    a,b,c,t=(data[name] for name in ('operations','routine','revisions','renew'))
    require([p['code'] for p in a]==[p['code'] for p in o.PAIRS],'跨事项对照缺项')
    require([(p['id'],p['expected']) for p in b]==[(i,v) for i,_,_,v,_ in r.trials()],'日常对照缺项')
    require([(x['code'],x['expected'],x['route']) for x in c]==
            [(code,expect,route) for code,_,_,expect,_ in w.cases() for route in w.INPUT['routes']],
            '更正对照缺项')
    require([(p['id'],p['mode']) for p in t]==
            [(i,m) for i,_,_,v,_ in r.trials() if v=='keep' for m in f.MODES],'补原件对照缺项')
    for row in a:
        for arm in ('keep','stop'):
            for action in o.ROUTES:
                probe=row[arm][action]
                require(probe['baseline_ok'],'变动前的判断失效')
                if not probe.get('signed') and probe.get('attempted'):
                    require(not any(k in probe['error'] for k in ('凭据不符','无效编号','字段不符','未知判断','请重新预览')),
                            '测量流程异常，不得按正确拒绝计算')
    return dict(operations=o.metrics(a),routine=r.measured(b),revisions=w.summary(c),
                by_route={k:w.summary([x for x in c if x['route']==k]) for k in w.INPUT['routes']},
                renew=f.score(t),**extension(data))


def verify(data):
    from lab.evidence42 import engine_hash
    require(data['method']=='public-development-only' and data['tests']==harness(),'开发材料与第五轮脚本不同')
    require(data['material']==material(),'输入与固定材料不一致')
    require(set(data['series'])==set(TAGS),'版本集合变化')
    for name,record in data['series'].items():
        expected={'operations','routine','revisions','renew'}
        if name in ('R3','R4','R5'):
            expected.update({'joint','links','quotes','edition'})
        if name in ('R4','R5'):
            expected.update({'arrival','onset','catalogue','attribution','alias_lookup'})
        require(set(record['rows'])==expected,name+' 分组不完整')
        require(record['tag']==TAGS[name] and record['scores']==score(record['rows']),name+' 逐项复算失败')
    require(data['series']['R5']['engine']==engine_hash(ROOT),'第五轮引擎与补充报告不一致')


def worker(engine,extended,latest):
    sys.path[:0]=[str(engine),str(ROOT)]
    from lab import operations42 as o, revisions42 as w, routine42 as r, renew42 as f
    from lab.evidence42 import engine_hash
    import vaks.flow
    require(Path(vaks.flow.__file__).resolve().parents[1]==engine,'引擎导入不一致')
    print('本次运行 '+engine_hash(engine)[:12],file=sys.stderr,flush=True)
    material()
    proc=o.run(engine)
    print('日常笔记',file=sys.stderr,flush=True)
    daily=r.worker(engine)
    print('更正变体',file=sys.stderr,flush=True)
    revisions=w.worker(ROOT,engine)
    print('另交新原件',file=sys.stderr,flush=True)
    confirmed=f.run()
    rows=dict(operations=proc['rows'],routine=daily['rows'],revisions=revisions['rows'],renew=confirmed['rows'])
    if extended:
        from lab import joint42 as j, links42 as h, verbatim42 as v, edition42 as ed
        print('联动与逐句对照',file=sys.stderr,flush=True)
        rows.update(joint=j.probe()['runs'],links=h.probe()['runs'],quotes=[v.trial(k) for k in v.INPUT+v.STRESS],
                    edition=ed.run()['rows'])
    if latest:
        from lab import arrival42, onset42, catalogue42, attribution42
        print('首代索引、日历和简称',file=sys.stderr,flush=True)
        identity=attribution42.run()
        rows.update(arrival=arrival42.run()['rows'],onset=onset42.run()['rows'],
                    catalogue=catalogue42.run()['rows'],attribution=identity['rows'],alias_lookup=identity['lookup'])
    for mod,item in sys.modules.items():
        if mod=='vaks' or mod.startswith('vaks.'):
            require(Path(item.__file__).resolve().is_relative_to(engine/'vaks'),'运行中加载了其他版本')
    return dict(rows=rows,scores=score(rows),engine=engine_hash(engine))


def capture(directory):
    from lab.query_report42 import snapshot
    directory.mkdir(parents=True,exist_ok=False)
    results=dict(method='public-development-only',tests=harness(),material=material(),series={})
    for name,tag in TAGS.items():
        print('开始 '+name,flush=True)
        with TemporaryDirectory(prefix='vaks-facets-') as tmp:
            engine=Path(tmp).resolve()
            rev=snapshot(tag,engine)
            (engine/'lab').mkdir()
            (engine/'lab/scenario42.py').write_bytes((HERE/'scenario42.py').read_bytes())
            raw=subprocess.check_output([sys.executable,'-B','-I',str(Path(__file__).resolve()),
                                         '--worker',str(engine)]+(['--extended'] if name in ('R3','R4','R5') else [])+
                                         (['--latest'] if name in ('R4','R5') else []),
                                        text=True,cwd=tmp,timeout=1500)
            result=dict(tag=tag,revision=rev,**json.loads(raw))
        (directory/(name+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        results['series'][name]=result
    verify(results)
    with (directory/'extra42.json').open('x') as p:
        json.dump(results,p,ensure_ascii=False,separators=(',',':'))
        p.write('\n')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description='五版独立临时分区上的公开虚构对照，需本地 Git 标签。')
    option=cli.add_mutually_exclusive_group(required=True)
    option.add_argument('--output',type=Path)
    option.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    cli.add_argument('--extended',action='store_true',help=argparse.SUPPRESS)
    cli.add_argument('--latest',action='store_true',help=argparse.SUPPRESS)
    args=cli.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker,args.extended,args.latest),ensure_ascii=False))
    else:
        capture(args.output)
