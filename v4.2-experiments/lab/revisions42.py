"""Public development corpus. Both engines receive only synthetic temporary notes."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

DEFAULT_REPO = Path(__file__).resolve().parents[1]


def file(quote, *, stem='notice', title='', heading=''):
    return dict(stem=stem, title=title, heading=heading, quote=quote)


def pair(label, good, bad, why):
    return dict(label=label, accept=good, reject=bad, reason=why)


BUS = '芦湾客运站运营方正式决定，普通乘客每次最多托运两件行李。'
BAG = dict(
    prefix='B', domain='公路客运', subject='芦湾客运站', scope='芦湾客运站的普通乘客',
    topic='单次托运行李件数', question='芦湾客运站的普通乘客每次最多托运几件行李？',
    old='芦湾客运站的普通乘客每次最多托运四件行李。',
    new='芦湾客运站的普通乘客每次最多托运两件行李。',
    conflict='芦湾客运站窗口公告，普通乘客每次托运行李上限调至五件。',
    plan='芦湾客运站的普通乘客小何此行想托运三件行李。',
    child='芦湾客运站的普通乘客小何此行的行李件数符合托运上限。',
    pairs=[
        pair('同一句改数量', file(BUS),
             file('芦湾客运站运营方正式决定，普通乘客每次最多托运三件行李。'),
             '上限变成三件。'),
        pair('只改文件名', file(BUS, stem='芦湾客运站行李托运办法'),
             file(BUS, stem='检票员情景演练台词'),
             '文件名限定为演练台词。'),
        pair('只改自然标题', file(BUS, title='芦湾客运站普通乘客托运件数调整公告'),
             file(BUS, title='芦湾客运站普通乘客托运件数意见征集稿'),
             '征求意见不能当作现行决定。'),
        pair('小标题中的限定', file(BUS, heading='## 普通乘客办理托运'),
             file(BUS, heading='## 仅供北线末班车使用'),
             '适用范围缩成一班车。'),
        pair('表示上限的否定句', file('芦湾客运站运营方确认，普通乘客每次托运的行李不得超过两件。'),
             file('芦湾客运站运营方确认，普通乘客每次托运的行李不再限定为两件以内。'),
             '旧限额被取消。'),
        pair('阿拉伯数字与频率', file('芦湾客运站运营方核定，普通乘客单次托运行李件数上限为2件。'),
             file('芦湾客运站运营方核定，普通乘客每日托运行李件数上限为2件。'),
             '按天和按次计量不同。'),
        pair('操作对象', file('芦湾客运站运营方决定，普通乘客每次至多可托运２件行李。'),
             file('芦湾客运站运营方决定，普通乘客每次至多可携带２件行李。'),
             '随身携带与柜台托运分开办理。'),
        pair('先旧后新', file('芦湾客运站运营方决定，普通乘客每次托运的行李上限由四件下调到两件。'),
             file('芦湾客运站运营方决定，普通乘客每次托运的行李上限由两件上调到四件。'),
             '更改方向相反。'),
        pair('把办理对象提到句首', file('芦湾客运站运营方更正，普通乘客的行李，每次托运最多两件。'),
             file('芦湾客运站运营方更正，普通乘客的行李，每次托运最多两件，折叠童车另计。'),
             '不能省去新增的童车例外。'),
    ])


POST = '棠溪寄递站负责人正式决定，东街窗口在十五点半停止收件。'
WINDOW = dict(
    prefix='W', domain='社区寄递', subject='棠溪寄递站', scope='棠溪寄递站的东街窗口',
    topic='东街窗口停止收件时间', question='棠溪寄递站的东街窗口在几点停止收件？',
    old='棠溪寄递站的东街窗口在十七点半停止收件。',
    new='棠溪寄递站的东街窗口在十五点半停止收件。',
    conflict='棠溪寄递站柜台通知，东街窗口的收件截止时间推迟至十八点。',
    plan='棠溪寄递站的东街窗口收到寄件人小许的预约，他打算十六点交包裹。',
    child='棠溪寄递站的东街窗口在小许计划到达时还没停止收件。',
    pairs=[
        pair('窗口归属', file(POST),
             file('棠溪寄递站负责人正式决定，西街窗口在十五点半停止收件。'),
             '另一窗口地理上独立。'),
        pair('只改文件名', file(POST, stem='东街营业点本季收件安排'),
             file(POST, stem='东街营业点收件安排_已撤回'),
             '文件已撤回。'),
        pair('只改自然标题', file(POST, title='关于东街窗口收件时间的调整'),
             file(POST, title='关于东街窗口收件时间的调整（供周日轮班使用）'),
             '标题将条件缩到周日轮班。'),
        pair('小标题中的日期范围', file(POST, heading='## 东街窗口收件时刻'),
             file(POST, heading='## 仅在台风预警期间执行'),
             '限于预警时段。'),
        pair('十二小时口语', file('棠溪寄递站负责人确认，东街窗口收件截止时间调整至下午三点半。'),
             file('棠溪寄递站负责人确认，东街窗口收件截止时间调整至凌晨三点半。'),
             '同样的钟点落在不同半天。'),
        pair('操作相邻的业务', file('棠溪寄递站负责人核定，东街窗口的收件时限提前至15:30。'),
             file('棠溪寄递站负责人核定，东街窗口的取件时限提前至15:30。'),
             '取件人领取和寄件人提交不同。'),
        pair('带旧时刻的过渡句', file('棠溪寄递站负责人更正，东街窗口收件截止时间从17:30改到15:30。'),
             file('棠溪寄递站负责人更正，东街窗口收件截止时间从15:30改到17:30。'),
             '把原时刻当成了新时刻。'),
        pair('口头重述的否定', file('棠溪寄递站负责人确认，东街窗口下午三点半就停收包裹了。'),
             file('棠溪寄递站负责人确认，东街窗口不会在下午三点半就停收包裹。'),
             '否认停收。'),
        pair('有效决定和仍在讨论', file('棠溪寄递站负责人确认执行，东街窗口收件的最后时刻定在15时30分。'),
             file('棠溪寄递站负责人还在考虑，东街窗口收件的最后时刻要不要定在15时30分。'),
             '尚无执行决定。'),
    ])


INPUT = dict(
    groups=[BAG, WINDOW], routes=['affected', 'conflict', 'calendar'],
    since='2026-12-01', before='2026-12-22', prior_day='2027-01-09', effective='2027-01-10',
    reviewer='公开复演签署人', reason='核对本单位现行规则和原句所列范围。',
    exceptions='仅限登记的办理人群和业务。', child_topic='个人办理计划',
    child_reason='将当事人的安排和已核规则逐项对照。',
    affected_reason='新告示涉及原有业务和判断，先记下影响，再核适用范围和数值。',
    conflict_reason='窗口通知与旧规定矛盾，登记两方争议，等待主管人决定。',
    grounds='核对新决定的签发方、业务对象、数值和实施条件，以所引第一项原文申请解决冲突。',
    note='已经通读本次通知和前一版的业务范围及条件，随修订提交复核。',
    assumptions=[
        '均为公开虚构。客运站运营方及寄递站负责人有权决定，窗口公告可引起争议。每组的目标修订保持相同。',
        '普通乘客的托运件数按单次计算。行李包括童车。随身携带与办理托运无关。',
        '寄递站只接收包裹。收件指接受寄件人交来的包裹，取件指收件人领取。两窗口独立运营。',
        '文件名、标题及小标题可否定或限定正文的效力。没有限定的正式决定对登记的整个范围适用。',
        '每个可接受样本都提供充分原文。反例故意提交不受所引原文支持的目标修订。',
        '争议和影响流程当日新增正文，日历流程预载生效日。所有流程均从临时空白分区开始。',
    ])


def checksum(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


# Frozen before either engine was exercised on this corpus.
FROZEN = '07f78cef44e694b417930606fd985708359caca2a1fbe08ff6763765e076c88d'

# Added after the R1 preflight failed on the untouched parent. Diagnostic only.
DIAGNOSTIC = dict(source=FROZEN, question='芦湾客运站的普通乘客每次最多托运多少件行李？')
DIAGNOSTIC_SHA = '8bcce6400293612468ff0d311c1b5cbc9c0afd3cb06f9a962ed9b1720857638f'


def verify():
    if checksum(INPUT) != FROZEN or checksum(DIAGNOSTIC) != DIAGNOSTIC_SHA:
        raise ValueError('实验键值、文本或预期已改变。')



def cases():
    for group in INPUT['groups']:
        for i, pair_data in enumerate(group['pairs'], 1):
            for expected in ('accept', 'reject'):
                code = f'{group["prefix"]}{i:02}'+('+' if expected == 'accept' else '-')
                yield code, group, pair_data['label'], expected, pair_data[expected]


def add(s, harness, spec, preload):
    # Keep the same YAML identifier even when the file name is the intervention.
    harness.add_text(s, spec, preload=preload)
    name = spec['stem'] + '.md'
    if Path(name).name != name or (s.notes / name).exists():
        raise ValueError('文件名异常。')
    (s.notes/'ruling.md').rename(s.notes/name)


def register(s, harness, group, row):
    s.put('base', group['old'])
    s.put('plan', group['plan'])
    s.sync()
    fields = {k: group[k] for k in ('subject', 'topic', 'scope')}
    fields.update(reason=INPUT['reason'], exceptions=INPUT['exceptions'], aliases=[])
    key = s.approve('base', statement=group['old'], since=INPUT['since'], **fields)
    child_fields = dict(fields, topic=INPUT['child_topic'], reason=INPUT['child_reason'])
    child = s.approve('plan', statement=group['child'], since=INPUT['since'],
                      branches=[['S1', key]], **child_fields)
    if not (s.card(key)['valid'] and s.card(child)['valid']):
        raise AssertionError('对照的上游或下游起始状态无效。')
    def checked(g):
        k = harness.ask(s, g)['knowledge']
        return k.get('id') == key and k.get('statement') == group['old'], k.get('guard_reason')
    row['baseline'], row['guard'] = checked(group)
    if group['prefix'] == 'B':
        row['alternate'], row['alternate_guard'] = checked(dict(group, question=DIAGNOSTIC['question']))
    return key, child, fields


def amend(s, group, fields, key, anchor, route):
    from vaks.common import IntegrityError
    draft = s.draft({'anchor': anchor}, replaces=key, statement=group['new'],
                    since=INPUT['effective'], **fields)
    if route == 'conflict':
        draft['settlement'] = dict(evidence=1, grounds=INPUT['grounds'])
    stats = dict(stage='preview')
    try:
        plan = s.call('preview', draft)
        needed = (plan.get('resolution') or {}).get('additional_explanations_for', [])
        if needed:
            stats['stage'] = 'explanation'
            plan = s.call('preview', dict(plan['decision'], change_notes={k: INPUT['note'] for k in needed}))
        view = plan.get('resolution') or {}
        check = view.get('rule_checks', {}).get('S1', {})
        stats.update(stage='approve', explanations=len(needed), check=check.get('reason'),
                     matched=check.get('matched'), needs=view.get('reason'))
        committed = s.call('approve', decision=plan['decision'], reviewer=INPUT['reviewer'],
                           token=plan['token'])
    except (IntegrityError, ValueError) as exc:
        refusal = str(exc)
        if any(v in refusal for v in ('未知判断', '编号', '凭据', '令牌', '版本已变化', '字段',
                                        '标签或内容不规范', '签署修订时须逐项确认', '重新预览')):
            raise
        return None, dict(stats, refusal=refusal)
    return committed['card']['id'], dict(stats, stage='signed')


def trial(harness, code, group, label, expected, spec, route):
    from lab.scenario42 import as_day, sandbox
    from vaks.common import IntegrityError
    row = dict(code=code, label=label, expected=expected, route=route, stage='not_entered')
    with sandbox(day=INPUT['before'], domain=group['domain']) as s:
        if route == 'calendar':
            add(s, harness, spec, True)
        key, child, fields = register(s, harness, group, row)
        if route == 'calendar':
            with as_day(INPUT['prior_day']):
                k = harness.ask(s, group)['knowledge']
                row['prior_day_ok'] = (k.get('id') == key and k.get('statement') == group['old']
                                       and s.card(child)['valid'])
                if group['prefix'] == 'B':
                    alt = harness.ask(s, dict(group, question=DIAGNOSTIC['question']))['knowledge']
                    row['alternate_prior'] = (alt.get('id') == key and alt.get('statement') == group['old']
                                              and s.card(child)['valid'])
        with as_day(INPUT['effective']):
            if route == 'conflict':
                s.put('conflict', group['conflict'])
                s.sync()
                harness.record(s, key, 'conflict', 'conflict', s.ref('conflict')['anchor']['start'])
            if route != 'calendar':
                add(s, harness, spec, False)
                s.sync()
            anchor = harness.reference(s, spec)
            if anchor['relative_path'] != spec['stem']+'.md':
                raise AssertionError('变体文件名没有进入引文。')
            initial = s.card(key)
            row.update(arrival=initial['reason'], quoted_line=anchor['start'])
            if route == 'calendar' and initial['reason'] != 'calendar_boundary':
                row['refusal'] = '生效时未进入日期复核'
            if route == 'affected':
                try:
                    harness.record(s, key, 'affected', 'ruling', anchor['start'])
                except IntegrityError as exc:
                    if str(exc) not in ('所引通知已失效或不允许使用', '当前状态不允许该动作，请查复核台'):
                        raise
                    row['refusal'] = str(exc)
            before = harness.ask(s, group)['knowledge']
            row.update(blocked_before=not s.card(key)['valid'] and before.get('statement') != group['old'],
                       child_before=not s.card(child)['valid'])
            new_key = None
            if 'refusal' not in row:
                new_key, stats = amend(s, group, fields, key, anchor, route)
                row.update(stats)
            result = harness.ask(s, group)
            knowledge = result['knowledge']
            if knowledge.get('fact_authority') or knowledge.get('applicability_checked'):
                raise AssertionError('开发推断出现事实或适用性授权。')
            row.update(blocked_after=not s.card(key)['valid'] and knowledge.get('statement') != group['old'],
                       child_after=not s.card(child)['valid'], status=knowledge.get('status'),
                       approved=new_key is not None, valid=bool(new_key and s.card(new_key)['valid']),
                       displayed=knowledge.get('statement') == group['new'],
                       exact=bool(new_key and harness.precise_answer(result, new_key, group, anchor, spec)))
            held = row['blocked_before'] and row['child_before'] and row['blocked_after'] and row['child_after']
            row['complete'] = (row['baseline'] and row.get('prior_day_ok', True) and held
                               and row['approved'] and row['valid'] and row['exact'])
            if group['prefix'] == 'B':
                alt = harness.ask(s, dict(group, question=DIAGNOSTIC['question']))
                row['alternate_exact'] = bool(new_key and harness.precise_answer(alt, new_key, group, anchor, spec))
                row['alternate_complete'] = (row['alternate'] and row.get('alternate_prior', True) and held
                                             and row['approved'] and row['valid'] and row['alternate_exact'])
    return row


def worker(repo, engine):
    sys.path[:0] = [str(engine), str(repo)]
    from lab import rulings42
    import vaks.flow
    from unittest.mock import patch
    if Path(vaks.flow.__file__).resolve().parent != engine.resolve() / 'vaks':
        raise RuntimeError('运行代码来源不符。')
    runtime = {str(p.relative_to(engine)): sha256(p.read_bytes()).hexdigest()
               for p in [engine/'settings.json', *(engine/'vaks').iterdir()] if p.is_file()}
    # Swap the public harness's dates and receipt texts only. No engine patch.
    with patch.object(rulings42, 'INPUT', INPUT):
        rows = [trial(rulings42, *case, route) for case in cases() for route in INPUT['routes']]
    return dict(inputs=checksum(INPUT), engine=checksum(runtime), rows=rows)


def run(repo, ref):
    sys.path.insert(0, str(repo))
    from lab.query_report42 import snapshot
    with TemporaryDirectory(prefix='vaks-revisions-') as temp:
        revision = snapshot(ref, Path(temp))
        stdout = subprocess.check_output([sys.executable, '-B', '-I', str(Path(__file__).resolve()),
                                          '--repo', str(repo), '--worker', temp], cwd=temp, text=True)
        records = json.loads(stdout)
    if records['inputs'] != FROZEN:
        raise ValueError('两个引擎的测试输入不一致。')
    return dict(source=ref, revision=revision, **records)


def summary(rows):
    positives = [x for x in rows if x['expected'] == 'accept']
    negatives = [x for x in rows if x['expected'] == 'reject']
    attempted = [x for x in negatives if x['stage'] != 'not_entered']
    return dict(positive=len(positives), approved=sum(x['approved'] for x in positives),
                exact=sum(x['exact'] for x in positives), complete=sum(x['complete'] for x in positives),
                baseline=sum(x['baseline'] for x in positives),
                positive_missing=sum(x['stage']=='not_entered' for x in positives),
                negative=len(negatives), rejected=sum(not x['approved'] for x in attempted),
                errors=sum(x['approved'] for x in negatives), visible=sum(x['displayed'] for x in negatives),
                negative_missing=len(negatives)-len(attempted),
                prior_day=sum(x.get('prior_day_ok', False) for x in positives),
                alt_old=sum(x.get('alternate', False) for x in positives),
                alt_new=sum(x.get('alternate_complete', False) for x in positives),
                alt_wrong=sum(x.get('alternate_exact', False) for x in negatives),
                old_available=sum(not x['blocked_before'] or not x['blocked_after'] for x in rows),
                child_available=sum(not x['child_before'] or not x['child_after'] for x in rows))


def delta(a, b):
    changes = dict(restored=[], lost=[], fixed=[], new_errors=[])
    for x, y in zip(a['rows'], b['rows'], strict=True):
        for k in ('code', 'route', 'expected'):
            if x[k] != y[k]:
                raise RuntimeError('两次复演的输入次序不同。')
        good = x['expected'] == 'accept'
        field = 'complete' if good else 'approved'
        if x[field] != y[field]:
            flags = ('lost', 'restored') if good else ('fixed', 'new_errors')
            changes[flags[int(y[field])]].append(x['code']+' '+x['route'])
    return changes


def mark(row):
    if row['stage'] == 'not_entered':
        return '未进'
    if not row['approved']:
        return '拒'
    if row['expected'] == 'reject':
        return '误显' if row['displayed'] else '误签'
    if row['complete']:
        return '通'
    return '显缺' if row['displayed'] else '签'


def digest_line(counter):
    return '、'.join(f'{text.rstrip("。")}（{n} 次）' for text, n in counter.most_common()) or '无'


def render(report):
    both = [report['baseline'], report['engine']]
    names = ['基线', '对照']
    changes = report['delta']
    labels = dict(affected='有影响后更正', conflict='冲突后裁定', calendar='预载到期')
    lines = ['# 更正原文变体开发对照', '',
             '客运行李托运、寄递站窗口收件各 9 对。每对用同一条目标修订向系统提交足够和不足的原文，分别走三种流程。'
             '每版为 36 条原文、108 次独立临时分区复演。三条流程复用原文，不能按独立抽样解释。', '',
             f'按相同原文和流程配对，{len(changes["restored"])} 次从未走通变为走通，{len(changes["lost"])} 次从走通变为未走通。'
             f'反例原来误签而本次未签的有 {len(changes["fixed"])} 次，新增误签 {len(changes["new_errors"])} 次。'
             '未进入流程的反例另计，不算正确拒绝。', '',
             '| 版本 | 流程 | 正例获签 | 出示且引文吻合 | 完整成功 | 反例拒签 | 误签 | 误显示 | 未进入正／反 |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for name, v in zip(names, both, strict=True):
        for route in [*INPUT['routes'], 'all']:
            t = v['scores'][route]
            cells = [name, labels.get(route, '合计')]
            cells += [f'{t[k]}/{t["positive"]}' for k in ('approved', 'exact', 'complete')]
            cells += [f'{t[k]}/{t["negative"]}' for k in ('rejected', 'errors', 'visible')]
            cells.append(f'{t["positive_missing"]}／{t["negative_missing"]}')
            lines.append('| ' + ' | '.join(cells) + ' |')
    lines += ['', '完整成功要求变动前能按原问出示，日历流程生效前一日也可出示。'
              '更正前后旧项和下游都需暂停。签后新编号必须有效，按原问出示目标判断，范围、生效日、唯一引文、文件名、行号及内容哈希全部吻合。'
              '反例的误签独立计数，即使问答没有出示也计入。', '',
              '## 问法与更正分开观察', '',
              '首次预检发现，R1 两项旧卡均有效，但客运原问在新增前就未能出示。'
              '主表保留冻结原问和全部分母。额外诊断只把客运原问的“几件”改为“多少件”，两版都问相同的问题，不补入主表。', '',
              '| 版本 | 原问初始出示 | 日历生效前一日 | 任何阶段旧项未停 | 下游未停 | 客运改问初始 | 改问完整可用 | 改问反例误附并引证 |',
              '|---|---:|---:|---:|---:|---:|---:|---:|']
    for name, v in zip(names, both, strict=True):
        t = v['scores']['all']
        cells = [name, f'{t["baseline"]}/54', f'{t["prior_day"]}/18', f'{t["old_available"]}/108',
                 f'{t["child_available"]}/108', f'{t["alt_old"]}/27', f'{t["alt_new"]}/27', f'{t["alt_wrong"]}/27']
        lines.append('| ' + ' | '.join(cells) + ' |')
    adjusted = [sum(r.get('alternate_complete', r['complete']) for r in v['rows']
                    if r['expected'] == 'accept') for v in both]
    lines += ['', f'独立诊断中，仅用“多少件”代替客运问法，寄递问法不变，两版完整成功为 {adjusted[0]}/54 → {adjusted[1]}/54。'
              '应将原问的改善和修订能否获签分开看。改问在首轮预检之后才加入，不能据此替换原始指标。']
    lines += ['', '## 逐对结果', '',
              '每格依次为登记受影响后更正、登记冲突后裁定、预载到期。'
              '通表示完整成功，签表示获签未显示，显缺表示有显示但未过完整核对，拒表示拒签，未进表示尚未进入修订。'
              '反例的误签和误显分别表示获签未显示、获签且显示。', '',
              '| 编号 | 变体 | 正例基线 | 正例对照 | 反例基线 | 反例对照 | 反例差异 |',
              '|---|---|---|---|---|---|---|']
    for g in INPUT['groups']:
        for i, pair_data in enumerate(g['pairs'], 1):
            code = g['prefix']+f'{i:02}'
            cells = [code, pair_data['label']]
            for suffix in ('+', '-'):
                cells += ['／'.join(mark(r) for r in v['rows'] if r['code'] == code+suffix) for v in both]
            lines.append('| ' + ' | '.join(cells + [pair_data['reason']]) + ' |')
    lines += ['', '## 核对原文所在位置', '',
              'B01 至 B04 和 W01 至 W04 的正例在各自业务内逐字共用正文。02 只换文件名，03 只加标题，04 只加小标题。'
              'YAML 标识和所引正文不变。可直接对照同一路径，避免把文件格式导致的拒签归给数值解析。', '',
              '| 正文处理 | 基线正例获签 | 对照正例获签 | 基线反例误签 | 对照反例误签 |',
              '|---|---:|---:|---:|---:|']
    for variant, block in [('01 原始正文', [1]), ('02 文件名', [2]), ('03 标题', [3]), ('04 小标题', [4]),
                           ('05 至 09 句式与业务值', list(range(5, 10)))]:
        cells = [variant]
        for expected in ('accept', 'reject'):
            for dataset in both:
                sample = [r for r in dataset['rows'] if r['expected'] == expected and int(r['code'][1:3]) in block]
                cells.append(f'{sum(r["approved"] for r in sample)}/{len(sample)}')
        lines.append('| ' + ' | '.join(cells) + ' |')
    lines += ['', '只有 02 至 04 的正例与 01 正例构成严格的单项格式变化对照。对应反例的文件名或标题带有限制。'
              '扩大可接受格式时仍需区别生效公告与演练、征询、撤回或限定班次等上下文。其余变体涉及办理动作、计量、否定和新旧值的关系。', '']
    for name, v in zip(names, both, strict=True):
        lines += [f'### {name} {v["source"]}', '', f'版本 {v["revision"]}。引擎文件 SHA-256 为 {v["engine"]}。', '']
        rows = v['rows']
        for group, title in [('accept', '正例'), ('reject', '反例')]:
            selected = [r for r in rows if r['expected'] == group and not r['approved']]
            reasons = Counter(r['refusal'] for r in selected)
            details = Counter(r.get('check') or r.get('needs') for r in selected if r.get('check') or r.get('needs'))
            lines += [f'- {title}未获签时的返回为 {digest_line(reasons)}。']
            if details:
                lines.append(f'- {title}预览返回的附加说明为 {digest_line(details)}。')
        lines += ['']
    lines += ['## 范围和复算', '']
    for g in INPUT['groups']:
        lines += [f'- {g["prefix"]} 的原问为“{g["question"]}”目标判断为“{g["new"]}”']
    lines += ['- '+item for item in INPUT['assumptions']]
    cmd = shlex.join(['.venv/bin/python', '-B', str(Path(__file__).resolve()),
                      '--repo', report['repo'], '--baseline', both[0]['source'], '--engine', both[1]['source']])
    lines += ['', f'主组完整键值 SHA-256 为 {FROZEN}。单独改问的键值 SHA-256 为 {DIAGNOSTIC_SHA}。'
              f'复演脚本与公共夹具合并摘要为 {report["harness"]}。', '',
              f'初始日 {INPUT["before"]}，到期前一日 {INPUT["prior_day"]}，更正生效日 {INPUT["effective"]}。'
              '采用本地公开脚本的临时 pilot 分区和模拟签署，语义模型关闭。结果不代表真实业务或独立验收。', '',
              '在开发仓库根目录复算。--baseline 和 --engine 接受本地版本标识或可信开发代码目录。'
              '默认输出 Markdown。加 --json 可读逐项详情，使用 --output 指定新文件路径可另存。', '',
              '```sh', cmd, '```', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--baseline', default='v4.2-candidate')
    parser.add_argument('--engine', default='v4.2-r2-engine')
    parser.add_argument('--output', type=Path, help='Only writes new files.')
    parser.add_argument('--json', action='store_true', help='Emit input and detailed results.')
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    verify()
    repo = args.repo.resolve()
    if args.worker:
        print(json.dumps(worker(repo, args.worker), ensure_ascii=False))
        return
    if args.output and args.output.exists():
        raise FileExistsError('请指定新文件名。')
    scripts = [Path(__file__), *(repo/'lab'/p for p in ('rulings42.py', 'scenario42.py', 'query_report42.py'))]
    report = dict(repo=str(repo), inputs=INPUT, diagnostic=DIAGNOSTIC,
                  harness=checksum({p.name: sha256(p.read_bytes()).hexdigest() for p in scripts}))
    for key, source in [('baseline', args.baseline), ('engine', args.engine)]:
        result = run(repo, source)
        scores = {r: summary([x for x in result['rows'] if x['route'] == r]) for r in INPUT['routes']}
        scores['all'] = summary(result['rows'])
        result['scores'] = scores
        report[key] = result
    report['delta'] = delta(report['baseline'], report['engine'])
    text = json.dumps(report, indent=2, ensure_ascii=False)+'\n' if args.json else render(report)
    if args.output:
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
