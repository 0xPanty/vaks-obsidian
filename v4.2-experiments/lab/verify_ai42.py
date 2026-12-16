"""Recompute AI1 development measurements from synthetic sources and frozen actions.

There is no network request and no model in this replay. The model inputs must
match the original packet hashes. A different search or prompt needs a new run.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from unittest.mock import patch

from lab import after42, change_reader42
from lab.initiative42 import CAP, HERE, MODES, Workspace, group, read, score, setup
from lab.scenario42 import sandbox
from vaks.initiative42 import follow_sync
from vaks.learning import hash_text

# exact two sources, correct abstentions, per-item reading turns, input bytes.
OBSERVED = {
    'direct': (5, 4, 12, 19674),
    'active': (7, 4, 24, 39102),
    'compact': (7, 4, 12, 20711),
    'mixed_direct': (4, 4, 12, 19806),
    'mixed_active': (6, 3, 23, 37311),
    'mixed_six': (4, 4, 12, 22509),
    'mixed_reserve': (6, 4, 19, 34356),
    'fresh_six': (3, 4, 10, 19489),
    'fresh_reserve': (4, 4, 17, 33030),
}
FILES = ('initiative_cases42', 'fresh_cases42', 'initiative_replay42', 'fresh_replay42',
         'initiative_review42', 'after_replay42', 'after_compact42', 'after_mixed_reserve42',
         'change_replay42')


def ensure(yes, detail):
    if not yes:
        raise ValueError('开发复跑不一致，需查看原始记录。' + detail)


def verify_default(mode, logs, report):
    """Exercise the real flow entry with the same reader replies, no knobs."""
    hits = Counter()
    invoke = Workspace.invoke

    def counted(ws, name, args):
        if name == 'search':
            hits['search'] += 1
        return invoke(ws, name, args)

    def inquire(s, payload):
        hits['entry'] += 1
        return s.call('inquire', payload)

    for rid, case in group(mode).items():
        start = hits['search']
        with patch.object(Workspace, 'invoke', counted), setup(case) as (s, _, event):
            hits['sync'] += hits['search'] - start
            turns = []
            payload = dict(doc_id='arrival', revision=event['revision'], turns=turns)
            before = s.call('status')
            for action in logs[rid]:
                view = inquire(s, payload)
                ensure(view['strategy'] == ('compact' if mode == 'compact' else 'search')
                       and hash_text(view['request']) == action['packet_sha256'],
                       mode + rid + ' 实际入口的阅读材料')
                turns.append(dict(packet_sha256=view['packet_sha256'], action=action['action']))
            out = inquire(s, payload)
            result = {k: v for k, v in out.items() if k not in {'checksum', 'ticket', 'ledger'}}
            ensure(result == report['rows'][rid]['result'] and before == s.call('status'),
                   mode + rid + ' 实际入口的输出')
    # Repeat through sync -> model -> response in a single foreground process.
    searches = hits['search']
    for rid, case in group(mode).items():
        with patch.object(Workspace, 'invoke', counted), sandbox(domain='读书会') as s:
            for doc, body in case['documents'].items():
                s.put(doc, body)
            before_setup = hits['search']
            s.sync()
            ensure(hits['search'] == before_setup, mode + rid + ' 首次建库出现额外检索')
            s.put('arrival', case['arrival'])
            actions = iter(logs[rid])

            def decide(packet):
                action = next(actions)
                ensure(action['packet_sha256'] == hash_text(packet), mode + rid + ' 同步后模型输入')
                return action['action']

            result = follow_sync(s.notes, s.run, s.domain, s.domain, decide)
            out = result['reviews']['arrival']
            ensure(next(actions, None) is None and s.call('status')['revision'] == result['sync']['revision']
                   and not result['deferred'], mode + rid + ' 同步后阅读未完成')
            actual = {k: v for k, v in out.items() if k not in {'checksum', 'ticket', 'ledger'}}
            actual['metrics']['model_ms'] = 0  # Replaying JSON cannot measure model latency.
            ensure(actual == report['rows'][rid]['result'], mode + rid + ' 同步后输出')
    measured = (hits['sync'], hits['search']-searches, searches)
    ensure(measured == {'compact': (9,9,9), 'mixed_reserve': (9,28,54),
                        'fresh_reserve': (9,26,50)}[mode], mode + ' 端到端检索次数')
    return dict(cases=len(logs), requests=hits['entry'], searches=searches-hits['sync'],
                initial_searches=hits['sync'], all_step_searches=searches,
                foreground_searches=hits['search']-searches)


def verify(*, default=True):
    ensure(manifest()['AI1复测约定.md'] == 'ee1bec1b873844915acb9eaf607c63670bdb92899723246630de696ac41269bb',
           '补充对照约定已变更')
    records = read(HERE / 'initiative_replay42.json')
    extra = read(HERE / 'fresh_replay42.json')
    ensure(not set(records) & set(extra), '两组键重叠')
    records.update(extra)
    ensure(set(records) == set(MODES) == set(OBSERVED), '实验组')
    reports = {}
    for mode, benchmark in OBSERVED.items():
        report = reports[mode] = score(mode, records[mode])
        stats = report['stats']
        inputs = group(mode)
        ensure(tuple(stats[k] for k in ('exact', 'negative_skips', 'reader_calls', 'input_bytes'))
               == benchmark, mode)
        ensure(stats['positive'] == len(inputs) - 4 and stats['false_proposals'] == 4 - benchmark[1],
               mode + ' 分母')
        for rid, row in report['rows'].items():
            result = row['result']
            case = inputs[rid]
            fields = row['metrics']
            ensure(fields['input_bytes'] <= 24000 and fields['read_chars'] <= CAP
                   and fields['reader_calls'] <= MODES[mode]['rounds'] + 1, mode + rid + ' 阅读额度')
            ensure(result['status'] in ('skipped', 'pending_review') and not any(
                result[k] for k in ('fact_authority', 'usable_now', 'semantic_support_checked')),
                mode + rid + ' 读取权限')
            evidence = result.get('evidence', {})
            ensure((not row['proposal'] and not evidence) or (
                'C' in evidence and len(evidence) >= 2 and set(evidence) == set(result['basis'])),
                mode + rid + ' 引文与理由')
            for key, ref in evidence.items():
                text = case['arrival'] if key == 'C' else case['documents'][ref['doc_id']]
                ensure(ref['text'] == text and sha256(text.encode()).hexdigest() == ref['excerpt_sha256'],
                       mode + rid + ' 引用原文')
    if default:
        for name in ('compact', 'mixed_reserve', 'fresh_reserve'):
            reports[name]['entry']=verify_default(name, records[name], reports[name])
    opinions = read(HERE / 'initiative_review42.json')
    review = {(v['mode'], v['case']): v for v in opinions.values()}
    expected = {(m, k) for m in ('active', 'direct', 'fresh_six', 'fresh_reserve')
                for k, r in reports[m]['rows'].items() if m.startswith('fresh_') or r['proposal']}
    ensure(set(review) == expected and len(review) == len(opinions), '子助手复读的范围')
    for (m, k), v in review.items():
        proposal = reports[m]['rows'][k]['proposal']
        allowed = ('useful', 'revise', 'reject') if proposal else ('abstain', 'missed')
        ensure(v['grade'] in allowed and v['reason'].strip(), '复读意见不匹配')
    updates = {}
    for mode in ('active','compact','mixed_reserve'):
        path='after_replay42.json' if mode=='active' else 'after_'+mode+'42.json'
        changes=updates[mode]=after42.evaluate(read(HERE / path),mode=mode)
        missed={k for k,v in changes['rows'].items() if v['expected'] != v['verdict']}
        ensure(missed == ({'V10'} if mode=='mixed_reserve' else set()), mode+' 后续变动')
        for k, r in reports[mode]['rows'].items():
            answers = [v for v in changes['rows'].values() if v['case'] == k]
            ensure(sorted(v['expected'] for v in answers) == (['hold', 'keep'] if r['proposal'] else []),
                   k + ' 两个独立分支')
            for v in answers:
                ensure((v['verdict'] == 'hold') == bool(v['affected'])
                       and set(v['affected']) <= set(r['result']['evidence']) | {'D'}
                       and v['citation']['text'].count(v['quote']) == 1, k + ' 变更引用')
    advice = change_reader42.run(read(HERE / 'change_replay42.json'))
    ensure(advice['counts'] == {'keep': {'keep': 20}, 'hold': {'hold': 19, 'unavailable': 1},
                                'unknown': {'unknown': 6}}, '已签判断的只读建议')
    return reports, review, updates, advice


def manifest():
    paths = [HERE / (p + '.json') for p in FILES] + [HERE.parent / 'docs' / 'AI1复测约定.md']
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}


if __name__ == '__main__':
    for name, digest in manifest().items():
        print(digest, name, flush=True)
    reports, review, updates, advice = verify()
    print('标准入口与研究回放一致', sum(len(reports[m]['rows']) for m in
                                 ('compact', 'mixed_reserve', 'fresh_reserve')))
    for name, report in reports.items():
        print(name, report['stats'],report.get('entry',''))
    for m in ('active', 'direct', 'fresh_six', 'fresh_reserve'):
        print(m, dict(Counter(v['grade'] for (mode, _), v in review.items() if m == mode)))
    for name, changes in updates.items():
        print(name, '待核推论后续变化', changes['counts'])
    print('已签判断阅读建议', advice['counts'])
