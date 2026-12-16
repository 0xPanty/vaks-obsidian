"""Recognise ordinary question language, never certify applicability.
The dictionary contains a subset of jieba 0.42.1's published POS data.
See jieba-LICENSE.txt and lab/lexicon41.py. No runtime download or model.
"""
from __future__ import annotations
from functools import lru_cache
import json
from pathlib import Path
import re
from .language import norm,cn_int
from .common import digest,IntegrityError

@lru_cache(1)
def pos():
    path=Path(__file__).with_name('jieba-pos.json')
    data=path.read_bytes()
    if digest(data)!='86501a66ffe0a5352dd0d076abe393d5010853c39332957f48889e1d27c92b5c':
        raise IntegrityError('问句词表校验失败')
    return json.loads(data)


# Actions are query language. Neither an unfamiliar population nor a material
# subclass can be inferred from a verb tag (访客 and 旁听 can also be verbs).
_RISK=re.compile(r'他人|别人|外人|另|换|其他|别的|代[为办领签交取理替]|替人|补[领办交签发]|改[用成到为]|'
                 r'延期|延迟|迟到|逾期|失效|遗失|丢失|损坏|没[带有交]|忘[了带]|未满|超[过龄]|临时|非正式|'
                 r'随行|陪同|同行|跟随|跟着|亲友|家人|家属|访客|旁听|外聘|代理|受邀|外来|外部|携眷|'
                 r'特殊|特例|额外|提前|过期|有效期|仅限|不再|作废|之后|以前|以外|假如|下次|下一|过[几两半]|未来|跨[区期]|'
                 r'\b(?:unless|except|guest|only|instead|later|visitor|outside|substitute)\b')
_FORMS=re.compile(r'这事儿|这么说|那就是说|这样说|咱们|我想问下|能告诉我|我想了解|跟我说说|哪一处|什么地方|哪一个|在哪儿|在哪边|去哪里|到哪里|到哪儿|去哪个地方|哪一点|多少个|请问一下|我想问问|请帮我查|麻烦问下|能不能|可不可以|要不要|是不是|是否还|用不用|需不需要|'
                  r'有没有|想知道|方不方便|到底|请问|要是|如果|允许|是否|能否|可否|怎么样|怎样|怎么|如何|哪种|'
                  r'什么|哪些|哪个|多少|几个|几次|几份|哪里|哪儿|地点在哪|哪天|几点|关于|有关|的话|比如说|'
                  r'按规定|照规定|照规矩|按要求|来着|就是说|帮忙|一下|可直接|直接|到时候|究竟|只要|只需|就行|'
                  r'行不行|可以吗|可不|行吗|方便问|具体|那种|这次|本次|这一|一般来说|正常情况下|正常|确认下')
