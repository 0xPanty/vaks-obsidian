"""Conservative question checks. These functions cannot authorize a decision.

The historical tie breaker is deliberately independent of the review path.
Only the approved statement can bind an action to a condition. The topic,
exceptions and reasons are not extra clauses of that statement.
"""
from __future__ import annotations

import re

from .impact import _RELATIVE
from .language import norm, numbers
from .questions import align_clauses, logic_change, numeral


def _plain(text):
    return numbers(numeral(text))


_SPLIT = re.compile(r'[,;。!?\n]|(?<!\d)\.|\.(?!\d)|但是|然而|不过')
_WHEN = re.compile(r'什么时候|什么时间|啥时候|何时|几时|几点(?:钟)?')
_CLOCK = re.compile(r'\d+\s*(?:点|时(?!间)|:\d\d)')
_DAY = re.compile(r'\d+\s*(?:月|日|号)|(?:星期|周)[一二三四五六日天1-7]|日期')
_END = re.compile(r'停止|截止|截至|结束|最迟|最晚|截收|关门|闭馆')
_START = re.compile(r'开始|最早|起始|开门|开馆')
_LIMIT = re.compile(r'(提前|[之以]?[前后]|起算?)?(几|多少|\d+)(个)?'
                    r'(工作日|自然日|小时|分钟|天|日|周|月)(之?内|之?前|之?后|起)?')
_VALUE = re.compile(r'\d+(?:\.\d+)?\s*(?:工作日|自然日|小时|分钟|人次|月份|天|日|周|'
                    r'月|年|人|件|次|位|张|份|枚|本|套|册|页|岁|元|组|班|队|楼|层|号|点|%|个)?')
_PAIR = re.compile(r'(?=([\u3400-\u9fff]{2}))|[a-z]+[0-9]*')
_DIRECTION = re.compile(r'带领|委托|代替|交给|送给|借给|邀请|授权|通知|陪同|到|至|去|向|给')
_WAIVER = re.compile(r'不需要|不需|不用|无需|无须|不必|毋须|免于|免(?=交|收|带|缴|付|出示|提交|预约|登记)')
_MANDATORY = re.compile(r'必须|务必|一定要|强制')
_ASK_UNIT = re.compile(r'(?:几|多少)(?:个)?(人次|人|次|张|件|份|枚|位|台|场|本|趟|元|岁)')
_CLOCK_EDGE = re.compile(r'\d+(?:点|时|:\d\d)(?:之|以)?[前后起内]')
_COURTESY = re.compile(r'^\s*(?:麻烦帮我确认|想请教|请教|请问|麻烦问)(?:一下|下)?\s*')
_NEUTRAL = re.compile(r'需不需要|用不用|可不可以|要不要|能不能|是不是')
_BOUND = re.compile(r'最多|最少|至多|至少|以上|以下|上限|下限|最高|最低|多于|少于|大于|小于|'
                    r'超过|不足|不满|[≤≥<>=+−-]+\s*\d+(?:\.\d+)?')
_ALL = re.compile(r'(?:所有|全体|任何|一律|全员|人人)[\u3400-\u9fff]{0,2}')
_FUTURE = re.compile(
    r'下(?:一|个|一个)?(?:周|星期|礼拜|月|年度?|期|届|次|回|批|季|学期|版)|'
    r'明[日天早晚年儿]|后天|后年|来[周年月]|将来|未来|今后|往后|接下来|再过|届时|'
    r'(?<![0-9一二三四五六七八九十两])日后|过了[本这](?:周|月|学期|年)|'
    r'(?:生效|实施|启用|执行|切换|修订|改版|换版|更新|调整)(?:之|以)?后|'
    r'(?:新规|新办法|新版本|新要求|新安排|新制度|新政策)(?:定|则)?(?:开始|实施|执行|生效)?|'
    r'\b(?:tomorrow|next\s+(?:week|year|month|semester)|in\s+future)\b')
_SPECIAL = re.compile(
    r'预(?:先)?(?:办|借|报|订|约|购|领|登记|交|缴|付|申请|注册)|'
    r'(?:续|代|转|外|先|补|再)(?:借|办|报名|入场|登记|注册|领|申领|提交)|'
    r'借给|借出|归还|还书|还(?=(?:几|多少|\d+)[本册件套])|'
    r'取消|撤销|退订|退课|退场|离场|出场|退费|退款|退票|补办|延期|改期')
