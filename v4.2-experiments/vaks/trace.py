"""Opt-in browsing of reasoning records. No output is a present-day decision."""
from __future__ import annotations
from functools import lru_cache

from .changefeed import iso_day, _can_show, _calendar, _pack, receipt_visible
from .common import simple_id
from .language import norm, query_terms
from .learning import clean, require, hash_text
from .policy import validity
from .transfer import mention, tokens
from .workspace import params

DIAGNOSIS = {
    'history': ('intent', '本次在查历史，当前问答没有采用旧推论。可用 trace 查阅当时记录。'),
    'quote': ('intent', '本次只查原文。'),
    'explicit_scope': ('time', '问题指定了时点或原文范围，需另核。'),
    'review_first': ('ledger', '须先核对时点、登记或版本。'),
    'unmatched': ('match', '未找到可直接匹配的事项，可用 trace 按主体、别名或关键词查历史。'),
    'choose_topic': ('selection', '已有同主体线索，仍需选择事项与范围。'),
    'scope_required': ('selection', '原范围与本次问题尚未对齐。'),
    'ambiguous': ('conditions', '找到对应事项，问题中的对象或条件尚未核清。'),
    'suspended': ('status', '旧判断已暂停，查阅历史不解除暂停。'),
    'insufficient_budget': ('budget', '完整依据超出本次阅读额度。'),
    'reviewed': ('review', '能查阅原推论，尚未确认本次问题适用。'),
    'sync_required': ('freshness', '版本或校验未通过，须重新同步核对。'),
    'off': ('off', '本次只用普通检索。'),
    'needs_review': ('review', '查法关联仍待核对。'),
}
REASONS = {
    'review_change':'有新材料可能改变原判断',
    'scope_unchecked':'未能排除影响',
    'missing_dependency':'依据不全或上游证明已变',
    'conflict':'相互矛盾的依据尚未裁定',
    'temporary':'临时例外待核',
    'withdrawn':'已撤回',
    'replaced':'已有新版本',
    'expired':'有效期已结束',
    'calendar_boundary':'跨过通知的生效日或截止日',
    'ledger_changed':'原始登记发生变化',
    'uncertain':'仍缺少确认材料',
    'affected':'变更已确认影响判断，等待新版本',
    'interrupted_sync':'存在中断的同步版本，须重新核证',
    'supported':'原证明仍有支持，本次适用性未核',
}


DETAILS = {
    'exception_terms':'出现了只在例外里提及的内容。',
    'relative_period':'相对日期或期限还没有核实。',
    'unreviewed_constraint':'数量、单位或约束条件与原判断不一致。',
    'condition_polarity':'否定、同时满足或选择关系可能改变了含义。',
    'unreviewed_quantity':'问题包含旧判断没有核实的数值。',
    'unreviewed_condition':'问题包含新条件。',
    'unreviewed_detail':'有未能对应的用词，也可能只是换了说法。',
    'action_mismatch':'问题所问的操作与原判断不一致。',
    'clause_mismatch':'未能在同一分句核对对象、数量、方向和条件。',
    'unbound_request':'问题缺少可核对的具体事项。',
    'modified_subject':'主体前有新的限定语。',
    'unbound_subject':'问题没有明确对应到该主体。',
    'new_qualifier':'批次或地点等限定与记录不同。',
    'missing_qualifier':'问题缺少原判断必需的限定。',
    'other_subject':'同时出现多个主体。',
    'scope_or_time':'问题涉及例外或另一个时间范围。',
    'different_scope':'指定范围不一致。'
}


def diagnosis(status, reason=None):
    stage, why = DIAGNOSIS.get(status, ('review', '仍需查阅原件和适用条件。'))
    if reason in REASONS:
        why = REASONS[reason] + '。' + why
    elif reason in DETAILS:
        why = DETAILS[reason] + why
    return dict(stage=stage,code=reason or status,explanation=why,authorizes_use=False)


def roots_at_approval(book, key):
    """Include parent dependencies and all alternatives as originally reviewed."""
    node = book.nodes[key]
    refs = set(node['sources'])
    for roots in node['dependencies'].values():
        refs.update(roots)
    return sorted(refs)


