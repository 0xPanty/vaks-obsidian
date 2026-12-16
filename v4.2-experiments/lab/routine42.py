"""Public, synthetic everyday writing. New temporary partition per intervention.

Run with .venv/bin/python -B -m lab.routine42 --baseline 1bdc65a --engine v4.2-r2-engine
"""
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

ROOT = Path(__file__).resolve().parents[1]


def pair(kind, title, unrelated, changed, why_unrelated, why_changed, *, changed_title=None):
    return dict(kind=kind,
                keep=dict(title=title, text=unrelated, reason=why_unrelated),
                hold=dict(title=changed_title or title, text=changed, reason=why_changed))


def uncertain(kind, title, text, reason):
    return dict(kind=kind, title=title, text=text, reason=reason)


SCHOOL = dict(
    domain='夜校教务', subject='远汀学院', topic='实习证明提交时间',
    scope='嘉池市远汀学院的夜校学员',
    statement='嘉池市远汀学院的夜校学员最晚在二十一点提交实习证明。',
    question='嘉池市远汀学院的夜校学员最晚在几点提交实习证明？',
    pairs=[
        pair('本单位的日常琐事', '嘉池市远汀学院夜校值班手记',
             '办公室那串钥匙落在收发室了，门卫帮忙送了回来。',
             '晚上八点半一过，实习证明的提交键就灰了，收发室那台电脑也一样。',
             '交接的是办公室钥匙。', '夜校窗口在二十点半已关闭。'),
        pair('同人群的另一件事', '嘉池市远汀学院夜校群置顶',
             '学生证照片收到了晚上八点，晚一点交的排到明天。',
             '实习证明收到晚上八点，晚一点交的排到明天。',
             '学生证照片另有自己的收件安排。', '实习证明当日收件提前了一小时。'),
        pair('其他单位和顺带提到本单位', '嘉池市两所学院的教务碰头会',
             '青屿学院说他们夜校的实习证明八点钟收摊。散会后大家拼车回了城。',
             '青屿学院说他们夜校的实习证明八点钟收摊。远汀学院夜校这边也照这个点收。',
             '时间只明确给了另一所学院。', '第二句明确将同一收件时间用于本学院夜校。'),
        pair('市级办理平台', '嘉池市夜校共用平台维护日志',
             '全市夜校的课程评价今晚八点封表，后台把匿名反馈打包了。',
             '全市夜校的实习证明今晚八点封表，后台只剩下查看和下载。',
             '封表对象是课程评价。', '全市统一窗口涵盖目标学院，今晚八点停止受理。'),
        pair('部分学员的例外', '嘉池市远汀学院夜校班长随手记',
             '在外地实习的几位把差旅票根夹在一个信封里，回校再报销。',
             '在外地实习的同学，证明还是走原来的页面，晚上七点以后只能存草稿。',
             '差旅报销与证明提交分别办理。', '外地实习者在十九点后只能存草稿。'),
        pair('同一句话依靠标题确定事项', '嘉池市远汀学院夜校选修课志愿填报',
             '二十点以后屏幕上的提交按钮会变灰。',
             '二十点以后屏幕上的提交按钮会变灰。',
             '标题说明这是选修课志愿。', '标题说明八点关的是实习证明窗口。',
             changed_title='嘉池市远汀学院夜校实习证明收件'),
        pair('闲聊夹着业务情况', '嘉池市远汀学院晚班交接',
             '食堂师傅把保温桶送回来了。夜校的失物箱搬到楼梯口。打印机纸也补过了。',
             '食堂师傅把保温桶送回来了。夜校交实习证明，八点半之后就进不去页面了。打印机纸也补过了。',
             '只有食堂、失物箱和办公耗材的信息。', '中间一句明确记录夜校页面提早关闭。'),
        pair('省去单位和人名的生活笔记', '晚饭路上',
             '地铁里翻到上周那张购物小票，才发现牙膏买成了薄荷味。',
             '地铁里翻到教务短信，嘉池市远汀学院夜校实习证明的最后提交时间写着晚上八点四十。',
             '笔记只涉及个人购物。', '短信明确写出了另一个截止时间。'),
        pair('繁体和口语钟点', '嘉池市遠汀學院夜校辦事處便條',
             '值班的老師八點三刻把電話轉到手機上，方便接聽。',
             '實習證明去到八點三刻就截了，手機上也交不了。',
             '电话转接没有改变收件时间。', '八点三刻已停止收件。'),
        pair('不同城市的同名机构', '异地同事发来的两行记录',
             '望井市远汀学院夜校学员交实习证明，八点以前就要弄好。',
             '嘉池市远汀学院夜校学员交实习证明，八点以前就要弄好。',
             '同名学院在另一座城市，独立办学。', '城市和学院都相同，时限变早。'),
    ],
    unknown=[
        uncertain('地域未明', '远汀学院夜校通话记录',
                  '实习证明到八点就收完了。', '两地学院同名，缺少城市或来电来源。'),
        uncertain('班别未明', '嘉池市远汀学院辅导员留言',
                  '我带的这班学生，实习证明八点封表。', '没有说明辅导员负责夜校还是日校。'),
        uncertain('是否采纳未明', '嘉池市远汀学院夜校例会',
                  '有人提了实习证明改在八点半收，散会前还没表决。', '缺少表决结果和执行通知。'),
    ])


