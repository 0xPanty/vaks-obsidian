"""Bind simple revised rules to complete statements, with no fuzzy fallback.

A form that fits this grammar is still a claim *by* a writer. It is not
verification of either the writer's identity or their authority. The signer
must make that judgment. A partial match cannot discharge an old hold.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from pathlib import PurePosixPath

from .neutrality import _ID

from .language import norm, cn_int
from .schedule42 import clock_parts, _ACTION, _TIME

# Exact, bounded alternatives for a single deadline. Scope and action
# are non-optional on the source side.
_FINAL = r'(?:最终|正式|再次|经复核|复核后|现)?(?:裁定|更正|纠正|确认执行|确认恢复|恢复适用|核定|决定执行|决定|修订|修正|统一执行|确认|明确)'
_WRITER = r'(?:管理处|管理方|办公室|管理部门|管理委员会|组委会|负责人|事务处|教务处|秘书处|主管部门|主办方|服务处|总部|管理局|运营方|理事会|委员会|馆方|校方|官方|管理部)?'
_PUBLISH = re.compile(rf'^{_WRITER}(?P<act>{_FINAL}|发布通知|公告|通知|通告|新规|新规定|现规定)[:,]?')
_AUTHORITATIVE = re.compile(_FINAL)
_CONTEXT_RISK = re.compile(
    r'习题|练习|培训|样张|样品稿|模拟|剧情|剧本|道具|示范|举例|示例|场景假设|试题|试卷|草案|草稿|拟议|仅供|'
    r'无效|撤销|撤回|作废|假设|传言|引用|转载|旧版|历史|待核|存疑|未经|未获|待定|以往|问答|测试|反例|'
    r'example|fiction|draft|void|sample|mock|quiz|rehearsal|expired|archived|cancel|repost|test[-_ ]?case',re.I)
_DATE = re.compile(r'^(?:自|从)(?:(\d{4})年)?([一二三四五六七八九十\d]{1,3})月([一二三四五六七八九十\d]{1,3})日(?:起|生效),?')
_ISO = re.compile(r'^(?:自|从)(\d{4}-\d\d-\d\d)(?:起|生效),?')
_DEADLINE = re.compile(
    rf'(?P<action>{_ACTION})(?:的)?(?:截止(?:时刻|时间)?|截至|截止至|时限|截止点|截止时限|最晚时间|最后时刻|最迟时刻|最后时间|受理截止时间)'
    rf'(?:为|是|仍为|定为|定在|改至|改为|改到|更正为|调整到|调整至|调整为|提前至|提前到|延后至|延至|延长至|推迟至|确定为|:)?'
    rf'(?P<clock>{_TIME})')
_END_FIRST = re.compile(
    rf'(?:(?:在|于|改为|现定于|调整为|提前至|延至|最迟于|统一于)?({_TIME})(?:停止|截止|结束)({_ACTION}))')
_AS_VALUE = re.compile(
    rf'(?:({_ACTION})(?:仍|依旧)?以({_TIME})为准|(?:仍|依旧)?以({_TIME})为({_ACTION})(?:时限|截止(?:时间)?))')
_CARDINAL=r'(?:[1-9]\d{0,3}|[一二两三四五六七八九]|[二三四五六七八九]?十[一二三四五六七八九]?)'
_UNIT=r'(?:本|册|套|份|件|张|枚|个|箱|包|台|人|位|名|次)'
_OBJECT=r'(?:纸质图书|图书|书籍|书|资料|画册|教材|杂志|期刊|行李|包裹|样品|门票|车票|票|纪念品|礼品|设备|工具|物品|展品|展板)'
_VERB=r'(?:借阅|借|领取|携带|提交|购买|寄送|托运|申请|预订|预约|兑换|接收)'
_BOUND=re.compile(
    rf'(?P<per>每人每次|每位每次|每次|单次|每人|每位|每单|每日|每天|每周|每月)'
    rf'(?:(?:可)?(?:最多可?|至多可?|限|只能|仅可|仅能|只可)(?P<action>{_VERB})(?P<num>{_CARDINAL})(?P<unit>{_UNIT})(?P<obj>{_OBJECT})'
    rf'|(?P<verb>{_VERB})(?P<object>{_OBJECT})(?P<dimension>数量|件数|册数)?(?:上限|限额)'
    rf'(?:为|是|改为|调整为|下调为|上调为|更正为|降至|调整至|增至|调至|:)?(?P<count>{_CARDINAL})(?P<measure>{_UNIT}))')
_FREQUENCY=r'(?:每人每次|每位每次|每次|单次|每人|每位|每单|每日|每天|每周|每月)'
# A negative cap ("not more than") is not interchangeable with the negation
# of a cap. The entire action, frequency and measured object must be present.
_LIMIT_TEXT=re.compile(
    rf'(?P<per>{_FREQUENCY})(?P<verb>{_VERB})的?(?P<obj>{_OBJECT})'
    rf'(?P<dimension>数量|件数|册数)?(?:不得超过|不能超过|不超过|至多为|最多为|最多|至多|上限是|上限为|上限改为)'
    rf'(?P<num>{_CARDINAL})(?P<unit>{_UNIT})')
_LIMIT_TOPIC=re.compile(
    rf'(?P<obj>{_OBJECT}),(?P<per>{_FREQUENCY})(?P<verb>{_VERB})'
    rf'(?:不得超过|不能超过|不超过|至多为|最多为|最多|至多)(?P<num>{_CARDINAL})(?P<unit>{_UNIT})')
_LIMIT_TRANSITION=re.compile(
    rf'(?P<per>{_FREQUENCY})(?P<verb>{_VERB})的?(?P<obj>{_OBJECT})'
    rf'(?P<dimension>数量|件数|册数)?上限(?:由|从)(?P<old>{_CARDINAL})(?P<u1>{_UNIT})'
    rf'(?P<dir>(?:下调|上调|调整|降低|增加|减少|提高|调低|调高|改)(?:为|至|到))'
    rf'(?P<new>{_CARDINAL})(?P<u2>{_UNIT})')


def _dimension_ok(m,unit):
    name=m.groupdict().get('dimension')
    return name in (None,'数量') or name==unit+'数'


def _upper(m,number,unit):
    return Rule('quantity',{'借':'借阅'}.get(m['verb'],m['verb']),_count(number),
                unit,{'书':'图书','书籍':'图书'}.get(m['obj'],m['obj']),_period(m['per']))


# Compare permissions and duties literally. No synonym expansion is allowed
# here, in particular a change in polarity has to be written in the source.
_DUTY=re.compile(
    r'(?P<mode>允许|可以|不得|不许|禁止|严禁|无需|无须|免于|不必|不可|必须|需要|可|须|应当|应|需)'
    r'(?P<action>携带|领取|出示|提交|登记|预约|使用|缴纳|持有|进入|乘坐|申请|托运|借阅|购买|兑换|办理|穿戴|开放|参加|运送|通行|存放|查阅|交回|归还)'
    r'(?P<object>[\u3400-\u9fffA-Za-z0-9]{0,40})')
_CLOCK_SIGNAL=re.compile(r'(?:\d{1,2}:\d\d|[〇零一二两三四五六七八九十\d]+[点时])')
_CAP_SIGNAL=re.compile(r'(?:最多|至多|上限|限借|限带|限领|限购|限收|限寄|限额|只能|仅可|仅能|只可)')
_NEUTRAL_TITLE=re.compile(r'(?:正式)?(?:公告|通知|通告|更正|更正公告|更正通知|管理规定|新规定|时间表|生效通知|修订公告)')
_FILE=re.compile(
    r'(?:ruling|answer|response|reply|issue|issued|corrected|final|correction|reinstate|clarify|later|plan|planned|schedule|scheduled|future|'
    r'authority|resolution|notice|rule|confirmed|replacement|update|updated|policy|revision|second|order|revised|'
    r'errata|decision|base|instant|now|today|newer|third|original|independent|alternative|urgent|reinstatement|'
    r'conflict|counter|official|amendment|rev|amend|law|public|proof|fix|version|record|settle|verdict|'
    r'决定|裁定|正式裁定|原件|更正|修订|更正通知|新通知|新规|裁定书|更正决定|管理规定|规定|通告|公告|'
    r'通知|正式通知|正式公告|发文|原文|文件|原规则|新规则|补充通知|材料|制度|修正|勘误)(?:[-_]?\d{1,6})?')
_DIR=re.compile(r'(?:公告|通知|原件|原文|规定|文件|rules|policies|notes|sources|notices|documents|\d{4})')
_DATE_KEYS=frozenset({'valid_from','effective','valid_to'})


@dataclass(frozen=True)
class Rule:
    kind: str
    action: str
    value: int | str
    unit: str
    item: str=''
    frequency: str=''


@dataclass(frozen=True)
class Match:
    required: bool
    allowed: bool
    final: bool=False
    reason: str=''
    kind: str=''
    title_role: bool=False
    issuer_line: int=0

    def summary(self):
        return dict(kind=self.kind,matched=self.allowed,reason=self.reason,
                    title_used=self.title_role,authority_verified=False,
                    **({'issuer_line':self.issuer_line} if self.issuer_line else {}),
                    instruction='仍须人工核实发文权限、版本、适用对象和例外。')


def _count(s):
    return int(s if s.isdigit() else cn_int(s))


def _period(period):
    return {'单次':'每次','每位':'每人','每位每次':'每人每次','每天':'每日'}.get(period,period)


_DAY_CLOCK=re.compile(rf'(上午|早上|凌晨|下午|傍晚|晚上|中午)({_TIME})')
_TRANSITION=re.compile(
    rf'(?P<name>(?P<action>{_ACTION})的?(?:截止(?:时间|时刻)?|截至|时限|最晚时间))'
    rf'(?:由|从)(?P<old>{_TIME})(?:改为|调整至|调整为|改到|改至|提前至|提前到|推迟至|延后至|延至)'
    rf'(?P<new>{_TIME})')


def absolute_time(text):
    """Only unambiguous parts of the day. Keep all other words intact."""
    def convert(m):
        value=clock_parts(m[2])
        if not value:
            return m[0]
        h,mins=value
        if m[1] in ('上午','早上') and 1<=h<12:
            pass
        elif m[1]=='凌晨' and 0<=h<6:
            pass
        elif m[1] in ('下午','傍晚','晚上') and 1<=h<12:
            h+=12
        elif m[1]=='中午' and h==12:
            pass
        else:
            return m[0]
        return f'{h:02d}:{mins:02d}'
    # Do not repair contradictory expressions such as 15点整半.
    whole=r'(?<=[时点])整(?=$|停止|截止|结束|改为|改到|改至|调整|提前|延后|推迟|延至|为准)'
    return _DAY_CLOCK.sub(convert,re.sub(whole,'',text))


def _direction_valid(first,wanted,line):
    if not first or first.kind!=wanted.kind or first.kind not in ('deadline','quantity'):
        return True
    if re.search(r'提前[至到]|下调为|降至',line):
        return wanted.value<first.value
    if re.search(r'延[长后]?至|推迟至|上调为|增至',line):
        return wanted.value>first.value
    return True


def _rule(text):
    if len(text)>160:
        return None
    text=absolute_time(text.removeprefix('的'))
    cap=_BOUND.fullmatch(text)
    if cap:
        if not _dimension_ok(cap,cap['unit'] or cap['measure']):
            return None
        action=cap['action'] or cap['verb']
        item=cap['obj'] or cap['object']
        return Rule('quantity',{'借':'借阅'}.get(action,action),_count(cap['num'] or cap['count']),
                    cap['unit'] or cap['measure'],{'书':'图书','书籍':'图书'}.get(item,item),_period(cap['per']))
    if limit:=(_LIMIT_TEXT.fullmatch(text) or _LIMIT_TOPIC.fullmatch(text)):
        if not _dimension_ok(limit,limit['unit']):
            return None
        return _upper(limit,limit['num'],limit['unit'])
    duty=_DUTY.fullmatch(text)
    if duty:
        return Rule('duty',duty['action'],text,'literal')
    for rx in (_DEADLINE,_END_FIRST,_AS_VALUE):
        m=rx.fullmatch(text)
        if m:
            if rx is _DEADLINE:
                clock,action=m['clock'],m['action']
            elif rx is _END_FIRST:
                clock,action=m[1],m[2]
            else:
                clock,action=m[2] or m[3],m[1] or m[4]
            value=clock_parts(clock)
            if value:
                return Rule('deadline',action,value[0]*60+value[1],'minute')
    # The controlled grammar will never enumerate every possible verb.
    # Outside it accept only an exact, complete single predicate. In
    # particular do not remove a negation or infer an object's identity.
    if re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9]{2,100}',text):
        return Rule('literal','verbatim',text,'literal')
    return None


def _plain(s):
    raw=re.sub(r'[。.]\Z','',norm(s.strip()))
    # Editorial spacing is not a licence to join two numbers, erase a
    # condition or convert a heading into evidence.
    return re.sub(r'(?<=[\u3400-\u9fff,:]) +(?=[\u3400-\u9fff0-9])|(?<=[0-9]) +(?=[\u3400-\u9fff])','',raw)


def _scope(d):
    subject=norm(d['subject'])
    scope=norm(d['scope'])
    # Never drop a registered geographic qualifier or invent one from
    # a different city. A full location is required on the source as well.
    if subject and subject in scope and not scope.startswith(subject):
        origin=scope.partition(subject)[0]
        if (re.fullmatch(r'[\u3400-\u9fff]{1,8}[省市县区镇]',origin) and
                not re.search(r'仅|非|禁|除|限|不|只|无|未|以外|之外',origin)):
            subject=origin+subject
    if scope.startswith(subject):
        scope=scope[len(subject):].removeprefix('的')
    return subject,scope


def _suffix(text,subject,local):
    if text.startswith(subject):
        text=text[len(subject):].removeprefix('的')
    if text.startswith(local):
        return text[len(local):].removeprefix('的')
    return None


def _claim(d,*,premise=False):
    subject,local=_scope(d)
    raw=_plain(d['statement'])
    rest=_suffix(raw,subject,local)
    if rest is not None:
        return _rule(rest)
    # Short restatements may use the explicitly selected venue but may
    # never silently supply a different role, direction, action or purpose.
    site=re.match(r'([东西南北中](?:馆|厅|楼|站|门|区|院))(.+)',local)
    if not site:
        return None
    rest=_suffix(raw,subject,site[2])
    if rest is not None:
        return _rule(rest)
    # A consignment-specific consequence requires a separate premise.
    if premise:
        p=re.fullmatch(rf'本批{re.escape(site[2])}须在{re.escape(site[1])}({_TIME})停止({_ACTION})前交到',raw)
        if p:
            return _rule(p[1]+'停止'+p[2])
    return None


def _dated(text,d):
    m=_DATE.match(text) or _ISO.match(text)
    if not m:
        return text
    if not d.get('since'):
        return None
    start=date.fromisoformat(d['since'])
    if m.re is _ISO:
        return text[m.end():] if start.isoformat()==m[1] else None
    if ((m[1] and int(m[1])!=start.year) or _count(m[2])!=start.month or _count(m[3])!=start.day):
        return None
    return text[m.end():]


def _weekday(line,d,recorded):
    tail=re.search(r',(?:自|从)本(?:周|星期)([一二三四五六日天])(?:起|开始|生效)$',line)
    if not tail:
        return line
    if not recorded or not d.get('since'):
        return ''
    anchor=date.fromisoformat(recorded)
    weekday='一二三四五六日'.index(tail[1].replace('天','日'))
    expected=anchor+timedelta(days=weekday-anchor.weekday())
    return line[:tail.start()] if expected.isoformat()==d['since'] else ''


def _opening(line,subject,scope,d,*,prior=None):
    if not line.startswith(subject):
        return None,False
    after=line[len(subject):]
    # A department can be named between the issuer and the amendment.
    # Its exact venue must already be the one in the signed scope.
    site=re.match(r'[东西南北中](?:馆|厅|楼|站|门|区|院)',scope)
    if site and after.startswith(site[0]) and _PUBLISH.match(after[site.end():]):
        scope=scope[site.end():]
        after=after[site.end():]
        if not scope:
            return None,False
    marker=_PUBLISH.match(after)
    if marker:
        after=after[marker.end():]
    after=_dated(after,d)
    if after is None:
        return None,False
    after=after.removeprefix('的')
    if not after.startswith(scope):
        return None,False
    remaining=absolute_time(after[len(scope):])
    cap=_LIMIT_TRANSITION.fullmatch(remaining.removeprefix('的'))
    if cap:
        before=_upper(cap,cap['old'],cap['u1'])
        after_cap=_upper(cap,cap['new'],cap['u2'])
        if before!=prior or before.unit!=after_cap.unit or not _dimension_ok(cap,before.unit):
            return None,False
        direction=cap['dir'][:-1]
        if (direction in ('下调','降低','减少','调低') and before.value<=after_cap.value
                or direction in ('上调','增加','提高','调高') and before.value>=after_cap.value):
            return None,False
        return after_cap,bool(marker and _AUTHORITATIVE.fullmatch(marker['act']))
    transition=_TRANSITION.fullmatch(remaining.removeprefix('的'))
    if transition:
        before=_rule(transition['name']+'为'+transition['old'])
        if not before or before!=prior:
            return None,False
        remaining=transition['name']+'为'+transition['new']
    if marker and _AUTHORITATIVE.fullmatch(marker['act']):
        # A correction of an explicitly signed single time field can
        # inherit its endpoint. A generic time of day cannot supply one.
        m=re.fullmatch(rf'({_ACTION})时间(?:为|更正为|改为)({_TIME})',remaining)
        if m and m[1]+'时间' in norm(d['topic']):
            remaining=m[1]+'截止时间为'+m[2]
    if marker and '恢复' in marker[0]:
        remaining=re.sub(r'的原(?:规定|时限|规则)$','',remaining)
    # A literal "以...为准" by the stated issuer is itself a ruling.
    final=bool((marker and _AUTHORITATIVE.fullmatch(marker['act'])) or
               remaining.endswith('为准'))
    return _rule(remaining),final


def _label(text,d,subject,scope,wanted):
    """Filing labels may repeat the exact matter and its descriptive fields.

    Never infer a legal authority, a period or an extra condition from a
    filename. A differing venue, audience, date or operation stays unresolved.
    """
    if not text or len(text)>110 or _CONTEXT_RISK.search(text):
        return False
    text=text.removeprefix('关于')
    text=text.removeprefix(subject).removeprefix('的')
    if _NEUTRAL_TITLE.fullmatch(text) or text in (norm(d['topic']),scope):
        return True
    text=text.removeprefix(scope).removeprefix('的')
    names={norm(d['topic'])}
    if wanted.kind in ('deadline','quantity'):
        verb=wanted.action
        names.update([verb,'办理'+verb])
        if wanted.item:
            names.update([wanted.item+verb,verb+wanted.item,verb+'的'+wanted.item])
        measures=(('时间','时刻','截止时间','截止时刻','时限','截止','安排')
                  if wanted.kind=='deadline' else ('数量','上限','限额','数量上限'))
        if wanted.kind=='quantity':
            measures+=({'件':('件数','件数上限'),'册':('册数','册数上限')}.get(wanted.unit,()))
        names.update(base+term for base in tuple(names) for term in measures)
    suffix=r'(?:的)?(?:调整|修订|更正|修正|变更)?(?:公告|通告|通知|办法|规定|细则|规则|说明|制度|安排|决定|裁定)?'
    return any(name and text.startswith(name) and re.fullmatch(suffix,text[len(name):]) is not None
               for name in names)


def _context(note,ref,d,subject,scope,wanted):
    """Return (valid context, formal heading). Do not disclose hidden text."""
    title=norm(str(note.meta.get('title','')))
    path=PurePosixPath(norm(note.path))
    # A filename can be the only place that says the order was rescinded.
    # Accept opaque codes and known filing labels, not arbitrary prose.
    stem=path.stem.removeprefix(subject)
    if (path.suffix!='.md' or any(not _DIR.fullmatch(p) for p in path.parts[:-1])
            or not (_ID.fullmatch(stem) or _FILE.fullmatch(stem) or _NEUTRAL_TITLE.fullmatch(stem)
                    or re.fullmatch(_WRITER+_FINAL,stem) or _label(path.stem,d,subject,scope,wanted))
            or _CONTEXT_RISK.search(norm(note.path)+' '+title)):
        return False,False
    allowed=_DATE_KEYS|{'vaks_id','title','domain','status','type','kind'}
    if set(note.meta)-allowed or any(not isinstance(v,str) for v in note.meta.values()):
        return False,False
    front=note.lines[:note.front_end]
    if front and (len(front)!=len(note.meta)+2 or not all(
            re.fullmatch(rf'{re.escape(k)}: +(?:{re.escape(v)}|"{re.escape(v)}"|\'{re.escape(v)}\') *',row)
            for (k,v),row in zip(sorted(note.meta.items()),sorted(front[1:-1])))):
        return False,False
    if any(norm(note.meta.get(k,'')) not in ('','official','policy','rule','notice','active','current',
             'published','有效','现行','正式','规则','公告','通知','规定') for k in ('status','type','kind')):
        return False,False
    if 'valid_from' in note.meta and 'effective' in note.meta:
        return False,False
    if ref['start']!=ref['end'] or ref['start']<=note.front_end:
        return False,False
    for k in _DATE_KEYS & note.meta.keys():
        try:
            day=date.fromisoformat(note.meta[k]).isoformat()
        except (TypeError,ValueError):
            return False,False
        if k!='valid_to' and d.get('since') and day>d['since']:
            return False,False
        if k=='valid_to' and d.get('until') and day<d['until']:
            return False,False
    heading=False
    if title and not _NEUTRAL_TITLE.fullmatch(title):
        heading=bool(re.fullmatch(re.escape(subject)+_WRITER+_FINAL,title))
        if heading:
            heading=next((i for i,v in enumerate(front,1) if v.startswith('title:')),0)
            if not heading:
                return False,False
        if not heading and not _label(title,d,subject,scope,wanted):
            return False,False
    issuers=[(0,heading)]
    for i,line in enumerate(note.lines[note.front_end:],note.front_end+1):
        if i==ref['start'] or not line.strip():
            continue
        text=_plain(line)
        if _CONTEXT_RISK.search(text):
            return False,False
        if i<ref['start'] and (label:=re.fullmatch(r'(#{1,6}) +(.+)',text)):
            # Use the heading stack *at the quoted line*. A sibling ends
            # the previous issuer's section. A parent may still apply.
            if line.startswith(('    ', '\t')):
                return False,False
            level=len(label[1])
            while issuers[-1][0]>=level:
                issuers.pop()
            if re.fullmatch(re.escape(subject)+_WRITER+_FINAL,label[2]):
                issuers.append((level,i))
            elif not _label(label[2],d,subject,scope,wanted):
                return False,False
            heading=issuers[-1][1]
            continue
        # A prior, superseded notification in the same document must
        # describe this exact matter. No later competing rule may follow.
        if i<ref['start']:
            prior,final=_opening(text,subject,scope,d)
            if prior==wanted and not final:
                continue
        if re.fullmatch(re.escape(subject)+r'的?(?:绿植|花卉|园林|盆栽)养护由(?:花圃|园艺|绿化|后勤)组负责',text):
            continue
        return False,False
    return True,heading


def competing(note,ref,d,recorded=None):
    """An unsupported rule cannot be hidden next to a correct citation.

    A separate roster, schedule of deliveries or route fact may still be a
    genuine premise. Classify by the stated issue, not by position in a list.
    """
    subject,scope=_scope(d)
    # A location has to be present to *support* the new judgment. Potential
    # conflicts must still match the registered name without that location,
    # including its registered aliases and an unbound relative date.
    names=tuple(norm(v) for v in (d['subject'],*d.get('aliases',())) if v)
    # Titles and earlier sections are possible *negative* context only.
    # Do not turn this broad scan into proof of attribution or authority.
    context=[norm(note.path),norm(str(note.meta.get('title','')))]
    context.extend(_plain(line) for line in note.lines[note.front_end:ref['start']-1]
                   if line.strip().startswith('#') or any(name in norm(line) for name in names))
    linked=any(name in text for name in names for text in context)
    if linked and any(re.search(r'撤销|作废|废止|撤回|终止|失效|否决|无效',v) for v in context):
        return True
    for i in range(ref['start']-1,ref['end']):
        raw=_plain(note.lines[i])
        text=_weekday(raw,d,recorded) or raw
        named=linked or any(v in text for v in names)
        rule,_=_opening(text,subject,scope,d)
        if (rule or _rule(_suffix(text,subject,scope) or '')
                or (scope in text and (named or text.startswith(scope)))
                or (named and re.search(
                    r'撤销|撤回|作废|废止|撤消|只供|专供|无权|无.{0,8}权|一律|禁止|拒绝|不再|按新|暂停|不许|取消|限制|例外|除外|须|不得',text))):
            return True
    return False


def quoted_value(d,*,require_issuer=False):
    """A full attributed line still has to be one recognized value rule."""
    subject,scope=_scope(d)
    line=_plain(d['statement'])
    if not scope or not line.startswith(subject):
        return None
    rest=line[len(subject):]
    issuer=_PUBLISH.match(rest)
    if require_issuer and not issuer:
        return None
    if issuer:
        if not _AUTHORITATIVE.fullmatch(issuer['act']):
            return None
        rest=rest[issuer.end():]
    rest=rest.removeprefix('的')
    if not rest.startswith(scope):
        return None
    value=_rule(rest[len(scope):])
    return value if value and value.kind in ('deadline','quantity') else None


_FORMAL_DIGIT=str.maketrans('壹贰弍弐叁参肆伍陆柒捌玖拾','一二二二三三四五六七八九十')
_OLD_CLOCK=re.compile(r'(?<![0-9])([0-9]{1,2})[ \t]*[:.][ \t]*([0-9]{2})(?![0-9])')
_OLD_PARTS=re.compile(r'[壹贰弍弐叁参肆伍陆柒捌玖拾零〇一二两三四五六七八九十]{1,8}(?=[点时分]|'+_UNIT+r')')


def _old_measure(text):
    """For historical vetoes alone. Never repair a new claim or a new source."""
    digits=_OLD_PARTS.sub(lambda m:m[0].translate(_FORMAL_DIGIT),text)
    return _OLD_CLOCK.sub(r'\1:\2',digits)


def restoration_order(d,raw):
    """A matching bound value may be a reinstatement, not an original change."""
    subject,scope=_scope(d)
    line=_plain(raw)
    if not scope or not line.startswith(subject):
        return False
    marker=_PUBLISH.match(line[len(subject):])
    return bool(marker and '恢复' in marker['act'] and
                re.search(r'的原(?:规定|时限|规则)$',line))


def changed_value(original,decision):
    """Compare recognized quantities or deadlines regardless of attribution style."""
    def parsed(d):
        return quoted_value(d) or _claim(d)
    before,after=parsed(original),parsed(decision)
    if not before or not after or after.kind not in ('quantity','deadline'):
        return None
    # A fresh confirmation after a dispute can explicitly keep the old
    # value. Its own directive, issuer and check_routes gates still apply.
    return after if before!=after else None


def prior_value(note,d,value):
    """Veto only. An attribution, line break or numeric spelling is not freshness."""
    _,scope=_scope(d)
    text=_old_measure(_plain('\n'.join([note.path,*note.lines])))
    names=(scope,d['subject'],*d.get('aliases',()))
    if not any(norm(v) in text for v in names if v):
        return any(_rule(line)==value for line in re.split(r'[。;!?\n]',text) if line)
    # A scoped upper bound can be restated without repeating the verb.
    # A clock in an unrelated appointment is not by itself a deadline.
    local=bool(scope and scope in text)
    if value.kind=='deadline':
        related=value.action in text or local and re.search(r'截止|截至|时限|最晚|最迟|停止|结束',text)
        return bool(related) and any(
            (hm:=clock_parts(m[0])) and hm[0]*60+hm[1]==value.value
            for m in re.finditer(_TIME,absolute_time(text)))
    action='借' if value.action=='借阅' else value.action
    related=action in text or (local and value.item and value.item in text and
                   re.search(r'上限|限额|不超过|不得超过|最多|至多',text))
    return bool(related) and any(
        _count(m[0])==value.value for m in re.finditer(rf'{_CARDINAL}(?={re.escape(value.unit)})',text))


def bind_rule(note,ref,d,old,*,premise=False,recorded=None,exact=False,guarded=False):
    """Check the whole current source for a known rule, including its header.

    'required' prevents a failed structured check falling back to looser
    matching. Unknown rule types still use the existing manual process.
    """
    first=_claim(old,premise=premise)
    if not first and (guarded or exact):
        first=quoted_value(old)
    wanted=_claim(d,premise=premise)
    if not wanted and exact and first and d['statement']==note.lines[ref['start']-1]:
        wanted=quoted_value(d)
    if not (first or wanted):
        # An attempt to rewrite a recognized kind with an unsupported value
        # or comparison is not a valid reason to abandon the stronger check.
        raw=norm(d['statement'])
        if not (_CLOCK_SIGNAL.search(raw) and re.search(_ACTION,raw)
                or _CAP_SIGNAL.search(raw) and re.search(_VERB,raw)
                or re.search(r'准许|允许|禁止|无权|不得|不许|严禁|有权|可(?:以)?[\u3400-\u9fff]|必须|应当|无需|无须',raw)):
            return Match(False,True)
    if not wanted:
        return Match(True,False,reason='新判断的对象、动作、数值或限制没有完整对应。')
    subject,scope=_scope(d)
    if not scope or _scope(old)!=(subject,scope):
        return Match(True,False,reason='需保持原主体和已核范围，范围改变须另核。')
    if first and (first.kind,first.action,first.item,first.frequency,first.unit)!=(
            wanted.kind,wanted.action,wanted.item,wanted.frequency,wanted.unit):
        return Match(True,False,reason='不能将另一事项、频率或单位作为原事项的更正。')
    valid,heading=_context(note,ref,d,subject,scope,wanted)
    if not valid:
        return Match(True,False,reason='标题、属文、时间或其他分句尚未核清。')
    line=_weekday(_plain(note.lines[ref['start']-1]),d,recorded)
    # Only the exact issuer's signed heading can carry the actor across
    # a line break. Merely sharing a topic or a path is insufficient.
    if heading and not line.startswith(subject) and line.startswith(scope):
        line=subject+line
    actual,formal=_opening(line,subject,scope,d,prior=first)
    if not _direction_valid(first,wanted,line):
        return Match(True,False,reason='提前、推迟或增减方向与原判断不符。')
    if not actual or actual!=wanted:
        return Match(True,False,reason='原句未完整支持所列主体、对象、动作、数值、单位和条件。')
    return Match(True,True,bool(formal or heading),kind=actual.kind,title_role=bool(heading),issuer_line=int(heading))
