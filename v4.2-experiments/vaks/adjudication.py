"""Target-specific review on top of the existing proof DAG.

Only an explicit confirmation by the trusted reviewer can release a hold.
A suggestion, expiry, disappearance, or calendar boundary never signs one.
"""
from __future__ import annotations
import re

from .changefeed import PIECES, change_log, iso_day, WHY, _can_show, receipt_visible
from .continuity import unchanged as _unchanged, prior_routes, check_routes, pending_start, notice_stamp
from .common import simple_id
from .language import norm, numbers, cn_int
from .questions import numeral, constraints_changed
from .learning import clean, hash_text, require, text_of
from .transfer import tokens
from .policy import validity
from .neutrality import ScopeCheck
from . import facets42, cross_refs42
from .impact import proof_context
from .schedule42 import explicit_return
from .rule_binding import absolute_time, bind_rule, competing, quoted_value, prior_value, changed_value, restoration_order
from .proofs import affected
from .trace import REASONS, readable, roots_at_approval, historical_source
from .workspace import params
from .edition_history import complete_catalogue, calendar_fresh, UNCONFIRMED

RETIRED = {'withdrawn', 'replaced', 'expired', 'ledger_changed'}
REVERSIBLE = {'review_change','scope_unchecked','calendar_boundary'}
CANCEL = re.compile(r'作废|撤[回销]|取消|停止执行|改[为按]|废止|不再|另行|改至|取代|替代|更正|撤消|禁止|supersed|cancel|withdraw|replac', re.I)
UNIVERSAL = re.compile(r'全体|一律|所有|全部|各(?:店|组|班|校|馆|部门|门店|单位|区|地)|无论|每(?:位|名|个|家)|均[须需应不得]|'
                       r'\b(?:everyone|all|every)\b',re.I)
OBLIGATION = re.compile(r'须|需要|需[先提另获附持经凭]|只[准收能]|限[于定]|仅限|不得|先[登记交报预约]|'
                        r'方[能可]|准入|暂停|改按|变更|提前|延长|调[整至]|停止[接受]|require|must|only',re.I)
EXCEPTION = re.compile(r'临时|期间|临近|本次|本批|延长|延期|节庆|假期|限时|临展|例外|特批|暂行|特例')
NO_RETURN = re.compile(r'废止|永久|作废|撤[回销]|取代|不再|另行|待定|待通知|以.{0,12}(?:后续|补充|另发)|'
                       r'否认|质疑|不实|误传|传言|举例|引用|谣言|假设|待批|未经|草案|示例|无效|不成立|尚未|另有|暂不|未定|前提|若|如有|除非|'
                       r'另发|不得|不予|不恢复|取消|另定|改送|除外|不含|另作|另计|supersed|permanent', re.I)
RETURN = re.compile(r'(?:期满后?|到期后?|结束后|届满后?|节后|恢复期后|次日起)(?:[，, ]?)(?:仍|继续|即|重新|一律)?'
                    r'(?:按|执行|恢复(?:执行|适用)?|沿用|照)(?:原|常规)(?:有|先)?(?:办法|时限|规定|安排|时间|标准|规则)'
                    r'(?:执行|办理|处理|收件)?[。.!！]?')


def _strong_notice(book, key, change):
    if change['op'] in ('gap','removed'):
        return False
    d = book.nodes[key]['decision']
    # Use the signed version for detection, even after the live file was
    # withdrawn. The actual quotation remains subject to display permission.
    if change['op']=='date':
        note=book.snap.notes[change['doc_id']]
    else:
        event = book.history[change['revision']-1]
        note = book.archive.original(change['doc_id'],event['version'][0],change['hashes'][1])
    text = norm(note.path+' '+' '.join(note.lines))
    return _directive_for(d,text)


def _directive_for(d, text):
    names=(d['subject'],*d.get('aliases', []))
    named=any(norm(x) in text for x in names)
    wide=UNIVERSAL.search(text)
    times=_clocks(text) if named or wide else set()
    if times and _clocks(d['statement']) and times!=_clocks(d['statement']) and (
            tokens(d['topic'])&tokens(text)):
        return True
    if not (CANCEL.search(text) or OBLIGATION.search(text) or wide):
        return False
    context=tokens(d['topic']+' '+d['scope'])-tokens(' '.join(names))
    shared=bool(context & tokens(text))
    return bool((CANCEL.search(text) and (named or shared or wide))
                or (OBLIGATION.search(text) and (shared or wide))
                or (wide and shared))


def _checks(book, key):
    """A release cannot bypass a failed source, parent, date or proof check."""
    event = book.nodes[key]
    end = event['decision'].get('until')
    if event['version'][2][0] != book.version[2][0]:
        return 'ledger_changed'
    if end and end <= book.version[2][1]:
        return 'expired'
    if not readable(book, key):
        return 'source_unavailable'
    if any(k in book.stopped or not book.liveness[k]['valid'] for k in event['sources']):
        return 'source_changed'
    for p, expected in event['dependencies'].items():
        if not book.results[p]['valid'] or book.results[p]['roots'] != expected:
            return 'parent_changed'
    return None


def _temporary_state(book, key):
    record = book.resolutions.get(key, {})
    if record.get('verdict') != 'temporary':
        return None
    ref = record['citation']
    note = book.snap.notes.get(ref['doc_id'])
    if (not _can_show(book,note) or note.sha != ref['source_sha256'] or note.path != ref['relative_path']
            or record['version'][2][0] != book.version[2][0]
            or not book.permits_navigation([ref,record['fallback']])
            or any(e['op'] == 'sync' and (e['changed'] or e['removed'])
                   for e in book.history[record['signed_at_revision']:])):
        return 'changed'
    if book.version[2][1] < record['until']:
        return 'active'
    if validity(note) != 'expired':
        return 'changed'
    for doc, day in book.due.get(key, ()):
        if day > record['version'][2][1] and (doc,day) != (ref['doc_id'],record['until']):
            return 'changed'
    return 'expired_review_required'


def _blockers(book, key, changes, entries):
    return [r['key'] for r in entries if not r['screened_out']
            and _strong_notice(book, key, changes[r['key']])]


def _editions(book, change):
    """Use the actual versions, not only the last visible sentence."""
    if change['op']=='date':
        note=book.snap.notes.get(change['doc_id'])
        return (note,) if note is not None else ()
    if change['op']=='gap':
        return ()
    e=book.history[change['revision']-1]
    generations=(e['previous_generation'],e['version'][0])
    return tuple(book.archive.original(change['doc_id'],generation,stamp)
                 for generation,stamp in zip(generations,change['hashes']) if stamp)