_EN={'the','do','does','a','an','is','have','need','should','can','are','must','may','of','to','for','and','in','on','what','how','we','i','it','at','us','you','they','please','could','would','will','their','our'}
# Small functional equivalents used only to look up a reviewed decision.
_ACTIONS=(
    '进入 入场 进场 进门 入内 进去 入馆 到场 进馆 进来 进 入 签到 进站 入园 入校 入楼',
    '出示 示证 查验 核验 检查 展示 给看 亮出 交验 随身携带 携带 带上 带着 凭借 备好 准备 拿着 提供',
    '提交 递交 上交 交上去 交付 附上 提供 申报 上载 上传 缴交 送交 交资料 交件 呈交',
    '办理 申请 登记 注册 报名 报到 预约 预订 申领 领取 取件 领用 领到 领走 申办',
    '缴费 付费 收费 支付 付钱 交钱 交费 缴纳 缴付 交款 免收 免费 花钱 费用',
    '参加 参与 出席 到场 到达 前往 过去 抵达 来到 使用 采用 享受 享有 获得 完成',
    '凭证 证件 证明 通行证 证书',
    '材料 资料 文件 文档 附件',
    '成员 组员 队员 人员 社员 会员',
    '地点 场地 位置 地址 地方 地点 哪边 哪处 哪个地方',
    '门口 入口 进口 大门 出入口',
    '柜台 服务台 柜面 窗口 柜位 前台',
    '期限 期内 以内 之内 期间 内',
    '数量 总共 一共',
    '报名 注册 登记',
    '次数 次 回 趟',
    '天 日 自然日',
    '件 份 个',
    '小时 钟头',
    '人 位 人员 个人',
    '处 地方 那边 那儿 这边 这儿',
    '两人 双人',

)
_SINGLE=set('来去说问我请和是需会去时对交带拿进出要能让可用还都该的了吗呢呀啊么着地得有把做看给在是否不再就而能想只也为凭领写填到或上下从行吗如何啥哪谁多少到跟向交得跟没')
_SEG=re.compile(r'[\u3400-\u9fff]+|[a-z0-9]+')
_ACTION_WORDS=set(' '.join(_ACTIONS[:6]).split())
# Normalise an obligation only when the positive claim itself is an
# exemption. A missing *item* (无证/缺件) must never be treated as equivalent.
_NO_DUTY=re.compile(r'(?:无须|无需|免于|毋须|毋需|不需要|不必|不用|可以不|没必要|不要求|不需)')
_EXEMPT=re.compile(r'免(?=交|缴|收|付|带|办|领|查|出示|提交|登记|预约|费)')
def align_clauses(source,question):
    if _NO_DUTY.search(source) or _EXEMPT.search(source):
        standard=lambda s:_EXEMPT.sub('不用',_NO_DUTY.sub('不用',s))
        source,question=standard(source),standard(question)
    # Identical number and compatible counting unit only.
    def count(text):
        text=re.sub(r'(\d+)(?:个)?(?:人|位)(?!置|次|数)',r'\1人',text)
        text=re.sub(r'(\d+)(?:个)?(?:钟头|小时)',r'\1小时',text)
        return text
    return count(source),count(question)


def numeral(s):
    s=norm(s)
    return re.sub(r'[〇零一二两三四五六七八九十]+(?=个|天|日|小时|分钟|周|月|回|趟|张|件|份|场|人|位|名|队|组|次|项|期|班|本|册|台|套|笔|节|堂|年|层|楼|号|页|种|款|枚|门|段)',lambda m:cn_int(m[0]),s)

_ANY=re.compile(r'或者|或是|或|任选|任一|其中一|之一|二选一|任意一|\bor\b')
_BOTH=re.compile(r'同时|和|且|并|与|都|及|全部|两项|两者|缺一不可|\band\b')
_NEG=re.compile(r'没有|无|未|没|缺少|不持|未带|遗失|丢失|遗漏|不具备|不属于|未曾|不是|非本|非正式|不在|无须|不符合')
_COUNT=re.compile(r'(\d+(?:\.\d+)?)\s*(工作日|自然日|小时|分钟|人次|月份|周|天|日|人|件|份|次|组|队|位|名|班|期|场|册|张|月|年|岁|元|枚|套|门|笔|页|段|项|本|台|节|层|回|%|个)')
_PERIOD=re.compile(r'早上|上午|中午|下午|晚上|夜间|凌晨|傍晚|早班|晚班|白天|夜晚|春季|夏季|秋季|冬季')
_OFFSET=re.compile(r'(前|后|起算?)(\d+)(?:个)?(工作日|自然日|小时|分钟|周|天|日|月|年)')
def constraints_changed(question,source,statement):
    def quantities(text):
        return {(n,{'自然日':'天','日':'天','月份':'月'}.get(u,u)) for n,u in _COUNT.findall(text)}
    if quantities(question)-quantities(source):
        return True
    # Unlike durations measured from now, these need an observed direction.
    def offsets(text):
        return {(d[0],n,'天' if u in ('日','自然日') else u) for d,n,u in _OFFSET.findall(text)}
    if offsets(question)-offsets(source):
        return True
    periods=set(_PERIOD.findall(statement))
    asked=set(_PERIOD.findall(question))
    if asked and len(periods)>1:
        # Only use the requested time's own clauses. Background words in
        # subject, scope or topic must not bridge conflicting time windows.
        clauses=re.split('[，。；,;.!?！？]',statement)
        for clause in re.split('[，。；,;.!?！？]',question):
            target=set(_PERIOD.findall(clause))
            if not target:
                continue
            allowed=' '.join(c for c in clauses if set(_PERIOD.findall(c))==target)
            others=' '.join(c for c in clauses if _PERIOD.search(c) and not target.intersection(_PERIOD.findall(c)))
            if any(clause[i:i+2] in others and clause[i:i+2] not in allowed
                   for i in range(len(clause)-1)):
                return True
    return False