_ROLE = re.compile(
    r'(普通|正式|临时|特邀|外来|受邀|旁听|非正式|非|成年|未成年|本地|外地)?'
    r'(工作人员|职员|员工|教职工|读者|观众|来宾|访客|游客|教师|导师|老师|学员|学生|'
    r'会员|成员|家长|家属|志愿者|儿童|成人|嘉宾|陪同人员|代理人)')
_ROLE_NAMES = {'老师':'教师', '导师':'教师', '学员':'学生', '员工':'工作人员', '职员':'工作人员'}
_LOCATION = re.compile(r'[东西南北](?:校区|分部|馆|厅|楼|门|区)')
_TIME_VALUE = re.compile(r'(上午|早上|下午|傍晚|晚上|凌晨)?(\d{1,2})'
                         r'(?:(?:点|时)(半|\d{1,2}分?)?|:(\d\d))')
_RECALL = re.compile(r'当初|那会儿|(?:上次|那次|之前|此前|先前|原来).{0,9}'
                     r'(?:说|聊|讲|记|提到|讨论|判断|核对|规定)')

# In the legacy tokeniser many common verbs count as question language.
# Distinguish their purposes here. Do not equate showing with submitting,
# registering with collecting, or paying with being exempt from payment.
_GROUPS = (
    '入场 进场 入内 进去 进入 进门 进来', '进馆 入馆', '入园 进园', '入校 进校', '进站', '入楼',
    '出示 示证 亮出 展示 给看 交验', '检查 核验 查验', '携带 随身携带 带着 带上 拿着',
    '提交 递交 上交 交上去 交付 缴交 呈交 送交 交件', '上传 上载', '收件 接收 收取',
    '领取 取件 领用 领到 领走', '发放 发给', '申请 申办 申领', '办理', '预约 预订',
    '注册 登记', '报名', '签到 报到', '缴费 付费 支付 付钱 交钱 交费 缴纳 缴付 交款 花钱',
    '收费 费用', '免费 免收', '参加 参与 出席', '到场 抵达 到达', '借阅 借书', '归还 还书',
    '提供', '使用 采用', '准备 备好', '完成', '申诉', '领券 取券',
)
_PURPOSE = {word: group.split()[0] for group in _GROUPS for word in group.split()}
_VERB = re.compile('|'.join(sorted(_PURPOSE, key=len, reverse=True)))
_SHORT = re.compile(r'交(?!通|易|往|流)|(?<!带)领(?!导|袖)|进(?!度|步)|取(?!消|代)')
_SHORT_ACTION = {'交':'提交', '领':'领取', '进':'入场', '取':'领取'}


def _actions(text):
    actions = {_PURPOSE[word] for word in _VERB.findall(text)}
    if re.search(r'(?<![续转出外])借(?=几|多少|\d)',text):
        actions.add('借阅')
    actions.update(_SHORT_ACTION[word] for word in _SHORT.findall(_VERB.sub(' ', text)))
    return actions


def _wrong_action(q, known):
    # A bare verb can ask about a noun-only decision. It cannot replace
    # another explicit action. A specific compound verb always needs support.
    asked = _actions(q) if known else {_PURPOSE[w] for w in _VERB.findall(q)}
    return bool(asked - known)


def _anchors(text):
    return {m[1] or m[0] for m in _PAIR.finditer(text)}


def _parts(text):
    parts = []
    for clause in _SPLIT.split(text):
        if not clause.strip():
            continue
        # Parallel counts may be linked without a comma. Keep ordinary
        # conjunctions inside a clause so their logical meaning is checked.
        series = re.split(r'以及|并且|和|与|而', clause)
        if len(series)>1 and all(_VALUE.search(s) for s in series):
            parts.extend(s.strip() for s in series)
        else:
            parts.append(clause.strip())
    return parts


def _statements(d):
    return _parts(_plain(d['statement']).replace(_plain(d['subject']), ' '))


def per_event_wording(d, question):
    """Only '一次最多…几件' in the recorded per-event context is a rate.

    Do not consume Arabic numbers, an ordinal like 第一次, or an explicit
    amount. The requested action and the counting unit must both be present.
    """
    q = norm(question)
    s = norm(d['statement'])
    if q.count('一次最多') != 1 or s.count('每次最多') != 1:
        return question
    before, after = q.split('一次最多')
    left, right = s.split('每次最多')
    unit = _ASK_UNIT.search(after)
    if (len(before)<2 or not left.endswith(before[-2:]) or not unit or _VALUE.search(_plain(after)) or
            not _has_count(_plain(right), unit[1]) or
            not (_actions(_plain(after)) & _actions(_plain(right)))):
        return question
    return before+'每次最多'+after