def _dismissal_blocks(book, key, changes, entries, hard,cache=None,distinctions=None,connections=None):
    """Require positive evidence for the *simple* release, even with a signer.

    A real correction may be processed with new evidence. A right to submit
    a new decision must never confer the right to just restore the old one.
    """
    blocked={}
    if not any(not r['screened_out'] for r in entries):
        return blocked
    d=book.nodes[key]['decision']
    refs=[book.leaves[r]['ref'] for r in roots_at_approval(book,key)]
    context=proof_context(book.snap,book.nodes[key],refs,book.nodes)
    cache={} if cache is None else cache
    original=(text_of(book.snap,refs[0]) if context is not None and len(refs)==1
              and not book.nodes[key].get('dependencies') else '')
    check=ScopeCheck(d,context,cache,original=original)
    # For multiple additions require a self-contained set of complete,
    # readable dossiers. It must be possible to check each note separately.
    # No batch exemption for unknown older documents, edits or partial views.
    eligible=None
    pending=[r for r in entries if not r['screened_out']]
    group=[changes[r['key']] for r in pending]
    additions={c['doc_id'] for c in group}
    bounded=(len(pending)==1 or (1<len(group)<=12 and len(additions)==len(group)
             and len(refs)==1 and set(book.snap.notes)==additions|{refs[0]['doc_id']}
             and all(c['op']=='added' and c.get('is_latest') and c['complete'] and c['visible']
                     and not c.get('dates') and not c['meta_changed'] for c in group)))
    if (distinctions is not None and bounded and not check.closed and len(refs)==1
            and not book.nodes[key].get('dependencies') and not book.nodes[key].get('guarded_roots')):
        eligible=facets42.eligibility(d,context,book.snap.notes.get(refs[0]['doc_id']),refs[0])
    removed={changes[r['key']]['doc_id'] for r in entries if changes[r['key']]['op']=='removed'}
    for r in entries:
        uid=r['key']
        if r['screened_out']:
            continue
        c=changes[uid]
        if c['op']=='gap' or r['signal']=='direct_source':
            blocked[uid]='依据或同步链有缺口，须重新取证。'
            continue
        # No current text is displayed for a deletion. A fully archived
        # incidental event may be signed only if *all* versions from its
        # introduction to removal are verifiably non-operative. Force a
        # fresh ruling for a missing introduction or any policy-like version.
        gone = c['doc_id'] in removed and c['doc_id'] not in book.snap.notes
        if not c['complete'] or not c['visible']:
            if not (gone and c['op'] in ('added','removed') and
                    any(changes[t['key']]['op']=='added' and changes[t['key']]['doc_id']==c['doc_id']
                        for t in entries) and r['signal']!='named_subject'):
                blocked[uid]='缺少可核对的完整原文，删除或不可见不等于无关。'
                continue
        days=c.get('dates')
        if days and (c['op']!='date' or c.get('boundary')!='start'):
            blocked[uid]='有时间边界，须另核生效和终止条件。'
            continue
        editions=_editions(book,c)
        if uid not in hard and editions and all(check.check(n,dated=c['op']=='date') for n in editions):
            continue
        if (eligible and c['op']=='added' and len(editions)==1 and c.get('is_latest')
                and c['visible'] and c['complete'] and not c.get('dates') and not c['meta_changed']):
            # A title can identify the author of a complete statement only in
            # a closed pair. A third note could make the two services depend
            # on one another without naming the object in the new statement.
            single_named=(len(entries)==1 and r['signal']=='named_subject'
                          and len(book.snap.notes)==2
                          and book.snap.notes.keys()=={refs[0]['doc_id'],c['doc_id']})
            proposed=facets42.compare(editions[0],d,eligible,allow_caption=single_named)
            if proposed and any(tag=='fronted_task' for _,tag,_ in proposed.activities):
                if not single_named:
                    proposed=None
            if proposed:
                specific=all(tag in ('other_service','numbered_resource')
                             for _,tag,_ in proposed.activities)
                if (uid not in hard or specific) and (not specific or r['signal']=='named_subject'):
                    path=cross_refs42.relevant(book,cache,d,eligible,proposed,c['doc_id'],refs[0]['doc_id'])
                    if path is None:
                        blocked[uid]='有资料无法按当前权限完整核清，不能排除联动。'
                    elif path:
                        blocked[uid]='其他原件可能把两个事项联系起来。请核对联动条件和此前已发生的变化。'
                        if connections is not None:
                            connections[uid]=path
                    else:
                        distinctions[uid]=proposed
                    continue
        if uid in hard:
            blocked[uid]='有更正、时限或适用范围变化，须按原文修订或登记影响。'
        elif check.closed:
            blocked[uid]='旧依据有前提、例外或缺口。请先核对原件中定义和触发条件，不能仅凭事项不同恢复。'
        else:
            blocked[uid]='还不能逐句排除影响。核对文件名、标题、每项业务和例外，存疑时登记待确认并补交新依据。'
    return blocked


def _exclusion(book,key,entries,changes,distinctions):
    """A comparison is for this exact target and these editions only.

    It never becomes an allow-list. Keep hashes of the compared predicates,
    positions and context. Proof text remains subject to normal visibility.
    """
    node=book.nodes[key]
    target_version=hash_text([key,node['version'],node['decision'],node['dependencies']])
    proof=hash_text([book.leaves[k]['ref'] for k in roots_at_approval(book,key)])
    editions=[]
    for r in entries:
        if r['screened_out']:
            continue
        c=changes[r['key']]
        for n in _editions(book,c):
            segments=[(i,m.start(),m[0]) for i,line in enumerate(n.lines,1)
                      if i>n.front_end and line.strip() for m in PIECES.finditer(line)]
            editions.append(dict(change=r['key'],op=c['op'],file_sha256=n.sha,
                                 path_sha256=hash_text(n.path),clauses=len(segments),
                                 clauses_sha256=hash_text(segments)))
    details={k:dict(issue=v.issue, clauses=[
        dict(line=ln,relation=tag,object_sha256=hash_text(thing)) for ln,tag,thing in v.activities])
        for k,v in distinctions.items()}
    comparison=hash_text(['separate-v2',book.identity,book.version,target_version,proof,editions,details])
    return dict(target=key,target_version=target_version,proof_sha256=proof,editions=editions,
                **({'distinctions':details} if details else {}),
                comparison=comparison,authorizes_use=False,
                instruction='逐条核对原判断、对象和本次各版的全部分句。改版后不能沿用本次排除。')


def signed_exclusion(exclusion,reviewer,token,reason):
    # An audit checksum on top of the existing application trust boundary,
    # not a digital signature or independent proof of reviewer identity.
    return dict(exclusion,receipt_sha256=hash_text([exclusion,reviewer,token,reason,'irrelevant']))


