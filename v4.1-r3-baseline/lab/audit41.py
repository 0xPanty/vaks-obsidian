"""Synthetic development controls only, no external files, model calls or writes to notes.

Run with .venv/bin/python -B lab/audit41.py [--engine PATH] [--out TAG].
The fixture and protocol were fixed before the RC4 control. Each case builds its
own tiny vault, discards it at exit and opens a new workspace for each operation.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
PLAN = BASE / 'reports/audit41.protocol.json'
PLAN_SHA = '8910556e479000e0d98fd8eccbc0ee1e623370b2ffedcaa78a24762117e6c599'


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


if checksum(PLAN) != PLAN_SHA:
    raise ValueError('开发场景清单已变化')
CONFIG = json.loads(PLAN.read_bytes())
DOMAIN = CONFIG['domain']
TASK = {k: CONFIG['decision'][k] for k in ('topic', 'subject', 'scope')}
TASK['question'] = CONFIG['question']


def engine_hash(path):
    return sha256(''.join(checksum(p)+'  '+p.name+'\n'
                         for p in sorted((path/'vaks').glob('*.py'))).encode()).hexdigest()


class Probe:
    def __init__(self, folder, case):
        self.run = Path(folder)/'run'
        self.notes = Path(folder)/'notes'
        self.notes.mkdir()
        self.case = case
        for name in 'abcd':
            self.put(name)
        if case == 'U2':
            self.put('other', 'n1')
        assert self.sync()['initial']
        if case.startswith('P'):
            return
        self.spec = self.draft('ab' if case == 'M2' else 'abc')
        if case == 'H4':
            self.spec['aliases'] = ['棠台']
        if case == 'W2':
            for item in self.spec['sources'][1:]:
                item['family'] = 'same'
        self.pre = self.call('preview', self.spec)
        self.parent = self.approve(self.pre)['card']['id']
        child = self.draft('d') | CONFIG['child'] | {'branches': [[self.parent, 'S1']]}
        self.child = self.approve(self.call('preview', child))['card']['id']
        self.stale = self.call('preview', self.spec | {'replaces': self.parent})
        first = self.read()
        assert first['shown'] and first['child'] and first['id_matches'], first

    def put(self, name, source=None):
        text = CONFIG['docs'][source or name]
        (self.notes/(name+'.md')).write_text('---\nvaks_id: '+name+'\n---\n'+text+'\n', encoding='utf-8')

    def sync(self):
        from vaks.flow import sync
        return sync(self.notes, self.run, DOMAIN, DOMAIN)

    @contextmanager
    def open(self):
        from vaks.workspace import Workspace
        with Workspace.open(self.run, semantic='off') as ws:
            yield ws

    def call(self, op, req=None):
        from vaks.flow import run_local
        with self.open() as ws:
            return run_local(ws, DOMAIN, 'pilot', op, req or {})

    def draft(self, paths):
        with self.open() as ws:
            notes = {n.path: n for n in ws.snapshot.notes.values()}
            refs = []
            for name in paths:
                n = notes[name+'.md']
                refs.append(dict(anchor=dict(n.anchor(4, 4), relative_path=n.path)))
        plan = [['S1', 'S2'], ['S3']] if len(refs) == 3 else [[f'S{i+1}' for i in range(len(refs))]]
        return CONFIG['decision'] | dict(sources=refs, branches=plan)

    def approve(self, view):
        return self.call('approve', dict(decision=view['decision'], token=view['token'],
                                         reviewer='开发反方模拟复核'))

    def reject(self, view):
        try:
            self.approve(view)
        except ValueError as exc:
            return str(exc)
        return False

    def read(self, task=None, *, status=True):
        from vaks.notebook import Book
        from vaks.common import IntegrityError
        task = task or TASK
        result = {}
        try:
            r = self.call('ask', task)
            k = r['knowledge']
            refs = [h['relative_path'] for h in r['hits'] if h.get('origin') == 'reviewed_evidence']
            result.update(ask=k['status'], shown='statement' in k, evidence=sorted(refs))
            if 'statement' in k:
                result.update(id_matches=k.get('id') == self.parent,
                              caveat=k.get('applicability_checked') is False and
                              k.get('fact_authority') is False and bool(r['warnings']),
                              statement=k['statement'])
        except IntegrityError as exc:
            result.update(ask='blocked', shown=False, block_reason=str(exc))
        try:
            with self.open() as ws:
                k, refs, _ = Book(ws, DOMAIN).find(task)
            result.update(book=k['status'], book_shown='statement' in k, roots=len(refs))
        except IntegrityError as exc:
            result.update(book='blocked', book_shown=False, book_reason=str(exc))
        if status:
            cards = {c['id']: c for c in self.call('status')['cards']}
            result.update(reason=cards[self.parent]['reason'],
                          branches=cards[self.parent]['active_branches'],
                          child=cards[self.child]['valid'])
        return result

    def step(self):
        r = self.sync()
        return self.read() | dict(affected=len(r['affected']), proposed=len(r['proposals']))

    def refresh(self, paths, **extra):
        review = self.draft(paths) | dict(replaces=self.parent) | extra
        try:
            view = self.call('preview', review)
            card = self.approve(view)['card']
        except ValueError as exc:
            return dict(error=str(exc))
        check = self.read()
        return dict(approved=card['valid'], current=self.call('ask', TASK)['knowledge'].get('id') == card['id'],
                    check=check)

    def pending(self):
        from vaks.common import IntegrityError
        self.put('p')
        proposed = self.sync()['proposals']
        if len(proposed) != 1:
            return dict(proposals=len(proposed), setup_ok=False)
        p = proposed[0]
        pre = self.call('preview', self.draft('abp') | dict(proposal=p['id'],
                                                           branches=[['S1', 'S2', 'S3']]))
        rows = []
        for src in (['n1', 'n2', None] if self.case == 'P1' else ['b2']):
            if src:
                self.put('b' if src == 'b2' else 'other', src)
            else:
                (self.notes/'other.md').unlink()
            self.sync()
            try:
                q = self.call('pending')
                rows.append(dict(kept=any(v['id'] == p['id'] for v in q['proposals']),
                                 refresh=p['id'] in q['needs_refresh'],
                                 triggers=[v['trigger']['relative_path'] for v in q['proposals']]))
            except IntegrityError as exc:
                rows.append(dict(error=str(exc)))
        return dict(steps=rows, stale_rejected=self.reject(pre))

    def exercise(self):
        case = self.case
        if case.startswith('P'):
            return self.pending()
        if case.startswith('U'):
            steps = []
            order = {'U1': ['n1', 'n2', None, 'again'], 'U2': [None], 'U3': ['n3']}[case]
            for src in order:
                if src is None:
                    (self.notes/'other.md').unlink()
                elif src != 'again':
                    self.put('other', src)
                steps.append(self.step())
            out = dict(steps=steps, stale_rejected=self.reject(self.stale))
            if not steps[-1]['shown']:
                out['manual'] = self.refresh('abc')
            return out
        if case.startswith('H'):
            prior = None
            if case == 'H6':
                self.put('other', 'n1')
                prior = self.step()
            self.put('other', 'e'+case[1:])
            return dict(prior=prior, final=self.step(), stale_rejected=self.reject(self.stale))
        if case in ('M1', 'M2'):
            if case == 'M1':
                (self.notes/'b.md').rename(self.notes/'moved.md')
            else:
                self.put('b', 'b3')
            return dict(after=self.step(), stale_rejected=self.reject(self.stale),
                        manual=self.refresh(['a', 'moved', 'c'] if case == 'M1' else 'ab'))
        if case in ('W1', 'W2'):
            self.call('withdraw', dict(target=self.pre['sources'][1]['id'],
                                       revision=self.call('status')['revision'], reason='原件作废'))
            packet = dict(after=self.read(), stale_rejected=self.reject(self.stale))
            if case == 'W2':
                self.put('other', 'n1')
                packet['added'] = self.step()
                (self.notes/'other.md').unlink()
                packet['removed'] = self.step()
                packet['retry'] = self.refresh('abc')
            return packet
        if case == 'X1':
            self.put('other', 'e1')
            out = dict(before=self.reject(self.stale))
            with patch('vaks.association.discover', side_effect=RuntimeError('synthetic-error')):
                try:
                    self.sync()
                except RuntimeError as exc:
                    assert str(exc) == 'synthetic-error'
                    out['injected'] = True
            out.update(during=self.reject(self.stale), failed_read=self.read(status=False))
            out.update(retried=self.step(), after=self.reject(self.stale))
            return out
        if case == 'X2':
            self.put('other', 'e1')
            first = self.step()
            self.put('new')
            self.sync()
            fix = dict(statement='月棠剧社春灯公演鹤声组本团演员仍须出示纸质通行证。',
                       reason='新通知明确要求本组出示。')
            old = self.call('preview', self.draft(['new']) | fix | dict(replaces=self.parent))
            self.put('second', 'e2')
            return dict(first=first, second=self.step(), stale_rejected=self.reject(old),
                        manual=self.refresh(['new'], **fix))
        if case == 'Q1':
            return dict(correct=self.read(), no_selection=self.read({k: v for k, v in TASK.items() if k != 'scope'}),
                        cases={key: self.read(TASK | dict(question=q), status=False)
                               for key, q in CONFIG['other_questions'].items()})
        raise ValueError('未知场景')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--engine', type=Path, default=BASE)
    parser.add_argument('--out', type=str)
    args = parser.parse_args()
    path = args.engine.resolve()
    sys.path.insert(0, str(path))
    import vaks
    assert Path(vaks.__file__).resolve() == path/'vaks/__init__.py'
    before = engine_hash(path)
    results = {}
    for case in CONFIG['scenarios']:
        with TemporaryDirectory(prefix='vaks-audit41-') as tmp:
            results[case] = Probe(tmp, case).exercise()
    result = dict(protocol_sha256=PLAN_SHA, script_sha256=checksum(Path(__file__)),
                  engine_before=before, engine_after=engine_hash(path), results=results)
    body = json.dumps(result, ensure_ascii=False, indent=2)+'\n'
    if args.out:
        if not re.fullmatch('[a-z0-9_-]+', args.out):
            raise ValueError('标签只允许小写英文、数字、减号和下划线')
        dest = BASE / f'reports/audit41.{args.out}.json'
        with dest.open('x', encoding='utf-8') as stream:
            stream.write(body)
        print(dest.name, checksum(dest))
    else:
        print(body)


if __name__ == '__main__':
    main()
