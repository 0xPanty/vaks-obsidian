"""Read-only replay of the public AI5 development calls. Never re-answer an old question."""
import json

from lab.ai4_safety import opened
from lab.ai5_active import BASE, GROUPS, screen, setup
from lab.ai5_audit import locked
from lab.ai5_forecast import TESTS
from lab.ai5_results import evaluate
from lab.ai5_run import load, project
from lab.ai5_wire import DELIVERY, check, read_record, validated
from vaks.common import canonical, digest, parse_message
from vaks.inquiry5 import search, snapshot
from vaks.lens42 import judge

SOURCE = DELIVERY.parents[1]/'vaks-obsidian-v4.2-ai5-20261216'/'AI5交付'
MANIFEST = 'c9c7a8da16a85f5e9c9fa71a459726916354d3f6280115f0fb6bd6770d926924'


def replay(*, repaired=True):
    raw = (SOURCE/'清单.json').read_bytes()
    check(digest(raw)==MANIFEST, 'archive_changed')
    files = {r['file']:r['sha256'] for r in parse_message(raw)['delivery']}

    def original(name):
        p = SOURCE/name
        check(digest(p.read_bytes())==files[name], 'archived_file_changed')
        return p

    prior = locked(original('逐项核读.json'))['payload']['active']
    cases = []
    for key,tasks in TESTS.items():
        paths = [original(f'主动/{key}-q{i}.json') for i in range(1,len(tasks)+1)]
        book = locked(original(f'主动/{key}-set.json'))['payload']
        check(dict(**evaluate(key,paths,GROUPS),logical=book['logical'],original=book['physical'])
              ==prior[key], 'old_marks_changed')
        grant,notes = setup(key)
        with project() as s:
            load(s,grant,notes)
            s.sync()
            with opened(s) as b:
                ctx = snapshot(b,grant,experimental=True)
                for i,(task,path) in enumerate(zip(tasks,paths),1):
                    old = locked(path)['payload']
                    def read(label,data):
                        stage = 'source' if label.startswith('lookup') else arm
                        slot = f'q{i}.{stage}.{label}'
                        row = validated(read_record(original(f'主动/wire/{key}--{slot}.json')))
                        check(row['input']==canonical(data) and row['slot']==slot and row['project']==key,
                              'different_request')
                        return parse_message(row['output'])
                    pack = search(b,ctx,task.ask,read,budget=BASE)
                    check(pack.route==old['route'],'old_route_changed')
                    scores = {}
                    for arm,v in old['groups'].items():
                        result = judge(read,pack.pages,task.ask,history=v['request'].get('fallible_history',''))
                        check(result['result']==v['result'] and screen(task,result)==v['score'],'old_score_changed')
                        mark = prior[key]['detail'][i-1]['groups'][arm]
                        scores[arm] = dict(**v['score'],body=mark['body'],strict=mark['strict'],
                                           actual=mark['decision'],expected=task.verdict)
                    row = dict(key=key,number=i,actions=pack.route['actions'],old=scores)
                    if repaired:
                        fixed = search(b,ctx,task.ask,read,budget=BASE,allow_echo=True)
                        row.update(fixed_actions=fixed.route['actions'],
                                   found_after=set(task.required)<=set(fixed.route['packet']['order']),
                                   judgement_after='unchanged_input' if fixed.pages==pack.pages else 'not_run')
                    cases.append(row)
    return cases


if __name__=='__main__':
    print(json.dumps(replay(),ensure_ascii=False,indent=2))