def _row(book, key, changes, entries, earliest,cache):
    card = book._card(key)
    d = book.nodes[key]['decision']
    guard = _checks(book, key)
    temporary = _temporary_state(book, key)
    hard = _blockers(book, key, changes, entries)
    distinctions={}
    connections={}
    blocked = _dismissal_blocks(book,key,changes,entries,hard,cache,distinctions,connections)
    reason = card['reason']
    methods = []
    if not card['valid'] and reason not in RETIRED:
        methods = ['revise','withdraw']
        if reason in REVERSIBLE:
            methods += ['uncertain','conflict','affected']
            if not guard:
                if not blocked and any(not r['screened_out'] for r in entries):
                    methods.append('irrelevant')
                pending=[changes[r['key']] for r in entries if not r['screened_out']]
                if (len(pending)==1 and pending[0]['op']=='added' and pending[0]['complete']
                        and pending[0].get('dates') and pending[0]['dates'][1]):
                    methods.append('temporary')
        elif temporary == 'expired_review_required' and not guard:
            methods.append('resume')
    public = readable(book, key)
    decision = ({k:d[k] for k in ('subject','topic','statement','scope','exceptions','reason')}
                if public else None)
    record = book.resolutions.get(key, {})
    proof = []
    if public:
        for root in roots_at_approval(book, key):
            ref = book.leaves[root]['ref']
            source = historical_source(book,key,ref)
            proof.append(dict(ref, text=source.excerpt(ref['start'],ref['end']),
                              superseded_source=source.sha!=book.snap.notes[ref['doc_id']].sha))
    can_show_reason = public and (not record or receipt_visible(book,record))
    receipt=(_exclusion(book,key,entries,changes,distinctions) if public and 'irrelevant' in methods
             and all(changes[r['key']]['visible'] for r in entries if not r['screened_out']) else None)
    leads={}
    if public:
        for uid,path in connections.items():
            # ID and edition only. Never attach the candidate text as proof.
            if not all(_can_show(book,book.snap.notes[doc]) for doc in path):
                continue
            leads[uid]=dict(files=[dict(doc_id=doc,sha256=book.snap.notes[doc].sha)
                                  for doc in path[:8]],omitted=max(0,len(path)-8),
                            authorizes_use=False)
    return dict(target=key, first_held_at=earliest.get(key), state=reason,
                **({'check_connections':leads} if leads else {}),
                **({'exclusion':receipt} if receipt else {}),
                **({'prior_routes':prior_routes(book.nodes[key])}
                   if book.nodes[key].get('guarded_roots') else {}),
                explanation=REASONS.get(reason, '核对证据变化'), decision=decision,
                evidence=proof, unavailable=guard, blockers=list(blocked), blocker_reasons=blocked,
                parents=list(book.nodes[key]['dependencies']),
                next_actions=methods, temporary_state=temporary, until=record.get('until'),
                recorded_reason=record.get('reason') if can_show_reason else None,
                changes=entries, fact_authority=False, usable_now=False)


def _queue(book, keys):
    changes, rows, earliest = change_log(book, set(keys))
    cache={}
    items = [_row(book,k,changes,rows[k],earliest,cache) for k in keys]
    signals=sorted({r['signal'] for item in items for r in item['changes']})
    return dict(revision=book.seq, version=book.version, items=items, changes=list(changes.values()),
                reasons={k:WHY.get(k,'仍须核对变化和适用范围') for k in signals},
                distinct_changes=len(changes), comparisons=sum(len(r['changes']) for r in items),
                fact_authority=False, instruction='共读一次变更，每项判断分别核对。分句提示无法决定适用性。')


def triage(book, payload):
    params(payload, (), ('targets','offset','limit','queue_token'))
    with book._access():
        book._project()
        if 'targets' in payload:
            keys = payload['targets']
            require(isinstance(keys,list) and 1 <= len(keys) <= 60 and
                    all(simple_id(k) in book.nodes for k in keys) and
                    len(set(keys)) == len(keys), '请提供不重复的判断编号')
        else:
            keys = [k for k in book.nodes if not book.results[k]['valid'] and
                    book.holds.get(k) not in ('withdrawn','replaced')]
            first = {}
            for seq, e in enumerate(book.history,1):
                for k in e.get('hold', {}):
                    first.setdefault(k, seq)
                if e['op'] == 'recheck':
                    first.pop(e['id'], None)
            keys.sort(key=lambda k: first.get(k, book.seq+1))
        start, limit = payload.get('offset', 0), payload.get('limit', 60)
        require(type(start) is int and start>=0 and type(limit) is int and 1<=limit<=60,
                '分页参数不符')
        # An offset belongs to one ordered queue, including the clock.
        # A signature may shrink the list by an entire page.
        stamp=hash_text(['triage-r2',book.identity,book.seq,book.version,keys])
        if 'queue_token' in payload:
            require(payload['queue_token']==stamp, '复核队列已变化，请从首页重新读取。')
        refresh=bool(start and start>=len(keys) and keys)
        return dict(_queue(book, keys[start:start+limit]), total=len(keys), offset=start,
                    queue_token=stamp, refresh_required=refresh,
                    next_offset=0 if refresh else start+limit if start+limit<len(keys) else None,
                    remaining=max(0,len(keys)-start-limit))


def recheck_guard(book, key, signing):
    view = _queue(book, [key])
    item = view['items'][0]
    if signing:
        require('irrelevant' in item['next_actions'], '不能用无关确认解除这项变动，请核对冲突并另立修订')
        require(all(x['signal']!='named_subject' for x in item['changes']),
                '同主体变更须在复核台标明核对过的原句')
    return dict(changes=view['changes'], blockers=item['blockers'], next_actions=item['next_actions'],
                **({'exclusion':item['exclusion']} if 'exclusion' in item else {}),
                blocker_reasons=item['blocker_reasons'],
                checked=[r['key'] for r in item['changes'] if not r['screened_out']])


_REPOST = re.compile(r'转发|转载|转录|摘自|复印|抄送|原文如下|来源[:：]|副本|转述|repost|forwarded|copied',re.I)
_NON_DECISION = re.compile(r'尚未|暂未|并未|并非|尚无|未曾|不能|不得据此|未经|未获|否认|待定|待核|待确认|'
                           r'无权|拟议|假设|举例|存疑|谣言|暂无|未有|待裁定|未裁定|未确认|未核定|[?？]|'
                           r'建议|考虑|是否|讨论|草案|拟[定按于将]|传闻|不[按以作采予必应再得是]|未决|待批|仅供参考')
_RULING = re.compile(r'以.{1,60}为准|裁定|确认执行|核定|统一执行|更正|纠正|恢复适用|(?:确认|决定|正式|重新)恢复|决定执行')
_CLOCK = re.compile(r'(?<!\d)(\d{1,2})(?:[:：](\d{2})|[点时](半|\d{1,2}分?)?)')


def _clocks(text):
    out=set()
    for h,mins,cn in _CLOCK.findall(numbers(norm(text))):
        minute = 30 if cn=='半' else int((mins or cn or '0').rstrip('分'))
        out.add((int(h),minute))
    return out


def _quote_key(text):
    text=numbers(absolute_time(norm(text)))
    text=re.sub(r'[零〇一二两三四五六七八九十]{1,3}(?=本|册|份|件|枚|张|套|个|箱|包|台|位|名)',
                lambda m:cn_int(m[0]),text)
    return re.sub(r'[\W_]+','',_REPOST.sub('',text))


_COHORT=re.compile(r'[东西南北中](?:[东西南北])?(?:馆|楼|区|门|厅|校区|分校|站|院)|'
                   r'普通|特殊|常规批|特邀|正式会员|临时会员|非会员|早班|晚班|夜班|白班|'
                   r'第?\d+(?:组|班|队|期|届|批|版)')


def _same_scope(d, text):
    stated=set(_COHORT.findall(numbers(norm(' '.join(d[k] for k in ('topic','scope','statement'))))))
    actual=set(_COHORT.findall(numbers(norm(text))))
    return stated == actual


def _consistent(d, text):
    raw=norm(text)
    statement=d['statement']
    clocks=_clocks(statement)
    if clocks and (clocks!=_clocks(raw) or len(clocks)!=1):
        return False
    return not constraints_changed(numeral(statement),numeral(raw),numeral(raw))