def logic_change(q,source):
    q=re.sub('有没有|是不是|会不会|要不要|可不可以|需不需要|能不能|用不用|行不行|方不方便|可否|对不对|好不好','',q)
    if any(q[m.start():m.start()+2] not in source for m in re.finditer(r'不(?=[\u3400-\u9fff])',q)):
        return True
    if _ANY.search(q) and not _ANY.search(source):
        return True
    if _BOTH.search(q) and _ANY.search(source) and not _BOTH.search(source):
        return True
    # Keep denial attached to its object. A negative elsewhere in a rule
    # never authorises an opposite condition.
    for match in _NEG.finditer(q):
        pair=q[match.start():match.end()+1]
        if pair not in source:
            return True
    # A positive question can also reverse a negative premise.
    for match in re.finditer(r'(?:没有|无|未|没)([\u3400-\u9fff]{1,2})',source):
        noun=match[1]
        if any(a+noun in q and a+noun not in source for a in ('有','持有','已','带了','拿着')):
            return True
    return False


def uncovered(d,question):
    from .query_intent import per_event_wording
    q=numeral(per_event_wording(d,question))
    source=numeral(' '.join(d[k] for k in ('subject','topic','statement','scope')))
    source,q=align_clauses(source,q)
    if constraints_changed(q,source,numeral(d['statement'])):
        return 'unreviewed_constraint'
    if logic_change(q,source):
        return 'condition_polarity'
    # Keep numeric constraints intact including single-digit quantities.
    if set(re.findall(r'[0-9]+',q))-set(re.findall(r'[0-9]+',source)):
        return 'unreviewed_quantity'
    for m in _RISK.finditer(q):
        if m[0] not in source:
            return 'unreviewed_condition'
    # Do not let terms found only in rationale or exceptions grant a match.
    equivalents=set()
    for group in _ACTIONS[6:]:
        candidates=group.split()
        if any(a in source for a in candidates):
            equivalents.update(candidates)
    tags=pos()
    # Preserve compounds whose numeral separates a prefix and a classifier.
    if re.search(r'\d',q):
        equivalents.update(re.findall(r'[\u3400-\u9fff](?=\d)|(?<=\d)[\u3400-\u9fff]',source))
    equivalents.update({'第','个','后','内','起','自','起算','以内','之内','到哪','哪边','哪处','在哪','那里','这边','地方'})
    # The general lexer sees a trailing classifier after 多少 as an
    # isolated noun. Recognise that form only after binding its unit to a
    # single matching clause. All risk checks above used the original text.
    if '多少' in q:
        from .query_intent import count_question_form
        q = count_question_form(d, q)
    for word in _SEG.findall(_FORMS.sub(' ',q)):
        if word.isascii():
            if word not in source and word not in _EN:
                return 'unreviewed_detail'
            continue
        # Whole positive phrases have priority. For intervening language
        # permit function words and ordinary actions, not arbitrary nouns.
        i=0
        while i<len(word):
            suffix=word[i:]
            full=next((j for j in range(min(64,len(suffix)),1,-1) if suffix[:j] in source),0)
            if full:
                i+=full
                continue
            def functional(piece):
                if piece in _ACTION_WORDS or piece in equivalents:
                    return True
                tag=tags.get(piece)
                if tag=='v' and len(piece)==1 and (piece in source or
                        any(piece in group and any(v in source for v in group.split())
                            for group in _ACTIONS[:6])):
                    return True
                if (len(piece)==1 and piece in '好完齐了到下过上取回给' and i>0 and
                        (tags.get(word[i-1])=='v' or tags.get(word[max(i-2,0):i])=='v')):
                    return True
                if tag=='v' and len(piece)>1:
                    # A derived action must also be supported by an observed
                    # verb with matching core, not just any POS label.
                    if any(c in source and c in '填交拿付给携领纳获签借发读' for c in piece):
                        return True
                return tag in {'p','d','c','r','u','y','e','ul','uj','uv','uz','ud','ug'}
            size=next((j for j in range(min(4,len(suffix)),0,-1) if functional(suffix[:j])),0)
            if size:
                i+=size
            elif word[i] in _SINGLE:
                i+=1
            else:
                return 'unreviewed_detail'
    return ''
