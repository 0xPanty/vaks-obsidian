"""Try the real foreground workflow on disposable, fictional text.

Default: replay one recorded reader and verify every packet before use.
--live: trusted host sends JSON lines, receives requests and supplies answers.
There is no model transport or persistent workspace here.
"""
from __future__ import annotations

from argparse import ArgumentParser
import json
import sys
from tempfile import TemporaryDirectory

from lab.scenario42 import Sandbox
from vaks.common import canonical
from vaks.initiative42 import follow_sync, NO_AUTHORITY
from vaks.learning import clean, hash_text, require
from vaks.workspace import params


def trial(data, decide):
    """A model callback can read a packet and return data, never choose a path."""
    params(data, ('old', 'arrival'), ('update',))
    old = data['old']
    require(type(old) is list and 1 <= len(old) <= 80, '请给一至八十份虚构旧材料。')
    for item in [*old, data['arrival']] + ([data['update']] if 'update' in data else []):
        clean(item, 4096)
    with TemporaryDirectory(prefix='vaks-example-') as directory:
        s = Sandbox(directory, domain='读书会')
        for i, text in enumerate(old, 1):
            s.put('doc' + str(i), text)
        s.sync()
        s.put('arrival', data['arrival'])
        work = follow_sync(s.notes, s.run, s.domain, s.domain, lambda p: decide('inquire', p))
        require(work.get('status') != 'stale_batch', '阅读期间有新的变化。')
        draft = work['reviews']['arrival']
        revision = work['sync']['revision']
        impact = None
        if draft['status'] == 'pending_review' and 'update' in data:
            s.put('e', data['update'])
            revision = s.sync(defer=False)['revision']
            v = s.call('draft-impact', draft=draft)
            if v['packet']:
                reply = decide('draft-impact', v['packet'])
                impact = s.call('draft-impact', draft=draft, ticket=v['ticket'], reply=reply)
            else:
                impact = dict(status='paused', reason=v['reason'], **NO_AUTHORITY)
        final = s.call('status')
        require(not final['cards'] and final['revision'] == revision, '意外写入或版本不符。')
        status = (impact or draft)['status']
        # The temporary ledger is about to disappear. Do not export any
        # ledger identity, receipt or digest as a reusable capability.
        omit = {'ticket', 'ledger', 'generation', 'revision', 'checksum', 'proposal_sha256'}
        def export(obj):
            return {k: v for k, v in obj.items() if k not in omit} if obj else None
        return dict(status=status, draft=export(draft), update=export(impact),
                    approved_count=0, **NO_AUTHORITY)


def replay_extra():
    """The live trial is separate from the two scored panels."""
    from lab.initiative42 import HERE, read
    case = read(HERE / 'live_case42.json')
    steps = iter(case['steps'])
    seen = {}

    def recorded(stage, packet):
        step = next(steps)
        require(stage == step['stage'] and hash_text(packet) == step['packet_sha256'],
                '加测材料与首次阅读记录不同。')
        if stage == 'inquire':
            seen.update({tag: v['text'] for tag, v in packet['materials'].items()})
        return step['action']

    result = trial(case['input'], recorded)
    require(result['status'] == 'paused' and next(steps, None) is None
            and result['update']['affected'] == ['N2'], '加测回放不完整。')
    result['seen'] = seen
    result['draft']['metrics'].pop('model_ms')
    return result


def demo():
    from lab.initiative42 import HERE, group, read
    item = group('mixed_reserve')['R02']
    old = [item['documents']['doc' + str(i)] for i in range(1, len(item['documents']) + 1)]
    update = next(v['body'] for v in item['changes'] if v['impact'] == 'hold')
    steps = read(HERE / 'initiative_replay42.json')['mixed_reserve']['R02']
    last = read(HERE / 'after_mixed_reserve42.json')['V13']
    replay = iter([*steps, last])

    def recorded(stage, packet):
        action = next(replay)
        require(hash_text(packet) == action['packet_sha256'], '本次阅读材料与记录不匹配。')
        return action['action']

    result = trial(dict(old=old, arrival=item['arrival'], update=update), recorded)
    require(result['status'] == 'paused' and next(replay, None) is None, '回放不完整。')
    draft, change = result['draft'], result['update']
    print('虚构示例 · 重新检索原文并回放当时的阅读决定')
    print('新资料　' + item['arrival'])
    for question in draft['questions']:
        print('AI 补查　' + question)
    for label, ref in draft['evidence'].items():
        if label != 'C':
            print('引用　' + ref['relative_path'] + ' 第 ' + str(ref['start']) + ' 行　' + ref['text'])
    print('待核推论　' + draft['idea'])
    print('后续通知　' + change['quote'])
    print('提示暂停　' + change['reason'])
    print('本次没有新增已审判断，临时资料已清除。')


def receive(cap):
    data = sys.stdin.buffer.readline(cap + 2)
    require(data.endswith(b'\n') and len(data) <= cap + 1, '需要完整的一行 JSON。')
    value = json.loads(data.decode('utf-8'))
    require(type(value) is dict, '需要 JSON 对象。')
    return value


def ask(stage, packet):
    print(canonical(dict(stage=stage, request=packet)), flush=True)
    return receive(6000)


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--live', action='store_true', help='由宿主在本机逐轮接收并回答请求')
    if not p.parse_args().live:
        demo()
    else:
        try:
            result = trial(receive(1200000), ask)
        except (KeyError, TypeError, ValueError, OSError, RecursionError, RuntimeError):
            result = dict(status='not_completed', **NO_AUTHORITY)
        print(canonical(dict(result=result)), flush=True)
        if result['status'] == 'not_completed':
            raise SystemExit(1)