def _relevant(d, text):
    """Screen out obvious decoys; the reviewer still assesses actual authority."""
    words=tokens(text)
    subject=[d['subject'],*d.get('aliases',())]
    if not any(norm(x) in norm(text) for x in subject):
        return False
    other = tokens(d['topic']+' '+d['scope'])-tokens(' '.join(subject))
    matches=other & words
    if not other or len(matches)<min(2,len(other)):
        return False
    return bool(matches & tokens(d['topic']))


def _settles(d, raw):
    text=norm(raw)
    if ('\n' in text or len([p for p in re.split('[。；;!?！？]',text) if p.strip()])!=1
            or _REPOST.search(text) or _NON_DECISION.search(text)
            or not _RULING.search(text) or not _relevant(d,text) or not _same_scope(d,text)):
        return False
    return _consistent(d,text)


def _document_key(note):
    body='\n'.join(note.lines[note.front_end:])
    rulings=frozenset(_quote_key(line) for line in re.split('[。；;!?！？\n]',body)
                      if _RULING.search(norm(line)) and len(_quote_key(line))>=8)
    return _quote_key(body),rulings


def _preexisting(raw,documents):
    phrase=_quote_key(raw)
    return any(phrase in body or any(line in phrase for line in rulings)
               for body,rulings in documents)


def _history_of(book, old):
    """Search entire original documents, not just the old selected sentences."""
    prior, digests, bodies, docs = set(), set(), set(), set()
    while old:
        node=book.nodes[old]
        for leaf in roots_at_approval(book,old):
            ref=book.leaves[leaf]['ref']
            prior.add(leaf)
            docs.add(ref['doc_id'])
            digests.add(ref['excerpt_sha256'])
            note=book.archive.original(ref['doc_id'],node['version'][0],
                                       hash_text([ref['source_sha256'],ref['relative_path']]))
            bodies.add(_document_key(note))
        old=node['decision'].get('replaces')
    return prior,digests,bodies,docs


def _identity(text):
    return re.sub(r'[\s。！？!?,，；;：“”‘’「」]+','',norm(text))


def _check_fork(book, decision):
    """Do not evade a held claim by switching names or changing the title."""
    name = _identity(decision['subject'])
    topic = _identity(decision['topic'])
    aliases = {_identity(v) for v in decision.get('aliases',())}
    old=decision.get('replaces')
    descendants=set(affected(book.proofs,[old])) if old else set()
    for k,e in book.nodes.items():
        d=e['decision']
        if (norm(d['subject']),norm(d['topic']))==(norm(decision['subject']),norm(decision['topic'])):
            continue  # Book._plan has already selected the exact chain.
        owner=_identity(d['subject'])
        related=(name==owner or name in {_identity(v) for v in d.get('aliases',())} or owner in aliases)
        if not related:
            continue
        same_claim=(_identity(d['statement'])==_identity(decision['statement'])
                    and _identity(d['scope'])==_identity(decision['scope']))
        if topic==_identity(d['topic']) or (same_claim and not book.results[k]['valid'] and k not in descendants):
            raise ValueError('与既有主体和事项重叠，请使用原登记名称核对版本，不能换标题绕过复核')


def _quoted_change(book,old,d,ref,changes,rows,hard):
    """Pick the exact edition to compare. Never promote a prior disposition."""
    state=book._card(old)['reason']
    record=book.resolutions.get(old)
    if not rows or any(r['screened_out'] for r in rows):
        return None
    candidates=[changes[r['key']] for r in rows if changes[r['key']]['doc_id']==ref['doc_id']]
    if len(candidates)!=1:
        return None
    change=candidates[0]
    if (not change['complete'] or not change['visible']
            or 'valid_to' in book.snap.notes[ref['doc_id']].meta):
        return None
    if state=='calendar_boundary' and not record:
        # Only allow the grammar here. The shared onset check below also
        # verifies signed history for a complete quotation or a short claim.
        if (len(rows)==1 and change['op']=='date' and change.get('boundary')=='start'
                and d.get('since')==change.get('day') and not book.holds.get(old)):
            return True, None
        return None
    if change['op'] not in ('added','edit') or not change.get('is_latest'):
        return None
    event=book.history[change['revision']-1]
    if d.get('since',event['version'][2][1])!=event['version'][2][1]:
        return None
    if state=='review_change' and not record and len(rows)==1:
        # If only the title classified the notice as restrictive, an
        # exact quotation from its body can supply the changed quantity.
        formal=not hard or _directive_for(book.nodes[old]['decision'],norm(d['statement']))
    elif (state=='affected' and record and record.get('verdict')==state and len(rows)==1
          and record.get('citation')==ref and record.get('checked')==[change['key']]):
        formal=True
    elif (state=='conflict' and record and record.get('verdict')==state and len(rows)==2
          and change['op']=='added' and change['revision']>record['signed_at_revision']
          and set(record.get('checked',()))=={r['key'] for r in rows if r['key']!=change['key']}
          and isinstance(d.get('settlement'),dict) and d['settlement'].get('evidence')==1):
        formal=True
    else:
        return None
    return formal,event['previous_generation']


def _single_quote(book,old,d,entry,changes,rows,hard):
    """Recognise a verbatim value rule. All normal signing gates remain."""
    node=book.nodes[old]
    if (node.get('guarded_roots') or node['dependencies'] or len(node['sources'])!=1
            or any(node['decision'].get(k)!=d.get(k) for k in ('subject','scope','topic','aliases','exceptions','until'))
            or len(entry)!=1 or d['branches']!=[['S1']]):
        return False
    ref=next(iter(entry.values()))['ref']
    if (ref['start']!=ref['end'] or d['statement']!=text_of(book.snap,ref) or _REPOST.search(d['statement'])):
        return False
    candidate=_quoted_change(book,old,d,ref,changes,rows,hard)
    if not candidate:
        return False
    regular,cutoff=candidate
    before=quoted_value(node['decision'])
    after=quoted_value(d,require_issuer=regular)
    if not before or not after or before==after:
        return False
    # The new quote must not silently shed a qualification in the original
    # file or reintroduce a different rule under an unchanged topic label.
    original=book.leaves[next(iter(node['sources']))]['ref']
    earlier=historical_source(book,old,original)
    if (not earlier or original['start']!=original['end']
            or node['decision']['statement']!=earlier.lines[original['start']-1]
            or not bind_rule(earlier,original,node['decision'],node['decision'],exact=True).allowed):
        return False
    # An explicit decision must still be a rule. The existing binding later
    # checks scope, units, action, direction, headers and surrounding lines.
    if _not_a_decision(d['statement'],dict(matched=True,kind=after.kind)):
        return False
    if cutoff is None:
        return True  # Calendar evidence still requires calendar_fresh at qualification.
    return not _seen_before(book,d['statement'],cutoff,value=(d,after))