def historical_source(book, key, ref):
    note = book.snap.notes.get(ref['doc_id'])
    if not _can_show(book,note) or note.path != ref['relative_path']:
        return None
    since = book.nodes[key]['version'][0]
    if not book.archive.uninterrupted(note.doc_id, since):
        return None
    if ref['source_sha256'] == note.sha and validity(note)!='expired':
        return note if book._guard(ref, proof=False) else None
    old = book.archive.original(note.doc_id, since, hash_text([ref['source_sha256'],note.path]))
    if not _pack(book, note)['complete'] or not _pack(book, old)['complete']:
        return None
    require(all(ref[k] == v for k, v in old.anchor(ref['start'],ref['end']).items()),
            '历史摘录与原始证据不一致')
    return old


def readable(book, key):
    """Current read authority always wins over a historical cutoff."""
    if key not in book.history_access:
        book.history_access[key] = _readable_now(book, key)
    return book.history_access[key]


def _readable_now(book,key):
    node = book.nodes[key]
    if (node['version'][2][0] != book.version[2][0] or
            book.holds.get(key) == 'withdrawn'):
        return False
    pending = list(node['dependencies'])
    visited = set()
    while pending:
        parent = pending.pop()
        if parent not in visited:
            if book.holds.get(parent) == 'withdrawn':
                return False
            visited.add(parent)
            pending.extend(book.nodes[parent]['dependencies'])
    refs = []
    for k in roots_at_approval(book, key):
        ref = book.leaves[k]['ref']
        if k in book.retracted:
            return False
        # Live leaves have already passed the stricter proof checks in this
        # projection. Inactive originals require the archive path and hashes.
        if book.liveness[k]['valid']:
            if (not _can_show(book,book.snap.notes.get(ref['doc_id']))
                    or not book.archive.uninterrupted(ref['doc_id'],node['version'][0])):
                return False
        elif historical_source(book,key,ref) is None:
            return False
        refs.append(ref)
    from .scope42 import continuous, exposure
    return (book.permits_navigation(refs)
            and continuous(book,book.approval_positions[key],exposure(book,refs)))


def protected_log(book):
    """The old history command remains an audit index, not an unguarded text dump."""
    view = []
    for i, event in enumerate(book.history, 1):
        row = {k: event[k] for k in ('op','id','at','version','hold','stop','impacted',
                                     'changed','removed','change_hashes','verdict','until')
               if k in event}
        row.update(revision=i, fact_authority=False)
        view.append(row)
    return view


def _interval(book, key, day):
    """Date comparison only, with the same AND/OR structure as each proof.

    One intact alternative can establish a compatible date. Neither a later
    child nor an unrelated alternative may widen the dates of its own parents.
    """
    if not day:
        return 'not_requested'
    required = {key}
    for node in reversed(book.nodes):
        if node in required:
            required.update(book.nodes[node]['dependencies'])
    # 0 = excluded, 1 = missing a bound, 2 = inside recorded bounds.
    status = {}
    def dates(start, end, require_start):
        if (start and day < start) or (end and day >= end):
            return 0
        return 1 if require_start and not start else 2
    for node, event in book.nodes.items():
        if node not in required:
            continue
        d=event['decision']
        for leaf, source in event['sources'].items():
            note=historical_source(book,node,source['ref'])
            bounds=_calendar(note) if note else None
            status[leaf] = dates(*(bounds or (None,None)), False) if note else 1
        own = dates(d.get('since'),d.get('until'),True)
        best = max(min(status[k] for k in branch) for branch in event['branches'])
        status[node]=min(own,best)
    return ('outside','unspecified','within_recorded_dates')[status[key]]


