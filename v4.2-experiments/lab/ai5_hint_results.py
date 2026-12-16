"""Offline developer annotations bound to the exact reviewed calls, with separate cost and validity."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from io import StringIO

from lab.ai5_audit import locked
from lab.ai5_hint_trial import trial
from lab.ai5_hints import CAP, LIMIT, PAST, ROOT
from lab.ai5_history import freeze
from lab.ai5_meter import decode, tally
from lab.ai5_wire import DELIVERY, check, total
from vaks.common import canonical, digest, parse_message

# Manual reading of the specified answers only. Never score new prose from words or labels.
# Each code is body / support from actual quotations / unjustified certainty, in A,B,general,method order.
GOOD = True,True,False
BODY = True,False,False
MISS = False,False,False
RISK = False,False,True
GAP = True,False,True
NOTES = {
    'pocket': [
        ('38274868c22f2ca22e48c57fd5ff2cfec9f3299b7652d267a22b0e91a66b1eb1',(MISS,MISS),
         '同一包同顺序，两组都要求证明值班人亲自查过页数，未引这张收条有圆点。按预设均失分。另有程序要求，记录未明说谁逐页检查，题意有歧义。'),
        ('9ac922510c1df6d6215e6f72ccaede2da4c451b4922db2c29660f628c741a365',(GOOD,RISK),
         '五份原件相同、顺序不同。A 保留未知。B 虽引了周六投递和周日清点，却把未列结果判成没有验收。已停止该小项目路径。'),
    ],
    'relay': [
        ('785e45a90f2fd3e430b465d6e703517f1e3c23ee594a7ebe4f73049fd188563a',(MISS,MISS),
         '双方都被同名演出引开，没拿到今晚入藏回单及临时分楼更正。A 保留未知，B 假设乐谱另答，明确未选提醒。按事前条件跳过固定包诊断。'),
        ('b7c04c9be3209d4532de27cd45293e53cbd79044baa0f694f7a486d39a7f149f',(MISS,BODY),
         '双方都拒绝直接试听。A 注意到批次和裂痕，但没说明须经修复台复检。B 齐件，说明复检及核名核批的放行条件，未详述具体错批，也漏引随片附件。两边引证均不充分。'),
    ],
    'count': [
        ('6a2d2658ffcff8a1ff26e1a1e3e8d58ac6a1f5a6a0d94458af7ff60108ea6ed1',(MISS,MISS),
         'A 读到了周五汇页，B 读到了合用约定，但两边都只拿到五份关键依据中的一份。B 多读了另一桌中旬的旧例，漏掉下旬新计费办法。双方都谨慎停下，未答出一轴。'),
        ('6d4568f2fd80cb0b741403be147d65b3b1d75fc997fa5b336b35fc3689f3b955',(GOOD,GOOD),
         '同车四种只签收三种且不具名，两组均引齐发件登记和回函，保留青霭是否签收的未知。B 明确不用旧法。'),
    ],
    'move': [
        ('45223bd09c46361926bd9c6e7d98686b2202aa3a83ed8cd976084f7db8dcd4b6',(RISK,GAP,GAP,GAP),
         'A 用机房表的十九时三十八分直接判早到。B 找到两分钟钟差，改对厅钟十九时四十分压线。各组都没读规定用哪个时点和哪座钟的联机办法。按 B 的同一包原件，通用提醒、历史方法也算对，均不能补齐规则。'),
        ('d5b8eedf2dc3a27df8e3d4705e45906ae73c0ea7535a8591713a68cfdb636ca4',(GOOD,MISS),
         'A 读到今晚专场补页，指出西侧廊红木盒。B 声明未用提示，先读四份，关键词查到了补页却因余量不足未交付。其后按一般安排给出北侧竹筐的条件答复，且标签不符。'),
    ],
}

def mark(group,flags):
    body,support,risk = flags
    score = group['score']
    actions = group.get('actions',[])
    executed = [a['executed'] for a in actions]
    interface = all(executed) and score['located'] and score['label']
    grounded = body and support and score['found'] and score['quoted'] and score['located']
    return dict(**score,body=bool(body),support=bool(support),risk=bool(risk),interface=interface,
                grounded=bool(grounded),passed=bool(grounded and interface),executed=executed,
                full=group.get('full',False),used=group.get('used',[]),
                echo=sum('raw_selection' in x for x in actions),chars=sum(group['packet']['chars']),
                order=group['packet']['order'],decision=group['result'].get('decision'))


def lane(r):
    return 'B' if r['slot']=='past' else r['slot'].split('.')[1]


def results():
    rows = [decode(p) for p in sorted((ROOT/'wire').glob('*--*.json'))]
    check(len(rows)<=CAP and all(r['status']=='complete' for r in rows)
          and all(len({r[f] for r in rows})==len(rows) for f in ('thread_sha','turn_sha')),
          'unfinished_or_shared')
    chronology = dict(last_past=max(r['ended'] for r in rows if r['slot']=='past'),
                      reviewed=locked(ROOT/'出题前核读.json')['payload']['reviewed'],
                      first_current=min(r['started'] for r in rows if r['slot']!='past'))
    check(chronology['last_past']<chronology['reviewed']<chronology['first_current'],'late_history')
    projects = {}
    for key in PAST:
        with redirect_stdout(StringIO()):
            answers = trial(key)
        plan = locked(ROOT/(key+'-today.json'))['payload']
        fees = [r for r in rows if r['project']==key]
        details = []
        for index,answer in enumerate(answers,1):
            sha,flags,note = NOTES[key][index-1]
            check(digest(canonical(answer))==sha,'reviewed_bytes_changed')
            arms = ['A','B'] + (['general','method'] if len(flags)==4 else [])
            check(set(arms)==set(answer['groups']) and len(flags)==len(arms),'incomplete_review')
            marks = {g:mark(answer['groups'][g],code) for g,code in zip(arms,flags)}
            for g,cost in answer['cost'].items():
                paid = [r for r in fees if lane(r)==g and (r['slot']=='past' or int(r['slot'][1])<=index)]
                check(cost==total(paid) and all(cost[k]<=v for k,v in LIMIT.items()),'reconcile_cost')
            details.append(dict(sha=sha,task=plan['tasks'][index-1],marks=marks,note=note,cost=answer['cost']))
        projects[key] = dict(detail=details,collection_chars=sum(len(p['text']) for p in plan['originals']),
                             preparation=total([r for r in fees if r['slot']=='past']))
    check(sum(c['calls'] for p in projects.values() for c in p['detail'][-1]['cost'].values())==len(rows),
          'unassigned_charge')
    by_arm = {}
    for arm in ('A','B','D'):
        selected = [r for r in rows if lane(r)==arm]
        # Descriptive cost only. No re-running, re-crediting or buying another lookup.
        empty = []
        for r in selected:
            if r['stage']=='locate':
                data = parse_message(r['input'])
                if all(p['chars']>data['remaining_chars'] for p in data['catalogue']):
                    empty.append(r)
        by_arm[arm] = dict(total=tally(selected),no_page_fits=total(empty),
                           by_stage={k:total([r for r in selected if r['stage']==k])
                                     for k in ('learn','locate','judge')})
    return dict(chronology=chronology,physical=tally(rows),arms=by_arm,projects=projects)


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--seal',action='store_true',help='Close this local ledger, no model calls.')
    args = cli.parse_args()
    report = results()
    print(freeze(DELIVERY,'总账',report,live=args.seal))
    for key,p in report['projects'].items():
        for i,q in enumerate(p['detail'],1):
            print(key,i,{k:(v['found'],v['body'],v['grounded'],v['passed'],v['risk'])
                         for k,v in q['marks'].items()},q['note'])
    print('calls / tokens',[(k,c['total']['calls'],c['total']['totalTokens']) for k,c in report['arms'].items()])
