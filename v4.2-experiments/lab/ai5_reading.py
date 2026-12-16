"""Isolate delivery gains. No guides, old thoughts or scoring keys go to a judge."""
from pathlib import Path
from argparse import ArgumentParser

from lab.ai4_safety import opened, sandbox
from lab.ai5_history import freeze
from lab.ai5_wire import Channel, Unfinished, total
from vaks import progress42
from vaks.common import canonical, digest
from vaks.folio42 import Grant, Reading, catalogue
from vaks.lens42 import judge, fingerprint
from vaks.repair42 import original_read

PROJECT = '桐叶印台'
CASES = {
    'eight': ['展台备忘第'+str(i)+'页。' for i in range(7)]+['简章规定预约凭黄签入场。'],
    'nine': ['展台备忘第'+str(i)+'页。' for i in range(7)]+[
        '简章规定预约凭黄签入场。','补充通知，黄签仅限本部。分场须另外出示蓝章。'],
    'units': ['登记抄本'+str(i)+'，'+('画册由专人装箱。'*15) for i in range(5)]+[
        '简章规定预约凭黄签入场。','补充通知，黄签仅限本部。分场须另外出示蓝章。'],
    'long': ['档'*610+'本期分场凭黄签入场。附加限制，仍须另验蓝章。'],
    'table': ['分场入场表，签章单位为枚。\n\n| 场次 | 黄签 | 蓝章 |\n| --- | --- | --- |\n'
              +'| 日场 | 一 | 零 |\n'*44+'| 夜场 | 一 | 零 |\n\n脚注：夜场另有例外，必须追加蓝章一枚。'],
    'too_many': ['无关分台记录第'+str(i)+'项。' for i in range(25)]+['夜场另有例外，必须追加蓝章一枚。'],
}
CASES['long'][0] = CASES['long'][0].rjust(641,'档')
QUESTIONS = dict(nine='分场预约只有黄签，可入场吗？',units='分场预约只有黄签，可入场吗？',
                 long='分场只有黄签可入场吗？',table='夜场只有一枚黄签，可以入场吗？')
BUDGETS = {'same':Reading(packs=1), 'pages':Reading(), 'large':Reading(whole=2400)}


def legacy(b):
    with b._access():
        b._project()
        scan = progress42.inspect_next(b,dict(project=PROJECT,world='real'))
    try:
        got = original_read(b,scan)
        return dict(delivered=True, count=len(got['anchors']), bytes=got['cost'].get('control_bytes'))
    except ValueError as e:
        return dict(delivered=False, count=0, gap=str(e))


def measure(name, channel=None):
    with sandbox() as s:
        for i,t in enumerate(CASES[name]):
            s.put('s'+str(i).zfill(2),t,project=PROJECT)
        s.sync(bootstrap=True)
        with opened(s) as b:
            out = dict(ai4=legacy(b))
            with b._access():
                b._project()
                cat = catalogue(b,Grant(PROJECT))
            pages = tuple(v.page for v in cat.sheets)
            out['source'] = fingerprint(pages)
            originals = {}
            for label,budget in BUDGETS.items():
                groups, missing = budget.group(pages)
                bundle = [p for group in groups for p in group]
                complete = not missing and bool(bundle) and not cat.blocked and len(pages)==len(CASES[name])
                row = dict(complete=complete, omitted=missing, blocked=cat.blocked,
                           packs=[fingerprint(group) for group in groups], sent_to_model=False)
                out[label] = row
                if not (complete and channel and name in QUESTIONS):
                    continue
                packet = digest(canonical([p.public() for p in bundle]))
                if packet in originals:
                    row['shared_with'] = originals[packet]
                    continue
                originals[packet] = label
                def call(k,p):
                    return channel.call('length',name+'.'+label+'.'+k,p)
                b.confirm(cat.stamp)
                try:
                    response = judge(call,bundle,QUESTIONS[name],check=lambda:b.confirm(cat.stamp))
                except Unfinished:
                    if channel.live:
                        raise
                    rec = channel.rows[-1]
                    row.update(sent_to_model=None, submitted=rec['submitted'], terminal=False,
                               unresolved=rec['status'], input_sha=rec['input_sha'])
                    continue
                row.update(sent_to_model=True, response=response)
            return out


def main():
    cli = ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--live',action='store_true')
    mode.add_argument('--replay',action='store_true')
    mode.add_argument('--recover',action='store_true',help='只读原回执，另存未完标记和离线汇总。')
    args = cli.parse_args()
    folder = Path(__file__).resolve().parents[1]/'AI5交付'/'补读'
    channel = None
    if args.live or args.replay or args.recover:
        freeze(folder,'cases',dict(cases=CASES,questions=QUESTIONS),live=args.live)
        channel = Channel(folder/'wire',live=args.live,cap=6,allowed=[t for case in CASES.values() for t in case])
    results = {k:measure(k,channel) for k in CASES}
    if channel:
        complete = [r for r in channel.rows if r['status']=='complete']
        uncertain = len(channel.rows) - len(complete)
        name = 'partial' if uncertain else 'outcomes'
        freeze(folder,name,dict(records=results, paid=total(channel.rows),known=total(complete),
               unresolved=uncertain),live=args.live or args.recover)
        print('fresh',len(complete)-channel.reused,'replayed',channel.reused,
              'unresolved',uncertain, 'confirmed only',total(complete))
    for k,v in results.items():
        print(k, 'AI4', v['ai4']['delivered'], {key: row['complete'] for key,row in v.items() if key in BUDGETS},
              [row['response']['result'].get('answer','引文未通过') for row in v.values() if 'response' in row])


if __name__ == '__main__':
    main()