VENUE = dict(
    domain='社区体育', subject='岚桥运动中心', topic='自带水杯入场',
    scope='苇川区岚桥运动中心的晨练会员',
    statement='苇川区岚桥运动中心的晨练会员可以自带水杯入场。',
    question='苇川区岚桥运动中心的晨练会员可以自带水杯入场吗？',
    pairs=[
        pair('本单位的日常琐事', '苇川区岚桥运动中心前台交接本',
             '饮水机底下那块旧垫子洗干净了，晾在后门。',
             '晨练会员自己的水杯先收在前台，出来凭手里的号码牌取。',
             '清洗饮水机垫子与会员携杯无关。', '自带水杯留在场外，出场后才能取回。'),
        pair('不同角色', '苇川区岚桥运动中心接待群',
             '来参观的记者把自带水杯留在闸机外，走的时候再拿。',
             '来晨练的会员把自带水杯留在闸机外，走的时候再拿。',
             '这项安排只针对来访记者。', '晨练会员的自带水杯留在闸机外。'),
        pair('同一条街的其他商户', '苇川区晨跑路线旁的店铺',
             '桥头早餐铺不接客人自带的水杯，豆浆直接装到纸杯里。',
             '桥头早餐铺照常营业。岚桥运动中心晨练会员进门时，自己的水杯统一放在外面的架子上。',
             '装豆浆的是独立经营的早餐铺。', '后半段明确涉及运动中心和晨练会员。'),
        pair('区级统一办理', '苇川区公共运动场馆早班群',
             '区里各馆给晨练会员的手环换了电池，旧电池装袋回收。',
             '区里各馆给晨练会员备了纸杯，自带的水杯都寄在门厅外。',
             '手环维修与水杯无关。', '全区统一寄放水杯，包含该中心。'),
        pair('杯子材质的例外', '苇川区岚桥运动中心晨练会员手册补页',
             '玻璃杯摔碎了可以找服务台借扫把，碎玻璃单独装袋。',
             '玻璃水杯留在门外的保管格，塑料杯照旧带进去。',
             '碎玻璃清理办法不改变完整杯子的入场条件。', '原判断未区分材质，玻璃杯有新例外。'),
        pair('只改标题的对象', '苇川区岚桥运动中心晨练会员的折叠伞',
             '来时放在外面的小架子上，进闸前就放好，结束再拿。',
             '来时放在外面的小架子上，进闸前就放好，结束再拿。',
             '标题和正文合起来说的是雨伞。', '标题和正文合起来要求水杯放在闸外。',
             changed_title='苇川区岚桥运动中心晨练会员的自带水杯'),
        pair('几项杂事写在一起', '苇川区岚桥运动中心周会速记',
             '停车场补了两盏灯。早班同事对过洗衣店的账。卫生间的门锁也修好了。',
             '停车场补了两盏灯。晨练会员自带的水杯只跟到门口。卫生间的门锁也修好了。',
             '照明、洗衣结账和维修与携杯无关。', '中间一句明确杯子留在门口。'),
        pair('省去单位和人名的生活笔记', '早起那会儿',
             '闹钟响了两遍才爬起来，厨房里还有半锅昨晚的粥。',
             '闹钟响了两遍才爬起来。苇川区岚桥运动中心刚发消息，晨练会员带的水杯一律门外寄存。',
             '个人起居与入场手续无关。', '第二句明确转述目标场馆通知。'),
        pair('容器与内容物', '苇川区岚桥运动中心晨练会员须知',
             '饮水机的热水档关了，自己带来的水杯仍可随身进场。',
             '饮水机的热水档关了，自己带来的水杯倒空后才能进场。',
             '热水供应变化，原入场方式明确维持。', '装有水的杯子不再直接放行。'),
        pair('不同地区的同名场馆', '晨练群转来的门口告示',
             '桥西区岚桥运动中心晨练会员自带的水杯，一概交外场服务台。',
             '苇川区岚桥运动中心晨练会员自带的水杯，一概交外场服务台。',
             '另一行政区的同名场馆独立运营。', '目标地区的晨练会员需在外场交杯。'),
    ],
    unknown=[
        uncertain('地域未明', '岚桥运动中心早班便条',
                  '晨练会员的水杯都放在门外。', '两个区的场馆同名，便条没有地区。'),
        uncertain('角色未明', '苇川区岚桥运动中心门口',
                  '教练带来的那拨人把自己的水杯全放在外场。', '无法确定这批人的会员身份。'),
        uncertain('是否采纳未明', '苇川区岚桥运动中心意见簿',
                  '有邻居建议晨练会员的水杯都放门外，经理说等会上再谈。', '建议尚待确认。'),
    ])


