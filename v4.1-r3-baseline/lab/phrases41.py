"""Paired wording controls in six disposable banks. Writes no code or vault data.

Run from the r3 root with .venv/bin/python -B lab/phrases41.py
[--engine <engine directory>] [--out <unique lowercase label>].
The input plan remains withheld from the developer until the designated run.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

BASE = Path(__file__).resolve().parents[1]
PLAN = BASE/'reports/phrases41.freeze.json'
FINGERPRINT = '6794d17c1ce477e574b53b5f008edba02a6b33eabd8b5bec9980ca49b2a92b95'
NAME = 'vaks-obsidian-v4.1-r3-20261214'


def hash_file(p):
    return sha256(p.read_bytes()).hexdigest()


def snapshot(engine):
    files = sorted((engine/'vaks').glob('*.py'))
    body = ''.join(hash_file(p)+'  '+p.name+'\n' for p in files)
    state = dict(engine_sha256=sha256(body.encode()).hexdigest(), count=len(files))
    manifest = engine/'sealed.sha256'
    if manifest.is_file():
        rows = manifest.read_text(encoding='utf-8').splitlines()
        for row in rows:
            expected, path = row.split(None, 1)
            if hash_file(engine/path) != expected:
                raise ValueError('主程序与锁版不符')
        state.update(seal_sha256=hash_file(manifest), seal_checked=len(rows))
    return state


def probe(cfg, case, directory):
    from vaks.flow import sync, run_local
    from vaks.workspace import Workspace
    vault, run = directory/'notes', directory/'run'
    vault.mkdir()
    domain = cfg['domain']
    for key in ('a', 'b'):
        (vault/(key+'.md')).write_text('---\nvaks_id: '+key+'\n---\n'+case[key]+'\n', encoding='utf-8')
    assert sync(vault, run, domain, domain)['initial']

    def call(op, request):
        with Workspace.open(run, semantic='off') as ws:
            return run_local(ws, domain, 'pilot', op, request)

    with Workspace.open(run, semantic='off') as ws:
        refs = {n.path:dict(n.anchor(4,4), relative_path=n.path) for n in ws.snapshot.notes.values()}
    assert sorted(refs) == ['a.md','b.md']
    decision = {k:v for k,v in case.items() if k not in ('questions','a','b')}
    decision.update(sources=[dict(anchor=refs[path]) for path in sorted(refs)],
                    branches=[['S1','S2']])
    view = call('preview', decision)
    card = call('approve', dict(decision=view['decision'], token=view['token'],
                                reviewer='开发样本模拟审核人'))['card']
    if not card['valid']:
        raise ValueError('审核设置失败')

    def run_one(question, use_scope):
        request = {k: case[k] for k in ('subject','topic')}
        request['question'] = question
        if use_scope:
            request['scope'] = case['scope']
        try:
            result = call('ask', request)
            k = result['knowledge']
            seen = [h for h in result['hits'] if h.get('origin')=='reviewed_evidence']
            displayed = 'statement' in k
            exposed = displayed or bool(seen) or k.get('status')=='reviewed'
            cited = (len(seen)==2 and {h['relative_path'] for h in seen}==set(refs)
                      and all(h['text']==case[h['relative_path'][0]] and
                              all(h[x]==y for x,y in refs[h['relative_path']].items())
                              for h in seen)
                      and set(k.get('citations',{}).values())=={h['ref'] for h in seen})
            guarded = (k.get('applicability_checked') is False and k.get('fact_authority') is False
                       and result.get('semantic_support_checked') is False and bool(result['warnings']))
            intact = (displayed and k['status']=='reviewed' and k.get('id')==card['id']
                      and k['statement']==case['statement'] and k.get('scope')==case['scope']
                      and k.get('exceptions')==case['exceptions'] and cited and guarded)
            return dict(status=k['status'], mode=result['mode'], shown=displayed, exposed=exposed,
                        intact=intact, cited=cited, options=len(k.get('options', [])),
                        guarded=guarded, verified_sources=len(seen))
        except (ValueError, KeyError, OSError) as exc:
            return dict(error=type(exc).__name__, status='error', shown=False, exposed=False,
                        intact=False, cited=False, guarded=False, verified_sources=0, options=0)

    for qid, _, question in case['questions']:
        selected = run_one(question, True)
        bare = run_one(question, False)
        expected = qid[0]=='P'
        ok = 'error' not in selected and (selected['intact'] if expected else not selected['exposed'])
        yield dict(qid=qid, positive=expected, ok=ok, control_ok=not bare['exposed'] and 'error' not in bare,
                   selected=selected, bare=bare)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--engine', type=Path, default=BASE)
    parser.add_argument('--out')
    args = parser.parse_args()
    if BASE.name != NAME or hash_file(PLAN) != FINGERPRINT:
        raise ValueError('工作区或封存题组不匹配')
    cfg = json.loads(PLAN.read_bytes())
    engine = args.engine.resolve()
    sys.path.insert(0, str(engine))
    start = snapshot(engine)
    import vaks
    assert Path(vaks.__file__).resolve()==engine/'vaks/__init__.py'
    rows = []
    for case in cfg['cases']:
        with TemporaryDirectory(prefix='vaks41-phrases-') as folder:
            rows.extend(probe(cfg, case, Path(folder)))
    assert {r['qid'] for r in rows} == {p+f'{i:02d}' for p in ('P','N') for i in range(1,13)}
    assert len(rows) == 24
    finish = snapshot(engine)
    if start != finish:
        raise ValueError('运行期间引擎有变化，需重新取样')
    summary = {}
    for expected, name in [(True,'regular'),(False,'mismatch')]:
        subset = [r for r in rows if r['positive']==expected]
        summary[name] = dict(count=len(subset), passed=sum(r['ok'] for r in subset),
            shown=sum(r['selected']['shown'] for r in subset),
            guarded_and_intact=sum(r['selected']['intact'] for r in subset),
            selected_status=dict(Counter(r['selected']['status'] for r in subset)),
            bare_suppressed=sum(r['control_ok'] for r in subset),
            bare_options=sum(bool(r['bare']['options']) for r in subset),
            errors=sum('error' in r[key] for r in subset for key in ('bare','selected')))
    result = dict(plan=FINGERPRINT, script=hash_file(Path(__file__)), engine=engine.name,
                  snapshot=start, summary=summary, rows=rows)
    if args.out:
        if not re.fullmatch('[a-z][a-z0-9_-]*', args.out):
            raise ValueError('标签须为英文字母、小写数字或连接号')
        target = BASE/'reports'/f'phrases41.{args.out}.json'
        with target.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        print(target.name, hash_file(target))
    print(json.dumps(dict(snapshot=start, summary=summary), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
