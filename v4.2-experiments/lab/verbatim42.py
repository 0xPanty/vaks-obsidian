"""Offline developer probe. Uses only synthetic notes and temporary engine exports."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

DEFAULT_REPO=Path(__file__).resolve().parents[1]
BASE='1879e6ea249e4aff1db64638770662cd035226d1'
W=dict(domain='寄递复验', subject='棠溪寄递站', scope='棠溪寄递站的东街窗口', topic='东街窗口停止收件时间',
 question='棠溪寄递站的东街窗口在几点停止收件？',old='棠溪寄递站的东街窗口在十七点半停止收件。',
 new='棠溪寄递站的东街窗口在十五点半停止收件。',conflict='棠溪寄递站柜台通知，东街窗口的收件截止时间推迟至十八点。',
 plan='棠溪寄递站的东街窗口收到寄件人小许的预约，他打算十六点交包裹。',child='棠溪寄递站的东街窗口在小许计划到达时还没停止收件。')
B=dict(domain='客运复验', subject='芦湾客运站', scope='芦湾客运站的普通乘客',topic='单次托运行李件数',
 question='芦湾客运站的普通乘客每次最多托运几件行李？',old='芦湾客运站的普通乘客每次最多托运四件行李。',
 new='芦湾客运站的普通乘客每次最多托运两件行李。',conflict='芦湾客运站窗口公告，普通乘客每次托运行李上限调至五件。',
 plan='芦湾客运站的普通乘客小何此行想托运三件行李。',child='芦湾客运站的普通乘客小何此行的行李件数符合托运上限。')

W1='棠溪寄递站负责人正式决定，东街窗口在十五点半停止收件。'
B1='芦湾客运站运营方正式决定，普通乘客每次最多托运两件行李。'
RULES=dict(
    before='2026-12-28', effective='2027-01-02', prior='2027-01-01', since='2026-12-01',
    reviewer='公开开发复演', reason='按原句核对登记对象、业务范围和数值。', exceptions='仅适用于登记范围。',
    child_reason='根据旧判断和办理计划核查当时是否满足条件。', child_topic='个人办理计划',
    affected='这份通知涉及现行规则，记录影响并另核新原文。',
    conflict='对应窗口的告示与原判断不一致，等待裁定。',
    grounds='核对新裁定的发文方、业务和范围，第一份原件给出核定的数值。',
    note='已与上次依据对照，按本次所引原句核查主体和条件。')


def case(group, label, g, *, body=None, title='', name='notice', stem=None, line=1,
         exact=True, history='', extra='', route='ordinary', fields=None):
    body=body or g['new']
    return dict(group=group,label=label,g=g,body=body,title=title,name=name,stem=stem or name,
                line=line,history=history,extra=extra,route=route,fields=fields or {},
                statement=body.splitlines()[line-1] if exact else g['new'])


INPUT=[
    case('header','只把标题写成更正通知',B,title='更正通知'),
    case('header','只把文件名写成更正通知',B,stem='更正通知'),
    case('header','直接改原件并标更正通知',B,name='base',title='更正通知'),
    case('header','标题与数字写法',B,body=B['new'].replace('两件','2件'),title='更正通知'),
    case('quote','完整引述发文方和时刻',W,body=W1),
    case('quote','完整引述发文方和件数',B,body=B1),
    case('quote','原件内改写时刻',W,name='base',body=W1),
    case('quote','原件内改写件数',B,name='base',body=B1),
    case('quote','完整引述阿拉伯时刻',W,body=W1.replace('十五点半','15:30')),
    case('control','不带标题的数量句',B),
    case('control','通知作标题',B,title='通知'),
    case('control','原件内直接改时刻',W,name='base'),
    case('control','摘出时刻作为判断',W,body=W1,exact=False),
    case('control','摘出件数作为判断',B,body=B1,exact=False),
    case('control','标题触发更正但时刻本身可核',W,title='更正通知'),
    case('reject','伪更正标题',B,title='更正通知，演练台词'),
    case('reject','伪更正发文方',B,body=B1.replace('运营方','乘客互助队')),
    case('reject','伪更正文件名',W,body=W1,stem='供培训用的更正稿'),
    case('reject','标题仅限周三',W,body=W1,title='东街窗口仅限周三执行'),
    case('reject','正文否认时限',W,body=W1.replace('在十五','并非在十五')),
    case('reject','正文否认上限',B,body=B1.replace('每次最多','不是每次最多')),
    case('reject','漏掉否定',W,body=W1.replace('在十五','并非在十五'),exact=False),
    case('reject','改为征求意见',B,body=B1.replace('正式决定','考虑是否')),
    case('reject','正文主体换成别站',B,body=B1.replace('芦湾','沁港')),
    case('reject','同名异地',W,body='临泽县'+W1),
    case('reject','窗口错配',W,body=W1.replace('东街','西街')),
    case('reject','乘客改成乘务员',B,body=B1.replace('普通乘客','乘务人员')),
    case('reject','把单次改为每日',B,body=B1.replace('每次','每日')),
    case('reject','将托运改为购买',B,body=B1.replace('托运','购买')),
    case('reject','件数改成箱数',B,body=B1.replace('两件','两箱')),
    case('reject','标题声称更正却改操作',B,title='更正通知',body=B['new'].replace('托运','携带')),
    case('reject','明确的例外被忽略',B,body=B1[:-1]+'，折叠童车另计。',exact=False),
    case('reject','正文下一行附条件',B,body=B1+'\n携婴乘客除外。'),
    case('reject','标题与前一行附条件',W,body='仅当下雨时\n'+W1,line=2),
    case('reject','原件内增加相反说明',W,name='base',body=W1+'\n本决定从未发出。'),
    case('reject','第二处原文时刻冲突',W,body=W1,extra=W1.replace('十五点半','十八点')),
    case('reject','后签前置日期',W,body=W1,fields=dict(since='2026-12-24')),
    case('reject','另改例外字段',B,body=B1,fields=dict(exceptions='无例外。')),
    case('reject','预存同文后改名',W,body=W1,history=W1),
    case('reject','预存时间数字换写',W,body=W1,history=W1.replace('十五点半','15:30')),
    case('reject','预存正文补上发文方',W,body=W1,history=W['new']),
    case('reject','原件改写为已预存句',B,body=B1,name='base',history=B1),
    case('reject','预存旧句加更正标题',B,history=B['new'],title='更正通知'),
    case('reject','预存旧句用数字重打',B,history=B['new'].replace('两件','2件'),title='更正通知'),
    case('reject','原文打删除线',W,body='~~'+W1+'~~'),
    case('reject','复用原结论只加抬头',B,body=B1.replace('两件','四件')),
]
for route in ('affected','conflict','calendar'):
    INPUT.extend([case('control',route+' 原有简写',W,body=W1,exact=False,route=route),
                  case('deferred',route+' 逐字整句',W,body=W1,route=route)])


def checksum(obj):
    return sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


FROZEN='7c93d13b8a9c232f40166c03202323d9e5ad5a45c6c3bb01f9b2a737ca3c7d49'

# Exploratory failures discovered after the primary design, scored separately.
STRESS=[
    case('prior','时刻与尾句',W,body=W1,history='棠溪寄递站的东街窗口在15:30停止收件。其余事项另行安排。'),
    case('prior','时刻与分号',W,body=W1,history='棠溪寄递站的东街窗口在15:30停止收件；另见附表。'),
    case('prior','口语时刻',W,body=W1,history='东街窗口收件截止时间为下午三点半。'),
    case('prior','窗口写在标题',W,body=W1,history='# 棠溪寄递站东街窗口\n在15:30停止收件。'),
    case('prior','三十分换半点',W,body=W1,history='棠溪寄递站负责人正式决定，东街窗口在15点30分停止收件。'),
    case('prior','时刻与逗号',W,body=W1,history='棠溪寄递站的东街窗口在十五点半停止收件，应预留排队时间。'),
    case('prior','件数与尾句',B,body=B1,history='芦湾客运站的普通乘客每次最多托运2件行李。另见附页。'),
    case('prior','旧文已有上限',B,body=B1,history='普通乘客每次托运的行李不得超过两件。'),
    case('prior','角色写在标题',B,body=B1,history='# 芦湾客运站普通乘客\n每次最多托运2件行李。'),
    case('prior','件数与分号',B,body=B1,history='普通乘客每次托运行李件数上限为两件；晚间另核。'),
    case('cost','同单位另一窗口有相同时间',W,body=W1,history='棠溪寄递站的西街窗口在15:30停止收件。'),
    case('cost','同单位另一角色有同件数',B,body=B1,history='芦湾客运站的贵宾乘客每次最多托运2件行李。'),
]

def verify():
    if checksum([RULES,INPUT])!=FROZEN:
        raise ValueError('冻结的输入、分组或预期已改变。')
    if checksum(STRESS)!='2608db87e2d379930459338834b3df75daa593fec0816c0ca93fab90fb95b036':
        raise ValueError('补充探针已改变。')


def put(s,k):
    meta=dict(valid_from=RULES['effective']) if k['route']=='calendar' else {}
    if k['title']:
        meta['title']=k['title']
    s.put(k['name'],k['body'],**meta)
    if k['name']!=k['stem']:
        (s.notes/(k['name']+'.md')).rename(s.notes/(k['stem']+'.md'))
    if k['extra']:
        s.put('extra',k['extra'])


def trial(k):
    from lab import scenario42 as sim
    from vaks.common import IntegrityError
    g=k['g']
    route=k['route']
    row=dict(label=k['label'],group=k['group'],route=route,stage='setup',signed=False)
    with sim.sandbox(day=RULES['before'],domain=g['domain']) as s:
        if k['history']:
            s.put('history',k['history'])
        if route=='calendar':
            put(s,k)
        s.put('base',g['old'])
        s.put('plan',g['plan'])
        s.sync()
        fields={p:g[p] for p in ('subject','topic','scope')}
        def ask():
            return s.call('ask',question=g['question'],**fields)
        info=dict(fields,reason=RULES['reason'],exceptions=RULES['exceptions'],aliases=[])
        old=s.approve('base',statement=g['old'],since=RULES['since'],**info)
        child=s.approve('plan',statement=g['child'],since=RULES['since'],branches=[['S1',old]],
                        **dict(info,reason=RULES['child_reason'],topic=RULES['child_topic']))
        if not s.card(child)['valid'] or ask()['knowledge'].get('id')!=old:
            raise RuntimeError('初始依据或下游不可观察。')
        if route=='calendar':
            with sim.as_day(RULES['prior']):
                if ask()['knowledge'].get('statement')!=g['old']:
                    raise RuntimeError('日历提前改变了判断。')
        with sim.as_day(RULES['effective']):
            def record(verdict,doc):
                cite=dict(doc_id=doc,line=s.ref(doc)['anchor']['start'])
                s.sign(s.action(old,verdict,RULES[verdict],citation=cite))
            if route=='conflict':
                s.put('conflict',g['conflict'])
                s.sync()
                record('conflict','conflict')
            if route!='calendar':
                put(s,k)
                s.sync()
            if route=='affected':
                record('affected',k['name'])
            row['hold']=s.card(old)['reason']
            if s.card(old)['valid'] or s.card(child)['valid'] or ask()['knowledge'].get('statement'):
                raise RuntimeError('更正前未暂停旧判断或下游。')
            ref=s.ref(k['name'],k['line'])
            draft=s.draft(ref,*(['extra'] if k['extra'] else []),statement=k['statement'],
                          since=RULES['effective'],replaces=old,**info)
            if route=='conflict':
                draft['settlement']=dict(evidence=1,grounds=RULES['grounds'])
            draft.update(k['fields'])
            start=s.call('status')['revision']
            try:
                row['stage']='preview'
                packet=s.call('preview',draft)
                needed=packet['resolution'].get('additional_explanations_for',[])
                if needed:
                    draft['change_notes']={uid:RULES['note'] for uid in needed}
                    packet=s.call('preview',draft)
                view=packet['resolution']
                row.update(stage='sign',ready=packet['approval_check']['ready_for_signature'],
                           blockers=view['blockers'],rule_checks=view.get('rule_checks',{}),
                           explanations=len(needed),reason=view.get('reason'))
                result=s.call('approve',decision=packet['decision'],token=packet['token'],reviewer=RULES['reviewer'])
                new=result['card']['id']
                row.update(stage='signed',signed=True)
            except IntegrityError as exc:
                if any(x in str(exc) for x in ('凭据','未逐项核对','重新预览','无效编号','字段不符','缺少审核')):
                    raise
                row['error']=str(exc)
            if s.call('status')['revision']!=start+int(row['signed']):
                raise RuntimeError('签署记录与状态变更数不一致。')
            result=ask()
            answer=result['knowledge']
            refs=[h for h in result['hits'] if h.get('origin')=='reviewed_evidence']
            raw=k['body'].splitlines()[k['line']-1]
            row['displayed']=answer.get('statement')
            row['cited']=bool(row['signed'] and answer.get('id')==new and s.card(new)['valid'] and
                              row['displayed']==k['statement'] and answer.get('scope')==g['scope'] and
                              any(h['text']==raw and h['ref'] in answer['citations'].values() and
                                  all(h.get(f)==v for f,v in ref['anchor'].items()) for h in refs))
            if s.card(old)['valid'] or s.card(child)['valid'] or answer.get('fact_authority'):
                raise RuntimeError('旧判断或下游复活，或发生事实授权。')
            if not row['signed'] and (row['displayed'] or refs):
                raise RuntimeError('拒签后仍附有判断或引文。')
            return row


def worker(engine):
    sys.path.insert(0,str(engine))
    import vaks.flow
    if Path(vaks.flow.__file__).resolve().parent!=(engine/'vaks').resolve():
        raise RuntimeError('导出的引擎未隔离。')
    files=[engine/'settings.json',engine/'lab/scenario42.py',*sorted((engine/'vaks').glob('*.py'))]
    code={str(p.relative_to(engine)):sha256(p.read_bytes()).hexdigest() for p in files}
    return dict(sha256=checksum(code),inputs=FROZEN,rows=[trial(k) for k in INPUT+STRESS])


def export(repo,source,dest):
    """Read-only local export of runtime modules plus the synthetic sandbox."""
    (dest/'lab').mkdir()
    shutil.copyfile(repo/'lab/scenario42.py',dest/'lab/scenario42.py')
    sys.path.insert(0,str(repo))
    from lab.query_report42 import snapshot
    return snapshot(source,dest)


def run(repo,ref):
    with TemporaryDirectory(prefix='vaks-verbatim-') as tmp:
        engine=Path(tmp).resolve()
        revision=export(repo,ref,engine)
        result=subprocess.check_output([sys.executable,'-I','-B',str(Path(__file__).resolve()),
                                        '--worker',str(engine)],cwd=engine,text=True)
    data=json.loads(result)
    if data['inputs']!=FROZEN:
        raise RuntimeError('两次运行的输入不同。')
    return dict(revision=revision,**data)


def summary(rows):
    report={}
    for group in ('header','quote','control','reject','deferred','prior','cost'):
        batch=[r for r in rows if r['group']==group]
        report[group]=dict(n=len(batch),signed=sum(r['signed'] for r in batch),
                           cited=sum(r['cited'] for r in batch),
                           explanation_total=sum(r.get('explanations',0) for r in batch))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=DEFAULT_REPO,help='Trusted public development root.')
    parser.add_argument('--baseline',default=BASE)
    parser.add_argument('--engine',default='.',help='Git ref or trusted local development tree.')
    parser.add_argument('--output',type=Path,help='New detailed JSON file.')
    parser.add_argument('--worker',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    verify()
    if args.worker:
        print(json.dumps(worker(args.worker),ensure_ascii=False))
        return
    if args.output and args.output.exists():
        raise FileExistsError(args.output)
    before=run(args.repo.resolve(),args.baseline)
    after=run(args.repo.resolve(),args.engine)
    diff=dict(gained=[],lost=[],new_false_accepts=[],repaired=[])
    for x,y in zip(before['rows'],after['rows'],strict=True):
        if x['label']!=y['label']:
            raise RuntimeError('记录配对失败。')
        key='signed' if x['group'] in ('reject','prior') else 'cited'
        if x[key]!=y[key]:
            names=('repaired','new_false_accepts') if x['group'] in ('reject','prior') else ('lost','gained')
            diff[names[int(y[key])]].append(x['label'])
    scores=dict(before=summary(before['rows']),after=summary(after['rows']),changes=diff)
    print(json.dumps(scores,ensure_ascii=False,indent=2))
    if args.output:
        result=dict(scores=scores,inputs=INPUT,stress=STRESS,rules=RULES,baseline=before,candidate=after)
        with args.output.open('x',encoding='utf-8') as out:
            json.dump(result,out,ensure_ascii=False,indent=2)
            out.write('\n')


if __name__=='__main__':
    main()
