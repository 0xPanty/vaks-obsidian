"""AI4 regression probe. Local deterministic readers, public development text only."""
from __future__ import annotations

from argparse import ArgumentParser
from itertools import combinations
import json

from lab.ai4_chains import CASES
from lab.ai4_pro_adapter import local
from lab.ai4_pro_material import start, MAIN, add, E1, E2, F
from lab.ai4_questions import question
from lab.ai4_routes import route
from lab.ai4_safety import opened, sandbox
from vaks import ai3, continuity42 as old, progress42
from vaks.learning import require
from vaks.repair42 import original_read

PATCH = 'b1f84de70f88ca0158b64c5c6a0cf5958405d6f0'
EXTRA = '登记处同时规定，参加下一轮无提示新题须在周四前申请。'


def reader(p):
    """A scripted opportunity, not evidence of language understanding."""
    if 'actions' in p and EXTRA in p['materials']['C']['text']:
        tags = [t for t, v in p['materials'].items() if '教员说明' in v['text']]
        if not tags or 'propose' not in p['actions']:
            if 'search' in p['actions'] and not p['past_searches']:
                return dict(action='search', query=MAIN+'，教员说明和独立辨别。')
            return dict(action='skip', reason='找不到要求。')
        used = ['C', tags[0]]
        return dict(action='propose', idea='安排独立检验前，须先赶上无提示另测的报名。',
                    scope='下一轮独立检验。', risk='报名另有豁免。', check='报名何时截止？',
                    basis=dict(zip(used, ['登记条件。', '检验要求。'])),
                    uses={t: dict(role='依据', quote=p['materials'][t]['text']) for t in used})
    return local(p)


def collision():
    with sandbox() as s:
        start(s)
        with opened(s, write=True) as b:
            initial = old.organize(b, local, experimental=True)
        add(s, E1, E2)
        with opened(s, write=True) as b:
            amended = old.organize(b, local, experimental=True)
        s.put('second', F+EXTRA, project=MAIN)
        combined = old.ingest(s.notes, s.run, s.domain, s.domain, reader, experimental=True)
        review = combined['review']
        with opened(s) as b:
            with b._access():
                b._project()
                candidates = sorted(progress42.candidates(b))
                rev = b.seq
                receipt = progress42.openings(b)[rev]['outcome']
            raw = ai3.run(b, dict(operation='discover', revision=rev), reader)
            current = old.current(b, experimental=True)
        findings = raw.get('report', {}).get('findings', [])
        return dict(before=[[e['status'] for e in run['events']] for run in (initial, amended)],
                    changed=combined['sync']['changed'], eligible=candidates,
                    raw=[dict(kind=x['kind'], idea=x['review']['idea']) for x in findings],
                    raw_links=len(raw.get('links', [])), final=review['status'], opening=receipt,
                    actions=[row['status'] for row in review['events']],
                    calls={k: v['calls'] for k, v in review['cost']['stages'].items()},
                    visible=[x['proposal']['idea'] for x in current['items']])


def filter_probe(question_only):
    with sandbox() as s:
        s.put('base', '资料台存有名册。', project=MAIN)
        s.sync()
        s.put('one', '展台数目待确认。' if question_only else '展台数目另记。',
              **({'project': MAIN} if question_only else {}))
        rev = s.sync()['revision']
        def issue(p):
            return dict(action='question', idea='展台有多少？', quote='展台数目')
        with opened(s) as b:
            with b._access():
                b._project()
                candidates = sorted(progress42.candidates(b))
            report = ai3.run(b, dict(operation='discover', revision=rev), issue)
            return dict(progress=candidates, raw=report['status'],
                        kinds=[x['kind'] for x in report.get('report', {}).get('findings', [])])


def limit(n, width):
    with sandbox() as s:
        for i in range(n):
            s.put('page'+str(i), '纸'*(width-1)+str(i), project=MAIN)
        s.sync(bootstrap=True)
        with opened(s) as b:
            with b._access():
                b._project()
                scan = progress42.inspect_next(b, dict(project=MAIN, world='real'))
            try:
                got = original_read(b, scan)
                return dict(eligible=len(scan['members']), delivered=len(got['anchors']))
            except ValueError as exc:
                return dict(eligible=len(scan['members']), blocked=str(exc))


def wires(cases):
    paths = ['W+', 'Q', 'D']
    pairs = {a+'/'+b: 0 for a, b in combinations(paths, 2)}
    rows = []
    for case in cases:
        for side in (True, False):
            runs = {p: route(case, side, p, question) for p in paths}
            hashes = {}
            for path, v in runs.items():
                hashes[path] = [[r['packet_hash'], r['reply_hash']] for r in v['ledger']
                                if r['phase'].startswith('answer/')]
                require(len(hashes[path]) == 5, '旧版回放缺次。')
            for a, b in combinations(paths, 2):
                pairs[a+'/'+b] += sum(aa == bb for aa, bb in zip(hashes[a], hashes[b]))
            rows.append(dict(case=case.name, related=side, hashes=hashes,
                             before={p: {k: runs[p]['totals']['0'][k] for k in ('calls','input_bytes')}
                                     for p in paths}))
    return dict(equal_packet_and_reply=pairs, out_of=len(rows)*5, rows=rows)


def probe():
    return dict(base=PATCH, mode='offline-script', collision=collision(),
                question=filter_probe(True), unpartitioned=filter_probe(False),
                limits={f'{n}x{w}': limit(n, w) for n, w in ((1,640),(1,641),(8,4),(9,4))})


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--all-wires', action='store_true')
    args = parser.parse_args()
    result = probe()
    if args.all_wires:
        result['wires'] = wires(CASES)
    print(json.dumps(result, ensure_ascii=False, indent=2))
