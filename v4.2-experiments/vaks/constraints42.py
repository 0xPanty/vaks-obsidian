"""One local inventory for direct, linked and reader-assisted answers.

All eligible originals are candidates until inspected. A hit/keyword can raise
attention, never clear a source. Omitted passages are tracked out of band, so
neither a model nor a small reader budget can discard their status.
"""
from __future__ import annotations

from dataclasses import asdict, replace
from collections import defaultdict

from .association import _Discovery, eligible_span
from .attribution import period_check
from .changefeed import _can_show
from .edition_history import complete_catalogue
from .initiative42 import _hint
from .learning import NOTICE_UPDATE, require, sensitive_text, text_of
from .language import norm
from .policy import cues, validity
from .scope42 import Scope, kind, lead, outside_change, partitions, received_days, whole
from .trail42 import _original, material


def risk(note, text):
    # "Originally" alone only identifies an older plan. "Moved to" can
    # describe motion. Neither establishes that any other sentence was revised.
    return bool(note.meta.get('supersedes') or
                'possible_supersession' in cues(text.replace('原定','')))


def paragraphs(note,ref):
    """Separate visible blank-line paragraphs for individual inspection.

    Do not try to split sentences or infer what a heading governs. When
    paragraph boundaries are absent, a reader must mark mixed roles unknown.
    """
    start=None
    for i in range(ref['start'],ref['end']+2):
        if i<=ref['end'] and note.lines[i-1].strip():
            if start is None:
                start=i
        elif start is not None:
            yield dict(note.anchor(start,i-1),relative_path=note.path)
            start=None


def _later_additions(book, at_sync, scope):
    """Reopen an interrupted prefix only when the original bytes still exist.

    The actual bank remains at its current generation and current permissions.
    A later edit/deletion in the scope cannot be reconstructed by hiding it.
    """
    if at_sync is None:
        return set()
    require(type(at_sync) is int and 0<at_sync<=book.seq
            and book.history[at_sync-1]['op']=='sync' and complete_catalogue(book),
            '缺少原件同步回执。')
    later=set()
    for e in book.history[at_sync:]:
        if e['op']!='sync':
            continue
        require(not e.get('sync_gap'),'同步不连续。')
        for doc,(prior,_) in e['change_hashes'].items():
            if prior:
                require(outside_change(book,doc,prior,e['previous_generation'],
                                       book.snap.notes.get(doc),scope.project,scope.world),
                        '后续有覆盖或删除，不能补冒早期核查。')
            else:
                later.add(doc)
    return later


