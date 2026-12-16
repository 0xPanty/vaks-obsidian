"""Reproduce the public history panels and the independent current-question probes.

.venv/bin/python -B -m lab.query_report42 --baseline 1bdc65a --baseline 7691777 \
    --baseline 4d6c4b0 --output /path/to/a/new-report.json

Each baseline is a local Git revision or a trusted, exported development root.
Only the engine is switched. All versions run the same public synthetic inputs
from this checkout, in separate Python processes and fresh temporary databases.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PANELS = ('multi37','competition16','replay24')


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',',':')).encode()).hexdigest()


def trial(s, label, q, target, source):
    started = perf_counter()
    packet = s.call('trace', question=q, method='lexical', limit=40)
    elapsed = round((perf_counter()-started)*1000, 3)
    if (packet['omitted'] or packet['reranked'] or packet['usable_now'] or
            packet['fact_authority'] or packet['applicability_checked'] or
            any('historical' in r or 'statement' in r or r['usable_now'] for r in packet['items'])):
        raise AssertionError('Unexpected navigation contract')
    ids = [r['id'] for r in packet['items']]
    position = ids.index(target)+1 if target in ids else None
    # The three development panels contain no duplicate subject/topic pair.
    # Compare stable labels instead of the randomly generated record IDs.
    pool = sorted((r['subject'],r['topic']) for r in packet['items'])
    if len(set(pool))!=len(pool):
        raise AssertionError('A repeated title needs an explicit version label')
    cited = False
    if position==1:
        opened = s.call('trace',target=target)
        cited = (not opened['usable_now'] and not opened['fact_authority'] and
                 opened['items'][0]['historical']['evidence'][0]['text']==source)
    return dict(question=q, target=label, position=position, first_and_cited=cited,
                pool=pool, lookup_ms=elapsed)


def multi(records, questions):
    from lab.scenario42 import sandbox
    with sandbox() as s:
        texts = [d['subject']+'规定，'+d['statement'] for d in records]
        for i, text in enumerate(texts):
            s.put('case'+str(i), text)
        s.sync()
        ids = [s.approve('case'+str(i), **d) for i,d in enumerate(records)]
        return [trial(s, records[i]['topic'], q, ids[i], texts[i]) for q,i in questions]


def ranked(rows):
    return dict(count=len(rows), first=sum(r['position']==1 for r in rows),
                first_and_cited=sum(r['first_and_cited'] for r in rows),
                top3=sum(0<(r['position'] or 0)<=3 for r in rows),
                in_pool=sum(bool(r['position']) for r in rows),
                median_lookup_ms=round(median(r['lookup_ms'] for r in rows),3), rows=rows)


def answers(rows, supports_pointer):
    def counts(group):
        return dict(count=len(group), active_before=sum(r['active'] for r in group),
                    current_shown=sum(r['direct'] for r in group),
                    current_cited=sum(r['cited'] for r in group),
                    read_only_hint=sum(r['pointer'] for r in group) if supports_pointer else None,
                    target_hint=sum(r['target'] for r in group) if supports_pointer else None,
                    any_access=sum(r['cited'] or r['target'] for r in group),
                    authority=sum(r['authority'] for r in group))
    kinds = sorted({r['kind'] for r in rows})
    rejected = [r for r in rows if r['kind'] in ('future','role_change','action_change','number_change')]
    return dict(by_kind={k: counts([r for r in rows if r['kind']==k]) for k in kinds},
                changed_or_future=counts(rejected), rows=rows)


def replay_answers(s, label, q, target, source):
    """Also track lost convenience on the older, positive-only 24 queries."""
    row = s.call('trace',target=target)['items'][0]
    reply = s.ask(q, **{k:row[k] for k in ('subject','topic','scope')})
    k = reply['knowledge']
    nav = reply.get('history_lookup',{})
    refs = [h for h in reply['hits'] if h['origin']=='reviewed_evidence']
    return dict(kind='published_positive', question=q, active=s.card(target)['valid'],
                direct='statement' in k or bool(refs),
                cited=(k.get('id')==target and k.get('statement')==row['historical']['statement']
                       and len(refs)==1 and refs[0]['text']==source
                       and refs[0]['ref'] in k.get('citations',{}).values()),
                pointer=bool(nav), target=any(r['id']==target for r in nav.get('items',[])),
                authority=bool(k.get('fact_authority') or k.get('applicability_checked')
                               or reply['diagnosis']['authorizes_use'] or nav.get('usable_now')),
                diagnosis=reply['diagnosis']['code'])


def measure(engine):
    sys.path[:0] = [str(engine),str(ROOT)]
    from lab import competition42
    from tests.test_history_rank42 import panel
    from tests.test_query_boundary42 import CASES, probes
    from vaks import session
    if Path(session.__file__).resolve().parents[1] != engine.resolve():
        raise RuntimeError('Wrong engine selected')
    supports = hasattr(session.Session,'_history_pointer')
    records, questions = panel()
    with patch.object(competition42,'trial',trial):
        ranks = [multi(records,questions), competition42.real_competition(), competition42.replay()]
    with patch.object(competition42,'trial',replay_answers):
        published = competition42.replay()
    if list(map(len,ranks)) != [37,16,24]:
        raise AssertionError('Public history inputs changed')
    paths = (ROOT/'lab'/'competition42.json', ROOT/'lab'/'cases42.json')
    inputs = dict(boundary=digest(CASES), panel=digest([records,questions]),
                  published=[sha256(p.read_bytes()).hexdigest() for p in paths])
    sources = {p.name:sha256(p.read_bytes()).hexdigest() for p in (engine/'vaks').iterdir()
               if p.is_file()}
    sources['settings.json'] = sha256((engine/'settings.json').read_bytes()).hexdigest()
    return dict(engine_sha256=digest(sources), input_sha256=inputs,
                history_lookup='available' if supports else 'unsupported',
                history={name:ranked(rows) for name,rows in zip(PANELS,ranks,strict=True)},
                boundary=answers(list(probes()),supports),
                without_preload=answers(list(probes(preload=False)),supports),
                published_positive=answers(published,supports))


def snapshot(ref, destination):
    """Export only local runtime sources and the two static lexical resources."""
    folder = destination/'vaks'
    folder.mkdir()
    def keep(p):
        return p.suffix=='.py' or p.name in ('jieba-pos.json','jieba-nominal.zlib')
    if (Path(ref)/'vaks').is_dir():
        (destination/'settings.json').write_bytes((Path(ref)/'settings.json').read_bytes())
        for p in (Path(ref)/'vaks').iterdir():
            if keep(p) and p.is_file() and not p.is_symlink():
                (folder/p.name).write_bytes(p.read_bytes())
        return 'working_tree' if Path(ref).resolve()==ROOT else 'export:'+Path(ref).name
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT)
    rev = git('rev-parse','--verify','--end-of-options',ref+'^{commit}').decode().strip()
    (destination/'settings.json').write_bytes(git('show',rev+':settings.json'))
    data = git('archive','--format=tar',rev,'--','vaks')
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for entry in archive:
            p = Path(entry.name)
            if entry.isfile() and p.parent==Path('vaks') and keep(p):
                (folder/p.name).write_bytes(archive.extractfile(entry).read())
    return rev


def run(ref):
    with TemporaryDirectory(prefix='vaks-question-engine-') as temp:
        revision = snapshot(ref,Path(temp))
        output = subprocess.check_output([sys.executable,'-I','-B',str(Path(__file__).resolve()),
                                          '--worker',temp], cwd=temp, text=True)
        return dict(revision=revision, **json.loads(output))


def compare(before, current):
    if before['input_sha256'] != current['input_sha256']:
        raise RuntimeError('Different inputs across runs')
    result = {}
    for key in (*PANELS, 'boundary','without_preload','published_positive'):
        def rows(version):
            return (version['history'] if key in PANELS else version)[key]['rows']
        delta = (dict(improved=[],worse=[],pool_changed=[]) if key in PANELS else
                 dict(added_direct=[],lost_direct=[],gained_access=[],lost_access=[]))
        for i,(a,b) in enumerate(zip(rows(before),rows(current),strict=True),1):
            if a['question']!=b['question']:
                raise RuntimeError('Different questions across runs')
            if key in PANELS:
                if a['pool']!=b['pool']:
                    delta['pool_changed'].append(i)
                old, new = a['position'] or 999, b['position'] or 999
                if old!=new:
                    delta['improved' if new<old else 'worse'].append(i)
            else:
                if a['direct']!=b['direct']:
                    delta['added_direct' if b['direct'] else 'lost_direct'].append(i)
                if (a['cited'] or a['target'])!=(b['cited'] or b['target']):
                    delta['gained_access' if b['cited'] or b['target'] else 'lost_access'].append(i)
        result[key] = delta
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='append', help='Local commit, tag or exported engine. Repeatable.')
    parser.add_argument('--output', type=Path, help='New JSON file. Defaults to stdout.')
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(measure(args.worker),ensure_ascii=False))
        return
    if args.output and args.output.exists():
        parser.error('报告已存在，请指定新文件。')
    baselines = args.baseline or ['7691777']
    old = {ref:run(ref) for ref in baselines}
    current = run(str(ROOT))
    report = dict(
        protocol=[
            '仅使用公开开发虚构材料。逐版隔离进程和临时库。每轮模拟日期为 2026-12-29。',
            '历史查询只传问句，词法排序，最多 40 条。首条单独按编号重开核对原句。记录的毫秒数仅含列表查询。',
            '问答预填旧主体、事项、范围。只读编号与直接展示分别计数。缺少 history_lookup 的版本以空值标明不支持。',
            '58 问中第一组预载 2027-01-04 才生效的通知。另跑同题未预载对照，避免将提前停用误认为理解了问题。',
            '旧 24 问只评正例便利性。差异序号从 1 起算，错配时不再显示旧判断是预期改进。',
        ], current=current, baseline=old,
        differences={ref:compare(value,current) for ref,value in old.items()})
    text = json.dumps(report, ensure_ascii=False, indent=2)+'\n'
    if args.output:
        with args.output.open('x', encoding='utf8') as output:
            output.write(text)
        print(args.output)
    else:
        print(text,end='')


if __name__=='__main__':
    main()