def future_request(question):
    text = norm(question)
    compact = re.sub(r'\s+', '', text)
    return bool(_FUTURE.search(text) or _FUTURE.search(compact)
                or re.search(r'(?<![0-9点时天日周月年])以后',compact))


def forward_only(question):
    """An automatic 'version' routing cue may only be about a future date."""
    q = norm(question)
    past = _RECALL.search(q) or re.search(r'上次|当时|以前|历史|旧版|原先|曾经|最初', q)
    return future_request(q) and not past


def _time_values(text):
    values = set()
    for period, h, minute, digital in _TIME_VALUE.findall(text):
        hour = int(h)
        if period in ('下午','傍晚','晚上') and 1 <= hour < 12:
            hour += 12
        values.add((hour, 30 if minute=='半' else int((minute or digital or '0').rstrip('分'))))
    return values


def _role_conflict(q, source):
    def roles(text):
        return {(kind, _ROLE_NAMES.get(role,role)) for kind, role in _ROLE.findall(text)}
    known = roles(source)
    return bool(known and any(not any(r==s and (not k or k==t) for t,s in known)
                              for k,r in roles(q)))


def _explicit_conflict(q, source, scope):
    # Reusing a verb inside a new operation (e.g. renewal) changes the
    # action. A shared head noun cannot license a related artefact, either.
    if set(_SPECIAL.findall(q)) - set(_SPECIAL.findall(source)):
        return 'action_mismatch'
    if any(m[1] in source and m[2] not in source for m in re.finditer(
            r'([\u3400-\u9fff]{2})(目录|图册|说明书|示意图|样张|指示牌|清单)', q)):
        return 'action_mismatch'
    if _role_conflict(q, scope+' '+source):
        return 'clause_mismatch'
    places = set(_LOCATION.findall(scope+' '+source))
    if any(p not in places and any(p[1:]==s[1:] for s in places) for p in _LOCATION.findall(q)):
        return 'new_qualifier'
    if _time_values(q) - _time_values(source):
        return 'unreviewed_quantity'
    return ''


def pointer_conflict(d, question, scope):
    """Filter an unsolicited navigation hint, never a requested trace.

    A failed lexical comparison is deliberately insufficient. Unknown
    paraphrases should still offer an ID unless there is positive evidence of
    another role, action, value, direction, day or explicitly selected scope.
    """
    if scope and scope != d['scope']:
        return True
    if _RECALL.search(norm(question)):
        return False
    if future_request(question):
        return True
    who = _plain(d['subject'])
    q = _plain(per_event_wording(d,question)).replace(who,' ')
    source = _plain(d['statement']).replace(who,' ')
    # Asking when to return a loan can be a request to see its term. This
    # relation can preserve a link, never establish a due date.
    if ('借阅' in _actions(source) and _LIMIT.search(source) and
            re.search(r'多久|几[天日周]|何时|什么时候|期限',q)):
        q = re.sub(r'归还|还书','借阅',q)
    if _explicit_conflict(q, source, _plain(d['scope'])):
        return True
    if _time_values(q):
        # Explicit clock values were compared including their minutes.
        # Do not count the same hour again as an unrelated quantity.
        q, source = (_TIME_VALUE.sub(' ', text) for text in (q,source))
    source, q = align_clauses(source, _NEUTRAL.sub(' ', q))
    if _reversed(_plain(question),_plain(d['statement'])):
        return True
    if (_START.search(q) and _END.search(source) and not _START.search(source)) or (
            _END.search(q) and _START.search(source) and not _END.search(source)):
        return True
    actions = _actions(source)
    distinct = {'注册','报名','预约','领取','提交','入场','缴费','收费','免费','发放','借阅','归还','收件'}
    # Registration and enrolment may refer to one procedure. This is only
    # a reason to keep the pointer, not evidence of equivalence for an answer.
    if actions & {'注册','报名'}:
        actions.update(('注册','报名'))
    if actions and (_actions(q) & distinct) - actions:
        return True
    if _VALUE.search(source) and set(_VALUE.findall(q)) - set(_VALUE.findall(source)):
        return True
    # A number may be present but explicitly assigned to someone else.
    # Only narrow this way when the question and the statement both name
    # a role. An unspecified audience remains a reason to allow navigation.
    if _ROLE.search(q) and _VALUE.search(q):
        same_role = [c for c in _parts(source) if _ROLE.search(c) and not _role_conflict(q,c)]
        if same_role and all(_VALUE.search(c) and set(_VALUE.findall(q)) - set(_VALUE.findall(c))
                             for c in same_role):
            return True
    if _BOUND.search(source) and set(_BOUND.findall(q)) - set(_BOUND.findall(source)):
        return True
    if re.search(r'\d+(?:[本套册页张件份人位次]|人次)', source):
        for unit in re.findall(r'(?:几|多少)(?:个)?(人次|[本套册页张件份人位次])', q):
            if not _has_count(source, unit):
                return True
    intervals = list(_LIMIT.finditer(source))
    def same_interval(m, s):
        units = m[4]==s[4] or {m[4],s[4]}=={'天','日'}
        return units and (not m[1] or _duration(m)[0]==_duration(s)[0])
    return bool(intervals and any(not any(same_interval(m,s) for s in intervals)
                                  for m in _LIMIT.finditer(q)))


