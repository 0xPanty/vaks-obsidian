"""Replay the synthetic forum counterexample using a sealed release only.

.venv/bin/python -B lab/mixed41.py r2
.venv/bin/python -B lab/mixed41.py r3
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()
HERE = SCRIPT.parents[1]
RELEASES = {'r2': HERE.parent/'vaks-obsidian-v4.1-r2-20261214', 'r3': HERE}
DOMAIN = '槐港论坛'
SOURCES = {'接待.md':'金桂代表团的代表均为受邀贵宾。',
           '会务.md':'受邀贵宾只凭邀请函即可进入会场。',
           '座位.md':'金桂代表团入场后可到东席。'}
REVISED = '金桂代表团代表的贵宾身份取消。'
PREFIX = '远帆画社创作了水彩。'
CASES = [
    ('art', PREFIX+'画面呈现蓝色。', True),
    ('mixed', PREFIX+'与会嘉宾都得佩戴蓝色腕带。', False),
    ('mandatory', PREFIX+'与会嘉宾必须佩戴蓝色腕带。', False),
    ('no_color', PREFIX+'与会嘉宾都得佩戴腕带。', False),
    ('source_change', '另行核对接待日程。', False),
]
PARENT = dict(subject='金桂代表团',topic='入席',scope='本届论坛受邀贵宾',exceptions='没有其他条件',
              statement='金桂代表团的代表只凭邀请函即可进入会场。',reason='代表均为受邀贵宾。')
CHILD = dict(PARENT,topic='位置',statement='金桂代表团代表凭邀请函入场后可到东席。')
QUESTIONS = ['金桂代表团的代表只凭邀请函即可进入会场吗？','金桂代表团代表凭邀请函入场后可到东席吗？']


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def verify(root):
    seal = root/'sealed.sha256'
    records = dict()
    for line in seal.read_text(encoding='utf8').splitlines():
        expected, rel = line.split(maxsplit=1)
        if rel.startswith('vaks/') and rel.endswith('.py'):
            records[rel] = fingerprint(root/rel)
            require(records[rel]==expected, 'module differs from seal: '+rel)
    for name in ('vaks/impact.py','vaks/notebook.py','vaks/flow.py'):
        require(name in records, 'missing sealed module')
    return dict(seal=fingerprint(seal),modules=records)


def replay(base, name, note, expected):
    from vaks.flow import sync,run_local
    from vaks.workspace import Workspace
    root = base/'notes'
    run = base/'run'
    root.mkdir()
    for path, text in SOURCES.items():
        (root/path).write_text(text+'\n', encoding='utf8')

    def update():
        return sync(root,run,DOMAIN,DOMAIN)

    def invoke(cmd,**payload):
        with Workspace.open(run,semantic='off') as ws:
            return run_local(ws,DOMAIN,'pilot',cmd,payload)

    def sign(d):
        p = invoke('preview',**d)
        c = invoke('approve',decision=p['decision'],token=p['token'],reviewer='模拟复核员')['card']
        require(c['valid'] and not c['fact_authority'], 'approval failed')
        return c['id']

    require(update()['initial'], 'wrong initial state')
    with Workspace.open(run,semantic='off') as ws:
        refs = {n.path:dict(anchor=dict(n.anchor(1,1),relative_path=n.path))
                for n in ws.snapshot.notes.values()}
    parent = sign(dict(PARENT,sources=[refs['接待.md'],refs['会务.md']],branches=[['S1','S2']]))
    child = sign(dict(CHILD,sources=[refs['座位.md']],branches=[['S1',parent]]))

    def ask(decision,question,selected):
        query = dict(subject=decision['subject'],topic=decision['topic'],question=question,mode='explain')
        if selected:
            query['scope'] = decision['scope']
        response = invoke('ask',**query)
        k = response['knowledge']
        require(not k.get('fact_authority'), 'unexpected authority')
        return dict(status=k['status'], statement=k.get('statement'),
                    applicability_checked=k.get('applicability_checked'),
                    reviewed_paths=sorted(h['relative_path'] for h in response['hits']
                                          if h.get('origin')=='reviewed_evidence'))

    def snapshot():
        cards = {c['id']:c for c in invoke('status')['cards']}
        out = {}
        for key, target, decision, q in zip(('parent','child'),(parent,child),(PARENT,CHILD),QUESTIONS):
            c = cards[target]
            out[key] = dict(valid=c['valid'],status=c['status'],reason=c['reason'],
                            no_scope=ask(decision,q,False),selected=ask(decision,q,True))
        return out

    initial = snapshot()
    require(all(c['valid'] and c['selected']['statement'] and not c['no_scope']['statement']
                for c in initial.values()), 'initial decision not queryable')
    (root/'随笔.md').write_text(note+'\n',encoding='utf8')
    applied = update()
    observed = snapshot()
    require([c['valid'] for c in applied['cards']]==[c['valid'] for c in observed.values()],
            'sync result differs on reopen')
    result = dict(name=name, note=note,expected_valid=expected,
                  signals={k:list(applied['screening'].get(t,{}).values())
                           for k,t in [('parent',parent),('child',child)]},
                  initial=initial,observed=observed)
    result['correct'] = all(c['valid']==expected and bool(c['selected']['statement'])==expected
                            and not c['no_scope']['statement'] for c in observed.values())

    def attempt(target,**args):
        try:
            response = invoke('recheck',target=target,**args)
            return dict(refused=False,result_keys=sorted(response))
        except ValueError as e:
            return dict(refused=True,reason=str(e))

    if not observed['child']['valid']:
        result['child_recheck'] = attempt(child)
    if name=='source_change':
        token = invoke('recheck',target=parent)['token']
        (root/'接待.md').write_text(REVISED+'\n',encoding='utf8')
        update()
        result['stale'] = attempt(parent,token=token,reviewer='模拟复核员',reason='检查旧凭据是否会误放行')
        result['new_preview'] = attempt(parent)
        result['after_revision'] = snapshot()
        result['correct'] = (result['correct'] and result['stale']['refused']
                             and result['new_preview']['refused']
                             and all(not c['valid'] and not c['selected']['statement']
                                     for c in result['after_revision'].values()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release',choices=RELEASES)
    version = parser.parse_args().release
    root = RELEASES[version]
    seal = verify(root)
    sys.path.insert(0,str(root))
    import vaks.flow
    require(Path(vaks.flow.__file__).resolve()==root/'vaks/flow.py','wrong checkout')
    output = []
    for name, note, expected in CASES:
        with TemporaryDirectory(prefix='mixed41-') as folder:
            output.append(replay(Path(folder),name,note,expected))
    require(verify(root)==seal,'release changed during run')
    report = dict(version=version,code=fingerprint(SCRIPT),checked=seal,sources=SOURCES,revised=REVISED,
                  parent=PARENT,child=CHILD,questions=QUESTIONS,results=output,
                  passed=sum(item['correct'] for item in output))
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
