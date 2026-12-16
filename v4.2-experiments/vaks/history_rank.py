"""Rank an already eligible history row. No text here is used by normal Q&A.

Question words predict the kind of detail sought. A fee, place or person
mentioned only in the rationale is a weaker clue than the same detail in the
title or statement. Scores are not probabilities or decisions.
"""
from __future__ import annotations

import re

from .language import norm, numbers
from .query_intent import _reversed
from .transfer import tokens


# The two patterns are asymmetric: questions on the left, answer cues on the
# right. Restrict the total contribution when one question asks several things.
_DATE = r'日期|星期|周[一二三四五六日天1-7]|\d+(?:月|日|号)|月底|月初|年底|年初'
_TIME = r'时间|时刻|时段|\d+\s*(?:点|时(?!间)|:\d\d)|上午|下午|傍晚|晚间|中午'
_TARGETS = tuple((re.compile(ask), re.compile(answer)) for ask, answer in (
    (r'多少钱|几块|几元|价钱|多少费用|[花付交收要]多少|[花付交掏收]钱|收费|费用',
     r'价格|费用|金额|单价|票价|付款|缴纳|收费|付费|赔偿|免费|\d+\s*[元角块]|[\u3400-\u9fff]费'),
    (r'哪里|哪[儿边处里]|什[么麼]地方|在哪|去哪个|几楼|哪一?[层楼]|地点|地址',
     r'地点|地址|位置|场地|在哪|\d+\s*[层楼]|[在至到往设].{0,9}(?:处|楼|馆|室|站|台|厅|场|门|柜|口|区|旁)'),
    (r'哪天|哪一?日|几号|几月|哪年|日期|星期几|周几', _DATE),
    (r'几点|多早', _TIME),
    (r'几时|什么时候|啥时候|何时|什么时间', _TIME+'|'+_DATE),
    (r'多久|多长时间|多少天|几(?:个)?(?:工作日|天|周|个月|日|小时|分钟|年)',
     r'时长|限期|期限|时限|有效期|\d+(?:个)?(?:小时|天|日|年|周|月|工作日|分钟)|半小时'),
    (r'多少[张件份套页次个名位人]|几[张件份套页次个名位人]|上限|限额',
     r'数量|限额|名额|上限|最多|不超过|\d+[张件份套页次个名位人]'),
    (r'谁|哪个部门|什么人|哪一?位|负责人',
     r'负责人|负责|主管|经办|承办|主办|由.{1,9}(?:人|员|师|事|队|部|处|方|组|会)'),
    (r'叫什么|怎么叫|名称|什么名|起名|怎么称呼',
     r'名称|名字|命名|全称|简称|称呼|[人件署姓]名'),
    (r'什么[证票卡]|带什么|拿什么|给.{0,5}看什么|凭什么|要带啥|要出示',
     r'凭|出示|交验|携带|材料|证明|证件|身份证|核验'),
    (r'第一[次班趟]|最早|头一[次班趟]|首[次班趟]', r'最早|第一[次班趟]|首[次班趟]|头一[次班趟]'),
    (r'最后一?[次班趟]|最晚|末班|最迟', r'最晚|最迟|末[班次趟]|最后一?[次班趟]|截止|结束|停止'),
))

# Only compare common roles and actions within the same record. Never add
# these expansions to a lookup key or to the text returned to a caller.
_EQUIVALENTS = (
    '儿童 小孩 孩子 小朋友 小童', '成人 成年人 大人', '老人 长者 老年人',
    '教师 老师 导师 教员', '学生 学员 同学', '访客 来访者 来宾',
    '申请 申办', '批准 审批 同意 核准', '审查 复核 核查 核对 检查 校对',
    '退还 归还 还回去 还给 交还 放回', '缴费 付款 付钱 交钱 支付 缴纳',
    '领取 领走 取件 拿走', '提交 交件 递交 上交', '出示 亮出 给看',
    '入场 进场 进入 进去', '遗失 丢失 落下 弄丢', '损坏 弄坏 损毁',
    '联系 联络 联系人 电话', '预约 预订', '通知 通告 公告',
)
_LEXICON = {word: row.split()[0] for row in _EQUIVALENTS for word in row.split()}
_WORD = re.compile('|'.join(sorted(_LEXICON, key=len, reverse=True)))
_FILLER = re.compile(r'麻烦|请问|请帮我|帮我查|帮忙查|我想知道|想查一下|我想看|找一下|查一下|翻一下|'
                     r'当时|以前|之前|原先|来着|怎么说的|后来|按记录|说过|记得|咱们')
_PREFIX = re.compile(r'[新旧老大小副非原]\s*$')
_SUFFIX = re.compile(r'\s*(?:分部|分校|分站|分店|分馆|附属|[a-z0-9])')


def _concepts(s):
    return {_LEXICON[w] for w in _WORD.findall(s)}


def _roles(s):
    return _WORD.sub(lambda m: _LEXICON[m[0]], s)


def _focus(ask, title, statement):
    score = 0
    for question, answer in _TARGETS:
        if question.search(ask):
            # The subject of the question can be the *kind* of answer,
            # even when none of the words in the actual answer were asked.
            score += 9 if answer.search(title) else 7 if answer.search(statement) else 0
    return min(18,score)


def history_score(d, query, weak, hint):
    """Return only the subscore inside one fixed subject/topic tier."""
    names = sorted(map(norm, (d['subject'], *d.get('aliases',()))), key=len, reverse=True)
    q = query
    near = False
    length = 0
    for name in names:
        if name in q:
            length = max(length,len(name))
            # A season or cohort following the name can itself be a search
            # condition. Discount only likely extensions of the name here.
            before, _, after = q.partition(name)
            near |= bool(_PREFIX.search(before) or _SUFFIX.match(after))
            q = q.replace(name, ' ')
    def without_name(text):
        text = norm(text)
        for name in names:
            text = text.replace(name, ' ')
        return text
    q = _FILLER.sub(' ', q).strip()
    title, statement, scope = (without_name(d[k]) for k in ('topic','statement','scope'))
    core = tokens(q)
    theme = core & tokens(title)
    text = core & tokens(statement+' '+scope)
    secondary = core & tokens(d['reason']+' '+d['exceptions'])
    lexical = (min(32, 4*len(theme)) + min(12, 2*len(text))
               + min(3, len(secondary - text)) + min(.99, weak/10))
    intent = _focus(q, numbers(title), numbers(statement))
    concepts = _concepts(q)
    overlap = min(12, 5*len(concepts & _concepts(title)) + 3*len(concepts & _concepts(statement)))
    # Prefer a longer, explicitly mentioned name when the only alternative
    # is its substring. The same name gives no advantage between its topics.
    score = lexical + intent + overlap + hint + min(3, length/3)
    if near or _reversed(_roles(q), _roles(statement)):
        score *= .25
    return min(98.0,score)
