"""Paired development runs with both orders, scores checked before timing medians.

Reads existing models and baseline code. Uses only disposable synthetic inputs.
The default operation prints results. --save refreshes the local reports.
"""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
from statistics import median
import subprocess
import sys

from .compare42 import BASE, ROOT, HERE, fingerprint, summarize
from vaks.common import atomic_write


def read(cmd):
    return json.loads(subprocess.check_output([sys.executable,'-B',*cmd],cwd=ROOT,text=True,timeout=300))


def emit(name,data):
    body=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    atomic_write(ROOT/'reports'/name,body.encode())


def metrics(result):
    return [{k:v for k,v in r.items() if '_ms' not in k} for r in result['summary']]


def measure(repeat):
    stages=[]
    engines=dict(r3=BASE,current=ROOT)
    expected={k:fingerprint(v) for k,v in engines.items()}
    case_id=sha256((HERE/'cases42.json').read_bytes()).hexdigest()
    for i in range(repeat):
        order=list(engines)
        if i%2:
            order.reverse()
        runs={}
        for name in order:
            result=read(['lab/compare42.py', name])
            assert expected[name]==result['code_sha256'] and result['inputs']==case_id
            result['summary']=[summarize(group) for group in result['cases']]
            runs[name]=result
        ranking=read(['-m','lab.competition42'])
        assert ranking['engine']==expected['current']
        stages.append(dict(order=order,runs=runs,ranking=ranking))

    # Full question records are retained for the first paired run. The timing
    # tables use medians, with individual samples in a separate file.
    def combine(name):
        records=[stage['runs'][name] for stage in stages]
        assert all(metrics(r)==metrics(records[0]) for r in records)
        result=records[0].copy()
        result['stress']=dict(result['stress'])
        for f in ('review_api_ms','sync_ms','reasoning_bytes','all_response_bytes',
                  'largest_response_bytes','packet_bytes_per_read_set'):
            result['stress'][f]=median(r['stress'][f] for r in records)
        return result
    comparison=dict(kind='developer_replay',repeats=repeat,baseline=combine('r3'),candidate=combine('current'),
        note='Same synthetic cases and input hash. Question details from first run. Stress costs are medians. No manual time measurement.')
    result=dict(stages[0]['ranking'])
    result['repeats']=repeat
    result['cold_ms']=median(r['ranking']['cold_ms'] for r in stages)
    for group in ('replay','separate_set'):
        result[group]=dict(result[group])
        for f in result[group]:
            values=[r['ranking'][group][f] for r in stages]
            if f.endswith('_ms'):
                result[group][f]=median(values)
            else:
                assert len(set(values))==1
    trials=[dict(order=s['order'],r3=s['runs']['r3']['stress'],candidate=s['runs']['current']['stress'],
                 cold_ms=s['ranking']['cold_ms'],ranking=s['ranking']['separate_set']) for s in stages]
    assert expected=={k:fingerprint(v) for k,v in engines.items()}
    return comparison,result,trials


if __name__=='__main__':
    p=argparse.ArgumentParser(description='开发材料对照，默认仅打印；写出结果需指定 --save')
    p.add_argument('--repeat',type=int,default=3,choices=range(1,8))
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    compare,rank,timings=measure(args.repeat)
    if args.save:
        emit('comparison.json',compare)
        emit('ranking.json',rank)
        emit('timings.json',timings)
    print(json.dumps(dict(tests=compare['candidate']['summary'],ranking=rank['separate_set'],
        before=compare['baseline']['stress'],after=compare['candidate']['stress']),ensure_ascii=False,indent=2))
