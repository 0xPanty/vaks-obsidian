"""Disposable documents and simulated signatures for repeatable local demonstrations.

Clock controls live only in the test harness. No date override exists in flow.
"""
from contextlib import contextmanager, ExitStack
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vaks.common import VAULT_TZ
from vaks.flow import run_local, sync
from vaks.workspace import Workspace

SUBJECT = '松湾展览社'
TOPIC = '北馆收件时间'
SCOPE = '松湾展览社的北馆普通展板'
ROOT = '松湾展览社的北馆普通展板在十七点停止收件。'
CLAIM = '松湾展览社的北馆普通展板在十七点停止收件。'
REASON = '北馆常规办法明确载明了普通展板的收件时间。'
QUESTION = '松湾展览社的北馆普通展板在几点停止收件？'
CLOCK = '2026-12-29'
REVIEWER = '开发演示签署'


@contextmanager
def as_day(day):
    class ScenarioClock(datetime):
        @classmethod
        def now(cls, tz=None):
            local = datetime.fromisoformat(day+'T12:00:00').replace(tzinfo=VAULT_TZ)
            return local.astimezone(tz) if tz else local.replace(tzinfo=None)
    with ExitStack() as stack:
        for module in ('common','timeline','policy','learning'):
            stack.enter_context(patch('vaks.'+module+'.datetime', ScenarioClock))
        yield


class Sandbox:
    def __init__(self, area, domain='展务'):
        self.notes = Path(area)/'notes'
        self.notes.mkdir()
        self.run = Path(area)/'run'
        self.domain = domain

    def put(self, name, body, **meta):
        header = ['---','vaks_id: '+name, *[f'{k}: {v}' for k,v in meta.items()],'---']
        (self.notes/(name+'.md')).write_text('\n'.join(header)+'\n'+body+'\n', encoding='utf-8')

    def remove(self, name):
        (self.notes/(name+'.md')).unlink()

    def sync(self, **kw):
        return sync(self.notes, self.run, self.domain, self.domain, **{'defer':True, **kw})

    def call(self, command, payload=None, **kw):
        with Workspace.open(self.run, semantic='off') as ws:
            return run_local(ws, self.domain, 'pilot', command, (payload or {})|kw)

    def ref(self, name, offset=1):
        with Workspace.open(self.run, semantic='off') as ws:
            n = ws.snapshot.notes[name]
            i = n.front_end + offset
            return dict(anchor=dict(n.anchor(i,i), relative_path=n.path))

    def draft(self, *sources, **kw):
        items = [self.ref(v) if isinstance(v,str) else v for v in (sources or ('base',))]
        return dict(subject=SUBJECT, topic=TOPIC, statement=CLAIM, scope=SCOPE,
                    reason=REASON, exceptions='临时通知另核，其他场馆不能照用。',
                    aliases=['松展社'], sources=items,
                    branches=[['S'+str(i+1) for i in range(len(items))]]) | kw

    def approve(self, *sources, **kwargs):
        draft = self.draft(*sources, **kwargs)
        packet = self.call('preview',draft)
        return self.call('approve', decision=packet['decision'], token=packet['token'],
                         reviewer=REVIEWER)['card']['id']

    def start(self, **kw):
        self.put('base',ROOT)
        self.sync()
        return self.approve(**kw)

    def ask(self, q=QUESTION, **kw):
        return self.call('ask', dict(subject=SUBJECT, topic=TOPIC, scope=SCOPE, question=q)|kw)

    def item(self, key):
        return self.call('triage', targets=[key])['items'][0]

    def action(self, key, verdict, reason, **kw):
        row = self.item(key)
        return dict(target=key, verdict=verdict, reason=reason,
                    checked=[c['key'] for c in row['changes'] if not c['screened_out']], **kw)

    def sign(self, *actions):
        proposal = self.call('resolve', actions=list(actions))
        return self.call('resolve', actions=proposal['actions'], token=proposal['token'], reviewer=REVIEWER)

    def card(self, key):
        return next(c for c in self.call('status')['cards'] if c['id'] == key)


@contextmanager
def sandbox(day=CLOCK, **kwargs):
    with TemporaryDirectory(prefix='vaks-42-') as tmp, as_day(day):
        yield Sandbox(tmp, **kwargs)
