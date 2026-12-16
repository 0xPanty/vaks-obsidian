"""Triage arrival proposals. This layer never authorises, revokes or repairs facts."""
from __future__ import annotations

import re

from .association import _CHANGE, _LIMIT, _values, _without_links, _words
from .attribution import CHANGE
from .language import ZH_NUM, cn_int, norm, numbers
from .learning import NOTICE_UPDATE, UNSAFE, sources, text_of
from .links import _refs

# Only compare like dimensions, in visible quotations. Dates of two events
# can differ legitimately. Do not treat arbitrary numbers as applicability.
_AXES = {
    '主体编号': r'(?:主体编号|subject id)\s*[:=]\s*([a-z0-9_-]+)',
    '事项编号': r'(?:事项编号|topic id)\s*[:=]\s*([a-z0-9_-]+)',
    '分区': r'[东西南北中](?:校区|分校|分部|区)|\b(?:north|south|east|west) (?:campus|district)\b',
    '季别': r'[春夏秋冬](?:季|班|学期)|\b(?:fall|spring|autumn|summer|winter) (?:term|semester)\b',
    '版本': r'第\d+版|\bv\d+(?:\.\d+)*\b',
    '课程编号': r'(?<![a-z0-9])[a-z]{2,6}[-_ ]?\d{4}(?![a-z0-9])',
    '组别': r'第\d+组|[甲乙丙丁]组|\bgroup [a-z0-9]\b',
    '班别': r'第\d+班|[甲乙丙丁]班|\bclass [a-z0-9]\b',
}
_AXES = {name:re.compile(pattern) for name,pattern in _AXES.items()}
_ORG = re.compile(r'^\s*(?:#+\s*)?(?:\d{4}年)?([\u3400-\u9fff]+?(协会|学会|俱乐部|委员会|'
                  r'社团|基金会|大学|学校|学堂|剧团|公司|集团|社))(?!区|会|员|长|保)')
_PREFIX = re.compile(r'^(我|去|在|问|请问|参加|来自|本|各|所有|新成立|欢迎)')
_YEAR = re.compile(r'(?<![a-z0-9])(?:19|20)\d\d(?=年|年度|学年|届|\s+(?:cohort|edition|season)\b)')
_RESTRICT = re.compile(r'仅限|只限|限于|仅在|有效|适用|学年|年度|届|\b(?:only|valid|cohort|edition|season)\b')
_GAP = re.compile(r'(?:原件|原文|附件|依据|材料|文件)(?:尚|仍|已)?(?:缺失|未收|缺少|待补|缺漏|遗失|不全)|'
                  r'缺(?:失|少)(?:附件|原件|原文|依据)|\b(?:missing (?:source|attachment)|attachment unavailable)\b')
_COMPARE = re.compile(r'类比|比较|对比|异同|相似|是否都|借鉴|\b(?:compare|analogy|analogous|versus)\b')
_TITLE = re.compile(r'《[^》\n]+》.{0,12}(?:作品|书名|曲名|片名|节目|剧名|名称|标题)')
_CHANGE_EXTRA = re.compile(r'改期|修正|撤销|调整|延期|取代|取消|废止|改到|改成|不再|废除|\b(?:revok\w*|cancel\w*)\b')
_BAN = re.compile(r'例外|除外|除非|豁免|不适用|特殊情况|但凡|但是|禁止|不得|不许|不可|免于|免交|未满|'
                  r'\b(?:prohibited|forbidden|exempt\w*|except(?:ions?)?|unless)\b')


def _course(value):
    return re.sub('[-_ ]','',value) if _AXES['课程编号'].fullmatch(value) else value


def _labels(note, field):
    labels = {norm(v).strip() for v in _values(note,field)}
    return {_course(v) for v in labels} if field=='course' else labels


_CARRY = re.compile(r'沿用|继续|参照往年|延续|历年|至今|追溯|仍然|仍适用|同上年|上届|往届|每年|常年|通用|沿袭')
_YEAR_HEAD = re.compile(r'^\s*(?:#+\s*)?[【(]?((?:19|20)\d{2})\s*年(?:度)?[】)]?\s*([\u3400-\u9fff]{2,})')
_YEAR_TAIL = re.compile(r'^\s*(?:#+\s*)?([\u3400-\u9fff]{2,})\s*[【(]?((?:19|20)\d{2})\s*年(?:度)?(?!\s*\d)')
_EDITION = re.compile(r'第\s*([0-9]+|['+ZH_NUM+r']+)\s*届')
_TEAM = re.compile(r'(?<![a-z0-9])(?:第\s*)?([0-9]+|['+ZH_NUM+r']+|[甲乙丙丁戊己庚辛壬癸红黄蓝绿紫橙白黑青a-z])\s*(?:小|分)?队'
                   r'|(?:\bteam\s+|团队\s+|队别\s*:\s*)([a-z]|\d+)(?![a-z0-9])')
