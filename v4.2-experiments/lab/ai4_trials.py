"""Replay instructions: python -m lab.ai4_trials --out <new local directory>.

Run as four stages or use the default order. No stage sends anything. Each
writes new files only. Development gold is imported by the scoring stage.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

from lab.ai4_chains import CASES
from lab.ai4_diagnostic import diagnostic,freeze
from lab.ai4_plan import PLAN,DIGEST
from lab.ai4_routes import route
from vaks.common import canonical
from vaks.learning import require


def read(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def records():
    return [(c,related) for c in CASES for related in (True,False)]


def write(path,rows):
    with path.open('x',encoding='utf-8') as stream:
        for row in rows:
            print(canonical(row),file=stream,flush=True)


def hexdigest(path):
    return sha256(path.read_bytes()).hexdigest()


def seal(where):
    # No final prompt or gold is loaded. The reader only sees the originals
    # available at C or E, and the non-final inspection prompt.
    write(where/'sealed.jsonl',(freeze(c,b) for c,b in records()))
    manifest=dict(plan=DIGEST,rows=len(records()),sealed=hexdigest(where/'sealed.jsonl'))
    write(where/'seal.jsonl',[manifest])


def question(c):
    from lab.ai4_questions import question as get
    return get(c)


def priors(where):
    manifest=read(where/'seal.jsonl')[0]
    require(manifest['plan']==DIGEST and manifest['sealed']==hexdigest(where/'sealed.jsonl'),
            '预备材料封存摘要不符。')
    result=read(where/'sealed.jsonl')
    require(len(result)==len(records())==24,'预备观点缺失。')
    return result


def diagnose(where):
    frozen=priors(where)
    blank=[]
    write(where/'B.jsonl',(diagnostic(c,b,row,question(c),blank)
                            for (c,b),row in zip(records(),frozen)))
    # Synthetic material only. Do not export local histories or credentials.
    write(where/'reader-blank.jsonl',blank)


def six(where):
    require(len(read(where/'B.jsonl'))==24,'尚未完成同原文试验。')
    paths=PLAN['comparison']['paths']
    def run():
        for i,(c,b) in enumerate(records()):
            # Rotate path order across fork pairs. Same counts per position.
            for p in paths[i%len(paths):]+paths[:i%len(paths)]:
                yield route(c,b,p,question)
    write(where/'C.jsonl',run())


def score(where):
    from lab.ai4_score import summarise
    s=summarise(priors(where),read(where/'B.jsonl'),read(where/'C.jsonl'),CASES)
    with (where/'summary.json').open('x',encoding='utf-8') as stream:
        print(json.dumps(s,ensure_ascii=False,sort_keys=True,indent=2),file=stream)


def main():
    ap=ArgumentParser(description='只在临时虚构原件上跑本地回调。')
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--stage',choices=('seal','diagnose','six','score','all'),default='all')
    args=ap.parse_args()
    work=args.out
    work.mkdir(parents=True,exist_ok=args.stage not in ('all','seal'))
    for program in (seal,diagnose,six,score):
        if args.stage in (program.__name__,'all'):
            print('starting',program.__name__,file=sys.stderr,flush=True)
            program(work)
            print('done',program.__name__,file=sys.stderr,flush=True)


if __name__=='__main__':
    main()
