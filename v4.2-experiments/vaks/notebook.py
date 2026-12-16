"""Local derivations. Suggestions never enter proofs without a separate review.

Inputs are immutable source positions or older derivation IDs. The current
projection is reconstructed from the log. A broken dependency never acts as a
positive fact, even if the last projection predated a source change.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import date
import json
import secrets
import re
import zlib

from .impact import DISJOINT, affected_by, compare_change, profile, question_risk
from .attribution import CHANGE, qualify, period_check
from .common import IntegrityError, canonical, digest, open_db, simple_id, transaction, utc
from .language import norm, numbers
from .learning import clean, hash_text, live_index, require, sources, text_of, timeline
from .planning import Request
from .policy import cues, domains
from .proofs import affected, evaluate
from .reviewed import ReviewMap
from .workspace import params, state
from . import changefeed
from .version42 import LEDGER
from .schedule42 import deferred_start

_SCHEMA = """
CREATE TABLE IF NOT EXISTS checkpoint (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), data TEXT NOT NULL, sha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY, data TEXT NOT NULL, sha TEXT NOT NULL);
"""


def _read(row):
    raw=row['data']
    require(digest(raw) == row['sha'], '推导记录校验失败')
    if isinstance(raw,bytes):
        try:
            stream=zlib.decompressobj()
            raw=stream.decompress(raw, 16*1024*1024)
            require(stream.eof and not stream.unused_data,'推导记录截断或超出限额')
        except zlib.error:
            raise IntegrityError('推导记录解压失败') from None
    return json.loads(raw)


def stamp(ws):
    ws._current()
    snap = ws.snapshot
    return [snap.generation, snap.fingerprint, timeline(ws)]


def _id(prefix):
    return prefix + secrets.token_hex(12)


def _key(d):
    return norm(d['subject']), norm(d['topic'])


def _leaf(ref):
    return 'L' + hash_text(ref)


def _display(snap, ref):
    return dict(ref, text=text_of(snap, ref))


def _overlap(a, b):
    return (a['doc_id']==b['doc_id'] and a['source_sha256']==b['source_sha256']
            and a['start']<=b['end'] and b['start']<=a['end'])


def _counter(note, labels):
    body = norm(note.path + '\n' + '\n'.join(note.lines[note.front_end:]))
    # May be a new, previously unlinked correction. A specific same-subject
    # addition can matter without a change verb. Unscoped explicit corrections
    # require review too, even if their text uses a previously unknown alias.
    return (any(norm(x) in body for x in labels) or bool(CHANGE.search(body))
            or any(w in body for w in ('改到','取消','延期','改期','另行通知','不再','延至','修订','撤销','例外','postpon','exception','cancel'))
            or 'possible_supersession' in cues(body) or bool(note.meta.get('supersedes')))


_QUALIFIER = re.compile(
    r'第?[0-9一二三四五六七八九十]+(?:期|班|组|队|部|届|区|年|月|版)|'
    r'[甲乙丙丁东西南北春夏秋冬](?:校区|分校|场馆|分部|班|队|组|季|区)|(?:team|group|class|version)\s*[a-z0-9]+',re.I)


def _addressed(d, question):
    return not _mismatch(d, question)


def _mismatch(d, question):
    from .query_intent import condition_mismatch, review_wording
    # Always check the user's own words, including the original name,
    # exceptions and cohort. Only a question form may be reconsidered.
    failed = _question_scope(d, question) or question_risk(d, question)
    if failed in ('unreviewed_detail', 'relative_period'):
        wording = review_wording(d, question)
        if wording is not None:
            failed = _question_scope(d, wording) or question_risk(d, wording)
    return failed or condition_mismatch(d, question)


def _question_scope(d, question):
    from .attribution import binds
    from .transfer import tokens
    # A mention peculiar to the exceptions is a reason to stop, never proof
    # of applicability. Phrases shared with the affirmative claim are weaker.
    ordinary = tokens(' '.join(d[k] for k in ('subject','statement','scope')))
    if tokens(question) & (tokens(d['exceptions']) - ordinary):
        return 'exception_terms'
    q = numbers(norm(question))
    scope = numbers(norm(' '.join([d['scope'], d['statement'], d['subject']])))
    qualifiers = _QUALIFIER.findall(q)
    if re.search(r'(?:新|旧|老|大|小|副|非|原)'+re.escape(norm(d['subject'])),q):
        return 'modified_subject'
    if re.search(r'不包括|不包含|不适用|排除|除外|以外|例外|除去|除了|除非|不含|豁免对象|非会员|非成员|'
                 r'上个?月|下个?月|本月|当月|明年|去年|外校|(?:except|excluding|outside|other than)\b',q):
        return 'scope_or_time'
    known = set(_QUALIFIER.findall(scope))
    if any(v not in known for v in qualifiers):
        return 'new_qualifier'
    # A case-specific cohort must be explicit in the question too.
    if set(_QUALIFIER.findall(numbers(norm(d['statement'])))) - set(qualifiers):
        return 'missing_qualifier'
    if not (binds(d['subject'],question) or any(
            binds(numbers(norm(d['subject'])) + v,q) for v in qualifiers)):
        return 'unbound_subject'
    return ''


def _approval_check(view):
    """Report the same evidence checks the operator will encounter at signing.

    This is computed from the normalized plan on both paths. The caller
    cannot supply a check result. Token, signer and ledger freshness still
    have to be checked when writing.
    """
    problems=[]
    resolution=view.get('resolution') or {}
    if resolution.get('additional_explanations_for'):
        problems.append(dict(code='explain_changes',
            detail='另有涉及同一主体或明确限制的变更，须逐条说明为何不影响此次修订并重新预览',
            changes=resolution['additional_explanations_for']))
    elif resolution.get('required'):
        problems.append(dict(code='missing_support', detail='原依据未覆盖明确更正，请重新取证',
                             instruction=resolution.get('reason') or '补充覆盖全部变动的直接原句。'))
    decision=view['decision']
    subject=norm(decision['subject'])
    material=[r['text'] for r in view['sources']]
    material.extend(r['text'] for parent in view['parents'].values() for r in parent['sources'])
    checked_heading=any(c.get('matched') and c.get('title_used') and c.get('formal_language')
                        for c in resolution.get('rule_checks',{}).values())
    if not checked_heading and not any(subject in norm(text) for text in material) and not any(
            v in ('heading','label','filename') for v in view['attribution']):
        problems.append(dict(code='missing_subject',detail='主体无法追溯到所选原文或标题，暂不采用'))
    qualifiers=set(_QUALIFIER.findall(numbers(norm(' '.join(
        decision[k] for k in ('subject','scope','statement'))))))
    marked=re.compile(re.escape(numbers(subject))+'('+_QUALIFIER.pattern+')',re.I)
    if any(not set(marked.findall(numbers(norm(raw)))).issubset(qualifiers) for raw in material):
        problems.append(dict(code='subject_qualifier',detail='原文主体的限定与推断范围不一致'))
    if 'supersession' in view['attribution']:
        problems.append(dict(code='supersession',detail='存在旧版或撤回线索，暂不采用'))
    return dict(ready_for_signature=not problems,problems=problems,
                authority_verified=False, instruction='在当前版本预检，仍需核实来源、权限、条件和例外。')


class Book:
    """One vault, domain and experiment partition. Readers never create a file."""

    def __init__(self, ws, domain, bank='pilot'):
        self.ws, self.snap = ws, ws.snapshot
        self.domain = clean(domain)
        # Keep each revision's signed decisions and reviews in its own
        # experiment. Do not import approvals under different evidence rules.
        self.identity = hash_text([LEDGER, str(self.snap.root), self.snap.space, domain, simple_id(bank)])
        self.path = ws.run / ('reasoning42-' + self.identity + '.sqlite')
        if hasattr(ws,'banks'):
            if ws.banks.get(domain,bank)!=bank:
                ws.desk.clear()
            ws.banks[domain]=bank

    @contextmanager
    def _access(self, write=False, syncing=False):
        require(write or self.path.is_file(), '请先用 flow sync 建立当前资料范围的基准')
        db = open_db(self.path, readonly=not write)
        self.archive = changefeed.Archive(self)
        self._navigation_cache = {}
        try:
            if write:
                db.executescript(_SCHEMA)
            with transaction(db) if write else db:
                if not write:
                    db.execute('BEGIN')
                row = db.execute('SELECT * FROM checkpoint').fetchone()
                cp = _read(row) if row else {}
                require(not cp or cp['identity'] == self.identity, '资料范围不符')
                self.version = stamp(self.ws)
                require(self.version[2][1] >= cp.get('last_day', ''), '当前日期早于已登记日期，请先核对系统时间')
                require(live_index(self.ws), '目录已变化，请先同步')
                if not syncing:
                    require(cp and cp['snapshot'] == self.version[:2], '资料已变化，请先用 flow sync 同步')
                self.db, self.cp = db, cp
                self.seq = 0
                self.nodes, self.leaves, self.holds, self.pending = {}, {}, {}, {}
                self.stopped, self.retracted = set(), set()
                self.history = []
                self.approval_positions = {}
                self.last_review = {}
                self.resolutions = {}
                for row in db.execute('SELECT * FROM events ORDER BY seq'):
                    event = _read(row)
                    require(row['seq'] == self.seq + 1 and event['identity'] == self.identity, '日志不连续')
                    self.seq += 1
                    self._apply(event)
                require(self.seq == cp.get('seq', 0), '日志版本不符')
                from .disclosure42 import active
                with active(self):
                    yield
                if write:
                    self.cp.update(seq=self.seq, identity=self.identity, snapshot=self.version[:2],
                                   last_day=self.version[2][1])
                    raw = canonical(self.cp)
                    db.execute('INSERT OR REPLACE INTO checkpoint VALUES (1,?,?)', (raw, digest(raw)))
                else:
                    # WAL readers keep their original snapshot. Reopening the
                    # bank also catches a withdrawal without a catalogue change.
                    with closing(open_db(self.path,readonly=True)) as latest:
                        seq=latest.execute('SELECT COALESCE(MAX(seq),0) FROM events').fetchone()[0]
                        require(seq==self.seq,'读期间已登记新的变更，请重查。')
                require(self.version == stamp(self.ws) and live_index(self.ws), '本次操作期间原件或登记变化')
        finally:
            self._navigation_cache = None
            self.archive.close()
            db.close()

    def _apply(self, event):
        self.history.append(event)
        op = event['op']
        if op == 'proposal':
            self.pending[event['id']] = event
        elif op == 'approve':
            self.leaves.update(event['sources'])
            self.nodes[event['id']] = event
            self.approval_positions[event['id']] = self.seq
            self.pending.pop(event['decision'].get('proposal'), None)
        elif op == 'dismiss':
            self.pending.pop(event['id'], None)
        if op in ('approve','recheck'):
            self.last_review[event['id']] = event['version'][2][1]
            self.resolutions.pop(event['id'], None)
        if op == 'resolve':
            self.resolutions[event['id']] = event
        if op=='recheck':
            self.holds.pop(event['id'],None)
        for key in event.get('renew_pending',[]):
            self.pending[key]=dict(self.pending[key],version=event['version'])
        if op == 'withdraw':
            self._navigation_cache.clear()
            self.retracted.update(event.get('stop', []))
        self.stopped.update(event.get('stop', []))
        # Replacing a withdrawn node must not re-open that node or its
        # descendants for historical disclosure.
        for key, reason in event.get('hold', {}).items():
            if self.holds.get(key)!='withdrawn':
                self.holds[key]=reason

    def _append(self, op, **fields):
        event = dict(op=op, at=utc(), version=self.version, identity=self.identity, **fields)
        raw = canonical(event)
        # Keep records independent. Reading a revision never needs to replay
        # a compressed delta chain or fetch a base snapshot from another bank.
        if 768 < len(raw) < 16*1024*1024:
            data=raw.encode()
            if len(data) < 16*1024*1024:
                packed=zlib.compress(data, 1)
                if len(packed) < len(data):
                    raw=packed
        self.seq += 1
        self.db.execute('INSERT INTO events VALUES (?,?,?)', (self.seq, raw, digest(raw)))
        self._apply(event)
        return event

    def _guard(self, ref, *, proof=True):
        from .association import eligible_span, _allowed
        from .scope42 import kind
        try:
            note = self.snap.notes[ref['doc_id']]
            if kind(note)=='derived':
                return False
            if ((proof and period_check(note,ref)) or not eligible_span(note,ref['start'],ref['end'])
                    or not _allowed(note,self.domain,self.snap.space)):
                return False
            sources(self.snap, self.domain, [ref])
            return not (self.view.overlaps(ref) or ref['doc_id'] in self.view.unlocated)
        except (IntegrityError, ValueError, KeyError):
            return False

    def _project(self):
        self.history_access = {}
        with state(self.ws.run, self.snap) as (_, history):
            self.view = ReviewMap(history, Request(question='现行记录', mode='requirements', domain=self.domain))
        # Retire known copies together, but allow an independently re-reviewed
        # revision of a changed source. Explicit revocation stays family-wide.
        self.liveness = {k:dict(family=('retired:'+v['family'] if k in self.stopped
                                        and k not in self.retracted else v['family']),
                               valid=k not in self.stopped and self._guard(v['ref'])
                               and self.permits_navigation([v['ref']]))
                         for k,v in self.leaves.items()}
        self.proofs = {k:v['branches'] for k,v in self.nodes.items()}
        available = dict(self.proofs)
        today = self.version[2][1]
        due = {}
        self.due = {}
        for k, v in self.nodes.items():
            last = self.last_review[k]
            if last not in due:
                due[last] = changefeed.boundaries(self, last)
            if due[last]:
                self.due[k] = due[last]
            end = v['decision'].get('until')
            if (k in self.holds or k in self.due or (end and today >= end)
                    or self.version[2][0] != v['version'][2][0]):
                # An unresolved constraint cannot be bypassed by another branch.
                available[k] = [['!' + k]]
        # Re-check only the branch that relied on a changed set of parent
        # proofs. An independent, unaffected branch may still support the child.
        deps = {k:v.get('dependencies', {}) for k,v in self.nodes.items()
                if available[k] == self.proofs[k]}
        self.results = evaluate(available, self.liveness, dependencies=deps)

    def _card(self, node):
        event, outcome = self.nodes[node], self.results[node]
        d = event['decision']
        why = self.holds.get(node)
        if not why and self.version[2][0] != event['version'][2][0]:
            why = 'ledger_changed'
        if not why and d.get('until') and d['until'] <= self.version[2][1]:
            why = 'expired'
        if not why and node in self.due:
            why = 'calendar_boundary'
        # A tombstone can explain the pause without exposing the previous
        # title when its material is no longer available in this domain.
        from .trace import readable
        visible = readable(self,node)
        return dict(id=node, subject=d['subject'] if visible else None,
                    topic=d['topic'] if visible else None, kind='inference',
                    fact_authority=False, status='reviewed' if outcome['valid'] else 'suspended',
                    reason=why or ('supported' if outcome['valid'] else 'missing_dependency'),
                    **outcome)

    def status(self, history=False):
        with self._access():
            self._project()
            result = dict(revision=self.seq, cards=[self._card(k) for k in self.nodes],
                          pending=[p['id'] for p in self.pending.values() if self._ready(p)],
                          needs_refresh=self._stale())
            if history:
                from .trace import protected_log
                result['history'] = protected_log(self)
            return result

    def _render(self, proposal):
        require(proposal['version'] == self.version, '旧提案需要重新查证')
        refs = [proposal['trigger'], *proposal['related']]
        require(all(self._guard(r,proof=False) for r in refs) and self.permits_navigation(refs), '提案来源不可用')
        return dict(id=proposal['id'], status='candidate', fact_authority=False,
                    trigger=_display(self.snap, refs[0]),
                    related=[_display(self.snap, r) for r in refs[1:]],
                    question=proposal['question'], signals=proposal['signals'],
                    assessment=proposal.get('assessment',{'kind':'clue'}),
                    primary_count=proposal.get('primary_count',len(proposal['related'])))

    def _ready(self,p):
        refs=[p['trigger'],*p['related']]
        return (p['version']==self.version and self.permits_navigation(refs)
                and all(self._guard(r,proof=False) for r in refs))

    def _stale(self):
        return [p['id'] for p in self.pending.values() if not self._ready(p)]

    def queue(self):
        with self._access():
            self._project()
            return dict(proposals=[self._render(p) for p in self.pending.values()
                                   if self._ready(p)], needs_refresh=self._stale())

    def proposals(self):
        return self.queue()['proposals']

    def _screen(self, changed, removed, old):
        changed_kinds = {doc:profile(self.snap.notes[doc]) for doc in changed}
        retained = self.cp.setdefault('screened',{})
        holds, decisions, renew = {}, {}, []
        last_version = self.cp.get('last_version')
        fresh={doc for doc in changed if doc not in old and doc in self.cp.get('calendar',{})}
        if fresh:
            # A reappearance or domain move is not the first announcement.
            fresh.difference_update(doc for e in self.history if e['op']=='sync'
                                    for doc in e['changed']+e['removed'])
        for key,event in list(self.nodes.items())+list(self.pending.items()):
            if self.holds.get(key) in ('withdrawn', 'replaced'):
                continue
            pending = event['op']=='proposal'
            if pending and event['version']!=last_version:
                continue  # A later innocuous edit cannot clear an earlier conflict.
            if pending:
                refs=[event['trigger'],*event['related']]
            else:
                roots=set(self.results[key]['roots']) | set(event['sources'])
                refs=[self.leaves[x]['ref'] for x in roots]
            cleared=set(retained.get(key,[]))
            why=compare_change(self.snap,event,refs,changed,old,changed_kinds,cleared,nodes=self.nodes)
            # A deletion of a direct leaf is already handled by proof evaluation.
            # Never let an unreviewed cancellation disappear by deleting its file.
            direct = {r['doc_id'] for r in refs}
            if fresh and not (pending or key in self.holds or key in self.due
                              or event.get('guarded_roots')) and self.results[key]['valid']:
                for doc in fresh:
                    note=self.snap.notes[doc]
                    if (why[doc]!='proof_condition' and not event.get('dependencies')
                            and deferred_start(note,self.version[2][1],added=True,direct=doc in direct,
                                      calendar=self.cp['calendar'],decision=event['decision'])):
                        why[doc]='future_notice'
            why.update({doc:'removed' for doc in removed if doc not in cleared and doc not in direct})
            # A formal review must name the same partition as every proof
            # source. No keyword, partial title match or implicit project can
            # clear a change. Never suppress a direct dependency or a move.
            from .scope42 import partitions, outside_change
            scope=event.get('decision',{}).get('scope')
            if scope and direct and all(d in self.snap.notes and
                    partitions(self.snap.notes[d])=={scope} for d in direct):
                for doc in why.keys()-direct:
                    if outside_change(self,doc,old.get(doc),self.cp['snapshot'][0],
                                      self.snap.notes.get(doc),scope):
                        why[doc]='different_partition'
            cleared.difference_update(removed+changed)
            cleared.update(k for k,v in why.items() if v in DISJOINT)
            if cleared:
                retained[key]=sorted(cleared)
            else:
                retained.pop(key,None)
            if why:
                decisions[key]=why
            if key in self.holds:
                continue  # Retain the original hold and age, but classify each later edit.
            if pending:
                if (event['version']!=self.version and not affected_by(why)
                        and event['version'][2]==self.version[2]
                        and all(self._guard(r,proof=False) for r in refs)
                        and self.permits_navigation(refs)):
                    renew.append(key)
            elif self.version[2][0]!=event['version'][2][0]:
                holds[key]='ledger_changed'
            elif affected_by(why):
                holds[key]=('scope_unchecked' if 'unclassified' in why.values()
                            or 'previous_version_unchecked' in why.values() else 'review_change')
        self.cp['last_version']=self.version
        return holds,decisions,renew

    def recheck(self, target, *, token=None, reviewer=None, reason=None):
        # Releasing a hold certifies only that the supplied changes are irrelevant.
        # A substantive correction needs a replacement decision with fresh sources.
        from .learning import require
        target=simple_id(target)
        with self._access(write=token is not None):
            self._project()
            pending=target in self.pending
            if pending:
                event=self.pending[target]
                require(event['version']!=self.version,'提案当前无需恢复')
                refs=[event['trigger'],*event['related']]
            else:
                require(target in self.nodes and self.holds.get(target) in
                        ('scope_unchecked','review_change'),'仅能重核未决的资料变化。冲突、到期与临时例外需走复核台')
                event=self.nodes[target]
                require(target not in self.due,'时效发生变化，须走复核台')
                require(not event['decision'].get('until') or event['decision']['until']>self.version[2][1],
                        '判断已过期，须另立修订')
                refs=[v['ref'] for v in event['sources'].values()]
                require(self.version[2][0]==event['version'][2][0],'正式登记变化，须另建修订')
            require(all(self._guard(r,proof=not pending) for r in refs)
                    and self.permits_navigation(refs),'依赖已变化，须重新取证')
            if not pending:
                for parent,expected in event['dependencies'].items():
                    result=self.results[parent]
                    require(result['valid'] and expected==result['roots'],'父证明待核或已变化')
                    refs.extend(self.leaves[k]['ref'] for k in expected)
            changes=[]
            for entry in reversed(self.history):
                if entry.get('id')==target and entry['op'] in ('approve','proposal','recheck'):
                    break
                if entry['op']=='sync':
                    for doc in entry['changed']+entry['removed']:
                        n=self.snap.notes.get(doc)
                        visible=changefeed._can_show(self,n)
                        changes.append(dict(doc_id=doc,version=entry['version'][:2],
                            path=n.path if visible else None,latest_sha256=n.sha if visible else None,
                            recorded=entry.get('change_hashes',{}).get(doc),
                            signal=entry.get('screening',{}).get(target,{}).get(doc,'check')))
            material=event['question'] if pending else event['decision'].copy()
            if not pending and 'evidence_updates' in material:
                material['evidence_updates']=[dict(prior=x['prior'],replacement=x['replacement'])
                                              for x in material['evidence_updates']]
            if (not pending and 'change_notes' in material and not changefeed.receipt_visible(
                    self,dict(event,checked=material.get('reviewed_changes',[])))):
                material.pop('change_notes')
            view=dict(target=target,revision=self.seq,version=self.version,
                      payload=material,
                      evidence=[_display(self.snap,r) for r in refs],changes=changes[::-1],
                      instruction='只显示最新路径和版本摘要，中间版本须另查历史原件。逐项核对范围和例外，不能排除影响就保持暂停，有影响另立修订。')
            if not pending:
                from .adjudication import recheck_guard, signed_exclusion
                view['review'] = recheck_guard(self, target, token is not None)
                view['instruction'] = '复核所有差异。只核实无关变动，冲突、例外或缺件请转复核台。'
            signature=hash_text([self.identity,view])
            if token is None:
                require(reviewer is None and reason is None,'预览时仅传 target')
                return dict(token=signature,**view)
            require(token==signature,'重核上下文已变化，请重新预览')
            by,explanation=clean(reviewer),clean(reason,600)
            exclusion=view.get('review',{}).get('exclusion')
            self._append('recheck',id=target,reviewer=by,reason=explanation,
                         **({'exclusion':signed_exclusion(exclusion,by,token,explanation)} if exclusion else {}),
                         checked=view.get('review',{}).get('checked',[]),
                         token=token,renew_pending=[target] if pending else [])
            self._project()
            if pending:
                return dict(revision=self.seq,proposal=self._render(self.pending[target]))
            card=self._card(target)
            require(card['valid'],'证明未恢复，不能放行')
            return dict(revision=self.seq,card=card,affected=affected(self.proofs,[target]))

    def sync(self, *, max_chars=1600, bootstrap=False, defer=False, _trial_opening=False, _ai5=None):
        from .association import discover
        require(type(max_chars) is int and 1 <= max_chars <= 12000, '无效的联想额度')
        with self._access(True, syncing=True):
            before = self.cp.get('files')
            now = {k:hash_text([n.sha,n.path]) for k,n in self.snap.notes.items()
                   if self.domain in domains(n, self.snap.space)}
            require(before is not None or now, '找不到指定范围')
            old = before or {}
            changed = sorted(k for k,v in now.items() if old.get(k)!=v)
            removed = sorted(old.keys()-now.keys())
            initial = before is None
            if initial and not bootstrap:
                changed = []
            self._project()
            changefeed.capture(self, now, changed, removed, initial)
            prior = self.cp.get('last_version', self.version)
            gap = self.version[0] > prior[0]+1
            stop = sorted(k for k,v in self.liveness.items() if not v['valid'] and k not in self.stopped)
            holds,screening,renew=self._screen(changed,removed,old)
            if gap:
                renew = []
                holds.update({k:'interrupted_sync' for k in self.nodes
                              if self.holds.get(k) not in ('replaced','withdrawn')})
            families = {self.leaves[k]['family'] for k in stop}
            dirty = [k for k,v in self.leaves.items() if v['family'] in families]
            impact = sorted(set(holds) | set(self.due) |
                            set(affected(self.proofs, dirty + list(holds) + list(self.due))))
            if initial or self.cp.get('snapshot') != self.version[:2] or holds or stop or renew:
                self._append('sync', changed=changed, removed=removed, hold=holds, stop=sorted(set(dirty)-self.stopped),
                             screening=screening,renew_pending=renew,sync_gap=gap,
                             previous_generation=prior[0],previous_ledger=prior[2][0],
                             change_hashes={i:[old.get(i),now.get(i)] for i in changed+removed},
                             impacted=impact)
            self.cp['files'] = now
            output = discover(self.ws, self.domain, changed, max_chars=max_chars) if changed and not defer else {
                'proposals':[], 'metrics':{}}
            from .pipeline import prepare
            proposals = []
            audit = {}
            withheld=[]
            for p in output['proposals']:
                refs = [p['trigger'], *p['related']]
                require(len(set(r['doc_id'] for r in refs))==len(refs)
                        and refs[0]['doc_id'] in changed and len(refs)>1, '候选来源重复或触发版本不符')
                require(sum(len(text_of(self.snap,r)) for r in refs)<=max_chars,'候选超出额度')
                if not all(self._guard(r,proof=False) for r in refs):
                    continue
                info=prepare(self,p,max_chars)
                if not p['assessment']['emit']:
                    withheld.append(dict(doc_id=p['trigger']['doc_id'],assessment=p['assessment']))
                for k,v in info.items():
                    audit[k] = audit.get(k,0)+v
                if not p['assessment']['emit']:
                    continue
                require(sum(len(text_of(self.snap,r)) for r in [p['trigger'],*p['related']])
                        <=max_chars,'完整候选超出额度')
                event = self._append('proposal', id=_id('P'), **p)
                proposals.append(self._render(event))
            self._project()
            if _trial_opening:
                # Only explicit foreground ingest requests this receipt. Use
                # the bank transaction, never a second event or a reader here.
                from .progress42 import reserve_opening
                require(_trial_opening is True and defer is True,'仅允许显式前台整理。')
                output['metrics']['opening_bytes']=reserve_opening(self)
            if _ai5 is not None:
                from .session42 import reserve_import
                require(not _trial_opening and bootstrap is True and defer is True,
                        '仅限显式的实验导入。')
                output['metrics']['ai5_batch'] = reserve_import(self, _ai5, changed, removed)
            return dict(initial=initial, changed=changed, removed=removed, proposals=proposals,
                        affected=impact,screening=screening,renewed=renew,withheld=withheld,deferred=defer,
                        cards=[self._card(k) for k in self.nodes],
                        metrics={**output['metrics'], 'scope_files':len(now),'fast_context':audit,
                                 'chars':sum(len(ref['text']) for p in proposals
                                             for ref in [p['trigger'],*p['related']]),
                                 'checked_roots':len(self.leaves),'checked_proofs':len(self.nodes)},
                        revision=self.seq)

    def _plan(self, payload):
        params(payload, ('subject','topic','statement','scope','reason','exceptions','sources','branches'),
               ('proposal','replaces','since','until','aliases','settlement','reviewed_changes','change_notes',
                'evidence_updates'))
        d = payload.copy()
        for name in ('subject','topic','statement','scope','reason','exceptions'):
            clean(d[name], 120 if name in ('subject','topic') else 600)
        prior_key=d.get('replaces')
        if isinstance(prior_key,str) and prior_key in self.nodes and 'aliases' not in d:
            # Keep registered names visible in a successor's preview. Omitting
            # the optional field must not discard a watched publisher name.
            prior_labels=self.nodes[prior_key]['decision'].get('aliases',[])
            if prior_labels:
                d['aliases']=list(prior_labels)
        aliases = d.get('aliases', [])
        require(isinstance(aliases,list) and len(aliases)<=12, '别名应为列表')
        for a in [d['subject'],*aliases]:
            require(len(clean(a)) >= 2 and norm(a), '主体或别名太短')
        if 'since' in d:
            require(changefeed.iso_day(d['since']) <= self.version[2][1], '未来规则不能提前作为当前判断')
        if 'until' in d:
            require(isinstance(d['until'],str) and len(d['until'])==10,'有效期须是 ISO 日期')
            expiry = date.fromisoformat(d['until'])
            require(expiry.isoformat()==d['until'] and d['until']>self.version[2][1], '有效期不符')
        previous = [k for k,v in self.nodes.items() if _key(v['decision'])==_key(d)]
        require(d.get('replaces')==(previous[-1] if previous else None), '需指明这项判断的上一版')
        refs = d['sources']
        require(isinstance(refs,list) and 1<=len(refs)<=12, '至少需要一处本次原文，最多十二处')
        entry, refnames, shown = {}, {}, []
        families = {v['ref']['excerpt_sha256']: v['family'] for v in self.leaves.values()
                    if v['ref']['doc_id'] in self.snap.notes and
                    self.snap.notes[v['ref']['doc_id']].sha == v['ref']['source_sha256']}
        for i, item in enumerate(refs, 1):
            params(item, ('anchor',), ('family',))
            original = dict(item['anchor'])
            supplied = original.pop('text', None)
            ref, = sources(self.snap, self.domain, [original])
            from .scope42 import kind
            require(kind(self.snap.notes[ref['doc_id']])=='original','当前用途不能把线索当成已核事实。')
            require(supplied is None or supplied == text_of(self.snap, ref), '原文与引文不一致')
            require(self._guard(ref), '已撤回或有争议的原文')
            require(not any(_overlap(v['ref'], ref) and k in self.retracted
                            for k,v in self.leaves.items()),'已停用的重叠原文')
            name, key = 'S'+str(i), _leaf(ref)
            # A restored path may have identical bytes. Fresh approval creates
            # a new leaf. The old version and explicit withdrawals stay stopped.
            if key in self.stopped:
                key=next((k for k,v in self.leaves.items() if k not in self.stopped and
                          v['ref']==ref), 'L'+hash_text([ref,self.seq]))
            require(key not in entry, '重复依据')
            for older in entry.values():
                a = older['ref']
                require(a['doc_id']!=ref['doc_id'] or ref['end']<a['start'] or a['end']<ref['start'],
                        '相交证据请先合并')
            # Matching verbatim excerpts must not be split into competing families.
            quote = ref['excerpt_sha256']
            require(all(self.leaves[k]['ref']['excerpt_sha256'] != quote for k in self.retracted),
                    '明确撤回的同文不能重新用作证明')
            require(self.permits_navigation([ref]),'依据与已撤回的来源或内容重合')
            prior = self.leaves.get(key)
            default_family = 'F'+hash_text([quote,ref['source_sha256']])
            # Inherit registered provenance across revisions of the same document.
            # Never allow an omitted label to circumvent a family withdrawal.
            ancestors = {v['family'] for v in self.leaves.values()
                         if v['ref']['doc_id']==ref['doc_id']
                         and v['ref']['source_sha256']!=ref['source_sha256']}
            if len(ancestors)==1:
                default_family = next(iter(ancestors))
            elif ancestors:
                require(item.get('family') in ancestors,'多来源文件的修订需明确原始出处族')
            family = simple_id(item.get('family', families.get(quote, default_family)))
            require(not ancestors or family in ancestors,'修订不能隐去原始出处族')
            require(not prior or prior['family']==family, '不能改写已登记的来源族')
            require(families.setdefault(quote,family)==family,'同文不可重复认定为独立来源')
            refnames[name] = key
            entry[key] = dict(ref=ref,family=family)
            shown.append(dict(label=name, id=key, family=family, **_display(self.snap,ref)))
        d['sources'] = [dict(anchor=v['ref'],family=v['family']) for v in entry.values()]
        if 'proposal' in d:
            event = self.pending.get(d['proposal'])
            require(event and self._ready(event),'提案已变化')
            quoted={_leaf(v['ref']) for v in entry.values()}
            require(_leaf(event['trigger']) in quoted and any(_leaf(r) in quoted for r in event['related']),
                    '提案需要触发原文和至少一处关联依据')
        plan = d['branches']
        require(isinstance(plan,list) and plan and len(plan)<=32, '缺少完整证明')
        compiled, parents, seen = [], {}, set()
        for branch in plan:
            require(isinstance(branch,list) and branch and len(branch)<=32,'空证明或过长')
            result = []
            for label in branch:
                simple_id(label)
                if label in refnames:
                    seen.add(label)
                    result.append(refnames[label])
                else:
                    require(label in self.results and self.results[label]['valid']
                            and label != d.get('replaces'), '上游推断无效')
                    from .trace import readable
                    require(readable(self,label),'上游原判断还有不可查阅的输入。')
                    parent = self.nodes[label]['decision']
                    parents[label] = dict(statement=parent['statement'],scope=parent['scope'],
                        exceptions=parent['exceptions'],subject=parent['subject'],topic=parent['topic'],
                        sources=[_display(self.snap,self.leaves[k]['ref']) for k in self.results[label]['roots']])
                    result.append(label)
            require(len(set(result))==len(result) and sorted(result) not in compiled,'重复证明项')
            compiled.append(sorted(result))
        require(seen==set(refnames), '存在未分配的来源')
        blocked_families = {v['family'] for v in self.liveness.values() if not v['valid']}
        require(all(v['family'] not in blocked_families for v in entry.values()),'已停用的原始出处族')
        if previous:
            downstream = affected(self.proofs, [previous[-1]])
            require(not set(downstream).intersection(parents), '不能依靠旧结论的下游续接自己')
        labels = [d['subject'],*aliases]
        flags = qualify(self.ws, self.domain, d['subject'], [v['ref'] for v in entry.values()])
        notice = [n.path for n in self.snap.notes.values()
                  if changefeed._can_show(self,n) and _counter(n,labels)
                  and n.doc_id not in {v['ref']['doc_id'] for v in entry.values()}]
        changed_paths = set()
        if previous:
            for event in reversed(self.history):
                if event['op']=='approve' and event['id']==previous[-1]:
                    break
                if event['op']=='sync':
                    changed_paths.update(self.snap.notes[x].path for x in event['changed']
                                         if x in self.snap.notes and
                                         changefeed._can_show(self,self.snap.notes[x]))
        dependencies = {k:self.results[k]['roots'] for k in parents}
        from .adjudication import replacement_guard
        replacement = replacement_guard(self, d, entry)
        guarded = [refnames[label] for label in (replacement or {}).get('verified_labels',[])]
        return dict(decision=d, sources=entry, branches=compiled, dependencies=dependencies,
                    guarded_roots=guarded,pending_start=(replacement or {}).get('pending_start')), dict(
            revision=self.seq,version=self.version,sources=shown,parents=parents,
            resolution=replacement,
            attribution=flags,other_files_to_check=sorted(set(notice)|changed_paths), decision=d,
            instruction='逐支核对原件、同源关系、反例、适用对象、日期及例外。只批准有依据的推论。')

    def review(self, decision, *, token=None, reviewer=None):
        """Trusted operator only. Token binds content and freshness, not identity."""
        with self._access(write=token is not None):
            self._project()
            plan, view = self._plan(decision)
            view['approval_check']=_approval_check(view)
            signature = hash_text([self.identity, view, plan])
            if token is None:
                return dict(token=signature, **view)
            require(signature==token, '复核内容或版本已变化')
            require(decision.get('reviewed_changes')==plan['decision'].get('reviewed_changes'),
                    '签署修订时须逐项确认预览列出的全部变更')
            if problems:=view['approval_check']['problems']:
                raise IntegrityError(problems[0]['detail'])
            by = clean(reviewer)
            key = _id('D')
            old = decision.get('replaces')
            hold = {old:'replaced'} if old else {}
            self._append('approve',id=key,reviewer=by,token=signature,hold=hold,**plan)
            self._project()
            require(self.results[key]['valid'],'证明有失效来源')
            return dict(card=self._card(key),revision=self.seq,
                        affected=affected(self.proofs,[old]) if old else [])

    def withdraw(self, target, revision, reason):
        with self._access(True):
            require(type(revision) is int and revision==self.seq, '记录版本已变化')
            self._project()
            target = simple_id(target)
            reason = clean(reason, 500)
            if target in self.pending:
                self._append('dismiss',id=target,reason=reason)
                return dict(revision=self.seq,dismissed=target)
            require(target in self.nodes or target in self.leaves, '未知依据或判断')
            if target in self.leaves:
                removed = self.leaves[target]['ref']
                families = {v['family'] for v in self.leaves.values() if _overlap(removed, v['ref'])}
                stop = [k for k,v in self.leaves.items() if v['family'] in families]
                hold = {}
            else:
                stop,hold = [],{target:'withdrawn'}
            impacted = affected(self.proofs, stop or [target])
            self._append('withdraw',id=target,stop=stop,hold=hold,reason=reason,impacted=impacted)
            self._project()
            return dict(revision=self.seq,affected=impacted,
                        cards=[self._card(k) for k in self.nodes if k in hold or k in impacted])

    def _options(self, task):
        # Return names and boundaries for deliberate selection. Never rewrite
        # the question, apply a fuzzy title match or expose a saved conclusion.
        name = norm(task['subject'])
        seen, options = set(), []
        for k in reversed(self.nodes):
            d = self.nodes[k]['decision']
            subject, topic = _key(d)
            if name!=subject or topic in seen:
                continue
            seen.add(topic)
            from .trace import readable
            if self.results[k]['valid'] and readable(self,k) and _addressed(d,task['question']):
                options.append(dict(topic=d['topic'],scope=d['scope']))
                if len(options)==5:
                    break
        return options

    def find(self, task):
        """Exact topic and named subject only. No automatic cross-domain reuse."""
        from .attribution import binds
        with self._access():
            self._project()
            latest = next((k for k in reversed(self.nodes)
                           if _key(self.nodes[k]['decision'])==_key(task)), None)
            ticket = [self.seq, self.version]
            from .planning import classify
            from .date_scope import parse_scope
            question = task['question']
            mode = classify(question, task.get('mode','auto'))
            if mode in ('history','quote') or parse_scope(question,self.version[2][1]):
                return dict(status='explicit_scope'), [], ticket
            if not latest:
                options = [] if task.get('scope') else self._options(task)
                if options:
                    return dict(status='choose_topic',options=options,fact_authority=False), [], ticket
                return dict(status='unmatched'), [], ticket
            d = self.nodes[latest]['decision']
            card = self._card(latest)
            if not card['valid']:
                return card, [], ticket
            question = task['question']
            mismatch = _mismatch(d,question)
            if mismatch or any(
                binds(v['decision']['subject'],question) and
                norm(v['decision']['subject'])!=norm(task['subject']) for v in self.nodes.values()):
                return dict(status='ambiguous',reason=mismatch or 'other_subject'), [], ticket
            # A free-text question cannot establish the boundary of a review.
            # Without intentional scope selection, keep the regular search.
            if task.get('scope') != d['scope']:
                info = dict(status='scope_required', fact_authority=False)
                if not task.get('scope'):
                    info['options'] = [dict(topic=d['topic'],scope=d['scope'])]
                else:
                    info['reason'] = 'different_scope'
                return info, [], ticket
            refs = [self.leaves[r]['ref'] for r in card['roots']]
            # All active roots are required for displaying this review packet,
            # even where one branch would suffice to justify a conclusion.
            for i, r in enumerate(refs):
                if any(x['doc_id']==r['doc_id'] and x['start']<=r['end'] and r['start']<=x['end']
                       for x in refs[:i]):
                    return dict(status='review_overlapping_sources'), [], ticket
            summary = {k:d[k] for k in ('statement','scope','exceptions','reason','since','until') if k in d}
            from .trace import readable
            if not readable(self,latest):
                # A surviving independent branch is still navigable. The
                # earlier prose may have incorporated an inaccessible input.
                return dict(**card,applicability_checked=False,
                            prior_text_withheld=True),refs,ticket
            summary['inference_reason'] = summary.pop('reason')
            return dict(**card, **summary, applicability_checked=False), refs, ticket

    def _withdrawn_material(self):
        """Read provenance at approval, even if the source later changed or vanished.

        Only block comparisons happen here. No historical text is returned
        to a caller. Cache within one transaction, never across snapshots.
        """
        from .association import _origins
        cache=self._navigation_cache
        if cache is not None and 'blocked' in cache:
            return cache['blocked']
        identities,lines,hashes=set(),set(),set()
        remaining=set(self.retracted)
        with closing(changefeed.Archive(self)) as archive:
            for event in self.nodes.values():
                for key in remaining.intersection(event['sources']):
                    ref=event['sources'][key]['ref']
                    note=self.snap.notes.get(ref['doc_id'])
                    if not note or note.sha!=ref['source_sha256']:
                        expected=hash_text([ref['source_sha256'],ref['relative_path']])
                        note=archive.original(ref['doc_id'],event['version'][0],expected)
                    raw=note.excerpt(ref['start'],ref['end'])
                    require(digest(raw)==ref['excerpt_sha256'],'撤回来源的历史校验未通过')
                    identities.update(_origins(note,{}))
                    hashes.add(ref['excerpt_sha256'])
                    lines.update(' '.join(norm(t).split()) for t in raw.splitlines() if t.strip())
                    remaining.remove(key)
                if not remaining:
                    break
        require(not remaining,'缺少撤回来源的签署记录')
        blocked=identities,lines,hashes
        if cache is not None:
            cache['blocked']=blocked
        return blocked

    def permits_navigation(self, refs, *, original=None):
        # Called on the read snapshot after find. confirm() checks that it
        # remained current. Withdrawal must also govern the task memory path.
        if not self.retracted:
            return True
        from .association import _origins
        try:
            excluded,lines,hashes=self._withdrawn_material()
        except (IntegrityError,KeyError,ValueError):
            return False
        for r in refs:
            n=original if original is not None else self.snap.notes.get(r['doc_id'])
            if (not n or n.doc_id!=r['doc_id'] or excluded & _origins(n,{})
                    or r.get('excerpt_sha256') in hashes):
                return False
            # Cover quoted copies inside a line and exact copies of short
            # labels. A shared short word in a longer sentence is insufficient.
            shown=[str(n.meta.get('title',''))]
            if r.get('source_sha256',n.sha)==n.sha:
                shown.extend(n.lines[r['start']-1:r['end']])
            for text in shown:
                folded=' '.join(norm(text).split())
                if folded in lines or any(len(s)>=8 and s in folded for s in lines):
                    return False
        return True

    def confirm(self, ticket):
        with self._access():
            require(ticket==[self.seq,self.version], '知识版本已变化，请重查')