def _bindings(book,old,decision,entry,*,exact=False):
    checks={}
    node=book.nodes[old]
    for i,v in enumerate(entry.values(),1):
        ref=v['ref']
        # Relative dates belong to the receipt day of this edition,
        # not the day an arbitrarily late reviewer opens it.
        stamp=hash_text([ref['source_sha256'],ref['relative_path']])
        received=next((e['version'][2][1] for e in book.history if e['op']=='sync'
                       and e.get('change_hashes',{}).get(ref['doc_id'],[None,None])[1]==stamp),None)
        checked=bind_rule(book.snap.notes[ref['doc_id']],ref,decision,node['decision'],
                          exact=exact,guarded=bool(node.get('guarded_roots')),
                          recorded=received,premise=bool(node.get('guarded_roots') and
                                       all(len(path)>1 for path in decision['branches'])))
        if checked.required:
            checks['S'+str(i)]=checked.summary() | dict(formal_language=checked.final)
            if exact and checked.allowed:
                checks['S'+str(i)]['exact_replacement']=True
            if not checked.allowed and competing(book.snap.notes[ref['doc_id']],ref,decision,received):
                checks['S'+str(i)]['incompatible']=True
    if checks:
        require(decision['exceptions']==node['decision']['exceptions'],
                '不能在更正单一规则时附加或删改未核的例外，请分别核对原文。')
        require(set(decision.get('aliases',()))==set(node['decision'].get('aliases',())),
                '别名变更须与规则更正分开核实。')
        if any(v['matched'] for v in checks.values()):
            require(not any(v.get('incompatible') for v in checks.values()),
                    '同一事项还有未核清或矛盾的引文，不能用一条符合的原句覆盖。')
    return checks


def _covered_directive(d,raw,binding):
    # A body quotation can refer to an expressly named issuer immediately
    # above it. Only a complete, checked rule can make that attribution.
    return _directive_for(d,raw) or bool(binding and binding.get('matched') and (
        binding.get('exact_replacement') or binding.get('title_used') and binding.get('formal_language')))


def _not_a_decision(text,binding):
    # A fully parsed upper bound is itself a rule. In an incomplete or
    # unparsed claim keep the original stop, including negated decisions.
    if binding and binding.get('matched') and binding.get('kind')=='quantity':
        text=re.sub(r'不[得能]超过','上限为',text)
    return bool(_NON_DECISION.search(text))


def _binding_ok(view,label):
    return view['rule_checks'].get(label,{}).get('matched',True)


def _has_ruling(view,label,decision,text):
    check=view['rule_checks'].get(label)
    if check:
        return check['matched'] and check['formal_language']
    return _settles(decision,text)


def _amendment_receipt(book,old,decision,entry):
    changes, rows, _ = change_log(book, {old})
    reviewed=[r['key'] for r in rows[old] if not r['screened_out']]
    require(decision.get('reviewed_changes',reviewed)==reviewed,
            '修订未逐项核对全部变动和中间版本，请重新预览')
    if reviewed:
        decision['reviewed_changes']=reviewed
    hard=_blockers(book,old,changes,rows[old])
    exact=_single_quote(book,old,decision,entry,changes,rows[old],hard)
    bindings=_bindings(book,old,decision,entry,exact=exact)
    blocked=_dismissal_blocks(book,old,changes,rows[old],hard)
    # A new decision must account for independent, material changes that
    # aren't represented by its own selected sources. Acknowledging one file
    # never clears another. The prior disposition covers its own citation.
    addressed=set()
    restrictive={changes[key]['doc_id'] for key in hard}
    for i,value in enumerate(entry.values(),1):
        ref=value['ref']
        doc=ref['doc_id']
        if not all('S'+str(i) in branch for branch in decision['branches']):
            continue
        if doc in restrictive:
            text=norm(text_of(book.snap,ref))
            if not _covered_directive(book.nodes[old]['decision'],text,bindings.get('S'+str(i))):
                continue
        addressed.add(doc)
    record=book.resolutions.get(old,{})
    critical={r['key'] for r in rows[old] if r['signal']=='named_subject'} | set(hard)
    # A formal disposition needs a fresh ruling below. Without one, a
    # correction must explicitly account for every unresolved extra file.
    if not record:
        critical.update(blocked)
    need=[k for k in reviewed if k in critical and changes[k]['doc_id'] not in addressed
          and not (k in record.get('checked',()) and
                   record.get('citation',{}).get('doc_id')==changes[k]['doc_id'])]
    notes=decision.get('change_notes',{})
    require(isinstance(notes,dict) and set(notes)<=set(need),'变更说明须与当前核对清单一致')
    for value in notes.values():
        clean(value,600)
    missing=[k for k in need if k not in notes]
    return dict(previous=book._card(old)['reason'],checked=reviewed,rule_checks=bindings,
                changes=[changes[k] for k in reviewed],blockers=hard,
                dismissal_blockers=blocked,
                additional_explanations_for=missing, required=bool(missing))


def _reanchored(book,old,change,entry,decision):
    """An unchanged source line can be signed again after white space or
    a publisher signature was added, not after an arbitrary surrounding edit."""
    if (change['op']!='edit' or not change['complete'] or change['meta_changed']
            or not _unchanged(book.nodes[old]['decision'],decision)):
        return False
    before,after=_editions(book,change)
    if before.path!=after.path:
        return False
    a=[l for l in before.lines[before.front_end:] if l.strip()]
    b=[l for l in after.lines[after.front_end:] if l.strip()]
    byline=re.compile(r'(?:本次)?(?:活动|会议|项目|展务|筹备)(?:办|工作组|办公室|组委会)[。.]?')
    if a!=b and not (b[:-1]==a and b and byline.fullmatch(b[-1])):
        return False
    refs=[book.leaves[r]['ref'] for r in roots_at_approval(book,old)]
    for i,v in enumerate(entry.values(),1):
        ref=v['ref']
        if (ref['doc_id']==change['doc_id'] and ref['source_sha256']==after.sha
                and any(r['doc_id']==ref['doc_id'] and r['source_sha256']==before.sha
                        and r['excerpt_sha256']==ref['excerpt_sha256'] for r in refs)
                and all('S'+str(i) in b for b in decision['branches'])):
            return True
    return False


def _evidence_cutoff(book,old):
    return max(i for i,e in enumerate(book.history,1)
               if e.get('id')==old and e['op'] in ('approve','recheck','resolve','withdraw'))