def _rank(d, q, subject, topic):
    names = [d['subject'], *d.get('aliases', ())]
    if subject and norm(subject) not in {norm(s) for s in names}:
        return None
    if topic and norm(topic) != norm(d['topic']):
        return None
    explicit = [v for v in names if mention(v, q)]
    named = bool(subject or explicit)
    exact = bool(topic or mention(d['topic'], q))
    keys = tokens(q)
    thematic = keys & tokens(d['topic'])
    wider = keys & tokens(' '.join(d[x] for x in ('statement', 'scope', 'reason', 'exceptions')))
    if not (named or exact or thematic or wider):
        return None
    # A subject shared by the whole list does not distinguish its topics.
    # Weak character matches break ties only, never admit a new candidate.
    rest = q
    for name in sorted(names, key=len, reverse=True):
        rest = rest.replace(norm(name), ' ')
    words = query_terms(rest.strip()) if rest.strip() else {}
    subject_free = norm(d['topic']+' '+d['statement']+' '+d['scope'])
    for name in sorted(names, key=len, reverse=True):
        subject_free = subject_free.replace(norm(name),' ')
    same = query_terms(subject_free)
    weak = sum(min(v,same.get(t,0)) for t,v in words.items())
    from .query_intent import history_hint
    from .history_rank import history_score
    hint = history_hint(d, q)
    if topic or not q:
        # Preserve version ordering for explicit lookups, including the
        # read-only pointer requested by Session for a selected topic.
        detail = min(50, 6*len(thematic)) + min(20, len(wider)) + min(.99,weak/10) + hint
    else:
        detail = history_score(d, q, weak, hint)
    score = 1000*named + 100*exact + detail
    basis = ('主体或别名' if named else '事项' if exact else '用词相近')
    return score, basis


@lru_cache(maxsize=1)
def _local_ranker():
    from .rerank import Reranker
    return Reranker(cache=None)


