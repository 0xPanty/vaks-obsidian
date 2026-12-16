"""Propose a concrete distinction to a reviewer, never auto-release a rule.

A single direct statement, readable editions and a closed description on
*both* sides are necessary. A low similarity score, a different city, or a
different noun alone proves nothing. New rules and dependencies remain open
world. A mixed or only partly understood document is never eligible here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
import re

from .language import cn_int, norm
from .neutrality import (_ANCESTOR, _CHORE, _MEET, _CAPTURE, _ORNAMENT, _FIELD,
                         _APPEARANCE, _HEADING, _ID, _unname,
                         plain_header, plain_front, body_text, linked_condition)
from .transfer import tokens

# Old claim forms with a definite, singular object. The routine does not
# try to decide implications between open-ended rules or classes of actors.
_NUMBER = r'(?:[1-9][0-9]{0,2}|[一二两三四五六七八九]|[二三四五六七八九]?十[一二三四五六七八九]?)'
_SPACE = r'(?:琴房|教室|练习室|会议室|自习室|排练厅|球场|球台|场地|录音棚|工作室|房间|展厅|演播室)'
_UNIT = rf'(?P<ordinal>{_NUMBER})号(?P<type>{_SPACE})'
_BOOK_UNIT = re.compile(rf'(?:可以|可|允许)(?:免费|付费)?(?:预约|使用|预订){_UNIT}')
# A fee on another numbered facility is narrower than a building outage,
# service suspension, general tariff or change to a pool of bookable rooms.
_DIFFERENT_CHARGE = re.compile(
    rf'(?:预约|使用|预订){_UNIT}(?:的费用)?(?:改为|调整为|现为|实行|开始|改为按|按)'
    rf'(?:(?:每|按)?(?:小时|次|天|日|场)(?:收取)?(?:{_NUMBER}元|收费|计费)|收费|免费)')
# A small set of known operating relationships. Lacking a relation here
# only routes the note to the normal review process.
_TARGETS=(
    ('booking',re.compile(r'(?:可|可以|允许)(?:免费|付费)?(?:预约|预订)(?:试航|试课|参观|课程|讲解|导览|体验课|试用|场地|座位|训练|自习|试听|试骑|试乘|活动)')),
    ('equipment',re.compile(r'(?:可|可以|允许)(?:凭(?:票|证|票根|门票|入场券|会员证)|免费)?(?:领取|借用|领用)(?:字幕器|讲解器|接收器|导览机|耳机|播放器|平板电脑|助听器|翻译机|放大镜|望远镜)')),
    ('access',re.compile(r'(?:可|可以|允许)(?:自行)?(?:自带|携带)(?:自用|个人)?(?:水杯|水瓶|水壶|雨具|背包|相机|摄影器材|食品|饮料|行李)(?:入场|进场|入馆|入园|上车)')),
    ('submission',re.compile(r'(?:最晚|最迟|应|须|必须)?(?:在|于)?[一二三四五六七八九十零两\d:时点半分]{2,10}(?:前)?(?:提交|递交|上传|交回)(?:实习|毕业|课程|在读|工作|身份|学籍|考试|报名|出勤)?(?:证明|申请|报告|作业|成绩单|名单|材料|论文|设计稿|表格)')),
    ('deadline',re.compile(r'(?:在|于)?[一二三四五六七八九十零两\d:时点半分]{2,10}(?:截止|停止|结束)(?:收件|取件|登记|报名|收稿|提交|入场|收货|报到)')),
    ('borrowing',re.compile(r'(?:每次|单次|每日)(?:最多|至多|限)?(?:可以|可)?借(?:阅)?[一二三四五六七八九十两\d]{1,4}(?:本|册)(?:图书|书籍|书)')),
)
# Explicit link markers in signed material take precedence over any parsing.
_DEPENDENT=re.compile(
    r'一旦|仅在|才可|任一|任意|任何|别称|又名|又称|原名|曾用|原称|时停止|即失效|即关闭|当[^，。,\s]{1,18}时|需要[^，。,\s]{1,18}才|提前完成|必须先|同时满足|只在|先决|前提|伴随|共同|相连|互通|一起|跨|联动|共用|共享|公用|统一|同步|合并|'
    r'覆盖|搭配|包含|关联|包括|全体|全场|全部|所有|全馆|等同|相当于|除.{1,15}外|代指|代表|意味着|表示|标志|'
    r'[前后]才能|后方可|时暂停|期间|故障|不可用|停止服务|闭馆|闭店|断电|取决|只要|先看|顺延|办理点|代替|替代|更名|改称')
# A code can propose another activity only when there is *no* remaining
# factual clause to interpret in the original proof. Permit administrative
# wording about checking the source, not unrestricted new factual assertions.
_AUDIT_WORD=re.compile(
    r'审核|复核|核实|核对|比对|确认|引述|对照|检查|查明|阅读|核查|查证|验证|看过|引用|可见|明确|载明|写明|列明|注明|说明|记载|直接|清楚|所列|所引|所述|'
    r'相关|有关|相应|现行|本次|当期|当前|原始|已知|对应|登记|发布|公布|正式|原有|当时|'
    r'人员|人群|条件|适用|范围|对象|例外|条文|内容|事项|主体|部门|服务|原件|原文|原句|原条款|引文|条款|文件|'
    r'规定|通知|办法|业务|办事|规则|来源|制度|资料|版本|公告|依据|证据|核验|时间|数值|陈述|文本|通告|决定|要求|'
    r'根据|按照|按|据|的|和|及|与|已|了|、|,|。|\.|:| ')
_REVIEW_ONLY=re.compile(
    r'(?:(?:其他|其它|另有|未列|未列明|不同)(?:书面)?(?:人|人群|人员|对象|情况|情形|情況|事项|范围|要求|地点|条件|例外|时段|通知|规则|资料)时?'
    r'(?:须|还须|需|需要|应)?(?:另行|重新|另)(?:核对|核|复核|查证|核实|核查)|仅适用于已列明的对象和事项|无|暂无|无例外|暂无例外|未列明)[。.]?')
_LABEL=re.compile(
    r'(?:(?:日常|早班|晚班|夜间|行政|办公室|后勤|设备|维修|前台|服务台|值班|工作|生活|内务|校务|教务|课堂|校园|员工|业务|'
    r'部门|社团|会议|周会|例会|早会|夜校|校内|现场|内部|本周|本月|今日|运营|交接|个人|值守|活动|保洁|维护|办事|服务|管理|'
    r'岗位|办公|例行|当班|午餐|食堂)(?:的|与|和)?){0,3}'
    r'(?:小记|杂记|笔记|日记|记录|纪要|手记|便签|备忘|速记|简记|台账|日志|事项|见闻|交接本|交接簿|交接|简报|日报|制度|手册|规程|说明|清单)')
_ROOM=r'(?:办公室|收发室|后勤部|保洁室|茶水间|档案室|食堂|卫生间|洗手间|打印室|资料室|前台|休息室|大堂|大厅|仓库|教室|仓储室|休息区|门卫室|走廊|走道|停车场|更衣室|值班室|会议室|餐厅|厨房|会议厅|接待室|楼梯口|门厅|院子|室内|楼下|楼上|后门|楼道)'
_PEOPLE=r'(?:门卫|门卫师傅|管理员|值班员|工作人员|同事|同事们|行政同事|员工|保洁人员|食堂师傅|师傅|园丁|职工|老师|后勤人员|清洁工|保洁员|维修师傅|维修工|后勤组|清洁组|行政组|工作人员们)'
_HOUR=r'(?:今天|今日|昨天|本周|早班|晚班|昨晚|今早|上午|下午|早上|晚上|午后|午间|清晨|傍晚|夜间|早晨|白天|清早|早间|午休时|下班前|下班后|午饭后|午饭前|午休后|中午)'
_PREFIX=rf'(?:{_HOUR})?(?:{_ROOM}的?)?(?:{_PEOPLE})?(?:今天|刚才|刚刚|已经|又|已|正|正在|刚|也)?'
_OBJECT=(r'(?:桌子|桌面|地板|窗台|窗户|桌布|台布|茶具|餐具|碗筷|碟子|碗碟|道具|文具|挂钟|钟表|地毯|垫子|脚垫|'
         r'鼠标|键盘|桌椅|椅子|座椅|台灯|灯泡|灯管|日光灯|照明灯|灯|墙壁|墙面|黑板|白板|长凳|文件夹|毛巾|手巾|抹布|'
         r'白板笔|黑板擦|桌垫|画框|台历|挂历|海报|贴纸|照片|相片|合影|墙纸|窗帘|花盆|盆栽|绿植|纸篓|垃圾桶|'
         r'办公桌|会议桌|值班桌|餐桌|餐椅|茶壶|办公用品|清洁用品|杯垫|纸巾|打印纸|复印纸|沙发|茶几|保温桶|'
         r'洗手液|橡皮|铅笔|毛笔|木凳|书架|书柜|钥匙|门锁|门垫|信箱|书签|扫把|笔筒|椅垫|桌旗|布旗|灯笼|花篮)')
_MOD=rf'(?:备用|旧|新|那|这|刚到的|办公用的|办公用|干净的|原来的|多余的|一共|几|{_NUMBER}){{0,2}}(?:把|个|串|条|盆|只|套|块|张|盏|幅|支|面|台|份|对|排|件|批)?(?:旧|新|备用)?'
_VERB=r'(?:清洁|清洗|维修|修理|清点|盘点|整理|收拾|清理|打扫|更换|替换|添置|擦拭|检查|冲洗|清扫|检修|修补|移动|摆放|归还|补充|安装|换|擦|洗|修|装|补|买|搬|挂|换上|洗好|收好|清理好|送回|修好|修完|换好|擦净|擦好|洗净|晾晒|洗干净|刷干净|擦干净|打包|归档|收起|放回|换掉|摆好|擦洗|洗完|拿回|放好|入库|登记|晒干|修复|补齐|补过|装好|收回|领回|摆回|装回|擦亮|归整|抹干|贴好|钉好|拆洗|洗过|寄回|重装|封存|发放|挂上|搬回|擦过|捡回|收进|找回|换过|洗涤|消毒|擦干)'
_NOMINAL_TASK=rf'{_MOD}(?P<object>{_OBJECT})(?:的)?(?:清点|盘点|维护|更换|清洗|保养|清洁|整理|维修|消毒)(?:工作)?'
_FRONTED_TASK=re.compile(rf'(?P<lead>{_PREFIX})完成(?P<aspect>了)?(?P<task>{_NOMINAL_TASK})')
_HOUR_RX=re.compile(_HOUR)
_TIMED_REPORT=re.compile(rf'{_HOUR}{_VERB}了{_MOD}{_OBJECT}')
_HOUSE=(
    re.compile(rf'{_PREFIX}(?:给|为)?(?:{_ROOM}|桌子|餐桌|办公桌|会议桌)?(?:里|内|上)?(?:的)?(?:完成|完成了)?'
               rf'{_VERB}了?{_MOD}(?P<object>{_OBJECT}|仓库)(?:了|来了|完毕)?'),
    re.compile(rf'{_PREFIX}(?:把|将)?(?:(?:饮水机|咖啡机|桌子|门口|洗手间|卫生间|柜子|门厅|楼梯)(?:底下|上面|旁边|下面|下|上|边|外|前|内)的?)?'
               rf'{_MOD}(?P<object>{_OBJECT})的?(?:也|又|已|已经|都|刚刚)?{_VERB}(?:完毕|了|来了|过了|完成)?'),
    re.compile(rf'{_PREFIX}{_NOMINAL_TASK}(?:已完成|结束|完成|完毕)?'),
    re.compile(rf'{_PREFIX}(?:把|将)?{_MOD}(?P<object>{_OBJECT})(?:放|摆|挂|收|留|落|挪|搬|晾|移|送)在{_ROOM}(?:里|内|旁|边|外)?了?'),
)
# A continuation has to inherit the immediately preceding, fully identified
# object. It cannot open a new subject, time or condition.
_COMPLETION=re.compile(rf'(?:{_PEOPLE})?(?:帮忙)?(?:送回来了|送了回来|找了回来|送了回去|拿了回来|拿回来了|取了回来|已经收好|晾在{_ROOM}|放在{_ROOM}|摆在{_ROOM})')
_REGISTER=re.compile(rf'{_PREFIX}(?:对过|核对了|对了|核过)(?P<object>洗衣店|食堂|文具店|餐厅|保洁公司|书店|供应商)(?:的)?(?:账|账单|发票)')
_ITEM_ACTIONS=(
    ('clothing',re.compile(r'(?:领取|领用|借用|借|租用)(?P<object>防晒帽|雨伞|制服|工装|工作服|外套|夹克|围裙|毛巾|太阳帽|遮阳帽|雨衣|拖鞋|帽子|运动服|披肩|雨靴|手套)')),
    ('supplies',re.compile(r'(?:领用|领取|借用|借|购买)(?P<object>琴弦|谱架|乐谱|鼓棒|松香|调音器|备用电池|清洁布|文具|纪念品|纪念册|贴纸|明信片|笔记本|书签|纪念章)')),
    ('storage',re.compile(r'(?:寄存|托管|存放|代管)(?P<object>婴儿车|童车|婴儿推车|儿童车|雨具|雨伞|行李箱|自行车|童车车架|折叠车|外套|背包|大衣|手提包)')),
)
_DUTY=re.compile(
    r'(?:前|时|之前|还|另外|也)?(?:须|需|要|须先|还应|必须|需要|应当|还需|需要先|必须先|还要)'
    r'(?:先)?(?:交纳|交|缴|缴纳|支付|付|出示|携带|带上|持有|办理|提交|登记|办理好|提供|凭)?'
    r'(?:学生证|会员卡|会员证|借用卡|押金|证件|寄存卡|工作证|工牌|身份证|门禁卡|登记|个人信息|相关证件|有效证件|押金单|凭证|收据|申请表|借用证|读者证|借用单|借条|租金|单据|借用手续|出入证|证件号码|寄存凭证|取物卡)')
_ACTOR=re.compile(r'(?:普通|夜校|日校|晨练|晚练|特邀|寄售|资深|在岗|值班|持票|全职|正式|临时|负责|在职|签约|当班)?(?:职工|员工|工作人员|教练|老师|学员|学生|观众|游客|会员|客户|客人|宾客|同学|读者|来宾|顾客|学徒|访客|乘客|志愿者)')
_LINKS={
    'booking':{'clothing','storage','supplies'},
    'unit_booking':{'clothing','storage','supplies'},
    'equipment':{'clothing','storage','supplies'},
    'borrowing':{'clothing','storage'},
}
_GENERIC={'时间','已经','今天','今日','工作','人员','普通','现在','在场','值班','后勤','安排','负责','新的','办公室','工作人员','其他','记录','确认'}


@dataclass(frozen=True)
class Comparison:
    issue:str
    activities:tuple[tuple[int,str,str],...]


def _audience(d):
    """Removing a matching scope prefix must never erase a condition."""
    owner=norm(d['subject'])
    s=norm(d['scope'])
    # The registered entity is only an identifier. Reject purported names
    # or topics carrying additional predicates before consuming the scope.
    if (not re.fullmatch(r'[\u3400-\u9fffA-Za-z]{2,32}',owner)
            or any(re.search(r'收费|计费|不足|超过|未满|达到|以前|以后|之前|之后|开始|截止|条件|生效|改为|若|一旦|以.+为准',norm(x))
                   for x in (owner,d['topic'],*d.get('aliases',())))):
        return False
    place,sep,role=s.partition(owner)
    if not sep or (place and not re.fullmatch(r'[\u3400-\u9fff]{1,6}[市县区镇]',place)):
        return False
    return bool(_ACTOR.fullmatch(role.removeprefix('的')))


def _signed_claim(d):
    if not _audience(d):
        return None,None
    raw=norm(d['statement']).rstrip('。.')
    scope=norm(d['scope'])
    if raw.startswith(scope):
        raw=raw[len(scope):].removeprefix('的')
    else:
        return None,None
    if m:=_BOOK_UNIT.fullmatch(raw):
        return 'unit_booking',m
    for kind,rx in _TARGETS:
        if rx.fullmatch(raw):
            return kind,None
    return None,None


def _heading(text,d):
    if not text:
        return False
    name=_unname(text,d)
    return bool(_HEADING.fullmatch(name) or _LABEL.fullmatch(name))


def _activity(clause,claim,watched,previous):
    for rx in (*_HOUSE,_REGISTER):
        if m:=rx.fullmatch(clause):
            thing=m['object']
            if thing in claim or watched & (tokens(clause)-_GENERIC):
                return None
            return 'housekeeping',thing
    if previous and previous[0]=='housekeeping' and _COMPLETION.fullmatch(clause):
        return ('housekeeping',previous[1]) if not watched & (tokens(clause)-_GENERIC) else None
    if any(rx.fullmatch(clause) for rx in (_CHORE,_MEET,_CAPTURE,_ORNAMENT,_FIELD,_APPEARANCE)):
        if not (watched & (tokens(clause)-_GENERIC)):
            return 'description',clause
    return None


def _fronted_task(clause,previous,claim,watch):
    """Verify a different word order against the same complete task parse."""
    m=_FRONTED_TASK.fullmatch(clause)
    if not m or not (m['aspect'] or m['lead'].endswith(('已','已经')) or
                     (_HOUR_RX.fullmatch(m['lead']) and _TIMED_REPORT.fullmatch(previous))):
        return None
    canonical=m['lead']+m['task']+'完成'
    # Confirm the object and operation by the pre-existing parse. Never
    # replace the source or issue a signature against the synthetic form.
    expected=('housekeeping',m['object'])
    if _activity(canonical,claim,watch,None)!=expected or watch & (tokens(clause)-_GENERIC):
        return None
    return 'fronted_task',m['object']


def _different_service(clause,issue,unit,claim):
    # Require a complete requirement on a *named different activity*.
    # A different audience, number or payment amount alone is insufficient.
    actor=_ACTOR.match(clause)
    if actor:
        clause=clause[actor.end():].removeprefix('的')
    if unit and (cost:=_DIFFERENT_CHARGE.fullmatch(clause)):
        if (cost['type']==unit['type'] and cn_int(cost['ordinal'])!=cn_int(unit['ordinal'])
                and not re.search(r'多间|多处|其他.{0,3}房|任意|任一|每间|多房',claim)):
            return 'numbered_resource',cost['ordinal']+'号'+cost['type']
        return None
    for tag,rx in _ITEM_ACTIONS:
        if tag not in _LINKS.get(issue,()):
            continue
        m=rx.match(clause)
        if not m or not _DUTY.fullmatch(clause[m.end():]):
            continue
        if m['object'] in claim or tokens(clause) & tokens(claim):
            continue
        return 'other_service',m[0]
    return None


def _no_extra_premises(d,root):
    # Reject non-trivial headings and any unexplained words, even if they
    # share no terms with the new document. Never infer no prerequisites
    # from the absence of a familiar conjunction.
    if not _REVIEW_ONLY.fullmatch(norm(d.get('exceptions','')).strip()):
        return False
    reason=norm(d.get('reason','')).strip()
    if _AUDIT_WORD.sub('',reason):
        return False
    path=PurePosixPath(norm(root.path))
    if (len(path.parts)!=1 or path.suffix!='.md' or not
            (_ID.fullmatch(path.stem) or re.fullmatch(r'(?:base|anchor|rule|policy|source|initial|original|原件|原文|规则|通知)(?:[-_]?\d{1,5})?',path.stem))):
        return False
    title=norm(root.meta.get('title',''))
    if title and title not in (norm(d.get('topic','')),norm(d.get('subject',''))):
        return False
    if (set(root.meta)-{'vaks_id','title','domain'} or
            any(not isinstance(v,str) for v in root.meta.values()) or not plain_front(root)):
        return False
    if 'vaks_id' in root.meta and norm(root.meta['vaks_id'])!=path.stem:
        return False
    return True


def eligibility(d,context,root,ref):
    if not context or not root or linked_condition(context):
        return None
    if _ANCESTOR.search(context) or _DEPENDENT.search(context):
        return None
    issue,unit=_signed_claim(d)
    if not issue or not _no_extra_premises(d,root):
        return None
    if unit:
        # Match the *single* registered unit. All references in the proof,
        # including aliases, must point to that same spelling. Even a second
        # number written as an alias or an unrelated fallback stays open.
        residual=norm(context).replace(unit['ordinal']+'号'+unit['type'],'')
        if re.search(r'号|#|室号|房号|编号|别名|序号|房间号|(?:教室|场地|琴房|球场)[0-9〇零一二两三四五六七八九十]',residual):
            return None
    # No hidden premises. Even a second sentence elsewhere in the direct
    # source must be accounted for. Do not discard conditions or exceptions.
    old=norm(d['statement']).strip()
    evidence=body_text(root)
    if (ref['start']!=ref['end'] or root.sha!=ref['source_sha256'] or
            evidence not in (old,old+norm(d['exceptions']).strip())):
        return None
    return issue,unit,norm(context),tokens(context)


def compare(note,d,eligible,*,allow_caption=False):
    """An optional proposal for a *new* note only. It does not sign anything."""
    if not eligible or not plain_header(note,album=True):
        return None
    issue,unit,claim,watch=eligible
    caption=norm(str(note.meta.get('title',''))).strip()
    raw=body_text(note)
    if (not raw or len(raw)>360 or (caption and not _heading(caption,d))
            or '?' in raw or '？' in raw):
        return None
    lines=[]
    for line,text in enumerate(note.lines[note.front_end:],note.front_end+1):
        text=norm(text).strip()
        if not text:
            continue
        heading=text.lstrip('# ').rstrip('。.')
        if not lines and unit and re.fullmatch(r'(?:收费|价格|计费)(?:标准|制度|办法)(?:调整|修订|变更)?',_unname(heading,d)):
            lines.append((line,'tariff',text))
            continue
        if not lines and _heading(heading,d):
            lines.append((line,'heading',text))
            continue
        for part in re.split(r'[,。;!\.]',text):
            if part.strip():
                lines.append((line,'content',part))
    if not lines or len(lines)>10:
        return None
    tagged=[]
    previous=""
    # Treat a verified administrative title like the same heading in the
    # body. It can identify the subject, never supply the actual obligation.
    # Keep the original body line for citation and the full edition hash.
    named=bool(allow_caption and caption and len(lines)==1 and lines[0][1]=='content'
               and not d.get('aliases') and set(note.meta)=={'vaks_id','title'}
               and norm(note.meta['vaks_id'])==PurePosixPath(norm(note.path)).stem
               and caption.startswith(norm(d['subject'])) and _unname(caption,d)!=caption)
    for line,role,part in lines:
        if role in ('heading','tariff'):
            named|=part.lstrip('# ').startswith(norm(d['subject']))
            continue
        clause=_unname(part,d)
        named|=clause!=part
        act=_activity(clause,claim,watch,tagged[-1][1:] if tagged else None)
        if not act:
            act=_fronted_task(clause,previous,claim,watch)
        previous=clause
        if not act and named and len(lines)==(2 if lines[0][1] in ('heading','tariff') else 1):
            act=_different_service(clause,issue,unit,claim)
        if not act or (lines[0][1]=='tariff' and act[0]!='numbered_resource'):
            return None
        tagged.append((line,*act))
    if any(tag=='fronted_task' for _,tag,_ in tagged):
        if (set(note.meta)!={'vaks_id'} or not raw.startswith(norm(d['subject']))
                or len(lines)!=len(tagged) or len(tagged)>2
                or any(_unname(part,d)!=part for _,_,part in lines[1:])
                or [tag for _,tag,_ in tagged] not in (['fronted_task'],['housekeeping','fronted_task'])):
            return None
    return Comparison(issue,tuple(tagged)) if tagged else None
