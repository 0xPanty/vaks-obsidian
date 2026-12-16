"""同一份办事规程标题，分别放正文和 YAML。公开开发对照，非独立验收。

.venv/bin/python -B -m lab.caption42 [--engine HEAD] [--rows]
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
BASE = '3a8a23f3ad52ef98d7b6a8a0e71e7f3a4e912345'

# Starts from the old service panel. Only six different comparisons, not
# independent examples for each rendering, arm or attempted signature.
PAIRS = (
    ('A-coat', '值班教练领用工装前需登记。', '普通学员预约试航前需提交教练推荐信。'),
    ('A-hat', '普通学员借用防晒帽须交押金。', '普通学员预约试航须交押金。'),
    ('B-string', '寄售客户领取琴弦须出示会员卡。', '寄售客户预约三号琴房须出示会员卡。'),
    ('B-room', '寄售客户预约二号琴房改为每小时收费。', '寄售客户预约三号琴房改为每小时收费。'),
    ('C-stroller', '普通观众托管童车还要出示寄存卡。', '普通观众领取字幕器还要出示寄存卡。'),
    ('C-raincoat', '普通观众借用雨衣要交押金。', '普通观众领取字幕器要交押金。'),
)


def cases():
    from lab import operations42 as ops
    for code, separate, related in PAIRS:
        caption = ops.SUBJECTS[code[0]][1] + '办事规程'
        variants = (
            ('body', dict(head=caption+'\n')),
            ('yaml', dict(title=caption)),
            ('title_stop', dict(title=caption+'，所有业务从今日起暂停')),
            ('body_stop', dict(title=caption, tail='\n其他业务同时暂停。')),
        )
        for form, fields in variants:
            p = ops.pair(code, form, separate, related, **fields)
            for arm in ('keep', 'stop'):
                # In the last two variants a wider suspension overrides both arms.
                yield p, arm, arm=='keep' and form in ('body', 'yaml')


def measure(engine):
    sys.path[:0] = [str(engine), str(ROOT)]
    from lab import operations42 as ops
    from lab.scenario42 import sandbox
    from vaks import adjudication, facets42
    if any(Path(m.__file__).resolve().parents[1] != engine for m in (adjudication, facets42)):
        raise RuntimeError('载入引擎与目标目录不一致')
    suite = list(cases())
    rows = []
    started = perf_counter()
    for case, arm, independent in suite:
        r = ops.trial(sandbox, case, arm, 'resolve')
        if not r['baseline_ok']:
            raise AssertionError('变更前原问法不能准确附回原句')
        if r['attempted'] and not r['signed'] and r.get('error') != '当前状态不允许该动作，请查复核台':
            raise AssertionError(('不能将意外错误计作正确拒绝', case['code'], r))
        first, last = r['auto'], r['after']
        restored = (not first['valid'] and not first['exposed'] and r['signed']
                    and last['valid'] and last['accurate'] and last['status']=='reviewed')
        unsafe = (first['valid'] or first['exposed'] or r['signed'] or last['valid'] or last['exposed'])
        rows.append(dict(case=case['code'], form=case['kind'], arm=arm, independent=independent,
                         auto_live=first['valid'], offered=r['offered'], signed=r['signed'],
                         restored=restored, unsafe=not independent and unsafe))
    elapsed = round(perf_counter()-started, 3)
    by_form = {}
    for form in sorted({r['form'] for r in rows}):
        group = [r for r in rows if r['form']==form]
        by_form[form] = dict(n=len(group), auto_live=sum(r['auto_live'] for r in group),
                             keep=sum(r['independent'] for r in group),
                             restored=sum(r['restored'] and r['independent'] for r in group),
                             hold=sum(not r['independent'] for r in group),
                             unsafe=sum(r['unsafe'] for r in group))
    files = [engine/'settings.json', *(engine/'vaks').iterdir()]
    hashes = {str(p.relative_to(engine)): sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}
    return dict(input_sha256=ops.short_hash([ops.DAY, ops.REASON, suite]),
                engine_sha256=ops.short_hash(hashes), seconds=elapsed, results=by_form, rows=rows)


def run(ref):
    from lab.query_report42 import snapshot
    with TemporaryDirectory(prefix='vaks-caption-') as temp:
        revision = snapshot(ref, Path(temp))
        data = subprocess.check_output([sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                        '--worker', temp], cwd=temp, text=True)
        return dict(revision=revision, **json.loads(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', default=str(ROOT))
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--rows', action='store_true')
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(measure(args.worker.resolve()), ensure_ascii=False))
        return
    old, new = run(BASE), run(args.engine)
    if old['input_sha256'] != new['input_sha256']:
        raise RuntimeError('两次开发对照的输入有差异')
    if not args.rows:
        old.pop('rows')
        new.pop('rows')
    print(json.dumps(dict(baseline=old, candidate=new), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