class Review:
    """Transaction-local catalogue, never a cache. Only the public view escapes."""
    def __init__(self, book, question, purpose, scope, chars, cost, *, include_questions=True,
                 at_sync=None):
        self.book = book
        self.scope = Scope.bind(book,question,purpose,scope)
        later=_later_additions(book,at_sync,self.scope)
        self.chars = chars
        self.days = received_days(book)
        self.reader = _Discovery(book.ws,book.domain,book.view,chars)
        self.reader.review42 = self
        self.refs, self.hits, self.marks, self.pending = {}, [], set(), set()
        self.reasons = defaultdict(set)
        self.coverage = 'unchecked'
        self.screen = {}
        self.recovered = False
        self.since = []
        self.exposed = set()
        self.issue = ''
        self.gaps = set()
        self.questions=set()
        self.reader.allowed.clear()
        if self.scope.dated:
            require(complete_catalogue(book),'无法核实历史时间。')
        cost.update(control_docs=0, control_chars=0, control_bytes=0)
        # No dependence on ranking, number of selected results or previous links.
        # Current unedited editions only. Do not disclose a later title on a
        # historical query, or rely on the absence of a now-deleted edition.
        if self.scope.dated:
            for e in book.history:
                if e['op']=='sync' and e['version'][2][1]>self.scope.known_on:
                    for doc,(before,after) in e['change_hashes'].items():
                        if not before:
                            continue
                        new=book.archive.original(doc,e['version'][0],after) if after else None
                        if not outside_change(book,doc,before,e['previous_generation'],new,
                                              self.scope.project,self.scope.world):
                            self.gaps.add('history_gap')
        for d in sorted(book.cp['files']):
            if d in later:
                continue
            n=book.snap.notes[d]
            only_question=include_questions and kind(n)=='question'
            if only_question:
                if not lead(book,n):
                    continue
                self.questions.add(d)
            usable=replace(n,meta={k:v for k,v in n.meta.items() if k!='status'}) if only_question else n
            if (not self.scope.admits(n,question=only_question) or len(n.lines)<=n.front_end
                    or not any(v.strip() for v in n.lines[n.front_end:])
                    or not self.scope.permit_day(usable,self.days.get(d))):
                continue
            ref=whole(n)
            if not self.can_read(ref):
                # Mixed visibility: admit only verified spans. No hidden titles,
                # locations or bodies in the catalogue or in reader packets.
                if not _can_show(book,n) or _hint(n) is None:
                    continue
                parts = [dict(n.anchor(i,i),relative_path=n.path)
                         for i in range(n.front_end+1,len(n.lines)+1) if n.lines[i-1].strip()]
                visible = [p for p in parts if self.can_read(p)]
                if any('possible_supersession' in cues(text_of(book.snap,p)) for p in parts
                       if p not in visible) and book.permits_navigation([ref]):
                    self.gaps.add('ineligible_change')
                if not visible:
                    continue
                if len(visible)!=len(parts):
                    self.pending.add(d)
                    self.reasons[d].add('partial')
                candidates = visible
            else:
                candidates = list(paragraphs(n,ref)) if include_questions and not only_question else [ref]
            self.reader.allowed.add(d)
            self.refs[d] = candidates
            cost['control_docs'] += 1
            for r in candidates:
                raw=text_of(book.snap,r)
                cost['control_chars']+=len(raw)
                cost['control_bytes']+=len(raw.encode())
                if risk(n,raw):
                    self.marks.add(d)
                    self.reasons[d].add('possible_change')
                elif NOTICE_UPDATE.search(norm(raw)) or 'possible_supersession' in cues(raw):
                    self.reasons[d].add('time_or_change_cue')
        # A fully named project can route a request for verbatim extracts.
        # It never clears a candidate in a semantic inspection.
        projects = {n.meta.get('project') for d in self.refs if
                    isinstance((n:=book.snap.notes[d]).meta.get('project'),str)
                    and n.meta['project'] and n.meta['project'] in question}
        if len(projects)==1:
            self.issue=next(iter(projects))

    def can_read(self, ref):
        b=self.book
        n=b.snap.notes[ref['doc_id']]
        if n.doc_id in self.questions:
            return ref==lead(b,n)
        if _original(b,ref):
            return True
        # A valid_to boundary is not an access revocation. Never relax a
        # different status, a domain boundary, ledger block or markup check.
        if not self.scope.dated or validity(n)!='expired' or not _can_show(b,n):
            return False
        visible=replace(n,meta={k:v for k,v in n.meta.items() if k not in ('effective','valid_from','valid_to')})
        return bool(_hint(n) is not None and not period_check(n,ref)
                    and not ('effective' in n.meta and 'valid_from' in n.meta)
                    and eligible_span(visible,ref['start'],ref['end'])
                    and b.permits_navigation([ref]) and not b.view.overlaps(ref)
                    and not sensitive_text(text_of(b.snap,ref))
                    and b.snap.verify(ref))

    def observe(self, ref, reason='ranked'):
        d=ref['doc_id']
        if d in self.refs:
            if ref not in self.hits:
                self.hits.append(ref)
            self.reasons[d].add(reason)

    def note_additions(self, docs):
        self.since=list(docs)
        for d in docs:
            if d in self.refs:
                self.reasons[d].add('since_link')
                self.pending.add(d)

    def screened(self, checked):
        for d,role in checked.items():
            if d not in self.refs:
                continue
            self.screen[d]=role
            if role=='apart':
                self.pending.discard(d)
            else:
                self.pending.add(d)
                self.reasons[d].add('needs_check')

    def missing(self, selected, *, inspect=False):
        shown=defaultdict(list)
        for r in selected:
            shown[r['doc_id']].append((r['start'],r['end']))
        for d,refs in self.refs.items():
            n=self.book.snap.notes[d]
            if not inspect and self.screen.get(d)=='apart':
                continue
            for r in refs:
                if any(n.lines[i-1].strip() and not any(a<=i<=b for a,b in shown[d])
                       for i in range(r['start'],r['end']+1)):
                    yield d
                    break

    def complete(self, selected, reason, *, inspect=False):
        missing=set(self.missing(selected,inspect=inspect))
        attention=(self.marks | self.pending) & missing
        if inspect:
            attention |= missing
        else:
            projects=({self.issue} if self.issue else
                      {p for r in selected if isinstance(
                          (p:=self.book.snap.notes[r['doc_id']].meta.get('project')),str) and p})
            for d in missing:
                n=self.book.snap.notes[d]
                # A same-file remainder or an omitted, explicitly co-scoped
                # source can alter a reason without any change vocabulary.
                if (any(r['doc_id']==d for r in selected)
                        or isinstance(n.meta.get('project'),str) and n.meta['project'] in projects
                        or self.reasons[d] and any(len(text_of(self.book.snap,r))>self.chars
                                                   for r in self.refs[d])):
                    attention.add(d)
            if self.issue:
                attention={d for d in attention if self.book.snap.notes[d].meta.get('project')
                           in (None,'',self.issue)}
        if attention:
            self.gaps.add('needs_reading')
        if any('partial' in r for r in self.reasons.values()):
            self.gaps.add('partial_source')
        if not inspect and reason in ('unchecked','new_material') and self.pending:
            self.gaps.add('needs_screen')
        if 'related' in self.screen.values() or 'unknown' in self.screen.values():
            self.gaps.add('needs_review')
        self.coverage = ('incomplete' if self.gaps else 'selected_only' if missing else 'delivered')
        return missing

    def uncited(self, anchors, draft):
        if draft['action']!='answer':
            return False
        cited={anchors[t]['doc_id'] for t in draft['quotes']}
        projects=set().union(*(partitions(self.book.snap.notes[d]) for d in cited))
        if self.scope.project:
            projects.add(self.scope.project)
        if projects and any(r['doc_id'] not in cited and
                            partitions(self.book.snap.notes[r['doc_id']]) & projects
                            for r in anchors.values()):
            return True
        return any(d not in cited and self.screen.get(d)!='apart'
                   and (not projects or not partitions(self.book.snap.notes[d])
                        or partitions(self.book.snap.notes[d]) & projects)
                   for d in self.marks | self.pending)

    def public(self, selected, reason, *, inspect=False):
        missing=self.complete(selected,reason,inspect=inspect)
        rows = []
        for d,refs in self.refs.items():
            if d in missing and not self.reasons[d] and not inspect:
                continue
            rows.append(dict(doc_id=d, start=refs[0]['start'], end=refs[-1]['end'],
                             version=refs[0]['source_sha256'], received=self.days[d],
                             disposition=self.screen.get(d,'unread' if d in missing else 'selected'),
                             signals=sorted(self.reasons[d])))
        return dict(scope=asdict(self.scope), state=self.coverage, gaps=sorted(self.gaps),
                    candidates=rows, omitted=len(missing), considered=len(self.refs),
                    unaudited=True)

    def pack(self, direct, selected, limit, chars):
        """Factual inspection may give up a navigation hint before a constraint."""
        ranked=[]
        for d in [*sorted(self.pending | self.marks),
                  *(r['doc_id'] for r in direct+selected),*self.refs]:
            # A pre-screen can veto reuse, but cannot silently remove the only
            # cancellation from a factual inspection, even with a valid quote.
            if d in self.refs and d not in ranked:
                ranked.append(d)
        picked=[]
        used=0
        for d in ranked:
            previous=None
            for r in self.refs[d]:
                if len(picked)==limit:
                    return picked
                doc=material(self.book,r)
                size=len(doc['text'])+len(doc.get('title_hint',''))
                if previous is not None:
                    size+=r['start']-previous['end']
                if used+size<=chars:
                    picked.append(r)
                    previous=r
                    used+=size
        return picked


def display(packet, answer, purpose):
    """The reader is not authorised to write arbitrary prose to factual UI.

    A true quote can omit a negation. Show its whole delivered span, clearly
    identified as source material. Current judgements require structured review.
    """
    if answer['action']=='unknown':
        return dict(action='unknown',answer='依据不足，仍需核对原件和适用条件。',quotes={})
    if purpose=='creative':
        return answer
    # A single original may contain a qualifying clause. A second, uncited
    # original can also qualify the first. Keep all delivered spans together
    # and distinguish the reader's actual citations from unchecked context.
    extracts=[v['text'] for v in packet['materials'].values()]
    return dict(action='extract',answer='本轮所读原文，适用性待核。\n'+'\n'.join(extracts),
                quotes=answer['quotes'],context_only=[t for t in packet['materials'] if t not in answer['quotes']])