def _ordinary_correction(book,old,decision,entry,view):
    """Every branch must cover all outstanding explicit correction documents."""
    if not view['blockers']:
        if view['dismissal_blockers']:
            changed_items=[c for c in view['changes'] if c['key'] in view['dismissal_blockers']]
            if all(_reanchored(book,old,c,entry,decision) for c in changed_items):
                return view
            # Renaming or adding a reason is not fresh evidence. Check all
            # branches, including a branch that mixes old evidence and bait.
            old_node=book.nodes[old]
            cutoff=_evidence_cutoff(book,old)
            changed={r['doc_id'] for r in view['changes'] if r['op'] in ('added','edit','date')}
            qualified=set()
            for i,(leaf,v) in enumerate(entry.items(),1):
                ref=v['ref']
                if leaf in roots_at_approval(book,old) or ref['doc_id'] not in changed:
                    continue
                text=text_of(book.snap,ref)
                label='S'+str(i)
                if not _binding_ok(view,label):
                    continue
                # Changing a date, location or file label is not new support.
                # A free-form explanation cannot certify that an old sentence
                # addressed a later, unresolved condition.
                if not _after_dispute(book,view,cutoff,ref,text,set()):
                    continue
                other=any(c['key'] in view['dismissal_blockers'] and c['doc_id']!=ref['doc_id']
                          for c in view['changes'])
                if other and not _has_ruling(view,label,decision,text):
                    continue
                if (_has_ruling(view,label,decision,text) or (not _unchanged(old_node['decision'],decision)
                    and view['rule_checks'].get(label,{}).get('matched'))
                    or (not _unchanged(old_node['decision'],decision)
                    and _relevant(old_node['decision'],text) and _same_scope(decision,text)
                    and _consistent(decision,text) and not _NON_DECISION.search(text)
                    and not _REPOST.search(text) and _quote_key(decision['statement'])==_quote_key(text))):
                    qualified.add('S'+str(i))
            if not all(qualified.intersection(branch) for branch in decision['branches']):
                return dict(view,required=True,reason='不能只凭旧依据恢复，请补齐更正原句或新裁定。')
            return dict(view,verified_labels=sorted(qualified))
        if view['rule_checks'] and not _unchanged(book.nodes[old]['decision'],decision):
            backed={k for k,v in view['rule_checks'].items() if v['matched']}
            if not all(backed.intersection(branch) for branch in decision['branches']):
                return dict(view,required=True,reason='每条证明都须有与新判断匹配的原句。')
            return dict(view,verified_labels=sorted(backed))
        return view
    target_docs={c['doc_id'] for c in view['changes'] if c['key'] in view['blockers']}
    prior=set(roots_at_approval(book,old))
    cutoff=_evidence_cutoff(book,old)
    found={}
    for i,(leaf,v) in enumerate(entry.items(),1):
        ref=v['ref']
        if leaf in prior or ref['doc_id'] not in target_docs or not _binding_ok(view,'S'+str(i)):
            continue
        raw=norm(text_of(book.snap,ref))
        if not _covered_directive(book.nodes[old]['decision'],raw,view['rule_checks'].get('S'+str(i))):
            continue
        # A short alias may refer to a cohort stated elsewhere in the proof.
        # A new hour, however, must appear in the actual correction.
        if _clocks(decision['statement']) and not view['rule_checks'].get('S'+str(i),{}).get('matched') and not (
                _consistent(decision,raw) and _same_scope(decision,raw) and not _NON_DECISION.search(raw)):
            continue
        if _REPOST.search(raw) or _unchanged(book.nodes[old]['decision'],decision):
            continue
        if not _after_dispute(book,view,cutoff,ref,raw,target_docs):
            continue
        found['S'+str(i)]=ref['doc_id']
    if not all({found[label] for label in branch if label in found}==target_docs
               for branch in decision['branches']):
        return dict(view,required=True,reason='每条证明都须核对每份明确更正和相应原句，请补齐变动原件')
    return dict(view,verified_labels=sorted(found))


def _seen_before(book,raw,since,*,value=None,restoration=False):
    """Compare only editions already inventoried in *this* notebook domain.

    Start from the current catalogue and walk the version hashes backwards.
    A move, deletion or fresh doc id cannot make a filed order new. Only a
    candidate settlement incurs this scan. Never expose matching documents.
    """
    seen=set()
    def matches(doc,generation,stamp):
        if (doc,stamp) in seen:
            return False
        seen.add((doc,stamp))
        n=book.snap.notes.get(doc)
        if not n or hash_text([n.sha,n.path])!=stamp:
            n=book.archive.original(doc,generation,stamp)
        if _preexisting(raw,(_document_key(n),)):
            return True
        if restoration and not any('恢复' in norm(line) for line in n.lines):
            return False
        return bool(value and prior_value(n,*value))

    files=dict(book.cp['files'])
    for event in reversed(book.history):
        if event['op']!='sync':
            continue
        before=event['previous_generation']
        for doc,(old,new) in event.get('change_hashes',{}).items():
            if event['version'][0]>since:
                if old:
                    files[doc]=old
                else:
                    files.pop(doc,None)
            if old and before<=since and matches(doc,before,old):
                return True
    return any(matches(doc,since,stamp) for doc,stamp in files.items())


def _after_dispute(book,view,cutoff,ref,raw,rebound):
    """Changing a footer must not re-date an earlier decision. When a later
    restriction has appeared, require a ruling that could have addressed it.
    Do not infer that being later by itself establishes authority.
    """
    doc=ref['doc_id']
    last=max((i for i,e in enumerate(book.history,1) if e['op']=='sync' and doc in e['changed']),
             default=0)
    if last<=cutoff:
        return False
    # Compare all editions filed before this sentence was submitted.
    # A copy that disappears and re-enters between reviews is still old.
    since=max(book.history[cutoff-1]['version'][0],book.history[last-1]['previous_generation'])
    for c in view['changes']:
        if c['key'] not in view['dismissal_blockers'] or c['doc_id']==doc:
            continue
        if c['doc_id'] in rebound and c['key'] not in view['blockers']:
            continue  # check_routes must separately verify this premise.
        if c['op']=='date':
            if c['day']>book.history[last-1]['version'][2][1]:
                return False
        elif c.get('revision',0)>cutoff:
            if c['revision']>last:
                return False
            since=max(since,book.history[c['revision']-1]['previous_generation'])
    return not _seen_before(book,raw,since)


def _reinstatement(book,node,decision,entry,view,value):
    """Only a new express order may reinstate an approved, superseded rule.

    The exact old rule has to be in this lineage. The new order itself must
    be present in every branch. Merely citing the old value is insufficient.
    """
    prior=node['decision'].get('replaces')
    while prior:
        earlier=book.nodes[prior]['decision']
        if (_unchanged(earlier,decision) and
                set(earlier.get('aliases',()))==set(decision.get('aliases',()))):
            break
        prior=earlier.get('replaces')
    if not prior or book.version[0]<=node['version'][0]:
        return False
    for i,source in enumerate(entry.values(),1):
        label='S'+str(i)
        check=view['rule_checks'].get(label)
        if not (check and check['matched'] and check['formal_language'] and
                all(label in branch for branch in decision['branches'])):
            continue
        ref=source['ref']
        raw=text_of(book.snap,ref)
        if not restoration_order(decision,raw):
            continue
        if not any(c['op']=='added' and c['is_latest'] and c['doc_id']==ref['doc_id']
                   and c['complete'] and c['visible'] and not c.get('dates') for c in view['changes']):
            continue
        if not _seen_before(book,raw,book.version[0]-1,value=(decision,value),restoration=True):
            return True
    return False