_TEAM_NAME = re.compile(r'^\s*(?:#+\s*)?(?:\d{4}年度?\s*)?[【(]?([\u3400-\u9fff]{2,}?)队')


def _edition_pair(left, right):
    # Support both YEAR + event and event + YEAR. A publication date, an
    # interval or an explicit carry-over is not an incompatible event label.
    if _CARRY.search(left) or _CARRY.search(right):
        return False
    labels = []
    for text in (left,right):
        if len(set(re.findall(r'(?:19|20)\d\d',text))) != 1:
            return False
        if re.search(r'年(?:出版|发布|刊发|印发|撰写|公布|撰稿|成立|创立|创办|起施行)',text):
            return False
        if m := _YEAR_HEAD.match(text):
            labels.append((m[1],m[2]))
        elif m := _YEAR_TAIL.match(text):
            if m[1].endswith(('于','自','从','到','截至','至','发表于','创办')):
                return False
            labels.append((m[2],m[1]))
        else:
            return False
    (year,a),(other,b) = labels
    return year != other and a[:2] == b[:2]


def _ord(value):
    code = cn_int(value)
    return (code.lstrip('0') or '0') if code.isdecimal() else code


def _team(text):
    # Multiple squads in a joint notice do not select a single side.
    if text.count('队') + len(re.findall(r'\bteam\s+',text)) != 1:
        return None
    if m := _TEAM.search(text):
        label = _ord(m[1] or m[2])
        if label.isdecimal():
            if text[m.end():].startswith('员') and not m[0].startswith('第'):
                return None
            return 'number',label
        if label in '红黄蓝绿紫橙白黑青':
            return 'color',label
        return ('letter' if label.isascii() else 'stem'),label
    # An organisation may optionally introduce the named team.
    org = _ORG.match(text)
    name = text[org.end():].lstrip(' :') if org else text
    if m := _TEAM_NAME.match(name):
        label = m[1]
        if not (_PREFIX.match(label) or label.endswith(('排','全','各','组','分','本','带','入','领','随','车','球'))):
            return 'name',label
    return None


def _different_teams(left,right):
    a,b = _team(left),_team(right)
    if not a or not b or a[0] != b[0] or a[1] == b[1]:
        return False
    # A named squad may occur with or without the organisation's prefix.
    return a[0]!='name' or not (a[1].endswith(b[1]) or b[1].endswith(a[1]))


def _scope(left, right, seed, source):
    """Divergent labels are routing signals, never a semantic contradiction."""
    for field, title in [('project','项目'),('course','课程')]:
        a,b = _labels(seed,field),_labels(source,field)
        if a and b and not a & b:
            yield '属性中的' + title + '不同'
    x,y = _ORG.match(left), _ORG.match(right)
    if (x and y and x[2]==y[2] and x[1] not in right and y[1] not in left
            and not (_PREFIX.match(x[1]) or _PREFIX.match(y[1]))):
        yield '开头的机构名称不同'
    for axis, regex in _AXES.items():
        a, b = (set(regex.findall(v)) for v in (left,right))
        if axis == '课程编号':
            # Short English words plus a calendar year (e.g. "in 2026")
            # alone do not identify a course.
            a,b = ({_course(x) for x in z if x[-4:-2] not in {'19','20'}} for z in (a,b))
        if len(a) == len(b) == 1 and a != b:
            yield axis + '不同'
    if _different_teams(left,right):
        yield '队别不同'
    if _CARRY.search(left) or _CARRY.search(right):
        return
    x,y = ({_ord(v) for v in _EDITION.findall(t)} for t in (left,right))
    if len(x)==len(y)==1 and x!=y:
        yield '届次不同'
    if _edition_pair(left,right):
        yield '同名活动的年度不同'
        return
    a,b = (set(_YEAR.findall(v)) for v in (left,right))
    if (len(a)==len(b)==1 and a != b and _RESTRICT.search(right)
            and all(len(set(re.findall(r'(?:19|20)\d\d',t)))==1 for t in (left,right))):
        yield f'限定年度不同（{next(iter(a))} / {next(iter(b))}）'


def _change(s):
    return bool(CHANGE.search(s) or _CHANGE.search(s) or NOTICE_UPDATE.search(s)
                or _CHANGE_EXTRA.search(s))


def _text(raw):
    return numbers(norm(_without_links(raw)))


def _targets(ws, ref, raw):
    result = set()
    gap = False
    graph = ws.engine.graph
    if graph:
        for line in raw.splitlines():
            for link in _refs(line):
                target = graph.resolve(ref['doc_id'], line[link.begin:link.end])
                if target.get('status') == 'resolved' and target.get('start'):
                    if target['doc_id'] != ref['doc_id']:
                        result.add(target['doc_id'])
                elif target.get('status') != 'external':
                    gap = True
    return result, gap