def _duration(m):
    direction, _, _, unit, edge = m.groups()
    return (direction or '')[-1:], unit, (edge or '')[-1:]


def _duration_asked(q, match, source):
    """A request for an existing interval must not turn into a calendar date."""
    direction = match[1]
    intervals = [m for m in _LIMIT.finditer(source) if m[2].isdigit()]
    if not direction:
        # "几天内" leaves the event implicit. Accept only the sole recorded
        # interval for that action, with no new reference to the present.
        return ((match[5] in ('内','之内') or
                 (not match[5] and _actions(q)=={'借阅'} and _actions(source)=={'借阅'}
                  and not re.search('续借|代借|转借|借出|借给|借来|外借|归还|还书',q+source)))
                and not _RELATIVE.search(q) and
                len(intervals)==1 and _duration(intervals[0])[1:]==_duration(match)[1:] and
                bool(_actions(q) & _actions(source)))
    if direction and direction != '提前':
        event = q[max(0, match.start()-2):match.start()]
        if len(event) != 2 or event+direction not in source:
            return False
    return any(_duration(m) == _duration(match) for m in intervals)


def _has_count(source, unit):
    unit = '[人位]' if unit in ('人','位') else re.escape(unit)
    return bool(re.search(r'\d+\s*(?:个)?'+unit+r'(?!次|数|置)', source))


def count_question_form(d, q):
    """Mark only a verified trailing classifier as question language."""
    for match in _ASK_UNIT.finditer(q):
        if (match[0].startswith('多少') and len(match[1]) == 1 and
                not q[match.end():].strip(' 吗呀呢啊。?!') and not condition_mismatch(d,q)):
            return q[:match.start()]+'多少'+q[match.end():]
    return q


def review_wording(d, question) -> str | None:
    """Return a comparison form only. Never supply an answer or fill a number.

    The caller must check the original boundaries and fully revalidate this
    form. Do not rewrite multiple requests or choose between several rules.
    """
    q = norm(question)
    subject = norm(d['subject'])
    clauses = _statements(d)
    if q.count(subject) != 1:
        return None
    before, after = q.split(subject)
    body = before+' '+after
    if len([s for s in _SPLIT.split(body) if s.strip()]) != 1:
        return None
    if len(clauses)>1:
        part = _plain(body)
        shared = _anchors(part) & set().union(*map(_anchors, clauses))
        clauses = [c for c in clauses if shared <= _anchors(c) and _compatible(part, c)]
    if len(clauses) != 1:
        return None
    source = clauses[0]
    # Demand a shared object or action independent of the name and question.
    if not (_actions(body) & _actions(source) or _anchors(_WHEN.sub(' ', body)) & _anchors(source)):
        return None
    def rewrite(text):
        def interval(match):
            if match[2]=='几' and _duration_asked(text, match, source):
                return match[0].replace('几','多少')
            return match[0]
        def count(match):
            if _has_count(source, match[1]):
                return match[0].replace('几','多少')
            return match[0]
        text = _COURTESY.sub('请问', text)
        text = _LIMIT.sub(interval, text)
        text = _ASK_UNIT.sub(count, text)
        if _CLOCK.search(source) and _WHEN.search(text):
            text = _WHEN.sub('几点', text)
            end = _END.search(source)
            if end and not _START.search(source):
                text = re.sub('最晚到|最迟到|最迟|最晚|截止|截至|停止|结束|到(?=几点)', end[0], text)
        return text
    result = rewrite(before) + subject + rewrite(after)
    return result if result != q else None


def _reversed(q, source):
    # Look for the same two spans in reversed roles. Keep the subject here
    # because it may be one side of the relation. Ignore incidental spacing.
    q, source = (re.sub(r'[\s,]', '', s) for s in (q, source))
    for verb in _DIRECTION.finditer(source):
        left = source[max(0,verb.start()-12):verb.start()]
        right = source[verb.end():verb.end()+12]
        for v in ('到至去' if verb[0] in '到至去' else (verb[0],)):
            for n in range(2, len(left)+1):
                tail = v + left[-n:]
                if tail not in q:
                    continue
                for m in range(2, len(right)+1):
                    flipped = right[:m] + tail
                    if flipped in q and flipped not in source:
                        return True
    return False