def replacement_guard(book, decision, entry):
    _check_fork(book,decision)
    old = decision.get('replaces')
    if not old:
        require(not {'settlement','reviewed_changes','change_notes','evidence_updates'}.intersection(decision),
                '没有对应的旧判断')
        return None
    # A pre-existing catalogue does not start at the first use of this
    # notebook. Check every transition inside this read transaction. A
    # broken sequence must not silently turn an archived value into a new one.
    require(complete_catalogue(book),UNCONFIRMED)
    view=_amendment_receipt(book,old,decision,entry)
    node=book.nodes[old]
    # A future, pre-registered notice is already in the old inventory.
    # Its separate check validates the original date and all other files.
    value=changed_value(node['decision'],decision)
    # A date-only onset can use the pre-registered original. A simultaneous
    # correction or dispute cannot borrow that document's exception.
    calendar=(view['previous']=='calendar_boundary' and len(view['changes'])==1
              and not book.resolutions.get(old) and not book.holds.get(old)
              and view['changes'][0].get('boundary')=='start'
              and decision.get('since')==view['changes'][0].get('day'))
    if (value is not None and not _reinstatement(book,node,decision,entry,view,value)):
        # The pre-approval baseline is common to all signing paths. A new
        # ruling may decide among claims first made *after* that approval.
        # Do not skip this gate just because the drafter omitted the issuer.
        for i,source in enumerate(entry.values(),1):
            bound=view['rule_checks'].get('S'+str(i))
            if calendar and source['ref']['doc_id']==view['changes'][0]['doc_id']:
                continue  # checked at calendar_fresh below, before qualification
            if bound and bound['matched']:
                raw=text_of(book.snap,source['ref'])
                require(not _seen_before(book,raw,node['version'][0],value=(decision,value)),
                        '旧判断登记前已有相同原句或数值，请核对历史来源。')
    record = book.resolutions.get(old)
    verdict = record.get('verdict') if record else None
    previous=view['previous']
    # Dispositions survive a subsequent withdrawal. A successor also inherits
    # the mandatory evidence of a prior correction, even after many edits.
    guarded=set(node.get('guarded_roots',()))
    require(guarded or 'evidence_updates' not in decision,'只有已修订的配套依据可重新绑定')
    strict=bool(record) or previous in ('withdrawn','interrupted_sync','expired','calendar_boundary')
    if verdict!='conflict':
        require('settlement' not in decision, '仅争议裁定需要该字段')
    if not strict and not guarded:
        return _ordinary_correction(book,old,decision,entry,view)

    prior,digests,bodies,docs=_history_of(book,old)
    cited=record.get('citation') if record else None
    if cited:
        docs.add(cited['doc_id'])
        digests.add(cited['excerpt_sha256'])
        n=book.archive.original(cited['doc_id'],record['version'][0],
                                hash_text([cited['source_sha256'],cited['relative_path']]))
        bodies.add(_document_key(n))
    cutoff=max(i for i,e in enumerate(book.history,1)
               if (e.get('id')==old and e['op'] in ('approve','resolve','withdraw'))
               or e.get('hold',{}).get(old)=='interrupted_sync')
    # Include the full editions on file when the problem was registered. In
    # particular, a later edit elsewhere in A or B cannot make an old line new.
    generation=book.history[cutoff-1]['version'][0]
    docs.update(value['ref']['doc_id'] for value in entry.values())
    for doc in docs:
        previous_note=book.archive.prior(doc,generation)
        if previous_note is not None:
            bodies.add(_document_key(previous_note))
    changed={doc for e in book.history[cutoff:] if e['op']=='sync' for doc in e['changed']}
    scheduled=pending_start(book,node,view,decision) if guarded and not strict else None
    # Previously an unsigned, implicit restriction could disappear behind
    # a note-only amendment to a previously corrected claim. Allow only
    # an actual premise rebind, checked by check_routes, or a future receipt.
    updates=decision.get('evidence_updates')
    labels=[m.get('replacement') for m in updates if isinstance(m,dict)] if isinstance(updates,list) else []
    rebound={v['ref']['doc_id'] for i,v in enumerate(entry.values(),1) if 'S'+str(i) in labels}
    unresolved=[c for c in view['changes'] if c['key'] in view['dismissal_blockers']
                and (c['key'] in view['blockers'] or c['doc_id'] not in rebound)]
    carry=(not strict and (not unresolved or scheduled) and _unchanged(node['decision'],decision))
    # A notice filed before approval may only take effect today. The date
    # does not make it a new ruling on any intervening dispute. Permit this
    # narrow case only for a single, unopposed start and explicit new bounds.
    onset=None
    if (previous=='calendar_boundary' and not record
            and not book.holds.get(old) and len(view['changes'])==1):
        event=view['changes'][0]
        if (event.get('boundary')=='start' and event['complete']
                and (not guarded or (node.get('pending_start') and
                    node['pending_start']==notice_stamp(book,event['doc_id'])))
                and decision.get('since')==event['day'] and
                decision['statement']!=node['decision']['statement']):
            onset=event['doc_id']
    qualified=set()
    inherited=set()
    for i,(leaf,value) in enumerate(entry.items(),1):
        ref=value['ref']
        label='S'+str(i)
        if carry and leaf in guarded:
            inherited.add(label)
            continue
        raw=text_of(book.snap,ref)
        bound=view['rule_checks'].get(label)
        if (not _binding_ok(view,label) or _REPOST.search(raw) or _not_a_decision(raw,bound)
                or (not bound and (not _relevant(node['decision'],raw)
                    or not _consistent(decision,raw) or not _same_scope(decision,raw)))):
            continue
        same_notice=(cited and verdict=='affected' and previous=='affected' and cited==ref
                     and not any(e['op']=='sync' and (e['changed'] or e['removed'])
                                 for e in book.history[cutoff:]))
        if same_notice:
            if _unchanged(node['decision'],decision):
                continue
        elif ref['doc_id']==onset:
            if not _has_ruling(view,label,decision,raw) or leaf in prior:
                continue
            require(calendar_fresh(book,old,decision,ref,raw),
                    '无法核实预定通知的首次登记、旧文同值与生效前的连续性，请另行核实。')
        else:
            if leaf in prior or ref['excerpt_sha256'] in digests or ref['doc_id'] not in changed:
                continue
            if (not _has_ruling(view,label,decision,raw) or _preexisting(raw,bodies)
                    or not _after_dispute(book,view,cutoff,ref,raw,rebound)):
                continue
        qualified.add(label)

    if not (qualified or inherited) and view['rule_checks']:
        reasons=sorted({v['reason'] for v in view['rule_checks'].values() if v['reason']})
        if reasons:
            missing_support=any(route['premises'] for route in prior_routes(node)) and any(
                len(path)<2 for path in decision['branches'])
            prefix='缺少原判断的配套依据。' if missing_support else ''
            require(False,prefix+'未能确认新裁定。'+' '.join(reasons))
    check_routes(book,node,decision,entry,qualified,inherited)
    if verdict=='conflict':
        resolution=decision.get('settlement')
        params(resolution, ('evidence','grounds'))
        clean(resolution['grounds'],600)
        index=resolution['evidence']
        require(type(index) is int and 1<=index<=len(entry),'须指明裁定依据在来源中的序号')
        label='S'+str(index)
        require(label in qualified and all(label in path for path in decision['branches']),
                '每条证明都须包含冲突后新增且已核实的同一裁定依据')
        qualified={label}
    return dict(view,verified_labels=sorted(qualified|inherited),pending_start=scheduled,
                prior_routes=prior_routes(node),
                instruction='仅排除明显错配。须核对每项变更、裁定权限、时间、对象、范围、例外及原句含义。')