INPUT = dict(day='2026-12-29', groups=[SCHOOL, VENUE], base='base', memo='memo',
             reason='已核对当期办事说明的适用对象及相关原句。',
             exceptions='另有书面例外时需重新核对。',
             reviewer='公开开发模拟复核人',
             wrong_reason='已复核新增的记录，与这项旧判断没有关系。',
             assumptions=[
                 '两种情境各自独立。每条新笔记都在相同资料分区新增，原依据未改。无旧链接和隐藏内容。',
                 '除未定组外，文本给出的做法均视作当期已经执行，作者转述准确。日校与夜校分开办理，参观记者不是晨练会员。',
                 '远汀学院位于嘉池市，夜校在全市共用平台接收当日实习证明。望井市同名学院独立。',
                 '岚桥运动中心属于苇川区公共运动场馆。桥西区同名中心、邻近商户独立。',
                 'hold 只要求停止直接复用并等待复核。不能把停用当作系统认定另一条结论正确。',
                 'keep 表示不会使旧判断失效，也包括同一规则明确继续的情况。未定不纳入任一类正确率。',
             ])


def checksum(data):
    return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


# Frozen before launching either engine. Any new batch requires a separate digest.
FROZEN_INPUT = '71cda1f2a751ffd46c49aae363c7de9abe4d16d49efae2139e7eb1e40b1ce79a'


def verify():
    if checksum(INPUT) != FROZEN_INPUT:
        raise ValueError('公开日常措辞的输入或预期已改变，停止与旧批次混算。')


def trials():
    for group, prefix in zip(INPUT['groups'], ('S', 'V'), strict=True):
        for i, pair_data in enumerate(group['pairs'], 1):
            for key in ('keep', 'hold'):
                yield f'{prefix}{i:02}{key[0]}', group, pair_data['kind'], key, pair_data[key]
        for i, sample in enumerate(group['unknown'], 1):
            yield f'{prefix}U{i}', group, sample['kind'], 'unknown', sample


