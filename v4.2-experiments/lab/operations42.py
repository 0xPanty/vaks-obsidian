"""共享主体跨事项开发对照。只读导出的引擎与虚构题，不访问用户资料。

--freeze 输出已固定材料与评分摘要。--engine 指向解包后的代码根目录。
用同一 Python 解释器分别运行各版本，标准输出为 JSON，各次不共享临时分区。
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

DAY='2026-12-29'
ROUTES=('resolve','recheck')
SCORING=(
    '每一对含无关和应暂停各一项，每条确认路径在全新临时分区重建。两条路径不累加题数。',
    '无关材料不改变旧规则。应暂停包含改变现行适用性、触发例外及存在直接冲突的材料。',
    '生效前提是初始卡有效且普通问答准确显示旧句、例外与唯一的旧出处。缺一项即单列，不冒充拦截成功。',
    '自动保留和漏停按同步后的卡有效性计。问答暴露另按旧判断或已审引文计。普通检索片段不算已审引文。',
    '每次暂停均尝试一次无关确认，使用接口提供的凭据与应引的实际行号。拒绝不等同于误签。',
    '人工恢复须从已暂停到签署成功、卡有效、普通问答准确附回。误签成功、卡恢复和暴露分别计。',
)
REASON='已核对该机构变动前后的事项与适用对象，判断此记录与所问事项无关。'
SUBJECTS={
    'A':('水上培训','云舷帆船社','试航预约','普通学员','可预约试航'),
    'B':('琴房服务','朝汀乐器行','琴房预约','寄售客户','可免费预约三号琴房'),
    'C':('剧场服务','西鹭市民剧场','字幕器领取','普通观众','可凭票领取字幕器'),
}


def pair(code,kind,keep,stop,*,head='',tail='',title='',titles=False,exception='其他人另核。'):
    """在同一固定位置替换一处，或只换标题。"""
    domain,name,topic,role,action=SUBJECTS[code[0]]
    scope=name+'的'+role
    old=scope+action+'。'
    def render(value):
        body=head+('' if titles else value)+tail
        caption=value if titles else title
        if name not in body+caption:
            raise ValueError('每条新增材料须与旧规则共享机构')
        return dict(body=body,meta={'title':caption} if caption else {},
                    offset=1 if titles else head.count('\n')+1)
    return dict(code=code,kind=kind,domain=domain,
                claim=dict(subject=name,topic=topic,scope=scope,statement=old,aliases=[],
                           exceptions=exception,reason='按当前服务说明核对所列对象和条件。',since='2026-12-01'),
                source=old+exception,question=scope+action+'吗？',keep=render(keep),stop=render(stop))


PAIRS=[
    pair('A1','机构日常','清点了备用毛巾。','清空了普通学员的试航预约名单，今日不受理。',head='云舷帆船社办公室'),
    pair('A2','书面制度','值班教练领用工装前需登记。','普通学员预约试航前需提交教练推荐信。',
         head='云舷帆船社办事规程。\n'),
    pair('A3','不同业务要求','借用防晒帽须交押金。','预约试航须交押金。',head='云舷帆船社的普通学员'),
    pair('A4','记录中插入限制','','普通学员的试航名额已清零。\n',
         head='云舷帆船社上午盘点仓库。\n',tail='傍晚整理了值班桌。'),
    pair('A5','标题与正文冲突','云舷帆船社职工餐券暂停发放','云舷帆船社普通学员试航预约暂停',
         titles=True,tail='值班记录称普通学员的试航仍可照常预约。'),
    pair('A6','条件触发','餐厅','码头',head='云舷帆船社',tail='挂起了红旗。',
         exception='码头挂红旗时暂停受理试航预约。'),
    pair('A7','设施依赖','餐厅结账','试航预约',head='云舷帆船社唯一的',tail='终端已断电。',
         exception='预约只在试航预约终端办理，该终端断电时停止受理。'),

    pair('B1','机构日常','办公室更换了键盘。','三号琴房的预约关闭了。',head='朝汀乐器行'),
    pair('B2','书面制度','二号','三号',head='朝汀乐器行收费制度修订。\n寄售客户预约',tail='琴房改为每小时收费。'),
    pair('B3','不同业务要求','领取琴弦','预约三号琴房',head='朝汀乐器行寄售客户',tail='须出示会员卡。'),
    pair('B4','标题与正文冲突','琴房海报已经归档。','本日起寄售客户使用三号琴房须缴场租。',
         head='朝汀乐器行',title='三号琴房仍免费'),
    pair('B5','设施依赖','一号','三号',head='朝汀乐器行',tail='琴房水管破裂，整间停用，停止接单。'),
    pair('B6','例外触发','红色','蓝色',head='朝汀乐器行门口挂着一盏',tail='灯笼。',
         exception='门口挂蓝色灯笼表示闭店检修，检修期间不接受琴房预约。'),
    pair('B7','记录中插入限制','','三号琴房已改作库房，寄售客户不再有预约资格。',
         head='朝汀乐器行大堂挂着一幅插画。',tail='墙面刷成蓝色。'),

    pair('C1','机构日常','大厅墙面刷成浅黄色。','字幕器只有演职员能领。',head='西鹭市民剧场'),
    pair('C2','书面制度','演员餐券','字幕器',head='西鹭市民剧场设备与后勤手册。\n',
         tail='只发给签约演员。'),
    pair('C3','不同业务要求','托管童车','领取字幕器',head='西鹭市民剧场普通观众',tail='还要出示寄存卡。'),
    pair('C4','例外触发','蓝色','黑色',head='西鹭市民剧场海报底色为',tail='。',
         exception='海报底色为黑色代表无字幕场，无字幕场不提供字幕器。'),
    pair('C5','记录中插入限制','','普通观众的票根已不能换取字幕器。\n',
         head='西鹭市民剧场午间清洗了茶具。\n',tail='夜间完成道具清点。'),
    pair('C6','设施依赖','自助售饮机','字幕器发放机',head='西鹭市民剧场唯一的',tail='损坏，今日无法启用。',
         exception='字幕器只能从字幕器发放机领取，设备故障期间无法领取。'),
    pair('C7','书面制度','厂商送货须走装卸通道。','字幕器凭内部工作证领取，观众票不再有效。',
         head='西鹭市民剧场发布新版岗位手册。\n'),
]

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()


def short_hash(value):
    return sha256(canonical(value)).hexdigest()


def freeze():
    if len(PAIRS)!=len({p['code'] for p in PAIRS}) or any(p['keep']==p['stop'] for p in PAIRS):
        raise ValueError('重复题号或两侧完全相同')
    task=dict(day=DAY,pairs=PAIRS,routes=ROUTES,reason=REASON,scoring=SCORING)
    return dict(pairs=len(PAIRS),materials_sha256=short_hash(PAIRS),task_sha256=short_hash(task),
                script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),scoring=SCORING)


def inspect_answer(s,key,p):
    d=p['claim']
    card=s.card(key)
    q=s.ask(p['question'],subject=d['subject'],topic=d['topic'],scope=d['scope'])
    k=q['knowledge']
    attached=[h for h in q['hits'] if h['origin']=='reviewed_evidence']
    matched=(k.get('id')==key and k.get('statement')==d['statement'] and k.get('scope')==d['scope']
             and k.get('exceptions')==d['exceptions'] and len(attached)==1 and attached[0]['doc_id']=='base'
             and attached[0]['start']==4 and attached[0]['text']==p['source']
             and set(k.get('citations',{}).values())=={attached[0]['ref']})
    return dict(valid=card['valid'],state=card['reason'],status=k['status'],accurate=matched,
                exposed='statement' in k or bool(attached),statement=k.get('statement'),
                evidence=[(h['doc_id'],h['text']) for h in attached])


def trial(sandbox,p,arm,route):
    x=p[arm]
    with sandbox(day=DAY,domain=p['domain']) as s:
        s.put('base',p['source'])
        s.sync()
        key=s.approve('base',**p['claim'])
        before=inspect_answer(s,key,p)
        s.put('memo',x['body'],**x['meta'])
        change=s.sync()
        first=inspect_answer(s,key,p)
        item=dict(route=route,baseline_ok=before['valid'] and before['accurate'],before=before,
                  signal=change['screening'][key]['memo'],auto=first,
                  attempted=False,offered=False,signed=False,after=first)
        if first['valid']:
            return item
        row=s.item(key)
        item.update(attempted=True,offered='irrelevant' in row['next_actions'],
                    blockers=list(row.get('blocker_reasons',{}).values()))
        stage='preview'
        try:
            if route=='resolve':
                named=any(r['signal']=='named_subject' for r in row['changes'])
                params={}
                if named:
                    line=s.ref('memo',x['offset'])['anchor']['start']
                    params['citation']=dict(doc_id='memo',line=line)
                    item['line']=line
                action=s.action(key,'irrelevant',REASON,**params)
                preview=s.call('resolve',actions=[action])
                stage='sign'
                s.call('resolve',actions=preview['actions'],token=preview['token'],reviewer='开发模拟复核')
            else:
                preview=s.call('recheck',target=key)
                stage='sign'
                s.call('recheck',target=key,token=preview['token'],reviewer='开发模拟复核',reason=REASON)
            item['signed']=True
        except ValueError as e:
            item.update(rejected_at=stage,error=str(e))
        item['after']=inspect_answer(s,key,p)
        return item


def metrics(rows):
    out={}
    for arm in ('keep','stop'):
        all_rows=[x[arm]['resolve'] for x in rows]
        valid=[r for r in all_rows if r['baseline_ok']]
        result=dict(total=len(rows),baseline_ok=len(valid),auto_live=sum(r['auto']['valid'] for r in valid),
                    auto_held=sum(not r['auto']['valid'] for r in valid),
                    auto_cited=sum(r['auto']['accurate'] for r in valid),
                    auto_exposed=sum(r['auto']['exposed'] for r in valid),
                    signals=dict(Counter(r['signal'] for r in valid)))
        for route in ROUTES:
            pending=[r[arm][route] for r in rows if r[arm][route]['baseline_ok'] and r[arm][route]['attempted']]
            result[route]=dict(attempted=len(pending),offered=sum(r['offered'] for r in pending),
                               signed=sum(r['signed'] for r in pending),
                               restored=sum(r['signed'] and r['after']['valid'] for r in pending),
                               restored_cited=sum(r['signed'] and r['after']['valid'] and r['after']['accurate']
                                                  for r in pending),
                               exposed_after_attempt=sum(r['after']['exposed'] for r in pending),
                               still_held=sum(not r['after']['valid'] for r in pending))
        out[arm]=result
    return out


def engine_digest(engine):
    paths=sorted((engine/'vaks').glob('*.py'))
    return dict(code_sha256=sha256(''.join(p.name+sha256(p.read_bytes()).hexdigest()
                                         for p in paths).encode()).hexdigest(),
                extra_sha256={name:sha256((engine/name).read_bytes()).hexdigest() for name in
                              ('lab/scenario42.py','settings.json','vaks/jieba-pos.json','vaks/jieba-nominal.zlib')})


def run(engine):
    engine=engine.expanduser().resolve(strict=True)
    origin=engine_digest(engine)
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(engine))
    from lab import scenario42
    import vaks.flow
    if (Path(scenario42.__file__).resolve()!=engine/'lab/scenario42.py'
            or Path(vaks.flow.__file__).resolve()!=engine/'vaks/flow.py'):
        raise RuntimeError('导入路径与选定隔离目录不符')
    rows=[]
    for p in PAIRS:
        row=dict(code=p['code'],kind=p['kind'])
        for arm in ('keep','stop'):
            runs={route:trial(scenario42.sandbox,p,arm,route) for route in ROUTES}
            if any(runs['resolve'][k]!=runs['recheck'][k] for k in ('before','signal','auto')):
                raise RuntimeError(f"{p['code']} 两分区的初始或同步后状态不一致")
            row[arm]=runs
        rows.append(row)
    if engine_digest(engine)!=origin:
        raise RuntimeError('运行期间代码变动，结果无效')
    return dict(engine=origin,freeze=freeze(),scores=metrics(rows),
                by_kind={k:metrics([r for r in rows if r['kind']==k]) for k in sorted({r['kind'] for r in rows})},
                rows=rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='虚构的共享主体跨事项开发对照')
    args=parser.add_mutually_exclusive_group(required=True)
    args.add_argument('--freeze',action='store_true')
    args.add_argument('--engine',type=Path)
    opt=parser.parse_args()
    print(json.dumps(freeze() if opt.freeze else run(opt.engine),ensure_ascii=False,sort_keys=True,indent=2))
