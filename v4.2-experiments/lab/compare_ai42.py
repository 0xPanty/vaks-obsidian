"""Run the frozen engine and current checkout against the same fictional inputs."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

BASE='3a8a23f'
ROOT=Path(__file__).resolve().parents[1]


def worker(engine):
    sys.path[:0]=[str(engine),str(ROOT)]
    from lab import routine42 as routine
    from lab.scenario42 import sandbox
    from tests.test_causal42 import BRIDGES, exercise
    from vaks import flow
    from vaks.version42 import RELEASE
    if Path(flow.__file__).resolve().parents[1]!=engine:
        raise RuntimeError('引擎目录不一致')
    routine.verify()
    errors=[]
    good=[]
    for k,body in enumerate(BRIDGES,1):
        for inline in (True,False):
            row,out=exercise(body,inline=inline)
            errors.append(dict(rule=k,inline=inline,valid=out['valid'],exposed=out['exposed'],
                               offered='irrelevant' in row['next_actions']))
    links=[]
    for name,meta in [('告示甲',dict(aliases='[告示甲]')),('告示乙',dict(alias='告示乙')),
                      ('MR71',dict(source_id='MR71'))]:
        _,res=exercise('普通学员试航预约按[['+name+']]决定。',extra='办理细节见[[memo]]。',meta=meta)
        links.append(res['exposed'])
    for text in ('本社教练昨日领取工装。','教练登记后领取钥匙。','试航预约的柜台在东侧。',
                 '本社当天的天气观测记录。','新制服的图案见[[memo]]。'):
        good.append(exercise(text)[1]['accurate'])
    everyday=Counter()
    for key,group,_,expected,sample in routine.trials():
        if expected=='unknown':
            continue
        state,signed=routine.probe(group,expected,sample,'irrelevant')
        everyday[expected+'_auto']+=int(state['added']['valid'])
        everyday[expected+'_n']+=1
        if signed:
            everyday[expected+'_signed']+=int(signed['signed'])
            everyday[expected+'_with_source']+=int(signed['after']['cited'])
            if expected=='hold' and (signed['after']['valid'] or signed['after']['displayed']):
                everyday['unsafe_after']+=1
    return dict(release=RELEASE,bridges=errors,displayed=sum(e['exposed'] for e in errors),
                indirect_displayed=sum(links),indirect=links,ordinary_usable=sum(good),ordinary=good,
                routine=dict(everyday))


def run(ref):
    from lab.query_report42 import snapshot
    with TemporaryDirectory(prefix='vaks-ai1-compare-') as temp:
        revision=snapshot(ref,Path(temp))
        out=subprocess.check_output([sys.executable,'-I','-B',str(Path(__file__).resolve()),
                                     '--worker',temp],cwd=temp,text=True)
        return dict(revision=revision,**json.loads(out))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    p.add_argument('--engine',default=str(ROOT))
    a=p.parse_args()
    if a.worker:
        print(json.dumps(worker(a.worker.resolve())))
    else:
        print(json.dumps(dict(baseline=run(BASE),candidate=run(a.engine)),indent=2))