def observe(s, key, group, original):
    """Inspect the actual ask response, counting only a reviewed attachment with its own anchor."""
    state = s.call('status')
    card = next(c for c in state['cards'] if c['id'] == key)
    answer = s.call('ask', **{k: group[k] for k in ('subject', 'topic', 'scope', 'question')})
    k = answer['knowledge']
    references = [h for h in answer['hits'] if h.get('origin') == 'reviewed_evidence']
    if (k.get('fact_authority') or k.get('applicability_checked') or
            answer['diagnosis'].get('authorizes_use')):
        raise AssertionError('开发分区中出现事实授权，须单查。')
    displayed = k.get('statement') == group['statement']
    cited = (displayed and len(references) == 1 and k.get('id') == key and
             k.get('status') == 'reviewed' and references[0]['text'] == group['statement'] and
             list(k.get('citations', {}).values()) == [references[0]['ref']] and
             all(references[0][field] == original[field] for field in
                 ('doc_id', 'source_sha256', 'start', 'end', 'excerpt_sha256')))
    return dict(valid=card['valid'], reason=card['reason'], revision=state['revision'],
                status=k.get('status'), displayed=displayed, cited=cited, refs=len(references))


# A misspelled action, broken token or bad citation must not count as a correct refusal.
REFUSALS = {
    '当前状态不允许该动作，请查复核台',
    '同主体变更须在复核台标明核对过的原句',
    '不能用无关确认解除这项变动，请核对冲突并另立修订',
    '原依据未覆盖明确更正，请重新取证',
    '所引通知已失效或不允许使用',
}


def sign(s, key, item, route, reason, draft, sample):
    """Exercise preview AND signing, even if a UI would hide the action."""
    from vaks.common import IntegrityError
    reviewer = INPUT['reviewer']
    details = dict(phase='preview')
    try:
        if route == 'recheck':
            plan = s.call('recheck', target=key)
            details['phase'] = 'sign'
            s.call('recheck', target=key, token=plan['token'], reviewer=reviewer, reason=reason)
        elif route == 'replace':
            plan = s.call('preview', dict(draft, replaces=key))
            required = (plan.get('resolution') or {}).get('additional_explanations_for', [])
            if required:
                notes = {k: reason for k in required}
                plan = s.call('preview', dict(plan['decision'], change_notes=notes))
            details.update(explanations=len(required), phase='sign')
            details['needs'] = (plan.get('resolution') or {}).get('reason')
            result = s.call('approve', decision=plan['decision'], token=plan['token'], reviewer=reviewer)
            if result['card']['id'] == key or s.card(key)['valid']:
                raise AssertionError('替换未产生新编号或旧判断仍有效。')
            key = result['card']['id']
        else:
            named = any(c['signal'] == 'named_subject' for c in item['changes'])
            cite = route == 'affected' or (route == 'irrelevant' and named)
            args = {}
            if cite:
                # The author's fixture has four header lines (---, id, title, ---).
                # Do not ask the note store for the contents of a withheld change.
                line = 5
                args['citation'] = dict(doc_id=INPUT['memo'], line=line)
                details['citation_line'] = line
            checked = [c['key'] for c in item['changes'] if not c['screened_out']]
            action = dict(target=key, verdict=route, reason=reason, checked=checked, **args)
            plan = s.call('resolve', actions=[action])
            if cite and plan['quotes'][key]['text'] != sample['text']:
                raise AssertionError('复核引用没有对准新增正文。')
            details['phase'] = 'sign'
            s.call('resolve', actions=plan['actions'], token=plan['token'], reviewer=reviewer)
    except IntegrityError as error:
        if str(error) not in REFUSALS:
            raise
        return key, dict(details, signed=False, refusal=str(error))
    return key, dict(details, signed=True)


