"""Produce the public R1 / R5 comparison, keeping each raw run separately.

From the R5 Git worktree run:
.venv/bin/python -B -m lab.evidence42 --baseline ../path-to-R1 --output /a/new/directory
Each process receives only the selected engine, the public harness and fictional
inputs. It never loads study materials, a vault, or an external service.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
BASE_TAG='v4.2-candidate'
RELEASE_TAG='v4.2-r5-engine'
SIDES=('baseline','candidate')
PROBES=('contrast42','rulings42')
HARNESS=('compare42.py','century42.py','precision42.py','contrast42.py','rulings42.py',
         'scenario42.py','query_report42.py','competition42.py','cases42.json','competition42.json',
         'jurisdiction42.py','check_flow42.py','../tests/test_query_boundary42.py',
         '../tests/test_history_rank42.py')


def check(ok,detail):
    if not ok:
        raise ValueError(detail)


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def harness():
    return {(HERE/k).resolve().relative_to(ROOT).as_posix():file_hash(HERE/k) for k in HARNESS}


def engine_hash(root):
    paths=sorted((root/'vaks').glob('*.py'))
    return sha256(''.join(p.name+file_hash(p) for p in paths).encode()).hexdigest()


def query_hash(root):
    files={p.name:file_hash(p) for p in (root/'vaks').iterdir()
           if p.suffix=='.py' or p.name in ('jieba-pos.json','jieba-nominal.zlib')}
    files['settings.json']=file_hash(root/'settings.json')
    return sha256(json.dumps(files,ensure_ascii=False,sort_keys=True,
                             separators=(',',':')).encode()).hexdigest()


def worker(root,probe):
    check(probe in PROBES,'未知开发实验')
    sys.path[:0]=[str(root),str(ROOT)]
    module=importlib.import_module('lab.'+probe)
    import vaks.flow
    check(Path(module.__file__).resolve()==HERE/(probe+'.py'),'开发脚本版本不符')
    check(Path(vaks.flow.__file__).resolve().parents[1]==root,'引擎导入有误')
    module.main()
    for name,m in sys.modules.items():
        if name=='vaks' or name.startswith('vaks.'):
            check(Path(m.__file__).resolve().is_relative_to(root/'vaks'),'检测到混版导入')


def raw_probe(ref):
    from .query_report42 import snapshot
    with TemporaryDirectory(prefix='vaks-r5-public-') as path:
        root=Path(path)
        revision=snapshot(ref,root)
        result=dict(code_sha256=engine_hash(root),query_sha256=query_hash(root),revision=revision)
        for name in PROBES:
            command=[sys.executable,'-B','-I',str(Path(__file__).resolve()),'--worker',str(root),name]
            result[name]=json.loads(subprocess.check_output(command,cwd=path,text=True,timeout=360))
        return result


def save(path,data):
    with path.open('x',encoding='utf8') as out:
        json.dump(data,out,ensure_ascii=False,indent=2)
        out.write('\n')


def capture(output,baseline):
    from . import precision42, jurisdiction42, check_flow42
    check(not output.exists(),'请为本次实测指定新目录，不能覆盖既有输出。')
    output.mkdir(parents=True)
    save(output/'harness.json',harness())
    for name,ref,root in zip(SIDES,(BASE_TAG,RELEASE_TAG),(baseline,ROOT),strict=True):
        print('同一套公开材料',name,flush=True)
        result=raw_probe(ref)
        check(result['query_sha256']==query_hash(root),'当前运行文件与 Git 固定版本不同')
        save(output/(name+'.json'),result)
    print('提问边界与历史检索',flush=True)
    subprocess.run([sys.executable,'-B','-m','lab.query_report42','--baseline',BASE_TAG,
                    '--output',str(output/'questions.json')],cwd=ROOT,check=True)
    save(output/'jurisdiction.json',jurisdiction42.run())
    save(output/'cli.json',check_flow42.check())
    print('交替运行三轮，单独记录耗时和储存',flush=True)
    save(output/'pressure.json',precision42.run(baseline,3))
    summarize(output)


def prior_pairs():
    """Keep the full R4 dispositions and original paired checks, including losses."""
    raw=subprocess.check_output(['git','show','v4.2-r4-candidate:lab/evidence42.json'],cwd=ROOT)
    check(sha256(raw).hexdigest()=='efc4d020bf5485fe215cd49e0a9540c70aed4ea8e36d2746ed195d165e6f6bd8',
          '第四轮封存对照文件不符')
    old=json.loads(raw)['candidate']
    return {k:old[k] for k in ('revision','engine','contrast42')}


def check_prior(record):
    raw=json.dumps(record,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
    check(sha256(raw).hexdigest()=='184c06d7544d51190aabeaed63a484a1b3d29def8eaf9bea34f853246ed4a73c',
          '第四轮配对原始记录改变')


def summarize(output):
    names=(*SIDES,'harness','pressure','questions','jurisdiction','cli')
    paths={k:output/(k+'.json') for k in names}
    raw={k:json.loads(p.read_text()) for k,p in paths.items()}
    pp=raw['pressure']
    qq=raw['questions']
    check(raw['harness']==harness(),'开发脚本或材料发生变化')
    check(pp['repeats']==3 and pp['timing_valid'] and not pp['drift'],'运行中发生变化，禁止汇总')
    check(not pp['alerts'],'某轮结果异常，请核对各次压力测试')
    evidence=dict(format=2,method='public-development-only',repeats=pp['repeats'],
                  harness=raw['harness'],raw={k:file_hash(p) for k,p in paths.items()},
                  orders=[t['order'] for t in pp['trials']],jurisdiction=raw['jurisdiction'],cli=raw['cli'])
    for label in SIDES:
        probe=raw[label]
        q=qq['current'] if label=='candidate' else qq['baseline'][BASE_TAG]
        check(not pp['engines'][label]['product_dirty'],'压力测试使用了未提交的运行代码')
        check(q['engine_sha256']==probe['query_sha256'],'提问实验的版本不同')
        check(probe['code_sha256']==pp['engines'][label]['code_sha256'],'压力实验的版本不同')
        for name in PROBES:
            check(probe[name]['input_sha256']==raw['baseline'][name]['input_sha256'],'正反例输入不一致')
            check(probe[name]['script_sha256']==harness()['lab/'+name+'.py'],'实验脚本已变化')
        # Keep all cases, their labels, and both dispositions. Omit the full
        # synthetic source corpus (stored in the versioned Python fixtures).
        dataset=dict(revision=probe['revision'],engine=probe['code_sha256'],query_hash=probe['query_sha256'],
                     pressure_head=pp['engines'][label]['commit'],metrics=pp['medians'][label],
                     history=q['history'],question_inputs=q['input_sha256'],history_lookup=q['history_lookup'],
                     boundary=q['boundary'],without_preload=q['without_preload'],positive=q['published_positive'])
        for key in PROBES:
            dataset[key]={k:probe[key][k] for k in ('total','input_sha256','groups','by_route') if k in probe[key]}
        evidence[label]=dataset
    check(evidence['baseline']['question_inputs']==evidence['candidate']['question_inputs'],'提问输入不一致')
    check(evidence['candidate']['engine']==engine_hash(ROOT)==raw['cli']['engine']==raw['jurisdiction']['engine'],
          '实测版本和当前引擎不符')
    check(evidence['candidate']['query_hash']==query_hash(ROOT),'词典或设置变化')
    evidence['prior_r4']=prior_pairs()
    check_prior(evidence['prior_r4'])
    file=output/'evidence42.json'
    with file.open('x',encoding='utf8') as f:
        json.dump(evidence,f,ensure_ascii=False,separators=(',',':'))
        f.write('\n')
    print(file, file.stat().st_size,file_hash(file))


def main():
    ap=argparse.ArgumentParser(description='仅用于本地 4.2 的公开开发对照')
    ap.add_argument('--baseline',type=Path)
    ap.add_argument('--output',type=Path)
    ap.add_argument('--summarize',type=Path)
    ap.add_argument('--worker',nargs=2,help=argparse.SUPPRESS)
    args=ap.parse_args()
    if args.worker:
        worker(Path(args.worker[0]).resolve(),args.worker[1])
    elif args.summarize:
        summarize(args.summarize)
    elif args.output and args.baseline:
        capture(args.output.resolve(),args.baseline.resolve())
    else:
        ap.error('需要 --baseline 初版目录 和 --output 新目录，或 --summarize 已实测目录。')


if __name__=='__main__':
    main()
