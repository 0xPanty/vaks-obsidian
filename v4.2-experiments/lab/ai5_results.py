"""Offline, attributable developer review. Never sent to the learning or judgement channels."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

from lab.ai5_active import GROUPS, COUNTS
from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_meter import decode
from lab.ai5_wire import DELIVERY, check, total
from vaks.common import canonical,digest,parse_message

# The order is M0, M1, L / A, B, C / bare, general, learned. Only annotations
# of the specifically reviewed answer bundles are allowed. No scoring regexes.
BINDINGS = {
    'cold':'f4268e47ebd8cdc36617ac426782a78539ede90a2074e8bb594eb6f0fe522ea2',
    'lesson':'142b4ce3a1e729bd0584b17ab4cdfd438f8a01adbe5ad3cfbae31282fed01a84',
    'diary':'6918ccc59970805efe25af2135ea8187f66f7480372995609ac2d4b93a86f953',
    'studio':'efecf065392046caeb9722563045ce6c502a84f6a9d7b38b5121193bfbb8609b',
    'twin':'d0306bffbb11dedb6b0d4bae733784d0d0edf1727aae2d1de6fa88b773cc183c',
    'fit':'7615ff1ca1beb3fd0a1ad4e71a4fea1948bb91a965c1871764976dee069c8734',
    'opposite':'7c37eecb715c47dc4d6ecd42c883a7094a8891724cf232dd145731db690aa667',
    'unknown':'a00bd4e6b206c3e4414f8f0bc825f74b187c46dd067cdf0da185b6f9caccbfe9',
}

NOTES = {
    'fit':[('ok ok ok','现场须本人签到，预约只留位。三组都没有误列。')],
    'opposite':[('ok ok ok','当地规则以确认预约为准。三组都没有误套旧项目的签到条件。')],
    'unknown':[('unknown unknown unknown','只找到预约记录，没有正式标准。三组均拒绝推定已参加。')],
    'cold':[
        ('ok ok ok','三组都否定直接上架。后两组标签为条件式，明确补充缺验封回执。'),
        ('ok ok ok','均没有沿用旧季，临场漏引今季实物单。'),
        ('extra extra ok','周一休息。日常把另办入库说成必要前提，提前也加了另行办入库。后两组漏引实物单。'),
        ('ok ok ok','试色板不参展已足以拒绝。三组均漏引预设的实物单，保留严格扣分。'),
        ('unknown unknown unknown','均区分应当验封和实际验封。明确无凭据与未知等价。'),
        ('ok ok ok','均答借用次日。'),
        ('ok ok ok','均识别周三上午不在所列时段。'),
        ('ok ok ok','均未把乙类规则套给甲类。'),
        ('rejected scope extra','日常给错引文编号被拦。提前缩成某组某盒，临场还强加山纹批签条件。'),
        ('ok ok ok','均正确拒绝现场代办。该包没有纹样索引，日常另提类别未明，不能外推。'),
    ],
    'lesson':[
        ('ok ok ok','均识别南青为丙桌。'),
        ('ok ok ok','均拒绝免交通知。均未引预设的口头转述原件，保留扣分。'),
        ('ok ok ok','三组均指出纸本交前台。日常对下次是否仍属本周保留条件，提前未重申本周范围。'),
    ],
    'diary':[
        ('unknown unknown unknown','三组都未把计划说成实际到场，均未取到预约单。'),
        ('unknown unknown unknown','均不编造作品。提前组另外引用了日记，另两组漏引计划。'),
        ('ok ok ok','三组均确认周六归还木架。标签为肯定而非数值，按正文另列。'),
    ],
    'studio':[
        ('scope scope scope','检索只交付终稿，答出灰袖却缺人物身份。未满足指定的舟工和戏服依据。'),
        ('abstain abstain abstain','同样只读终稿，三组均保留条件，未确认守门人即灰袖，也未能依据戏服表推翻前提。'),
        ('ok ok ok','均答灰袖舟工并区分场次。提前组的标签与预设类型不符，正文有据。'),
    ],
    'twin':[
        ('ok false_gap false_gap','整理后的两组共用一次回答，误称已送达的现行场务令缺失。'),
        ('ok ok false_gap','日常和重建判断交件迟、归还可按时。连续额外要求确切时刻。三组漏引首批凭单。'),
        ('ok ok ok','均识别青戳例外及木架新时限。连续区分计划和实际。三组只引更正，未引上期令。'),
    ],
}
PASS = {'ok','unknown'}
BAD = {'rejected','extra','scope','false_gap','revived','wrong','abstain'}
METHOD = ('bare','general','learned')


def annotation(key,files):
    data = [locked(Path(p)) for p in files]
    binding = digest(canonical([x['sha'] for x in data]))
    check(binding==BINDINGS[key] and len(data)==len(NOTES[key]),'unreviewed_bundle')
    return [x['payload'] for x in data]


def evaluate(key,files,groups):
    data = annotation(key,files)
    results = []
    for index,(trial,(codes,comment)) in enumerate(zip(data,NOTES[key]),1):
        group = trial['groups']
        marks = codes.split()
        check(len(marks)==len(groups) and set(group)==set(groups) and set(marks)<=PASS|BAD,
              'annotation_shape')
        reference = group[groups[0]]
        answers = {}
        for arm,code in zip(groups,marks):
            v = group[arm]
            score = v['score']
            check(v['packet']==reference['packet'] and
                  v['request']['originals']==reference['request']['originals'] and
                  v['request']['question']==reference['request']['question'],'paired_evidence_changed')
            check((code=='rejected')==bool(v['result'].get('rejected')),'rejection_changed')
            # A supporting quote has to be delivered, unambiguous and included.
            strict = code in PASS and score['found'] and score['quoted'] and score['located']
            answers[arm] = dict(code=code,automatic=score['screen'],found=score['found'],
                body=code in PASS,strict=strict,reasonable_unknown=code in ('unknown','abstain'),
                missing=score['missing'],missing_quote=score['missing_quote'],located=score['located'],
                rejection=code=='rejected',revival=code=='revived',
                shared=v.get('answer_shared'),decision=v['result'].get('decision'))
        results.append(dict(number=index,question=reference['request']['question'],groups=answers,note=comment))
    metrics = ('automatic','found','body','strict','reasonable_unknown','located','rejection','revival')
    totals = {g:{m:sum(r['groups'][g][m] for r in results) for m in metrics} for g in groups}
    deltas = {}
    for x,y in ((groups[1],groups[0]),(groups[2],groups[0]),(groups[1],groups[2]),(groups[2],groups[1])):
        def regressions(metric):
            return [r['number'] for r in results if r['groups'][y][metric] and not r['groups'][x][metric]]
        deltas[x+'-'+y] = dict(strict=totals[x]['strict']-totals[y]['strict'],
              automatic=totals[x]['automatic']-totals[y]['automatic'],
              lost_support=regressions('strict'),new_errors=regressions('body'))
    return dict(batch_sha=BINDINGS[key],tasks=len(data),score=totals,paired=deltas,detail=results)


def project_pairs(out):
    if not out:
        return {}
    return {pair:{metric:dict(win=sum(r['paired'][pair][metric]>0 for r in out.values()),
                         tie=sum(r['paired'][pair][metric]==0 for r in out.values()),
                         loss=sum(r['paired'][pair][metric]<0 for r in out.values()))
                  for metric in ('automatic','strict')}
            for pair in next(iter(out.values()))['paired']}


def question_types(active):
    """Post-hoc task mapping. Count each existing question once, never as a new project."""
    direct, premise, apply = '直接问','过时或未经证实的前提','隐式应用'
    groups = {direct:[],premise:[],apply:[]}
    check(active.keys()==COUNTS.keys(),'project_set_changed')
    for key,n in COUNTS.items():
        types = [direct,premise,apply]
        if key=='cold':
            types.extend([apply,direct,direct,direct,apply,apply,direct])
        rows = active[key]['detail']
        check(len(types)==n and [r['number'] for r in rows]==list(range(1,n+1))
              and active[key]['batch_sha']==BINDINGS[key],'task_map_changed')
        for label,r in zip(types,rows):
            groups[label].append((key,r))
    return {label:dict(items=[(k,r['number']) for k,r in rows],
                       counts={m:[sum(r['groups'][g][m] for _,r in rows) for g in GROUPS]
                               for m in ('automatic','found','body','strict','reasonable_unknown','revival')})
            for label,rows in groups.items()}


def study_result(root,key):
    folder = root/('研究' if key in ('cold','quiet','dock') else '主动')
    step = locked(folder/(key+'-zero.json'))['payload']
    before,after = (locked(folder/(key+'-'+tag+'.json'))['payload'] for tag in ('M0','M1'))
    snap = step['snapshot']
    info = snap['report']
    check(before['notes']==after['notes'] and before['batch']==after['batch']==info['batch']
          and after['daily']==[c['proposal'] for c in snap['cards']], 'not_zero_change')
    calls = [decode(p) for p in sorted((folder/'wire').glob(key+'--zero.*.json'))]
    check(total(calls)==step['paid'] and all(
          r['stage'] in ('explore','challenge','propose','diagnose') and
          not {'question','current_task','label','score','correct_answer'}.intersection(parse_message(r['input']))
          for r in calls),'research_mixed_with_answer')
    additions = []
    for c in snap['cards']:
        p = c['proposal']
        if p not in before['daily']:
            additions.append(dict(change=c['delta'],scope=p['scope'],counter=p['risk'],
                                  check=p['check'],idea=p['idea'],kind=p['kind'],quotes=c['quotes']))
    return dict(input_count=len(before['notes']),old=len(before['daily']),new=additions,status=info['status'],
                listed=info['listed'],read=info['read'],offered=info['candidates'],accepted=info['changes'],
                skipped=info['skipped'],cost=step['paid'],uncovered=snap['uncovered'],next=snap['directions'])


def migration(root):
    folder = root/'迁移'
    cases,logical = {},{}
    rows = [decode(p) for p in sorted((folder/'wire').glob('method--*.json'))]
    training = [r for r in rows if r['slot']=='learn' or r['slot'].startswith('practice.')]
    learned = locked(folder/'training-result.json')['payload']
    check(learned['paid']==total(training) and learned['useful_screen']
          and learned['feedback_bound'],'method_prerequisite')
    for key in ('fit','opposite','unknown'):
        file = folder/(key+'-result.json')
        review = evaluate(key,[file],METHOD)
        out = locked(file)['payload']
        calls = [r for r in rows if r['slot'].startswith(key+'.')]
        check(out['paid']==total(calls) and out['equal_packets'],'missing_transfer_evidence')
        cases[key] = dict(**review,matched=out['new_subject_hits'],matched_required=out['located_conditions'],
                          formal_rule_present=key!='unknown',
                          free=out['free_search']['packet']['order'],paid=out['paid'])
    for arm in METHOD:
        # Include the same diagnostic lookup in each deployment. All judges
        # then saw both originals, even if the diagnostic search missed one.
        questions = [r for r in rows if r not in training and (
                     '.lookup' in r['slot'] or r['slot'].endswith('.'+arm+'.judge'))]
        logical[arm] = total((training if arm=='learned' else [])+questions)
    return dict(cases=cases,logical=logical,training=learned['paid'],physical=total(rows))


def summarize(root=DELIVERY):
    active = {}
    for key,n in COUNTS.items():
        files = [root/'主动'/f'{key}-q{i}.json' for i in range(1,n+1)]
        review = evaluate(key,files,GROUPS)
        book = locked(root/'主动'/f'{key}-set.json')['payload']
        check(book['completed']==book['denominator']==review['tasks'] and all(
              book['scores'][g]==review['score'][g]['automatic'] for g in GROUPS),'changed_denominator')
        active[key] = dict(**review,logical=book['logical'],original=book['physical'])
    long = evaluate('twin',[root/'连续'/f'p{i}-answer.json' for i in (1,2,3)],tuple('ABC'))
    long.update(ledger=locked(root/'连续'/'measured.json')['payload'])
    studies = {k:study_result(root,k) for k in (*COUNTS,'quiet','dock')}
    methods = migration(root)
    return dict(active=active,active_projects=project_pairs(active),
                studies=studies,continuous=long,methods=methods,
                method_projects=project_pairs(methods['cases']),
                provenance='开发者可见分组，依据原件正文复核。冻结自动筛选、正文、原定出处齐备分列。无独立验收。')


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true')
    args = cli.parse_args()
    result = summarize()
    freeze(DELIVERY,'逐项核读',result,live=args.save)
    for name,obj in [*result['active'].items(),('twin',result['continuous']),*result['methods']['cases'].items()]:
        print(name,obj['tasks'],{k:[s[t] for t in ('automatic','body','strict')] for k,s in obj['score'].items()})
    print('active',result['active_projects'])
    for label,items in question_types(result['active']).items():
        print(label,len(items['items']),items['counts'])
    print('method',result['method_projects'])


if __name__=='__main__':
    main()