def _order(book, rows, query, method):
    """Rank at most twelve already-visible records. Never change membership."""
    rows.sort(key=lambda r:(r[0],r[1]), reverse=True)
    if method!='local' or not query or len(rows)<2:
        return 0
    first_band=int(rows[0][0]//100)
    top=[r for r in rows[:12] if int(r[0]//100)==first_band]
    if len(top)<2:
        return 0
    pairs=[]
    for _,_,row in top:
        d=book.nodes[row['id']]['decision']
        pairs.append((query, ' '.join([d['topic'],d['subject'],*d.get('aliases',[]),
                                      d['scope'],d['statement'],d['exceptions']])))
    scores=_local_ranker().score(pairs)
    rows[:len(top)]=[r for _,r in sorted(zip(scores,top,strict=True),key=lambda x:x[0],reverse=True)]
    return len(top)


def _known_status(book, key, stop):
    """Reconstruct only annotations that were recorded, never a past authorization."""
    state = 'recorded'
    for event in book.history[:stop]:
        if key in event.get('hold', {}):
            state = event['hold'][key]
        if event['op'] == 'recheck' and event['id'] == key:
            state = 'rechecked'
        if state in ('recorded','rechecked') and key in event.get('impacted', ()):
            state = 'dependency_review'
    return state


def _annotations(book, key, stop):
    """Recognize when the operator recorded a decision and what was checked."""
    entries=[]
    for i,e in enumerate(book.history[:stop],1):
        if e.get('id')==key and e['op'] in ('approve','resolve','recheck'):
            entry=dict(revision=i,at=e['at'],op=e['op'],verdict=e.get('verdict'),
                       checked=e.get('checked',[]),until=e.get('until'))
            if e['op']=='approve':
                entry['settlement']=e['decision'].get('settlement')
                entry['checked']=e['decision'].get('reviewed_changes',[])
                if e['decision'].get('evidence_updates'):
                    entry['evidence_updates']=[dict(prior=x['prior'],replacement=x['replacement'])
                                               for x in e['decision']['evidence_updates']]
                if e['decision'].get('change_notes') and receipt_visible(book,dict(e,checked=entry['checked'])):
                    entry['change_notes']=e['decision']['change_notes']
            elif receipt_visible(book,e):
                entry['reason']=e['reason']
                if e.get('exclusion'):
                    entry['exclusion']=e['exclusion']
            entries.append(entry)
        elif key in e.get('hold',{}):
            entries.append(dict(revision=i,at=e['at'],op='hold',verdict=e['hold'][key]))
    return entries


def trace(book, request):
    params(request, (), ('target','question','subject','topic','limit','known_revision',
                         'known_on','effective_on','budget','method'))
    with book._access():
        book._project()
        today = book.version[2][1]
        stop = request.get('known_revision', book.seq)
        require(type(stop) is int and 0 <= stop <= book.seq, '历史版本超出范围')
        if 'known_on' in request:
            require('known_revision' not in request, '请选择单一查阅截止条件')
            day = iso_day(request['known_on'])
            require(day <= today, '不能预知未来登记')
            stop = sum(e['version'][2][1] <= day for e in book.history)
        effective = None
        if 'effective_on' in request:
            effective = iso_day(request['effective_on'])
            require(effective <= today, '不能推断未来适用性')
        limit = request.get('limit', 8)
        budget = request.get('budget', 2400)
        require(type(limit) is int and 1 <= limit <= 40 and type(budget) is int
                and 1 <= budget <= 12000, '条数或阅读上限无效')
        target = simple_id(request['target']) if 'target' in request else None
        fields = {k:clean(request[k], 2000 if k == 'question' else 120)
                  for k in ('question','subject','topic') if k in request}
        require(bool(target) != bool(fields), '先按问题查找，再单独用编号打开历史记录')
        q = norm(fields.get('question', ''))
        method=request.get('method','lexical')
        require(method in ('lexical','local') and (method!='local' or q), '本地重排需要历史问题')
        out = dict(mode='history', known_revision=stop, current_revision=book.seq,
                   effective_on=effective, fact_authority=False, applicability_checked=False,
                   usable_now=False, used=0, items=[],
                   notice='仅查阅复核记录。登记时间不代表实际采用时间，旧推论不得直接沿用。')
        rows = []
        for i, event in enumerate(book.history[:stop], 1):
            if event['op'] != 'approve':
                continue
            k, d = event['id'], event['decision']
            if target and k != target:
                continue
            rank = ((0, '指定记录') if target else
                    _rank(d, q, fields.get('subject'), fields.get('topic')))
            if rank is None or not readable(book, k):
                continue
            card = book._card(k)
            within = _interval(book, k, effective)
            row = dict(id=k, subject=d['subject'], topic=d['topic'], scope=d['scope'],
                       revision=i, recorded=event['at'], recorded_day=event['version'][2][1],
                       match=rank[1], since=d.get('since'), until=d.get('until'),
                       date_check=within, known_status=_known_status(book, k, stop),
                       learned_later=bool(effective and event['version'][2][1] > effective),
                       now=dict(status=card['status'], reason=card['reason'],
                                explanation=REASONS.get(card['reason'], '请继续核对')),
                       fact_authority=False, usable_now=False)
            if target:
                evidence = []
                for leaf in roots_at_approval(book, k):
                    ref = book.leaves[leaf]['ref']
                    source = historical_source(book,k,ref)
                    evidence.append(dict(ref, text=source.excerpt(ref['start'], ref['end']),
                                         source_status=validity(source),
                                         leaf=leaf, superseded_source=source.sha!=book.snap.notes[ref['doc_id']].sha))
                cost = sum(len(r['text']) for r in evidence)
                if cost > budget:
                    return dict(out, status='insufficient_budget', required=cost)
                out['used'] = cost
                row.update(historical=dict(statement=d['statement'], reason=d['reason'],
                                           exceptions=d['exceptions'], evidence=evidence,
                                           reviews=_annotations(book,k,stop),
                                           branches=event['branches'], parents=event['dependencies'],
                                           replaces=d.get('replaces')))
            rows.append((rank[0], i, row))
        out.update(method=method, reranked=_order(book,rows,q,method))
        out['items'] = [r[2] for r in rows[:limit]]
        out.update(total=len(rows), omitted=max(0, len(rows)-limit),
                   status=('unavailable' if target else 'no_visible_match') if not rows
                   else ('history_only' if target else 'choose_record'))
        return out