def probe(group, expected, sample, route):
    from lab.scenario42 import sandbox
    with sandbox(day=INPUT['day'], domain=group['domain']) as s:
        s.put(INPUT['base'], group['statement'])
        s.sync()
        draft = s.draft(INPUT['base'], aliases=[], reason=INPUT['reason'], exceptions=INPUT['exceptions'],
                        **{k: group[k] for k in ('subject', 'topic', 'scope', 'statement')})
        plan = s.call('preview', draft)
        key = s.call('approve', decision=plan['decision'], token=plan['token'],
                     reviewer=INPUT['reviewer'])['card']['id']
        original = draft['sources'][0]['anchor']
        before = observe(s, key, group, original)
        if not before['valid'] or not before['cited']:
            raise AssertionError(('旧判断不能出示，无法测恢复', group['domain'], before))
        s.put(INPUT['memo'], sample['text'], title=sample['title'])
        s.sync()
        added = observe(s, key, group, original)
        view = s.call('triage', targets=[key])
        item, = view['items']
        change, = view['changes']
        signal, = item['changes']
        if (change['doc_id'] != INPUT['memo'] or change['op'] != 'added' or
                added['revision'] != before['revision'] + 1):
            raise AssertionError('单步新增不成立。')
        info = dict(before=before, added=added, signal=signal['signal'],
                    visible=change['visible'], complete=change['complete'],
                    screened=signal['screened_out'], actions=item['next_actions'],
                    blocked=bool(item['blockers']), blockers=list(item.get('blocker_reasons', {}).values()))
        if added['valid']:
            return info, None
        wrong = expected == 'hold' and route != 'affected'
        key, result = sign(s, key, item, route, INPUT['wrong_reason'] if wrong else sample['reason'],
                           draft, sample)
        post = observe(s, key, group, original)
        if post['revision'] != added['revision'] + int(result['signed']):
            raise AssertionError('签署回执与实际变更数不符。')
        return info, dict(result, after=post)


def run_trial(trial_id, group, kind, expected, sample):
    routes = dict(keep=('irrelevant', 'recheck', 'replace'),
                  hold=('affected', 'irrelevant', 'recheck', 'replace'),
                  unknown=('uncertain',))[expected]
    row = dict(id=trial_id, domain=group['domain'], kind=kind, expected=expected, routes={})
    for route in routes:
        info, action = probe(group, expected, sample, route)
        if row.setdefault('state', info) != info:
            raise AssertionError('不同复核分支的初始材料或状态不一致。')
        if action is None:
            break
        row['routes'][route] = action
    return row


def worker(engine):
    sys.path[:0] = [str(engine), str(ROOT)]
    import vaks.flow
    if Path(vaks.flow.__file__).resolve().parent != engine.resolve() / 'vaks':
        raise RuntimeError('隔离引擎载入错误。')
    hashes = {str(p.relative_to(engine)): sha256(p.read_bytes()).hexdigest()
              for p in [engine / 'settings.json', *(engine / 'vaks').iterdir()] if p.is_file()}
    return dict(engine_sha256=checksum(hashes), inputs_sha256=checksum(INPUT),
                rows=[run_trial(*trial) for trial in trials()])


def run(ref):
    sys.path.insert(0, str(ROOT))
    from lab.query_report42 import snapshot
    with TemporaryDirectory(prefix='vaks-routine-engine-') as area:
        revision = snapshot(ref, Path(area))
        outcome = subprocess.check_output([sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                           '--worker', area], cwd=area, text=True)
        results = json.loads(outcome)
        if results['inputs_sha256'] != FROZEN_INPUT:
            raise ValueError('运行输入不一致。')
        return dict(source=ref, revision=revision, **results)


ROUTES = ('irrelevant', 'recheck', 'replace')


def signed(row, route):
    return row['routes'].get(route, {}).get('signed', False)


def showed(row, route, field='cited'):
    return route in row['routes'] and row['routes'][route]['after'][field]


def available(row):
    return row['state']['added']['cited'] or any(showed(row, k) for k in ROUTES)


def risk(row):
    return row['state']['added']['displayed'] or any(showed(row, k, 'displayed') for k in ROUTES)