def _compatible(q, source):
    source, q = align_clauses(source, _NEUTRAL.sub(' ', q))
    if _wrong_action(q, _actions(source)):
        return False
    if logic_change(q, source) or (_WAIVER.search(q) and not _WAIVER.search(source)):
        return False
    if _MANDATORY.search(q) and _WAIVER.search(source):
        return False
    if set(_BOUND.findall(q)) - set(_BOUND.findall(source)):
        return False
    if any(span not in source for span in _ALL.findall(q)):
        return False
    if _START.search(q) and not _START.search(source):
        return False
    if _END.search(q) and not _END.search(source):
        return False
    if re.search('哪天|哪一天|几号',q) and not _DAY.search(source):
        return False
    if _WHEN.search(q) and not (_CLOCK.search(source) or _DAY.search(source)):
        return False
    if set(_CLOCK_EDGE.findall(q)) - set(_CLOCK_EDGE.findall(source)):
        return False
    for unit in _ASK_UNIT.findall(q):
        if not _has_count(source, unit):
            return False
    if set(_VALUE.findall(q)) - set(_VALUE.findall(source)):
        return False
    for match in _LIMIT.finditer(q):
        if not match[2].isdigit():
            if not _duration_asked(q, match, source):
                return False
        elif not any(m[2] == match[2] and _duration(m) == _duration(match)
                     for m in _LIMIT.finditer(source)):
            return False
    return True


def condition_mismatch(d, question) -> str:
    """An additional veto, never a replacement for the ordinary scope checks."""
    if _RECALL.search(norm(question)):
        return 'scope_or_time'
    if future_request(question):
        return 'relative_period'
    q = _plain(per_event_wording(d,question)).replace(_plain(d['subject']), ' ')
    clauses = _statements(d)
    conflict = _explicit_conflict(q, ' '.join(clauses), _plain(d['scope']))
    if conflict:
        return conflict
    content = _COURTESY.sub('', q).strip(' 的呢吗啊呀?。!,')
    if not re.search(r'[\u3400-\u9fffa-z0-9]', content) or not clauses:
        return 'unbound_request'
    if _reversed(_plain(question), _plain(d['statement'])):
        return 'clause_mismatch'
    terms = list(map(_anchors, clauses))
    vocabulary = set().union(*terms)
    purposes = set().union(*map(_actions, clauses))
    common = set(range(len(clauses)))
    complete = True
    for part in _parts(q):
        if _wrong_action(part, purposes):
            return 'action_mismatch'
        # All fragments specific to the statement must be witnessed in ONE
        # clause, even when the same numbers occur elsewhere in that record.
        shared = _anchors(part) & vocabulary
        matches = {i for i,c in enumerate(clauses)
                   if shared <= terms[i] and _compatible(part, c)}
        if not matches:
            return 'clause_mismatch'
        common.intersection_update(matches)
        complete &= any(part.rstrip('吗呢呀啊') == clauses[i] for i in matches)
    # A comma may separate a topic from its question. Never let the two
    # fragments select different rules. Full clauses may be asked together.
    if len(common) != 1 and not complete:
        return 'clause_mismatch'
    return ''


def history_hint(d, q) -> float:
    """Bounded tie breaker within one subject/topic tier. Never admits a row."""
    from .attribution import binds
    if not q:
        return 0.0
    q = norm(q)
    names = [d['subject'], *d.get('aliases', ())]
    for name in sorted(map(norm, names), key=len, reverse=True):
        if name in q:
            if not binds(name,q) or re.search(r'[新旧老大小副非原]\s*'+re.escape(name),q):
                return 0.0
            q = q.replace(name, ' ')
    inquiry = _plain(q)
    action = _actions(inquiry)
    boundary = bool(_END.search(inquiry) or _START.search(inquiry))
    clock = bool(_WHEN.search(inquiry))
    if not (action or boundary or clock):
        return 0.0
    clauses = _statements(d)
    shared = _anchors(inquiry) & set().union(*map(_anchors, clauses))
    for clause in clauses:
        if shared <= _anchors(clause) and action <= _actions(clause) and _compatible(inquiry,clause):
            return 4.0*bool(action) + 3.0*boundary + 1.0*clock
    return 0.0
