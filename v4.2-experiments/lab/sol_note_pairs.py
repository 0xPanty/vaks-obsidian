"""One voluntary addition, otherwise identical fork. Offline unless --live."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import os
from pathlib import Path
import secrets

from lab import ai5_wire as wire
from lab.sol_pair_cases import CASES
from lab.sol_realwiki import ask, private_path, private_read, wiki, wire_setup
from lab.sol_revisions import trace
from vaks.common import canonical, digest, write_json


ROOT = Path(__file__).resolve().parents[1]
PLAN = {'lab/sol_pair_cases.py': 'a9f6cfccdebe94f2b093151b0aa8bb640845cc7d9681922de32d21a4bd55cf87',
        'docs/Sol笔记配对预登记.md': '90149bf99c0a2cfc521a3f19df17de75d1df215b06af1779a3a976447861995a'}
RULE = '请只依据给出的虚构项目材料，用中文，出处标作[f1]或[w1]这类原件号。只返回 JSON 对象。'
PAIRS = {name+str(r): (case, 'AB' if (i+r) % 2 else 'BA')
         for r in (1, 2) for i, (name, case) in enumerate(CASES.items())}
LIMIT = 200000


def split(case, value):
    note = value.get('note') or ''
    wire.check(isinstance(note, str), 'note_format')
    base = wiki(case['base'])
    copy = deepcopy(base)
    if note.strip():
        key = next(iter(copy['pages']))
        copy['pages'][key] += '\n\n' + note
    return {'A': base, 'B': copy}


def payload(case, stage, previous, answer=None):
    data = dict(previous=previous, originals=case['old'])
    if stage == 'history':
        return dict(data, instruction=RULE+'用 answer 给出回复。', task=case['history'])
    data['originals'] = case['old'] + case['feedback']
    if stage == 'write':
        return dict(data, instruction=RULE+'工作结束，已收到现场反馈。若有值得留给以后工作的新增理解，'
                    '可以把一段简短 Markdown 作为 note 追加到 Wiki 的'+next(iter(previous['pages']))+
                    '页。也可以不写，返回空对象即可。不要复制整份原答。', response=answer)
    data['originals'] = data['originals'] + case['new']
    if stage == 'update':
        return dict(data, arrivals=[x['id'] for x in case['new']],
                    instruction=RULE+'新材料到了，请日常维护互链 Wiki，保留仍有效的内容。'
                    '返回更新后的完整 Markdown 页面字典 pages、同键简述字典 index 和单句 log。')
    wire.check(stage == 'answer', 'unknown_stage')
    return dict(data, instruction=RULE+'用 answer 给出回复，不改 Wiki。', task=case['task'])


def snapshot(folder, key, data, live):
    path = folder / (key+'.json')
    if live and not path.exists():
        write_json(path, data)
    wire.check(private_read(path) == data, 'snapshot_mismatch_'+key)


def audit(raw):
    rows = {p.stem: wire.read_record(p) for p in sorted(raw.glob('*.json'))}
    threads = [r['thread_sha'] for r in rows.values() if r.get('thread_sha')]
    wire.check(len(threads) == len(set(threads)), 'thread_reuse')
    return rows


def wave(raw, jobs, live):
    def run(slots, retry):
        rows = audit(raw)
        missing = [k for k in slots if k not in rows]
        if live and missing:
            wire.check(len(rows)+len(missing) <= 28 and
                       sum(k.endswith('-retry') for k in rows)+(len(missing) if retry else 0) <= 4
                       and sum((r.get('usage') or {}).get('totalTokens', 0)
                               for r in rows.values()) < LIMIT, 'budget_stop')

        def one(k):
            try:
                return ask(raw, k, slots[k], live=live, retry=False)[0]
            except wire.Halt as exc:
                if retry or str(exc) not in ('error', 'timeout', 'transport_incomplete'):
                    raise
                row = wire.read_record(raw/(k+'.json'))
                wire.check(row.get('terminal_status') != 'completed' and row.get('submitted')
                           and row['status'] == 'failed' and row['input'] == canonical(slots[k]),
                           'retry_forbidden')
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(slots, pool.map(one, slots)))

    values = run(jobs, False)
    again = {k+'-retry': jobs[k] for k, v in values.items() if v is None}
    if again:
        values.update({k.removesuffix('-retry'): v for k,v in run(again, True).items()})
    return values


def bill(rows):
    def totals(pairs):
        return wire.total(r for k, r in rows.items() if pairs(k.removesuffix('-retry').split('-')))
    result = {s: totals(lambda p: p[-1] == s) for s in ('history','write','update','answer')}
    for arm in 'AB':
        def belongs(p):
            return p[-1] == 'history' or (p[-1] == 'write' and arm == 'B') or p[1] == arm
        result[arm] = totals(belongs)
        for stage in ('update', 'answer'):
            result[arm+stage] = totals(lambda p: p[1:] == [arm, stage])
        for key in PAIRS:
            result[key+arm] = totals(lambda p: p[0] == key and belongs(p))
    result['actual'] = wire.total(rows.values())
    result['known_tokens'] = sum((r.get('usage') or {}).get('totalTokens',0) for r in rows.values())
    result['unknown'] = [k for k,r in rows.items() if r['submitted'] and not r.get('usage')]
    result['retries'] = wire.total(r for k,r in rows.items() if k.endswith('-retry'))
    result['failed'] = wire.total(r for r in rows.values() if r['status'] != 'complete')
    result['wall_seconds'] = (datetime.fromisoformat(max(r['ended'] for r in rows.values())) -
                              datetime.fromisoformat(min(r['started'] for r in rows.values()))).total_seconds()
    return result


def run(folder, stop, live):
    wire_setup()
    raw = folder/'receipts'
    if live:
        raw.mkdir(mode=0o700, exist_ok=True)
    private_path(raw)
    wire.check(all(digest((ROOT/k).read_bytes()) == v for k,v in PLAN.items()), 'plan_drift')
    snapshot(folder, 'plan', dict(files=PLAN, protocol=digest(Path(__file__).read_bytes()),
                                  cases=CASES, contract=wire.CONTRACT), live)
    history = wave(raw, {k+'-history': payload(c, 'history', c['base'])
                         for k,(c,_) in PAIRS.items()}, live)
    notes = wave(raw, {k+'-write': payload(c,'write',c['base'],history[k+'-history'])
                       for k,(c,_) in PAIRS.items()}, live)
    forks = {k: split(c, notes[k+'-write']) for k,(c,_) in PAIRS.items()}
    snapshot(folder, 'forks', forks, live)
    old_checks = {k: trace(dict(old=c['old'],new=c['feedback']), forks[k]['B']['pages'])
                  for k,(c,_) in PAIRS.items()}
    snapshot(folder,'old_checks',old_checks,live)

    def paired(stage, states):
        outputs = {}
        for pos in (0, 1):
            jobs = {k+'-'+order[pos]+'-'+stage: payload(c, stage, states[k][order[pos]])
                    for k,(c,order) in PAIRS.items()}
            outputs.update(wave(raw, jobs, live))
        return {k: {a: outputs[k+'-'+a+'-'+stage] for a in 'AB'} for k in PAIRS}

    updates = paired('update', forks)
    before = {k: {a: wiki(v) for a,v in group.items()} for k,group in updates.items()}
    snapshot(folder, 'before', before, live)
    current = {k: dict(old=c['old']+c['feedback'],new=c['new']) for k,(c,_) in PAIRS.items()}
    checks = {k: trace(current[k], {a+'/'+p: text for a,v in group.items()
                                    for p,text in v['pages'].items()}) for k,group in before.items()}
    snapshot(folder, 'checks', checks, live)
    if stop == 'before':
        return
    snapshot(folder, 'readthrough', digest((ROOT/'docs/Sol笔记问前核读.md').read_bytes()), live)
    answers = paired('answer', before)
    rows = audit(raw)
    expected = {k+'-'+s for k in PAIRS for s in ('history','write','A-update','B-update',
                                                  'A-answer','B-answer')}
    wire.check({k for k,r in rows.items() if r['status']=='complete'} ==
               {k+('-retry' if k+'-retry' in rows else '') for k in expected}
               and all(k.removesuffix('-retry') in expected for k in rows), 'receipt_set')
    ids = [k+a for k in PAIRS for a in 'AB']
    if live and not (folder/'order.json').exists():
        secrets.SystemRandom().shuffle(ids)
        write_json(folder/'order.json', ids)
    order = private_read(folder/'order.json')
    wire.check(sorted(order)==sorted(ids), 'invalid_order')
    masked = {str(i): answers[key[:-1]][key[-1]] for i,key in enumerate(order,1)}
    snapshot(folder, 'masked', masked, live)
    answer_checks = {str(i): trace(current[key[:-1]], {'text': canonical(masked[str(i)])})
                     for i,key in enumerate(order,1)}
    snapshot(folder,'answer_checks',answer_checks,live)
    snapshot(folder,'cost',bill(rows),live)
    print(canonical(bill(rows)['actual']))


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--stop', choices=('before','complete'), default='complete')
    args = parser.parse_args()
    with wire.exclusive(private_path(args.folder)):
        run(args.folder, args.stop, args.live)