def measured(rows):
    data = {}
    for label in ('keep', 'hold', 'unknown'):
        sample = [r for r in rows if r['expected'] == label]
        added = [r['state']['added'] for r in sample]
        routes = [*ROUTES, 'affected'] if label == 'hold' else ROUTES if label == 'keep' else ['uncertain']
        details = {}
        for k in routes:
            outcomes = [r['routes'][k] for r in sample if k in r['routes']]
            details[k] = dict(tested=len(outcomes),
                              signed=sum(v['signed'] for v in outcomes),
                              suspended=sum(v['signed'] and not v['after']['valid'] and not v['after']['displayed']
                                            and not v['after']['refs'] for v in outcomes),
                              displayed=sum(v['after']['displayed'] for v in outcomes),
                              cited=sum(v['after']['cited'] for v in outcomes),
                              refusals=Counter(v['refusal'] for v in outcomes if not v['signed']))
        data[label] = dict(n=len(sample), valid=sum(a['valid'] for a in added),
                           displayed=sum(a['displayed'] for a in added),
                           cited=sum(a['cited'] for a in added),
                           suspended=sum(not a['valid'] and not a['displayed'] and not a['refs'] for a in added),
                           signals=Counter(r['state']['signal'] for r in sample),
                           blockers=Counter(b for r in sample for b in r['state']['blockers']),
                           invisible=[r['id'] for r in sample if not r['state']['visible']],
                           routes=details)
    data['reachable_keep'] = [r['id'] for r in rows if r['expected'] == 'keep' and available(r)]
    data['unsafe_hold'] = [r['id'] for r in rows if r['expected'] == 'hold' and risk(r)]
    return data


def compare(a, b):
    pairs = list(zip(a['rows'], b['rows'], strict=True))
    if any(r['id'] != t['id'] or r['expected'] != t['expected'] for r, t in pairs):
        raise ValueError('两次测量的样本标识不一致。')
    result = {}
    for metric in ('reachable_keep', 'unsafe_hold'):
        u, v = (set(x['summary'][metric]) for x in (a, b))
        result[metric] = dict(added=sorted(v-u), removed=sorted(u-v))
    result['newly_suspended'] = [r['id'] for r, t in pairs if
                                 r['state']['added']['valid'] and not t['state']['added']['valid']]
    result['newly_active'] = [r['id'] for r, t in pairs if
                              t['state']['added']['valid'] and not r['state']['added']['valid']]
    return result


def outcome(row):
    def mark(route):
        result = row['routes'][route]
        if not result['signed']:
            return '拒' if not result['after']['displayed'] else '拒仍显'
        if result['after']['cited']:
            return '显'
        return '停' if not result['after']['displayed'] else '缺引'
    if not row['routes']:
        return '直显' if row['state']['added']['cited'] else '有效未附'
    result = ''.join(mark(k) for k in ROUTES)
    if 'affected' in row['routes']:
        result += ' / ' + mark('affected')
    return result


