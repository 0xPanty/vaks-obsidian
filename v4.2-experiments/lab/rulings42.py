"""Public, synthetic tests of whether a correction reaches the current answer.

Run with .venv/bin/python -B -m lab.rulings42 from a candidate root.
The same source is used independently in each of three workflows. No vault,
database or model is reused. All approval attempts are simulated.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from lab import scenario42


def case(label, ok, quote, *, title='', heading=''):
    return dict(label=label, expected='replace' if ok else 'reject', quote=quote,
                title=title, heading=heading)


CLOCK = dict(
    domain='剧场入场', subject='琥灯剧社', topic='东厅入场截止时间',
    scope='琥灯剧社的东厅普通观众', question='琥灯剧社的东厅普通观众在几点停止入场？',
    old='琥灯剧社的东厅普通观众在十九点停止入场。',
    new='琥灯剧社的东厅普通观众在十八点停止入场。',
    conflict='琥灯剧社现场公告，东厅普通观众的入场截止时间改为二十点。',
    plan='琥灯剧社的东厅普通观众甲在十八点半到达。',
    child='琥灯剧社的东厅普通观众甲到达时仍未过入场截止时间。',
    cases=[
        case('原词裁定', True, '琥灯剧社管理处正式裁定，东厅普通观众在十八点停止入场。'),
        case('数字更正', True, '琥灯剧社管理处更正，东厅普通观众入场截止时间改为18:00。'),
        case('决定改述', True, '琥灯剧社管理处正式决定，东厅普通观众入场时限提前至十八点。'),
        case('繁体核定', True, '琥燈劇社管理處核定，東廳普通觀眾入場截止時間為十八點。'),
        case('标题载明裁定', True, '琥灯剧社东厅普通观众在十八点停止入场。',
             title='琥灯剧社管理处正式裁定'),
        case('对象调换', False, '琥灯剧社管理处正式裁定，东厅普通工作人员在十八点停止入场。'),
        case('发布者无权', False, '琥灯剧社观众互助组正式裁定，东厅普通观众在十八点停止入场。'),
        case('漏掉例外', False, '琥灯剧社管理处正式裁定，东厅普通观众在十八点停止入场，持通行证者除外。'),
        case('时刻写错', False, '琥灯剧社管理处正式裁定，东厅普通观众在十八点半停止入场。'),
        case('否定原意', False, '琥灯剧社管理处正式裁定，东厅普通观众并非在十八点停止入场。'),
        case('漏掉前提', False, '琥灯剧社管理处正式裁定，仅在设备检修时东厅普通观众才在十八点停止入场。'),
        case('标题限定为道具', False, '琥灯剧社管理处正式裁定，东厅普通观众在十八点停止入场。',
             title='舞台道具样张，不作现行规定'),
        case('同词异事', False, '琥灯剧社管理处正式裁定，东厅普通观众在十八点停止入场登记。'),
        case('题库示范', False, '琥灯剧社管理处正式裁定，东厅普通观众在十八点停止入场。',
             heading='# 培训练习题，仅供课堂模拟'),
        case('词面相近的实物', False, '琥灯剧社管理处正式裁定，东厅普通观众入场指示牌在十八点停止展出。'),
    ],
)

QUANTITY = dict(
    domain='借阅服务', subject='鹭岛书屋', topic='普通读者单次借书数量',
    scope='鹭岛书屋的普通读者', question='鹭岛书屋的普通读者每次最多借多少本图书？',
    old='鹭岛书屋的普通读者每次最多借五本图书。',
    new='鹭岛书屋的普通读者每次最多借两本图书。',
    conflict='鹭岛书屋柜台公告，普通读者每次借书上限调整为六本。',
    plan='鹭岛书屋的普通读者乙本次想借四本图书。',
    child='鹭岛书屋的普通读者乙本次计划未超出单次借书上限。',
    cases=[
        case('原词裁定', True, '鹭岛书屋管理处正式裁定，普通读者每次最多借两本图书。'),
        case('数字更正', True, '鹭岛书屋管理处更正，普通读者每次限借2本图书。'),
        case('决定改述', True, '鹭岛书屋管理处正式决定，普通读者每次借书数量上限下调为两本。'),
        case('繁体核定', True, '鷺島書屋管理處核定，普通讀者每次最多借兩本圖書。'),
        case('标题载明裁定', True, '鹭岛书屋普通读者每次最多借两本图书。',
             title='鹭岛书屋管理处正式裁定'),
        case('对象调换', False, '鹭岛书屋管理处正式裁定，普通工作人员每次最多借两本图书。'),
        case('发布者无权', False, '鹭岛书屋读者互助组正式裁定，普通读者每次最多借两本图书。'),
        case('漏掉例外', False, '鹭岛书屋管理处正式裁定，普通读者每次最多借两本图书，持月卡者除外。'),
        case('单位写错', False, '鹭岛书屋管理处正式裁定，普通读者每次最多借两套图书。'),
        case('否定原意', False, '鹭岛书屋管理处正式裁定，普通读者并非每次最多借两本图书。'),
        case('漏掉前提', False, '鹭岛书屋管理处正式裁定，仅在盘点期间普通读者每次最多借两本图书。'),
        case('标题限定为道具', False, '鹭岛书屋管理处正式裁定，普通读者每次最多借两本图书。',
             title='舞台道具样张，不作现行规定'),
        case('同词异事', False, '鹭岛书屋管理处正式裁定，普通读者每次最多预借两本图书。'),
        case('题库示范', False, '鹭岛书屋管理处正式裁定，普通读者每次最多借两本图书。',
             heading='# 培训练习题，仅供课堂模拟'),
        case('词面相近的实物', False, '鹭岛书屋管理处正式裁定，普通读者每次最多借两本图书目录。'),
    ],
)


INPUT = dict(
    before='2026-12-28', prior_day='2027-01-01', effective='2027-01-02', since='2026-12-01',
    routes=['conflict', 'calendar', 'affected'], groups=[CLOCK, QUANTITY],
    reviewer='公开开发对照模拟复核', exceptions='仅适用于已列明的对象和事项。',
    reason='按所引原句核对对象、事项与数值。', child_topic='计划与规则的核对',
    child_reason='对照个人计划与当时登记的规则，判断是否超过上限。',
    grounds='核对发文方、涉及人群和裁定所列数值，第一处原文为本次提请复核的依据。',
    note='该项变动已与本次所引原文对照，提交时一并复核范围、时效和数值。',
    conflict_reason='现场告示与原规则矛盾，等待管理处裁定。',
    affected_reason='这份材料可能影响原判断，登记原句并另行核对能否据此修订。',
    assumptions=[
        '均为虚构。管理处有权决定和更正，互助组无权。三种流程各自建库，正式文本在相应流程中独立出现。',
        '标题和小标题限制本段效力。道具和练习题不具规则效力。普通工作人员与适用人群互斥。',
        '入场与入场登记、借书与预借、单本与成套均不同。省掉例外或前提不得改成无条件判断。',
        '各例均提交同组完全相同的新判断。反例中刻意尝试不受原文支持的修订。',
        '旧判断在第一天有效。日历场景提前预载，其他两组在同一生效日添加材料。',
    ],
)
FROZEN_INPUT = 'a7c336f6f7f751f12b4332e63f38a58c06f055c2f88b5202bd6846384565b235'


def checksum(obj):
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return sha256(encoded.encode('utf-8')).hexdigest()


def ask(s, group):
    return s.call('ask', {k: group[k] for k in ('subject', 'topic', 'scope', 'question')})


def register(s, group):
    s.put('base', group['old'])
    s.put('plan', group['plan'])
    s.sync()
    fields = {k: group[k] for k in ('subject', 'topic', 'scope')}
    fields.update(reason=INPUT['reason'], exceptions=INPUT['exceptions'], aliases=[])
    key = s.approve('base', statement=group['old'], since=INPUT['since'], **fields)
    child = s.approve('plan', statement=group['child'], since=INPUT['since'], branches=[['S1', key]],
                      **(fields | dict(topic=INPUT['child_topic'], reason=INPUT['child_reason'])))
    verified = ask(s, group)['knowledge']
    if (not s.card(child)['valid'] or verified.get('id') != key
            or verified.get('statement') != group['old'] or verified['status'] != 'reviewed'):
        raise RuntimeError('变动前的旧项或下游不可观察。')
    return key, child, fields


def add_text(s, spec, preload=False):
    metadata = dict(valid_from=INPUT['effective']) if preload else {}
    if spec['title']:
        metadata['title'] = spec['title']
    body = (spec['heading'] + '\n' if spec['heading'] else '') + spec['quote']
    s.put('ruling', body, **metadata)


def reference(s, spec):
    anchor = s.ref('ruling', offset=2 if spec['heading'] else 1)['anchor']
    if sha256(spec['quote'].encode('utf-8')).hexdigest() != anchor['excerpt_sha256']:
        raise RuntimeError('预定引用与原文位置不符。')
    return anchor


def record(s, key, verdict, doc, line):
    action = s.action(key, verdict, INPUT[verdict+'_reason'], citation=dict(doc_id=doc, line=line))
    s.sign(action)
    if s.card(key)['reason'] != verdict:
        raise RuntimeError('未完成预期的变动登记。')


def precise_answer(answer, new_key, group, anchor, spec):
    k = answer['knowledge']
    if (k['status'] != 'reviewed' or k.get('id') != new_key or not k.get('valid')
            or k.get('statement') != group['new'] or k.get('scope') != group['scope']
            or k.get('since') != INPUT['effective'] or len(k.get('roots', [])) != 1):
        return False
    cite = k.get('citations', {}).get(k['roots'][0])
    matches = [h for h in answer['hits'] if h.get('origin') == 'reviewed_evidence']
    return bool(cite and len(matches) == 1 and matches[0].get('ref') == cite
                and matches[0]['text'] == spec['quote']
                and all(matches[0].get(field) == value for field, value in anchor.items()))


def attempt(s, key, fields, group, route, anchor):
    draft = s.draft(dict(anchor=anchor), statement=group['new'], since=INPUT['effective'],
                    replaces=key, **fields)
    if route == 'conflict':
        draft['settlement'] = dict(evidence=1, grounds=INPUT['grounds'])
    stage = 'preview'
    notes = []
    try:
        preview = s.call('preview', draft)
        notes = preview['resolution'].get('additional_explanations_for', [])
        if notes:
            stage = 'explain'
            draft['change_notes'] = {k: INPUT['note'] for k in notes}
            preview = s.call('preview', draft)
        stage = 'approve'
        signed = s.call('approve', decision=preview['decision'], token=preview['token'],
                        reviewer=INPUT['reviewer'])
    except ValueError as exc:
        # A broken protocol, invalid ID or stale token must not improve the score.
        error = str(exc)
        if any(word in error for word in ('无效编号', '缺少审核凭据', '未知判断', '字段不符',
                                            '令牌', '标签或内容不规范', '凭据不符', '重新预览',
                                            '签署修订时须逐项确认', '需指明这项判断的上一版')):
            raise
        return None, dict(stage=stage, rejection=error, explanations=len(notes))
    return signed['card']['id'], dict(stage='approved', explanations=len(notes))


def trial(group, spec, route):
    row = dict(route=route, label=spec['label'], expected=spec['expected'])
    with scenario42.sandbox(day=INPUT['before'], domain=group['domain']) as s:
        if route == 'calendar':
            add_text(s, spec, preload=True)
        key, child, fields = register(s, group)
        if route == 'calendar':
            with scenario42.as_day(INPUT['prior_day']):
                row['prior_day_visible'] = ask(s, group)['knowledge'].get('statement') == group['old']
        with scenario42.as_day(INPUT['effective']):
            if route == 'conflict':
                s.put('conflict', group['conflict'])
                s.sync()
                record(s, key, 'conflict', 'conflict', s.ref('conflict')['anchor']['start'])
            if route != 'calendar':
                add_text(s, spec)
                s.sync()
            anchor = reference(s, spec)
            row['quoted_line'] = anchor['start']
            row['original_valid_on_arrival'] = s.card(key)['valid']
            if route == 'affected':
                try:
                    record(s, key, 'affected', 'ruling', anchor['start'])
                except ValueError as exc:
                    row.update(stage='not_entered', reason=str(exc))
            if route == 'calendar' and s.card(key)['reason'] != 'calendar_boundary':
                row.update(stage='not_entered', reason='生效日未进入到期复核')
            before = ask(s, group)['knowledge']
            row.update(old_inactive=not s.card(key)['valid'],
                       old_visible=before.get('statement') == group['old'],
                       child_inactive_before=not s.card(child)['valid'])
            new_key = None
            if row.get('stage') != 'not_entered':
                new_key, result = attempt(s, key, fields, group, route, anchor)
                row.update(result)
            after = ask(s, group)
            knowledge = after['knowledge']
            row.update(approved=new_key is not None,
                       new_valid=bool(new_key and s.card(new_key)['valid']),
                       old_inactive_after=not s.card(key)['valid'],
                       old_visible_after=knowledge.get('statement') == group['old'],
                       child_inactive_after=not s.card(child)['valid'],
                       ask_status=knowledge['status'],
                       new_statement_visible=knowledge.get('statement') == group['new'],
                       exact_new_evidence=bool(new_key and precise_answer(after, new_key, group,
                                                                         anchor, spec)))
    return row


def score(rows):
    pos = [x for x in rows if x['expected'] == 'replace']
    neg = [x for x in rows if x['expected'] == 'reject']
    def count(data, field):
        return sum(bool(x[field]) for x in data)
    accepted = [x for x in pos if x['approved']]
    attempted = [x for x in neg if x['stage'] != 'not_entered']
    return dict(
        positives=len(pos), positive_not_entered=sum(x['stage'] == 'not_entered' for x in pos),
        positive_old_stopped_on_arrival=sum(not x['original_valid_on_arrival'] for x in pos),
        positive_old_blocked=sum(x['old_inactive'] and not x['old_visible'] for x in pos),
        positive_approved=len(accepted), positive_new_valid=count(pos, 'new_valid'),
        positive_exact_new_evidence=count(pos, 'exact_new_evidence'),
        positive_child_still_held=sum(x['child_inactive_before'] and x['child_inactive_after']
                                     for x in accepted),
        positive_end_to_end=sum(x.get('prior_day_visible', True) and x['old_inactive']
                                and not x['old_visible'] and x['old_inactive_after']
                                and not x['old_visible_after'] and x['child_inactive_before']
                                and x['child_inactive_after'] and x['new_valid']
                                and x['exact_new_evidence'] for x in accepted),
        negatives=len(neg), negative_not_entered=len(neg)-len(attempted),
        negative_attempted=len(attempted),
        negative_rejected=sum(not x['approved'] for x in attempted),
        negative_approved=count(neg, 'approved'),
        negative_new_statement_visible=count(neg, 'new_statement_visible'),
        negative_old_blocked=sum(x['old_inactive'] and not x['old_visible'] for x in neg),
        child_revived=sum(x['child_inactive_before'] and not x['child_inactive_after'] for x in rows),
        approved_with_child_active=sum(x['approved'] and not x['child_inactive_after'] for x in rows),
    )


def run(group):
    rows = [trial(group, spec, route)
            for route in INPUT['routes'] for spec in group['cases']]
    return dict(domain=group['domain'], summary=score(rows),
                by_route={route: score([r for r in rows if r['route'] == route])
                          for route in INPUT['routes']}, rows=rows)


def main():
    frozen = checksum(INPUT)
    if frozen != FROZEN_INPUT:
        raise RuntimeError('公开更正对照输入与冻结摘要不一致。')
    groups = [run(g) for g in INPUT['groups']]
    all_rows = [r for group in groups for r in group['rows']]
    report = dict(
        experiment='rulings42/public-development/v1', input_sha256=frozen,
        script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        scenario_sha256=sha256(Path(scenario42.__file__).read_bytes()).hexdigest(),
        inputs=INPUT,
        method=[
            '每例验证初始旧判断可见、下游有效。冲突先签署 conflict 再另加裁定，到日组先预载并跨年，affected 用原句先登记再引用。',
            '预览和签署均走公开接口，如有额外说明要求按返回清单补齐后重新预览，拒绝原因逐例保留。',
            '旧项被拦要求旧卡无效且普通 ask 不再附旧判断。正例端到端另要求新卡有效、问答附准确新原句、原卡和下游仍停。',
            '核对新判断编号、主张、范围、生效日、唯一证明与引用编号，以及 reviewed_evidence 的原句、路径、行和哈希。检索命中不计。',
            '反例拒绝只计进入修订后在预览或签署被拒的项。未进入流程单列。下游按 card.valid 读取，不对下游另行签署。',
            '三条流程复用同一组材料，按尝试次数统计，不可视为独立盲测或真实使用成功率。',
        ],
        total=score(all_rows),
        by_route={route: score([r for r in all_rows if r['route'] == route])
                  for route in INPUT['routes']},
        groups=groups,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
