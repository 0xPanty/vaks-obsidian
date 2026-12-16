"""Paired foreground Wiki experiment using externally frozen, private inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path

from lab import ai9_guard as guard, ai5_wire as wire
from lab.sol_realwiki import RULES, ask, private_path, private_read, wiki, wire_setup
from vaks.common import canonical, digest, write_json


def trace(case, pages):
    batches = [{r['id']: (r['title'], r['text']) for r in case[phase]}
               for phase in ('old', 'new')]
    # Relations are documentary scope metadata visible in both arms. The
    # verifier's unit is the cited fact block, so unrelated blocks stay active.
    replacements = {r['id']: r['supersedes'] for r in case['new'] if r.get('supersedes')}
    key = 'revision_trial'
    guard.STREAMS[key] = ('Revision trial', batches, replacements, {})
    try:
        with guard.host(key, 2) as (state, inspect):
            return dict(records=state['records'],
                        checks=inspect({k: guard.refs(v) for k, v in pages.items()}))
    except wire.Halt as exc:
        if str(exc) != 'blocked':
            raise
        return dict(records={}, checks=[], blocked=True)
    finally:
        del guard.STREAMS[key]


def run(folder, live, *, old_only=False):
    plan = private_read(folder / 'plan.json')
    wire_setup()
    raw = folder / 'receipts'
    raw.mkdir(mode=0o700, exist_ok=True)
    private_path(raw)

    def call(slot, **data):
        value, _ = ask(raw, slot, data, live=live)
        return value

    def wave(fn, jobs, per_job):
        if not jobs:
            return []
        receipts = [private_read(p) for p in raw.glob('*.json')]
        # One initial attempt and at most one transport retry per logical call.
        # Stop well below the token ceiling, leaving room for the bounded wave.
        slots = len(jobs) * per_job * 2
        used = sum((r.get('usage') or {}).get('totalTokens', 0) for r in receipts)
        wire.check(not live or (len(receipts) + slots <= 360 and used < 2_000_000),
                   'budget_stop')
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(fn, jobs))

    def build(item):
        name, case = item
        state = wiki(call(name+'-old', originals=case['old'],
                          instruction=RULES+'只根据现有原件建互链主题 Wiki。'
                          '给每页稳定短键，关键判断必标原件号。'
                          'pages 为键到 Markdown，index 同键到短描述，log 单句。'))
        return name, state

    old = dict(wave(build, list(plan['cases'].items()), 1))
    write_json(folder/'old.json', old)
    if old_only:
        return
    # An offline source check is also executed with K pages after freezing.
    old_trace = {name: trace(case, old[name]['pages'])
                 for name, case in plan['cases'].items()}
    jobs = [(name, repeat, arm) for repeat in range(1, 4)
            for i, name in enumerate(plan['cases'])
            for arm in ('KV' if (i + repeat) % 2 else 'VK')]

    def maintain(job):
        name, repeat, arm = job
        case = plan['cases'][name]
        prefix = f'{name}-r{repeat}-{arm}'
        shared = dict(originals=case['old'] + case['new'],
                      arrivals=[r['id'] for r in case['new']])
        previous = old[name]
        delivered = []
        alerts = guard.alerts(old_trace[name]['checks'])
        for operation in ('update', 'lint'):
            # The same initial alert is visible in both maintenance passes.
            # We check the final Wiki again before sending questions.
            extra = {'version_alert': alerts} if arm == 'V' and alerts else {}
            previous = wiki(call(prefix+'-'+operation, **shared, **extra, previous=previous,
                                 instruction=RULES + (
                                     '增量维护 Wiki。' if operation == 'update'
                                     else '对照原件检查并修订刚维护的 Wiki。') +
                                 '核查当前和历史，保留仍适用的独立内容。历史引用标成[旧 s1]一类。'
                                 '给出互链 Markdown pages、同键 index、单行 log。'))
            delivered.append(bool(extra))
        return dict(job=job, wiki=previous, delivered=delivered)

    def maintain_pair(pair):
        return [maintain(job) for job in pair]

    pairs = [jobs[start:start+2] for start in range(0, len(jobs), 2)]
    frozen = []
    for start in range(0, len(pairs), 4):
        for pair in wave(maintain_pair, pairs[start:start+4], 4):
            frozen.extend(pair)
    write_json(folder/'preanswer.json', dict(old_trace=old_trace, frozen=frozen))
    for row in frozen:
        row['trace'] = trace(plan['cases'][row['job'][0]], row['wiki']['pages'])
    write_json(folder/'traces.json', [dict(job=r['job'], trace=r['trace']) for r in frozen])

    def answer(row):
        name, repeat, arm = row['job']
        case = plan['cases'][name]
        # Each arm can read all originals and its frozen Wiki in the same budget.
        result = call(f'{name}-r{repeat}-{arm}-answer', previous=row['wiki'],
                      originals=case['old'] + case['new'], questions=case['questions'],
                      instruction=RULES+'逐题回答，分别给出正文和支持它的原件编号。'
                      '不要写回。JSON 对象的键为问题编号，值为含 answer 和 cite 的对象。')
        wire.check(set(result) == set(case['questions']), 'missing_question')
        return dict(job=row['job'], answers=result)

    def answer_pair(pair):
        return [answer(row) for row in pair]

    paired_rows = [frozen[start:start+2] for start in range(0, len(frozen), 2)]
    answers = []
    for start in range(0, len(paired_rows), 4):
        for pair in wave(answer_pair, paired_rows[start:start+4], 2):
            answers.extend(pair)
    write_json(folder/'answers.json', answers)
    # All receipts are per-attempt and already validated against the wire contract.
    receipts = [private_read(p) for p in raw.glob('*.json')]
    print(json.dumps(dict(plan=digest(canonical(plan)), pairs=len(frozen)//2,
                          attempts=len(receipts), calls=sum(bool(r['submitted']) for r in receipts),
                          failed=sum(r['status'] != 'complete' for r in receipts),
                          tokens=sum((r.get('usage') or {}).get('totalTokens',0) for r in receipts),
                          elapsed_ms=sum(r.get('elapsed_ms',0) for r in receipts))))


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--old-only', action='store_true')
    args = parser.parse_args()
    folder = private_path(args.folder)
    with wire.exclusive(folder):
        run(folder, args.live, old_only=args.old_only)
