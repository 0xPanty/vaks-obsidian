"""Reconcile receipts by physical attempt. Logical deployment comparisons stay separate."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict

from lab.ai5_audit import validated
from lab.ai5_history import freeze
from lab.ai5_wire import DELIVERY, CONTRACT, LIMITS, RUN_LIMIT, read_record, check, total, checked_text
from vaks.common import parse_message, canonical, digest


def tally(rows):
    """Unknown charges and unconfirmed turns are not zeroes."""
    ok = [r for r in rows if r['status']=='complete']
    pending = [r for r in rows if r['status']!='complete']
    amount = total(rows)
    if not rows:
        amount['amount'] = None
    return dict(**amount,confirmed=len(ok),confirmed_only=total(ok) if ok else None,
                uncertain=[dict(project=r['project'],slot=r['slot'],state=r['status'],
                                submitted=r['submitted'],input_bytes=r['input_bytes']) for r in pending],
                stages=dict(Counter(r['stage'] for r in rows)),
                unique_inputs=len({r['input_sha'] for r in rows if r['submitted']}))


def decode(path):
    row = read_record(path)
    check(path.name==row['project']+'--'+row['slot']+'.json' and row['contract']==CONTRACT,
          'contract_or_receipt_name_changed')
    check(row['input_sha']==digest(row['input']) and checked_text(row['input'])==row['input']
          and row['input_bytes']==len(row['input'].encode()),'receipt_input_changed')
    task = parse_message(row['input'])
    check(task['stage']==row['stage'] and canonical(task)==row['input'],'unrecognised_input')
    if row['status']=='complete':
        validated(row)
    else:
        check(row['status'] in ('started','sent','failed'),'unknown_call_status')
    return row


def logical_history(project,rows):
    from lab.ai5_history import PAIR,PROBES
    return {g:tally([r for r in rows if r['slot'].split('.')[0] in (g,route)])
            for g,route in PAIR.items() if project not in PROBES or g not in ('N','G')}


def measure(root=DELIVERY):
    layers,projects = defaultdict(list),defaultdict(list)
    seen,threads,turns = set(),set(),set()
    counts = Counter()
    storage = Counter()
    for path in sorted(root.glob('*/wire/*--*.json')):
        check(not path.is_symlink(),'invalid_receipt_file')
        row = decode(path)
        layer = path.parent.parent.name
        project = row['project']
        ident = (layer if layer.startswith('复跑-') else 'initial'),project,row['slot']
        check(ident not in seen,'repeated_slot')
        seen.add(ident)
        storage['wire_bytes'] += path.stat().st_size
        if row.get('thread_sha'):
            check(row['thread_sha'] not in threads,'thread_shared')
            threads.add(row['thread_sha'])
        if row.get('turn_sha'):
            check(row['turn_sha'] not in turns,'turn_shared')
            turns.add(row['turn_sha'])
        layers[layer].append(row)
        projects[project].append(row)
        if row['status']=='complete':
            reply = parse_message(row['output'])
            if row['stage']=='propose' and 'actions' in reply:
                counts['proposal_turns'] += 1
                counts['suggested_actions'] += len(reply['actions'])
                counts['next_questions'] += len(reply.get('next',[]))
                counts['no_action_turns'] += not reply['actions']
            if row['stage']=='judge':
                counts['answers_for_review'] += 1
    records = [r for rows in layers.values() for r in rows]
    check(len(records)<=RUN_LIMIT,'planning_limit_exceeded')
    for name,rows in projects.items():
        detail = tally(rows)
        check(len(rows)<=LIMITS['calls'] and detail['input_bytes']<=LIMITS['input_bytes']
              and (detail['output_bytes'] is None or detail['output_bytes']<=LIMITS['output_bytes']),
              'project_limit_exceeded')
    receipts = sorted(root.glob('*/*.json'))
    for p in receipts:
        if p.parent.name=='探针':
            continue
        data = parse_message(p.read_bytes())
        if set(data)=={'sha','payload'}:
            check(data['sha']==digest(canonical(data['payload'])),'invalid_experiment_snapshot')
            storage['derived_record_bytes'] += p.stat().st_size
    probe = decode(root/'探针'/'probe--one.json')
    attempts = parse_message((root/'探针'/'接通前记录.json').read_bytes())['attempts']
    before = [dict(provider=a['provider'],model=a.get('model'),result=a['result']
                   if type(a['result']) is str else 'see original',amount=a.get('amount'),usage=a.get('usage'),
                   attempted=a.get('inference_attempted',True)) for a in attempts]
    grouped = {name:tally(rows) for name,rows in projects.items()}
    raw_duplicates = defaultdict(list)
    for r in records:
        raw_duplicates[r['input_sha']].append([r['project'],r['slot']])
    return dict(contract=CONTRACT,limits=LIMITS,attempt_ceiling=RUN_LIMIT,
        physical=tally(records),thread_count=len(threads),turn_count=len(turns),
        remaining_attempts=RUN_LIMIT-len(records),layers={k:tally(v) for k,v in layers.items()},
        projects=grouped,history_independent={k:logical_history(k,[r for r in layers['历史'] if r['project']==k])
            for k in sorted({r['project'] for r in layers['历史']})},
        stages={stage:tally([r for r in records if r['stage']==stage])
                for stage in sorted({r['stage'] for r in records})},
        independent_equal_requests=[v for v in raw_duplicates.values() if len(v)>1],
        review=dict(**counts,human_minutes=None,human_cost=None,host_cpu_cost=None),
        storage=dict(storage),setup_excluded=dict(wire=tally([probe]),manual=before),
        notes=['物理账不重复计入回放或同一次共享检索。逻辑组另见各实验的全套记录。',
               '金额、人工时间、未完调用用量未知。两次 Factory 尝试为其他模型，未使用 Grok 或 Gemini。',
               '补读的模拟日历影响开始和结束标记，累计毫秒来自独立计时。'])


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--freeze',action='store_true',help='所有实验停止后才封存一次总表。')
    cli.add_argument('--check',action='store_true')
    a = cli.parse_args()
    out = measure()
    if a.freeze or a.check:
        freeze(DELIVERY,'总账',out,live=a.freeze)
    print('attempts',out['physical']['attempts'],'remaining',out['remaining_attempts'],
          'confirmed tokens',out['physical']['confirmed_only']['totalTokens'],
          'uncertain',out['physical']['uncertain'])
    for k,v in out['layers'].items():
        ok = v['confirmed_only'] or {}
        print(k,v['calls'],v['confirmed'],ok.get('inputTokens'),ok.get('outputTokens'),
              ok.get('cachedInputTokens'),ok.get('totalTokens'),ok.get('elapsed_ms'))


if __name__=='__main__':
    main()
