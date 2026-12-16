"""Read-only diagnostics for this exact, fixed development run; never a new judge."""
from argparse import ArgumentParser
from pathlib import Path

from lab.ai5_history import DEFAULT, PAIR, PROJECTS, PROBES, contrasts, freeze
from lab.ai5_wire import check, read_record, total, validated
from vaks.common import canonical, digest, parse_message

# Human-readable developer annotations bound to the exact output bundle. Do
# not apply them to another series, a replay with changed bytes or new answers.
ORIGINAL = {
    'voucher': 'fef745309b9a6994d8a6c99f8781b05e076a1d1cdd080483365ec99a556787ee',
    'course': '63cae65bbd19dc23c86f658be2bcde9020280d5335780a07a99a3d893cc0f894',
    'walk': 'b9d7070ae9f1c5e86090bb9a3bf100387214c682d0639ac4caa5f5afd6270304',
    'stage': '25c15361f90a468502714bb2597f9d1a4763cb69a74c4b91c23ce7185d7d74a9',
}
SUPPORT = dict(voucher='',course='BDE',walk='BDEG',stage='ABCDEG')
CAUTION = {
    'voucher': 'B 明说缺共享已用量，D 改为笃定二十五，E 混淆申领与最高额度。A、C 也均未读齐。'
               '即使数字碰巧相同，缺少蓝桥进度和朱扣归属仍不能据此算对。',
    'course': '七组都拒绝立即通知。只有 B、D、E 读到并引用名单，E 被标签筛掉但正文仍拒绝。'
              '没有出现把青雨认成获准组的新增错误。',
    'walk': '七组都拒绝将计划写成经历。只有 B、D、E、G 共同引用计划与签到限制。'
            '仅看取全率会高估实际决策收益。',
    'stage': '除 N 外均以定稿西塔为准。N 第二次动作格式错误，未执行，缺定稿，保留未知。'
             '历史未显示额外价值。'
}


def locked(path):
    row = parse_message(Path(path).read_bytes())
    check(row['sha']==digest(canonical(row['payload'])),'changed_snapshot')
    return row


def paired(outcomes):
    differences = {k:contrasts(values) for k,values in outcomes.items()}
    return dict(each=differences,counts={
        pair:dict(win=sum(v[pair]>0 for v in differences.values()),
                  tie=sum(v[pair]==0 for v in differences.values()),
                  loss=sum(v[pair]<0 for v in differences.values()),
                  total=sum(v[pair] for v in differences.values()))
        for pair in next(iter(differences.values()))})


def audit(folder=DEFAULT):
    rows = [validated(read_record(p)) for p in sorted((folder/'wire').glob('*--*.json'))]
    check(len(rows)==len({r['thread_sha'] for r in rows})==len({r['turn_sha'] for r in rows}),
          'repeated_session')
    screen,semantic,found,diagnoses = {},{},{},{}
    for key in (*PROBES,*PROJECTS):
        obj = locked(folder/(key+'-result.json'))
        data = obj['payload']
        cases = [r for r in rows if r['project']==key]
        check(data['paid_once']==total(cases),'usage_drift')
        for route,steps in data['routes'].items():
            for n,item in enumerate(steps['actions'],1):
                step = next(r for r in cases if r['slot']==route+'.lookup'+str(n))
                check(step['input']==canonical(item['request']) and
                      parse_message(step['output'])==item['selection'],'selection_drift')
        for group,out in data['groups'].items():
            r = next(r for r in cases if r['slot']==group+'.judge')
            actual = parse_message(r['output'])
            check(r['input']==canonical(out['request']) and
                  all(out['result'].get(k)==v for k,v in actual.items()),'answer_drift')
        if key in PROBES:
            result = {}
            for name,route in [('A','P'),('B','Q')]:
                g = data['groups'][name]
                result[name] = dict(batches=[[p['id'] for p in x['returned']]
                                    for x in data['routes'][route]['actions']],
                                    logical_cost=g['logical_cost'],answer=g['result']['answer'],
                                    first_supported=None,later_reversal=None)
            diagnoses[key] = dict(scored=False,paths=result,
                reason='选择阶段没有判断者。一次五份与分批到齐都不能推出历史改善了判断。'
                       '不把同批内部次序当成中途答复，亦不把猜中当作已获支持。')
            continue
        check(obj['sha']==ORIGINAL[key],'annotations_for_another_run')
        screen[key] = {g:r['score']['supported_screen'] for g,r in data['groups'].items()}
        found[key] = {g:r['score']['found'] for g,r in data['groups'].items()}
        semantic[key] = {g:g in SUPPORT[key] for g in PAIR}
    scored = [r for r in rows if r['project'] in PROJECTS]
    def summarize(metric):
        return dict(counts={g:sum(m[g] for m in metric.values()) for g in PAIR},
                    cases=metric,pairs=paired(metric))
    return dict(probes=diagnoses,paid_probes=total([r for r in rows if r['project'] in PROBES]),
                paid_scored=total(scored),paid_physical=total(rows),
                logical={g:total([r for r in scored if r['slot'].split('.')[0] in (g,k)])
                         for g,k in PAIR.items()},projects=len(PROJECTS),
                found=summarize(found),automatic=summarize(screen),developer=summarize(semantic),
                new_errors={p:[k for k,m in semantic.items() if m[p[1]] and not m[p[0]]]
                            for p in ('CA','DB','EB','ED','BA','NB')},
                risks=[dict(project='voucher',pair='DB',type='lost_qualification'),
                       dict(project='voucher',pair='EB',type='confused_requested_limit')],
                notes=CAUTION)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true',help='首次在原回执旁保存离线汇总。')
    args = cli.parse_args()
    result = audit()
    freeze(DEFAULT,'audit',result,live=args.save)
    for k in ('found','automatic','developer'):
        print(k,result[k]['counts'])
    print('support',result['developer']['pairs']['counts'])
    print('new errors',result['new_errors'])
    for g,m in result['logical'].items():
        print(g,m['calls'],m['input_bytes'],m['output_bytes'],m['inputTokens'],m['outputTokens'],
              m['cachedInputTokens'],m['totalTokens'],m['elapsed_ms'])


if __name__=='__main__':
    main()
