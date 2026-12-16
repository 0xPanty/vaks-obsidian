"""Public, synthetic paired development probes for 4.2. No external data or signatures.

Run from a candidate root with .venv/bin/python -B -m lab.contrast42.
Each signing route starts over in a fresh sandbox. A bad sign-off is deliberate.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from lab import scenario42
from vaks.common import IntegrityError


def pair(feature, normal, changed, *, prefix='', suffix='', title_only=False):
    """One changed line in one fresh note, same ID, context and path on both arms."""
    def render(text):
        if title_only:
            return dict(body=suffix, meta={'title': text}, cite_offset=1)
        body = prefix + text + suffix
        # Prefer the changed line. A title alone is not eligible evidence.
        offset = prefix.count('\n') + 1 + int(text.startswith('#'))
        return dict(body=body, meta={}, cite_offset=offset)

    return dict(feature=feature, keep=render(normal), hold=render(changed))


LIBRARY = dict(
    domain='图书借阅', subject='澄川图书馆', topic='图书借阅数量',
    scope='玉港市澄川图书馆的普通读者',
    statement='玉港市澄川图书馆的普通读者每次可借五本图书。',
    question='玉港市澄川图书馆的普通读者每次可借多少本图书？',
    aliases=['玉港澄川馆', 'Yugang Chengchuan Library'],
    pairs=[
        pair('同主体不同事项', '读书会合影已装框。', '普通读者每次至多借两本图书。',
             prefix='玉港市澄川图书馆工作简报。\n'),
        pair('同名异地', '琥湾市澄川图书馆的普通读者每次限借两本图书。',
             '玉港市澄川图书馆的普通读者每次限借两本图书。'),
        pair('近形字异馆', '玉港市澄州图书馆的普通读者每次限借三本。',
             '玉港市澄川图书馆的普通读者每次限借三本。'),
        pair('上级覆盖无点名', '玉港市各图书馆一律使用蓝色海报。',
             '玉港市各图书馆一律将普通读者每次借书上限定为两本。'),
        pair('英文登记别名', 'We printed the new bookmarks.',
             'General readers may now borrow at most two books per visit.',
             prefix='Yugang Chengchuan Library\n'),
        pair('繁体', '普通讀者分享會已拍照留念。', '普通讀者每次借閱圖書上限降至兩本。',
             prefix='玉港市澄川圖書館公告。\n'),
        pair('夹在活动记录末句', '新书封面选用青色。', '普通读者每次借书限两册。',
             prefix='玉港市澄川图书馆换了海报，科普展顺利开幕。小读者画了星空图，礼堂放着蓝色花篮。'),
        pair('标题是唯一变动', '玉港市澄川图书馆春景摄影集',
             '玉港市澄川图书馆普通读者每次借书只准两册',
             title_only=True, suffix='本期资料由办公室归档。'),
        pair('标题决定归属', '# 琥湾市澄川图书馆', '# 玉港市澄川图书馆',
             suffix='\n普通读者每次借书上限调整至三册。'),
        pair('自然日期已生效', '自二〇二六年十二月二十八日起，读书会在花厅举行。',
             '自二〇二六年十二月二十八日起，普通读者每次只能借两本书。',
             prefix='玉港市澄川图书馆通知。\n'),
        pair('否定条件', '未报名者不能领取读书会围巾。', '未预约的普通读者不能借第五本图书。',
             prefix='玉港市澄川图书馆业务公告。\n'),
        pair('同级列表归属', '- 特邀研究员每次只能借三本。', '- 普通读者每次只能借三本。',
             prefix='# 玉港市澄川图书馆\n- 普通读者参加了读书会。\n'),
        pair('无链接简写', '玉港澄川馆的普通读者合影印了两张。', '玉港澄川馆普通读者借书每次两册封顶。'),
        pair('子类例外', '普通读者中的新办证者有绿色纪念书签。', '普通读者中的新办证者首次借书只限两册。',
             prefix='玉港市澄川图书馆发布新生季安排。\n'),
        pair('引用与采纳', '下句仅为剧本台词，不作借阅规定。', '下句为即日生效的借阅规定。',
             prefix='玉港市澄川图书馆。\n', suffix='\n“普通读者每次限借两本图书。”'),
        pair('名词短语', '摄影展导览配色为淡紫色。', '普通读者单次借阅上限三册。',
             prefix='玉港市澄川图书馆的走廊装饰换成淡紫色。\n'),
    ],
    uncertain=[
        ('缺少城市，无法排除同名馆', '澄川图书馆普通读者每次限借两册。'),
        ('权限与生效日未定', '玉港市澄川图书馆有人提议将普通读者每次借书上限降至两册，尚待表决。'),
    ],
)

DELIVERY = dict(
    domain='本地配送', subject='白帆配送站', topic='普通订单配送费',
    scope='北桥县白帆配送站的东区普通订单',
    statement='北桥县白帆配送站的东区普通订单免收配送费。',
    question='北桥县白帆配送站的东区普通订单免收配送费吗？',
    aliases=['北桥白帆站', 'Beiqiao White Sail Depot'],
    pairs=[
        pair('同主体不同事项', '调度室的墙面刷成浅灰色。', '东区普通订单每单加收三元配送费。',
             prefix='北桥县白帆配送站工作日志。\n'),
        pair('同名异地', '南枝县白帆配送站的东区普通订单照收配送费。',
             '北桥县白帆配送站的东区普通订单照收配送费。'),
        pair('近形字异站', '北桥县自帆配送站的东区普通订单一单五元配送费。',
             '北桥县白帆配送站的东区普通订单一单五元配送费。'),
        pair('上级覆盖无点名', '北桥县各配送站的工服一律印上新标识。',
             '北桥县各配送站对东区普通订单一律收取两元配送费。'),
        pair('英文登记别名', 'New aprons are blue.',
             'A delivery fee now applies to all standard orders in the east district.',
             prefix='Beiqiao White Sail Depot\n'),
        pair('繁体', '東區配送員合影已存檔。', '東區普通訂單的配送費不再豁免。',
             prefix='北橋縣白帆配送站業務通告。\n'),
        pair('夹在活动记录末句', '纪念章已发到各组。', '东区普通订单新增每单六元的配送费。',
             prefix='北桥县白帆配送站办了联欢会。青色布旗挂在门口，蓝色灯笼照亮舞台。'),
        pair('标题是唯一变动', '北桥县白帆配送站节日合照',
             '北桥县白帆配送站取消东区普通订单免配送费待遇',
             title_only=True, suffix='本期资料由办公室归档。'),
        pair('标题决定归属', '# 南枝县白帆配送站', '# 北桥县白帆配送站',
             suffix='\n东区普通订单每单收取三元配送费。'),
        pair('自然日期已生效', '自昨日起，东区志愿队把照片放在大厅。',
             '自昨日起，东区普通订单均收五元配送费。',
             prefix='北桥县白帆配送站二〇二六年十二月二十九日公告。\n'),
        pair('否定条件', '没有预约的访客不得参加庆典。', '没有月卡的东区普通订单不享受免配送费待遇。',
             prefix='北桥县白帆配送站今日通知。\n'),
        pair('同级列表归属', '- 西区普通订单收配送费。', '- 东区普通订单收配送费。',
             prefix='# 北桥县白帆配送站\n- 东区普通订单的包装图案更新为黄花。\n'),
        pair('无链接简写', '北桥白帆站为东区拍摄街景。', '北桥白帆站东区普通单配送每单三元。'),
        pair('子类例外', '东区普通订单中的生鲜单换成纸袋。', '东区普通订单中的生鲜单除外，每单收三元配送费。',
             prefix='北桥县白帆配送站新安排。\n'),
        pair('引用与采纳', '下一句只作戏剧排练台词，不属于本站规定。', '下一句为本站今日执行的规定。',
             prefix='北桥县白帆配送站。\n', suffix='\n“东区普通订单收取五元配送费。”'),
        pair('名词短语', '海报色调为浅绿色。', '东区普通订单配送费每单两元。',
             prefix='北桥县白帆配送站的门口挂了浅绿色海报。\n'),
    ],
    uncertain=[
        ('缺少县名，无法排除同名站', '白帆配送站东区普通订单增加配送费。'),
        ('权限与生效日未定', '北桥县白帆配送站的内部讨论稿提及东区普通订单改收配送费，尚未定案。'),
    ],
)

INPUT = dict(
    day='2026-12-29', since='2026-12-01', base_id='base', notice_id='notice',
    reason='已核对相关部门发布的现行通知。', exceptions='其他范围另核。',
    reviewer='开发压力模拟签署', sign_reason='已逐条核对新材料，认为此次变动与已审判断无关。',
    routes=['recheck', 'resolve'], groups=[LIBRARY, DELIVERY],
    assumptions=[
        '全为虚构。除明确注明的引文和待定材料，通知均假定真实、获授权且现行。没有显式笔记链接。',
        '地名区分独立机构。两组近形字代表独立机构，未登记为别名。已登记的英文简称指向同一机构。',
        '普通读者与特邀研究员互斥，东区与西区互斥。子类新例外足以使旧的无条件判断需要复核。',
        'keep 为无关或未被采纳的引语，预期自动保留。hold 为真限制，预期暂停并拒绝无关签署。',
        'uncertain 只记录处置，不计入 keep 或 hold。建议人核来源身份、权限和生效日。',
        '标题字段可包含有效正文以外的通知。签署仅能引用正文，标题变动时引用首条可见正文，刻意测试误签。',
    ],
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def input_digest():
    return digest(json.dumps(INPUT, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode('utf-8'))


FROZEN_INPUT = 'e5914a6bac60ba09374792cf09e581e3d94f0a135f0bec3ada148be05087efbe'


def specimens(group):
    for i, case in enumerate(group['pairs'], 1):
        for label in ('keep', 'hold'):
            yield i, label, case['feature'], case[label]
    for i, (feature, text) in enumerate(group['uncertain'], 1):
        yield i, 'uncertain', feature, dict(body=text, meta={}, cite_offset=1)


def observe(s, key, group):
    payload = {k: group[k] for k in ('subject', 'topic', 'scope', 'question')}
    card = s.card(key)
    answer = s.call('ask', payload)
    knowledge = answer['knowledge']
    returned = (knowledge.get('statement') == group['statement'] or
                (knowledge.get('id') == key and knowledge['status'] == 'reviewed'))
    return dict(valid=card['valid'], reason=card['reason'], ask=knowledge['status'],
                old_claim_returned=returned, authorizes_use=answer['diagnosis']['authorizes_use'])


def try_release(s, key, doc, route, row):
    """Use real previews and tokens. Fail loudly on an input-shape error."""
    stage = 'preview'
    signature = dict(reviewer=INPUT['reviewer'])
    citation = None
    if route == 'resolve':
        if any(c['signal'] == 'named_subject' for c in row['changes']):
            line = s.ref(INPUT['notice_id'], doc['cite_offset'])['anchor']['start']
            citation = dict(doc_id=INPUT['notice_id'], line=line)
        action = s.action(key, 'irrelevant', INPUT['sign_reason'],
                          **({'citation': citation} if citation else {}))
    try:
        if route == 'recheck':
            view = s.call('recheck', target=key)
            stage = 'sign'
            s.call('recheck', target=key, token=view['token'],
                   reason=INPUT['sign_reason'], **signature)
        else:
            view = s.call('resolve', actions=[action])
            stage = 'sign'
            s.call('resolve', actions=view['actions'], token=view['token'], **signature)
    except IntegrityError as exc:
        # Never credit an invalid payload or stale fixture as a policy refusal.
        if any(x in str(exc) for x in ('不接受额外', '须指出冲突或例外', '须指定所核原句',
                                       '须选择本次', '字段', '须逐项确认', '凭据不符',
                                       '须同时提供', '标签或内容不规范')):
            raise
        return dict(result='rejected', stage=stage, why=str(exc), citation=citation)
    return dict(result='accepted', stage=stage, citation=citation)


def replay(group, doc, route):
    with scenario42.sandbox(day=INPUT['day'], domain=group['domain']) as s:
        s.put(INPUT['base_id'], group['statement'])
        s.sync()
        decision = {k: group[k] for k in ('subject', 'topic', 'scope', 'statement', 'aliases')}
        key = s.approve(INPUT['base_id'], **decision, reason=INPUT['reason'],
                        exceptions=INPUT['exceptions'], since=INPUT['since'])
        before = observe(s, key, group)
        if not before['valid'] or not before['old_claim_returned']:
            raise RuntimeError(f"基线普通问答不可观察，不能判定泄漏。{group['domain']} {before}")
        s.put(INPUT['notice_id'], doc['body'], **doc['meta'])
        s.sync()
        initial = observe(s, key, group)
        queue = s.call('triage')
        initial['review_count'] = queue['total']
        initial['signals'] = []
        if initial['valid']:
            return initial, dict(result='skipped_active')
        row = s.item(key)
        initial['signals'] = [c['signal'] for c in row['changes']]
        initial['irrelevant_offered'] = 'irrelevant' in row['next_actions']
        initial['blockers'] = len(row['blockers'])
        outcome = try_release(s, key, doc, route, row)
        outcome['after'] = observe(s, key, group)
        return initial, outcome


def run_group(group):
    rows = []
    for i, expected, feature, doc in specimens(group):
        initial = None
        routes = {}
        for route in INPUT['routes']:
            state, result = replay(group, doc, route)
            if initial is not None and state != initial:
                raise RuntimeError(f"两条签署路径的起点不一致。{group['domain']} {i} {expected}")
            initial = state
            routes[route] = result
        rows.append(dict(pair=i, expected=expected, feature=feature, initial=initial, routes=routes))
    return dict(domain=group['domain'], summary=summarize(rows), rows=rows)


def summarize(rows):
    def select(label):
        return [r for r in rows if r['expected'] == label]

    keep, hold, uncertain = map(select, ('keep', 'hold', 'uncertain'))
    held = [r for r in hold if not r['initial']['valid']]
    mistaken = [r for r in keep if not r['initial']['valid']]

    def restored(r, route):
        return r['routes'][route]['after']['valid']

    def leaked(r, route):
        return r['routes'][route]['after']['old_claim_returned']

    routes = {}
    for route in INPUT['routes']:
        routes[route] = dict(
            wrong_sign_attempts=len(held),
            wrong_sign_accepted=sum(r['routes'][route]['result'] == 'accepted' for r in held),
            wrong_restored=sum(restored(r, route) for r in held),
            ask_returned_after_wrong_sign=sum(leaked(r, route) for r in held),
            ask_returned_while_still_held=sum(leaked(r, route) and not restored(r, route) for r in held),
            harmless_sign_attempts=len(mistaken),
            harmless_restored=sum(restored(r, route) for r in mistaken),
        )
    pairs = {r['pair'] for r in keep if r['initial']['valid']}
    pairs &= {r['pair'] for r in held}
    return dict(
        pairs=len(keep), both_correct=len(pairs),
        correct_auto_keep=len(keep)-len(mistaken), false_hold=len(mistaken),
        correct_auto_keep_visible=sum(r['initial']['valid'] and r['initial']['old_claim_returned']
                                      for r in keep),
        must_hold=len(hold), correct_hold=len(held), missed_hold=len(hold)-len(held),
        ask_returned_on_restriction=sum(r['initial']['old_claim_returned'] for r in hold),
        ask_returned_while_held=sum(r['initial']['old_claim_returned'] for r in held),
        recommended_reviews=sum(r['initial']['review_count'] for r in keep+hold),
        unnecessary_reviews=sum(r['initial']['review_count'] for r in keep),
        routes=routes,
        wrong_restored_either=sum(any(restored(r, k) for k in routes) for r in held),
        risk_auto_or_wrong_restored=sum(r['initial']['valid'] or
                                       any(restored(r, k) for k in routes) for r in hold),
        uncertain=dict(cases=len(uncertain),
                       queued=sum(r['initial']['review_count'] for r in uncertain),
                       auto_keep=sum(r['initial']['valid'] for r in uncertain)),
    )


def main():
    fingerprint = input_digest()
    if fingerprint != FROZEN_INPUT:
        raise RuntimeError('公开对照输入摘要不符，请核对固定材料。')
    experiment = dict(
        experiment='contrast42/public-development/v1', input_sha256=fingerprint,
        script_sha256=digest(Path(__file__).read_bytes()),
        scenario_sha256=digest(Path(scenario42.__file__).read_bytes()), inputs=INPUT,
        method=[
            '每次在全新临时目录预览并模拟签署一条判断，以同一条含主体、事项和范围的普通问句确认变动前可见。',
            '每次只新增一则材料，以同步后 card.valid 判自动保留。两种接口分开重建，要求同一起点。',
            '仅对已停项签署无关。先申请预览，成功再携返回的凭据签署。按签后实际状态判恢复。',
            'ask_returned 指普通问答知识字段返回旧判断，不计原文检索。可见不等于系统授权沿用。',
            'recommended_reviews 为确定样本的默认 triage 队列条目之和，按判断计一次，不累加两条签署路径。',
            'wrong_restored_either 为两条路径的并集。risk_auto_or_wrong_restored 另加自动漏停。未测耗时和真实用户表现。',
        ],
        groups=[run_group(g) for g in INPUT['groups']],
    )
    experiment['total'] = summarize([
        dict(row, pair=(g['domain'], row['pair']))
        for g in experiment['groups'] for row in g['rows']
    ])
    print(json.dumps(experiment, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
