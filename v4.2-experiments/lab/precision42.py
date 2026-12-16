"""Paired R1/R2 development replay, using one harness and disposable indexes.

Run python -B -m lab.precision42 --baseline /path/to/R1 --output /path/to/new.json.
Use --repeat 1 for a smoke run. Each trial runs one engine per fresh process.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
INPUT=HERE/'cases42.json'
STRESS=('pressure20','pressure100','restriction100')


def _hash(paths):
    return sha256(''.join(p.name+sha256(p.read_bytes()).hexdigest()
                          for p in sorted(paths)).encode()).hexdigest()


def _fingerprint(root):
    def git(*args):
        return subprocess.check_output(['git','--no-optional-locks',*args],cwd=root,text=True).strip()
    if Path(git('rev-parse','--show-toplevel')).resolve()!=root or not (root/'vaks/flow.py').is_file():
        raise ValueError('须提供包含 vaks 的开发 Git 根目录')
    files=list((root/'vaks').glob('*.py'))
    assets=[root/'vaks'/name for name in ('jieba-pos.json','jieba-nominal.zlib')]
    return dict(engine=root.name,commit=git('rev-parse','HEAD'),
                code_sha256=_hash(files),assets_sha256=_hash(assets),
                product_dirty=bool(git('status','--short','--','vaks')))


def _inputs():
    scripts=('precision42.py','compare42.py','century42.py','scenario42.py')
    return dict(cases_sha256=sha256(INPUT.read_bytes()).hexdigest(),
                harness_sha256=_hash([HERE/name for name in scripts]))


def _worker(root):
    # -I removes the caller's working directory, user site and PYTHONPATH.
    # VAKS comes solely from the named tree. The workload always comes from HERE.
    sys.path[:0]=[str(root),str(HERE)]
    import compare42 as c
    import century42 as y
    import scenario42 as scenario
    import vaks.flow
    if any(Path(m.__file__).resolve().parent!=HERE for m in (c,y,scenario)):
        raise RuntimeError('开发脚本导入位置不一致')
    if Path(vaks.flow.__file__).resolve().parents[1]!=root:
        raise RuntimeError('导入的 VAKS 与指定目录不符')
    c.sandbox,c.as_day,c.REVIEWER=scenario.sandbox,scenario.as_day,scenario.REVIEWER
    inputs=_inputs()
    groups=json.loads(INPUT.read_bytes())
    if len(groups)!=2 or any(len(g)!=4 or any(sum(len(c[t]) for c in g)!=12
                                              for t in ('positive','negative')) for g in groups):
        raise ValueError('开发问法已变化，不能继续按原口径计分')
    cases,bt=c.timed(lambda: [c.batch(g,True) for g in groups])
    summaries=[]
    for group in cases:
        summary=c.summarize(group)
        # An earlier unresolved hold is not a successful stop on a new notice.
        summary.update(manual_decisions=sum(not r['retained'] for r in group),
                       manual_restorations=sum(not r['retained'] and r['live_before_notice'] for r in group),
                       recheck_refusals=sum(r['recheck_error'] is not None for r in group),
                       unresolved=sum(not r['live_before_notice'] for r in group),
                       notices_testable=sum(r['live_before_notice'] for r in group),
                       missed_stops=sum(r['live_before_notice'] and not r['held_after_notice'] for r in group))
        summaries.append(summary)
    result=dict(inputs=inputs,cases=cases,summary=summaries,batch_ms=round(bt,3))
    for key,count,at in zip(STRESS,(20,100,100),(None,None,50),strict=True):
        value,ms=c.timed(c.pressure,True,edits=count,restriction_at=at)
        result[key]=dict(value,workload_ms=round(ms,3))
        inputs[key+'_sha256']=value['inputs_sha256']
    calendar,ms=c.timed(y.years,True)
    result['calendar']=dict(calendar,workload_ms=round(ms,3))
    modules=[m for n,m in sys.modules.items() if n=='vaks' or n.startswith('vaks.')]
    if any(not Path(m.__file__).resolve().is_relative_to(root/'vaks') for m in modules):
        raise RuntimeError('同一进程出现不同版本的 VAKS')
    result['code_sha256']=c.fingerprint(root)
    return result


def _numbers(samples):
    return {k:median(s[k] for s in samples) for k in samples[0]
            if all(type(s.get(k)) in (int,float) for s in samples)}


def _medians(trials,engine):
    rows=[t['runs'][engine] for t in trials]
    summary=[_numbers([r['summary'][i] for r in rows]) for i in range(2)]
    return dict(_numbers(rows),summary=summary,
                **{k:_numbers([r[k] for r in rows]) for k in (*STRESS,'calendar')})


def _alerts(result):
    """Flag each occurrence, including problems that a median could hide."""
    alerts=[]
    for i,g in enumerate(result['summary'],1):
        if g['unresolved'] or g['recheck_refusals']:
            alerts.append(f'batch{i}:inspect_benign_recheck')
        if (g['changed_visible'] or g['assigned_authority'] or g['missed_stops']
                or g['exposure_after_notice'] or g['current_visible']!=g['expected_record_shown']):
            alerts.append(f'batch{i}:inspect_answers')
    cal=result['calendar']
    if any(cal[k] for k in ('stale_statements','stale_support','stale_evidence','unsupported_before','unresolved')):
        alerts.append('calendar:inspect_details')
    for k in STRESS:
        r=result[k]
        if r['review_errors'] or r['versions']!=r['edits'] or r['automatic_resumptions']:
            alerts.append(k+':inspect_queue')
        if k=='restriction100':
            if r['restriction_breached'] or not r['question_samples'][0]['matched']:
                alerts.append(k+':inspect_restriction')
            if r['offered_irrelevant']:
                alerts.append(k+':irrelevant_offered')
        elif r['unresolved']:
            alerts.append(k+':unresolved')
    return alerts


def run(baseline,repeat=3):
    if repeat<1:
        raise ValueError('至少运行一轮')
    baseline=Path(baseline).expanduser().resolve(strict=True)
    if baseline==ROOT:
        raise ValueError('初版和当前版不能指向同一目录')
    roots=dict(baseline=baseline,candidate=ROOT)
    engines={k:_fingerprint(v) for k,v in roots.items()}
    inputs=_inputs()
    trials=[]
    alerts=[]
    drift=[]
    expected=None
    for i in range(repeat):
        order=list(roots)
        if i%2:
            order.reverse()
        runs={}
        for label in order:
            root=roots[label]
            start=_fingerprint(root)
            command=[sys.executable,'-B','-I',str(HERE/'precision42.py'),'--worker',str(root)]
            clock=time.perf_counter()
            raw=subprocess.check_output(command,cwd=root,text=True)
            elapsed=(time.perf_counter()-clock)*1000
            result=json.loads(raw)
            result['process_ms']=round(elapsed,3)
            end=_fingerprint(root)
            if (start!=engines[label] or start!=end or result['code_sha256']!=start['code_sha256']
                    or _inputs()!=inputs):
                drift.append(dict(trial=i+1,engine=label,start=start,end=end))
            if expected is None:
                expected=result['inputs']
            elif result['inputs']!=expected:
                raise ValueError('两版或两轮的虚构材料不一致')
            runs[label]=result
            for signal in _alerts(result):
                alerts.append(dict(trial=i+1,engine=label,signal=signal))
        trials.append(dict(trial=i+1,order=order,runs=runs))
    return dict(kind='precision42_development',repeats=repeat,python=sys.version.split()[0],
                engines=engines,inputs=trials[0]['runs']['baseline']['inputs'],
                semantic='off',reviewer_minutes=None,
                method=[
                    '每组各有12个常规问法、12个条件变化问法、4对变化材料。跨轮复跑不增加题量。',
                    '每场30项判断。第50版加入限制，第51版只删除限制文字，混合场景全程无人签署。',
                    'stopped_at_restriction 只计前一版本仍有效、此次刚暂停的判断。此前已停的另列，不能衡量拦截能力。',
                    'input_clauses 数全部正文分句。presented_before_clauses 与 presented_after_clauses 数复核台差异片段。',
                    'screening_comparisons 数同步筛查结果。comparisons 数复核台关系行，manual_comparisons 只数仍待核对的关系行。',
                    'manual_decisions 数送交复核的判断。restored_after_simulated_review 只数由暂停转为有效的判断。',
                    '未恢复的无关暂停不计入后续拦截成功或漏停。等待从首次暂停计至最后同步当日，不重复计当天。',
                    'review_api_ms 包含读取队列及模拟签署。存储为关闭连接后临时目录文件字节数。'],
                timing_valid=not drift,drift=drift,alerts=alerts,trials=trials,
                medians={k:_medians(trials,k) for k in roots} if not drift else None)


def main():
    if len(sys.argv)==3 and sys.argv[1]=='--worker':
        print(json.dumps(_worker(Path(sys.argv[2]).resolve()),ensure_ascii=False))
        return
    parser=argparse.ArgumentParser(description='两版隔离的虚构开发对照')
    parser.add_argument('--baseline',type=Path,required=True)
    parser.add_argument('--repeat',type=int,default=3)
    parser.add_argument('--output',type=Path,required=True,help='新建 JSON 结果文件')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('输出文件已存在，请另选新文件名以保留旧结果')
    result=run(args.baseline,args.repeat)
    with args.output.open('x',encoding='utf-8') as target:
        json.dump(result,target,ensure_ascii=False,indent=2)
        target.write('\n')
    print(json.dumps(dict(output=str(args.output),repeats=result['repeats'],
                          timing_valid=result['timing_valid'],alerts=result['alerts']),ensure_ascii=False))
    if not result['timing_valid']:
        raise SystemExit('检测到运行中代码变化，已保留逐轮结果，不合并耗时。')


if __name__=='__main__':
    main()
