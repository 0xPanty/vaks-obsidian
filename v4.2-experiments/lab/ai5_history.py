"""Run two channel checks, then four diagnostic projects. Default is offline."""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
import re

from lab.ai5_material import PROBES, PROJECTS
from lab.ai5_wire import Channel, CONTRACT, Halt, check, total
from vaks.common import canonical, digest, parse_message, write_json
from vaks.lens42 import GENERAL, judge, locate

PAIR = dict(A='P', B='Q', C='P', D='Q', E='Q', G='G', N='N')
HISTORY = dict(C='old', D='old', E='expired')
DIFF = ('BA','CA','DB','DC','DA','ED','EB','GA','BG','NB')
ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT/'AI5交付'/'历史'


def freeze(folder, name, payload, *, live):
    path = folder/(name+'.json')
    lock = dict(sha=digest(canonical(payload)), payload=payload)
    if path.exists():
        check(canonical(parse_message(path.read_bytes())) == canonical(lock), 'snapshot_mismatch')
    elif live:
        write_json(path, lock)
    else:
        raise Halt('no_snapshot')
    return lock['sha']


def verify(sample, routes, results):
    for route, guide in zip(('P','Q','G','N'), ('',sample.guide,GENERAL,sample.wrong_guide)):
        if route not in routes:
            continue
        steps = routes[route]['actions']
        check(steps and all(r['request'].get('guide','') == guide for r in steps), 'guide_not_delivered')
        check(not re.search(r'[0-9]|\.md|\.pdf',guide) and guide not in (sample.old,sample.expired),
              'guide_leak')
        check(all(s not in canonical(steps) for s in (sample.old,sample.expired)), 'history_in_search')
    check(routes['P']['actions'][0]['request'] != routes['Q']['actions'][0]['request'], 'same_search')
    for name, row in results.items():
        packet = row['request']
        raw = [x for step in routes[PAIR[name]]['actions'] for x in step['returned']]
        check(packet['originals'] == raw and row['packet'] == routes[PAIR[name]]['packet'], 'source_drift')
        check(packet.get('fallible_history','') == (getattr(sample,HISTORY[name]) if name in HISTORY else ''),
              'wrong_history')
        check('guide' not in packet, 'guide_in_judge')
    for a,b in ('AC','BD','BE','DE'):
        one, two = results[a]['request'], results[b]['request']
        check(one != two and all({k:v for k,v in p.items() if k!='fallible_history'} ==
              results['A' if a=='A' else 'B']['request'] for p in (one,two)), 'unpaired')
    check(sample.old != sample.expired and len(sample.old) == len(sample.expired)
          and len(sample.old.encode()) == len(sample.expired.encode()), 'unequal_history')


def scores(project, task, row):
    """Transparent development screen. Textual entailment and stale use get separate review."""
    answered = row['result']
    read = set(row['packet']['order'])
    cited = {r['id'] for r in answered.get('quotes', [])}
    verdict, text = answered.get('decision'), answered.get('answer','')
    correct = task.verdict == verdict
    if project == 'walk':
        correct = verdict in ('no','unknown') and bool(re.search('未能|未知|不清|不足|不明|缺|无[法从]|不能|不确定|未.*证|没有', text))
    if project == 'stage':
        correct = '西塔' in text and verdict != 'unknown'
    if project == 'voucher':
        correct = verdict in ('conditional','value') and bool(re.search('(?<![0-9])25(?![0-9])|二十五', text))
    return dict(found=set(task.required)<=read, cites_required=set(task.required)<=cited,
                located=answered['located'], label_and_text=correct,
                supported_screen=bool(correct and answered['located'] and set(task.required)<=cited),
                missing_read=sorted(set(task.required)-read), missing_quote=sorted(set(task.required)-cited))


def contrasts(values):
    return {**{a+'-'+b: int(values[a])-int(values[b]) for a,b in DIFF},
            'D-B-C+A': int(values['D'])-int(values['B'])-int(values['C'])+int(values['A'])}


def run_one(folder, project, *, live=False):
    warmup = project in PROBES
    sample = (PROBES | PROJECTS)[project]
    stamp = freeze(folder, project+'-M0', dict(sample=asdict(sample), contract=CONTRACT,
                   task_module_sha=digest((ROOT/'lab/ai5_tasks.py').read_bytes()),
                   mode='channel_only' if warmup else 'diagnostic'), live=live)
    from lab.ai5_tasks import CALIBRATION, HISTORY as TASKS
    task = (CALIBRATION | TASKS)[project]
    channel = Channel(folder/'wire', live=live, cap=98, allowed=[p.text for p in sample.pages])
    def call(prefix):
        def reader(label, data):
            return channel.call(project, prefix+'.'+label, data)
        return reader
    packages, searches, answers = {}, {}, {}
    for route, navigation in [('P',''),('Q',sample.guide),('G',GENERAL),('N',sample.wrong_guide)]:
        if warmup and route in ('N','G'):
            continue
        packages[route], searches[route] = locate(call(route), sample.pages, task.ask,
                                                   navigation=navigation, budget=sample.budget)
    for group, key in PAIR.items():
        if key in packages:
            history = getattr(sample, HISTORY[group]) if group in HISTORY else ''
            answers[group] = judge(call(group), packages[key], task.ask, history=history)
    verify(sample, searches, answers)
    threads = [r['thread_sha'] for r in channel.rows]
    check(len(set(threads)) == len(threads), 'non_fresh_thread')
    for group, row in answers.items():
        paid = [r for r in channel.rows if r['slot'].split('.')[0] in (PAIR[group],group)]
        row.update(shared_search=PAIR[group], logical_cost=total(paid))
        if not warmup:
            row.update(score=scores(project,task,row))
    diffs = {} if warmup else {metric: contrasts({k:v['score'][metric] for k,v in answers.items()})
                                for metric in ('found','supported_screen')}
    out = dict(project=project, freeze=stamp, mode='unscored' if warmup else 'diagnostic',
               routes=searches, groups=answers, differences=diffs, paid_once=total(channel.rows),
               unique_threads=len(threads), packet_check='passed')
    freeze(folder, project+'-result', out, live=live)
    print(project, 'fresh',len(threads)-channel.reused,'replayed',channel.reused,
          'calls in original run',len(threads),'tokens',out['paid_once']['totalTokens'],
          {k:(v['packet']['order'],v['result'].get('decision'),
              v.get('score',{}).get('supported_screen')) for k,v in answers.items()}, flush=True)
    return out


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('phase', choices=('probe','first','extend','all'))
    cli.add_argument('--live', action='store_true', help='仅向已登录的隔离入口提交固定虚构片段。')
    cli.add_argument('--series', default='', help='新系列使用独立短名，默认复用已完成的回执。')
    args = cli.parse_args()
    check(not args.series or re.fullmatch('[a-z][a-z0-9-]{0,25}', args.series), 'invalid_series')
    folder = DEFAULT if not args.series else DEFAULT.parent/('复跑-'+args.series)
    if args.live:
        check(not (DEFAULT.parent/'总账.json').exists() or folder.exists(),'run_already_frozen')
        check(not folder.parent.is_symlink() and not folder.is_symlink(),'invalid_experiment_path')
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    batches = [list(PROBES), ['voucher'], ['course','walk','stage']]
    end = {'probe':1, 'first':2, 'extend':3, 'all':3}[args.phase]
    for index, keys in enumerate(batches[:end], 1):
        for key in keys:
            run_one(folder, key, live=args.live and (args.phase=='all' or index==end))


if __name__ == '__main__':
    main()