def _citation(book, link, items):
    params(link, ('doc_id','line'))
    doc = link['doc_id']
    n = book.snap.notes.get(doc) if isinstance(doc,str) else None
    require(n and doc in items, '须选择本次变动中的原件')
    line = link['line']
    require(type(line) is int and n.front_end<line<=len(n.lines) and n.lines[line-1].strip(),
            '须指定正文中所核原句的行号')
    ref = dict(n.anchor(line,line), relative_path=n.path)
    require(book._guard(ref, proof=False) and book.permits_navigation([ref]), '所引通知已失效或不允许使用')
    return ref


def _prepare(book, action, row, changes):
    params(action, ('target','verdict','reason','checked'), ('citation','until','fallback','additional_citations'))
    key, verdict = action['target'], action['verdict']
    require(verdict in ('irrelevant','conflict','temporary','uncertain','resume','affected')
            and verdict in row['next_actions'], '当前状态不允许该动作，请查复核台')
    expected = [r['key'] for r in row['changes'] if not r['screened_out']]
    require(expected and action['checked'] == expected, '须逐项确认全部有关变化与中间版本')
    plan = dict(id=key, verdict=verdict, reason=clean(action['reason'],600), checked=expected)
    named={changes[x['key']]['doc_id'] for x in row['changes'] if x['signal']=='named_subject'}
    needs_named = verdict=='irrelevant' and named
    if verdict in ('temporary','conflict','affected') or needs_named:
        require('citation' in action, '须指出冲突或例外所据的原句')
        docs = {changes[x]['doc_id'] for x in expected}
        ref = _citation(book, action['citation'], named if needs_named else docs)
        plan['citation'] = ref
    else:
        require('citation' not in action, '该动作不接受额外的例外条款')
    if needs_named and len(named)>1:
        extra=action.get('additional_citations')
        require(isinstance(extra,list) and len(extra)==len(named)-1,
                '每份同主体通知都须单独选取原句')
        more=[_citation(book,p,named) for p in extra]
        require({r['doc_id'] for r in [ref,*more]}==named,'同一文件不能代替其他通知')
        plan['additional_citations']=more
    else:
        require('additional_citations' not in action,'本项无需附加引文')
    if needs_named:
        cited={p['doc_id']:p['start'] for p in [ref,*plan.get('additional_citations',())]}
        for uid,detail in (row.get('exclusion') or {}).get('distinctions',{}).items():
            doc=changes[uid]['doc_id']
            if doc in named:
                relevant={part['line'] for part in detail['clauses'] if part['relation']=='fronted_task'}
                require(cited.get(doc) in (relevant or {part['line'] for part in detail['clauses']}),
                        '请标明实际事项所在的原句，不能只引用标题。')
    if verdict == 'temporary':
        require('until' in action, '临时例外须有核实的截止日期')
        end = iso_day(action['until'])
        note = book.snap.notes[ref['doc_id']]
        require(note.meta.get('valid_to') == end and end > book.version[2][1],
                '例外截止日期须与原件 valid_to 一致且尚未结束')
        require(all(changes[x]['doc_id'] == ref['doc_id'] for x in expected)
                and len(expected) == 1 and changes[expected[0]]['op'] == 'added'
                and changes[expected[0]]['complete'],
                '临时恢复仅限独立、完整的新通知，复合变化请另立修订')
        require('fallback' in action, '单有到期日不够，须核对恢复原办法的明文')
        back = _citation(book, action['fallback'], {ref['doc_id']})
        indexed={i for i,t in enumerate(note.lines,1) if i>note.front_end and t.strip()}
        head=norm(text_of(book.snap,ref))
        d=book.nodes[key]['decision']
        require(indexed=={ref['start'],back['start']} and ref['start']<back['start']
                and len([p for p in re.split('[。；;!?！？]',head) if p.strip()])==1
                and _relevant(d,head) and _same_scope(d,head)
                and EXCEPTION.search(head) and not _NON_DECISION.search(head),
                '须为同一事项的单一例外和紧随其后的恢复条款，复合通知另核')
        fallback=text_of(book.snap,back)
        require(ref['start']!=back['start'] and (RETURN.fullmatch(norm(fallback).strip())
                or explicit_return(fallback,d)) and
                not NO_RETURN.search(norm(' '.join(note.lines[note.front_end:]))),
                '未核实恢复原办法的明文，或仍有待补、废止、改送等条件')
        plan['fallback'] = back
        plan['until'] = end
    else:
        require('until' not in action and 'fallback' not in action, '仅临时例外需要截止日期和恢复依据')
    if verdict == 'irrelevant':
        require(not row['blockers'], '明确更正不能按无关变动放行')
        if 'exclusion' in row:
            plan['exclusion']=row['exclusion']
    return plan


def resolve(book, payload):
    """Two-phase, all-or-nothing sign-off. No global release switch."""
    params(payload, ('actions',), ('token','reviewer'))
    actions = payload['actions']
    require(isinstance(actions, list) and 1<=len(actions)<=60
            and all(isinstance(a,dict) for a in actions), '须逐项指定复核意见')
    keys = [simple_id(a.get('target')) for a in actions]
    require(len(set(keys)) == len(keys), '同一项不能重复签署')
    signing = 'token' in payload
    require(signing == ('reviewer' in payload), '签署须同时提供复核人和凭据')
    with book._access(write=signing):
        book._project()
        require(all(k in book.nodes for k in keys), '未知判断')
        view = _queue(book,keys)
        changes = {c['key']:c for c in view['changes']}
        plans = [_prepare(book, a, r, changes)
                 for a, r in zip(actions,view['items'],strict=True)]
        token = hash_text(['resolve42',book.identity,view,plans])
        if not signing:
            quotes = {p['id']:dict(p['citation'],text=text_of(book.snap,p['citation']))
                      for p in plans if 'citation' in p}
            fallbacks = {p['id']:dict(p['fallback'],text=text_of(book.snap,p['fallback']))
                         for p in plans if 'fallback' in p}
            additional = {p['id']:[dict(ref,text=text_of(book.snap,ref)) for ref in p['additional_citations']]
                          for p in plans if 'additional_citations' in p}
            return dict(view, actions=actions, quotes=quotes, fallbacks=fallbacks,
                        additional_quotes=additional,token=token)
        require(payload['token'] == token, '复核对象、意见或版本变化，请重新预览')
        by = clean(payload['reviewer'])
        for plan in plans:
            k, verdict = plan['id'], plan['verdict']
            fields = dict(plan, reviewer=by, token=token, signed_at_revision=book.seq+1)
            if 'exclusion' in plan:
                fields['exclusion']=signed_exclusion(plan['exclusion'],by,token,plan['reason'])
            if verdict in ('irrelevant','resume'):
                book._append('recheck', **fields)
            else:
                book._append('resolve',hold={k:verdict}, **fields)
        book._project()
        for p in plans:
            if p['verdict'] in ('irrelevant','resume'):
                require(book.results[p['id']]['valid'],'复核后仍缺有效依据，整批未签署')
        outstanding=sum(not book.results[k]['valid'] and book.holds.get(k) not in ('withdrawn','replaced')
                        for k in book.nodes)
        return dict(revision=book.seq, cards=[book._card(k) for k in keys],
                    refresh_queue=dict(offset=0,total=outstanding), processed=keys,
                    affected=affected(book.proofs,keys), fact_authority=False)