def assess(ws, domain, p) -> dict:
    """Filter in place after supplement; links retain ORIGINAL order and anchors.

    'index' identifies the original list. 'related_index' identifies the kept
    anchor (zero-based, null if removed). Neither is a source identity.
    'primary_count' counts surviving primary excerpts only. A usable supplement
    can remain a clue even when all the primary candidates were mismatches.
    """
    seed, related = p['trigger'], p['related']
    primary = p.get('primary_count',len(related))
    # Verify paths, domains, overlap and signed coordinates before interpreting
    # excerpts. Reuse inspection of proposed text only, never load entire files
    # as context or silently query a larger pool here.
    sources(ws.snapshot,domain,[seed,*related])
    arriving = ws.snapshot.notes[seed['doc_id']]
    raw = text_of(ws.snapshot,seed)
    left = _text(raw)
    words = _words(left)
    targets, missing = _targets(ws,seed,raw)
    compare = bool(_COMPARE.search(left))
    links, kept = [], []
    nprimary = 0
    read_chars = len(raw)
    for index,ref in enumerate(related):
        body = text_of(ws.snapshot,ref)
        read_chars += len(body)
        right = _text(body)
        linked = ref['doc_id'] in targets
        shared = words & _words(right)
        note = ws.snapshot.notes[ref['doc_id']]
        reasons = list(_scope(left,right,arriving,note))
        mismatch = bool(reasons)
        local_only = bool(re.search(r'分会|分社|分校|分部|支部|分区|分公司|分行',right)
                          and not re.search(r'分会|分社|分校|分部|支部|分区|分公司|分行',left))
        if local_only:
            reasons.append('只提下属单位，不能直接扩大到整个机构')
        change = bool(_change(left) or _change(right) or arriving.meta.get('supersedes')
                      or note.meta.get('supersedes'))
        alias = any(norm(v) in t for doc,t in ((arriving,right),(note,left))
                    for k in ('alias','aliases') for v in _values(doc,k))
        if alias:
            reasons.append('发现文件别名，核对是否同一对象')
        caution = bool(_BAN.search(right) or _LIMIT.search(right))
        if linked:
            reasons.append('触发段链接到该文件，须另核具体段落')
        if shared:
            example = next((w for w in sorted(shared) if len(w)<=16 and not UNSAFE.search(w)),None)
            reasons.append('共有字词' + (' ' + example if example else ''))
        elif not linked:
            reasons.append('未见直接共有字词，核对译名或同篇上下文')
        keep = True
        if _GAP.search(right):
            kind,keep = 'gap',change or caution
            reasons.append('原件缺失提示，不能当作原件')
        elif change:
            kind = 'conflict'
            reasons.append('涉及变更，先核更正对象、版本和例外')
        elif mismatch and (alias or _BAN.search(right) or 'possible_conflict' in p['signals']):
            kind = 'clue'
            reasons.append('范围有疑问，保留别名、例外或冲突线索')
        elif mismatch and not compare:
            kind,keep = 'analogy',False
            reasons.append('未明示比较，排除疑似其他范围')
        elif _TITLE.search(right) and not _TITLE.search(left) and not caution:
            kind,keep = 'analogy',False
            reasons.append('术语可能仅为作品名')
        elif compare:
            kind = 'analogy'
            reasons.append('比较线索，分开核对各自的适用对象')
        elif local_only:
            kind='clue'
        elif caution:
            kind = 'clue'
            reasons.append('可能有限制或例外，保留核对')
        elif shared and linked:
            kind = 'evidence_candidate'
            reasons.append('链接及字词均命中，尚未核对语义')
        else:
            kind = 'clue'
            reasons.append('仅作查证线索，主体或事项仍需确认')
        links.append(dict(index=index,related_index=len(kept) if keep else None,
                          doc_id=ref['doc_id'],start=ref['start'],end=ref['end'],
                          kind=kind,keep=keep,reasons=reasons))
        if keep:
            kept.append(ref)
            nprimary += int(index<primary)
    p['related'] = kept
    p['primary_count'] = nprimary
    accepted = {r['kind'] for r in links if r['keep']}
    gap = missing or _GAP.search(left) or targets - {r['doc_id'] for r in kept} or any(
        r['kind']=='gap' for r in links)
    reasons = []
    if gap:
        reasons.append('有缺件提示或链接目标未核入')
    if len(kept)<len(related):
        reasons.append('已过滤不合范围或缺原件的候选，逐项见 links')
        p['question'] = '请核对保留原文中的对象、时期、版本和例外。是否还缺必要依据？'
    if len(kept)==nprimary and 'fast_context' in p['signals']:
        p['signals'].remove('fast_context')
    if gap:
        kind = 'gap'
    elif 'conflict' in accepted or 'possible_conflict' in p['signals']:
        kind = 'conflict'
    elif not kept or compare:
        kind = 'analogy'
    elif accepted == {'evidence_candidate'} and len(kept)==len(related):
        kind = 'evidence_candidate'
    else:
        kind = 'clue'
    reasons.append('只提示查证方向，不确认事实、独立性或适用性')
    return dict(emit=bool(kept),kind=kind,reasons=reasons,links=links,read_chars=read_chars,
                fact_authority=False,semantic_support_checked=False)
