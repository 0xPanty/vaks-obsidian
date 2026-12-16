"""Local derivations. Suggestions never enter proofs without a separate review.

Inputs are immutable source positions or older derivation IDs. The current
projection is reconstructed from the log. A broken dependency never acts as a
positive fact, even if the last projection predated a source change.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
import json
import secrets
import re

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

_SCHEMA = """
CREATE TABLE IF NOT EXISTS checkpoint (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), data TEXT NOT NULL, sha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY, data TEXT NOT NULL, sha TEXT NOT NULL);
"""


def _read(row):
    require(digest(row['data']) == row['sha'], '推导记录校验失败')
    return json.loads(row['data'])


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
    from .attribution import binds
    from .transfer import tokens
    # A mention peculiar to the exceptions is a reason to stop, never proof
    # of applicability. Phrases shared with the affirmative claim are weaker.
    ordinary = tokens(' '.join(d[k] for k in ('subject','statement','scope')))
    if tokens(question) & (tokens(d['exceptions']) - ordinary):
        return False
    if question_risk(d,question):
        return False
    q = numbers(norm(question))
    scope = numbers(norm(' '.join([d['scope'], d['statement'], d['subject']])))
    qualifiers = _QUALIFIER.findall(q)
    if re.search(r'(?:新|旧|老|大|小|副|非|原)'+re.escape(norm(d['subject'])),q):
        return False
    if re.search(r'不包括|不包含|不适用|排除|除外|以外|例外|除去|除了|除非|不含|豁免对象|非会员|非成员|'
                 r'上个?月|下个?月|本月|当月|明年|去年|外校|(?:except|excluding|outside|other than)\b',q):
        return False
    known = set(_QUALIFIER.findall(scope))
    if any(v not in known for v in qualifiers):
        return False
    # A case-specific cohort must be explicit in the question too.
    if set(_QUALIFIER.findall(numbers(norm(d['statement'])))) - set(qualifiers):
        return False
    return (binds(d['subject'],question) or any(
        binds(numbers(norm(d['subject'])) + v,q) for v in qualifiers))


class Book:
    """One vault, domain and experiment partition. Readers never create a file."""

    def __init__(self, ws, domain, bank='pilot'):
        self.ws, self.snap = ws, ws.snapshot
        self.domain = clean(domain)
        self.identity = hash_text([str(self.snap.root), self.snap.space, domain, simple_id(bank)])
        self.path = ws.run / ('reasoning-' + self.identity + '.sqlite')

    @contextmanager
    def _access(self, write=False, syncing=False):
        require(write or self.path.is_file(), '请先用 flow sync 建立当前资料范围的基准')
        db = open_db(self.path, readonly=not write)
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
                require(live_index(self.ws), '目录已变化，请先同步')
                if not syncing:
                    require(cp and cp['snapshot'] == self.version[:2], '资料已变化，请先用 flow sync 同步')
                self.db, self.cp = db, cp
                self.seq = 0
                self.nodes, self.leaves, self.holds, self.pending = {}, {}, {}, {}
                self.stopped, self.retracted = set(), set()
                self.history = []
                for row in db.execute('SELECT * FROM events ORDER BY seq'):
                    event = _read(row)
                    require(row['seq'] == self.seq + 1 and event['identity'] == self.identity, '日志不连续')
                    self.seq += 1
                    self._apply(event)
                require(self.seq == cp.get('seq', 0), '日志版本不符')
                yield
                if write:
                    self.cp.update(seq=self.seq, identity=self.identity, snapshot=self.version[:2])
                    raw = canonical(self.cp)
                    db.execute('INSERT OR REPLACE INTO checkpoint VALUES (1,?,?)', (raw, digest(raw)))
                require(self.version == stamp(self.ws) and live_index(self.ws), '本次操作期间原件或登记变化')
        finally:
            db.close()

    def _apply(self, event):
        self.history.append(event)
        op = event['op']
        if op == 'proposal':
            self.pending[event['id']] = event
        elif op == 'approve':
            self.leaves.update(event['sources'])
            self.nodes[event['id']] = event
            self.pending.pop(event['decision'].get('proposal'), None)
        elif op == 'dismiss':
            self.pending.pop(event['id'], None)
        if op=='recheck':
            self.holds.pop(event['id'],None)
        for key in event.get('renew_pending',[]):
            self.pending[key]=dict(self.pending[key],version=event['version'])
        if op == 'withdraw':
            self.retracted.update(event.get('stop', []))
        self.stopped.update(event.get('stop', []))
        self.holds.update(event.get('hold', {}))

    def _append(self, op, **fields):
        event = dict(op=op, at=utc(), version=self.version, identity=self.identity, **fields)
        raw = canonical(event)
        self.seq += 1
        self.db.execute('INSERT INTO events VALUES (?,?,?)', (self.seq, raw, digest(raw)))
        self._apply(event)
        return event

    def _guard(self, ref, *, proof=True):
        from .association import eligible_span, _allowed
        try:
            note = self.snap.notes[ref['doc_id']]
            if ((proof and period_check(note,ref)) or not eligible_span(note,ref['start'],ref['end'])
                    or not _allowed(note,self.domain,self.snap.space)):
                return False
            sources(self.snap, self.domain, [ref])
            return not (self.view.overlaps(ref) or ref['doc_id'] in self.view.unlocated)
        except (IntegrityError, ValueError, KeyError):
            return False

    def _project(self):
        with state(self.ws.run, self.snap) as (_, history):
            self.view = ReviewMap(history, Request(question='现行记录', mode='requirements', domain=self.domain))
        # Retire known copies together, but allow an independently re-reviewed
        # revision of a changed source. Explicit revocation stays family-wide.
        self.liveness = {k:dict(family=('retired:'+v['family'] if k in self.stopped
                                        and k not in self.retracted else v['family']), valid=k not in self.stopped and self._guard(v['ref']))
                         for k,v in self.leaves.items()}
        self.proofs = {k:v['branches'] for k,v in self.nodes.items()}
        available = dict(self.proofs)
        today = self.version[2][1]
        for k, v in self.nodes.items():
            end = v['decision'].get('until')
            if (k in self.holds or (end and today >= end)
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
        return dict(id=node, subject=d['subject'], topic=d['topic'], kind='inference',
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
                result['history'] = self.history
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
        for key,event in list(self.nodes.items())+list(self.pending.items()):
            if key in self.holds:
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
            why=compare_change(self.snap,event,refs,changed,old,changed_kinds,cleared)
            cleared.difference_update(removed+changed)
            cleared.update(k for k,v in why.items() if v in DISJOINT)
            if cleared:
                retained[key]=sorted(cleared)
            else:
                retained.pop(key,None)
            if why:
                decisions[key]=why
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
                        ('scope_unchecked','review_change'),'仅能重核未决的资料变化')
                event=self.nodes[target]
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
                        visible=n and self.domain in domains(n,self.snap.space)
                        changes.append(dict(doc_id=doc,version=entry['version'][:2],
                            path=n.path if visible else None,latest_sha256=n.sha if visible else None,
                            recorded=entry.get('change_hashes',{}).get(doc),
                            signal=entry.get('screening',{}).get(target,{}).get(doc,'check')))
            view=dict(target=target,revision=self.seq,version=self.version,
                      payload=event['question'] if pending else event['decision'],
                      evidence=[_display(self.snap,r) for r in refs],changes=changes[::-1],
                      instruction='只显示最新路径和版本摘要，中间版本须另查历史原件。逐项核对范围和例外，不能排除影响就保持暂停，有影响另立修订。')
            signature=hash_text([self.identity,view])
            if token is None:
                require(reviewer is None and reason is None,'预览时仅传 target')
                return dict(token=signature,**view)
            require(token==signature,'重核上下文已变化，请重新预览')
            self._append('recheck',id=target,reviewer=clean(reviewer),reason=clean(reason,600),
                         token=token,renew_pending=[target] if pending else [])
            self._project()
            if pending:
                return dict(revision=self.seq,proposal=self._render(self.pending[target]))
            card=self._card(target)
            require(card['valid'],'证明未恢复，不能放行')
            return dict(revision=self.seq,card=card,affected=affected(self.proofs,[target]))

    def sync(self, *, max_chars=1600, bootstrap=False, defer=False):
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
            stop = sorted(k for k,v in self.liveness.items() if not v['valid'] and k not in self.stopped)
            holds,screening,renew=self._screen(changed,removed,old)
            families = {self.leaves[k]['family'] for k in stop}
            dirty = [k for k,v in self.leaves.items() if v['family'] in families]
            impact = sorted(set(holds) | set(affected(self.proofs, dirty + list(holds))))
            if initial or self.cp.get('snapshot') != self.version[:2] or holds or stop or renew:
                self._append('sync', changed=changed, removed=removed, hold=holds, stop=sorted(set(dirty)-self.stopped),
                             screening=screening,renew_pending=renew,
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
               ('proposal','replaces','until','aliases'))
        d = payload.copy()
        for name in ('subject','topic','statement','scope','reason','exceptions'):
            clean(d[name], 120 if name in ('subject','topic') else 600)
        aliases = d.get('aliases', [])
        require(isinstance(aliases,list) and len(aliases)<=12, '别名应为列表')
        for a in [d['subject'],*aliases]:
            require(len(clean(a)) >= 2 and norm(a), '主体或别名太短')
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
                  if self.domain in domains(n,self.snap.space) and _counter(n,labels)
                  and n.doc_id not in {v['ref']['doc_id'] for v in entry.values()}]
        changed_paths = set()
        if previous:
            for event in reversed(self.history):
                if event['op']=='approve' and event['id']==previous[-1]:
                    break
                if event['op']=='sync':
                    changed_paths.update(self.snap.notes[x].path for x in event['changed']
                                         if x in self.snap.notes and
                                         self.domain in domains(self.snap.notes[x],self.snap.space))
        dependencies = {k:self.results[k]['roots'] for k in parents}
        return dict(decision=d, sources=entry, branches=compiled, dependencies=dependencies), dict(
            revision=self.seq,version=self.version,sources=shown,parents=parents,
            attribution=flags,other_files_to_check=sorted(set(notice)|changed_paths), decision=d,
            instruction='逐支核对原件、同源关系、反例、适用对象、日期及例外。只批准有依据的推论。')

    def review(self, decision, *, token=None, reviewer=None):
        """Trusted operator only. Token binds content and freshness, not identity."""
        with self._access(write=token is not None):
            self._project()
            plan, view = self._plan(decision)
            signature = hash_text([self.identity, view, plan])
            if token is None:
                return dict(token=signature, **view)
            require(signature==token, '复核内容或版本已变化')
            by = clean(reviewer)
            subject = decision['subject']
            material = [r['text'] for r in view['sources']]
            material += [r['text'] for parent in view['parents'].values() for r in parent['sources']]
            require(any(norm(subject) in norm(text) for text in material)
                    or any(v in ('heading','label','filename') for v in view['attribution']),
                    '主体无法追溯到所选原文或标题，暂不采用')
            qualifiers = set(_QUALIFIER.findall(numbers(norm(' '.join(
                decision[k] for k in ('subject','scope','statement'))))))
            for raw in material:
                matched = re.findall(re.escape(numbers(norm(subject))) +
                                     '(' + _QUALIFIER.pattern + ')',numbers(norm(raw)))
                require(set(matched).issubset(qualifiers),'原文主体的限定与推断范围不一致')
            require(not set(view['attribution']).intersection({'supersession'}),
                    '存在旧版或撤回线索，暂不采用')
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
            if self.results[k]['valid'] and _addressed(d,task['question']):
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
            if not _addressed(d,question) or any(
                binds(v['decision']['subject'],question) and
                norm(v['decision']['subject'])!=norm(task['subject']) for v in self.nodes.values()):
                return dict(status='ambiguous'), [], ticket
            # A free-text question cannot establish the boundary of a review.
            # Without intentional scope selection, keep the regular search.
            if task.get('scope') != d['scope']:
                info = dict(status='scope_required', fact_authority=False)
                if not task.get('scope'):
                    info['options'] = [dict(topic=d['topic'],scope=d['scope'])]
                return info, [], ticket
            refs = [self.leaves[r]['ref'] for r in card['roots']]
            # All active roots are required for displaying this review packet,
            # even where one branch would suffice to justify a conclusion.
            for i, r in enumerate(refs):
                if any(x['doc_id']==r['doc_id'] and x['start']<=r['end'] and r['start']<=x['end']
                       for x in refs[:i]):
                    return dict(status='review_overlapping_sources'), [], ticket
            summary = {k:d[k] for k in ('statement','scope','exceptions','reason','until') if k in d}
            summary['inference_reason'] = summary.pop('reason')
            return dict(**card, **summary, applicability_checked=False), refs, ticket

    def permits_navigation(self, refs):
        # Called on the read snapshot after find. confirm() checks that it
        # remained current. Withdrawal must also govern the task memory path.
        blocked = [v['ref'] for k,v in self.leaves.items() if k in self.retracted]
        return not any(_overlap(r,b) or r['excerpt_sha256']==b['excerpt_sha256']
                       for r in refs for b in blocked)

    def confirm(self, ticket):
        with self._access():
            require(ticket==[self.seq,self.version], '知识版本已变化，请重查')