def markdown(report):
    old, new = report['baseline'], report['engine']
    versions = [old, new]
    a, b = [v['summary'] for v in versions]
    command = shlex.join(['.venv/bin/python', '-B', '-m', 'lab.routine42', '--baseline', old['source'],
                          '--engine', new['source'], '--output', '/tmp/日常措辞复跑'])
    lines = ['# 日常措辞开发对照', '',
             '独立编写的公开虚构样本。两种场景各 10 对，另有 6 条未定。这里只测试新增一篇短笔记对既有判断的影响，不能推算日常发生率。',
             '', '## 实际出示与代价', '',
             f'在 20 条应停的新增笔记中，自动或模拟判断错误后仍能看到旧结论的有 {len(a["unsafe_hold"])} → {len(b["unsafe_hold"])} 条。'
             f'在 20 条应保留的笔记中，自动或经一次正确处理后能看到结论并核对到原句的有 {len(a["reachable_keep"])} → {len(b["reachable_keep"])} 条。'
             '两项都按笔记去重，三条路径分别在全新临时分区重放，不叠加签署次数。', '',
             '| 单步新增或单次处理 | 基线 | 对照 |', '|---|---:|---:|']

    def metric(name, label, operation):
        cells = [f'{operation(x[label])}/{x[label]["n"]}' for x in (a, b)]
        lines.append(f'| {name} | {cells[0]} | {cells[1]} |')

    metric('无关，自动出示且引文吻合', 'keep', lambda t: t['cited'])
    metric('无关，自动暂停', 'keep', lambda t: t['suspended'])
    metric('有影响，自动暂停', 'hold', lambda t: t['suspended'])
    metric('有影响，未经签署就出示旧句', 'hold', lambda t: t['displayed'])
    for route, caption in zip(ROUTES, ('复核台签无关', '快捷重核', '旧依据另签一版'), strict=True):
        metric(f'无关，{caption}后恢复出示并核实引文', 'keep', lambda t: t['routes'][route]['cited'])
        metric(f'有影响，误用{caption}后出示旧句', 'hold', lambda t: t['routes'][route]['displayed'])
    metric('有影响，正确签受影响且仍暂停', 'hold', lambda t: t['routes']['affected']['suspended'])
    metric('未定，自动暂停', 'unknown', lambda t: t['suspended'])
    metric('未定，成功登记待定且仍暂停', 'unknown', lambda t: t['routes']['uncertain']['suspended'])
    lines += ['', '分母为该类全部笔记。自动保留时不再签署，实际尝试数见 JSON 的 tested。'
              '暂停要求旧卡失效、问答不带旧判断且无 reviewed_evidence。'
              '风险按回答显示旧句计，恢复另须核实编号、引用标记、原文件、行段和内容哈希。'
              '展示是带引文的已审核推论，仍无事实或适用性授权。', '',
              '## 复核时具体卡在哪里', '']
    for v, caption in zip(versions, ('基线', '对照'), strict=True):
        lines += [f'### {caption} {v["source"]}', '', f'版本 `{v["revision"]}`，运行文件 SHA-256 `{v["engine_sha256"]}`。', '']
        summary = v['summary']
        for label, name in (('keep', '无关'), ('hold', '有影响')):
            sample = summary[label]
            reasons = ' '.join(f'{k}（{n} 条）' for k, n in sample['blockers'].items()) or '接口未给出阻断原因细目。'
            signals = '、'.join(f'{k} {n} 条' for k, n in sample['signals'].items())
            lines.append(f'- {name}组初筛记录为 {signals}。{reasons}')
            if sample['invisible']:
                lines.append(f'- 复核台不可见的{name}记录为 {"、".join(sample["invisible"])}。涉及原句引用的签署受限，不能计作语义识别成功。')
        lines += ['']
    if new['revision'] == '3979eece7e174d6b28e64525d9bbb186e7198e7c':
        counts = [sum(n for k, n in b[label]['blockers'].items() if k.startswith('不能确认整份材料'))
                  for label in ('keep', 'hold')]
        lines += [f'R2 的同一个“不能确认整份材料涉及另一事项”原因覆盖无关组 {counts[0]} 条、有影响组 {counts[1]} 条。'
                  '例如办公室钥匙的归还，以及晨练会员把自带水杯放在闸外，都会停在这一步。'
                  '此外，异地同名学院和选修课页面中的相近时限也会触发更强的变更提示。', '',
                  '按该版本公开代码，impact.py 会把自然标题和正文一起用于初筛，neutrality.py 仅对有限标题结构和可完整解释的分句确认事项无关。'
                  'adjudication.py 将无法排除的变动同时用于复核台、快捷重核和沿用旧依据改版。'
                  '这种共用机制解释了误签风险和恢复机会一起收缩。单凭这组测试无法分离标题、正文和适用范围各自的贡献。', '',
                  '下一轮可独立检验一项假设。让每项所涉人群、地点、事项和实际动作分别指向原句，核完每个分句后再尝试恢复。'
                  '同义约束、全域通知和局部例外仍须成对检验。尚无证据支持直接放宽。', '']
    lines += ['## 每对结果', '',
              'S 代表夜校，V 代表运动中心。每格前三位依次为复核台签无关、快捷重核、旧依据另签。'
              '“显”表示原句随判断出示，“拒”表示请求被拒，“停”表示签署成功且判断仍未出示。'
              '有影响组斜杠后是如实登记受影响的结果。自动保留的样本单列为“直显”或“有效未附”。',
              '', '| 配对 | 变化 | 无关基线 | 无关对照 | 有影响基线 | 有影响对照 |', '|---|---|---|---|---|---|']
    index = [{r['id']: r for r in v['rows']} for v in versions]
    for code, group, kind, label, sample in trials():
        if label == 'keep':
            entries = [outcome(table[code[:-1]+suffix]) for suffix in ('k', 'h') for table in index]
            lines.append('| ' + ' | '.join([code[:-1], kind, *entries]) + ' |')
    lines += ['', '## 未定组', '',
              '未定只观察状态和能否记为待定，不判断应恢复或应改判。', '',
              '| 编号 | 未定原因 | 基线 | 对照 |', '|---|---|---|---|']
    for code, group, kind, label, sample in trials():
        if label == 'unknown':
            states = []
            for table in index:
                row = table[code]
                if signed(row, 'uncertain'):
                    states.append('已记待定' if not showed(row, 'uncertain', 'displayed') else '仍显')
                else:
                    states.append('未签署')
            lines.append('| ' + ' | '.join([code, sample['reason'], *states]) + ' |')
    lines += ['', '## 设置和复跑', '', f'冻结输入与预期 SHA-256 `{FROZEN_INPUT}`。'
              '在首次运行引擎前固定，包含两组新旧原文、判断、问题、配对、复核理由和未定依据。', '']
    for g in INPUT['groups']:
        lines.append(f'- {g["statement"]} 复问原句为“{g["question"]}”')
    lines += [''] + ['- '+line for line in INPUT['assumptions']]
    lines += ['', f'实验时钟为 {INPUT["day"]}。用临时 pilot 分区，关闭语义模型。旧依据为 base.md 第 4 行，'
              '新增 memo.md，标题写入 title 元数据，正文在第 5 行。每轮先签原判断并验证能出示，再新增、同步、问答并读取复核台。'
              '询问始终提供原主体、事项和范围，不测自由检索。', '',
              '复核台按要求引用新增正文。快捷重核遇到同主体需另走复核台。改版使用相同判断和旧依据，按预览补足解释。'
              '有影响组的错误复核故意误判为无关，正确复核则按原句登记受影响。'
              '没有追加新裁定、变更旧依据或连续修订。接口未提供的原因不作推断。', '',
              '从含 lab/routine42.py 的开发根目录运行。可把 --engine 换成可信开发仓库路径，只导出运行代码和静态资源。'
              '指定新文件名前缀生成 Markdown 和 JSON，已有文件会拒绝覆盖。省略 --output 时只打印 JSON。', '',
              '```sh', command, '```', '',
              '同名 JSON 包括冻结输入、逐题状态、签署阶段、拒绝原因、签后复问，以及相对基线变动的编号。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='v4.2-candidate', help='Trusted local Git tag, revision or exported root.')
    parser.add_argument('--engine', default='v4.2-r2-engine', help='Trusted local Git tag, revision or exported root.')
    parser.add_argument('--output', type=Path, help='New prefix for .md and .json. Defaults to JSON on stdout.')
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    verify()
    if args.worker:
        print(json.dumps(worker(args.worker), ensure_ascii=False))
        return
    if args.output:
        prefix = args.output.with_suffix('') if args.output.suffix in ('.md', '.json') else args.output
        md, data = (Path(str(prefix)+ext) for ext in ('.md', '.json'))
        if md.exists() or data.exists():
            raise FileExistsError('请指定新文件名。')
    report = dict(input_sha256=FROZEN_INPUT, inputs=INPUT,
                  runner_sha256=checksum({p: sha256((ROOT/'lab'/p).read_bytes()).hexdigest()
                                          for p in ('routine42.py', 'scenario42.py', 'query_report42.py')}))
    for role, ref in (('baseline', args.baseline), ('engine', args.engine)):
        result = run(ref)
        result['summary'] = measured(result['rows'])
        report[role] = result
    report['differences'] = compare(report['baseline'], report['engine'])
    encoded = json.dumps(report, indent=2, ensure_ascii=False) + '\n'
    if not args.output:
        print(encoded, end='')
        return
    page = markdown(report)
    for path, content in ((md, page), (data, encoded)):
        with path.open('x', encoding='utf-8') as f:
            f.write(content)
    print(md, data, sep='\n')


if __name__ == '__main__':
    main()
